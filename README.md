# LismoCloud 免费续期

针对一个指定的免费服务；服务端周期 12 天，以到期剩余不超过 24 小时作为约每 11 天续期的判断（以该站续期后从当前时间重置周期为前提）。每小时检查；GitHub 定时不保证准点，不保证可用。只在价格仍为免费、无增购、周期仍为 12 天时续期；没有创建服务器或启动/关闭操作。

设置仓库 Secrets `LISMO_EMAIL`、`LISMO_PASSWORD`，Repository variable `LISMO_SERVICE_ID`；禁止把凭据写入仓库。把工作流放在默认分支 `.github/workflows/lismo_renew.yml`，并将代码放在独立 `lismocloud` 分支。实际部署前确认对应仓库及 Secrets。请求失败不绕过验证；提交结果未知时应先查面板，避免重复提交。服务商规则可能变化，检查失败会停止。
