# arcadeservers

ArcadeServers（arcadeservers.com）免费 Minecraft 服保活。

- 平台规则：免费服 30 天内不启动一次 → 警告 → 连世界一起删除。
- `arcade_keepalive.py`：距 lastStop ≥4 天才执行 停止 → 等 2 分钟 → 再启动。
  免费 Intel 池满时平台返回付费 AMD 档（amd_offer），脚本不自动接受。
- workflow 在 main：`.github/workflows/arcade_keepalive.yml`（每日 02:41 UTC + 手动）。
- secrets：`ARCADE_SESSION`（api.arcadeservers.com 的 as_session cookie）、
  `ARCADE_SERVER_ID`（不填则自动挑第一台免费服）。

登录 cookie 过期时（API 401）：浏览器登录 https://arcadeservers.com/tr/login
（Cloudflare Turnstile，需真实浏览器环境），更新 `ARCADE_SESSION` secret。
