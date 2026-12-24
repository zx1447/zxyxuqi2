# PlayerTick 服务器状态检查

每 4 小时检查指定服务器的实时进程状态：只有 `offline` 发送一次启动信号，`running`、`starting` 和 `stopping` 不发送；未知状态或无法读取时失败，不盲目操作。启动后等待实时状态变为 `running`；超时则报告未验证。服务器正安装或转移时不启动，不重装、不停止、不重启、不续期、不修改配置。面板如报告历史安装失败，会提示；实时状态为 `offline` 时仍按用户要求尝试启动。

配置仓库 Secret `PLAYERTICK_API_KEY` 与仓库 Variable `PLAYERTICK_SERVER_ID`。工作流放在默认分支，代码在 `playertick` 分支。手动触发也会执行检查和必要的启动；`PLAYERTICK_DRY_RUN=1` 可禁止启动（在工作流环境中手动设置）。GitHub 调度不保证准时。请勿将 API key、短时 websocket token 或控制台输出写入仓库和日志。
