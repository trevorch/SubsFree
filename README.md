# 订阅链接自动抓取与检测

## 文件结构

```
.github/workflows/fetch-subs.yml   # GitHub Action 工作流
scripts/fetch_subs.py             # 核心 Python 脚本
sub-urls.txt                      # 输出：可用的订阅链接（自动生成）
```

## 工作流程

1. **抓取** `https://raw.githubusercontent.com/mehdirzfx/v2ray-sub/refs/heads/main/README.md`
2. **提取** 所有 URL → 过滤出疑似订阅链接 → 去重
3. **并发检测** 每个链接是否能返回节点配置（支持 vmess/vless/trojan/ss/clash 等格式）
4. **写入** 可用链接到 `sub-urls.txt`
5. **提交** 变更回仓库

## 触发方式

- **定时**：每天 UTC 00:00（北京时间 08:00）
- **手动**：在仓库 Actions 页面点击 "Run workflow"

## 可调参数（脚本顶部）

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `CONCURRENCY` | 20 | 并发检测数 |
| `REQUEST_TIMEOUT` | 15 | 单请求超时(秒) |

## 本地测试

```bash
pip install aiohttp
python scripts/fetch_subs.py
```
