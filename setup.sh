#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077

INSTALL_DIR="$(pwd -P)"
ENV_FILE="$INSTALL_DIR/.env"
SITE_FILE="/etc/caddy/sites/keepraw-rules.caddy"
OLD_SITE="/etc/caddy/sites/loon-vps-cleaner.caddy"

say() { printf '\n==> %s\n' "$*"; }
die() { printf '错误：%s\n' "$*" >&2; exit 1; }
package_installed() {
  command -v dpkg-query >/dev/null 2>&1 && \
    dpkg-query -W -f='${Status}' "$1" 2>/dev/null | grep -q 'install ok installed'
}

[ "$(id -u)" -eq 0 ] || die '请用 root 执行 cd /opt/keepraw-rules && bash setup.sh'
[[ $INSTALL_DIR == /opt/keepraw-rules && -O . && ! -L .env && ! -L data && ! -L data/registry && ! -L data/sub-store && ! -L backups ]] ||
  die '请核对安装目录、属主和链接。'
[[ $(sed '/^[[:space:]]*#/d; /^[[:space:]]*$/d' /etc/caddy/Caddyfile) == 'import sites/*.caddy' ]] ||
  die '请先按 ops 准备宿主 Caddy。'
systemctl is-active --quiet caddy.service || die 'caddy.service 未运行。请先运行 keepraw/ops 中的 host/bootstrap.sh。'

read_site_env() {
  local key value
  domain=''
  base_url=''
  admin_name=''
  admin_hash=''
  while IFS='=' read -r key value || [[ -n "$key" ]]; do
    case "$key" in
      DOMAIN|PUBLIC_BASE_URL|ADMIN_USER|ADMIN_HASH)
        value="${value#"${value%%[![:space:]]*}"}"
        value="${value%"${value##*[![:space:]]}"}"
        case "$value" in
          \'*\'|\"*\") value="${value:1:${#value}-2}" ;;
        esac
        case "$key" in
          DOMAIN) domain="$value" ;;
          PUBLIC_BASE_URL) base_url="$value" ;;
          ADMIN_USER) admin_name="$value" ;;
          ADMIN_HASH) admin_hash="$value" ;;
        esac
        ;;
    esac
  done < "$ENV_FILE"
  [[ -n "$domain" && -n "$admin_name" && -n "$admin_hash" ]] ||
    die '必须在 .env 中设置 DOMAIN、ADMIN_USER 和 ADMIN_HASH。请补全缺失的值，然后重新运行 setup.sh。'
}

# root 解压 GitHub 源码包时可能保留目录 0775、文件 0664。
# 只在首次安装时收紧 root:root 源码的组写权限，先检查整个包，再修改。
if [[ ! -e .git && ! -e .env && ! -e data && ! -e backups &&
      ! -e $SITE_FILE && ! -L $SITE_FILE && ! -e $OLD_SITE && ! -L $OLD_SITE &&
      -f setup.sh && -f backup.sh && -f compose.yaml && -d registry &&
      -n $(find . -xdev -perm -020 -print -quit) ]]; then
  unsafe=$(find . -xdev ! \( -uid 0 -gid 0 \( \
    -type d \( -perm 0775 -o -perm 0755 \) -o \
    -type f -links 1 \( -perm 0664 -o -perm 0644 \) \) \) -print -quit)
  [[ -z $unsafe ]] || die '源码包属主、类型或权限异常，请在新目录重新解压。'
  chmod g-w . setup.sh backup.sh compose.yaml
  find . -xdev \( -path ./registry -o -path './registry/*' \) -perm -020 -exec chmod g-w {} +
fi

for path in . setup.sh backup.sh compose.yaml registry data backups; do
  if [[ -e $path || -L $path ]]; then
    [[ ! -L $path && -O $path && -z $(find "$path" -maxdepth 0 -perm /022 -print -quit) ]] ||
      die "请核对管理员路径及权限：$path"
  fi
done
# Reject unsafe build inputs, including code hidden by a restrictive clone umask.
if [[ -d registry ]]; then
  [[ -z $(find registry \( -type l -o ! -user "$(id -un)" -o -perm /022 \) -print -quit) ]] ||
    die 'registry 构建文件必须由管理员独占管理。'
  [[ -z $(find registry -type f \( -name '*.py' -o -path 'registry/static/*' \) ! -perm -004 -print -quit) ]] ||
    die '请用 umask 022 检出源码，容器应能读取应用代码。'
