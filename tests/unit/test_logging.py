"""Structured logs: logfmt (default) and JSON lines, with fields from `extra`."""

import json
import logging

from job_agent.logging_setup import JsonFormatter, LogfmtFormatter


def _record(**extra: object) -> logging.LogRecord:
    record = logging.LogRecord(
        "job_agent.test", logging.WARNING, __file__, 1, "board_failed", None, None
    )
    for k, v in extra.items():
        setattr(record, k, v)
    return record


def test_logfmt_has_event_and_fields_with_safe_quoting() -> None:
    line = LogfmtFormatter().format(_record(board="greenhouse:acme", error='HTTP 503 "busy"'))
    assert " level=WARNING " in line
    assert " logger=job_agent.test " in line
    assert " event=board_failed " in line
    assert " board=greenhouse:acme " in line
    assert line.endswith('error="HTTP 503 \\"busy\\""')  # spaces and quotes escaped


def test_json_lines_are_parseable() -> None:
    doc = json.loads(JsonFormatter().format(_record(attempt=2, wait_s=1.5)))
    assert doc["event"] == "board_failed"
    assert doc["level"] == "WARNING"
    assert doc["attempt"] == 2
    assert doc["wait_s"] == 1.5
    assert "ts" in doc


def test_standard_record_attributes_are_not_repeated_as_fields() -> None:
    doc = json.loads(JsonFormatter().format(_record()))
    assert set(doc) == {"ts", "level", "logger", "event"}
