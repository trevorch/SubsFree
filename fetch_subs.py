#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓取多个订阅页的所有链接 -> 合并去重 -> 并发探活 -> 写 sub-urls.txt"""

import asyncio
import base64
import os
import re
import sys
from datetime import datetime, timezone

import aiohttp

# ---------- 源页面列表：任意增删，单个源失败不影响其他源 ----------
SOURCE_URLS = [
    "https://raw.githubusercontent.com/mehdirzfx/v2ray-sub/refs/heads/main/README.md",
    "https://raw.githubusercontent.com/sinspired/airport/main/subs/merged/col.txt",
    "https://raw.githubusercontent.com/sinspired/airport/main/subs/merged/cm.txt",
    "https://raw.githubusercontent.com/sinspired/airport/main/subs/merged/scan.txt",
    "https://raw.githubusercontent.com/trevorch/SubsFree/main/sub-urls.txt",
]

OUTPUT_FILE = "sub-urls.txt"

CONCURRENCY = 16
TIMEOUT = 20
RETRY = 1
MAX_BYTES = 512 * 1024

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

NODE_SIGNS = ("vmess://", "vless://", "trojan://", "ss://", "ssr://", "hysteria://", "hy2://")
CLASH_KEYS = ("proxies:", "proxy-groups:", "proxy-providers:")


def extract_urls(page: str):
    """从单个页面提取候选订阅链接，保持出现顺序去重"""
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


def looks_like_subscription(text: str) -> bool:
    if not text or len(text.strip()) < 20:
        return False
    low = text.lower()
    if any(k in low for k in CLASH_KEYS):
        return True
    if any(s in low for s in NODE_SIGNS):
        return True

    # 尝试 base64 订阅
    compact = re.sub(r"\s+", "", text)
    try:
        padded = compact + "=" * (-len(compact) % 4)
        decoded = base64.b64decode(padded, validate=False).decode("utf-8", errors="ignore")
    except Exception:
        return False
    dlow = decoded.lower()
    return any(s in dlow for s in NODE_SIGNS) or any(k in dlow for k in CLASH_KEYS)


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


async def check_one(session: aiohttp.ClientSession, url: str):
    headers = {"User-Agent": "Mozilla/5.0 (compatible; SubChecker/1.0)"}
    for attempt in range(RETRY + 1):
        try:
            timeout = aiohttp.ClientTimeout(total=TIMEOUT)
            async with session.get(url, headers=headers, timeout=timeout,
                                   allow_redirects=True) as resp:
                if resp.status != 200:
                    return None
                raw = await resp.content.read(MAX_BYTES)
                if len(raw) < 20:
                    return None
                if looks_like_subscription(raw.decode("utf-8", errors="ignore")):
                    return url
                return None
        except Exception:
            if attempt >= RETRY:
                return None
            await asyncio.sleep(1)
    return None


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
    #now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    #lines = [f"# updated: {now}", f"# total: {len(urls)}", ""] + urls
    lines = urls
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"[+] 已写入 {len(urls)} 条到 {OUTPUT_FILE}")


async def main():
    # 部分订阅站证书异常，关闭 SSL 校验
    connector = aiohttp.TCPConnector(limit=CONCURRENCY, ssl=False)
    async with aiohttp.ClientSession(connector=connector) as session:
        print(f"[*] 待抓取源数量: {len(SOURCE_URLS)}")
        pages = await asyncio.gather(*(fetch_source(session, u) for u in SOURCE_URLS))

        per_source = []
        for src, page in zip(SOURCE_URLS, pages):
            got = extract_urls(page) if page else []
            print(f"[*] {src} -> 候选 {len(got)} 条")
            per_source.append(got)

        candidates = merge_unique(per_source)
        print(f"[*] 跨源合并去重后候选链接: {len(candidates)}")

        sem = asyncio.Semaphore(CONCURRENCY)

        async def guarded(u):
            async with sem:
                ok = await check_one(session, u)
                print(("[OK] " if ok else "[--] ") + u)
                return ok

        results = await asyncio.gather(*(guarded(u) for u in candidates))

    valid = [u for u in results if u]
    print(f"[*] 可用链接: {len(valid)}")
    write_output(valid)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:
        print(f"[!] 运行失败: {e}", file=sys.stderr)
        sys.exit(1)
