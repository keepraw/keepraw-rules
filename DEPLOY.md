# 部署

遵守 keepraw/ops 的 [DEPLOY-STANDARD.md](https://github.com/keepraw/ops/blob/main/DEPLOY-STANDARD.md)。

## 基本信息

| 项 | 值 |
| --- | --- |
| 域名 | 首次部署由安装脚本询问，只存入本机配置 |
| 服务器 | 域名解析到的那台机器 |
| 目录 | `/opt/keepraw-rules` |
| 本机端口 | `127.0.0.1:8110` |
| 公网端口 | 无；HTTP 和 HTTPS 由宿主机 Caddy 提供 |
| 站点配置 | `/etc/caddy/sites/keepraw-rules.caddy` |
| 数据 | `data/registry`、`data/sub-store` 和 `.env` |
| 密钥 | `.env` 里的 `ADMIN_HASH`、`SUBSTORE_SECRET_PATH`、`SNAPSHOT_KEY`、`FINGERPRINT_KEY` 和各个 `FEED_TOKEN_*` |
| 依赖的外部服务 | 用户添加的订阅源，启用 GFWList 后还要访问 GitHub Raw |

安装、升级、备份、恢复、下线均由 root 在 `/opt/keepraw-rules` 操作。首次克隆和恢复前在 /root 操作，旧目录迁移以各组 cd 为准。只使用管理员持有的代码。Compose 指定 Registry 为 10001:10001，Sub-Store 为 10811:10811。两组数字身份须在宿主空闲，使用默认 Docker 映射。执行 `docker compose top`、`stat -c '%u:%g %a' data/{registry,sub-store}` 并在首次刷新后核对新文件归属。UID 或挂载不匹配时停下核实，不改整棵目录。无外部 rclone 授权。

## 首次部署

已经部署 loon-vps-cleaner 时直接看「升级」。新安装先将域名指向这台机器。下载并审查 keepraw/ops 的 [host/bootstrap.sh](https://github.com/keepraw/ops/blob/main/host/bootstrap.sh)，以下命令都以 root 执行：

```bash
curl -fsSLo /root/keepraw-ops-bootstrap.sh https://raw.githubusercontent.com/keepraw/ops/main/host/bootstrap.sh
less /root/keepraw-ops-bootstrap.sh
bash /root/keepraw-ops-bootstrap.sh
umask 022
git clone https://github.com/keepraw/keepraw-rules.git /opt/keepraw-rules
cd /opt/keepraw-rules
bash setup.sh
curl -qs --noproxy '*' -o /dev/null -w '%{http_code}' http://127.0.0.1:8110/api/status
```

也可以在准备好宿主机 Caddy 后，直接使用 [README 的安装命令](README.md#安装) 代替克隆和运行脚本。两种方式选一种。源码包不含 Git 历史，升级时不能直接执行下文的 `git pull`。

若用 root 直接解压 GitHub 源码包，目录和文件可能保留 `0775` 和 `0664` 权限。首次安装时，`setup.sh` 核对源码属主、类型和权限后，移除安装目录、脚本、Compose 文件和 `registry/` 的组写权限。如果旧脚本在「请核对管理员路径及权限：.」处停止，确认是可信的新解压目录后，更新 `setup.sh` 并在原目录执行 `bash setup.sh`。已有配置或数据时不会自动修正，请勿递归修改数据目录。

首次运行时按提示输入域名（不带协议或路径）、管理员用户名和至少 10 位的密码。脚本生成权限为 600 的 `.env`。保留 `DOMAIN` 和 `PUBLIC_BASE_URL` 的对应关系，后者是带 https 前缀的完整地址。更换域名前先核对原站点归属并将其移出导入目录，保留原参数供失败时重新生成，调整两个字段并重新执行 `bash setup.sh` 并在客户端更换链接。

上述直连检查及下文同类检查都应返回 **401**。部署入口 `entry:app` 对非订阅路径核对 `ADMIN_PROXY_TOKEN`。首次安装或升级缺少该字段时，setup 自动生成并写入 .env。仅在管理认证后由 Caddy 覆盖转发头。限制 Caddy 管理接口、站点文件和 Docker 的访问，禁止输出完整配置或请求头。不要单独运行旧版镜像入口。中断后保留配置，核对站点归属后重跑 setup。站点内容与预期不一致时先人工审查。

打开 `https://<域名>/manager/`，确认需要管理员登录。管理页面显示网页登录表单，提交登录时由宿主机 Caddy 校验管理员账号和密码，登录成功后由 Registry 发放短期会话。原有 `/loon/*` 和新 `/s/*` 由 Registry 检查订阅令牌。禁止将 Registry 或 Sub-Store 直接暴露到公网。站点配置由安装脚本生成，校验后重载。

日常检查在 `/opt/keepraw-rules` 内执行。Registry 的 8000 端口仅映射到本机 8110。Sub-Store 的 3000 端口仅在 Compose 默认网络中可见。

```bash
docker compose ps
docker compose logs --tail=100 registry sub-store
docker compose config --quiet
```

## 升级

旧 Sub-Store 以 root 运行、旧 Registry 未明确主组或目录属主不匹配时，禁止直接重建。先在原版本备份并 `docker compose down`，保留原目录，在新管理员副本恢复可信归档。确认无链接、特殊文件和独立挂载，仅对停机副本执行 `chown -R 10001:10001 data/registry` 和 `chown -R 10811:10811 data/sub-store`。用 `bash setup.sh` 重建并验证登录、订阅刷新和文件归属。失败时停新服务，回到旧提交和原备份。以下涉及旧目录的步骤也须先完成身份核对。

### 已使用 keepraw-rules 部署

```bash
cd /opt/keepraw-rules
bash backup.sh
git pull --ff-only
bash setup.sh
curl -qs --noproxy '*' -o /dev/null -w '%{http_code}' http://127.0.0.1:8110/api/status
```

### 使用源码包安装的部署

源码包安装没有 Git 历史，升级时准备新目录，保留旧目录和数据作为回滚副本。以下命令会短暂停止服务，确认旧目录中没有未备份的修改后再执行：

```bash
cd /opt/keepraw-rules
bash backup.sh
docker compose down
install -m 600 /etc/caddy/sites/keepraw-rules.caddy /root/keepraw-rules-site.previous.caddy
cd /opt
mv keepraw-rules keepraw-rules.previous
umask 022
mkdir keepraw-rules
cd keepraw-rules
curl -fsSL https://github.com/keepraw/keepraw-rules/archive/refs/heads/main.tar.gz \
  | tar -xz --strip-components=1 --no-same-owner --no-same-permissions
cp -p /opt/keepraw-rules.previous/.env .env
cp -a /opt/keepraw-rules.previous/data data
bash setup.sh
curl -qs --noproxy '*' -o /dev/null -w '%{http_code}' http://127.0.0.1:8110/api/status
```

打开管理页，使用原账号登录，检查节点、规则、订阅和刷新写入。确认无误后再删除旧目录。升级失败时不要删除旧目录，先停止新服务，再把新目录改名，将旧目录改回原名，恢复站点文件后重载 Caddy：

```bash
cd /opt/keepraw-rules
docker compose down
cd /opt
mv keepraw-rules keepraw-rules.failed
mv keepraw-rules.previous keepraw-rules
install -m 640 /root/keepraw-rules-site.previous.caddy /etc/caddy/sites/keepraw-rules.caddy
caddy validate --config /etc/caddy/Caddyfile
systemctl reload caddy
cd /opt/keepraw-rules
bash setup.sh
```

回滚仍使用迁移前的 `.env` 和 `data/`。`/root/keepraw-rules-site.previous.caddy` 含站点认证配置，只在完成升级验证后按需删除。

升级前记录 `git rev-parse HEAD` 和镜像 ID。新版启动和站点切换之间管理入口会短暂不可用。失败时保留副本并停写，在隔离主机按恢复流程使用原提交、原配置及数据。旧版缺少回环保护，须限制本机访问。

### 从宿主机 Caddy 版 loon-vps-cleaner 迁移

同一台机器沿用原域名和 8110 端口。请在旧目录拉取新版之前完成备份，保留旧目录以便回退。先确认旧站点是原安装脚本生成的 `/etc/caddy/sites/loon-vps-cleaner.caddy`，且新目录和新站点文件都不存在。以下步骤在同一台机器上以 root 运行，任一步骤失败请停止并检查。

```bash
cd /opt/loon-vps-cleaner
docker compose ps
bash backup.sh
umask 022
git clone https://github.com/keepraw/keepraw-rules.git /opt/keepraw-rules
docker compose down
cd /opt/keepraw-rules
cp -p /opt/loon-vps-cleaner/.env .env
cp -a /opt/loon-vps-cleaner/data ./data
sed -i '/^COMPOSE_PROJECT_NAME=/d' .env
docker compose config --quiet
bash setup.sh
curl -qs --noproxy '*' -o /dev/null -w '%{http_code}' http://127.0.0.1:8110/api/status
```

旧服务停止后才复制数据。脚本沿用原管理员密码哈希、订阅令牌和加密密钥。只有旧站点与原安装脚本生成的内容一致时才迁移。发现自定义内容时会停止，避免覆盖其他配置。切换后只保留 `/etc/caddy/sites/keepraw-rules.caddy`。验证或重载失败会恢复原站点文件。不要同时启动两个项目。

核对原订阅、手动排除和节点数量。首次升级后，在「客户端订阅」中从快照重新生成节点或刷新机场以生成 v2rayN 订阅。先在独立配置中试用新链接。保留旧目录至验证完成，旧目录的备份仍可使用。

若需回退，先在新目录运行 `docker compose down`。确认新站点文件由本次安装生成后，移除该文件，回到未更新的 `/opt/loon-vps-cleaner` 执行 `bash setup.sh` 重建旧服务和站点。核对原订阅。回退使用迁移前的数据，之后在新服务写入的修改仅保留在新目录。

### 从项目自带 Caddy 的旧安装迁移

仅适用于 `DEPLOYMENT_MODE=standalone`（项目自带 Caddy）的旧安装。旧目录是脚本下载的源码，不是 Git 克隆；旧 Host Proxy、Docker Proxy 或 Nginx 安装按首次部署重装，再放回 `data/`。

停旧容器之前，确认旧 `caddy-sites/` 里的每个其他站点都已由各自项目搬到 `/etc/caddy/sites/`，其中的 `host.docker.internal` 要换成 `127.0.0.1`；没搬完不要继续。

以下命令以 root 执行。完成其他站点的迁移后，在旧目录执行 `docker compose down`，保留 `/opt/loon-vps-cleaner`、`.env` 和 `data/`。

1. 在旧容器已停、数据不再写入时，以 root 进入旧目录，直接备份 `.env` 和整个 `data/`。不要运行旧 `backup.sh`；它还要求旧反向代理文件存在。

   ```bash
   (
     cd /opt/loon-vps-cleaner
     umask 077
     backup="/root/loon-vps-cleaner-standalone-$(date -u +%Y%m%dT%H%M%SZ).tar.gz"
     tar -czf "$backup" .env data/
     tar -tzf "$backup"
   )
   ```

2. 确认其他站点已完成上面的迁移。旧目录若已执行 `docker compose down`，无需重复执行；在旧容器已停止、不再占用 80/443 的前提下，如宿主机 Caddy 尚未配置，执行「首次部署」里的 keepraw/ops `host/bootstrap.sh`，确认 `systemctl is-active caddy.service` 返回 `active`。
3. 改名保留旧目录，克隆新目录，再拷回原来的 `.env` 和 `data/`：

   ```bash
   cd /opt
   mv loon-vps-cleaner loon-vps-cleaner-legacy
   umask 022
   git clone https://github.com/keepraw/keepraw-rules.git /opt/keepraw-rules
   cd /opt/keepraw-rules
   cp -p /opt/loon-vps-cleaner-legacy/.env .env
   cp -a /opt/loon-vps-cleaner-legacy/data/ data/
   sed -i '/^COMPOSE_PROJECT_NAME=/d' .env
   ```

   必须去掉旧 `.env` 的 `COMPOSE_PROJECT_NAME`，否则它会覆盖 `compose.yaml` 固定的项目名。其余五个旧变量 `DEPLOYMENT_MODE`、`PROXY_TYPE`、`PROXY_DOCKER_NETWORK`、`REGISTRY_HOST_PORT` 和 `SUBSTORE_IMAGE` 可留可删。留着只会多出五个 Registry 不读取的容器环境变量，不改变部署模式、网络、端口或镜像。保留原有的 `ADMIN_HASH` 和其他密钥；如果旧 `ADMIN_HASH` 为空，停止迁移。

   如果已在 `umask 077` 下克隆，容器内的 UID 10001 会读不到 `/app/app.py`。在 `/opt/keepraw-rules` 依次执行 `umask 022` 和 `chmod -R a+rX registry`，再执行第 4 步重建镜像。

4. 执行 `bash setup.sh`，再执行 `curl -qs --noproxy '*' -o /dev/null -w '%{http_code}' http://127.0.0.1:8110/api/status`。用原管理员账号登录管理页面，确认已有数据和订阅仍在，再确认其他站点的访问正常。

## 备份

在项目目录执行 `bash backup.sh`。脚本会短暂停止 Registry 和 Sub-Store，只把 `.env`、`data/registry` 和 `data/sub-store` 打包到 `backups/keepraw-rules-<UTC 时间>.tar.gz`。备份含凭据；不要提交或公开。每天和升级前各备份一次。backups 必须位于仅管理员可读的加密存储，另外加密异机保存，解密凭据分开保管。定期在隔离机试恢复并核对订阅。

用 `tar -tzf backups/keepraw-rules-<UTC 时间>.tar.gz` 检查压缩包能读取且包含三项内容；要确认可以恢复，按下一节在测试机器上还原，并在切换 DNS 前检查服务。

## 恢复

1. 在新机器执行 keepraw/ops 的 `host/bootstrap.sh`。
2. 克隆仓库：`git clone https://github.com/keepraw/keepraw-rules.git /opt/keepraw-rules`。
3. 在 `/opt/keepraw-rules` 对已解密的可信副本执行 `tar -xzkf "$archive" && chmod 600 .env`（archive 设为备份绝对路径），将 `.env`、`data/registry` 和 `data/sub-store` 放回原位。
4. 检出备份记录的提交，核对数据属主后执行 `bash setup.sh` 构建、启动并检查鉴权。
5. 上一步脚本自动用恢复的 `.env` 重新生成 `/etc/caddy/sites/keepraw-rules.caddy` 并重新加载 Caddy。
6. 把 DNS 指向新机器，验证 HTTPS 管理登录、订阅和刷新写入。

## 下线

```bash
cd /opt/keepraw-rules
docker compose down
rm /etc/caddy/sites/keepraw-rules.caddy
caddy validate --config /etc/caddy/Caddyfile && systemctl reload caddy
```

删除该站点的 DNS 记录，并通知 keepraw/ops 登记表维护者释放端口段。保留需要归档的备份和数据。
