#!/usr/bin/env bash
# No DB dependency. Use the existing operator address without exposing any settings.
set -eu
if ! docker exec -i gunicorn python - >/dev/null 2>&1 <<'PY'
from django.conf import settings
from django.core.mail import get_connection, send_mail

sent = send_mail(
    subject="[CarbohydratePro] 本番DBのバックアップ処理に失敗しました",
    message="S3への保存または月次復元確認に失敗しました。"
            "本番の carbohydratepro-db-backup.service を確認してください。",
    from_email=settings.DEFAULT_FROM_EMAIL,
    recipient_list=[settings.SECURITY_ALERT_EMAIL],
    connection=get_connection(timeout=15),
    fail_silently=False,
)
if sent != 1:
    raise SystemExit(1)
PY
then
    echo 'DB backup alert delivery failed' >&2
    exit 1
fi
