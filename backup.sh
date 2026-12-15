#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
[ -f .env ] || { echo '缺少 .env 文件'; exit 1; }
mkdir -p backups
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
archive="backups/keepraw-rules-$stamp.tar.gz"
echo '正在短暂停止 Registry 和 Sub-Store，以保证备份时磁盘上的数据一致……'
docker compose stop registry sub-store
restore() { docker compose start sub-store registry >/dev/null 2>&1 || true; }
trap restore EXIT
tar --warning=no-file-changed -czf "$archive" .env data/registry data/sub-store
chmod 600 "$archive"
echo "备份已保存到：$archive（包含订阅凭据和密钥）"