fi
for pair in registry:10001 sub-store:10811; do
  path=data/${pair%:*}
  number=${pair#*:}
  if getent passwd "$number" >/dev/null || getent group "$number" >/dev/null; then
    die "容器 ID $number 已分配给宿主用户或组，请先核实。"
  fi
  if [[ -e $path ]]; then
    [[ -d $path && $(stat -c %u:%g "$path") == "$number:$number" ]] ||
      die "旧 $path 身份不符，按 DEPLOY.md 停机迁移，禁止原地改属主。"
  fi
done
if [ -e "$ENV_FILE" ]; then
  [[ -f .env && -O .env && $(stat -c %a .env) == 600 ]] || die '请核对 .env 属主和 0600 权限。'
  read_site_env
  [[ "$domain" =~ ^[A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,}$ && "${base_url%/}" == "https://$domain" ]] ||
    die '请在 .env 中核对 DOMAIN 和 PUBLIC_BASE_URL，两者必须使用同一域名。'
elif [[ -e $OLD_SITE || -e $SITE_FILE || -e data ]]; then
  die '检测到旧站点，请按 DEPLOY.md 的升级步骤先迁移原有 .env 和数据。'
fi

[ -r /etc/os-release ] || die '无法识别 Linux 发行版：缺少 /etc/os-release。'
# shellcheck disable=SC1091
. /etc/os-release
DISTRO_ID="${ID:-unknown}"
DISTRO_VERSION="${VERSION_ID:-unknown}"
DISTRO_CODENAME="${VERSION_CODENAME:-${UBUNTU_CODENAME:-}}"

install_docker_engine() {
  case "$DISTRO_ID" in
    debian|ubuntu) ;;
    *) die "未安装 Docker。自动安装仅支持 Debian 和 Ubuntu；请为 $DISTRO_ID 手动安装 Docker Engine + Compose V2，然后重新运行 setup.sh。不会替换已有的 Docker 安装。" ;;
  esac
  command -v apt-get >/dev/null 2>&1 || die 'apt-get 不可用；请手动安装 Docker Engine + Compose V2。'
  [ -n "$DISTRO_CODENAME" ] || die "无法确定 $DISTRO_ID 的发行版代号，不会猜测 Docker APT 软件源该使用哪个代号。"
  for pkg in docker.io docker-ce docker-ce-cli podman podman-docker moby-engine moby-cli containerd containerd.io runc docker-doc docker-compose; do
    if package_installed "$pkg"; then
      die "已安装 $pkg 软件包，但找不到 Docker 命令行工具。不会替换或移除已有的容器运行时。请手动修复后重新运行。"
    fi
  done
  say "正在从 Docker 官方的 $DISTRO_ID 软件源（$DISTRO_CODENAME）安装 Docker Engine"
  apt-get update
  apt-get install -y ca-certificates curl python3
  install -m 0755 -d /etc/apt/keyrings
  if [ ! -s /etc/apt/keyrings/docker-keepraw-rules.asc ]; then
    curl -fsSL https://download.docker.com/linux/"$DISTRO_ID"/gpg \
      -o /etc/apt/keyrings/docker-keepraw-rules.asc.tmp
    install -m 0644 /etc/apt/keyrings/docker-keepraw-rules.asc.tmp \
      /etc/apt/keyrings/docker-keepraw-rules.asc
    rm -f /etc/apt/keyrings/docker-keepraw-rules.asc.tmp
  fi
  arch="$(dpkg --print-architecture)"
  source_file="/etc/apt/sources.list.d/docker-keepraw-rules.sources"
  if [ ! -f "$source_file" ]; then
    cat > "$source_file" <<DOCKER_SOURCES
Types: deb
URIs: https://download.docker.com/linux/$DISTRO_ID
Suites: $DISTRO_CODENAME
Components: stable
Architectures: $arch
Signed-By: /etc/apt/keyrings/docker-keepraw-rules.asc
DOCKER_SOURCES
  fi
  apt-get update
  apt-cache policy docker-ce | grep -q 'Candidate: (none)' && \
    die "Docker 在当前配置的软件源中没有为 $DISTRO_ID/$DISTRO_CODENAME/$arch 提供软件包。请手动安装受支持的 Docker Engine。"
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  systemctl enable --now docker
}

