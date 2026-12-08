# obsdnhost

ObsdnHost（obsdnhost.com，Paymenter 面板）免费服务保活。

- 登录 = Livewire v4 `auth.login` + 必填 Cloudflare Turnstile（无 token 时
  "The CAPTCHA is required"）→ Playwright 真浏览器登录。
- 登录后进 /services 找 Renew 入口；免费套餐 0 元发票自动支付。
- workflow 在 main：`.github/workflows/obsdnhost_keepalive.yml`（每日 11:20 UTC）。
- secrets：`OBSDN_EMAIL` / `OBSDN_PASSWORD`。
