"""Domain model and validation for Job Application Tracker.

Author: Aryanmouli Cherupalli
"""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from urllib.parse import urlparse

STAGES = ("saved", "applied", "screening", "interview", "offer", "rejected", "withdrawn")
TERMINAL_STAGES = ("offer", "rejected", "withdrawn")
TEXT_FIELDS = ("company", "role", "location", "source", "job_url", "notes", "contact")
EDITABLE_FIELDS = TEXT_FIELDS + ("salary_min", "salary_max", "stage", "applied_date")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class ValidationError(ValueError):
    """Raised when user supplied data fails validation."""


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_date(value, field: str) -> str:
    if not isinstance(value, str) or not _DATE_RE.match(value.strip()):
        raise ValidationError(f"{field} must be a date in YYYY-MM-DD format")
    try:
        return date.fromisoformat(value.strip()).isoformat()
    except ValueError as exc:
        raise ValidationError(f"{field} is not a real calendar date") from exc


def _clean_text(value, field: str, max_len: int = 2000) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text")
    value = value.strip()
    if len(value) > max_len:
        raise ValidationError(f"{field} is too long (max {max_len} characters)")
    return value


def _clean_salary(value, field: str):
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{field} must be a number")
    if value < 0:
        raise ValidationError(f"{field} must not be negative")
    return int(value) if float(value).is_integer() else float(value)


def validate_application(data, *, partial: bool = False) -> dict:
    """Return a cleaned application dict, or raise ValidationError."""
    if not isinstance(data, dict):
        raise ValidationError("application payload must be a JSON object")
    unknown = set(data) - set(EDITABLE_FIELDS)
    if unknown:
        raise ValidationError(f"unknown field(s): {', '.join(sorted(unknown))}")

    out: dict = {}
    for field in TEXT_FIELDS:
        if field in data:
            out[field] = _clean_text(data[field], field, 500 if field != "notes" else 5000)
        elif not partial:
            out[field] = ""

    for field in ("salary_min", "salary_max"):
        if field in data:
            out[field] = _clean_salary(data[field], field)
        elif not partial:
            out[field] = None

    if "stage" in data:
        stage = _clean_text(data["stage"], "stage", 40).lower()
        if stage not in STAGES:
            raise ValidationError(f"stage must be one of: {', '.join(STAGES)}")
        out["stage"] = stage
    elif not partial:
        out["stage"] = "saved"

    if "applied_date" in data:
        value = data["applied_date"]
        out["applied_date"] = None if value in (None, "") else parse_date(value, "applied_date")
    elif not partial:
        out["applied_date"] = None

    if not partial or "company" in out:
        if not out.get("company"):
            raise ValidationError("company is required")
    if not partial or "role" in out:
        if not out.get("role"):
            raise ValidationError("role is required")

    url = out.get("job_url", "")
    if url:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValidationError("job_url must be a valid http or https URL")

    low, high = out.get("salary_min"), out.get("salary_max")
    if low is not None and high is not None and low > high:
        raise ValidationError("salary_min must not be greater than salary_max")
    return out


def validate_followup(data) -> dict:
    if not isinstance(data, dict):
        raise ValidationError("follow-up payload must be a JSON object")
    unknown = set(data) - {"due_date", "note"}
    if unknown:
        raise ValidationError(f"unknown field(s): {', '.join(sorted(unknown))}")
    if "due_date" not in data:
        raise ValidationError("due_date is required")
    return {
        "due_date": parse_date(data["due_date"], "due_date"),
        "note": _clean_text(data.get("note", ""), "note", 1000),
    }
