#!/usr/bin/env python3
"""抓取订阅链接列表，写入 sub-urls.txt。

提取规则与 https://mehdirzfx.github.io/v2ray-sub/sub-checker/ 页面一致：
读取 README.md -> 取所有 ``` 代码块内的行 -> 去掉 # 之后的部分
-> 只保留 http(s) 链接 -> 按出现顺序去重。
"""
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

README_URL = "https://raw.githubusercontent.com/mehdirzfx/v2ray-sub/main/README.md"
OUTPUT = Path(os.environ.get("OUTPUT", "sub-urls.txt"))

BLOCK_RE = re.compile(r"```[^\n]*\n(.*?)```", re.S)
URL_RE = re.compile(r"https?://\S+")


def fetch(url: str, retries: int = 3) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "sub-urls-fetcher/1.0"})
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read().decode("utf-8")
        except Exception as exc:
            if attempt == retries:
                raise
            print(f"第 {attempt} 次抓取失败：{exc}，稍后重试", file=sys.stderr)
            time.sleep(5 * attempt)


def parse_readme(markdown: str) -> list[str]:
    urls = {}  # dict 保持插入顺序，用于去重
    for block in BLOCK_RE.findall(markdown):
        for line in block.split("\n"):
            url = line.strip().split("#")[0]
            if URL_RE.fullmatch(url):
                urls[url] = None
    return list(urls)


def main() -> None:
    urls = parse_readme(fetch(README_URL))
    if not urls:
        # 上游格式变化时报错退出，避免用空内容覆盖旧结果
        sys.exit("未提取到任何链接，保留原文件")
    OUTPUT.write_text("\n".join(urls) + "\n", encoding="utf-8", newline="\n")
    print(f"已写入 {len(urls)} 条链接到 {OUTPUT}")


if __name__ == "__main__":
    main()
