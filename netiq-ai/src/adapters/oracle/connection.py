"""Oracle connection adapter with optional bounded connection pooling.

Opens connections as the read-only database user (ORACLE_USER, ORACLE_PASSWORD, ORACLE_DSN in .env).
ORACLE_SCHEMA, when set, is where table names without a schema are read from (NETIQ's tables, another owner).
The oracledb package is loaded only here, so the rest of the app runs without it.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Any, Callable, Iterator

from src.settings.env import settings


def connect():
    """A new Oracle connection as the read-only user. The caller closes it."""
    import oracledb

    oracledb.defaults.fetch_lobs = False  # long text comes back as text: LOB objects can't be read once closed
    if not (settings.oracle_user and settings.oracle_password and settings.oracle_dsn):
        raise RuntimeError("Set ORACLE_USER, ORACLE_PASSWORD and ORACLE_DSN in .env to run SQL on Oracle.")
    conn = oracledb.connect(
        user=settings.oracle_user,
        password=settings.oracle_password.get_secret_value(),
        dsn=settings.oracle_dsn,
    )
    if settings.oracle_schema:
        conn.current_schema = settings.oracle_schema  # same as ALTER SESSION SET CURRENT_SCHEMA, no SQL text built
    return conn


class OracleConnectionPool:
    """Bounded read-only Oracle session pool wrapper (lazy; never connects unless acquired)."""

    def __init__(
        self,
        *,
        min_size: int = 1,
        max_size: int = 4,
        acquire_timeout_seconds: float = 5.0,
        pool_factory: Callable[..., Any] | None = None,
    ) -> None:
        self.min_size = max(1, min_size)
        self.max_size = max(self.min_size, max_size)
        self.acquire_timeout_seconds = max(0.5, acquire_timeout_seconds)
        self._pool_factory = pool_factory
        self._lock = threading.Lock()
        self._pool: Any = None

    def _ensure_pool(self) -> Any:
        with self._lock:
            if self._pool is None:
                if self._pool_factory is not None:
                    self._pool = self._pool_factory(min=self.min_size, max=self.max_size)
                else:
                    import oracledb

                    oracledb.defaults.fetch_lobs = False
                    if not (settings.oracle_user and settings.oracle_password and settings.oracle_dsn):
                        raise RuntimeError("Set ORACLE_USER, ORACLE_PASSWORD and ORACLE_DSN in .env to run SQL on Oracle.")
                    self._pool = oracledb.create_pool(
                        user=settings.oracle_user,
                        password=settings.oracle_password.get_secret_value(),
                        dsn=settings.oracle_dsn,
                        min=self.min_size,
                        max=self.max_size,
                        increment=1,
                        getmode=oracledb.POOL_GETMODE_TIMEDWAIT,
                        wait_timeout=int(self.acquire_timeout_seconds * 1000),
                    )
            return self._pool

    @contextmanager
    def acquire(self) -> Iterator[Any]:
        pool = self._ensure_pool()
        conn = pool.acquire()
        try:
            if hasattr(conn, "ping"):
                conn.ping()
            if settings.oracle_schema:
                conn.current_schema = settings.oracle_schema
            yield conn
        finally:
            try:
                if hasattr(conn, "rollback"):
                    conn.rollback()
            finally:
                pool.release(conn) if hasattr(pool, "release") else conn.close()

    def close(self) -> None:
        with self._lock:
            if self._pool is not None and hasattr(self._pool, "close"):
                self._pool.close()
                self._pool = None
