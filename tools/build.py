#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 data/products.json + data/releases.json 渲染成 index.html 与 data/catalog.json。

    python tools/build.py
    python tools/build.py --check     # 只校验，不写文件；缺资产时退出码 1

体积、SHA-256、下载地址全部来自 data/releases.json（由 tools/publish.py 回填），
不在模板里写死。assets 里没有登记过的文件会在卡片上显示「未上传」。
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRODUCTS = os.path.join(ROOT, "data", "products.json")
RELEASES = os.path.join(ROOT, "data", "releases.json")
TEMPLATE = os.path.join(ROOT, "tools", "template.html")
OUTPUT = os.path.join(ROOT, "index.html")
CATALOG = os.path.join(ROOT, "data", "catalog.json")
MIRRORS = os.path.join(ROOT, "data", "mirrors.json")

ICON_DOWNLOAD = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M5 21h14"/></svg>'
)
ICON_DOC = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/>'
    '<path d="M14 3v5h5"/><path d="M9 13h6"/><path d="M9 17h4"/></svg>'
)
ICON_CLOCK = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>'
)


def esc(value: str) -> str:
    return html.escape(str(value), quote=True)


def human_size(num: int) -> str:
    if not num or num < 0:
        return "-"
    value = float(num)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.1f} {unit}" if value < 100 else f"{value:.0f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def load_json(path: str, default: dict) -> dict:
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def resolve_asset(releases: dict, tag: str, name: str) -> dict | None:
    rel = releases.get("releases", {}).get(tag)
    if not rel:
        return None
    return rel.get("assets", {}).get(name)


def resolve_parts(releases: dict, tag: str, name: str, count: int) -> list[dict]:
    """分卷资产：name.part01 … name.partNN，按序号排序返回。"""
    rel = releases.get("releases", {}).get(tag)
    if not rel:
        return []
    assets = rel.get("assets", {})
    out = []
    for i in range(1, count + 1):
        key = f"{name}.part{i:02d}"
        if key in assets:
            out.append(assets[key])
    return out


def build_card(index: int, product: dict, releases: dict, missing: list[str]) -> str:
    accent = product.get("accent", "#2F6BFF")
    accent_ink = product.get("accentInk", "#FFFFFF")
    badge = product.get("badge", "")
    files = product.get("files", [])

    installers = [f for f in files if f.get("kind") == "installer"]
    docs = [f for f in files if f.get("kind") != "installer"]

    primary = installers[0] if installers else None
    primary_asset = None
    if primary:
        primary_asset = resolve_asset(releases, primary.get("tag", ""), primary["name"])
        if primary_asset is None:
            missing.append(f'{product["name"]} → {primary["name"]}')

    if primary and primary_asset:
        sub = f'{human_size(primary_asset["size"])} · {primary.get("platform", product.get("platform", "Windows"))} {primary.get("arch", product.get("arch", ""))}'
        button = (
            f'<button type="button" class="download-btn" data-download="{esc(product["id"])}" '
            f'data-asset="{esc(primary["name"])}" '
            f'data-url="{esc(primary_asset["url"])}" '
            f'data-size="{primary_asset["size"]}" '
            f'data-sha="{esc(primary_asset.get("sha256", ""))}">'
            f'<span class="btn-label"><span class="btn-main">{esc(primary.get("label", "下载安装包"))}</span>'
            f'<span class="btn-sub">{esc(sub)}</span></span>'
            f'<span class="btn-icon">{ICON_DOWNLOAD}</span></button>'
        )
    elif primary:
        button = (
            '<div class="download-btn is-pending">'
            '<span class="btn-label"><span class="btn-main">安装包上传中</span>'
            '<span class="btn-sub">资产已登记，等待 Release 上传完成</span></span>'
            f'<span class="btn-icon">{ICON_CLOCK}</span></div>'
        )
    elif product.get("status") == "contact":
        button = (
            '<div class="download-btn is-contact">'
            '<span class="btn-label"><span class="btn-main">联系客服获取</span>'
            f'<span class="btn-sub">{esc(product.get("contactNote", "安装包不对外分发"))}</span></span>'
            '<span class="btn-icon">'
            '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
            'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            '<path d="M21 11.5a8.4 8.4 0 0 1-8.5 8.5 8.9 8.9 0 0 1-3.9-.9L3 21l1.9-5.6A8.4 8.4 0 0 1 4 11.5 8.4 8.4 0 0 1 12.5 3 8.4 8.4 0 0 1 21 11.5Z"/>'
            '</svg></span></div>'
        )
    else:
        button = (
            '<div class="download-btn is-pending">'
            '<span class="btn-label"><span class="btn-main">以文档形式提供</span>'
            '<span class="btn-sub">见下方说明文档</span></span>'
            f'<span class="btn-icon">{ICON_CLOCK}</span></div>'
        )

    # 附加安装包（Android 等）
    links = []
    for f in installers[1:]:
        asset = resolve_asset(releases, f.get("tag", ""), f["name"])
        if asset is None:
            missing.append(f'{product["name"]} → {f["name"]}')
            continue
        links.append(
            f'<button type="button" class="asset-link" data-download="{esc(product["id"])}" '
            f'data-asset="{esc(f["name"])}" data-url="{esc(asset["url"])}" '
            f'data-size="{asset["size"]}" data-sha="{esc(asset.get("sha256", ""))}">'
            f'{ICON_DOWNLOAD}<span>{esc(f.get("label", "安装包"))} '
            f'<span class="sz">{esc(human_size(asset["size"]))}</span></span></button>'
        )

    for f in docs:
        asset = resolve_asset(releases, f.get("tag", ""), f["name"])
        if asset is None:
            missing.append(f'{product["name"]} → {f["name"]}')
            continue
        links.append(
            f'<a class="asset-link" href="{esc(asset["url"])}" download="{esc(f["name"])}">'
            f'{ICON_DOC}<span>{esc(f.get("label", "说明文档"))} '
            f'<span class="sz">{esc(human_size(asset["size"]))}</span></span></a>'
        )

    link_row = f'<div class="link-row">{"".join(links)}</div>' if links else ""

    # 分卷：主安装包被切成多片时，卡片上给一个折叠面板
    split_block = ""
    if primary and primary.get("parts"):
        parts = resolve_parts(releases, primary.get("tag", ""), primary["name"], int(primary["parts"]))
        if parts:
            rows = "".join(
                f'<a class="part-row" href="{esc(a["url"])}" download="{esc(a["name"])}">'
                f'<span class="part-idx">part{i:02d}</span>'
                f'<span class="part-name">{esc(a["name"])}</span>'
                f'<span class="part-size">{esc(human_size(a["size"]))}</span>'
                f'<span class="part-get">下载</span></a>'
                for i, a in enumerate(parts, 1)
            )
            split_block = (
                '<details class="split">'
                f'<summary><span>分卷下载</span>'
                f'<em>{len(parts)} 卷 · {esc(human_size(sum(a["size"] for a in parts)))}</em></summary>'
                f'<div class="split-list">{rows}</div>'
                f'<p class="split-tip">{esc(product.get("splitTip", ""))}</p>'
                "</details>"
            )

    total = sum(
        (resolve_asset(releases, f.get("tag", ""), f["name"]) or {}).get("size", 0)
        for f in files
    )

    feats = "".join(f"<li>{esc(x)}</li>" for x in product.get("highlights", [])[:4])
    badge_html = f'<span class="badge">{esc(badge)}</span>' if badge else ""

    search_text = " ".join([
        product["name"], product.get("en", ""), product.get("tagline", ""),
        product.get("summary", ""), " ".join(product.get("highlights", [])),
        " ".join(f.get("name", "") for f in files),
    ]).lower()

    return f"""          <article class="app-card" id="{esc(product['id'])}" data-cat="{esc(product.get('cat', 'tool'))}"
                   data-text="{esc(search_text)}"
                   style="--accent:{esc(accent)};--accent-ink:{esc(accent_ink)}">
            <div class="card-head">
              <div class="app-icon">
                <img src="{esc(product['icon'])}" alt="{esc(product['name'])} 图标" width="128" height="128" decoding="async">
              </div>
              <div class="card-head-right">
                <span class="app-index">{index:02d}</span>
                {badge_html}
              </div>
            </div>
            <div class="card-body">
              <h3>{esc(product['name'])}</h3>
              <p class="en">{esc(product.get('en', ''))}</p>
              <p class="tagline">{esc(product.get('tagline', ''))}</p>
              <p class="summary">{esc(product.get('summary', ''))}</p>
              <ul class="feats">{feats}</ul>
              <dl class="specs">
                <div><dt>版本</dt><dd>{esc(product.get('version', '-'))}</dd></div>
                <div><dt>平台</dt><dd>{esc(product.get('platform', 'Windows'))}</dd></div>
                <div><dt>体积</dt><dd>{esc(human_size(total) if total else '-')}</dd></div>
              </dl>
            </div>
            <div class="card-foot">
              {button}
              {split_block}
              {link_row}
            </div>
          </article>"""


def build_catalog(cfg: dict, releases: dict) -> dict:
    out = {
        "format": 1,
        "repo": cfg["repo"],
        "generatedAt": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "products": [],
    }
    for p in cfg["products"]:
        files = []
        for f in p["files"]:
            asset = resolve_asset(releases, f.get("tag", ""), f["name"])
            if not asset:
                continue
            files.append({
                "kind": f.get("kind", "doc"),
                "label": f.get("label", ""),
                "name": f["name"],
                "size": asset["size"],
                "sha256": asset.get("sha256", ""),
                "url": asset["url"],
                "platform": f.get("platform", p.get("platform", "Windows")),
                "arch": f.get("arch", p.get("arch", "")),
            })
        out["products"].append({
            "id": p["id"],
            "name": p["name"],
            "en": p.get("en", ""),
            "version": p.get("version", ""),
            "category": p.get("cat", "tool"),
            "tagline": p.get("tagline", ""),
            "summary": p.get("summary", ""),
            "files": files,
        })
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只校验，不写文件")
    args = ap.parse_args()

    cfg = load_json(PRODUCTS, {"products": []})
    releases = load_json(RELEASES, {"releases": {}})
    mirrors = load_json(MIRRORS, {"prefixes": []})
    with open(TEMPLATE, encoding="utf-8") as fh:
        template = fh.read()

    missing: list[str] = []
    cards = [build_card(i + 1, p, releases, missing) for i, p in enumerate(cfg["products"])]

    counts = {c["id"]: 0 for c in cfg.get("categories", [])}
    counts["all"] = len(cfg["products"])
    for p in cfg["products"]:
        cat = p.get("cat", "tool")
        counts[cat] = counts.get(cat, 0) + 1

    chips = "".join(
        f'<button class="chip" type="button" data-cat="{esc(c["id"])}" '
        f'aria-pressed="{"true" if c["id"] == "all" else "false"}">'
        f'{esc(c["label"])} <em>{counts.get(c["id"], 0)}</em></button>'
        for c in cfg.get("categories", [])
        if c["id"] == "all" or counts.get(c["id"], 0) > 0
    )

    installers = [
        (p, f) for p in cfg["products"] for f in p["files"] if f.get("kind") == "installer"
    ]
    installer_total = sum(
        (resolve_asset(releases, f.get("tag", ""), f["name"]) or {}).get("size", 0)
        for _p, f in installers
    )

    catalog = build_catalog(cfg, releases)

    page = template
    page = page.replace("{{CARDS}}", "\n".join(cards))
    page = page.replace("{{CHIPS}}", chips)
    page = page.replace("{{PRODUCT_COUNT}}", str(len(cfg["products"])))
    page = page.replace("{{ASSET_COUNT}}", str(len(installers)))
    page = page.replace("{{TOTAL_SIZE}}", human_size(installer_total))
    page = page.replace("{{BUILD_DATE}}", dt.date.today().isoformat())
    page = page.replace("{{REPO}}", cfg["repo"])
    page = page.replace("{{SITE_URL}}", cfg.get("siteUrl", ""))
    page = page.replace("{{SITE_NAME}}", cfg.get("siteName", "软件下载中心"))
    page = page.replace("{{SITE_SHORT}}", cfg.get("siteShort", "下载中心"))
    page = page.replace("{{MIRROR_JSON}}", json.dumps(mirrors.get("prefixes", []), ensure_ascii=False, separators=(",", ":")))
    page = page.replace("{{CATALOG_JSON}}", json.dumps(catalog, ensure_ascii=False, separators=(",", ":")))

    leftover = [seg.split("}}")[0] + "}}" for seg in page.split("{{")[1:] if "}}" in seg]
    if leftover:
        print("模板占位符未替换：" + ", ".join(sorted(set(leftover))), file=sys.stderr)
        return 2

    print(f"产品 {len(cfg['products'])} 款 / 安装包 {len(installers)} 个 / 合计 {human_size(installer_total)}")
    if missing:
        print("尚未上传：", file=sys.stderr)
        for m in missing:
            print("  - " + m, file=sys.stderr)

    if args.check:
        return 1 if missing else 0

    tmp = OUTPUT + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(page)
    os.replace(tmp, OUTPUT)

    with open(CATALOG, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(catalog, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    print("已写入 " + OUTPUT)
    print("已写入 " + CATALOG)
    return 0


if __name__ == "__main__":
    sys.exit(main())
