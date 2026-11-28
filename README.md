# Magpie Quota Portal

输入网关 API 密钥，查看供应商账号剩余额度、百分比、积分包、重置/到期时间，以及密钥自身预算。可通过公网或局域网使用，无需 Magpie 管理后台登录。

页面、Python 服务与可选的 Magpie 插件入口组成同一个项目。独立服务安装在 `/opt/magpie-quota-portal/`，由 systemd 启动；Magpie 官方升级、插件宿主重启或退出管理后台均不会覆盖或关闭它。网关 API 本身仍需在线。

## 设计

- 公开页面 `/quota/`，查询 API 仅接受访客的 `Authorization: Bearer ...`。不使用管理账号、管理 Cookie 或服务器主密钥。
- 使用 HTTPS 公网网关的 `/v1/magpie/limit` 和 `/v1/magpie/quotas`，保留上游权限控制。没有查看供应商额度权限的密钥只显示自己的预算和权限提示。
- **不要把上游改成本机免鉴权接口。** Magpie 对本机请求有信任规则，错误密钥也可能获得 200；服务会拒绝没有具名密钥身份的响应，并默认强制 HTTPS 上游。
- 不保存密钥到文件、日志、Cookie、localStorage 或 sessionStorage；密钥只在当前输入框和查询内存中暂存，清除按钮会移除输入和结果。禁止上游重定向，不允许访问任意代理 URL。
- `remaining` 是百分比，积分余额按 `limit - amount` 计算。总额汇总仅计算各账号的主额度，不重复加入子积分包；不同单位分开汇总。
- 仅绑定 `127.0.0.1:3480`，对外访问通过已有反向代理。服务器不记录请求日志；反向代理也不应记录 Authorization。

## 部署到 Linux 路由器

依赖 Python 3.10+、systemd、Nginx，无第三方 Python 或 npm 依赖。

```sh
git clone https://github.com/wxl3577/magpie-quota-portal.git
cd magpie-quota-portal
sudo sh deploy/install.sh https://gateway.example.com 'https://gateway.example.com,http://192.168.1.250:3430'
```

把 `deploy/nginx-locations.conf` 复制到独立配置文件，在原管理站点的 `server {}` 内 include，然后运行 Nginx 配置检查并 reload。该文件**只**对 `/quota`、`/quota/` 关闭管理 Basic Auth，其余管理路径保持原保护。不要把代理中的管理 Cookie 转发给查询服务。

如果上层 Cloudflare Access 或其他反向代理保护了整个域名，也需仅对 `/quota/*` 配置公开访问规则；不要取消管理后台的保护。现有 `/v1/*` 的密钥鉴权应保持。

访问 `https://gateway.example.com/quota/` 或 `http://192.168.1.250:3430/quota/`，输入具名网关密钥。

## 可选 Magpie 插件入口

先安装上面的独立服务，再执行：

```sh
magpie plugin add github:wxl3577/magpie-quota-portal
```

在 Magpie 菜单中打开 **密钥额度查询**。插件使用官方 `magpie.page.service`，固定连接本机 3480 端口；它本身不创建 HTTP 服务，避免新旧插件宿主抢占端口。公共 `/quota/` 入口独立于插件、管理登录和插件是否启用。

管理代理如果拦截沙箱的 `Origin: null`，插件入口的查询还需针对 `GET/OPTIONS /_magpie/plugin/<页面令牌>/_magpie/service/api/query` 增加精确例外。仅该只读 API 可返回 `Access-Control-Allow-Origin: null`，并且每次都必须携带访客 Bearer 密钥；不要允许其他管理 API 或凭 Cookie 查询。

如果管理代理会清空 `Authorization`，或其 Basic Auth 与访客 Bearer 冲突，使用 `deploy/nginx-plugin-query.conf.example`：把 `PAGE_TOKEN` 替换成插件 iframe 地址中的 32 位页面标识，并 include 到同一个 server。它将这一个查询路径直接转发到独立服务，保留访客 Bearer、移除 Cookie。不要对整个插件目录取消管理鉴权。沙箱来源的防护例外也应限制到此页面标识、GET/OPTIONS 和精确的 `/api/query` 路径。

页面的点击和 Enter 查询不依赖表单提交，兼容 Magpie 的 `sandbox allow-scripts` 限制。

## 升级与回滚

更新本仓库后重新运行安装命令，安装器创建新的 release 并切换 `current` 链接。旧 release 保留，可以将 `current` 指回旧版本并重启 `magpie-quota-portal` 服务。反向代理 include 和 `/etc/magpie-quota-portal.env` 在 Magpie 安装目录之外。

## 本地验证

```sh
python -m unittest discover -s tests -v
node --check web/app.js
```

后台配置项：`PORTAL_GATEWAY_URL`（必填 HTTPS origin）、`PORTAL_ALLOWED_ORIGINS`（逗号分隔）、`PORTAL_PORT`（默认 3480）。真实密钥和账号数据不要加入仓库。
