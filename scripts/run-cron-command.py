"""allowlist済みのDjango管理コマンドを非root cronジョブから実行する。"""

import json
import os
import sys


COMMANDS = {
    "history-cleanup": ["prune_edit_history"],
    "recurring": ["execute_recurring_payments"],
    "security-urgent": ["check_security_log", "--urgent"],
    "security-daily": ["check_security_log", "--hours", "24"],
    "calendar-sync": ["sync_external_calendars"],
}
ENVIRONMENT_FILE = "/run/carbohydratepro/environment.json"


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        raise SystemExit("許可されていないcronジョブです")

    with open(ENVIRONMENT_FILE, encoding="utf-8") as environment_file:
        environment = json.load(environment_file)
    if not isinstance(environment, dict) or not all(
        isinstance(key, str) and isinstance(value, str) for key, value in environment.items()
    ):
        raise SystemExit("cron実行環境が不正です")

    os.chdir("/code")
    arguments = [sys.executable, "manage.py", *COMMANDS[sys.argv[1]]]
    os.execve(sys.executable, arguments, environment)


if __name__ == "__main__":
    main()
