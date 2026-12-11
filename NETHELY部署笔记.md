# Nethely 部署笔记（zxyxuqi2 nethely 分支）

> 节点「虚拟主机 nethely」面板 id=56，uuid `5f1e7a2b-9c33-4f2b-8e11-3e77a9677300`（沿用）。
> 主记录见本机 `download/Nethely哪吒部署记录.md`，此处为保活分支的快照与状态。

## 2026-12-11 状态

- 09:0x CST 用户已登录 nethely 客户区**激活站点**（30 天不活跃冻结解除）。
- 沙盒实测：FTP `nzdeploy/NzDeploy2026!x@ftp.nethely.hu` 仍 **530**（激活未恢复该密码；主账号/其他组合也 530）→ **需在客户区重置/查看 FTP 密码**，或邮箱完成新设备验证后由代理用文件管理器上传。
- 客户区登录 RPC 已逆向（POST `/server/server.cgi`，`SysManagement.login`），但账号开有**新设备验证**（`result:1` → 邮件 token + `SysManagement.validateUserDeviceToken`）——需要用户点确认邮件。
- web 根当前状态未知（nz_start.php 404：要么文件被清，要么站点未完全恢复）。激活后首次确认以 FTP/文件管理器列表为准。

## 保活（本分支 + main workflow）

- `nethely_keepalive.py`（本分支）：每 20 分钟访问 `http://vip1715.nhely.hu/nz_start.php`（幂等自愈，已在跑则 ALREADY RUNNING）+ 查面板 id56 心跳。
- main 分支 `.github/workflows/nethely_keepalive.yml`：schedule `*/20`，checkout `ref: nethely` 跑上述脚本。schedule 只在默认分支生效，故 workflow 放 main、脚本放本分支。

## 重新部署（二进制丢失时）

1. 客户区拿可用 FTP 密码（nzdeploy / 新密码）
2. 官方 agent v2.4.0（glibc 静态）：`gzip -9` → `split -b 3m`
3. FTP 逐卷上传 web 根（=FTP 根，路径 /var/www/customers/vh-96773/web/home/）
4. 上传 PHP 拼装脚本（拼接→md5 校验→解压→chmod 755）或用客户区文件管理器 fm-upload.cgi
5. 放 `config.yml`（uuid 5f1e7a2b-…，server nz.zxydk1715.dpdns.org:443，tls true）+ 本分支 `nz_start.php`
6. 访问 `nz_start.php` 触发；面板 id56 心跳确认

## config.yml（存档）

```yaml
client_secret: "BFbvpxSlBTUugp3gDzezVKkZ22BV0CeL"
debug: true
disable_auto_update: true
disable_force_update: true
server: "nz.zxydk1715.dpdns.org:443"
tls: true
uuid: 5f1e7a2b-9c33-4f2b-8e11-3e77a9677300
```
