#!/usr/bin/env bash
# Synthetic fixtures only. No host port, host volume, .env, or production connection.
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077
dir=$(mktemp -d)
net="cbp-db-test-$(basename "$dir" | tr -d .)"
old=postgres:16.12@sha256:23af655ba1ddf74eaa002e3deaf5fce022ab8791672336a7c1fb0ef2d57efb7f
new=$(awk '$1=="image:" && $2 ~ /^postgres:/{print $2}' docker-compose-production.yml)
[[ "$new" =~ ^postgres:16\.[0-9]+@sha256:[a-f0-9]{64}$ ]]
web="${REHEARSAL_WEB_IMAGE:?set REHEARSAL_WEB_IMAGE}"
export POSTGRES_PASSWORD=$(openssl rand -hex 24)
export DB_PASS="$POSTGRES_PASSWORD" SECRET_KEY=$(openssl rand -hex 48)
db="$net-db"
vol=$(docker volume create)
restore=$(docker volume create)
function cleanup_rehearsal() {
    docker rm -fv "$db" >/dev/null 2>&1 || true
    docker network rm "$net" >/dev/null
    docker volume rm "$vol" "$restore" >/dev/null
    rm -f "$dir"/backup "$dir"/before "$dir"/after
    rmdir "$dir"
}
docker network create --internal "$net" >/dev/null
trap cleanup_rehearsal EXIT
function select_db() {
    docker exec -i "$db" psql -X -qAt -v ON_ERROR_STOP=1 -U fixture -d fixture "$@"
}
function start_rehearsal_db() {
    local -a startup=()
    if [[ "$1" == "$new" ]]; then
        grep -q '^    user: postgres$' docker-compose-production.yml
        startup=(--user postgres --security-opt no-new-privileges)
    fi
    docker run --rm "${startup[@]}" --network "$net" --network-alias db --name "$db" -d \
        -v "$2:/var/lib/postgresql/data" -e POSTGRES_PASSWORD -e POSTGRES_USER=fixture "$1" >/dev/null
    for i in {1..60}; do
        if docker exec "$db" pg_isready -q -h 127.0.0.1 -U fixture -d fixture; then
            if [[ "$1" == "$new" ]]; then
                test "$(docker inspect --format '{{.Config.User}}' "$db")" = postgres
                test "$(docker exec "$db" id -un)" = postgres
            fi
            select_db -c 'SHOW server_version' </dev/null
            return
        fi
        sleep 1
    done
    exit 1
}
function check_django() {
    docker run --rm --network "$net" -e DJANGO_SETTINGS_MODULE=project.settings.production \
        -e DB_USER=fixture -e DB_NAME=fixture -e DB_PASS -e SECRET_KEY -e DB_HOST=db -e DB_PORT=5432 \
        -e ALLOWED_HOSTS=localhost "$web" python manage.py "$@" </dev/null
}
function fingerprint() {
    select_db <<'SQL'
SELECT format('SELECT %L, count(*) FROM %I.%I;',tablename,schemaname,tablename)
FROM pg_tables WHERE schemaname='public' ORDER BY tablename
\gexec
SELECT md5(string_agg(val,',' ORDER BY id)) FROM public.rehearsal_sample;
SQL
}
function verify_copy() {
    fingerprint > "$dir/after"
    cmp "$dir/before" "$dir/after"
    check_django migrate --check
    check_django check --deploy
}
start_rehearsal_db "$old" "$vol"
check_django migrate --noinput --verbosity 0
select_db -c "CREATE TABLE rehearsal_sample(id int PRIMARY KEY, val text); INSERT INTO rehearsal_sample SELECT n, 'sample-'||n FROM generate_series(1,1000) n;" </dev/null
fingerprint > "$dir/before"
docker exec "$db" pg_dump -U fixture -Fc fixture > "$dir/backup"
echo "backup bytes $(wc -c < "$dir/backup"), checks $(wc -l < "$dir/before")"
start=$SECONDS
docker stop -t 45 "$db" >/dev/null
start_rehearsal_db "$new" "$vol"
echo "in-place restart $((SECONDS-start)) seconds"
verify_copy
docker stop -t 45 "$db" >/dev/null
start=$SECONDS
start_rehearsal_db "$old" "$restore"
docker exec -i "$db" pg_restore --exit-on-error --single-transaction -U fixture -d fixture < "$dir/backup"
verify_copy
echo "restore and checks $((SECONDS-start)) seconds"
