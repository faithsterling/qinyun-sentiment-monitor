#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
STAMP=$(date +%Y%m%d_%H%M%S)
mkdir -p backups
# 在数据库容器内使用容器自身的账号环境变量，不把密码写入命令行。
docker compose exec -T db sh -c 'pg_dump --clean --if-exists -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > "backups/sentiment_${STAMP}.sql"
tar --exclude='app/node_modules' --exclude='.venv' --exclude='backups' -czf "backups/project_${STAMP}.tar.gz" app backend docs deploy README.md CHANGELOG.md docker-compose.yml .env.example
printf 'Backup created: backups/sentiment_%s.sql\n' "$STAMP"
