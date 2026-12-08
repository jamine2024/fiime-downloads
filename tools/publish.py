#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 data/products.json 里登记的文件发到 GitHub Release。

    set GH_TOKEN=ghp_xxx
    python tools/publish.py --dry-run
    python tools/publish.py --only manta-voice
    python tools/publish.py --jobs 6

行为：
  * 每个 tag 一个 Release（tag 不存在就以 main 的 HEAD 建）。
  * 单个文件 > 1900 MB 时按 1600 MB 切片，名字加 .partNN。
  * 已存在且大小一致的资产直接跳过，可重复执行。
  * 上传时边读边算 SHA-256，结果写回 data/releases.json。
  * 资产并发上传（--jobs，默认 4）。国内到 GitHub 是单连接限速，
    并发能线性叠加；同一个资产无法分段并发，只能靠多个资产并行。

GitHub 限制：单个 Release 资产 ≤ 2 GiB，单个 Release ≤ 1000 个资产。
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import sys
import threading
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

# GitHub 会把资产名里的非 ASCII 字符清洗成 "."，例如
#   IM客服_1.1.0+11_x64-setup.exe  ->  IM._1.1.0+11_x64-setup.exe
# 清洗后的名字既难看又不可预期，所以上传前直接拒绝，要求清单里用 ASCII 名。
ASSET_NAME_SAFE = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-_+")


def check_asset_name(name: str) -> None:
    bad = sorted({ch for ch in name if ch not in ASSET_NAME_SAFE})
    if bad:
        raise SystemExit(
            f"资产名含非 ASCII 字符 {''.join(bad)!r}：{name}\n"
            "GitHub 会把它清洗成 '.'，请改用 ASCII 文件名（中文名放 label 字段）。"
        )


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
    ap.add_argument("--jobs", type=int, default=4, help="并发上传数，默认 4")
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
    lock = threading.Lock()
    tasks: list[dict] = []

    # ---- 第一遍：建 Release、切片、筛掉已存在的 ----
    for product in products:
        print(f"\n=== {product['name']} ({product['id']})")
        by_tag: dict[str, list[dict]] = {}
        for f in product["files"]:
            by_tag.setdefault(f.get("tag", f"v{product['version']}"), []).append(f)

        for tag, files in by_tag.items():
            rel = record["releases"].setdefault(tag, {"tag": tag, "assets": {}})
            existing: dict[str, dict] = {}
            if not args.dry_run:
                notes = "\n".join(f"- {f['label']}：`{f['name']}`" for f in files)
                info = ensure_release(repo, tag, tok, f"{product['name']} {tag}", notes)
                rel["id"] = info["id"]
                rel["html_url"] = info["html_url"]
                existing = {a["name"]: a for a in info.get("assets", [])}
                print(f"  release {tag}  ({len(existing)} 个已有资产)")

            for f in files:
                src = os.path.join(args.archive, f["local"].replace("/", os.sep))
                if not os.path.isfile(src):
                    print(f"    MISS {f['local']}")
                    continue
                size = os.path.getsize(src)
                asset_name = f["name"]
                check_asset_name(asset_name)

                if size > SPLIT_THRESHOLD:
                    parts = int(f.get("parts") or max(2, -(-size // (SPLIT_MB * 1024 * 1024))))
                    part_mb = int(f.get("partSizeMb") or SPLIT_MB)
                    if args.dry_run:
                        print(f"    {asset_name}  {size / 1024 ** 3:.2f} GB → {parts} 卷")
                        continue
                    paths = split(src, parts, part_mb)
                    plan = [(p, f"{asset_name}.part{i + 1:02d}") for i, p in enumerate(paths)]
                else:
                    plan = [(src, asset_name)]

                for path, name in plan:
                    sz = os.path.getsize(path)
                    hit = existing.get(name)
                    if hit and hit["size"] == sz and not args.force:
                        digest = (hit.get("digest") or "").replace("sha256:", "")
                        with lock:
                            rel["assets"][name] = {
                                "name": name, "size": sz,
                                "sha256": digest,
                                "url": hit["browser_download_url"],
                                "part": name != asset_name,
                            }
                        print(f"    skip {name} ({sz / 1024 ** 2:.1f} MB)")
                        continue
                    tasks.append({
                        "tag": tag, "rel": rel, "product": product["name"],
                        "path": path, "name": name, "label": f.get("label", ""),
                        "size": sz, "hit": hit, "primary": name == asset_name,
                    })

    if args.dry_run:
        total = sum(t["size"] for t in tasks)
        print(f"\n待上传 {len(tasks)} 个资产 / {total / 1024 ** 3:.2f} GB，并发 {args.jobs}")
        return 0

    if not tasks:
        print("\n没有需要上传的资产。")
        return 0

    total = sum(t["size"] for t in tasks)
    print(f"\n开始上传 {len(tasks)} 个资产 / {total / 1024 ** 3:.2f} GB，并发 {args.jobs}")
    started = time.time()
    done_bytes = [0]

    def worker(task: dict) -> None:
        rel = task["rel"]
        t0 = time.time()
        digest = sha256(task["path"])
        if task["hit"]:
            call("DELETE", f"{API}/repos/{repo}/releases/assets/{task['hit']['id']}", tok)
        info = upload_asset(repo, rel["id"], tok, task["path"], task["name"], task["label"])
        cost = max(time.time() - t0, 0.001)
        with lock:
            rel["assets"][task["name"]] = {
                "name": task["name"],
                "size": task["size"],
                "sha256": digest,
                "url": info["browser_download_url"],
                "part": not task["primary"],
            }
            done_bytes[0] += task["size"]
            elapsed = time.time() - started
            rate = done_bytes[0] / max(elapsed, 0.001) / 1024 / 1024
            pct = done_bytes[0] * 100 / total
            print(f"    ok {task['name']}  {task['size'] / 1024 ** 2:.0f} MB  "
                  f"{task['size'] / 1024 ** 2 / cost:.2f} MB/s  "
                  f"[{pct:5.1f}% 累计 {rate:.2f} MB/s]", flush=True)
            with open(RELEASES, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(record, fh, ensure_ascii=False, indent=2)
                fh.write("\n")

    errors = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(args.jobs, 1)) as pool:
        futures = {pool.submit(worker, t): t for t in tasks}
        for fut in concurrent.futures.as_completed(futures):
            task = futures[fut]
            try:
                fut.result()
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{task['name']}: {exc}")
                print(f"    FAIL {task['name']}: {exc}", file=sys.stderr)

    with open(RELEASES, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(record, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    cost = time.time() - started
    print(f"\n完成 {len(tasks) - len(errors)}/{len(tasks)} 个，{cost / 60:.1f} 分钟，"
          f"平均 {total / 1024 ** 2 / max(cost, 1):.2f} MB/s")
    if errors:
        print("失败项：", file=sys.stderr)
        for e in errors:
            print("  - " + e, file=sys.stderr)
        return 1

    print("下一步：python tools/build.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
