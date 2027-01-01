"""User-controlled, local-only memory storage for MANISHA.

Secrets and one-time codes are deliberately rejected. This module never contacts
a model provider and stores only explicitly supplied text.
"""
import json
import math
import re
import sqlite3
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


MEMORY_CATEGORIES = {
    "working", "episodic", "semantic", "procedural", "project", "preference"
}
_UNSET = object()


def _memory_tokens(value):
    """Split text into Unicode letter/number tokens, retaining combining marks."""
    tokens = []
    current = []
    for character in value:
        category = unicodedata.category(character)
        if category[0] in {"L", "N", "M"} and character != "_":
            current.append(character)
        else:
            if len(current) >= 3:
                tokens.append("".join(current).casefold())
            current = []
    if len(current) >= 3:
        tokens.append("".join(current).casefold())
    return tokens


_SECRET_PATTERNS = (
    re.compile(r"(?i)\b(?:password|passwd|secret|api[_-]?key|access[_-]?token|refresh[_-]?token|authorization|credential)\s*[:=]\s*\S+"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bgsk_[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"(?i)\bOTP\s*(?:is|:|=)\s*\d{4,8}\b"),
    re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    re.compile(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}\b"),
    re.compile(
        r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
        re.DOTALL,
    )
)


class MemoryValidationError(ValueError):
    """Raised when a memory record is invalid or contains sensitive material."""


class MemoryStore:
    """SQLite memory store with correction, expiry, and bounded review operations."""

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
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_memories_expiry "
                "ON memories(expires_at)"
            )

    @staticmethod
    def _validate(category, content, source, confidence, scope, expires_at):
        if not isinstance(category, str) or category not in MEMORY_CATEGORIES:
            raise MemoryValidationError("Unsupported memory category.")
        if not isinstance(content, str) or not content.strip() or len(content) > 4000:
            raise MemoryValidationError("Memory content must contain 1–4000 characters.")
        if any(pattern.search(content) for pattern in _SECRET_PATTERNS):
            raise MemoryValidationError(
                "This looks like a password, secret, token or OTP; it was not saved."
            )
        if not isinstance(source, str) or not source.strip() or len(source) > 120:
            raise MemoryValidationError("A source label of 1–120 characters is required.")
        if (isinstance(confidence, bool) or not isinstance(confidence, (int, float))
                or (isinstance(confidence, float) and not math.isfinite(confidence))
                or not 0 <= confidence <= 1):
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

    @staticmethod
    def _parse_time(value):
        if isinstance(value, datetime):
            parsed = value
        elif isinstance(value, str):
            try:
                parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError as exc:
                raise MemoryValidationError("Time must be a valid ISO date/time.") from exc
        else:
            raise MemoryValidationError("Time must be a valid ISO date/time.")
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)

    @classmethod
    def _is_expired(cls, expires_at, now):
        return bool(expires_at) and cls._parse_time(expires_at) <= now

    @staticmethod
    def _validate_limit(limit):
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
            raise MemoryValidationError("Memory result limit must be an integer from 1 to 500.")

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

    def update(self, memory_id, *, category=None, content=None, source=None,
               confidence=None, scope=None, expires_at=_UNSET):
        """Correct an existing record while preserving unspecified provenance fields."""
        if isinstance(memory_id, bool) or not isinstance(memory_id, int) or memory_id <= 0:
            raise MemoryValidationError("Memory ID must be a positive integer.")
        with self._connection() as connection:
            current = connection.execute(
                "SELECT * FROM memories WHERE id = ?", (memory_id,)
            ).fetchone()
            if current is None:
                return None
            values = {
                "category": current["category"] if category is None else category,
                "content": current["content"] if content is None else content,
                "source": current["source"] if source is None else source,
                "confidence": current["confidence"] if confidence is None else confidence,
                "scope": current["scope"] if scope is None else scope,
                "expires_at": current["expires_at"] if expires_at is _UNSET else expires_at,
            }
            self._validate(**values)
            connection.execute(
                """UPDATE memories SET category=?, content=?, source=?, confidence=?,
                   scope=?, expires_at=? WHERE id=?""",
                (values["category"], values["content"].strip(), values["source"].strip(),
                 float(values["confidence"]), values["scope"].strip(),
                 values["expires_at"], memory_id),
            )
            row = connection.execute(
                "SELECT * FROM memories WHERE id = ?", (memory_id,)
            ).fetchone()
        return self._record(row)

    def list(self, category=None, scope=None, *, include_expired=False, limit=500):
        self._validate_limit(limit)
        if not isinstance(include_expired, bool):
            raise MemoryValidationError("include_expired must be a boolean.")
        clauses, values = [], []
        if category is not None:
            if not isinstance(category, str) or category not in MEMORY_CATEGORIES:
                raise MemoryValidationError("Unsupported memory category.")
            clauses.append("category = ?")
            values.append(category)
        if scope is not None:
            if not isinstance(scope, str) or not scope.strip():
                raise MemoryValidationError("Scope must be a non-empty string.")
            clauses.append("scope = ?")
            values.append(scope)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM memories" + where + " ORDER BY id DESC", values
            ).fetchall()
        now = datetime.now(timezone.utc)
        visible = [
            self._record(row) for row in rows
            if include_expired or not self._is_expired(row["expires_at"], now)
        ]
        return visible[:limit]

    def search(self, query, category=None, scope=None, *, include_expired=False, limit=100):
        self._validate_limit(limit)
        if not isinstance(include_expired, bool):
            raise MemoryValidationError("include_expired must be a boolean.")
        if not isinstance(query, str) or not query.strip() or len(query) > 4000:
            raise MemoryValidationError("Search text must contain 1–4000 characters.")
        # Treat LIKE metacharacters as ordinary user text, not wildcard syntax.
        escaped_query = query.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        clauses = ["content LIKE ? ESCAPE ?"]
        values = ["%" + escaped_query + "%", "\\"]
        if category is not None:
            if not isinstance(category, str) or category not in MEMORY_CATEGORIES:
                raise MemoryValidationError("Unsupported memory category.")
            clauses.append("category = ?")
            values.append(category)
        if scope is not None:
            if not isinstance(scope, str) or not scope.strip():
                raise MemoryValidationError("Scope must be a non-empty string.")
            clauses.append("scope = ?")
            values.append(scope)
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM memories WHERE " + " AND ".join(clauses) + " ORDER BY id DESC",
                values,
            ).fetchall()
        now = datetime.now(timezone.utc)
        visible = [
            self._record(row) for row in rows
            if include_expired or not self._is_expired(row["expires_at"], now)
        ]
        return visible[:limit]


    def relevant_context(self, query, *, limit=6, max_chars=4000, now=None, categories=None):
        """Return bounded, multilingual, confidence-aware global/MANISHA context."""
        self._validate_limit(limit)
        if not isinstance(max_chars, int) or isinstance(max_chars, bool) or not 256 <= max_chars <= 12000:
            raise MemoryValidationError("Memory context size must be between 256 and 12000 characters.")
        if not isinstance(query, str) or len(query) > 4000:
            raise MemoryValidationError("Memory context query must be text of at most 4000 characters.")
        if not query.strip():
            return ""
        if categories is not None:
            if not isinstance(categories, (list, tuple, set, frozenset)):
                raise MemoryValidationError(
                    "Memory category filter must be a collection of supported categories."
                )
            if any(not isinstance(category, str) or category not in MEMORY_CATEGORIES
                   for category in categories):
                raise MemoryValidationError(
                    "Memory category filter contains an unsupported category."
                )
            selected_categories = set(categories)
            if not selected_categories:
                return ""
        else:
            selected_categories = None
        stop_words = {
            "the", "and", "for", "with", "from", "this", "that", "what",
            "when", "where", "which", "please", "make", "create", "help",
            "about", "into", "your", "have", "will", "would", "could",
            "karo", "karna", "kya", "hai", "aur", "mein", "mujhe", "mera",
            "का", "की", "के", "और", "है", "में", "को", "से", "पर", "यह",
        }
        terms = {
            token for token in _memory_tokens(query)
            if token not in stop_words
        }
        if not terms:
            return ""
        # SQLite LIKE is ASCII-case-insensitive only. Tokenize scoped records in
        # Python so Hindi and other Unicode queries use the same matching rules.
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM memories WHERE scope IN ('global', 'manisha') "
                "ORDER BY id DESC LIMIT 10000"
            ).fetchall()
        if now is None:
            reference_time = datetime.now(timezone.utc)
        else:
            if isinstance(now, str):
                try:
                    parsed_now = datetime.fromisoformat(now.replace("Z", "+00:00"))
                except ValueError as exc:
                    raise MemoryValidationError(
                        "Reference time must be a timezone-aware ISO date/time."
                    ) from exc
            elif isinstance(now, datetime):
                parsed_now = now
            else:
                raise MemoryValidationError(
                    "Reference time must be a timezone-aware ISO date/time."
                )
            if parsed_now.tzinfo is None or parsed_now.utcoffset() is None:
                raise MemoryValidationError(
                    "Reference time must be a timezone-aware ISO date/time."
                )
            reference_time = parsed_now.astimezone(timezone.utc)
        ranked = []
        normalized_query = " ".join(query.casefold().split())
        for row in rows:
            item = self._record(row)
            if selected_categories is not None and item["category"] not in selected_categories:
                continue
            if self._is_expired(item["expires_at"], reference_time):
                continue
            content = item["content"].casefold()
            content_terms = set(_memory_tokens(content))
            overlap = terms & content_terms
            if not overlap:
                continue
            score = float(len(overlap))
            if normalized_query in " ".join(content.split()):
                score += 1.5
            if item["category"] in {"project", "preference"}:
                score += 0.25
            score += float(item["confidence"]) * 0.25
            try:
                created_at = self._parse_time(item["created_at"])
            except MemoryValidationError:
                created_at = reference_time
            age_days = max(0.0, (reference_time - created_at).total_seconds() / 86400)
            # Freshness is a small tie-breaker, never enough to outweigh a meaningful
            # relevance or confidence difference.
            score += 0.1 / (1.0 + age_days / 30.0)
            ranked.append((score, item["id"], item))
        ranked.sort(key=lambda entry: (entry[0], entry[1]), reverse=True)
        lines = []
        used = 0
        seen_content = set()
        for _, _, item in ranked:
            # Collapse same-day paraphrase duplicates, but retain older copies so
            # freshness ranking and historical provenance remain visible.
            normalized_content = " ".join(item["content"].casefold().split())
            duplicate_key = (normalized_content, item["created_at"][:10])
            if duplicate_key in seen_content:
                continue
            seen_content.add(duplicate_key)
            line = (
                f"- [{item['category']}; source {item['source']}; "
                f"confidence {item['confidence']:.2f}; saved {item['created_at'][:10]}] "
                f"{item['content']}"
            )
            if used + len(line) + 1 > max_chars:
                break
            lines.append(line)
            used += len(line) + 1
            if len(lines) >= limit:
                break
        return "\n".join(lines)

    def purge_expired(self, now=None):
        """Permanently remove expired rows; callers should expose this as an explicit action."""
        cutoff = self._parse_time(now or datetime.now(timezone.utc))
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT id, expires_at FROM memories WHERE expires_at IS NOT NULL"
            ).fetchall()
            expired_ids = [
                row["id"] for row in rows
                if self._is_expired(row["expires_at"], cutoff)
            ]
            if expired_ids:
                connection.executemany(
                    "DELETE FROM memories WHERE id = ?",
                    [(memory_id,) for memory_id in expired_ids],
                )
        return len(expired_ids)

    def delete(self, memory_id):
        if isinstance(memory_id, bool) or not isinstance(memory_id, int) or memory_id <= 0:
            raise MemoryValidationError("Memory ID must be a positive integer.")
        with self._connection() as connection:
            cursor = connection.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        return cursor.rowcount == 1

    def export_json(self, category=None, scope=None, *, include_expired=False, limit=500):
        return json.dumps(
            self.list(
                category=category, scope=scope,
                include_expired=include_expired, limit=limit,
            ),
            ensure_ascii=False,
            indent=2,
        )


    def get_summary(self, *, scope=None, now=None):
        """Return bounded aggregate memory counts without exposing memory content."""
        if scope is not None and (not isinstance(scope, str) or not scope.strip()):
            raise MemoryValidationError("Scope must be a non-empty string.")
        if now is None:
            cutoff = datetime.now(timezone.utc)
        else:
            try:
                cutoff = self._parse_time(now)
            except MemoryValidationError as exc:
                raise MemoryValidationError(
                    "Reference time must be a valid timezone-aware ISO date/time."
                ) from exc
        clauses, values = [], []
        if scope is not None:
            clauses.append("scope = ?")
            values.append(scope.strip())
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT category,scope,expires_at FROM memories" + where,
                values,
            ).fetchall()
        by_category, by_scope = {}, {}
        expired = 0
        for row in rows:
            by_category[row["category"]] = by_category.get(row["category"], 0) + 1
            by_scope[row["scope"]] = by_scope.get(row["scope"], 0) + 1
            if self._is_expired(row["expires_at"], cutoff):
                expired += 1
        total = len(rows)
        return {
            "total": total,
            "active": total - expired,
            "expired": expired,
            "by_category": dict(sorted(by_category.items())),
            "by_scope": dict(sorted(by_scope.items())),
        }

    def delete_many(self, memory_ids, *, scope=None):
        """Atomically delete an explicit, bounded set of IDs, optionally scope-restricted."""
        if (not isinstance(memory_ids, (list, tuple)) or not 1 <= len(memory_ids) <= 100
                or any(isinstance(item, bool) or not isinstance(item, int) or item <= 0
                       for item in memory_ids)
                or len(set(memory_ids)) != len(memory_ids)):
            raise MemoryValidationError(
                "Memory IDs must be a unique list of 1–100 positive integers."
            )
        if scope is not None and (not isinstance(scope, str) or not scope.strip()):
            raise MemoryValidationError("Scope must be a non-empty string.")
        placeholders = ",".join("?" for _ in memory_ids)
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if scope is None:
                rows = connection.execute(
                    f"SELECT id FROM memories WHERE id IN ({placeholders})",
                    list(memory_ids),
                ).fetchall()
            else:
                rows = connection.execute(
                    f"SELECT id FROM memories WHERE id IN ({placeholders}) AND scope=?",
                    [*memory_ids, scope.strip()],
                ).fetchall()
            found = {row["id"] for row in rows}
            if scope is None and found != set(memory_ids):
                raise MemoryValidationError("One or more requested memory IDs were not found.")
            deleted = [memory_id for memory_id in memory_ids if memory_id in found]
            if deleted:
                delete_placeholders = ",".join("?" for _ in deleted)
                connection.execute(
                    f"DELETE FROM memories WHERE id IN ({delete_placeholders})",
                    deleted,
                )
        return deleted
