"""Persistencia de contas, sessoes e dados de treino.

Usa PostgreSQL quando DATABASE_URL esta definida e SQLite caso contrario.
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import psycopg
from psycopg.rows import dict_row


DEFAULT_DB_PATH = Path(__file__).resolve().parents[1] / "data" / "fitsaas.sqlite3"

SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS accounts (
        id TEXT PRIMARY KEY,
        email TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sessions (
        token_hash TEXT PRIMARY KEY,
        account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
        expires_at BIGINT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS account_state (
        account_id TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
        payload TEXT NOT NULL,
        revision INTEGER NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
)


class EmailAlreadyRegistered(Exception):
    pass


class RevisionConflict(Exception):
    pass


def using_postgres() -> bool:
    return bool(os.getenv("DATABASE_URL"))


class _Database:
    """Aceita o mesmo SQL (com placeholders '?') nos dois bancos."""

    def __init__(self, connection: Any, postgres: bool) -> None:
        self._connection = connection
        self._postgres = postgres

    def execute(self, sql: str, params: tuple = ()) -> Any:
        if self._postgres:
            sql = sql.replace("?", "%s")
        return self._connection.execute(sql, params)


@contextmanager
def _transaction() -> Iterator[_Database]:
    postgres = using_postgres()
    if postgres:
        connection = psycopg.connect(
            os.environ["DATABASE_URL"],
            row_factory=dict_row,
            connect_timeout=10,
            # Poolers em modo transacao (Supabase/Neon) nao aceitam
            # prepared statements persistentes.
            prepare_threshold=None,
        )
    else:
        path = Path(os.getenv("FITSAAS_DB_PATH") or DEFAULT_DB_PATH)
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")

    try:
        yield _Database(connection, postgres)
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db() -> None:
    with _transaction() as db:
        for statement in SCHEMA:
            db.execute(statement)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def create_account(
    account_id: str, email: str, password_hash: str, state: dict[str, Any]
) -> None:
    now = _now()
    try:
        with _transaction() as db:
            db.execute(
                "INSERT INTO accounts (id, email, password_hash, created_at) "
                "VALUES (?, ?, ?, ?)",
                (account_id, email, password_hash, now),
            )
            db.execute(
                "INSERT INTO account_state (account_id, payload, revision, updated_at) "
                "VALUES (?, ?, 1, ?)",
                (account_id, json.dumps(state, ensure_ascii=False), now),
            )
    except (sqlite3.IntegrityError, psycopg.errors.UniqueViolation) as exc:
        raise EmailAlreadyRegistered from exc


def find_account_by_email(email: str) -> dict[str, Any] | None:
    with _transaction() as db:
        row = db.execute(
            "SELECT id, email, password_hash FROM accounts WHERE email = ?", (email,)
        ).fetchone()
    return dict(row) if row else None


def create_session(
    token_hash: str, account_id: str, expires_at: int, now: int
) -> None:
    with _transaction() as db:
        db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        db.execute(
            "INSERT INTO sessions (token_hash, account_id, expires_at) VALUES (?, ?, ?)",
            (token_hash, account_id, expires_at),
        )


def find_account_by_session(token_hash: str, now: int) -> dict[str, Any] | None:
    with _transaction() as db:
        row = db.execute(
            "SELECT accounts.id, accounts.email FROM sessions "
            "JOIN accounts ON accounts.id = sessions.account_id "
            "WHERE sessions.token_hash = ? AND sessions.expires_at > ?",
            (token_hash, now),
        ).fetchone()
    return dict(row) if row else None


def delete_session(token_hash: str) -> None:
    with _transaction() as db:
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))


def load_state(account_id: str) -> dict[str, Any]:
    with _transaction() as db:
        row = db.execute(
            "SELECT payload, revision FROM account_state WHERE account_id = ?",
            (account_id,),
        ).fetchone()
    return {"state": json.loads(row["payload"]), "revision": row["revision"]}


def save_state(account_id: str, state: dict[str, Any], revision: int) -> int:
    """Grava apenas se `revision` ainda for a versao atual no banco."""
    with _transaction() as db:
        updated = db.execute(
            "UPDATE account_state SET payload = ?, revision = revision + 1, "
            "updated_at = ? WHERE account_id = ? AND revision = ?",
            (json.dumps(state, ensure_ascii=False), _now(), account_id, revision),
        ).rowcount
    if not updated:
        raise RevisionConflict
    return revision + 1
