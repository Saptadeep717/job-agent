"""Structured logging to stderr: logfmt text (default) or one JSON object per line.

Convention: the message is a short, fixed event name and the details go in `extra`, e.g.
    log.warning("board_failed", extra={"board": "greenhouse:acme", "error": "HTTP 503"})
→ text:  ts=2026-12-17T10:00:00+0530 level=WARNING logger=job_agent.pipeline.discover
         event=board_failed board=greenhouse:acme error="HTTP 503"
→ json:  {"ts": "...", "level": "WARNING", "logger": "...", "event": "board_failed", ...}
Never pass secrets or personal data (resume content, emails, phone numbers) to a log call.
User-facing command output goes to stdout via typer.echo; logs go to stderr.
"""

import json
import logging
import sys
from typing import Any, Literal

# Attributes every LogRecord has; anything else on a record came from `extra=`.
_STANDARD = set(vars(logging.makeLogRecord({}))) | {"message", "asctime", "taskName"}
_DATE = "%Y-%m-%dT%H:%M:%S%z"


def _fields(record: logging.LogRecord) -> dict[str, Any]:
    return {k: v for k, v in vars(record).items() if k not in _STANDARD and not k.startswith("_")}


def _logfmt_value(value: Any) -> str:
    text = str(value)
    if text == "" or any(c in text for c in ' "=\n\t'):
        return json.dumps(text, ensure_ascii=False)  # quoted, with escapes
    return text


class LogfmtFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        pairs: dict[str, Any] = {
            "ts": self.formatTime(record, _DATE),
            "level": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
            **_fields(record),
        }
        if record.exc_info:
            pairs["exc"] = self.formatException(record.exc_info)
        return " ".join(f"{k}={_logfmt_value(v)}" for k, v in pairs.items())


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        doc: dict[str, Any] = {
            "ts": self.formatTime(record, _DATE),
            "level": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
            **_fields(record),
        }
        if record.exc_info:
            doc["exc"] = self.formatException(record.exc_info)
        return json.dumps(doc, ensure_ascii=False, default=str)


def configure_logging(level: str = "INFO", fmt: Literal["text", "json"] = "text") -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter() if fmt == "json" else LogfmtFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)
    # Quieten noisy third-party loggers.
    for name in ("httpx", "httpcore", "urllib3"):
        logging.getLogger(name).setLevel(logging.WARNING)
