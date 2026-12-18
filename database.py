"""SQLite persistence: one independent approved-pack list per chat."""
from __future__ import annotations

import os
import sqlite3
import threading
from datetime import datetime, timezone
from typing import List, Optional, Tuple

SCHEMA = """
CREATE TABLE IF NOT EXISTS approved_packs (
    chat_id   INTEGER NOT NULL,
    set_name  TEXT    NOT NULL,          -- stored lower-case (Telegram names are case-insensitive)
    title     TEXT,
    added_by  INTEGER,
    added_at  TEXT    NOT NULL,
    PRIMARY KEY (chat_id, set_name)
);
CREATE INDEX IF NOT EXISTS idx_approved_chat ON approved_packs (chat_id);
"""


class Database:
    """Thin, thread-safe wrapper around a single SQLite connection."""

    def __init__(self, path: str) -> None:
        directory = os.path.dirname(os.path.abspath(path))
        os.makedirs(directory, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    @staticmethod
    def _norm(set_name: str) -> str:
        return set_name.strip().lower()

    def add_pack(self, chat_id: int, set_name: str, title: Optional[str], added_by: Optional[int]) -> bool:
        """Return True if newly added, False if it was already approved."""
        with self._lock:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO approved_packs (chat_id, set_name, title, added_by, added_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (chat_id, self._norm(set_name), title, added_by,
                 datetime.now(timezone.utc).isoformat(timespec="seconds")),
            )
            self._conn.commit()
            return cur.rowcount == 1

    def remove_pack(self, chat_id: int, set_name: str) -> bool:
        """Return True if a pack was removed."""
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM approved_packs WHERE chat_id = ? AND set_name = ?",
                (chat_id, self._norm(set_name)),
            )
            self._conn.commit()
            return cur.rowcount == 1

    def is_approved(self, chat_id: int, set_name: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM approved_packs WHERE chat_id = ? AND set_name = ?",
                (chat_id, self._norm(set_name)),
            ).fetchone()
        return row is not None

    def count_packs(self, chat_id: int) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) FROM approved_packs WHERE chat_id = ?", (chat_id,)
            ).fetchone()
        return int(row[0])

    def list_packs(self, chat_id: int) -> List[Tuple[str, Optional[str]]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT set_name, title FROM approved_packs WHERE chat_id = ? ORDER BY added_at, set_name",
                (chat_id,),
            ).fetchall()
        return [(r[0], r[1]) for r in rows]

    def migrate_chat(self, old_chat_id: int, new_chat_id: int) -> None:
        """Group -> supergroup upgrades change the chat id; carry the whitelist over."""
        with self._lock:
            self._conn.execute(
                "UPDATE OR IGNORE approved_packs SET chat_id = ? WHERE chat_id = ?",
                (new_chat_id, old_chat_id),
            )
            self._conn.execute("DELETE FROM approved_packs WHERE chat_id = ?", (old_chat_id,))
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()
