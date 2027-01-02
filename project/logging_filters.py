"""予定されたメンテナンスの503だけを通常の運用記録にする。"""

import logging


class PlannedMaintenanceFilter(logging.Filter):
    """計画停止に伴う応答の記録を区別するフィルター。"""

    def filter(self, record: logging.LogRecord) -> bool:
        if self.is_planned(record):
            record.levelno = logging.INFO
            record.levelname = "INFO"
            record.msg = "Planned maintenance response"
            record.args = ()
        return True

    @staticmethod
    def is_planned(record: logging.LogRecord) -> bool:
        """明示的に計画停止として処理した503応答だけを識別する。"""
        request = getattr(record, "request", None)
        return getattr(record, "status_code", None) == 503 and getattr(
            request, "_planned_maintenance_response", False
        )
