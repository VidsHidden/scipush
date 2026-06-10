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
class Subscription:
    id: int
    email: str
    token: str
    config: dict


def connect(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS subscriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL,
            token TEXT NOT NULL UNIQUE,
            config_json TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            created_at_utc TEXT NOT NULL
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
    return conn


def pg_connect():
    import psycopg

    return psycopg.connect(database_url())


def ensure_pg_schema() -> None:
    with pg_connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS subscriptions (
                id SERIAL PRIMARY KEY,
                email TEXT NOT NULL,
                token TEXT NOT NULL UNIQUE,
                config_json TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                created_at_utc TEXT NOT NULL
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


def save_subscription(email: str, config: dict) -> str:
    token = secrets.token_urlsafe(24)
    now = datetime.now(UTC).isoformat(timespec="seconds")
    if database_url():
        ensure_pg_schema()
        with pg_connect() as conn:
            conn.execute(
                """
                INSERT INTO subscriptions (email, token, config_json, active, created_at_utc)
                VALUES (%s, %s, %s, 1, %s)
                """,
                (email, token, json.dumps(config, ensure_ascii=False), now),
            )
        return token
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO subscriptions (email, token, config_json, active, created_at_utc)
            VALUES (?, ?, ?, 1, ?)
            """,
            (email, token, json.dumps(config, ensure_ascii=False), now),
        )
    return token


def list_active_subscriptions() -> list[Subscription]:
    if database_url():
        ensure_pg_schema()
        with pg_connect() as conn:
            rows = conn.execute(
                """
                SELECT id, email, token, config_json
                FROM subscriptions
                WHERE active = 1
                ORDER BY id
                """
            ).fetchall()
        return [
            Subscription(id=row[0], email=row[1], token=row[2], config=json.loads(row[3]))
            for row in rows
        ]
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT id, email, token, config_json
            FROM subscriptions
            WHERE active = 1
            ORDER BY id
            """
        ).fetchall()
    return [
        Subscription(id=row[0], email=row[1], token=row[2], config=json.loads(row[3]))
        for row in rows
    ]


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
