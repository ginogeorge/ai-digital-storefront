#!/bin/sh
# Nightly backup of the factory database (and the scheduler database if it is running).
# Run from cron on the Docker host, for example:
#   15 3 * * *  cd /path/to/infra && ./backup.sh >> backup.log 2>&1
# Copy this file to backup.sh first. It reads POSTGRES_* and BACKUP_* from ./.env.
set -eu

[ -f .env ] || { echo "run from the infra directory (no .env here)" >&2; exit 1; }
set -a; . ./.env; set +a

COMPOSE="docker compose -f docker-compose.example.yml"
DIR="${BACKUP_DIR:-./backups}"
KEEP="${BACKUP_KEEP_DAYS:-7}"
STAMP=$(date +%F)

umask 077                     # dumps may contain business data: owner-only files
mkdir -p "$DIR"

# Factory database (plain SQL, gzip). pg_dump runs inside the container.
$COMPOSE exec -T postgres pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" | gzip > "$DIR/storefront_$STAMP.sql.gz"

# Scheduler database, only if that profile is up.
if $COMPOSE ps --services --status running | grep -qx scheduler-db; then
  $COMPOSE exec -T scheduler-db pg_dump -U scheduler scheduler | gzip > "$DIR/scheduler_$STAMP.sql.gz"
fi

# Refuse to keep an empty dump.
for f in "$DIR"/*_"$STAMP".sql.gz; do
  [ -s "$f" ] && [ "$(gzip -dc "$f" | wc -c)" -gt 0 ] || { echo "empty dump: $f" >&2; exit 1; }
done

# Retention: delete dumps older than KEEP days.
find "$DIR" -name '*.sql.gz' -mtime +"$KEEP" -delete

ls -l "$DIR" | tail -5
# Do not back up .env into the same folder; keep secrets in a password manager.
# Test a restore now and then:  gunzip -c <dump> | docker compose exec -T postgres psql -U <user> <db>
