"""把站点的 URL 主动推给 IndexNow（Bing / Yandex / Seznam 共享同一套接口）。

为什么要它：等搜索引擎自己发现新文章，短则几小时长则几周；IndexNow 是主动推送，
提交后通常几分钟到几小时开始抓取。ChatGPT 的搜索用的是 Bing 的索引，所以这条路
对 GEO 比对 SEO 更直接。

用法：
    python3 scripts/indexnow.py                     # 推送 sitemap 里的全部 URL
    python3 scripts/indexnow.py --only <url> [...]  # 只推指定的几个
    python3 scripts/indexnow.py --dry-run           # 只打印要推什么

前置：站点根必须能访问 <key>.txt（内容就是 key），由 build.py 生成。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
ENDPOINT = "https://api.indexnow.org/indexnow"
SITE = "https://carboncmdr.com"
MAX_BATCH = 10000          # 接口上限
LOC_RE = re.compile(r"<loc>([^<]+)</loc>")


def read_key() -> str:
    """从 build.py 读 INDEXNOW_KEY，避免两处维护同一串字符。

    用正则只取引号里的内容——那一行尾可能带 `# gitleaks:allow …` 注释，
    按等号切再 strip 会把注释一起带进来（踩过一次，IndexNow 报 key 无效）。
    """
    text = (ROOT / "build.py").read_text(encoding="utf-8")
    m = re.search(r'INDEXNOW_KEY\s*=\s*["\']([^"\']+)["\']', text)
    if not m:
        sys.exit("build.py 里找不到 INDEXNOW_KEY")
    return m.group(1)


def sitemap_urls() -> list[str]:
    sm = DOCS / "sitemap.xml"
    if not sm.exists():
        sys.exit("找不到 docs/sitemap.xml，先跑一次 python3 build.py")
    return LOC_RE.findall(sm.read_text(encoding="utf-8"))


def submit(urls: list[str], key: str) -> None:
    payload = {
        "host": SITE.replace("https://", ""),
        "key": key,
        "keyLocation": f"{SITE}/{key}.txt",
        "urlList": urls,
    }
    req = urllib.request.Request(
        ENDPOINT,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json; charset=utf-8",
            # IndexNow 会拒 Python-urllib 的默认 UA（实测 422），必须显式声明
            "User-Agent": "carboncmdr-indexnow/1.0 (+https://carboncmdr.com/)",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            code = resp.status
            body = resp.read().decode("utf-8", "replace")[:400]
    except urllib.error.HTTPError as e:
        code = e.code
        body = e.read().decode("utf-8", "replace")[:400]
    meaning = {
        200: "已接受",
        202: "已接受，等待处理",
        400: "请求格式错误",
        403: "key 校验失败（检查站点根能否访问 <key>.txt）",
        422: "URL 与 host 不匹配，或含有 sitemap 之外的域",
        429: "请求过多，稍后再试",
    }.get(code, "未知状态")
    print(f"HTTP {code} — {meaning}")
    if body:
        print(f"响应：{body}")


def main() -> int:
    ap = argparse.ArgumentParser(description="IndexNow 主动推送")
    ap.add_argument("--only", nargs="+", help="只推这些 URL")
    ap.add_argument("--dry-run", action="store_true", help="只打印不推送")
    args = ap.parse_args()

    key = read_key()
    urls = args.only or sitemap_urls()
    bad = [u for u in urls if not u.startswith(SITE)]
    if bad:
        sys.exit(f"这些 URL 不属于 {SITE}：{bad[:3]}")

    print(f"准备推送 {len(urls)} 个 URL（key {key[:8]}…）")
    if args.dry_run:
        for u in urls[:10]:
            print(" ", u)
        if len(urls) > 10:
            print(f"  …… 另有 {len(urls) - 10} 个")
        return 0

    for i in range(0, len(urls), MAX_BATCH):
        submit(urls[i:i + MAX_BATCH], key)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
