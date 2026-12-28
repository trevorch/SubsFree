#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓取多个订阅页的所有链接 -> 合并去重 -> 写 sub-urls.txt"""

import asyncio
import os
import re
import sys

import aiohttp

# ---------- 源页面列表：任意增删，单个源失败不影响其他源 ----------
SOURCE_URLS = [
    "https://raw.githubusercontent.com/mehdirzfx/v2ray-sub/refs/heads/main/README.md",
    "https://raw.githubusercontent.com/sinspired/airport/main/subs/merged/col.txt",
    "https://raw.githubusercontent.com/sinspired/airport/main/subs/merged/cm.txt",
    "https://raw.githubusercontent.com/sinspired/airport/main/subs/merged/scan.txt",
]

OUTPUT_FILE = "sub-urls.txt"

# ---------- 正则：统一 raw string + 双引号，内部不含双引号 ----------
URL_RE = re.compile(r"https?://[^\s\)\]\>\<\"'`]+")

BAD_EXT_RE = re.compile(
    r"\.(png|jpg|jpeg|gif|svg|ico|webp|bmp|tiff"
    r"|zip|rar|7z|tar|gz|bz2|xz"
    r"|mp3|mp4|avi|mkv|mov|flac|wav)"
    r"(?:[?#].*)?$",
    re.IGNORECASE,
)

GOOD_HINT_RE = re.compile(
    r"(sub|subscribe|subscription|v2ray|v2rayng|clash|shadowrocket"
    r"|trojan|vmess|vless|ssr?|ssd|hysteria|sing-box|surge|quantumult)",
    re.IGNORECASE,
)

# 完整的 <a ...>...</a>（含内部文本），以及未闭合的孤立 <a ...>
ANCHOR_PAIR_RE = re.compile(r"<a\b[^>]*>.*?</a\s*>", re.IGNORECASE | re.DOTALL)
ANCHOR_OPEN_RE = re.compile(r"<a\b[^>]*>", re.IGNORECASE)


def strip_anchors(page: str) -> str:
    """删除所有 a 标签及其内容，避免 href 值与锚文本被当作订阅链接"""
    page = ANCHOR_PAIR_RE.sub(" ", page)
    page = ANCHOR_OPEN_RE.sub(" ", page)
    return page


def extract_urls(page: str):
    """从单个页面提取链接，保持出现顺序去重"""
    page = strip_anchors(page)
    seen, out = set(), []
    for m in URL_RE.finditer(page):
        u = m.group(0).rstrip(".,;:!?)]}>\"'")
        if BAD_EXT_RE.search(u):
            continue
        if not GOOD_HINT_RE.search(u):
            continue
        key = u.rstrip("/")
        if key in seen:
            continue
        seen.add(key)
        out.append(u)
    return out


def merge_unique(lists):
    """跨源合并去重，保持首次出现顺序"""
    seen, out = set(), []
    for lst in lists:
        for u in lst:
            key = u.rstrip("/")
            if key in seen:
                continue
            seen.add(key)
            out.append(u)
    return out


async def fetch_source(session: aiohttp.ClientSession, url: str) -> str:
    """抓取单个源页面，失败返回空串（不抛异常，保证其他源继续）"""
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=60)) as r:
            if r.status != 200:
                print(f"[!] 源返回 HTTP {r.status}: {url}")
                return ""
            return await r.text()
    except Exception as e:
        print(f"[!] 源抓取失败: {url} ({type(e).__name__}: {e})")
        return ""


def load_old_urls():
    if not os.path.exists(OUTPUT_FILE):
        return []
    with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
        return [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]


def write_output(urls):
    """链接集合未变化则不写文件，避免无意义 commit"""
    if load_old_urls() == urls:
        print("[=] 结果无变化，跳过写入")
        return
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(urls) + "\n")
    print(f"[+] 已写入 {len(urls)} 条到 {OUTPUT_FILE}")


async def main():
    async with aiohttp.ClientSession() as session:
        print(f"[*] 待抓取源数量: {len(SOURCE_URLS)}")
        pages = await asyncio.gather(*(fetch_source(session, u) for u in SOURCE_URLS))

    per_source = []
    for src, page in zip(SOURCE_URLS, pages):
        got = extract_urls(page) if page else []
        print(f"[*] {src} -> 候选 {len(got)} 条")
        per_source.append(got)

    urls = merge_unique(per_source)
    print(f"[*] 合并去重后共 {len(urls)} 条")
    write_output(urls)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:
        print(f"[!] 运行失败: {e}", file=sys.stderr)
        sys.exit(1)
