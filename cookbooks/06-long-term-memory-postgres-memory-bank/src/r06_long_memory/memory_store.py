"""Durable tenant-isolated user memory store (SQLite local, Postgres-compatible schema)."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from typing import Any


class DurableUserMemoryStore:
    """Persists verified user preferences across threads and process restarts."""

    def __init__(self, db_path: str = ":memory:") -> None:
        self.db_path = db_path
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_memories (
                user_id TEXT NOT NULL,
                mem_key TEXT NOT NULL,
                mem_value TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (user_id, mem_key)
            )
            """
        )
        self._conn.commit()

    def upsert(self, *, user_id: str, key: str, value: str) -> dict[str, Any]:
        now = datetime.now(UTC).isoformat()
        self._conn.execute(
            """
            INSERT INTO user_memories (user_id, mem_key, mem_value, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, mem_key) DO UPDATE SET
                mem_value = excluded.mem_value,
                updated_at = excluded.updated_at
            """,
            (user_id, key, value, now),
        )
        self._conn.commit()
        return {"saved": True, "user_id": user_id, "key": key, "value": value, "updated_at": now}

    def list_for_user(self, user_id: str) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT mem_key, mem_value, updated_at FROM user_memories WHERE user_id = ? ORDER BY updated_at DESC",
            (user_id,),
        ).fetchall()
        return [{"key": r[0], "value": r[1], "updated_at": r[2]} for r in rows]

    def search_for_user(self, user_id: str, query: str) -> list[dict[str, Any]]:
        # Strictly scoped by user_id to guarantee tenant isolation
        all_items = self.list_for_user(user_id)
        if not query.strip():
            return all_items
        q_tokens = {w for w in query.lower().split() if len(w) >= 3}
        matched = [
            m
            for m in all_items
            if any(t in f"{m['key']} {m['value']}".lower() for t in q_tokens)
        ]
        return matched if matched else all_items

    def delete_user(self, user_id: str) -> int:
        cur = self._conn.execute("DELETE FROM user_memories WHERE user_id = ?", (user_id,))
        self._conn.commit()
        return cur.rowcount
