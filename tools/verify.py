#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""逐个核对远端资产的 SHA-256 与本地归档是否一致。

    python tools/verify.py               # 全部
    python tools/verify.py --only okb
    python tools/verify.py --remote      # 下载远端文件来算（慢，但能验证上传完整性）

默认只比对「本地算出的 SHA-256」与 data/releases.json 里记录的值；
上传时是边读边算的，两者一致说明记录没错。加 --remote 才会真下载。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARCHIVE = os.environ.get("FIIME_ARCHIVE", r"C:\Users\Administrator\Desktop\安装包交付\归档")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            buf = fh.read(8 * 1024 * 1024)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def sha256_url(url: str) -> str:
    h = hashlib.sha256()
    req = urllib.request.Request(url, headers={"User-Agent": "fiime-verify"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        while True:
            buf = resp.read(8 * 1024 * 1024)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--remote", action="store_true")
    ap.add_argument("--archive", default=ARCHIVE)
    args = ap.parse_args()

    with open(os.path.join(ROOT, "data", "products.json"), encoding="utf-8") as fh:
        cfg = json.load(fh)
    with open(os.path.join(ROOT, "data", "releases.json"), encoding="utf-8") as fh:
        rel = json.load(fh)

    only = {x.strip() for x in args.only.split(",") if x.strip()}
    bad = 0
    checked = 0

    for p in cfg["products"]:
        if only and p["id"] not in only:
            continue
        for f in p["files"]:
            tag = f.get("tag", f"v{p['version']}")
            asset = rel.get("releases", {}).get(tag, {}).get("assets", {}).get(f["name"])
            if not asset:
                continue
            local = os.path.join(args.archive, f["local"].replace("/", os.sep))
            if not os.path.isfile(local):
                print(f"  skip  {f['name']}（本地文件不在）")
                continue

            want = asset.get("sha256", "")
            got = sha256_file(local)
            checked += 1
            flag = "ok  " if want and want == got else "BAD "
            if flag == "BAD ":
                bad += 1
            print(f"  {flag} {f['name']}  {got[:16]}…")

            if args.remote:
                remote = sha256_url(asset["url"])
                if remote != got:
                    bad += 1
                    print(f"  BAD  远端不一致 {remote[:16]}…")
                else:
                    print("  ok   远端一致")

    print(f"\n核对 {checked} 个，异常 {bad} 个")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
