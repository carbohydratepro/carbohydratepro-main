"""allowlist済みのDjango管理コマンドを非root cronジョブから実行する。"""

import json
import os
import sys
from typing import TypeGuard, cast

COMMANDS = {
    "history-cleanup": ["prune_edit_history"],
    "recurring": ["execute_recurring_payments"],
    "security-urgent": ["check_security_log", "--urgent"],
    "security-daily": ["check_security_log", "--hours", "24"],
    "calendar-sync": ["sync_external_calendars"],
}
ENVIRONMENT_FILE = "/run/carbohydratepro/environment.json"


def valid_environment(value: object) -> TypeGuard[dict[str, str]]:
    """環境変数の名前と値がすべて文字列かを確認する。"""
    if not isinstance(value, dict):
        return False
    return all(
        isinstance(k, str) and isinstance(v, str)
        for k, v in cast(dict[object, object], value).items()
    )


def main() -> None:
    """指定された定期処理を実行する。"""
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        raise SystemExit("許可されていないcronジョブです")

    with open(ENVIRONMENT_FILE, encoding="utf-8") as environment_file:
        environment = json.load(environment_file)
    if not valid_environment(environment):
        raise SystemExit("cron実行環境が不正です")

    os.chdir("/code")
    arguments = [sys.executable, "manage.py", *COMMANDS[sys.argv[1]]]
    os.execve(sys.executable, arguments, environment)


if __name__ == "__main__":
    main()
