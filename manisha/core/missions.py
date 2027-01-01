"""Persistent Mission Control state machine with progress and append-only activity history."""
import json
import math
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


MAX_STEP_ATTEMPTS = 3


def _normalize_utc_timestamp(value, label):
    if isinstance(value, bool):
        raise ValueError(f"{label} must be a timezone-aware ISO 8601 timestamp.")
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(
                f"{label} must be a timezone-aware ISO 8601 timestamp."
            ) from exc
    else:
        raise ValueError(f"{label} must be a timezone-aware ISO 8601 timestamp.")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{label} must be a timezone-aware ISO 8601 timestamp.")
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _validate_mission_id(mission_id):
    if isinstance(mission_id, bool) or not isinstance(mission_id, int) or mission_id <= 0:
        raise ValueError("Mission ID must be a positive integer.")


def _validate_step_id(step_id):
    if not isinstance(step_id, str) or not __import__("re").fullmatch(r"[A-Za-z0-9_-]{1,64}", step_id):
        raise ValueError("Step ID must be a 1–64 character identifier.")


def _encode_bounded_json(value, *, max_bytes, label):
    """Validate JSON data iteratively before serialization to bound CPU and recursion."""
    pending = [(value, 0)]
    visited = 0
    while pending:
        item, depth = pending.pop()
        visited += 1
        if visited > 4096 or depth > 8:
            raise ValueError(f"{label} must be bounded JSON-compatible data.")
        if item is None or isinstance(item, (bool, int)):
            continue
        if isinstance(item, float):
            if not math.isfinite(item):
                raise ValueError(f"{label} must be bounded JSON-compatible data.")
            continue
        if isinstance(item, str):
            if len(item) > 50_000:
                raise ValueError(f"{label} must be bounded JSON-compatible data.")
            if len(item.encode("utf-8")) > max_bytes:
                raise ValueError(f"{label} exceeds the {max_bytes // 1024} KB size limit.")
            continue
        if isinstance(item, dict):
            if len(item) > 128:
                raise ValueError(f"{label} must be bounded JSON-compatible data.")
            for key, child in item.items():
                if not isinstance(key, str):
                    raise ValueError(f"{label} must be bounded JSON-compatible data.")
                if len(key.encode("utf-8")) > max_bytes:
                    raise ValueError(f"{label} exceeds the {max_bytes // 1024} KB size limit.")
                pending.append((child, depth + 1))
            continue
        if isinstance(item, list):
            if len(item) > 256:
                raise ValueError(f"{label} must be bounded JSON-compatible data.")
            pending.extend((child, depth + 1) for child in item)
            continue
        raise ValueError(f"{label} must be bounded JSON-compatible data.")
    try:
        encoded = json.dumps(
            value, ensure_ascii=False, allow_nan=False, sort_keys=True,
            separators=(",", ":"),
        )
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError(f"{label} must be bounded JSON-compatible data.") from exc
    if len(encoded.encode("utf-8")) > max_bytes:
        raise ValueError(f"{label} exceeds the {max_bytes // 1024} KB size limit.")
    return encoded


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
        self.db.execute("PRAGMA foreign_keys=ON")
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
        if "scheduled_at" not in columns:
            self.db.execute("ALTER TABLE missions ADD COLUMN scheduled_at TEXT")
        if "cancel_requested" not in columns:
            self.db.execute(
                "ALTER TABLE missions ADD COLUMN cancel_requested INTEGER NOT NULL DEFAULT 0"
            )
        for column in ("worker_id", "worker_started_at", "worker_heartbeat_at"):
            if column not in columns:
                self.db.execute(f"ALTER TABLE missions ADD COLUMN {column} TEXT")
        self.db.execute(
            "CREATE INDEX IF NOT EXISTS idx_missions_status_scheduled "
            "ON missions(status, scheduled_at, id)"
        )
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
                depends_on_json TEXT NOT NULL DEFAULT '[]',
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
        step_columns = {
            row["name"] for row in self.db.execute("PRAGMA table_info(mission_step_runs)")
        }
        if "depends_on_json" not in step_columns:
            self.db.execute(
                "ALTER TABLE mission_step_runs ADD COLUMN depends_on_json TEXT NOT NULL DEFAULT '[]'"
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

    @_synchronized
    def create(self, title, plan=None, scheduled_at=None):
        if not isinstance(title, str) or not title.strip() or len(title.strip()) > 200:
            raise ValueError("Mission title must contain 1–200 characters.")
        if plan is not None and not isinstance(plan, dict):
            raise ValueError("Mission plan must be an object.")
        plan_json = (
            _encode_bounded_json(
                plan, max_bytes=256 * 1024, label="Mission plan"
            )
            if plan is not None else None
        )
        normalized_schedule = (
            _normalize_utc_timestamp(scheduled_at, "Mission schedule")
            if scheduled_at is not None else None
        )
        now = _now()
        cursor = self.db.execute(
            """INSERT INTO missions
               (title,status,plan_json,progress,scheduled_at,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?)""",
            (title.strip(), "QUEUED", plan_json, 0, normalized_schedule, now, now),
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
        _validate_mission_id(mission_id)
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
    def get_overview(self, *, now=None, limit=20):
        """Return bounded Mission Control counts and safe metadata for recent missions."""
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("Mission overview limit must be an integer from 1 to 100.")
        cutoff = _normalize_utc_timestamp(
            now if now is not None else datetime.now(timezone.utc),
            "Current time",
        )
        status_counts = {status: 0 for status in sorted(MISSION_STATES)}
        rows = self.db.execute(
            "SELECT status,COUNT(*) AS count FROM missions GROUP BY status"
        ).fetchall()
        for row in rows:
            if row["status"] in status_counts:
                status_counts[row["status"]] = row["count"]
        total = sum(status_counts.values())
        active = sum(
            status_counts[state]
            for state in ("PLANNED", "AWAITING_APPROVAL", "RUNNING", "PAUSED", "BLOCKED")
        )
        due_count = self.db.execute(
            "SELECT COUNT(*) FROM missions WHERE status='QUEUED' "
            "AND (scheduled_at IS NULL OR scheduled_at<=?)",
            (cutoff,),
        ).fetchone()[0]
        recent_rows = self.db.execute(
            "SELECT id,title,status,progress,scheduled_at,created_at,updated_at "
            "FROM missions ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return {
            "total_missions": total,
            "active_count": active,
            "due_count": due_count,
            "status_counts": status_counts,
            "missions": [dict(row) for row in recent_rows],
        }

    @_synchronized
    def list_due_missions(self, *, now=None, limit=100):
        """Return queued missions whose schedule is due, with immediate work first."""
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
            raise ValueError("Mission due-list limit must be between 1 and 500.")
        cutoff = _normalize_utc_timestamp(
            now if now is not None else datetime.now(timezone.utc),
            "Current time",
        )
        rows = self.db.execute(
            """SELECT * FROM missions
               WHERE status='QUEUED' AND (scheduled_at IS NULL OR scheduled_at<=?)
               ORDER BY CASE WHEN scheduled_at IS NULL THEN 0 ELSE 1 END,
                        scheduled_at ASC, id ASC
               LIMIT ?""",
            (cutoff, limit),
        ).fetchall()
        return [self._decode(row) for row in rows]

    @_synchronized
    def is_due(self, mission_id, *, now=None):
        """Check whether a queued mission is eligible for execution."""
        _validate_mission_id(mission_id)
        cutoff = _normalize_utc_timestamp(
            now if now is not None else datetime.now(timezone.utc),
            "Current time",
        )
        row = self.db.execute(
            "SELECT status,scheduled_at FROM missions WHERE id=?", (mission_id,)
        ).fetchone()
        if row is None:
            raise KeyError(mission_id)
        return row["status"] == "QUEUED" and (
            row["scheduled_at"] is None or row["scheduled_at"] <= cutoff
        )

    @_synchronized
    def reschedule(self, mission_id, scheduled_at):
        """Change a queued mission's due time without changing its execution state."""
        _validate_mission_id(mission_id)
        normalized = _normalize_utc_timestamp(scheduled_at, "Mission schedule")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute(
                "SELECT status FROM missions WHERE id=?", (mission_id,)
            ).fetchone()
            if row is None:
                raise KeyError(mission_id)
            if row["status"] != "QUEUED":
                raise InvalidMissionTransition(
                    "Only a QUEUED mission can be rescheduled."
                )
            self.db.execute(
                "UPDATE missions SET scheduled_at=?,updated_at=? WHERE id=?",
                (normalized, _now(), mission_id),
            )
            self._record_event(
                mission_id, "rescheduled", detail=f"Scheduled for {normalized}"
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        return self.get(mission_id)

    @_synchronized
    def list_events(self, mission_id, limit=100):
        _validate_mission_id(mission_id)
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
    def list_event_page(self, mission_id, *, before_id=None, limit=100):
        """Return a cursor-paginated audit page without exposing event detail payloads."""
        _validate_mission_id(mission_id)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
            raise ValueError("Mission event page limit must be an integer from 1 to 200.")
        if before_id is not None and (
            isinstance(before_id, bool) or not isinstance(before_id, int) or before_id <= 0
        ):
            raise ValueError("Mission event cursor must be a positive integer or null.")
        if self.db.execute(
            "SELECT 1 FROM missions WHERE id=?", (mission_id,)
        ).fetchone() is None:
            raise KeyError(mission_id)
        query = (
            "SELECT id,mission_id,event_type,from_status,to_status,progress,created_at "
            "FROM mission_events WHERE mission_id=?"
        )
        values = [mission_id]
        if before_id is not None:
            query += " AND id < ?"
            values.append(before_id)
        query += " ORDER BY id DESC LIMIT ?"
        values.append(limit + 1)
        rows = self.db.execute(query, values).fetchall()
        has_more = len(rows) > limit
        selected = [dict(row) for row in rows[:limit]]
        events = list(reversed(selected))
        next_before_id = events[0]["id"] if has_more and events else None
        return {
            "events": events,
            "has_more": has_more,
            "next_before_id": next_before_id,
        }

    @_synchronized
    def get_step_summary(self, mission_id):
        """Return aggregate step state only; never expose step inputs or results."""
        _validate_mission_id(mission_id)
        if self.db.execute(
            "SELECT 1 FROM missions WHERE id=?", (mission_id,)
        ).fetchone() is None:
            raise KeyError(mission_id)
        counts = {
            "PENDING": 0, "RUNNING": 0, "COMPLETED": 0,
            "FAILED": 0, "INTERRUPTED": 0,
        }
        rows = self.db.execute(
            "SELECT status,COUNT(*) AS count FROM mission_step_runs "
            "WHERE mission_id=? GROUP BY status",
            (mission_id,),
        ).fetchall()
        for row in rows:
            if row["status"] in counts:
                counts[row["status"]] = row["count"]
        attempts = self.db.execute(
            "SELECT COALESCE(SUM(attempts),0) FROM mission_step_runs WHERE mission_id=?",
            (mission_id,),
        ).fetchone()[0]
        total = sum(counts.values())
        return {
            "mission_id": mission_id,
            "step_count": total,
            "status_counts": counts,
            "completed": counts["COMPLETED"],
            "unfinished": total - counts["COMPLETED"],
            "total_attempts": attempts,
        }

    @_synchronized
    def get_ready_steps(self, mission_id):
        """Describe dependency-ready work without exposing inputs, results or dispatching it."""
        _validate_mission_id(mission_id)
        if self.db.execute(
            "SELECT 1 FROM missions WHERE id=?", (mission_id,)
        ).fetchone() is None:
            raise KeyError(mission_id)
        rows = self.db.execute(
            """SELECT step_id,title,specialist,capability,depends_on_json,status
               FROM mission_step_runs WHERE mission_id=? ORDER BY ordinal ASC""",
            (mission_id,),
        ).fetchall()
        states = {row["step_id"]: row["status"] for row in rows}
        ready_steps = []
        waiting_steps = []
        running_steps = []
        for row in rows:
            step_id = row["step_id"]
            if row["status"] == "RUNNING":
                running_steps.append(step_id)
                continue
            if row["status"] != "PENDING":
                continue
            dependencies = json.loads(row["depends_on_json"] or "[]")
            if all(states.get(dependency) == "COMPLETED" for dependency in dependencies):
                ready_steps.append({
                    "step_id": step_id,
                    "title": row["title"],
                    "specialist": row["specialist"],
                    "capability": row["capability"],
                    "depends_on": dependencies,
                })
            else:
                waiting_steps.append(step_id)
        return {
            "mission_id": mission_id,
            "ready_steps": ready_steps,
            "waiting_steps": waiting_steps,
            "running_steps": running_steps,
        }

    @_synchronized
    def get_dispatch_plan(self, mission_id, *, max_workers=1):
        """Return a bounded readiness plan; this method never starts specialist work."""
        _validate_mission_id(mission_id)
        if (isinstance(max_workers, bool) or not isinstance(max_workers, int)
                or not 1 <= max_workers <= 4):
            raise ValueError("max_workers must be an integer from 1 to 4.")
        mission = self.db.execute(
            "SELECT status FROM missions WHERE id=?", (mission_id,)
        ).fetchone()
        if mission is None:
            raise KeyError(mission_id)
        readiness = self.get_ready_steps(mission_id)
        ready_ids = [item["step_id"] for item in readiness["ready_steps"]]
        candidates = min(len(ready_ids), max_workers)
        return {
            "mission_id": mission_id,
            "mission_status": mission["status"],
            "ready_step_ids": ready_ids,
            "waiting_step_ids": readiness["waiting_steps"],
            "running_step_ids": readiness["running_steps"],
            "ready_count": len(ready_ids),
            "max_workers": max_workers,
            "max_parallel_steps": candidates,
            "dispatch_mode": (
                "parallel_candidates" if candidates > 1 else "sequential"
            ),
            "dispatch_performed": False,
        }

    @_synchronized
    def get_recovery_status(self, mission_id):
        """Describe recovery state using safe step IDs and counts only."""
        _validate_mission_id(mission_id)
        mission = self.db.execute(
            "SELECT status FROM missions WHERE id=?", (mission_id,)
        ).fetchone()
        if mission is None:
            raise KeyError(mission_id)
        rows = self.db.execute(
            "SELECT step_id,status FROM mission_step_runs "
            "WHERE mission_id=? ORDER BY ordinal",
            (mission_id,),
        ).fetchall()
        counts = {
            "PENDING": 0, "RUNNING": 0, "COMPLETED": 0,
            "FAILED": 0, "INTERRUPTED": 0,
        }
        groups = {status.lower() + "_steps": [] for status in counts}
        for row in rows:
            status = row["status"]
            if status in counts:
                counts[status] += 1
                groups[status.lower() + "_steps"].append(row["step_id"])
        mission_status = mission["status"]
        if mission_status in {"COMPLETED", "CANCELLED"}:
            recovery_state = "terminal"
        elif mission_status == "RUNNING":
            recovery_state = (
                "recovery_required" if counts["RUNNING"] or not rows else "running"
            )
        elif counts["INTERRUPTED"]:
            recovery_state = "review_required"
        elif mission_status == "FAILED" or counts["FAILED"]:
            recovery_state = "failed"
        elif mission_status == "BLOCKED":
            recovery_state = "blocked"
        elif mission_status == "PAUSED":
            recovery_state = "resumable"
        else:
            recovery_state = "ready"
        return {
            "mission_id": mission_id,
            "mission_status": mission_status,
            "recovery_state": recovery_state,
            "step_counts": counts,
            **groups,
        }

    @_synchronized
    def get_execution_snapshot(self, mission_id, *, event_limit=20):
        """Return a bounded, read-only mission overview with no plan or step payloads."""
        _validate_mission_id(mission_id)
        if isinstance(event_limit, bool) or not isinstance(event_limit, int) or not 1 <= event_limit <= 200:
            raise ValueError("Mission snapshot event limit must be an integer from 1 to 200.")
        row = self.db.execute(
            "SELECT id,title,status,progress,scheduled_at,created_at,updated_at "
            "FROM missions WHERE id=?",
            (mission_id,),
        ).fetchone()
        if row is None:
            raise KeyError(mission_id)
        page = self.list_event_page(mission_id, limit=event_limit)
        return {
            "mission": dict(row),
            "step_summary": self.get_step_summary(mission_id),
            "readiness": self.get_ready_steps(mission_id),
            "dispatch_plan": self.get_dispatch_plan(mission_id),
            "recent_events": page["events"],
            "events_has_more": page["has_more"],
            "next_event_before_id": page["next_before_id"],
        }

    @_synchronized
    def initialize_step_runs(self, mission_id, steps):
        """Persist a validated plan once; retries reuse its original step definitions."""
        _validate_mission_id(mission_id)
        if not isinstance(steps, list) or not 1 <= len(steps) <= 100:
            raise ValueError("Mission steps must be a list containing 1–100 entries.")
        expected = []
        seen = set()
        for index, step in enumerate(steps):
            if not isinstance(step, dict) or set(step) - {
                "id", "title", "specialist", "capability", "input", "depends_on"
            }:
                raise ValueError(f"Mission step {index + 1} has an invalid structure.")
            if not {"id", "title", "specialist", "capability"}.issubset(step):
                raise ValueError(f"Mission step {index + 1} is missing required fields.")
            step_id = step["id"]
            _validate_step_id(step_id)
            if step_id in seen:
                raise ValueError(f"Duplicate mission step ID: {step_id}.")
            seen.add(step_id)
            title, specialist, capability = step["title"], step["specialist"], step["capability"]
            payload = step.get("input", {})
            if not isinstance(title, str) or not title.strip() or len(title) > 200:
                raise ValueError(f"Mission step {step_id} needs a title of 1–200 characters.")
            if not isinstance(specialist, str) or not specialist or not isinstance(capability, str) or not capability:
                raise ValueError(f"Mission step {step_id} needs specialist and capability names.")
            if not isinstance(payload, dict):
                raise ValueError(f"Mission step {step_id} input must be an object.")
            encoded = _encode_bounded_json(
                payload, max_bytes=16 * 1024, label="Mission step input"
            )
            dependencies = step.get("depends_on", [])
            if not isinstance(dependencies, list) or len(dependencies) > 99:
                raise ValueError(f"Mission step {step_id} has invalid dependencies.")
            if any(not isinstance(item, str) or item not in seen - {step_id}
                   for item in dependencies):
                raise ValueError(f"Mission step {step_id} has invalid dependencies.")
            if len(set(dependencies)) != len(dependencies):
                raise ValueError(f"Mission step {step_id} has duplicate dependencies.")
            encoded_dependencies = json.dumps(
                dependencies, ensure_ascii=False, separators=(",", ":")
            )
            expected.append((
                step_id, index, title.strip(), specialist, capability, encoded,
                encoded_dependencies,
            ))
        # Serialize the existence check and initial insert across independent
        # MissionStore connections. Otherwise concurrent runners can both observe
        # an empty step table before either inserts the immutable plan.
        self.db.execute("BEGIN IMMEDIATE")
        try:
            if self.db.execute(
                "SELECT 1 FROM missions WHERE id=?", (mission_id,)
            ).fetchone() is None:
                raise KeyError(mission_id)
            existing = self.db.execute(
                "SELECT step_id,ordinal,title,specialist,capability,input_json,depends_on_json "
                "FROM mission_step_runs WHERE mission_id=? ORDER BY ordinal",
                (mission_id,),
            ).fetchall()
            if existing:
                actual = [tuple(row) for row in existing]
                if actual != expected:
                    raise ValueError(
                        "Stored mission steps differ from the saved plan; refusing to replace execution history."
                    )
                self.db.commit()
                return
            now = _now()
            self.db.executemany(
                """INSERT INTO mission_step_runs
                   (mission_id,step_id,ordinal,title,specialist,capability,input_json,
                    depends_on_json,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                [(mission_id, *step, now) for step in expected],
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

    @_synchronized
    def list_step_runs(self, mission_id):
        _validate_mission_id(mission_id)
        if self.db.execute("SELECT 1 FROM missions WHERE id=?", (mission_id,)).fetchone() is None:
            raise KeyError(mission_id)
        rows = self.db.execute(
            """SELECT step_id,ordinal,title,specialist,capability,input_json,depends_on_json,status,
                      attempts,result_json,error,updated_at
               FROM mission_step_runs WHERE mission_id=? ORDER BY ordinal""",
            (mission_id,),
        ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["input"] = json.loads(item.pop("input_json"))
            item["depends_on"] = json.loads(item.pop("depends_on_json"))
            item["result"] = json.loads(item.pop("result_json")) if item["result_json"] else None
            result.append(item)
        return result

    @_synchronized
    def record_step_interrupted(self, mission_id, step_id, *, worker_id=None):
        """Persist an uncertain in-flight outcome; never silently retry it."""
        _validate_mission_id(mission_id)
        _validate_step_id(step_id)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            if worker_id is not None:
                mission = self.db.execute(
                    "SELECT status,worker_id FROM missions WHERE id=?", (mission_id,)
                ).fetchone()
                if mission is None:
                    raise KeyError(mission_id)
                if mission["status"] != "RUNNING" or mission["worker_id"] != worker_id:
                    raise InvalidMissionTransition("Worker does not own the running mission.")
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
        _validate_mission_id(mission_id)
        _validate_step_id(step_id)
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
            attempt_row = self.db.execute(
                "SELECT attempts FROM mission_step_runs WHERE mission_id=? AND step_id=?",
                (mission_id, step_id),
            ).fetchone()
            if attempt_row["attempts"] >= MAX_STEP_ATTEMPTS:
                raise ValueError(
                    f"Mission step attempt limit reached ({MAX_STEP_ATTEMPTS})."
                )
            mission = self.db.execute(
                "SELECT status FROM missions WHERE id=?", (mission_id,)
            ).fetchone()
            if mission is None:
                raise KeyError(mission_id)
            if mission["status"] != "PAUSED":
                raise InvalidMissionTransition(
                    "An interrupted step can only be retried while the mission is PAUSED."
                )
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
    def recover_running_mission(self, mission_id, *, expected_worker_id=None):
        """Move a stale RUNNING mission to PAUSED and quarantine uncertain steps.

        This operation does not retry or replay any step. It is intended only
        after an explicit user-authorized recovery request.
        """
        _validate_mission_id(mission_id)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            mission = self.db.execute(
                "SELECT status,worker_id FROM missions WHERE id=?", (mission_id,)
            ).fetchone()
            if mission is None:
                raise KeyError(mission_id)
            if mission["status"] != "RUNNING":
                raise InvalidMissionTransition(
                    "Only a RUNNING mission can be recovered from an uncertain process state."
                )
            if expected_worker_id is not None and (
                not isinstance(expected_worker_id, str)
                or mission["worker_id"] != expected_worker_id
            ):
                raise InvalidMissionTransition(
                    "Recovery rejected because this worker no longer owns the mission."
                )
            running = self.db.execute(
                "SELECT step_id FROM mission_step_runs "
                "WHERE mission_id=? AND status='RUNNING' ORDER BY ordinal",
                (mission_id,),
            ).fetchall()
            now = _now()
            safe_error = "Process stopped before the step outcome was recorded; external outcome is uncertain."
            step_ids = [row["step_id"] for row in running]
            for step_id in step_ids:
                self.db.execute(
                    """UPDATE mission_step_runs SET status='INTERRUPTED',
                       result_json=NULL,error=?,updated_at=?
                       WHERE mission_id=? AND step_id=? AND status='RUNNING'""",
                    (safe_error, now, mission_id, step_id),
                )
                self._record_event(
                    mission_id, "step_interrupted",
                    detail=f"{step_id}: {safe_error}",
                )
            reason = (
                "Mission recovered after an uncertain process stop. "
                "Review interrupted steps before explicitly retrying."
            )
            self.db.execute(
                "UPDATE missions SET status='PAUSED',detail=?,updated_at=? "
                "WHERE id=? AND status='RUNNING'",
                (reason, now, mission_id),
            )
            self._record_event(
                mission_id, "status_changed", from_status="RUNNING",
                to_status="PAUSED", detail=reason,
            )
            self.db.commit()
            return {"mission_id": mission_id, "status": "PAUSED",
                    "interrupted_steps": step_ids}
        except Exception:
            self.db.rollback()
            raise

    @_synchronized
    def record_step_started(self, mission_id, step_id, *, worker_id=None):
        _validate_mission_id(mission_id)
        _validate_step_id(step_id)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            mission = self.db.execute(
                "SELECT status,cancel_requested,worker_id FROM missions WHERE id=?",
                (mission_id,),
            ).fetchone()
            if mission is None:
                raise KeyError(mission_id)
            if worker_id is not None and (
                mission["status"] != "RUNNING" or mission["worker_id"] != worker_id
            ):
                raise InvalidMissionTransition("Worker does not own the running mission.")
            if mission["status"] != "RUNNING":
                raise InvalidMissionTransition(
                    "Mission steps can start only while the mission is RUNNING."
                )
            if mission["cancel_requested"]:
                self.db.commit()
                return None
            row = self.db.execute(
                "SELECT status,attempts,depends_on_json FROM mission_step_runs "
                "WHERE mission_id=? AND step_id=?",
                (mission_id, step_id),
            ).fetchone()
            if row is None:
                raise KeyError(step_id)
            if row["status"] == "COMPLETED":
                self.db.commit()
                return row["attempts"]
            if row["status"] == "RUNNING":
                raise ValueError("Mission step is already running; duplicate execution is blocked.")
            if row["status"] == "INTERRUPTED":
                raise ValueError("Interrupted mission step requires an explicit retry authorization.")
            dependencies = json.loads(row["depends_on_json"] or "[]")
            if dependencies:
                placeholders = ",".join("?" for _ in dependencies)
                completed = {
                    dependency["step_id"]
                    for dependency in self.db.execute(
                        "SELECT step_id FROM mission_step_runs "
                        "WHERE mission_id=? AND status='COMPLETED' "
                        f"AND step_id IN ({placeholders})",
                        (mission_id, *dependencies),
                    ).fetchall()
                }
                if len(completed) != len(dependencies):
                    raise ValueError(
                        "Mission step cannot start until all dependencies are completed."
                    )
            if row["status"] not in {"PENDING", "FAILED"}:
                raise ValueError("Mission step is not in a startable state.")
            if row["attempts"] >= MAX_STEP_ATTEMPTS:
                raise ValueError(
                    f"Mission step attempt limit reached ({MAX_STEP_ATTEMPTS})."
                )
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
    def record_step_finished(self, mission_id, step_id, *, result=None, error=None, worker_id=None):
        _validate_mission_id(mission_id)
        _validate_step_id(step_id)
        if (result is None) == (error is None):
            raise ValueError("Provide exactly one of result or error.")
        result_json = (
            _encode_bounded_json(
                result, max_bytes=64 * 1024, label="Step result"
            )
            if error is None else None
        )
        if error is not None and (not isinstance(error, str) or not error.strip() or len(error) > 2000):
            raise ValueError("Step error must be non-empty text up to 2000 characters.")
        clean_error = error.strip() if error is not None else None
        status = "COMPLETED" if error is None else "FAILED"
        self.db.execute("BEGIN IMMEDIATE")
        try:
            if worker_id is not None:
                mission = self.db.execute(
                    "SELECT status,worker_id FROM missions WHERE id=?", (mission_id,)
                ).fetchone()
                if mission is None:
                    raise KeyError(mission_id)
                if mission["status"] != "RUNNING" or mission["worker_id"] != worker_id:
                    raise InvalidMissionTransition("Worker does not own the running mission.")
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
    def update_progress(self, mission_id, progress, detail=None, *, worker_id=None):
        _validate_mission_id(mission_id)
        if isinstance(progress, bool) or not isinstance(progress, int) or not 0 <= progress <= 100:
            raise ValueError("Mission progress must be an integer from 0 to 100.")
        if detail is not None and (not isinstance(detail, str) or len(detail) > 1000):
            raise ValueError("Mission progress detail must be text up to 1000 characters.")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute(
                "SELECT status,worker_id FROM missions WHERE id=?", (mission_id,)
            ).fetchone()
            if row is None:
                raise KeyError(mission_id)
            if worker_id is not None and (
                row["status"] != "RUNNING" or row["worker_id"] != worker_id
            ):
                raise InvalidMissionTransition("Worker does not own the running mission.")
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
    def transition(self, mission_id, new_status, expected_status=None, reason=None, *, expected_worker_id=None):
        _validate_mission_id(mission_id)
        if not isinstance(new_status, str) or new_status not in MISSION_STATES:
            raise InvalidMissionTransition(f"Unknown mission status: {new_status}")
        if expected_status is not None and (
            not isinstance(expected_status, str) or expected_status not in MISSION_STATES
        ):
            raise ValueError("Expected mission status must be a known status.")
        if reason is not None and (not isinstance(reason, str) or len(reason) > 1000):
            raise ValueError("Mission transition reason must be text up to 1000 characters.")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute(
                "SELECT * FROM missions WHERE id=?", (mission_id,)
            ).fetchone()
            if row is None:
                raise KeyError(mission_id)
            current = row["status"]
            if (expected_worker_id is not None and current == "RUNNING"
                    and row["worker_id"] != expected_worker_id):
                raise InvalidMissionTransition("Worker does not own the running mission.")
            if expected_status is not None and current != expected_status:
                raise InvalidMissionTransition(
                    f"Mission is {current}; expected status {expected_status}."
                )
            if new_status not in _ALLOWED_TRANSITIONS[current]:
                raise InvalidMissionTransition(
                    f"Transition from {current} to {new_status} is not allowed."
                )
            if current == "QUEUED" and new_status == "PLANNED":
                scheduled_at = row["scheduled_at"]
                if scheduled_at is not None and scheduled_at > _now():
                    raise InvalidMissionTransition(
                        "Mission cannot leave QUEUED before its scheduled time."
                    )
            if current == "PAUSED" and new_status == "RUNNING":
                unresolved = self.db.execute(
                    "SELECT status, COUNT(*) AS count FROM mission_step_runs "
                    "WHERE mission_id=? AND status IN ('INTERRUPTED','RUNNING') "
                    "GROUP BY status",
                    (mission_id,),
                ).fetchall()
                unresolved_statuses = {row["status"]: row["count"] for row in unresolved}
                if unresolved_statuses.get("RUNNING", 0):
                    raise InvalidMissionTransition(
                        "A mission step is still in-flight; recover it before resuming."
                    )
                if unresolved_statuses.get("INTERRUPTED", 0):
                    raise InvalidMissionTransition(
                        "Mission cannot resume until interrupted steps are reviewed and explicitly "
                        "authorized for retry."
                    )
            if new_status == "COMPLETED":
                unfinished = self.db.execute(
                    "SELECT COUNT(*) FROM mission_step_runs "
                    "WHERE mission_id=? AND status!='COMPLETED'",
                    (mission_id,),
                ).fetchone()[0]
                if unfinished:
                    raise InvalidMissionTransition(
                        "Mission cannot be completed until all persisted steps are completed."
                    )
            final_status = (
                "CANCELLED"
                if new_status == "COMPLETED" and row["cancel_requested"]
                else new_status
            )
            clean_reason = reason.strip() if reason and reason.strip() else None
            if final_status == "CANCELLED" and not clean_reason:
                clean_reason = "Mission cancellation was requested before completion."
            progress = 100 if final_status == "COMPLETED" else row["progress"]
            self.db.execute(
                "UPDATE missions SET status=?, detail=?, progress=?, updated_at=? WHERE id=?",
                (final_status, clean_reason, progress, _now(), mission_id),
            )
            self._record_event(
                mission_id, "status_changed", from_status=current,
                to_status=final_status, progress=progress, detail=clean_reason,
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        return self.get(mission_id)

    @_synchronized
    def get_worker_status(self, mission_id, *, now=None, stale_after_seconds=30):
        """Return worker liveness diagnostics; stale status never triggers recovery."""
        _validate_mission_id(mission_id)
        if (isinstance(stale_after_seconds, bool)
                or not isinstance(stale_after_seconds, int)
                or not 1 <= stale_after_seconds <= 86400):
            raise ValueError("stale_after_seconds must be an integer from 1 to 86400.")
        cutoff = datetime.fromisoformat(
            _normalize_utc_timestamp(
                now if now is not None else datetime.now(timezone.utc),
                "Current time",
            )
        )
        row = self.db.execute(
            "SELECT status,worker_id,worker_started_at,worker_heartbeat_at "
            "FROM missions WHERE id=?",
            (mission_id,),
        ).fetchone()
        if row is None:
            raise KeyError(mission_id)
        heartbeat_at = row["worker_heartbeat_at"]
        age = None
        stale = False
        state = "inactive"
        if row["status"] == "RUNNING":
            if not row["worker_id"] or not heartbeat_at:
                state = "untracked"
            else:
                heartbeat = datetime.fromisoformat(heartbeat_at)
                age = max(0.0, (cutoff - heartbeat).total_seconds())
                stale = age > stale_after_seconds
                state = "stale" if stale else "active"
        return {
            "mission_id": mission_id,
            "mission_status": row["status"],
            "worker_id": row["worker_id"],
            "started_at": row["worker_started_at"],
            "heartbeat_at": heartbeat_at,
            "heartbeat_age_seconds": age,
            "stale_after_seconds": stale_after_seconds,
            "stale": stale,
            "state": state,
            "automatic_recovery": False,
        }

    @_synchronized
    def heartbeat(self, mission_id, worker_id, *, now=None):
        """Refresh a running worker heartbeat only when the caller owns the claim."""
        _validate_mission_id(mission_id)
        if (not isinstance(worker_id, str) or not worker_id.strip()
                or len(worker_id.strip()) > 128):
            raise ValueError("Worker ID must contain 1–128 characters.")
        clean_worker_id = worker_id.strip()
        timestamp = _normalize_utc_timestamp(
            now if now is not None else datetime.now(timezone.utc),
            "Worker heartbeat",
        )
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute(
                "SELECT status,worker_id FROM missions WHERE id=?", (mission_id,)
            ).fetchone()
            if row is None:
                raise KeyError(mission_id)
            if row["status"] != "RUNNING" or row["worker_id"] != clean_worker_id:
                raise InvalidMissionTransition(
                    "Worker heartbeat rejected because this worker does not own the running mission."
                )
            self.db.execute(
                "UPDATE missions SET worker_heartbeat_at=? WHERE id=?",
                (timestamp, mission_id),
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        return self.get_worker_status(mission_id, now=timestamp)

    @_synchronized
    def claim_for_run(self, mission_id, worker_id="legacy", *, now=None):
        """Atomically claim an eligible mission and persist its worker identity."""
        _validate_mission_id(mission_id)
        if (not isinstance(worker_id, str) or not worker_id.strip()
                or len(worker_id.strip()) > 128):
            raise ValueError("Worker ID must contain 1–128 characters.")
        clean_worker_id = worker_id.strip()
        timestamp = _normalize_utc_timestamp(
            now if now is not None else datetime.now(timezone.utc),
            "Worker claim",
        )
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute(
                "SELECT status,scheduled_at FROM missions WHERE id=?", (mission_id,)
            ).fetchone()
            if row is None:
                raise KeyError(mission_id)
            current = row["status"]
            if current == "RUNNING" or current not in {
                "QUEUED", "PLANNED", "BLOCKED", "PAUSED"
            }:
                self.db.commit()
                return False
            if current == "QUEUED" and row["scheduled_at"] is not None:
                if row["scheduled_at"] > timestamp:
                    self.db.commit()
                    return False
            if current == "PAUSED":
                unresolved = self.db.execute(
                    "SELECT COUNT(*) FROM mission_step_runs "
                    "WHERE mission_id=? AND status IN ('RUNNING','INTERRUPTED')",
                    (mission_id,),
                ).fetchone()[0]
                if unresolved:
                    self.db.commit()
                    return False
            now = timestamp
            if current == "QUEUED":
                self.db.execute(
                    "UPDATE missions SET status='PLANNED',updated_at=? WHERE id=?",
                    (now, mission_id),
                )
                self._record_event(
                    mission_id, "status_changed", from_status="QUEUED",
                    to_status="PLANNED", detail="Mission claimed for execution",
                )
                current = "PLANNED"
            self.db.execute(
                "UPDATE missions SET status='RUNNING',worker_id=?,"
                "worker_started_at=?,worker_heartbeat_at=?,updated_at=? WHERE id=?",
                (clean_worker_id, now, now, now, mission_id),
            )
            self._record_event(
                mission_id, "status_changed", from_status=current,
                to_status="RUNNING", detail="Mission claimed for execution",
            )
            self.db.commit()
            return True
        except Exception:
            self.db.rollback()
            raise


    @_synchronized
    def is_cancel_requested(self, mission_id):
        _validate_mission_id(mission_id)
        row = self.db.execute(
            "SELECT cancel_requested FROM missions WHERE id=?", (mission_id,)
        ).fetchone()
        if row is None:
            raise KeyError(mission_id)
        return bool(row["cancel_requested"])

    @_synchronized
    def request_cancel(self, mission_id):
        """Request graceful cancellation; an in-flight specialist is never killed mid-call."""
        _validate_mission_id(mission_id)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute(
                "SELECT status,cancel_requested FROM missions WHERE id=?",
                (mission_id,),
            ).fetchone()
            if row is None:
                raise KeyError(mission_id)
            current = row["status"]
            if current in {"COMPLETED", "CANCELLED"}:
                self.db.commit()
                return False
            now = _now()
            if row["cancel_requested"]:
                if current != "RUNNING" and "CANCELLED" in _ALLOWED_TRANSITIONS[current]:
                    reason = "Previously requested cancellation finalized after recovery."
                    self.db.execute(
                        "UPDATE missions SET status='CANCELLED',updated_at=?,detail=? WHERE id=?",
                        (now, reason, mission_id),
                    )
                    self._record_event(
                        mission_id, "status_changed", from_status=current,
                        to_status="CANCELLED", detail=reason,
                    )
                    self.db.commit()
                    return True
                self.db.commit()
                return False
            if current == "RUNNING":
                self.db.execute(
                    "UPDATE missions SET cancel_requested=1,updated_at=? WHERE id=?",
                    (now, mission_id),
                )
                self._record_event(
                    mission_id, "cancellation_requested", from_status=current,
                    to_status=current, detail="Graceful cancellation requested",
                )
            elif current in {
                "QUEUED", "PLANNED", "AWAITING_APPROVAL", "PAUSED", "BLOCKED", "FAILED"
            }:
                if "CANCELLED" not in _ALLOWED_TRANSITIONS[current]:
                    self.db.commit()
                    return False
                self.db.execute(
                    "UPDATE missions SET status='CANCELLED',cancel_requested=1,updated_at=? "
                    "WHERE id=?",
                    (now, mission_id),
                )
                self._record_event(
                    mission_id, "status_changed", from_status=current,
                    to_status="CANCELLED", detail="Mission cancelled before execution resumed",
                )
            else:
                self.db.commit()
                return False
            self.db.commit()
            return True
        except Exception:
            self.db.rollback()
            raise

    @_synchronized
    def finalize_cancellation(self, mission_id, *, reason="Mission cancelled at a safe step boundary."):
        _validate_mission_id(mission_id)
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 1000:
            raise ValueError("Cancellation reason must be non-empty text up to 1000 characters.")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute(
                "SELECT status,cancel_requested FROM missions WHERE id=?",
                (mission_id,),
            ).fetchone()
            if row is None:
                raise KeyError(mission_id)
            if row["status"] == "CANCELLED":
                self.db.commit()
                return self.get(mission_id)
            if row["status"] != "RUNNING" or not row["cancel_requested"]:
                raise InvalidMissionTransition(
                    "Mission cancellation must be requested while the mission is running."
                )
            unresolved = self.db.execute(
                "SELECT COUNT(*) FROM mission_step_runs WHERE mission_id=? AND status='RUNNING'",
                (mission_id,),
            ).fetchone()[0]
            if unresolved:
                raise InvalidMissionTransition(
                    "Mission cannot be cancelled while a step is still marked RUNNING."
                )
            clean_reason = reason.strip()
            self.db.execute(
                "UPDATE missions SET status='CANCELLED',updated_at=?,detail=? WHERE id=?",
                ( _now(), clean_reason, mission_id),
            )
            self._record_event(
                mission_id, "status_changed", from_status="RUNNING",
                to_status="CANCELLED", detail=clean_reason,
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        return self.get(mission_id)

    @_synchronized
    def close(self):
        self.db.close()
