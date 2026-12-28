#!/usr/bin/env python3
"""
fetch_subs.py
1. 抓取 README.md 中所有订阅链接并去重
2. 并发检测每个链接是否能获取到节点配置
3. 可用的链接写入 sub-urls.txt
"""

import asyncio
import re
import sys
from urllib.parse import urlparse

import aiohttp

# ── 配置 ──────────────────────────────────────────────
README_URL = (
    "https://raw.githubusercontent.com/"
    "mehdirzfx/v2ray-sub/refs/heads/main/README.md"
)
OUTPUT_FILE = "sub-urls.txt"
CONCURRENCY = 20          # 并发检测数
REQUEST_TIMEOUT = 15      # 单个请求超时（秒）
# 订阅链接常见协议 / 关键字
SUB_PATTERNS = [
    r'https?://[^\s<>"\')\]]+',           # 通用 http(s) URL
]
# 疑似订阅链接的关键词（URL 中包含任一即认为是订阅）
SUB_KEYWORDS = re.compile(
    r'(sub|subscribe|subscription|v2ray|clash|trojan|ss|ssr|'
    r'vmess|vless|hysteria|hy2|tuic|wireguard|sing-box|meta)',
    re.IGNORECASE,
)
# 明显不是订阅链接的后缀（图片、文档等）
EXCLUDE_SUFFIX = re.compile(
    r'\.(png|jpe?g|gif|svg|ico|css|js|html?|pdf|docx?|xlsx?|zip|'
    rar|7z|tar|gz|mp3|mp4|webp)(\?|$)',
    re.IGNORECASE,
)
# ──────────────────────────────────────────────────────


def fetch_and_dedup(text: str) -> list[str]:
    """从文本中提取 URL，过滤并去重，保留顺序。"""
    seen: set[str] = set()
    results: list[str] = []
    for pattern in SUB_PATTERNS:
        for raw in re.findall(pattern, text):
            url = raw.rstrip('.,;')
            if url in seen:
                continue
            if EXCLUDE_SUFFIX.search(url):
                continue
            # 必须是订阅相关链接
            if not SUB_KEYWORDS.search(url):
                continue
            seen.add(url)
            results.append(url)
    return results


async def check_subscription(
    session: aiohttp.ClientSession,
    url: str,
    sem: asyncio.Semaphore,
) -> tuple[str, bool, str]:
    """检测单个订阅链接是否可获取节点配置。"""
    headers = {
        "User-Agent": "Clash/1.0 (GitHub Action Sub Checker)",
        "Accept": "*/*",
    }
    async with sem:
        for attempt in range(2):  # 最多重试 1 次
            try:
                async with session.get(
                    url,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
                    allow_redirects=True,
                    ssl=False,
                ) as resp:
                    if resp.status != 200:
                        return url, False, f"HTTP {resp.status}"
                    body = await resp.read()
                    # 订阅内容一般不会太大（<10MB）也不会太小（>50B）
                    if len(body) < 50:
                        return url, False, "body too small"
                    if len(body) > 10 * 1024 * 1024:
                        return url, False, "body too large"
                    # 检查是否是 base64 编码的节点列表或 YAML/JSON 配置
                    text = body[:2048].decode("utf-8", errors="ignore")
                    # 常见订阅格式特征
                    indicators = [
                        "vmess://", "vless://", "trojan://", "ss://", "ssr://",
                        "hysteria://", "hysteria2://", "hy2://", "tuic://",
                        "proxies:", "proxy-groups:", "outbounds", "servers",
                        "mixed-port", "port:", "GENERAL", "START",  # clash/元 surfer
                    ]
                    lower = text.lower()
                    # base64 解码后检查
                    import base64
                    decoded = ""
                    try:
                        decoded = base64.b64decode(body[:4096]).decode(
                            "utf-8", errors="ignore"
                        )
                    except Exception:
                        pass
                    combined = (text + "\n" + decoded).lower()
                    if any(ind.lower() in combined for ind in indicators):
                        return url, True, "OK"
                    # 也可能是纯文本节点列表（每行一个协议链接）
                    if re.search(
                        r'(vmess|vless|trojan|ss|ssr)://', combined
                    ):
                        return url, True, "OK"
                    return url, False, "no node indicators found"
            except asyncio.TimeoutError:
                if attempt == 1:
                    return url, False, "timeout"
            except Exception as exc:
                if attempt == 1:
                    return url, False, str(exc)
        return url, False, "failed after retry"


async def validate_all(urls: list[str]) -> list[str]:
    """并发检测所有链接，返回可用列表。"""
    sem = asyncio.Semaphore(CONCURRENCY)
    connector = aiohttp.TCPConnector(limit=CONCURRENCY, ssl=False)
    valid: list[str] = []
    async with aiohttp.ClientSession(connector=connector) as session:
        tasks = [check_subscription(session, u, sem) for u in urls]
        results = await asyncio.gather(*tasks, return_exceptions=True)
    for item in results:
        if isinstance(item, Exception):
            print(f"  [ERROR] {item}")
            continue
        url, ok, reason = item
        status = "✓" if ok else "✗"
        print(f"  {status} {url}  ({reason})")
        if ok:
            valid.append(url)
    return valid


async def main() -> int:
    print("=" * 60)
    print("Step 1: Fetching README.md ...")
    print("=" * 60)
    async with aiohttp.ClientSession() as session:
        async with session.get(
            README_URL,
            timeout=aiohttp.ClientTimeout(total=30),
            ssl=False,
        ) as resp:
            if resp.status != 200:
                print(f"Failed to fetch README: HTTP {resp.status}")
                return 1
            text = await resp.text()

    urls = fetch_and_dedup(text)
    print(f"\nFound {len(urls)} unique candidate URLs after dedup:\n")
    for u in urls:
        print(f"  - {u}")

    if not urls:
        print("\nNo candidate URLs found. Nothing to do.")
        # 仍然写出空文件，避免流程报错
        open(OUTPUT_FILE, "w", encoding="utf-8").write("")
        return 0

    print("\n" + "=" * 60)
    print(f"Step 2: Validating {len(urls)} subscriptions ...")
    print("=" * 60)
    valid = await validate_all(urls)

    print("\n" + "=" * 60)
    print(f"Step 3: Writing {len(valid)} valid URLs to {OUTPUT_FILE}")
    print("=" * 60)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write("# 可用订阅链接 (自动更新)\n")
        f.write(f"# 更新时间: {__import__('datetime').datetime.utcnow().isoformat()}Z\n")
        f.write(f"# 共 {len(valid)} 条\n\n")
        for u in valid:
            f.write(u + "\n")

    print("\nDone!")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
