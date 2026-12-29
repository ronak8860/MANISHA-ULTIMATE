"""User-controlled, local-only memory storage for MANISHA.

Secrets and one-time codes are deliberately rejected. This module never contacts
a model provider and stores only explicitly supplied text.
"""
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


MEMORY_CATEGORIES = {
    "working", "episodic", "semantic", "procedural", "project", "preference"
}
_SECRET_PATTERNS = (
    re.compile(r"(?i)\b(?:password|passwd|secret)\s*[:=]\s*\S+"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bgsk_[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"(?i)\bOTP\s*(?:is|:|=)\s*\d{4,8}\b"),
)


class MemoryValidationError(ValueError):
    """Raised when a memory record is invalid or contains sensitive material."""


class MemoryStore:
    def __init__(self, database_path):
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self):
        connection = sqlite3.connect(str(self.database_path))
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def _connection(self):
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self):
        with self._connection() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    content TEXT NOT NULL,
                    source TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    scope TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_memories_category_scope "
                "ON memories(category, scope)"
            )

    @staticmethod
    def _validate(category, content, source, confidence, scope, expires_at):
        if not isinstance(category, str) or category not in MEMORY_CATEGORIES:
            raise MemoryValidationError("Unsupported memory category.")
        if not isinstance(content, str) or not content.strip() or len(content) > 4000:
            raise MemoryValidationError("Memory content must contain 1–4000 characters.")
        if any(pattern.search(content) for pattern in _SECRET_PATTERNS):
            raise MemoryValidationError("This looks like a password, secret, token or OTP; it was not saved.")
        if not isinstance(source, str) or not source.strip() or len(source) > 120:
            raise MemoryValidationError("A source label of 1–120 characters is required.")
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
            raise MemoryValidationError("Confidence must be a number between 0 and 1.")
        if not isinstance(scope, str) or not scope.strip() or len(scope) > 120:
            raise MemoryValidationError("A scope of 1–120 characters is required.")
        if expires_at is not None:
            if not isinstance(expires_at, str) or not expires_at.strip():
                raise MemoryValidationError("Expiry must be an ISO date/time string or null.")
            try:
                datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
            except ValueError as exc:
                raise MemoryValidationError("Expiry must be a valid ISO date/time.") from exc

    @staticmethod
    def _record(row):
        return dict(row)

    def add(self, category, content, source="user", confidence=1.0,
            scope="global", expires_at=None):
        self._validate(category, content, source, confidence, scope, expires_at)
        created_at = datetime.now(timezone.utc).isoformat()
        with self._connection() as connection:
            cursor = connection.execute(
                """INSERT INTO memories
                   (category, content, source, confidence, scope, created_at, expires_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (category, content.strip(), source.strip(), float(confidence),
                 scope.strip(), created_at, expires_at),
            )
            row = connection.execute(
                "SELECT * FROM memories WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
        return self._record(row)

    def list(self, category=None, scope=None):
        clauses, values = [], []
        if category is not None:
            if not isinstance(category, str) or category not in MEMORY_CATEGORIES:
                raise MemoryValidationError("Unsupported memory category.")
            clauses.append("category = ?")
            values.append(category)
        if scope is not None:
            clauses.append("scope = ?")
            values.append(scope)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM memories" + where + " ORDER BY id DESC", values
            ).fetchall()
        return [self._record(row) for row in rows]

    def search(self, query, category=None, scope=None):
        if not isinstance(query, str) or not query.strip():
            raise MemoryValidationError("Search text is required.")
        clauses = ["content LIKE ?"]
        values = ["%" + query.strip() + "%"]
        if category is not None:
            if not isinstance(category, str) or category not in MEMORY_CATEGORIES:
                raise MemoryValidationError("Unsupported memory category.")
            clauses.append("category = ?")
            values.append(category)
        if scope is not None:
            clauses.append("scope = ?")
            values.append(scope)
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM memories WHERE " + " AND ".join(clauses) + " ORDER BY id DESC",
                values,
            ).fetchall()
        return [self._record(row) for row in rows]

    def delete(self, memory_id):
        if isinstance(memory_id, bool) or not isinstance(memory_id, int) or memory_id <= 0:
            raise MemoryValidationError("Memory ID must be a positive integer.")
        with self._connection() as connection:
            cursor = connection.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        return cursor.rowcount == 1

    def export_json(self):
        return json.dumps(self.list(), ensure_ascii=False, indent=2)