if ! command -v docker >/dev/null 2>&1; then
  say "未安装 Docker 命令行工具（$DISTRO_ID $DISTRO_VERSION）。"
  printf '安装脚本可以在 Debian 和 Ubuntu 上添加 Docker 官方 APT 软件包。不会移除已有的容器运行时。\n'
  read -r -p '现在安装 Docker Engine + Compose V2 吗？ [y/N] ' consent
  [[ "${consent:-}" =~ ^[Yy]$ ]] || die '请手动安装 Docker，然后重新运行 setup.sh。'
  install_docker_engine
fi

if ! docker compose version >/dev/null 2>&1; then
  say '缺少 Docker Compose V2 插件。'
  if command -v apt-get >/dev/null 2>&1; then
    compose_pkg=''
    if apt-cache show docker-compose-plugin >/dev/null 2>&1; then
      compose_pkg='docker-compose-plugin'
    elif apt-cache show docker-compose-v2 >/dev/null 2>&1; then
      compose_pkg='docker-compose-v2'
    fi
    if [ -n "$compose_pkg" ]; then
      read -r -p "是否只安装 $compose_pkg 软件包（不替换 Docker Engine）？ [y/N] " consent
      if [[ "${consent:-}" =~ ^[Yy]$ ]]; then
        apt-get install -y "$compose_pkg"
      fi
    fi
  fi
fi
docker compose version >/dev/null 2>&1 || die '需要 Docker Compose V2。请安装与现有 Docker Engine 匹配的 Compose 插件，然后重新运行 setup.sh。'
if ! docker info >/dev/null 2>&1; then
  if command -v systemctl >/dev/null 2>&1 && systemctl list-unit-files docker.service >/dev/null 2>&1; then
    read -r -p 'Docker 守护进程没有响应。是否尝试启动现有的 docker.service？ [y/N] ' consent
    if [[ "${consent:-}" =~ ^[Yy]$ ]]; then
      systemctl start docker
    fi
  fi
fi
docker info >/dev/null 2>&1 || die 'Docker 守护进程不可用。请检查现有的 Docker 服务和上下文；没有改动任何容器或软件包。'
if ! command -v python3 >/dev/null 2>&1; then
  if command -v apt-get >/dev/null 2>&1; then
    apt-get update && apt-get install -y python3
  else
    die '生成密钥需要 Python 3。请安装 python3 后重新运行。'
  fi
fi

if [ ! -e "$ENV_FILE" ]; then
  read -r -p 'Keepraw Rules 使用哪个域名（例如 rules.example.com）：' domain
  [[ "$domain" =~ ^[A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,}$ ]] || die '域名无效。'
  read -r -p '管理员用户名 [admin]：' admin_name
  admin_name="${admin_name:-admin}"
  [[ "$admin_name" =~ ^[a-zA-Z0-9_-]{3,40}$ ]] || die '管理员用户名须为 3 到 40 个字符，只能包含字母、数字、下划线或连字符。'
  read -r -s -p '管理员密码（至少 10 位）：' admin_password
  printf '\n'
  [ "${#admin_password}" -ge 10 ] || die '密码太短，至少 10 位。'
  read -r -s -p '再次输入管理员密码：' admin_confirm
  printf '\n'
  [ "$admin_password" = "$admin_confirm" ] || die '两次输入的密码不一致。'

  admin_hash="$(printf '%s\n' "$admin_password" | caddy hash-password --algorithm bcrypt)"
  [ -n "$admin_hash" ] || die '无法生成 Caddy 的 bcrypt 密码哈希。'
  unset admin_password admin_confirm

  secret_path="/$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))')"
  fernet="$(python3 -c 'import os,base64;print(base64.urlsafe_b64encode(os.urandom(32)).decode())')"
  fingerprint="$(python3 -c 'import secrets;print(secrets.token_hex(32))')"
  hk="$(python3 -c 'import secrets;print(secrets.token_urlsafe(36))')"
  us="$(python3 -c 'import secrets;print(secrets.token_urlsafe(36))')"
  jp="$(python3 -c 'import secrets;print(secrets.token_urlsafe(36))')"
  over="$(python3 -c 'import secrets;print(secrets.token_urlsafe(36))')"

  cat > "$ENV_FILE" <<ENV
