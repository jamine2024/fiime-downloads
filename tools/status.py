#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打印远端 Release 现状，和本地清单对照，看还差什么。

    python tools/status.py
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main() -> int:
    tok = (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or "").strip()
    if not tok:
        sys.exit("缺少 GH_TOKEN")
    with open(os.path.join(ROOT, "data", "products.json"), encoding="utf-8") as fh:
        cfg = json.load(fh)
    repo = cfg["repo"]

    want: dict[str, list[str]] = {}
    for p in cfg["products"]:
        for f in p["files"]:
            want.setdefault(f.get("tag", f"v{p['version']}"), []).append(f["name"])

    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/releases?per_page=100",
        headers={"Authorization": f"token {tok}", "User-Agent": "fiime-status",
                 "Accept": "application/vnd.github+json"},
    )
    releases = json.load(urllib.request.urlopen(req, timeout=60))
    have = {r["tag_name"]: {a["name"]: a for a in r["assets"]} for r in releases}

    total_bytes = 0
    missing = 0
    for tag in sorted(set(want) | set(have)):
        assets = have.get(tag, {})
        print(f"\n{tag}")
        for name in want.get(tag, []):
            a = assets.get(name)
            if a:
                total_bytes += a["size"]
                print(f"  ok    {a['size'] / 1024 ** 2:9.1f} MB  {name}")
            else:
                missing += 1
                print(f"  MISS                  {name}")
        for name, a in assets.items():
            if name not in want.get(tag, []):
                print(f"  extra {a['size'] / 1024 ** 2:9.1f} MB  {name}")

    print(f"\n已上传 {total_bytes / 1024 ** 3:.2f} GB，缺 {missing} 个文件")
    return 0 if missing == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
