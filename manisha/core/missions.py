"""Persistent Mission Control state machine with progress and append-only activity history."""
import json
import sqlite3
from functools import wraps
from threading import RLock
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


def _synchronized(method):
    """Serialize access to the shared SQLite connection across UI and worker threads."""
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)
    return wrapped


class MissionStore:
    """Stores mission plans, progress, step results and immutable activity events."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = RLock()
        self.db = sqlite3.connect(str(self.path), timeout=10, check_same_thread=False)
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
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS mission_step_runs (
                mission_id INTEGER NOT NULL,
                step_id TEXT NOT NULL,
                ordinal INTEGER NOT NULL,
                title TEXT NOT NULL,
                specialist TEXT NOT NULL,
                capability TEXT NOT NULL,
                input_json TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'PENDING',
                attempts INTEGER NOT NULL DEFAULT 0,
                result_json TEXT,
                error TEXT,
                updated_at TEXT NOT NULL,
                PRIMARY KEY(mission_id, step_id),
                UNIQUE(mission_id, ordinal),
                FOREIGN KEY(mission_id) REFERENCES missions(id)
            )
        """)
        self.db.commit()

    def _record_event(self, mission_id, event_type, *, from_status=None,
                      to_status=None, progress=None, detail=None):
        self.db.execute(
            """INSERT INTO mission_events
               (mission_id,event_type,from_status,to_status,progress,detail,created_at)
               VALUES(?,?,?,?,?,?,?)""",
            (mission_id, event_type, from_status, to_status, progress, detail, _now()),
        )

    @_synchronized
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

    @_synchronized
    def get(self, mission_id):
        row = self.db.execute("SELECT * FROM missions WHERE id=?", (mission_id,)).fetchone()
        if row is None:
            raise KeyError(mission_id)
        return self._decode(row)

    @_synchronized
    def list(self, limit=100):
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
            raise ValueError("Mission list limit must be between 1 and 500.")
        rows = self.db.execute(
            "SELECT * FROM missions ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [self._decode(row) for row in rows]

    @_synchronized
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

    @_synchronized
    def initialize_step_runs(self, mission_id, steps):
        """Persist a validated plan once; retries reuse its original step definitions."""
        if self.db.execute("SELECT 1 FROM missions WHERE id=?", (mission_id,)).fetchone() is None:
            raise KeyError(mission_id)
        existing = self.db.execute(
            "SELECT step_id,ordinal,title,specialist,capability,input_json "
            "FROM mission_step_runs WHERE mission_id=? ORDER BY ordinal",
            (mission_id,),
        ).fetchall()
        expected = [
            (s["id"], i, s["title"], s["specialist"], s["capability"],
             json.dumps(s.get("input", {}), ensure_ascii=False, sort_keys=True))
            for i, s in enumerate(steps)
        ]
        if existing:
            actual = [tuple(row) for row in existing]
            if actual != expected:
                raise ValueError("Stored mission steps differ from the saved plan; refusing to replace execution history.")
            return
        now = _now()
        self.db.executemany(
            """INSERT INTO mission_step_runs
               (mission_id,step_id,ordinal,title,specialist,capability,input_json,updated_at)
               VALUES(?,?,?,?,?,?,?,?)""",
            [(mission_id, *step, now) for step in expected],
        )
        self.db.commit()

    @_synchronized
    def list_step_runs(self, mission_id):
        if self.db.execute("SELECT 1 FROM missions WHERE id=?", (mission_id,)).fetchone() is None:
            raise KeyError(mission_id)
        rows = self.db.execute(
            """SELECT step_id,ordinal,title,specialist,capability,input_json,status,
                      attempts,result_json,error,updated_at
               FROM mission_step_runs WHERE mission_id=? ORDER BY ordinal""",
            (mission_id,),
        ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["input"] = json.loads(item.pop("input_json"))
            item["result"] = json.loads(item.pop("result_json")) if item["result_json"] else None
            result.append(item)
        return result

    @_synchronized
    def record_step_interrupted(self, mission_id, step_id):
        """Persist an uncertain in-flight outcome; never silently retry it."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute(
                "SELECT status FROM mission_step_runs WHERE mission_id=? AND step_id=?",
                (mission_id, step_id),
            ).fetchone()
            if row is None:
                raise KeyError(step_id)
            if row["status"] != "RUNNING":
                raise ValueError("Only a RUNNING mission step can be marked interrupted.")
            safe_error = "Execution was interrupted; the external outcome is uncertain."
            self.db.execute(
                """UPDATE mission_step_runs SET status='INTERRUPTED',result_json=NULL,
                   error=?,updated_at=? WHERE mission_id=? AND step_id=?""",
                (safe_error, _now(), mission_id, step_id),
            )
            self._record_event(
                mission_id, "step_interrupted", detail=f"{step_id}: {safe_error}"
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

    @_synchronized
    def reset_interrupted_step(self, mission_id, step_id):
        """Authorize a user-requested retry after an interrupted result is reviewed."""
        if isinstance(mission_id, bool) or not isinstance(mission_id, int) or mission_id <= 0:
            raise ValueError("Mission ID must be a positive integer.")
        if not isinstance(step_id, str) or not step_id.strip():
            raise ValueError("A step ID is required.")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute(
                "SELECT status FROM mission_step_runs WHERE mission_id=? AND step_id=?",
                (mission_id, step_id),
            ).fetchone()
            if row is None:
                raise KeyError(step_id)
            if row["status"] != "INTERRUPTED":
                raise ValueError("Only an interrupted step can be explicitly retried.")
            self.db.execute(
                """UPDATE mission_step_runs SET status='PENDING',result_json=NULL,error=NULL,
                   updated_at=? WHERE mission_id=? AND step_id=?""",
                (_now(), mission_id, step_id),
            )
            self._record_event(
                mission_id, "step_retry_authorized",
                detail=f"User explicitly authorized retry of {step_id}.",
            )
            self.db.commit()
            return True
        except Exception:
            self.db.rollback()
            raise

    @_synchronized
    def record_step_started(self, mission_id, step_id):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute(
                "SELECT status,attempts FROM mission_step_runs WHERE mission_id=? AND step_id=?",
                (mission_id, step_id),
            ).fetchone()
            if row is None:
                raise KeyError(step_id)
            if row["status"] == "COMPLETED":
                self.db.commit()
                return row["attempts"]
            attempts = row["attempts"] + 1
            self.db.execute(
                """UPDATE mission_step_runs SET status='RUNNING',attempts=?,error=NULL,
                   updated_at=? WHERE mission_id=? AND step_id=?""",
                (attempts, _now(), mission_id, step_id),
            )
            self._record_event(mission_id, "step_started", detail=f"{step_id} attempt {attempts}")
            self.db.commit()
            return attempts
        except Exception:
            self.db.rollback()
            raise

    @_synchronized
    def record_step_finished(self, mission_id, step_id, *, result=None, error=None):
        if (result is None) == (error is None):
            raise ValueError("Provide exactly one of result or error.")
        try:
            result_json = json.dumps(result, ensure_ascii=False, default=str) if error is None else None
        except (TypeError, ValueError) as exc:
            raise ValueError("Step result must be JSON serializable.") from exc
        clean_error = str(error)[:2000] if error is not None else None
        status = "COMPLETED" if error is None else "FAILED"
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute(
                "SELECT status FROM mission_step_runs WHERE mission_id=? AND step_id=?",
                (mission_id, step_id),
            ).fetchone()
            if row is None:
                raise KeyError(step_id)
            if row["status"] != "RUNNING":
                raise ValueError("Mission step can only finish while its status is RUNNING.")
            self.db.execute(
                """UPDATE mission_step_runs SET status=?,result_json=?,error=?,updated_at=?
                   WHERE mission_id=? AND step_id=?""",
                (status, result_json, clean_error, _now(), mission_id, step_id),
            )
            self._record_event(
                mission_id, "step_completed" if error is None else "step_failed",
                detail=step_id if error is None else f"{step_id}: {clean_error}",
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

    @_synchronized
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

    @_synchronized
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

    @_synchronized
    def close(self):
        self.db.close()
