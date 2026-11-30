# blinky（独立分支）

Baltic Host（blinky.baltichost.online）续期相关的代码。本分支只放这一个站点。

- `blinky_probe.py`：登录探针，抓面板页面与站点 JS，找续期/启动接口。
- 运行入口在 main 分支：`.github/workflows/blinky_probe.yml`（checkout `ref: blinky`）。
- 凭据走 secrets：`BLINKY_USER`、`BLINKY_PASS`（不写进代码）。

- `blinky_renew.py`：每四天检查，临近到期或上次失败时每六小时兜底；实际到期推进后才认定续期成功。
- 正式工作流在 main：`.github/workflows/blinky_renew.yml`，最长 15 分钟。
- `BLINKY_SUBSCRIPTION_URL` 是用户授权的 Blinky 专用住宅节点订阅 Secret，直连被风控后动态读取；不会将订阅或节点写进仓库。未配置时才使用旧 `BLINKY_VLESS_URL`。
- 2026-11-30 实测该订阅出口为波兰，但站点对直连和波兰出口仍返回 HTTP 403；脚本未能登录，不代表续期成功。
- 电源状态未知不盲目发送启动；自测 `python -m unittest test_blinky`。
