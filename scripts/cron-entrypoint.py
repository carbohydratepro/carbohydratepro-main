"""cronへ必要な実行時環境をtmpfs経由で安全に渡して起動する。"""

import json
import os

RUNTIME_DIR = "/run/carbohydratepro"
ENVIRONMENT_FILE = f"{RUNTIME_DIR}/environment.json"
CRON_LOG = "/var/log/cron.log"
APP_UID = 1000
APP_GID = 1000


def main() -> None:
    """環境を整えて定期処理の実行を開始する。"""
    os.makedirs(RUNTIME_DIR, mode=0o750, exist_ok=True)
    os.chown(RUNTIME_DIR, 0, APP_GID)

    descriptor = os.open(
        ENVIRONMENT_FILE,
        os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW,
        0o640,
    )
    with os.fdopen(descriptor, "w", encoding="utf-8") as environment_file:
        json.dump(dict(os.environ), environment_file)
    os.chown(ENVIRONMENT_FILE, 0, APP_GID)
    os.chmod(ENVIRONMENT_FILE, 0o640)

    descriptor = os.open(
        CRON_LOG,
        os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW,
        0o640,
    )
    os.close(descriptor)
    os.chmod(CRON_LOG, 0o640)
    os.chown(CRON_LOG, APP_UID, APP_GID)

    os.execl("/bin/sh", "sh", "-c", "/usr/sbin/cron && exec /usr/bin/tail -F /var/log/cron.log")


if __name__ == "__main__":
    main()
