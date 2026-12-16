# AI HOT 生产部署

示例使用同一台 Linux 主机上的 Docker Compose 和 Nginx。公网只开放 HTTPS，必要时开放 80 用于跳转或签发证书。PostgreSQL 不发布端口；公开 Web、管理 Web、API 仅分别监听宿主机的 `127.0.0.1:3002`、`:3003`、`:8000`。旧部署若直接访问 3002，升级前先配置网关。

公开站提供内容和个人 AI 功能，不开放平台采集、信源管理或共享设置。两个 Web 使用同一 API 和数据库；管理站不是另一套采集实例。API 固定启用 `AIHOT_PUBLIC_MODE=true`，定时采集仅由一个 `worker` 执行。

## 首次配置

1. 在项目根目录从 `.env.example` 新建权限为 600 的 `.env`，不要覆盖已有文件。分别用 `openssl rand -hex 32` 生成独立的 `POSTGRES_PASSWORD` 和 `AIHOT_SECRET_KEY`，不要使用默认值。Compose 自行拼接数据库 URL；示例中的 SQLite 地址只供本地开发。已有数据库须沿用原密码及加密密钥，改环境变量不会重置数据库密码。
2. 将 `CORS_ORIGINS` 和 `AIHOT_PUBLIC_ORIGIN` 设为实际公开站 HTTPS 来源，例如 `https://news.example.com`。后者用于生成事件链接、RSS 和 Skill，留空默认 `http://127.0.0.1:3002`。更换域名后重新创建 API 容器，重新下载本站 Skill。启用管理站时 `AIHOT_ADMIN_ORIGIN` 必须是该精确来源，含非默认端口，不含路径或末尾斜杠。留空禁用管理员登录。
3. 保持 `ALLOW_PRIVATE_SOURCE_URLS=false`。根据需要配置代理、重试和退避。平台 AI、GitHub、知拾的密钥只放在后端配置中，不要填入个人 AI 凭据，也不要把密钥传给 `NEXT_PUBLIC_*`。公网不代理 MCP；如在受信网络使用，设置独立的 `AIHOT_MCP_TOKEN`。

仅公开站：

```sh
docker compose config --quiet
docker compose up -d --build
```

同时启用管理站：

```sh
docker compose --profile admin config --quiet
docker compose --profile admin up -d --build
```

公开站构建参数为 `NEXT_PUBLIC_READ_ONLY=true`、`NEXT_PUBLIC_ADMIN_MODE=false`；管理站相反，Next.js 基础路径为 `/admin`。改动构建参数后必须重新构建。不要把完整的 `docker compose config` 输出贴入工单或日志。

## 同域 HTTPS 网关

以下示例放在 Nginx 的 `http` 中，替换域名及证书路径。需要 `http_auth_request_module`。只部署公开站时，移除所有管理相关 location（含内部校验与跳转），改为 `location ~ ^/admin(?:/|$) { return 404; }`。不要将公开的 `/api/*` 直连后端。

```nginx
limit_req_zone $binary_remote_addr zone=aihot_login:10m rate=10r/m;

server {
    listen 443 ssl;
    server_name news.example.com;
    ssl_certificate     /etc/letsencrypt/live/news.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/news.example.com/privkey.pem;

    proxy_set_header Host $http_host;
    proxy_set_header X-Forwarded-Proto https;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_read_timeout 120s;
    proxy_cache off;

    location = /_aihot_check {
        internal;
        proxy_method GET;
        proxy_pass_request_body off;
        proxy_set_header Content-Length "";
        proxy_set_header Cookie $http_cookie;
        proxy_pass http://127.0.0.1:8000/admin/auth/check;
    }
    location ^~ /admin/auth/ {
        limit_req zone=aihot_login burst=5 nodelay;
        proxy_pass http://127.0.0.1:8000/admin/auth/;
    }
    location ^~ /admin/api/ {
        auth_request /_aihot_check;
        proxy_buffering off;
        proxy_pass http://127.0.0.1:8000/api/;
    }
    location = /admin/login {
        proxy_pass http://127.0.0.1:3003;
    }
    location ^~ /admin/_next/static/ {
        proxy_pass http://127.0.0.1:3003;
    }
    location ~ ^/admin(?:/|$) {
        auth_request /_aihot_check;
        error_page 401 = @aihot_login;
        add_header Cache-Control "private, no-store" always;
        proxy_pass http://127.0.0.1:3003;
    }
    location @aihot_login {
        return 302 /admin/login;
    }
    location / {
        proxy_buffering off;
        proxy_pass http://127.0.0.1:3002;
    }
}
```

