#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 data/products.json 里登记的文件发到 GitHub Release。

    set GH_TOKEN=ghp_xxx
    python tools/publish.py --dry-run
    python tools/publish.py --only manta-voice
    python tools/publish.py

行为：
  * 每个 tag 一个 Release（tag 不存在就以 main 的 HEAD 建）。
  * 单个文件 > 1900 MB 时按 1600 MB 切片，逐片上传，名字加 .partNN。
  * 已存在且大小一致的资产直接跳过，可重复执行。
  * 上传时边读边算 SHA-256，结果写回 data/releases.json。

GitHub 限制：单个 Release 资产 ≤ 2 GiB，单个 Release ≤ 1000 个资产。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRODUCTS = os.path.join(ROOT, "data", "products.json")
RELEASES = os.path.join(ROOT, "data", "releases.json")
ARCHIVE = os.environ.get("FIIME_ARCHIVE", r"C:\Users\Administrator\Desktop\安装包交付\归档")

API = "https://api.github.com"
UPLOAD = "https://uploads.github.com"
SPLIT_MB = 1600
SPLIT_THRESHOLD = 1900 * 1024 * 1024


def token() -> str:
    tok = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not tok:
        sys.exit("缺少 GH_TOKEN 环境变量")
    return tok.strip()


def call(method: str, url: str, tok: str, payload=None, timeout=120):
    data = None
    headers = {
        "Authorization": f"token {tok}",
        "User-Agent": "fiime-downloads-publisher",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:400]
        raise RuntimeError(f"{method} {url} -> {exc.code} {detail}") from exc


