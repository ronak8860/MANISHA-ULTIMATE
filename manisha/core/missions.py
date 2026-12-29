"""Persistent Mission Control state machine with progress and append-only activity history."""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


class InvalidMissionTransition(ValueError):
    """Raised when a mission state transition is not allowed."""


MISSION_STATES = {
    "QUEUED", "PLANNED", "AWAITING_APPROVAL", "RUNNING", "PAUSED",
    "BLOCKED", "FAILED", "COMPLETED", "CANCELLED",
}

_ALLOWED_TRANSITIONS = {
    "QUEUED": {"PLANNED", "CANCELLED"},
    "PLANNED": {"AWAITING_APPROVAL", "RUNNING", "BLOCKED", "CANCELLED"},
    "AWAITING_APPROVAL": {"RUNNING", "BLOCKED", "CANCELLED"},
    "RUNNING": {"PAUSED", "BLOCKED", "FAILED", "COMPLETED", "CANCELLED"},
    "PAUSED": {"RUNNING", "BLOCKED", "FAILED", "CANCELLED"},
    "BLOCKED": {"PLANNED", "RUNNING", "CANCELLED"},
    "FAILED": {"PLANNED", "CANCELLED"},
    "COMPLETED": set(),
    "CANCELLED": set(),
}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class MissionStore:
    """Stores mission plans, progress and immutable activity events."""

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
                progress INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        # Upgrade databases created by earlier MANISHA versions without data loss.
        columns = {row["name"] for row in self.db.execute("PRAGMA table_info(missions)")}
        if "progress" not in columns:
            self.db.execute(
                "ALTER TABLE missions ADD COLUMN progress INTEGER NOT NULL DEFAULT 0"
            )
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS mission_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mission_id INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                from_status TEXT,
                to_status TEXT,
                progress INTEGER,
                detail TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(mission_id) REFERENCES missions(id)
            )
        """)
        self.db.execute(
            "CREATE INDEX IF NOT EXISTS idx_mission_events_mission_id_id "
            "ON mission_events(mission_id, id)"
        )
        self.db.commit()

    def _record_event(self, mission_id, event_type, *, from_status=None,
                      to_status=None, progress=None, detail=None):
        self.db.execute(
            """INSERT INTO mission_events
               (mission_id,event_type,from_status,to_status,progress,detail,created_at)
               VALUES(?,?,?,?,?,?,?)""",
            (mission_id, event_type, from_status, to_status, progress, detail, _now()),
        )

    def create(self, title, plan=None):
        if not isinstance(title, str) or not title.strip():
            raise ValueError("Mission title is required.")
        if plan is not None and not isinstance(plan, dict):
            raise ValueError("Mission plan must be an object.")
        plan_json = json.dumps(plan, ensure_ascii=False) if plan is not None else None
        now = _now()
        cursor = self.db.execute(
            """INSERT INTO missions
               (title,status,plan_json,progress,created_at,updated_at)
               VALUES(?,?,?,?,?,?)""",
            (title.strip(), "QUEUED", plan_json, 0, now, now),
        )
        mission_id = cursor.lastrowid
        self._record_event(
            mission_id, "created", to_status="QUEUED", progress=0,
            detail="Mission created",
        )
        self.db.commit()
        return mission_id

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

    def list_events(self, mission_id, limit=100):
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
            raise ValueError("Mission event list limit must be between 1 and 500.")
        if self.db.execute("SELECT 1 FROM missions WHERE id=?", (mission_id,)).fetchone() is None:
            raise KeyError(mission_id)
        rows = self.db.execute(
            """SELECT id,mission_id,event_type,from_status,to_status,progress,detail,created_at
               FROM mission_events WHERE mission_id=? ORDER BY id DESC LIMIT ?""",
            (mission_id, limit),
        ).fetchall()
        return [dict(row) for row in reversed(rows)]

    def update_progress(self, mission_id, progress, detail=None):
        if isinstance(progress, bool) or not isinstance(progress, int) or not 0 <= progress <= 100:
            raise ValueError("Mission progress must be an integer from 0 to 100.")
        if detail is not None and not isinstance(detail, str):
            raise ValueError("Mission progress detail must be text.")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute(
                "SELECT status FROM missions WHERE id=?", (mission_id,)
            ).fetchone()
            if row is None:
                raise KeyError(mission_id)
            if row["status"] != "RUNNING":
                raise InvalidMissionTransition(
                    "Mission progress can only change while the mission is RUNNING."
                )
            clean_detail = detail.strip() if detail and detail.strip() else None
            self.db.execute(
                "UPDATE missions SET progress=?,detail=COALESCE(?,detail),updated_at=? WHERE id=?",
                (progress, clean_detail, _now(), mission_id),
            )
            self._record_event(
                mission_id, "progress", progress=progress, detail=clean_detail
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        return self.get(mission_id)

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
            clean_reason = reason.strip() if reason and reason.strip() else None
            progress = 100 if new_status == "COMPLETED" else row["progress"]
            self.db.execute(
                "UPDATE missions SET status=?, detail=?, progress=?, updated_at=? WHERE id=?",
                (new_status, clean_reason, progress, _now(), mission_id),
            )
            self._record_event(
                mission_id, "status_changed", from_status=current,
                to_status=new_status, progress=progress, detail=clean_reason,
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        return self.get(mission_id)

    def close(self):
        self.db.close()