保留浏览器实际发送的 Origin 和 Cookie，不要在网关伪造 Origin。禁用 CDN 对管理路径和个人 AI 响应的缓存，不记录请求体、Cookie 或授权头。执行 `nginx -t` 通过后再重载。关闭管理站时先封闭网关的管理路径，再执行 `docker compose --profile admin stop admin`；仅省略 profile 不会停止已运行的容器。

## 首次激活

在可信终端上生成一次性随机值，只将以下命令输出的摘要和过期时间写入 `.env`（示例有效期 15 分钟）：

```sh
token=$(openssl rand -hex 32)
printf 'AIHOT_ADMIN_ACTIVATION_SHA256=%s\n' "$(printf %s "$token" | openssl dgst -sha256 -r | cut -d' ' -f1)"
printf 'AIHOT_ADMIN_ACTIVATION_EXPIRES=%s\n' "$(( $(date +%s) + 900 ))"
```

执行 `docker compose up -d --no-deps api` 应用配置。在本机私密终端用 `printf '%s\n' "$token"` 取值，打开 `https://news.example.com/admin/login#activate=<一次性随机值>`，使用固定账号 `admin` 设置 12 至 128 位强密码。不要把随机值写入查询参数、日志或聊天。成功后执行 `unset token`，清空摘要、将过期时间改回 `0`，保留 Origin，再次更新 API。激活不能覆盖已有账号。

## 更新、验证与回滚

1. 记录当前版本、镜像 ID、Compose 项目名和数据卷名，保留可重新使用的旧镜像、原配置及网关配置。将 `.env` 和数据库备份加密保存在项目外。涉及数据库变更时先进入维护窗口、停止写入与采集，再备份。以下命令在宿主机的受限目录中生成并检查归档；上线前另在隔离数据库做恢复演练。

```sh
umask 077
dump="/secure-backups/aihot-$(date +%Y%m%d-%H%M%S).dump"
docker compose exec -T postgres pg_dump -U aihot -d aihot -Fc > "$dump"
docker compose exec -T postgres pg_restore --list < "$dump" > /dev/null
```

2. 确认备份成功，沿用原项目名和数据卷，按上面的对应模式执行配置检查和更新。用 `docker compose --profile admin ps` 检查服务、端口和单个 worker。宿主机访问 `http://127.0.0.1:8000/api/health` 应成功，外网不能直连数据库、API 或两个 Web 端口。
3. 用无痕窗口验证首页与内容可读、公开 `/api/settings` 不返回共享配置。启用管理时，匿名访问 `/admin/settings` 应跳转登录，`/admin/api/settings` 应返回 401；登录后检查管理页面、信源和设置，注销后再次验证拒绝访问。用两个独立浏览器配置核对个人 AI 设置互不影响，并确认采集在下个周期继续运行。
4. 回滚时先隔离公网写入并停止新应用和 worker，恢复旧镜像、配置与网关，保留回环绑定及鉴权限制。若数据库不向后兼容，先保全当前数据，再用 `pg_restore --exit-on-error --no-owner` 将备份恢复到独立空库，核验后切换，评估备份之后的写入损失。不要执行 `docker compose down -v`。重启旧版本并重复上述验证，确认权限边界后再开放流量。
