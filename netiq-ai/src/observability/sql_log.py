"""logs/sql_queries.log: every query the SQL Agent wrote, next to the question it was for and the time it took, as plain lines.

    Time     : 2026-12-30T10:08:48 | User: mukul
    Question : how many circles data are present
    SQL      : SELECT t1.CIRCLE, COUNT(*) AS RECORD_COUNT FROM NODE_DATA t1 WHERE ... | Values: {}
    Result   : 19 rows | SQL time: 156 ms | Full answer: 613.9 ms

The full answer's time is known only when the chat replies, so the queries of a question are kept until then.
"""
from __future__ import annotations

import logging
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from typing import Any, Iterator

from src.observability.logging import redact

log = logging.getLogger("netiq.sql")
_queries: ContextVar[list[Any] | None] = ContextVar("sql_queries", default=None)


@contextmanager
def of_question(question: str, username: str) -> Iterator[None]:
    """Everything the SQL Agent does in here belongs to this question."""
    asked, t0, results = datetime.now(), time.perf_counter(), []
    token = _queries.set(results)
    try:
        yield
    finally:
        _queries.reset(token)
        for res in results:
            _write(res, question, username, asked, (time.perf_counter() - t0) * 1000)


def add(res: Any, username: str) -> None:
    """One SQLAgentResult. Asked outside the chat (the agent test page), it is written at once."""
    if not (res.final_sql or res.generated_sql or res.llm_invoked):
        return  # no query was written: a question outside the database, a refused circle
    results = _queries.get()
    if results is None:
        _write(res, res.question, username, datetime.now(), res.total_latency_ms)
    else:
        results.append(res)


def _write(res: Any, question: str, username: str, asked: datetime, full_ms: float) -> None:
    ran = res.execution_status in ("EXECUTED", "FAILED")
    if res.execution_status == "EXECUTED":
        outcome = f"{len(res.rows)} row{'' if len(res.rows) == 1 else 's'}{' (there are more)' if res.truncated else ''}"
    elif ran:
        outcome = f"FAILED: {res.execution_error or res.answer}"
    else:
        outcome = f"NOT RUN: {res.validation_error or res.answer}"
    times = ([f"Writing the SQL: {res.generation_latency_ms} ms"] if res.llm_invoked else []) + ([f"SQL time: {res.execution_latency_ms} ms"] if ran else [])
    log.info("\n".join((
        f"Time     : {asked.isoformat(timespec='seconds')} | User: {_line(username)}",
        f"Question : {_line(question)}",
        f"SQL      : {_line(res.final_sql or res.generated_sql or '-')} | Values: {_line(str(res.bind_parameters or {}))}",
        " | ".join((f"Result   : {_line(outcome)}", *times, f"Full answer: {full_ms:.1f} ms")),
        "")))


def _line(text: str) -> str:
    """On one line, so a question can't write an entry of its own, and without passwords."""
    return " ".join(redact(text).split())
