"""Governed skill proposals. This module never installs or executes proposed code."""
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


class SkillProposalError(ValueError):
    """Raised when a skill proposal or review is invalid."""


_ALLOWED_PERMISSIONS = {
    "read_files", "write_files", "browser_read", "desktop_control",
    "network_read", "local_compute",
}
_BLOCKED_CAPABILITY_PREFIXES = {
    "shell", "os", "process", "system", "credentials", "payments", "secrets",
}
_FIELDS = {
    "name", "summary", "capabilities", "dependencies", "permissions",
    "test_plan", "rollback_plan",
}


def _text(value, field, maximum, *, minimum=1):
    if not isinstance(value, str):
        raise SkillProposalError(f"{field} must be text.")
    value = value.strip()
    if not minimum <= len(value) <= maximum:
        raise SkillProposalError(f"{field} must contain {minimum}–{maximum} characters.")
    return value


def _string_list(value, field, maximum_items, maximum_length):
    if not isinstance(value, list) or not 1 <= len(value) <= maximum_items:
        raise SkillProposalError(f"{field} must contain 1–{maximum_items} items.")
    cleaned = [_text(item, field, maximum_length) for item in value]
    if len(set(cleaned)) != len(cleaned):
        raise SkillProposalError(f"{field} cannot contain duplicates.")
    return cleaned


def validate_skill_proposal(proposal):
    """Validate declarative metadata; executable source is deliberately unsupported."""
    if not isinstance(proposal, dict) or set(proposal) != _FIELDS:
        raise SkillProposalError("Proposal must contain only the documented metadata fields.")
    name = _text(proposal["name"], "Name", 64)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{1,63}", name):
        raise SkillProposalError("Name may contain only letters, numbers, spaces, '_' and '-'.")
    summary = _text(proposal["summary"], "Summary", 1000)
    capabilities = _string_list(proposal["capabilities"], "Capabilities", 20, 96)
    for capability in capabilities:
        if not re.fullmatch(r"[a-z][a-z0-9_-]{1,31}\.[a-z][a-z0-9_.-]{1,63}", capability):
            raise SkillProposalError(f"Invalid capability identifier: {capability}.")
        if capability.split(".", 1)[0] in _BLOCKED_CAPABILITY_PREFIXES:
            raise SkillProposalError(f"Capability namespace is blocked: {capability}.")
    dependencies = _string_list(proposal["dependencies"], "Dependencies", 20, 64)
    if any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", item)
           for item in dependencies):
        raise SkillProposalError("Dependencies must be plain package names, not paths or URLs.")
    permissions = _string_list(proposal["permissions"], "Permissions", 6, 32)
    unknown = set(permissions) - _ALLOWED_PERMISSIONS
    if unknown:
        raise SkillProposalError("Unsupported or sensitive permissions: " + ", ".join(sorted(unknown)))
    test_plan = _string_list(proposal["test_plan"], "Test plan", 10, 300)
    rollback_plan = _text(proposal["rollback_plan"], "Rollback plan", 1000)
    return {
        "name": name, "summary": summary,
        "capabilities": sorted(capabilities),
        "dependencies": sorted(dependencies, key=str.casefold),
        "permissions": sorted(permissions),
        "test_plan": test_plan, "rollback_plan": rollback_plan,
    }


class SkillProposalStore:
    """Persistent proposal/review queue; approval never installs or runs a skill."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.path), timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS skill_proposals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                summary TEXT NOT NULL,
                capabilities_json TEXT NOT NULL,
                dependencies_json TEXT NOT NULL,
                permissions_json TEXT NOT NULL,
                test_plan_json TEXT NOT NULL,
                rollback_plan TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'PROPOSED',
                review_note TEXT,
                installed INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                reviewed_at TEXT
            )
        """)
        self.db.commit()

    @staticmethod
    def _decode(row):
        if row is None:
            return None
        item = dict(row)
        for field in ("capabilities", "dependencies", "permissions", "test_plan"):
            item[field] = json.loads(item.pop(field + "_json"))
        item["installed"] = bool(item["installed"])
        return item

    def propose(self, **proposal):
        data = validate_skill_proposal(proposal)
        created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        cursor = self.db.execute(
            """INSERT INTO skill_proposals
               (name,summary,capabilities_json,dependencies_json,permissions_json,
                test_plan_json,rollback_plan,created_at)
               VALUES(?,?,?,?,?,?,?,?)""",
            (
                data["name"], data["summary"],
                json.dumps(data["capabilities"]), json.dumps(data["dependencies"]),
                json.dumps(data["permissions"]), json.dumps(data["test_plan"]),
                data["rollback_plan"], created_at,
            ),
        )
        self.db.commit()
        return int(cursor.lastrowid)

    def get(self, proposal_id):
        row = self.db.execute(
            "SELECT * FROM skill_proposals WHERE id=?", (proposal_id,)
        ).fetchone()
        if row is None:
            raise KeyError(proposal_id)
        return self._decode(row)

    def list(self, limit=100):
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
            raise SkillProposalError("Proposal list limit must be between 1 and 500.")
        rows = self.db.execute(
            "SELECT * FROM skill_proposals ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [self._decode(row) for row in rows]

    def review(self, proposal_id, decision, note, *, confirmed=False):
        if confirmed is not True:
            raise SkillProposalError("Review requires explicit confirmation.")
        if decision not in {"APPROVED_FOR_SANDBOX", "REJECTED"}:
            raise SkillProposalError("Review decision must approve for sandbox or reject.")
        note = _text(note, "Review note", 500)
        reviewed_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        cursor = self.db.execute(
            """UPDATE skill_proposals SET status=?,review_note=?,reviewed_at=?
               WHERE id=? AND status='PROPOSED'""",
            (decision, note, reviewed_at, proposal_id),
        )
        if cursor.rowcount != 1:
            self.db.rollback()
            if self.db.execute(
                "SELECT 1 FROM skill_proposals WHERE id=?", (proposal_id,)
            ).fetchone() is None:
                raise KeyError(proposal_id)
            raise SkillProposalError("This proposal has already been reviewed.")
        self.db.commit()
        return self.get(proposal_id)

    def close(self):
        self.db.close()