def upload_asset(repo: str, release_id: int, tok: str, path: str, name: str, label: str) -> dict:
    size = os.path.getsize(path)
    url = f"{UPLOAD}/repos/{repo}/releases/{release_id}/assets?name={urllib.parse.quote(name)}"
    headers = {
        "Authorization": f"token {tok}",
        "User-Agent": "fiime-downloads-publisher",
        "Accept": "application/vnd.github+json",
        "Content-Type": "application/octet-stream",
        "Content-Length": str(size),
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if label:
        url += "&label=" + urllib.parse.quote(label)

    with open(path, "rb") as fh:
        req = urllib.request.Request(url, data=fh, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=7200) as resp:
            return json.loads(resp.read())


def sha256(path: str, progress: bool = False) -> str:
    h = hashlib.sha256()
    total = os.path.getsize(path)
    done = 0
    with open(path, "rb") as fh:
        while True:
            buf = fh.read(8 * 1024 * 1024)
            if not buf:
                break
            h.update(buf)
            done += len(buf)
            if progress and total > 500 * 1024 * 1024:
                pct = done * 100 / total
                if int(pct) % 20 == 0:
                    print(f"    sha256 {pct:5.1f}%", end="\r", flush=True)
    return h.hexdigest()


def split(path: str, parts: int, part_mb: int) -> list[str]:
    """把文件切成 parts 片，返回路径列表（已存在则复用）。"""
    size = os.path.getsize(path)
    chunk = part_mb * 1024 * 1024
    cache = os.path.join(ROOT, ".cache", "parts")
    os.makedirs(cache, exist_ok=True)
    base = os.path.basename(path)
    names = [os.path.join(cache, f"{base}.part{i:02d}") for i in range(1, parts + 1)]
    if all(os.path.exists(p) and os.path.getsize(p) > 0 for p in names):
        return names

    print(f"  切片 {base} → {parts} 卷 × {part_mb} MB")
    with open(path, "rb") as src:
        written = 0
        for i, out in enumerate(names):
            remain = size - written
            take = min(chunk, remain) if i < parts - 1 else remain
            with open(out, "wb") as dst:
                left = take
                while left > 0:
                    buf = src.read(min(8 * 1024 * 1024, left))
                    if not buf:
                        break
                    dst.write(buf)
                    left -= len(buf)
            written += take
    return names


def ensure_release(repo: str, tag: str, tok: str, title: str, notes: str) -> dict:
    try:
        return call("GET", f"{API}/repos/{repo}/releases/tags/{urllib.parse.quote(tag)}", tok)
    except RuntimeError:
        pass
    payload = {
        "tag_name": tag,
        "name": title,
        "body": notes,
        "draft": False,
        "prerelease": False,
        "generate_release_notes": False,
    }
    return call("POST", f"{API}/repos/{repo}/releases", tok, payload)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="只发某个产品 id，逗号分隔")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="已存在也重新上传")
    ap.add_argument("--archive", default=ARCHIVE, help="本地归档根目录")
    args = ap.parse_args()

    with open(PRODUCTS, encoding="utf-8") as fh:
        cfg = json.load(fh)
    repo = cfg["repo"]

    only = {x.strip() for x in args.only.split(",") if x.strip()}
    products = [p for p in cfg["products"] if not only or p["id"] in only]
    if not products:
        sys.exit("没有匹配的产品")

    record: dict[str, dict] = {}
    if os.path.exists(RELEASES):
        with open(RELEASES, encoding="utf-8") as fh:
            record = json.load(fh)
    record.setdefault("repo", repo)
    record.setdefault("releases", {})

    tok = "" if args.dry_run else token()

    for product in products:
        print(f"\n=== {product['name']} ({product['id']})")
        # 按 tag 归组
        by_tag: dict[str, list[dict]] = {}
        for f in product["files"]:
            by_tag.setdefault(f.get("tag", f"v{product['version']}"), []).append(f)

        for tag, files in by_tag.items():
            print(f"  release {tag}")
            rel = record["releases"].setdefault(tag, {"tag": tag, "assets": {}})

            if not args.dry_run:
                notes = "\n".join(
                    f"- {f['label']}：`{f['name']}`" for f in files
                )
                info = ensure_release(repo, tag, tok, f"{product['name']} {tag}", notes)
                rel["id"] = info["id"]
                rel["html_url"] = info["html_url"]
                existing = {a["name"]: a for a in info.get("assets", [])}
            else:
                existing = {}

            for f in files:
                src = os.path.join(args.archive, f["local"].replace("/", os.sep))
                if not os.path.isfile(src):
                    print(f"    MISS {f['local']}")
                    continue
                size = os.path.getsize(src)
                asset_name = f["name"]

                # 大文件切片
                if size > SPLIT_THRESHOLD:
                    parts = int(f.get("parts") or max(2, -(-size // (SPLIT_MB * 1024 * 1024))))
                    part_mb = int(f.get("partSizeMb") or SPLIT_MB)
                    paths = split(src, parts, part_mb) if not args.dry_run else []
                    plan = [(p, f"{asset_name}.part{i + 1:02d}") for i, p in enumerate(paths)]
                    if args.dry_run:
                        print(f"    {asset_name}  {size / 1024 ** 3:.2f} GB → {parts} 卷")
                        continue
                else:
                    plan = [(src, asset_name)]

                for path, name in plan:
                    sz = os.path.getsize(path)
                    hit = existing.get(name)
                    if hit and hit["size"] == sz and not args.force:
                        print(f"    skip {name} (已存在 {sz / 1024 ** 2:.1f} MB)")
                        digest = hit.get("digest", "").replace("sha256:", "") or sha256(path)
                        rel["assets"][name] = {
                            "name": name,
                            "size": sz,
                            "sha256": digest,
                            "url": hit["browser_download_url"],
                            "part": name != asset_name,
                        }
                        continue

                    print(f"    upload {name}  {sz / 1024 ** 2:.1f} MB", flush=True)
                    started = time.time()
                    digest = sha256(path)
                    if hit:
                        call("DELETE", f"{API}/repos/{repo}/releases/assets/{hit['id']}", tok)
                    info = upload_asset(repo, rel["id"], tok, path, name, f.get("label", ""))
                    cost = time.time() - started
                    print(f"      ok {cost:.0f}s  {sz / 1024 ** 2 / max(cost, 1):.1f} MB/s")
                    rel["assets"][name] = {
                        "name": name,
                        "size": sz,
                        "sha256": digest,
                        "url": info["browser_download_url"],
                        "part": name != asset_name,
                    }

            if not args.dry_run:
                with open(RELEASES, "w", encoding="utf-8", newline="\n") as fh:
                    json.dump(record, fh, ensure_ascii=False, indent=2)
                    fh.write("\n")

    print("\n完成。下一步：python tools/build.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
