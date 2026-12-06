#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../../../.." && pwd)"

REMOTE_HOST="${DEPLOY_HOST:-}"
BRANCH="main"
REMOTE_DIR="carbohydratepro"
COMPOSE_FILE="docker-compose-production.yml"

usage() {
    cat <<'EOF'
Usage:
  run-production-deploy.sh --host user@host [--branch main] [--remote-dir carbohydratepro]

Environment:
  DEPLOY_HOST may be used instead of --host.
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --host)
            REMOTE_HOST="${2:?--host requires a value}"
            shift 2
            ;;
        --branch)
            BRANCH="${2:?--branch requires a value}"
            shift 2
            ;;
        --remote-dir)
            REMOTE_DIR="${2:?--remote-dir requires a value}"
            shift 2
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "エラー: 不明な引数です: $1" >&2
            usage
            exit 1
            ;;
    esac
done

if [[ -z "${REMOTE_HOST}" ]]; then
    echo "エラー: --host または DEPLOY_HOST を指定してください。" >&2
    exit 1
fi

cd "${REPO_ROOT}"

for command_name in git ssh md5sum sed awk; do
    if ! command -v "${command_name}" >/dev/null 2>&1; then
        echo "エラー: 必須コマンドがありません: ${command_name}" >&2
        exit 1
    fi
done

if [[ ! -f "${COMPOSE_FILE}" ]]; then
    echo "エラー: ${COMPOSE_FILE} が見つかりません。" >&2
    exit 1
fi

if [[ -n "$(git status --porcelain)" ]]; then
    echo "エラー: 未コミット変更があります。デプロイ前に整理してください。" >&2
    git status --short >&2
    exit 1
fi

LOCAL_COMMIT="$(git rev-parse HEAD)"
echo "============================================"
echo " デプロイ対象"
echo " ホスト: ${REMOTE_HOST}"
echo " ブランチ: ${BRANCH}"
echo " ローカルコミット: ${LOCAL_COMMIT}"
echo " Compose: ${COMPOSE_FILE}"
echo "============================================"

read -r -p "本番デプロイを実行しますか？ (yes/NO): " confirm
if [[ "${confirm}" != "yes" ]]; then
    echo "デプロイを中止しました。"
    exit 1
fi

ssh "${REMOTE_HOST}" \
    "REMOTE_DIR=$(printf '%q' "${REMOTE_DIR}") BRANCH=$(printf '%q' "${BRANCH}") COMPOSE_FILE=$(printf '%q' "${COMPOSE_FILE}") bash -s" <<'REMOTE_UPDATE'
set -euo pipefail
cd "${REMOTE_DIR}"
git fetch origin
git checkout "${BRANCH}"
git pull --ff-only origin "${BRANCH}"
echo "本番コミット: $(git rev-parse HEAD)"

# 作業中は利用者にメンテナンス画面を出す。失敗時は有効のまま残し、原因確認後に手動で解除する。
ACTIVE_COMPOSE_FILE="$(docker inspect --format '{{ index .Config.Labels "com.docker.compose.project.config_files" }}' gunicorn 2>/dev/null || true)"
if [[ "${ACTIVE_COMPOSE_FILE}" != *docker-compose-dev.yml* && "${ACTIVE_COMPOSE_FILE}" != *docker-compose-production.yml* ]]; then
    ACTIVE_COMPOSE_FILE="${COMPOSE_FILE}"
fi
COMPOSE_FILE="${ACTIVE_COMPOSE_FILE}" bash scripts/maintenance-mode.sh on

# 稼働・停止コンテナが参照するイメージとボリュームを保持しながら、
# 7日より古い未使用イメージとBuildKitキャッシュだけを削除する。
docker image prune -a -f --filter until=168h
docker builder prune -a -f --filter until=168h
docker-compose -f "${COMPOSE_FILE}" build
mkdir -p static_root media logs
docker-compose -f "${ACTIVE_COMPOSE_FILE}" down
for source in django_debug.log security.log django_debug.log.[0-9]* security.log.[0-9]*; do
    if [[ -f "${source}" ]]; then
        mv -- "${source}" logs/
    fi
done
docker-compose -f "${COMPOSE_FILE}" run --rm --no-deps --user 0 --cap-add CHOWN --entrypoint sh gunicorn \
    -c 'chown -R 1000:1000 /code/static_root /code/media /var/log/carbohydratepro'
touch logs/django_debug.log logs/security.log
docker-compose -f "${COMPOSE_FILE}" up -d

