"""Logging estructurado: una línea JSON a stdout (→ CloudWatch)."""
import json
import logging
import sys
from datetime import datetime, timezone

log = logging.getLogger("condo")


class _JSONFormatter(logging.Formatter):
    def format(self, record):
        level = {"WARNING": "WARN", "CRITICAL": "ERROR"}.get(record.levelname, record.levelname)
        out = {"time": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
               "level": level, "msg": record.getMessage(), **getattr(record, "attrs", {})}
        if record.exc_info:
            out["trace"] = self.formatException(record.exc_info)
        return json.dumps(out, ensure_ascii=False, default=str)


def setup_logger(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_JSONFormatter())
    log.handlers = [handler]
    log.propagate = False
    log.setLevel({"debug": logging.DEBUG, "warn": logging.WARNING,
                  "error": logging.ERROR}.get(level.lower(), logging.INFO))
