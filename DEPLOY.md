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

已有部署直接看[升级](#升级)。新装将域名指向服务器。新机先按 [ops](https://github.com/keepraw/ops#初始化服务器) 准备 Docker Compose 和宿主 Caddy，已有环境跳过。项目不会安装公共依赖或启动宿主服务。由 root 执行以下命令。

```bash
umask 022
git clone https://github.com/keepraw/keepraw-rules.git /opt/keepraw-rules
cd /opt/keepraw-rules
bash setup.sh
curl -qs --noproxy '*' -o /dev/null -w '%{http_code}' http://127.0.0.1:8110/api/status
```

也可以在准备好 Docker Compose 和宿主机 Caddy 后，直接使用 [README 的安装命令](README.md#安装) 代替克隆和运行脚本。两种方式选一种。源码包不含 Git 历史，升级时不能直接执行下文的 `git pull`。

若用 root 直接解压 GitHub 源码包，目录和文件可能保留 `0775` 和 `0664` 权限。首次安装时，`setup.sh` 核对源码属主、类型和权限后，移除安装目录、脚本、Compose 文件和 `registry/` 的组写权限。如果旧脚本在「请核对管理员路径及权限：.」处停止，确认是可信的新解压目录后，更新 `setup.sh` 并在原目录执行 `bash setup.sh`。已有配置或数据时不会自动修正，请勿递归修改数据目录。

首次运行时按提示输入域名（不带协议或路径）、管理员用户名和至少 10 位的密码。脚本生成权限为 600 的 `.env`。保留 `DOMAIN` 和 `PUBLIC_BASE_URL` 的对应关系，后者是带 https 前缀的完整地址。更换域名前先核对原站点归属并将其移出导入目录，保留原参数供失败时重新生成，调整两个字段并重新执行 `bash setup.sh` 并在客户端更换链接。

上述直连检查及下文同类检查都应返回 **401**。部署入口 `entry:app` 对非订阅路径核对 `ADMIN_PROXY_TOKEN`。首次安装自动生成该字段。已有配置缺失时按升级说明处理。仅在管理认证后由 Caddy 覆盖转发头。限制 Caddy 管理接口、站点文件和 Docker 的访问，禁止输出完整配置或请求头。不要单独运行旧版镜像入口。中断后保留配置，核对站点归属后重跑 setup。站点内容与预期不一致时先人工审查。

打开 `https://<域名>/manager/`，确认需要管理员登录。管理页面显示网页登录表单，提交登录时由宿主机 Caddy 校验管理员账号和密码，登录成功后由 Registry 发放短期会话。原有 `/loon/*` 和新 `/s/*` 由 Registry 检查订阅令牌。禁止将 Registry 或 Sub-Store 直接暴露到公网。站点配置由安装脚本生成，校验后重载。

日常检查在 `/opt/keepraw-rules` 内执行。Registry 的 8000 端口仅映射到本机 8110。Sub-Store 的 3000 端口仅在 Compose 默认网络中可见。

```bash
docker compose ps
docker compose logs --tail=100 registry sub-store
docker compose config --quiet
```

## 升级

旧 Sub-Store 以 root 运行、旧 Registry 未明确主组或目录属主不匹配时，禁止直接重建。先在原版本备份并 `docker compose down`，保留原目录，在新管理员副本恢复可信归档。确认无链接、特殊文件和独立挂载，仅对停机副本执行 `chown -R 10001:10001 data/registry` 和 `chown -R 10811:10811 data/sub-store`。用 `bash setup.sh` 重建并验证登录、订阅刷新和文件归属。失败时停新服务，回到旧提交和原备份。

### 已使用当前 Git 部署

没有 `.git`、缺少 `ADMIN_PROXY_TOKEN` 或仍使用旧站点模板的部署，先看[迁移](#非-git-安装或旧站点迁移)。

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

### 非 Git 安装或旧站点迁移

这类部署不直接执行 `git pull`。先在旧目录记录版本、确认原域名，停写并冷备 `.env`、`data/registry` 和 `data/sub-store`。停掉旧服务，保留原目录，按首次部署用 `umask 022` 克隆到空的标准目录。只还原备份中的 `.env` 和两个数据目录，核对属主，不用旧源码覆盖新仓库。不要同时启动两个实例。

- 检查旧 `.env` 并去掉覆盖项目名的 `COMPOSE_PROJECT_NAME`。仅在缺少 `ADMIN_PROXY_TOKEN` 时，在新目录运行 `python3 -I -c 'import secrets; print("\nADMIN_PROXY_TOKEN=" + secrets.token_hex(32))' >> .env`。保留其他密钥。
- 旧 `DEPLOYMENT_MODE=standalone` 如曾代理其他站点，先逐站迁出，核对 `host.docker.internal` 对应的回环上游。确认所有站点就绪后才停旧入口。
- 脚本不转换 `loon-vps-cleaner.caddy` 或旧认证模板。核实域名、转发目标和自定义规则后，将确认属于本项目的旧站点移出导入目录，执行 `bash setup.sh`。验证登录、订阅、刷新与其他站点。失败时停新服务，恢复原目录和站点，验证后重载 Caddy。

## 备份

Git 部署记录 `git rev-parse HEAD`，源码包部署异机留存原源码包及摘要。在项目目录执行 `bash backup.sh`。脚本会短暂停止 Registry 和 Sub-Store，只把 `.env`、`data/registry` 和 `data/sub-store` 打包到 `backups/keepraw-rules-<UTC 时间>.tar.gz`。备份含凭据；不要提交或公开。每天和升级前各备份一次。backups 必须位于仅管理员可读的加密存储，另外加密异机保存，解密凭据分开保管。定期在隔离机试恢复并核对订阅。

用 `tar -tzf backups/keepraw-rules-<UTC 时间>.tar.gz` 检查压缩包能读取且包含三项内容；要确认可以恢复，按下一节在测试机器上还原，并在切换 DNS 前检查服务。

## 恢复

1. 在新机器执行 keepraw/ops 的 `host/bootstrap.sh`。
2. 克隆仓库：`git clone https://github.com/keepraw/keepraw-rules.git /opt/keepraw-rules`。
3. 在 `/opt/keepraw-rules` 对已解密的可信副本执行 `tar -xzkf "$archive" && chmod 600 .env`（archive 设为备份绝对路径），将 `.env`、`data/registry` 和 `data/sub-store` 放回原位。
4. 检出备份记录的提交（源码包部署在第 2 步改为解压已核验的原包），核对数据属主后执行 `bash setup.sh` 构建、启动并检查鉴权。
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
