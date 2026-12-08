# balkanpro

BalkanPro（balkanpro.rs）Discord Free 服务保活（service 37）。

- 规则：到期前 24h 内才可续：`POST /services/{id}/renew`；太早返回
  `422 free_renew_too_early`（unlock_at = 到期前 24h）。续期成功 +4 天。
- workflow 在 main：`.github/workflows/balkanpro_keepalive.yml`（每日 10:55 UTC）。
- 全站 Cloudflare 盾：Playwright 真浏览器过挑战 → 登录 → 页面内 fetch 续期。
- secrets：`BALKANPRO_EMAIL` / `BALKANPRO_PASSWORD`（+可选 `BALKANPRO_SERVICE_ID`）。
