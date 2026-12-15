"""Durable LangGraph checkpoint manager supporting SQLite (dev/test) and PostgreSQL (production)."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Iterator

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.sqlite import SqliteSaver

from ..config import Config


def deterministic_thread_id(workspace_id: str, job_id: str, run_number: int = 1) -> str:
    """Stable, tenant-scoped thread ID preserved across retries and worker restarts."""
    return f"ws:{workspace_id}:job:{job_id}:run:{run_number}"


def _pg_conninfo(dsn: str) -> str:
    if dsn.startswith("postgresql+psycopg://"):
        return "postgresql://" + dsn.removeprefix("postgresql+psycopg://")
    return dsn


@contextmanager
def open_checkpointer(conf: Config) -> Iterator[BaseCheckpointSaver]:
    """Open a durable checkpointer backed by PostgreSQL in prod or SQLite file storage locally."""
    dsn = conf.dsn
    if dsn.startswith("postgresql"):
        conninfo = _pg_conninfo(dsn)
        with PostgresSaver.from_conn_string(conninfo) as saver:
            saver.setup()
            yield saver
        return

    conf.data_dir.mkdir(parents=True, exist_ok=True)
    cp_path = conf.data_dir / "langgraph_checkpoints.sqlite"
    conn = sqlite3.connect(str(cp_path), check_same_thread=False, timeout=15.0)
    try:
        conn.execute("PRAGMA busy_timeout=15000")
        try:
            conn.execute("PRAGMA journal_mode=WAL")
        except sqlite3.OperationalError:
            pass
        saver = SqliteSaver(conn)
        saver.setup()
        yield saver
    finally:
        conn.close()