DOMAIN=$domain
PUBLIC_BASE_URL=https://$domain
ADMIN_USER=$admin_name
ADMIN_HASH='$admin_hash'
SUBSTORE_SECRET_PATH=$secret_path
SNAPSHOT_KEY=$fernet
FINGERPRINT_KEY=$fingerprint
FEED_TOKEN_HK=$hk
FEED_TOKEN_US=$us
FEED_TOKEN_JP=$jp
FEED_TOKEN_OVERSEAS=$over
TZ=Asia/Shanghai
ENV
  chmod 600 "$ENV_FILE"
fi

if ! grep -q '^ADMIN_PROXY_TOKEN=' .env; then
  printf '\nADMIN_PROXY_TOKEN=%s\n' "$(python3 -c 'import secrets; print(secrets.token_hex(32))')" >>.env
fi
proxy_token=$(sed -n 's/^ADMIN_PROXY_TOKEN=//p' .env)
[[ $proxy_token =~ ^[a-f0-9]{64}$ ]] || die '请核对 .env 中唯一的 ADMIN_PROXY_TOKEN。'
unset ADMIN_PROXY_TOKEN
mkdir -p data backups
chmod 700 data backups
for pair in registry:10001 sub-store:10811; do
  path=data/${pair%:*}
  number=${pair#*:}
  if [[ ! -e $path ]]; then
    mkdir -m 700 "$path"
    chown "$number:$number" "$path"
  fi
done

wait_for_registry() {
  local attempt
  for ((attempt = 0; attempt < 30; attempt++)); do
    local url=http://127.0.0.1:8110/api/status
    if [[ $(curl -qs --noproxy '*' --max-time 2 -o /dev/null -w '%{http_code}' "$url") == 401 ]] &&
      [[ $(printf 'X-Keepraw-Admin: web-%s\n' "$proxy_token" | curl -qs --noproxy '*' -H @- --max-time 2 -o /dev/null -w '%{http_code}' "$url") == 401 ]] &&
      printf 'X-Keepraw-Admin: web-%s\n' "$proxy_token" | curl -qfs --noproxy '*' -H @- --max-time 2 -o /dev/null http://127.0.0.1:8110/manager/ &&
      printf 'X-Keepraw-Admin: %s\n' "$proxy_token" | curl -qfs --noproxy '*' -H @- --max-time 2 -o /dev/null "$url"; then
      return 0
    fi
    sleep 1
  done
  return 1
}

render_caddy_site() {
  local auth=basic_auth
  if [[ "$(caddy version)" =~ ^v?2\.[0-7]\. ]]; then auth=basicauth; fi
  cat <<CADDY
$domain {
  encode zstd gzip
  header X-Content-Type-Options "nosniff"
  header Referrer-Policy "same-origin"
  header X-Frame-Options "DENY"

  @feed path /loon/* /s/*
  handle @feed {
    header Cache-Control "private, no-store"
    reverse_proxy 127.0.0.1:8110 {
      header_up -Cookie
      header_up -Authorization
      header_up -X-Keepraw-Admin
    }
  }

  @signin {
    method POST
    path /manager/session
  }
  handle @signin {
    $auth {
      $admin_name $admin_hash
    }
    reverse_proxy 127.0.0.1:8110 {
      header_up -Authorization
      header_up X-Keepraw-Admin login-$proxy_token
    }
  }

  @admin path /manager /manager/* /api/* /static/*
  handle @admin {
    header Cache-Control "private, no-store"
    reverse_proxy 127.0.0.1:8110 {
      header_up -Authorization
      header_up X-Keepraw-Admin web-$proxy_token
    }
  }

  handle {
    respond "Not found" 404
  }

  handle_errors {
    header -WWW-Authenticate
    header Cache-Control "private, no-store"
    respond "{err.status_text}" {err.status_code}
  }
}
CADDY
}

# Keep the previous installer output for exact comparisons during upgrades.
basic_site() {
  local auth=basic_auth
  if [[ "$(caddy version)" =~ ^v?2\.[0-7]\. ]]; then auth=basicauth; fi
  cat <<CADDY
$domain {
  encode zstd gzip

  @feed path /loon/* /s/*
  handle @feed {
    header Cache-Control "private, no-store"
    reverse_proxy 127.0.0.1:8110
  }

  @admin path /manager /manager/* /api/* /static/*
  handle @admin {
    $auth {
      $admin_name $admin_hash
    }
    header X-Content-Type-Options "nosniff"
    header Referrer-Policy "no-referrer"
    header X-Frame-Options "DENY"
    reverse_proxy 127.0.0.1:8110 {
      header_up -Authorization
      header_up X-Keepraw-Admin $proxy_token
    }
  }

  handle {
    respond "Not found" 404
  }
}
CADDY
}

# Recognize the pre-authentication template without trusting a filename alone.
original_site() {
  render_caddy_site | sed '/^    reverse_proxy .* {$/,/^    }$/c\    reverse_proxy 127.0.0.1:8110'
}
if [[ -e $SITE_FILE || -L $SITE_FILE ]]; then
  if [[ ! -f $SITE_FILE || -L $SITE_FILE ]] ||
    ! { cmp -s "$SITE_FILE" <(render_caddy_site) ||
        cmp -s "$SITE_FILE" <(basic_site) || cmp -s "$SITE_FILE" <(original_site); }; then
    die '现有站点与原配置不符。请先核对归属，变更域名时按 DEPLOY.md 操作。'
  fi
fi
if [ -e "$OLD_SITE" ] || [ -L "$OLD_SITE" ]; then
  # Only replace a single, unmodified site from the previous installer.
  if ! [[ ! -e "$SITE_FILE" && ! -L "$SITE_FILE" && -f "$OLD_SITE" && ! -L "$OLD_SITE" ]] ||
    ! cmp -s "$OLD_SITE" <(original_site | sed 's|/loon/\* /s/\*|/loon/*|;s|^    basicauth {|    basic_auth {|'); then
    die '旧站点与原安装脚本生成的内容不符，请按 DEPLOY.md 核对站点配置及 .env。'
  fi
fi

check_identity() {
  local service=$1 expected=$2 cid
  cid=$(docker compose ps -aq "$service")
  if [[ -z $cid && $3 == before ]]; then return; fi
  [[ -n $cid && $(docker inspect --format '{{.Config.User}}' "$cid") == "$expected" ]] ||
    die "$service 容器身份不符，请先核对旧部署。"
}
check_identity registry 10001:10001 before
check_identity sub-store 10811:10811 before
docker compose up -d --build
check_identity registry 10001:10001 after
check_identity sub-store 10811:10811 after
wait_for_registry || die 'Registry 未就绪：http://127.0.0.1:8110/api/status。'

site_stage="$(mktemp -d "${SITE_FILE%/*}/.keepraw-rules.XXXXXX")"
restore_site() {
  if [ -e "$site_stage/legacy" ]; then
    mv -Tf -- "$site_stage/legacy" "$OLD_SITE"
  fi
  if [ -e "$site_stage/previous" ] || [ -L "$site_stage/previous" ]; then
    mv -Tf -- "$site_stage/previous" "$SITE_FILE"
  elif [ ! -e "$site_stage/current" ]; then
    rm -f -- "$SITE_FILE"
  fi
}
site_pending=0
finish_site() {
  trap - EXIT HUP INT TERM
  if [ "$site_pending" -eq 1 ]; then
    restore_site
  fi
  rm -rf -- "$site_stage"
}
trap finish_site EXIT
trap 'exit 1' HUP INT TERM
render_caddy_site > "$site_stage/current"
chgrp caddy "$site_stage/current"
chmod 640 "$site_stage/current"
if [ -e "$SITE_FILE" ] || [ -L "$SITE_FILE" ]; then
  cp -a -- "$SITE_FILE" "$site_stage/previous"
fi
site_pending=1
if [ -e "$OLD_SITE" ]; then
  mv -T -- "$OLD_SITE" "$site_stage/legacy"
fi
if ! mv -Tf -- "$site_stage/current" "$SITE_FILE" ||
   ! caddy validate --config /etc/caddy/Caddyfile >/dev/null 2>&1 ||
   ! systemctl reload caddy; then
  die 'Caddy 站点安装、验证或重载失败，正在恢复原站点文件。'
fi
site_pending=0
say "Keepraw Rules 已就绪：https://$domain/manager/"
