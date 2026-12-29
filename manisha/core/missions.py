"""Persistent Mission Control state machine backed by SQLite."""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


class InvalidMissionTransition(ValueError):
    """Raised when a mission state transition is not allowed."""


MISSION_STATES = {
    "QUEUED", "PLANNED", "AWAITING_APPROVAL", "RUNNING",
    "BLOCKED", "FAILED", "COMPLETED", "CANCELLED",
}

_ALLOWED_TRANSITIONS = {
    "QUEUED": {"PLANNED", "CANCELLED"},
    "PLANNED": {"AWAITING_APPROVAL", "RUNNING", "BLOCKED", "CANCELLED"},
    "AWAITING_APPROVAL": {"RUNNING", "BLOCKED", "CANCELLED"},
    "RUNNING": {"BLOCKED", "FAILED", "COMPLETED", "CANCELLED"},
    "BLOCKED": {"PLANNED", "RUNNING", "CANCELLED"},
    "FAILED": {"PLANNED", "CANCELLED"},
    "COMPLETED": set(),
    "CANCELLED": set(),
}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class MissionStore:
    """Stores mission plans and guards transitions against stale updates."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.path), timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS missions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                status TEXT NOT NULL,
                plan_json TEXT,
                detail TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        self.db.commit()

    def create(self, title, plan=None):
        if not isinstance(title, str) or not title.strip():
            raise ValueError("Mission title is required.")
        if plan is not None and not isinstance(plan, dict):
            raise ValueError("Mission plan must be an object.")
        plan_json = json.dumps(plan, ensure_ascii=False) if plan is not None else None
        now = _now()
        cursor = self.db.execute(
            "INSERT INTO missions(title,status,plan_json,created_at,updated_at) VALUES(?,?,?,?,?)",
            (title.strip(), "QUEUED", plan_json, now, now),
        )
        self.db.commit()
        return cursor.lastrowid

    @staticmethod
    def _decode(row):
        if row is None:
            return None
        result = dict(row)
        result["plan"] = json.loads(result.pop("plan_json")) if result["plan_json"] else None
        return result

    def get(self, mission_id):
        row = self.db.execute("SELECT * FROM missions WHERE id=?", (mission_id,)).fetchone()
        if row is None:
            raise KeyError(mission_id)
        return self._decode(row)

    def list(self, limit=100):
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
            raise ValueError("Mission list limit must be between 1 and 500.")
        rows = self.db.execute(
            "SELECT * FROM missions ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [self._decode(row) for row in rows]

    def transition(self, mission_id, new_status, expected_status=None, reason=None):
        if not isinstance(new_status, str) or new_status not in MISSION_STATES:
            raise InvalidMissionTransition(f"Unknown mission status: {new_status}")
        if reason is not None and not isinstance(reason, str):
            raise ValueError("Mission transition reason must be text.")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute(
                "SELECT * FROM missions WHERE id=?", (mission_id,)
            ).fetchone()
            if row is None:
                raise KeyError(mission_id)
            current = row["status"]
            if expected_status is not None and current != expected_status:
                raise InvalidMissionTransition(
                    f"Mission is {current}; expected status {expected_status}."
                )
            if new_status not in _ALLOWED_TRANSITIONS[current]:
                raise InvalidMissionTransition(
                    f"Transition from {current} to {new_status} is not allowed."
                )
            self.db.execute(
                "UPDATE missions SET status=?, detail=?, updated_at=? WHERE id=?",
                (new_status, reason.strip() if reason else None, _now(), mission_id),
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        return self.get(mission_id)

    def close(self):
        self.db.close()
