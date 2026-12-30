#!/bin/sh
# Save the server's database to backups/, and delete backups older than 14 days.
# Runs on the server. From cron, every night:
#
#   0 5 * * * /path/to/dl_fantasy/scripts/backup.sh
set -eu
cd "$(dirname "$0")/.."
umask 077
mkdir -p backups
file="backups/$(date +%Y-%m-%d-%H%M%S).dump"
# Under another name until it is complete.
docker compose exec -T db pg_dump -U dl_fantasy --format=custom dl_fantasy >"$file.part"
mv "$file.part" "$file"
find backups -name '*.dump*' -mtime +14 -delete
echo "Saved $file"
