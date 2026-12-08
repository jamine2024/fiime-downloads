<div align="center">

# 数序星软件下载中心

安装包托管在 GitHub Release，页面按你的网络现场测速，自动挑一条最快的国内加速线路。

[![Downloads](https://img.shields.io/badge/download-page-2F6BFF?style=flat-square)](https://jamine2024.github.io/fiime-downloads/)
[![Release](https://img.shields.io/github/v/release/jamine2024/fiime-downloads?style=flat-square&color=4D6BFE&label=release)](../../releases/latest)
[![License](https://img.shields.io/badge/license-MIT-blue?style=flat-square)](LICENSE)

**[打开下载页](https://jamine2024.github.io/fiime-downloads/)** · **[全部 Release](../../releases)** · **[catalog.json](data/catalog.json)**

</div>

---

## 收录的产品

| 产品 | 版本 | 平台 | 说明 |
| --- | --- | --- | --- |
| 圆桌AI | 0.1.0 | Windows x64 | 五个角色多轮辩论，结论落本地 SQLite |
| IM客服 | 1.1.0+11 | Windows x64 / Android arm64 | 微信生态智能客服，知识库 + 转人工 |
| IP爆款大师 | 1.0.37 | Windows x64 | 数字人短视频七步流水线（内部构建） |
| Manta配音助手 | 0.1.0 | Windows x64 | 本地 LongCat-AudioDiT-1B 批量配音，免安装 |
| Manta视频下载助手 | 25.12.3 | Windows x64 | 七平台图集与视频批量下载 |
| MantaAI 画布 OS | 1.0.27 | Windows x64 | 总控台 + 账号矩阵 + 可视化工作流 |
| OKB 知识库 | 0.3.0 | Windows x64 | 企业文档知识库，回答带原文引用 |
| FiimeTTS | 1.0.0 | Windows x64 | 文字转语音，预设 / 克隆 / 声音设计 |

## 下载线路

站点不托管安装包本体。所有下载都指向 `github.com/.../releases/download/...`，页面在打开下载抽屉时并发探测 20 条加速前缀：

```
https://ghfast.top/https://github.com/jamine2024/fiime-downloads/releases/download/v0.1.0/FiimeAI-Roundtable_0.1.0_x64-setup.exe
```

探测只发 `Range: bytes=0-65535`，读 64 KB 就算吞吐，不消耗完整流量。6.5 秒窗口内取最快的一条；全部失败则回落 GitHub 直连。选过的线路记在 `localStorage`，下次优先用。

节点名单在 [`data/mirrors.json`](data/mirrors.json)，页面构建时内联进 HTML，静态托管也能用。

## 目录

```
.
├─ index.html                生成产物（Pages 入口）
├─ data/
│  ├─ products.json          产品清单：唯一数据源
│  ├─ mirrors.json           加速前缀候选
│  ├─ releases.json          上传后回填的资产索引（URL / 体积 / SHA-256）
│  └─ catalog.json           机器可读的产品目录（构建产物）
├─ assets/icons/             卡片图标
├─ tools/
│  ├─ build.py               清单 + 资产索引 → index.html / catalog.json
│  ├─ publish.py             上传到 GitHub Release（自动切分 >1.9 GB 的文件）
│  ├─ mirrors.py             加速节点体检
│  └─ template.html          页面骨架
└─ .github/workflows/pages.yml
```

## 发布一个新版本

1. 改 `data/products.json`：版本号、`files[].name`、`files[].tag`、`files[].local`（本地归档相对路径）。
2. 上传：

```bash
export GH_TOKEN=ghp_xxx
python tools/publish.py --only manta-voice
```

单文件超过 1.9 GB 会自动按 1600 MB 切片，资产名带 `.partNN`；已存在的同名同大小资产跳过，可重复执行。

3. 重建页面：

```bash
python tools/build.py
git add -A && git commit -m "release: manta-voice 0.1.0" && git push
```

Pages 会在 push 后自动重建。

## 本地预览

```bash
python -m http.server 8000
# 打开 http://127.0.0.1:8000/
```

直接用 `file://` 打开也能渲染，但测速阶段的 `fetch` 会被浏览器按跨域拦掉，抽屉里会显示「加速节点均不可用，已回落到 GitHub 直连」——这是预期行为，用 http 起服务即可正常测速。

## 校验

每个资产上传时边读边算 SHA-256，写在 `data/releases.json` 与 `data/catalog.json` 里，页面抽屉里可直接复制。

```powershell
Get-FileHash .\FiimeAI-Roundtable_0.1.0_x64-setup.exe -Algorithm SHA256
```

```bash
sha256sum FiimeAI-Roundtable_0.1.0_x64-setup.exe
```

## 说明

- 单个 Release 资产上限 2 GiB，单 Release 最多 1000 个资产；超限文件由 `publish.py` 切分。
- 仓库公开，仅存放安装包与说明文档，不含源码。
- 本项目代码以 MIT 发布，见 [LICENSE](LICENSE)。

---

交流群 1121243020 ｜ 中转站 pursueray.cn ｜ 官网 https://aaaa.yiye.pw/ ｜ 本项目完全免费
