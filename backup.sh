#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
[[ $EUID == 0 && $PWD == /opt/keepraw-rules && -O . && ! -L backups ]] ||
  { echo '请用 root 执行 cd /opt/keepraw-rules && bash backup.sh' >&2; exit 1; }
for path in . .env compose.yaml backup.sh backups data; do
  if [[ $path == backups && ! -e $path ]]; then continue; fi
  [[ ! -L $path && -O $path && -z $(find "$path" -maxdepth 0 -perm /022 -print -quit) ]] ||
    { echo "请核实管理员路径 $path" >&2; exit 1; }
done
[ -f .env ] || { echo '缺少 .env 文件'; exit 1; }
mkdir -p backups
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
archive="backups/keepraw-rules-$stamp.tar.gz"
echo '正在短暂停止 Registry 和 Sub-Store，以保证备份时磁盘上的数据一致……'
running=$(docker compose ps --status running --services)
restore() {
  local services=() service
  for service in sub-store registry; do
    if grep -Fxq "$service" <<<"$running"; then services+=("$service"); fi
  done
  if (( ${#services[@]} )); then
    docker compose start "${services[@]}" || { echo '恢复服务失败，请检查 docker compose ps。' >&2; exit 1; }
  fi
}
trap restore EXIT
docker compose stop registry sub-store
tar --warning=no-file-changed -czf "$archive" .env data/registry data/sub-store
chmod 600 "$archive"
tar -tzf "$archive" >/dev/null
echo "备份已保存到：$archive（包含订阅凭据和密钥）"
