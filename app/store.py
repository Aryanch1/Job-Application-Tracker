"""SQLite persistence layer for Job Application Tracker.

Author: Aryanmouli Cherupalli
"""
from __future__ import annotations

import sqlite3
import threading
from datetime import date

from .models import STAGES, ValidationError, parse_date, utc_now, validate_application, validate_followup

SORT_COLUMNS = {
    "created_at": "created_at",
    "updated_at": "updated_at",
    "company": "company COLLATE NOCASE",
    "role": "role COLLATE NOCASE",
    "salary_max": "salary_max",
    "salary_min": "salary_min",
    "applied_date": "applied_date",
    "stage_changed_at": "stage_changed_at",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company TEXT NOT NULL,
    role TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    job_url TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    contact TEXT NOT NULL DEFAULT '',
    salary_min NUMERIC,
    salary_max NUMERIC,
    stage TEXT NOT NULL DEFAULT 'saved',
    applied_date TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    stage_changed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS stage_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    from_stage TEXT,
    to_stage TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    changed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS followups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    due_date TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    completed_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_apps_stage ON applications(stage);
CREATE INDEX IF NOT EXISTS idx_history_app ON stage_history(application_id);
CREATE INDEX IF NOT EXISTS idx_followups_due ON followups(due_date);
"""

APP_COLUMNS = (
    "id, company, role, location, source, job_url, notes, contact, salary_min,"
    " salary_max, stage, applied_date, created_at, updated_at, stage_changed_at"
)


class NotFoundError(LookupError):
    pass


class TrackerStore:
    """Thread-safe SQLite store. One connection, guarded by a lock."""

    def __init__(self, db_path: str = "tracker.db"):
        self.db_path = db_path
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- applications -----------------------------------------------------
    def create_application(self, data: dict, *, now: str | None = None) -> dict:
        cleaned = validate_application(data)
        now = now or utc_now()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO applications (company, role, location, source, job_url, notes,"
                " contact, salary_min, salary_max, stage, applied_date, created_at, updated_at,"
                " stage_changed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    cleaned["company"], cleaned["role"], cleaned["location"], cleaned["source"],
                    cleaned["job_url"], cleaned["notes"], cleaned["contact"],
                    cleaned["salary_min"], cleaned["salary_max"], cleaned["stage"],
                    cleaned["applied_date"], now, now, now,
                ),
            )
            app_id = cur.lastrowid
            self._conn.execute(
                "INSERT INTO stage_history (application_id, from_stage, to_stage, note, changed_at)"
                " VALUES (?,?,?,?,?)",
                (app_id, None, cleaned["stage"], "Application created", now),
            )
            self._conn.commit()
        return self.get_application(app_id)

    def get_application(self, app_id: int) -> dict:
        with self._lock:
            row = self._conn.execute(
                f"SELECT {APP_COLUMNS} FROM applications WHERE id = ?", (app_id,)
            ).fetchone()
        if row is None:
            raise NotFoundError(f"application {app_id} not found")
        return dict(row)

    def list_applications(
        self,
        *,
        search: str = "",
        stage: str = "",
        source: str = "",
        location: str = "",
        sort: str = "updated_at",
        order: str = "desc",
        limit: int = 200,
        offset: int = 0,
    ) -> dict:
        if stage and stage not in STAGES:
            raise ValidationError(f"stage must be one of: {', '.join(STAGES)}")
        if sort not in SORT_COLUMNS:
            raise ValidationError(f"sort must be one of: {', '.join(sorted(SORT_COLUMNS))}")
        if order not in ("asc", "desc"):
            raise ValidationError("order must be asc or desc")
        if not isinstance(limit, int) or not 1 <= limit <= 1000:
            raise ValidationError("limit must be between 1 and 1000")
        if not isinstance(offset, int) or offset < 0:
            raise ValidationError("offset must be zero or greater")

        clauses, params = [], []
        if search:
            like = f"%{search.strip()}%"
            clauses.append(
                "(company LIKE ? OR role LIKE ? OR location LIKE ? OR source LIKE ?"
                " OR notes LIKE ? OR contact LIKE ?)"
            )
            params.extend([like] * 6)
        if stage:
            clauses.append("stage = ?")
            params.append(stage)
        if source:
            clauses.append("source = ? COLLATE NOCASE")
            params.append(source.strip())
        if location:
            clauses.append("location LIKE ?")
            params.append(f"%{location.strip()}%")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        with self._lock:
            total = self._conn.execute(
                f"SELECT COUNT(*) FROM applications {where}", params
            ).fetchone()[0]
            rows = self._conn.execute(
                f"SELECT {APP_COLUMNS} FROM applications {where}"
                f" ORDER BY {SORT_COLUMNS[sort]} {order.upper()}, id DESC LIMIT ? OFFSET ?",
                [*params, limit, offset],
            ).fetchall()
        return {"items": [dict(r) for r in rows], "total": total, "limit": limit, "offset": offset}

    def update_application(self, app_id: int, data: dict, *, now: str | None = None) -> dict:
        current = self.get_application(app_id)
        cleaned = validate_application(data, partial=True)
        if not cleaned:
            raise ValidationError("no fields to update")
        # Cross-field salary check against the merged record.
        merged = {**current, **cleaned}
        low, high = merged.get("salary_min"), merged.get("salary_max")
        if low is not None and high is not None and low > high:
            raise ValidationError("salary_min must not be greater than salary_max")
        now = now or utc_now()
        stage_change = "stage" in cleaned and cleaned["stage"] != current["stage"]
        assignments = ", ".join(f"{key} = ?" for key in cleaned)
        params = list(cleaned.values())
        with self._lock:
            self._conn.execute(
                f"UPDATE applications SET {assignments}, updated_at = ?"
                + (", stage_changed_at = ?" if stage_change else "")
                + " WHERE id = ?",
                [*params, now, *([now] if stage_change else []), app_id],
            )
            if stage_change:
                self._conn.execute(
                    "INSERT INTO stage_history (application_id, from_stage, to_stage, note, changed_at)"
                    " VALUES (?,?,?,?,?)",
                    (app_id, current["stage"], cleaned["stage"], "Stage updated", now),
                )
            self._conn.commit()
        return self.get_application(app_id)

    def delete_application(self, app_id: int) -> None:
        self.get_application(app_id)
        with self._lock:
            self._conn.execute("DELETE FROM applications WHERE id = ?", (app_id,))
            self._conn.commit()

    def change_stage(self, app_id: int, stage: str, note: str = "", *, now: str | None = None) -> dict:
        current = self.get_application(app_id)
        cleaned = validate_application({"stage": stage}, partial=True)
        if not isinstance(note, str) or len(note) > 1000:
            raise ValidationError("note must be text up to 1000 characters")
        now = now or utc_now()
        with self._lock:
            self._conn.execute(
                "UPDATE applications SET stage = ?, updated_at = ?, stage_changed_at = ? WHERE id = ?",
                (cleaned["stage"], now, now, app_id),
            )
            self._conn.execute(
                "INSERT INTO stage_history (application_id, from_stage, to_stage, note, changed_at)"
                " VALUES (?,?,?,?,?)",
                (app_id, current["stage"], cleaned["stage"], note.strip(), now),
            )
            self._conn.commit()
        return self.get_application(app_id)

    def stage_history(self, app_id: int) -> list[dict]:
        self.get_application(app_id)
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, application_id, from_stage, to_stage, note, changed_at"
                " FROM stage_history WHERE application_id = ? ORDER BY changed_at, id",
                (app_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def all_history(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, application_id, from_stage, to_stage, note, changed_at"
                " FROM stage_history ORDER BY application_id, changed_at, id"
            ).fetchall()
        return [dict(r) for r in rows]

    # -- follow-ups ---------------------------------------------------------
    def create_followup(self, app_id: int, data: dict, *, now: str | None = None) -> dict:
        self.get_application(app_id)
        cleaned = validate_followup(data)
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO followups (application_id, due_date, note, created_at) VALUES (?,?,?,?)",
                (app_id, cleaned["due_date"], cleaned["note"], now or utc_now()),
            )
            self._conn.commit()
            followup_id = cur.lastrowid
        return self.get_followup(followup_id)

    def get_followup(self, followup_id: int) -> dict:
        with self._lock:
            row = self._conn.execute(
                "SELECT f.id, f.application_id, f.due_date, f.note, f.completed_at, f.created_at,"
                " a.company, a.role, a.stage FROM followups f"
                " JOIN applications a ON a.id = f.application_id WHERE f.id = ?",
                (followup_id,),
            ).fetchone()
        if row is None:
            raise NotFoundError(f"follow-up {followup_id} not found")
        return dict(row)

    def list_followups(self, *, status: str = "all", today: str | None = None) -> list[dict]:
        if status not in ("all", "due", "overdue", "upcoming", "open", "completed"):
            raise ValidationError("status must be all, due, overdue, upcoming, open or completed")
        today = parse_date(today, "today") if today else date.today().isoformat()
        with self._lock:
            rows = self._conn.execute(
                "SELECT f.id, f.application_id, f.due_date, f.note, f.completed_at, f.created_at,"
                " a.company, a.role, a.stage FROM followups f"
                " JOIN applications a ON a.id = f.application_id ORDER BY f.due_date, f.id"
            ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            if item["completed_at"]:
                item["status"] = "completed"
            elif item["due_date"] < today:
                item["status"] = "overdue"
            elif item["due_date"] == today:
                item["status"] = "due"
            else:
                item["status"] = "upcoming"
            if status == "all" or item["status"] == status or (
                status == "open" and item["status"] != "completed"
            ):
                items.append(item)
        return items

    def complete_followup(self, followup_id: int, *, now: str | None = None) -> dict:
        self.get_followup(followup_id)
        with self._lock:
            self._conn.execute(
                "UPDATE followups SET completed_at = ? WHERE id = ?",
                (now or utc_now(), followup_id),
            )
            self._conn.commit()
        return self.get_followup(followup_id)

    def delete_followup(self, followup_id: int) -> None:
        self.get_followup(followup_id)
        with self._lock:
            self._conn.execute("DELETE FROM followups WHERE id = ?", (followup_id,))
            self._conn.commit()

    def find_duplicate(self, company: str, role: str, job_url: str = "") -> dict | None:
        with self._lock:
            if job_url:
                row = self._conn.execute(
                    f"SELECT {APP_COLUMNS} FROM applications WHERE job_url = ?", (job_url,)
                ).fetchone()
                if row:
                    return dict(row)
            row = self._conn.execute(
                f"SELECT {APP_COLUMNS} FROM applications"
                " WHERE company = ? COLLATE NOCASE AND role = ? COLLATE NOCASE",
                (company, role),
            ).fetchone()
        return dict(row) if row else None
