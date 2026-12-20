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
[ "$(id -u)" -eq 0 ] || die '请用 root 执行 cd /opt/keepraw-rules && bash setup.sh'
[[ $INSTALL_DIR == /opt/keepraw-rules && ! -L .env && ! -L data/registry && ! -L data/sub-store ]] ||
  die '请核对安装目录、属主和链接。'
[[ ! -e $OLD_SITE && ! -L $OLD_SITE ]] || die '旧站点仍存在，请按 DEPLOY.md 离线迁移，不会自动改写。'
for cmd in python3 curl caddy; do
  command -v "$cmd" >/dev/null || die "缺少 $cmd，请先运行 keepraw/ops 的 host/bootstrap.sh。"
done
docker compose version >/dev/null 2>&1 || die '请先用 keepraw/ops 的 host/bootstrap.sh 准备 Docker 和 Compose。'
docker info >/dev/null 2>&1 || die 'Docker 不可用，请管理员核对服务。'
[[ -d /etc/caddy/sites && ! -L /etc/caddy/sites && ! -L /etc/caddy/Caddyfile &&
   $(sed '/^[[:space:]]*#/d; /^[[:space:]]*$/d' /etc/caddy/Caddyfile) == 'import sites/*.caddy' ]] ||
  die '请先按 ops 准备宿主 Caddy。'
systemctl is-active --quiet caddy.service || die 'caddy.service 未运行。请先运行 keepraw/ops 中的 host/bootstrap.sh。'

read_site_env() {
  local key value
  domain=''
  base_url=''
  admin_name=''
  admin_hash=''
  proxy_token=''
  while IFS='=' read -r key value || [[ -n "$key" ]]; do
    case "$key" in
      DOMAIN|PUBLIC_BASE_URL|ADMIN_USER|ADMIN_HASH|ADMIN_PROXY_TOKEN)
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
          ADMIN_PROXY_TOKEN)
            [[ -z $proxy_token && $value =~ ^[a-f0-9]{64}$ ]] || die '请核对唯一的 ADMIN_PROXY_TOKEN。'
            proxy_token=$value ;;
        esac
        ;;
    esac
  done < "$ENV_FILE"
  [[ -n $proxy_token ]] || die '缺少 ADMIN_PROXY_TOKEN，按 DEPLOY.md 升级。'
  [[ -n "$domain" && -n "$admin_name" && -n "$admin_hash" ]] ||
    die '必须在 .env 中设置 DOMAIN、ADMIN_USER 和 ADMIN_HASH。请补全缺失的值，然后重新运行 setup.sh。'
}

# root 解压 GitHub 源码包时可能保留目录 0775、文件 0664。
# 只在首次安装时收紧 root:root 源码的组写权限，先检查整个包，再修改。
if [[ ! -e .git && ! -e .env && ! -e data && ! -e backups &&
      ! -e $SITE_FILE && ! -L $SITE_FILE &&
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
elif [[ -e $SITE_FILE || -L $SITE_FILE || -e data ]]; then
  die '检测到旧站点，请按 DEPLOY.md 的升级步骤先迁移原有 .env 和数据。'
else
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

  keys=$(python3 -I - <<'PY'
import base64, secrets
print("ADMIN_PROXY_TOKEN=" + secrets.token_hex(32))
print("SUBSTORE_SECRET_PATH=/" + secrets.token_urlsafe(32))
print("SNAPSHOT_KEY=" + base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())
print("FINGERPRINT_KEY=" + secrets.token_hex(32))
for region in ("HK", "US", "JP", "OVERSEAS"):
    print("FEED_TOKEN_" + region + "=" + secrets.token_urlsafe(36))
print("TZ=Asia/Shanghai")
PY
  )
  (set -o noclobber
   printf "DOMAIN=%s\nPUBLIC_BASE_URL=https://%s\nADMIN_USER=%s\nADMIN_HASH='%s'\n%s\n" \
     "$domain" "$domain" "$admin_name" "$admin_hash" "$keys" > "$ENV_FILE")
  unset keys
fi

unset ADMIN_PROXY_TOKEN
read_site_env
[[ "$domain" =~ ^[A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,}$ && "${base_url%/}" == "https://$domain" ]] ||
  die '请在 .env 中核对 DOMAIN 和 PUBLIC_BASE_URL，两者必须使用同一域名。'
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

if [[ -e $SITE_FILE || -L $SITE_FILE ]]; then
  if [[ ! -f $SITE_FILE || -L $SITE_FILE ]] || ! cmp -s "$SITE_FILE" <(render_caddy_site); then
    die '站点与当前模板不符。请按 DEPLOY.md 核实归属并单独迁移，不会覆盖。'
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
if ! mv -Tf -- "$site_stage/current" "$SITE_FILE" ||
   ! caddy validate --config /etc/caddy/Caddyfile >/dev/null 2>&1 ||
   ! systemctl reload caddy; then
  die 'Caddy 站点安装、验证或重载失败，正在恢复原站点文件。'
fi
site_pending=0
say "Keepraw Rules 已就绪：https://$domain/manager/"
