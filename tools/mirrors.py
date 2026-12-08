#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GitHub 加速线路候选表 + 探测。

站点不托管安装包本体，所有下载都指向 GitHub Release 资产；页面按用户网络
现场测速，挑一条最快的加速前缀拼在资产 URL 前面。本文件给出候选前缀和
一个离线探测脚本，用来剔除已经挂掉的节点。

    python tools/mirrors.py --check        # 逐条探测（需能访问 GitHub）
    python tools/mirrors.py --emit data/mirrors.json

探测方式：对目标资产发 Range: bytes=0-65535，要求 200/206 且首字节为
PK\\x03\\x04（ZIP）或 MZ（PE），只读 64 KB 就断开。
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import ssl
import sys
import time
import urllib.error
import urllib.request

# 前缀表：{host} 会被替换成 github.com。留空串表示直连。
PREFIXES = [
    ("直连 GitHub", ""),
    ("ghfast.top", "https://ghfast.top/"),
    ("gh-proxy.com", "https://gh-proxy.com/"),
    ("ghproxy.net", "https://ghproxy.net/"),
    ("ghproxy.icu", "https://ghproxy.icu/"),
    ("gh.llkk.cc", "https://gh.llkk.cc/"),
    ("ghfile.geekertao.top", "https://ghfile.geekertao.top/"),
    ("gh-proxy.net", "https://gh-proxy.net/"),
    ("gh.xxooo.cf", "https://gh.xxooo.cf/"),
    ("gh-proxy.cc", "https://gh-proxy.cc/"),
    ("ghps.cc", "https://ghps.cc/"),
    ("gh.api.99988866.xyz", "https://gh.api.99988866.xyz/"),
    ("gh.20010221.xyz", "https://gh.20010221.xyz/"),
    ("ghproxy.cc", "https://ghproxy.cc/"),
    ("gh.7lk.cn", "https://gh.7lk.cn/"),
    ("hub.gitmirror.com", "https://hub.gitmirror.com/"),
    ("github.moeyy.xyz", "https://github.moeyy.xyz/"),
    ("gh-proxy.top", "https://gh-proxy.top/"),
    ("ghproxy.cfd", "https://ghproxy.cfd/"),
    ("gh.072103.xyz", "https://gh.072103.xyz/"),
    ("ghproxy.cn", "https://ghproxy.cn/"),
    ("gh.ysicing.net", "https://gh.ysicing.net/"),
    ("gh-proxy.cenguigui.cn", "https://gh-proxy.cenguigui.cn/"),
    ("gitproxy.click", "https://gitproxy.click/"),
    ("gh-proxy.llyke.com", "https://gh-proxy.llyke.com/"),
]

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) FiimeDownloads/1.0"
PROBE_BYTES = 65536
TIMEOUT = 15


def build(prefix: str, asset_url: str) -> str:
    return prefix + asset_url if prefix else asset_url


def probe(url: str) -> tuple[bool, float, str]:
    """返回 (是否可用, 耗时秒, 说明)。只读前 64 KB。"""
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Range": f"bytes=0-{PROBE_BYTES - 1}",
        "Accept": "*/*",
    })
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    started = time.time()
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as resp:
            code = resp.getcode()
            head = resp.read(4)
        cost = time.time() - started
        if code not in (200, 206):
            return False, cost, f"HTTP {code}"
        if head[:4] in (b"PK\x03\x04", b"MZ\x90\x00") or head[:2] == b"MZ":
            return True, cost, f"{code} {cost * 1000:.0f}ms"
        return False, cost, "内容不是安装包"
    except urllib.error.HTTPError as exc:
        return False, time.time() - started, f"HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001 — 网络异常一律视为节点不可用
        return False, time.time() - started, type(exc).__name__


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--asset", default="",
                    help="用于探测的 Release 资产直链；不给则只打印候选表")
    ap.add_argument("--check", action="store_true", help="并发探测并打印结果")
    ap.add_argument("--emit", default="", help="把可用节点写成 JSON")
    ap.add_argument("--workers", type=int, default=12)
    args = ap.parse_args()

    if not args.asset:
        for host, prefix in PREFIXES:
            print(f"{host:<26} {prefix or '(direct)'}")
        return 0

    jobs = [(host, build(prefix, args.asset)) for host, prefix in PREFIXES]
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(probe, url): (host, url) for host, url in jobs}
        for fut in concurrent.futures.as_completed(futures):
            host, url = futures[fut]
            ok, cost, note = fut.result()
            results.append({"host": host, "url": url, "ok": ok, "ms": round(cost * 1000), "note": note})
            if args.check:
                print(f"{'OK ' if ok else '-- '} {host:<26} {note}")

    good = [r for r in results if r["ok"]]
    good.sort(key=lambda r: r["ms"])
    print(f"\n可用 {len(good)} / {len(results)}")

    if args.emit:
        payload = {
            "format": 1,
            "assetUrl": args.asset,
            "mirrors": [{"host": r["host"], "url": r["url"], "ms": r["ms"]} for r in good],
        }
        with open(args.emit, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        print("已写入 " + args.emit)

    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
