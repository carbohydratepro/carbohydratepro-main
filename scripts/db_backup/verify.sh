#!/usr/bin/env bash
# Only accept a local, immutable PostgreSQL image. No network, volumes, secrets or host DB.
set -euo pipefail
image=$1
[[ "$image" =~ ^(postgres:16\.[0-9]+@)?sha256:[0-9a-f]{64}$ ]]
script=$(cat <<'VERIFY'
set -eu
umask 077
cd /tmp
cat > database.dump
initdb -U postgres -A trust --no-sync --encoding=UTF8 --locale=C >/dev/null
pg_ctl -w -l /tmp/pg.log -o "-k /var/run/postgresql -c listen_addresses='' -c shared_buffers=8MB -c max_connections=5 -c maintenance_work_mem=8MB -c max_wal_size=64MB -c min_wal_size=32MB -c fsync=off" start >/dev/null
pg_restore --exit-on-error --single-transaction --no-owner --no-acl -d postgres database.dump
# Compare every row, including duplicates, and sequence states with the original archive.
pg_restore --data-only --file=original.sql database.dump
pg_dump --data-only -d postgres --file=restored.sql
for file in original restored; do
    awk '
        /^COPY / && !copy {copy=$0; print "table " copy; next}
        copy && $0=="\\." {copy=""; next}
        copy {print "row " copy "\t" $0; next}
        /^SELECT pg_catalog.setval\(/ {print "sequence " $0}
        END {if (copy) exit 1}
    ' "$file.sql" > "$file.records"
    LC_ALL=C sort "$file.records" > "$file.sorted"
done
cmp -s original.sorted restored.sorted
tables=$(grep -c '^table COPY public\.' restored.records)
sequences=$(grep -c '^sequence ' restored.records)
test "$tables" -gt 0
test "$sequences" -gt 0
psql -XqAt -v ON_ERROR_STOP=1 -c 'SELECT 1 FROM public.django_migrations LIMIT 1' | grep -qx 1
pg_ctl -w -m fast stop >/dev/null
printf 'tables=%s sequences=%s verified\n' "$tables" "$sequences"
VERIFY
)
exec docker run --pull=never --rm --network=none --log-driver=none --read-only \
  --user postgres --cap-drop ALL --security-opt no-new-privileges --pids-limit 48 \
  --memory=192m --memory-swap=192m --cpus=0.65 --ulimit core=0 \
  --tmpfs /var/lib/postgresql/data:uid=999,gid=999,mode=0700,size=112m,noexec,nosuid,nodev \
  --tmpfs /var/run/postgresql:uid=999,gid=999,mode=0700,size=1m,noexec,nosuid,nodev \
  --tmpfs /tmp:uid=999,gid=999,mode=0700,size=64m,noexec,nosuid,nodev \
  -i --entrypoint /usr/bin/timeout "$image" 180 /bin/sh -c "$script"
