#!/usr/bin/env bash
# A disposable, non-networked source for the encrypted restore test.
set -euo pipefail
cd "$(dirname "$0")/../.."
image=$(awk '$1=="image:" && $2 ~ /^postgres:/{print $2}' docker-compose-production.yml)
[[ "$image" =~ ^postgres:16\.[0-9]+@sha256:[a-f0-9]{64}$ ]]
fixture=$(docker run --pull=never --rm --network=none -d --user postgres --cap-drop ALL \
  --security-opt no-new-privileges --tmpfs /var/lib/postgresql/data:uid=999,gid=999,mode=0700 \
  -e POSTGRES_USER=fixture -e POSTGRES_DB=fixture -e POSTGRES_HOST_AUTH_METHOD=trust "$image")
trap 'docker stop -t 2 "$fixture" >/dev/null' EXIT
for i in {1..50}; do
    if docker exec "$fixture" pg_isready -q -h 127.0.0.1 -U fixture -d fixture; then break; fi
    sleep 0.3
done
docker exec -i "$fixture" psql -v ON_ERROR_STOP=1 -U fixture -d fixture >/dev/null <<'SQL'
CREATE TABLE django_migrations (id bigserial primary key, name text);
INSERT INTO django_migrations (name) VALUES ('日本語'),(NULL),('COPY f'),('日本語');
CREATE TABLE fixture (id serial primary key, content text);
INSERT INTO fixture (content) VALUES (E'a\nb\tc'), ('\.'), ('SELECT pg_catalog.setval(');
CREATE TABLE recipe (owner_id bigint, photo text);
INSERT INTO recipe VALUES (21, 'cooking/21/fixture.jpg');
CREATE TABLE empty_table (id serial primary key);
SELECT setval('fixture_id_seq', 57, false);
SQL
FIXTURE_CONTAINER="$fixture" FIXTURE_IMAGE="$image" python3 -m scripts.tests.test_db_backup -v
