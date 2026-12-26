#!/usr/bin/env bash
# Nightly logical backup. Schedule with cron or a systemd timer on the host.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${PGDATABASE:?PGDATABASE must name the production database}"
: "${PGUSER:?PGUSER must name the application database role}"
STAMP=$(date +%Y%m%d-%H%M%S)
mkdir -p deploy/backups
umask 077
pg_dump -Fc --no-owner --no-privileges --file="deploy/backups/auralink-$STAMP.dump" "$PGDATABASE"
find deploy/backups -name 'auralink-*.dump' -mtime +14 -delete
echo "Backup written: deploy/backups/auralink-$STAMP.dump"