for attempt in $(seq 1 30); do
    if docker-compose -f "${COMPOSE_FILE}" exec -T gunicorn python -c \
        "import django; django.setup(); print('ready')" </dev/null 2>/dev/null | grep -q "ready"; then
        echo "gunicorn準備完了（${attempt}秒）"
        break
    fi
    if [[ "${attempt}" -eq 30 ]]; then
        docker-compose -f "${COMPOSE_FILE}" logs --tail=50 gunicorn
        exit 1
    fi
    sleep 1
done

docker-compose -f "${COMPOSE_FILE}" exec -T gunicorn python manage.py migrate --noinput </dev/null
docker-compose -f "${COMPOSE_FILE}" exec -T gunicorn python manage.py collectstatic --noinput </dev/null
if [[ -x scripts/install-production-docker-maintenance.sh ]]; then
    scripts/install-production-docker-maintenance.sh
fi
if [[ -x scripts/install-production-log-archive.sh ]]; then
    scripts/install-production-log-archive.sh
fi
REMOTE_UPDATE

if ! compgen -G "static/app/*.js" >/dev/null; then
    echo "エラー: ローカルの static/app/*.js が見つかりません。" >&2
    exit 1
fi

LOCAL_HASHES="$(cd static/app && md5sum ./*.js | sed 's|\./||')"
REMOTE_HASHES="$(ssh "${REMOTE_HOST}" \
    "cd $(printf '%q' "${REMOTE_DIR}")/static_root/app && md5sum ./*.js 2>/dev/null | sed 's|\./||'")"

HASH_ERRORS=0
while IFS=' ' read -r local_hash filename; do
    remote_hash="$(printf '%s\n' "${REMOTE_HASHES}" | awk -v file="${filename}" '$2 == file { print $1 }')"
    if [[ -z "${remote_hash}" ]]; then
        echo "NG ${filename}: 本番に存在しません。"
        HASH_ERRORS=$((HASH_ERRORS + 1))
    elif [[ "${local_hash}" != "${remote_hash}" ]]; then
        echo "NG ${filename}: ハッシュが一致しません。"
        HASH_ERRORS=$((HASH_ERRORS + 1))
    else
        echo "OK ${filename}"
    fi
done <<< "${LOCAL_HASHES}"

if [[ "${HASH_ERRORS}" -gt 0 ]]; then
    echo "エラー: ${HASH_ERRORS}件の静的ファイル検証に失敗しました。" >&2
    exit 1
fi

ssh "${REMOTE_HOST}" \
    "REMOTE_DIR=$(printf '%q' "${REMOTE_DIR}") COMPOSE_FILE=$(printf '%q' "${COMPOSE_FILE}") bash -s" <<'REMOTE_VERIFY'
set -euo pipefail
cd "${REMOTE_DIR}"
docker-compose -f "${COMPOSE_FILE}" restart nginx
docker-compose -f "${COMPOSE_FILE}" ps
docker-compose -f "${COMPOSE_FILE}" exec -T nginx nginx -t </dev/null

health_origin="http://localhost:8000"
if [[ -f .env ]] && grep -q '^NGINX_PORT=443$' .env; then
    site_domain="$(docker-compose -f "${COMPOSE_FILE}" exec -T gunicorn python -c \
        'import django; django.setup(); from django.conf import settings; print(settings.SITE_DOMAIN)' </dev/null)"
    if [[ ! "$site_domain" =~ ^[A-Za-z0-9.-]+$ ]]; then
        echo 'エラー: HTTPSヘルスチェック用ドメインが不正です。' >&2
        exit 1
    fi
    health_origin="https://${site_domain}"
fi

for file in app.js task.js transaction.js styles.css; do
    status="$(curl --max-time 15 -sS -o /dev/null -w "%{http_code}" \
        "${health_origin}/static/app/${file}?deploy_check=$(date +%s)")"
    if [[ "${status}" != "200" ]]; then
        echo "エラー: /static/app/${file} (${status})" >&2
        exit 1
    fi
    echo "OK /static/app/${file} (${status})"
done

bash scripts/maintenance-mode.sh off
status="$(curl --max-time 15 -sS -o /dev/null -w "%{http_code}" "${health_origin}/login/")"
if [[ "${status}" != "200" ]]; then
    echo "エラー: メンテナンス解除後の /login/ が ${status} です。" >&2
    exit 1
fi
echo "OK /login/ (${status}) メンテナンス解除済み"
REMOTE_VERIFY

echo "デプロイ完了: ${REMOTE_HOST} ${BRANCH}"
