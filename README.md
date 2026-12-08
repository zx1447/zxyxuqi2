# SkyCastle AFK 与服务器续期

代码在 `skycastle` 分支，工作流在 main 的 `.github/workflows/skycastle_afk.yml`；使用 `SC_DISCORD_TOKEN` 登录，默认纯 HTTP 直连。原有 cron 和挂机节奏不变。

## AFK

`POST /api/user/billingafk/start` 后，每 65 秒 `POST /api/user/billingafk/work`。站点返回 0.1 credit/分钟，work 最小间隔 60 秒。2026-11-25 的 Actions 实际记录显示余额从 9 增加到 10，不只是 HTTP 200。工作流单轮原有设置为 14 分钟。

## 续期与电源

- `GET /api/user/billingresourcesnewservers/renewals` 列出服务器与续期窗口。
- 用户抓包：`POST /api/user/billingresourcesnewservers/renewals/{id}`。
- 对所有返回的服务器，只有到期不超过 48 小时且 `can_renew` 为 true 才请求续期；日期按站点当前观察到的 UTC 解析。失败不会自动重试扣费；续期后重新读取续期列表并检查到期时间确实延后，否则整轮标记失败。
- 每台服务器均检查 `/api/user/servers/{uuidShort}/resources`，未处于 running/starting 时请求 `/power/start`，再复查状态；即使续期失败也尝试启动。
- 2026-11-26 00:05 UTC 用户手动续期后，531 到期变为 11-29 00:05:01，续期窗口 11-27 12:05:01 开启，耗费 1 credit，期限 3 天。00:08 UTC 查询为 running。
- **自动续期 POST 在窗口关闭时无法实测**；目前请求体为空，尚未由浏览器请求体或真实自动续期验证。首次符合窗口运行时须查看日志，若未推进到期时间会标记失败。
- GitHub Actions 定时触发存在延迟，不保证恰好到窗口即运行。`--probe` 仅读信息，不续期、不启动、不挂机。

## 每日三轮 AFK（长时任务）

- main 中定时 `41 1,9,17 * * *`（UTC），各次间隔 8 小时。单轮最多 185 分钟，给 65 秒心跳的执行耗时留余量；无自派发或接力。
- 按站点返回的每日 credits、会话数、时长检查限额；状态缺失/格式异常、心跳失败时停止并报告失败。运行中每次心跳后重新读取 credits/时长，达到限额即停止；收益以站点实际返回为准。
- 用户要求尽量挂满，但收益计量、站点重置时间、服务器限制、GitHub 排队或中断都可能导致达不到上限；不能保证每天挂满。每轮开头仍检查续期与启动，保留原有规则。
- GitHub 托管 runner 长时间用于挂机可能与 GitHub Actions 的软件项目用途限制冲突，也可能影响账户或配额。
