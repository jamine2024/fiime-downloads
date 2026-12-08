import json, os, urllib.request, sys
sys.stdout.reconfigure(encoding="utf-8")
tok=open(os.path.expandvars(r"%TEMP%\gh_tok.txt")).read().strip()
req=urllib.request.Request("https://api.github.com/repos/jamine2024/fiime-downloads/releases?per_page=50",
    headers={"Authorization":f"token {tok}","User-Agent":"codex","Accept":"application/vnd.github+json"})
for r in json.load(urllib.request.urlopen(req, timeout=40)):
    print(f'{r["tag_name"]:<14} id={r["id"]:<12} assets={len(r["assets"]):<3} ' +
          ", ".join(f'{a["name"]}({a["size"]/1024**2:.0f}MB)' for a in r["assets"]))
