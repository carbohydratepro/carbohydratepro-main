#!/usr/bin/env bash
# 稼働中の版と限定した構成フラグを取得する。環境変数値・設定本文・ユーザーデータは出力しない。
set -euo pipefail
function production_container() { docker-compose -f docker-compose-production.yml "$@" </dev/null; }
date -u +%FT%TZ
git rev-parse HEAD
for service in gunicorn cron nginx db; do
    id=$(production_container ps -q "$service")
    image=$(docker inspect -f '{{.Image}}' "$id")
    printf '%s ' "$service"
    docker image inspect -f '{{.Id}} {{json .RepoDigests}} {{.Architecture}}' "$image"
    case "$service" in
        gunicorn|cron) production_container exec -T "$service" python -B -c 'import sys,importlib.metadata as m; print(sys.version.split()[0], sorted((p.name,p.version) for p in m.distributions() if p.name.lower() in ("django","urllib3","gunicorn","brotlicffi","requests","psycopg2","factory-boy")))' ;;
        nginx) production_container exec -T nginx nginx -v 2>&1
             production_container exec -T nginx nginx -T 2>&1 | awk '
                 /syntax is ok|test is successful/{print}
                 /^[ \t]*ssl_protocols .*TLSv1.3/{tls++}
                 /^[ \t]*listen .*quic|^[ \t]*http3[ \t]+on/{quic++}
                 /^[ \t]*fastcgi_pass /{fast++}
                 /^[ \t]*mp4;/{mp4++}
                 /^[ \t]*underscores_in_headers[ \t]+on/{under++}
                 END{print "tls13",tls+0,"quic",quic+0,"fastcgi",fast+0,"mp4",mp4+0,"underscores",under+0}' ;;
        db) docker inspect -f 'DB configured user {{.Config.User}}' "$id"
            production_container exec -T db sh -ec 'exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "BEGIN READ ONLY; SHOW server_version; SELECT extname,extversion FROM pg_extension ORDER BY 1; COMMIT;"' ;;
    esac
done
production_container exec -T gunicorn python -B manage.py shell -c 'from django.db import connection
with connection.cursor() as c:
    c.execute("BEGIN READ ONLY")
    c.execute("SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication FROM pg_roles WHERE rolname=current_user")
    print("app role superuser,createdb,createrole,replication", c.fetchone())
    c.execute("""SELECT count(*) FILTER (WHERE am.amname IN ('\''gist'\'','\''gin'\'','\''spgist'\'')),
        count(*) FILTER (WHERE am.amname='\''btree'\'' AND EXISTS
          (SELECT FROM pg_attribute a WHERE a.attrelid=i.indexrelid AND a.atttypid=1042)),
        count(*) FILTER (WHERE NOT i.indisvalid)
        FROM pg_index i JOIN pg_class ic ON ic.oid=i.indexrelid
        JOIN pg_am am ON am.oid=ic.relam JOIN pg_namespace n ON n.oid=ic.relnamespace
        WHERE n.nspname='\''public'\''""")
    print("public gist-gin-spgist, bpchar-btree, invalid counts", c.fetchone())
    c.execute("""SELECT count(*) FROM information_schema.columns
        WHERE table_schema = %s AND udt_name IN (%s, %s)""", ("public", "xml", "_xml"))
    print("public XML columns", c.fetchone()[0])
    c.execute("SHOW server_encoding")
    print("server encoding", c.fetchone()[0])
    from django.conf import settings
    print("admin enabled", settings.ADMIN_ENABLED)
    c.execute("ROLLBACK")'
