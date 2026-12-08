#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 GitHub 上的真实状态重建 data/releases.json。

上传中途被打断、或在网页上手动改过资产名时，本地记录会和远端不一致。
这个脚本以远端为准，按「tag + 文件名 + 体积」对齐清单，重写索引。

    python tools/sync.py
    python tools/sync.py --report     # 只打印差异，不写文件
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRODUCTS = os.path.join(ROOT, "data", "products.json")
RELEASES = os.path.join(ROOT, "data", "releases.json")
ARCHIVE = os.environ.get("FIIME_ARCHIVE", r"C:\Users\Administrator\Desktop\安装包交付\归档")
API = "https://api.github.com"


def token() -> str:
    tok = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not tok:
        sys.exit("缺少 GH_TOKEN 环境变量")
    return tok.strip()


def api(tok: str, url: str):
    req = urllib.request.Request(url, headers={
        "Authorization": f"token {tok}",
        "User-Agent": "fiime-downloads-sync",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()

    tok = token()
    with open(PRODUCTS, encoding="utf-8") as fh:
        cfg = json.load(fh)
    repo = cfg["repo"]

    tags: dict[str, list[dict]] = {}
    for p in cfg["products"]:
        for f in p["files"]:
            tag = f.get("tag", f"v{p['version']}")
            tags.setdefault(tag, []).append({**f, "_product": p["name"]})

    record = {"repo": repo, "releases": {}}
    problems: list[str] = []

    for tag, files in sorted(tags.items()):
        rel = api(tok, f"{API}/repos/{repo}/releases/tags/{urllib.parse.quote(tag)}")
        if rel is None:
            problems.append(f"缺少 Release: {tag}")
            continue

        assets = {a["name"]: a for a in rel["assets"]}
        by_size: dict[int, list[dict]] = {}
        for a in rel["assets"]:
            by_size.setdefault(a["size"], []).append(a)

        entry = {"tag": tag, "id": rel["id"], "html_url": rel["html_url"], "assets": {}}

        for f in files:
            src = os.path.join(ARCHIVE, f["local"].replace("/", os.sep))
            local_size = os.path.getsize(src) if os.path.isfile(src) else -1

            # 大文件切片：清单里一个文件对应多个 .partNN
            if f.get("parts"):
                found = sorted(
                    (a for a in rel["assets"] if a["name"].startswith(f["name"] + ".part")),
                    key=lambda a: a["name"],
                )
                if len(found) != int(f["parts"]):
                    problems.append(f"{tag}/{f['name']}: 期望 {f['parts']} 卷，实际 {len(found)}")
                for a in found:
                    entry["assets"][a["name"]] = {
                        "name": a["name"], "size": a["size"],
                        "sha256": (a.get("digest") or "").replace("sha256:", ""),
                        "url": a["browser_download_url"], "part": True,
                    }
                continue

            hit = assets.get(f["name"])
            if hit is None and local_size > 0:
                # 名字对不上但体积一致：多半是远端被改过名
                same = [a for a in by_size.get(local_size, []) if a["name"] not in entry["assets"]]
                if len(same) == 1:
                    hit = same[0]
                    problems.append(f"{tag}: 远端名 {hit['name']} ≠ 清单 {f['name']}（体积一致）")

            if hit is None:
                problems.append(f"{tag}/{f['name']}: 未上传")
                continue

            entry["assets"][f["name"]] = {
                "name": f["name"], "size": hit["size"],
                "sha256": (hit.get("digest") or "").replace("sha256:", ""),
                "url": hit["browser_download_url"], "part": False,
            }
            if hit["name"] != f["name"]:
                problems.append(f"{tag}: 资产名被清洗 {hit['name']} → 应为 {f['name']}")

        record["releases"][tag] = entry
        print(f"{tag:<12} {len(entry['assets'])} 个资产")

    if problems:
        print("\n差异：", file=sys.stderr)
        for p in problems:
            print("  - " + p, file=sys.stderr)

    if not args.report:
        with open(RELEASES, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(record, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        print("\n已写入 " + RELEASES)

    return 0


if __name__ == "__main__":
    import urllib.parse  # noqa: F401
    sys.exit(main())
