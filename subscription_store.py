from __future__ import annotations

import json
import os
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


UTC = timezone.utc
DB_PATH = Path("data/subscriptions.sqlite3")


def database_url() -> str:
    return os.environ.get("DATABASE_URL", "")


@dataclass(frozen=True)
class User:
    id: int
    email: str
    created_at_utc: str


@dataclass(frozen=True)
class Subscription:
    id: int
    email: str
    token: str
    config: dict
    user_id: int | None = None


def connect(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS subscriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            email TEXT NOT NULL,
            token TEXT NOT NULL UNIQUE,
            config_json TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            created_at_utc TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS subscription_seen_papers (
            subscription_id INTEGER NOT NULL,
            pmid TEXT NOT NULL,
            first_seen_utc TEXT NOT NULL,
            PRIMARY KEY (subscription_id, pmid)
        )
        """
    )
    ensure_sqlite_columns(conn)
    return conn


def ensure_sqlite_columns(conn: sqlite3.Connection) -> None:
    columns = {row[1] for row in conn.execute("PRAGMA table_info(subscriptions)").fetchall()}
    if "user_id" not in columns:
        conn.execute("ALTER TABLE subscriptions ADD COLUMN user_id INTEGER")


def pg_connect():
    import psycopg

    return psycopg.connect(database_url())


def ensure_pg_schema() -> None:
    with pg_connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at_utc TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS subscriptions (
                id SERIAL PRIMARY KEY,
                user_id INTEGER REFERENCES users(id),
                email TEXT NOT NULL,
                token TEXT NOT NULL UNIQUE,
                config_json TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                created_at_utc TEXT NOT NULL
            )
            """
        )
        conn.execute("ALTER TABLE subscriptions ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users(id)")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS subscription_seen_papers (
                subscription_id INTEGER NOT NULL,
                pmid TEXT NOT NULL,
                first_seen_utc TEXT NOT NULL,
                PRIMARY KEY (subscription_id, pmid)
            )
            """
        )


def create_user(email: str, password_hash: str) -> User:
    normalized = email.strip().lower()
    now = datetime.now(UTC).isoformat(timespec="seconds")
    if database_url():
        ensure_pg_schema()
        with pg_connect() as conn:
            row = conn.execute(
                """
                INSERT INTO users (email, password_hash, created_at_utc)
                VALUES (%s, %s, %s)
                RETURNING id, email, created_at_utc
                """,
                (normalized, password_hash, now),
            ).fetchone()
        return User(id=row[0], email=row[1], created_at_utc=row[2])
    with connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO users (email, password_hash, created_at_utc)
            VALUES (?, ?, ?)
            """,
            (normalized, password_hash, now),
        )
        user_id = cur.lastrowid
    return User(id=user_id, email=normalized, created_at_utc=now)


def get_user_by_email(email: str) -> tuple[User, str] | None:
    normalized = email.strip().lower()
    if database_url():
        ensure_pg_schema()
        with pg_connect() as conn:
            row = conn.execute(
                "SELECT id, email, password_hash, created_at_utc FROM users WHERE email = %s",
                (normalized,),
            ).fetchone()
    else:
        with connect() as conn:
            row = conn.execute(
                "SELECT id, email, password_hash, created_at_utc FROM users WHERE email = ?",
                (normalized,),
            ).fetchone()
    if row is None:
        return None
    return User(id=row[0], email=row[1], created_at_utc=row[3]), row[2]


def get_user_by_id(user_id: int) -> User | None:
    if database_url():
        ensure_pg_schema()
        with pg_connect() as conn:
            row = conn.execute(
                "SELECT id, email, created_at_utc FROM users WHERE id = %s",
                (user_id,),
            ).fetchone()
    else:
        with connect() as conn:
            row = conn.execute(
                "SELECT id, email, created_at_utc FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
    if row is None:
        return None
    return User(id=row[0], email=row[1], created_at_utc=row[2])


def save_subscription(email: str, config: dict, user_id: int | None = None) -> str:
    token = secrets.token_urlsafe(24)
    now = datetime.now(UTC).isoformat(timespec="seconds")
    if database_url():
        ensure_pg_schema()
        with pg_connect() as conn:
            conn.execute(
                """
                INSERT INTO subscriptions (user_id, email, token, config_json, active, created_at_utc)
                VALUES (%s, %s, %s, %s, 1, %s)
                """,
                (user_id, email, token, json.dumps(config, ensure_ascii=False), now),
            )
        return token
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO subscriptions (user_id, email, token, config_json, active, created_at_utc)
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            (user_id, email, token, json.dumps(config, ensure_ascii=False), now),
        )
    return token


