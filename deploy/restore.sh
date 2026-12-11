#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [ "$#" -ne 1 ]; then
  echo "Usage: $0 backups/sentiment_YYYYmmdd_HHMMSS.sql"
  exit 1
fi
if [ ! -f "$1" ]; then
  echo "Backup file not found: $1"
  exit 1
fi
printf 'This will replace the current sentiment database. Type RESTORE to continue: '
read -r confirmation
if [ "$confirmation" != "RESTORE" ]; then
  echo "Restore cancelled."
  exit 1
fi
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$1"
printf 'Restore completed: %s\n' "$1"