def rows_to_subscriptions(rows) -> list[Subscription]:
    return [
        Subscription(id=row[0], email=row[1], token=row[2], config=json.loads(row[3]), user_id=row[4])
        for row in rows
    ]


def list_active_subscriptions() -> list[Subscription]:
    if database_url():
        ensure_pg_schema()
        with pg_connect() as conn:
            rows = conn.execute(
                """
                SELECT id, email, token, config_json, user_id
                FROM subscriptions
                WHERE active = 1
                ORDER BY id
                """
            ).fetchall()
        return rows_to_subscriptions(rows)
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT id, email, token, config_json, user_id
            FROM subscriptions
            WHERE active = 1
            ORDER BY id
            """
        ).fetchall()
    return rows_to_subscriptions(rows)


def list_user_subscriptions(user_id: int) -> list[Subscription]:
    if database_url():
        ensure_pg_schema()
        with pg_connect() as conn:
            rows = conn.execute(
                """
                SELECT id, email, token, config_json, user_id
                FROM subscriptions
                WHERE active = 1 AND user_id = %s
                ORDER BY id DESC
                """,
                (user_id,),
            ).fetchall()
        return rows_to_subscriptions(rows)
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT id, email, token, config_json, user_id
            FROM subscriptions
            WHERE active = 1 AND user_id = ?
            ORDER BY id DESC
            """,
            (user_id,),
        ).fetchall()
    return rows_to_subscriptions(rows)


def deactivate_user_subscription(subscription_id: int, user_id: int) -> bool:
    if database_url():
        ensure_pg_schema()
        with pg_connect() as conn:
            cur = conn.execute(
                "UPDATE subscriptions SET active = 0 WHERE id = %s AND user_id = %s AND active = 1",
                (subscription_id, user_id),
            )
            return cur.rowcount > 0
    with connect() as conn:
        cur = conn.execute(
            "UPDATE subscriptions SET active = 0 WHERE id = ? AND user_id = ? AND active = 1",
            (subscription_id, user_id),
        )
        return cur.rowcount > 0


def unseen_pmids(subscription_id: int, pmids: list[str]) -> list[str]:
    if not pmids:
        return []
    if database_url():
        ensure_pg_schema()
        with pg_connect() as conn:
            rows = conn.execute(
                """
                SELECT pmid
                FROM subscription_seen_papers
                WHERE subscription_id = %s AND pmid = ANY(%s)
                """,
                (subscription_id, pmids),
            ).fetchall()
        seen = {row[0] for row in rows}
        return [pmid for pmid in pmids if pmid not in seen]
    placeholders = ",".join("?" for _ in pmids)
    with connect() as conn:
        rows = conn.execute(
            f"""
            SELECT pmid
            FROM subscription_seen_papers
            WHERE subscription_id = ? AND pmid IN ({placeholders})
            """,
            [subscription_id, *pmids],
        ).fetchall()
    seen = {row[0] for row in rows}
    return [pmid for pmid in pmids if pmid not in seen]


def mark_seen(subscription_id: int, pmids: list[str]) -> None:
    if not pmids:
        return
    now = datetime.now(UTC).isoformat(timespec="seconds")
    if database_url():
        ensure_pg_schema()
        with pg_connect() as conn:
            conn.executemany(
                """
                INSERT INTO subscription_seen_papers
                (subscription_id, pmid, first_seen_utc)
                VALUES (%s, %s, %s)
                ON CONFLICT (subscription_id, pmid) DO NOTHING
                """,
                [(subscription_id, pmid, now) for pmid in pmids],
            )
        return
    with connect() as conn:
        conn.executemany(
            """
            INSERT OR IGNORE INTO subscription_seen_papers
            (subscription_id, pmid, first_seen_utc)
            VALUES (?, ?, ?)
            """,
            [(subscription_id, pmid, now) for pmid in pmids],
        )


def unsubscribe(token: str) -> bool:
    if database_url():
        ensure_pg_schema()
        with pg_connect() as conn:
            cur = conn.execute(
                "UPDATE subscriptions SET active = 0 WHERE token = %s AND active = 1",
                (token,),
            )
            return cur.rowcount > 0
    with connect() as conn:
        cur = conn.execute(
            "UPDATE subscriptions SET active = 0 WHERE token = ? AND active = 1",
            (token,),
        )
        return cur.rowcount > 0
