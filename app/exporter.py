"""CSV and JSON export / import for Job Application Tracker.

Author: Aryanmouli Cherupalli
"""
from __future__ import annotations

import csv
import io
import json

from .models import EDITABLE_FIELDS, ValidationError, validate_application

EXPORT_FIELDS = (
    "id", "company", "role", "location", "salary_min", "salary_max", "source",
    "job_url", "contact", "stage", "applied_date", "notes",
    "created_at", "updated_at", "stage_changed_at",
)


def to_json(applications: list[dict]) -> str:
    return json.dumps({"applications": applications}, indent=2)


def to_csv(applications: list[dict]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(EXPORT_FIELDS), extrasaction="ignore")
    writer.writeheader()
    for app in applications:
        writer.writerow({key: ("" if app.get(key) is None else app.get(key, "")) for key in EXPORT_FIELDS})
    return buffer.getvalue()


def _coerce_row(row: dict) -> dict:
    cleaned = {}
    for key, value in row.items():
        if key not in EDITABLE_FIELDS:
            continue
        if key in ("salary_min", "salary_max") and isinstance(value, str):
            value = value.strip()
            if value == "":
                value = None
            else:
                try:
                    number = float(value.replace(",", "").replace("$", ""))
                except ValueError as exc:
                    raise ValidationError(f"{key} must be a number") from exc
                value = int(number) if number.is_integer() else number
        if key == "applied_date" and value == "":
            value = None
        cleaned[key] = value
    return validate_application(cleaned)


def parse_import(payload) -> list[dict]:
    """Accept {"applications": [...]}, a bare list, or {"format": "csv", "content": "..."}."""
    rows: list[dict]
    if isinstance(payload, dict) and payload.get("format") == "csv":
        content = payload.get("content")
        if not isinstance(content, str) or not content.strip():
            raise ValidationError("csv import requires a non-empty content string")
        rows = list(csv.DictReader(io.StringIO(content)))
    elif isinstance(payload, dict) and isinstance(payload.get("applications"), list):
        rows = payload["applications"]
    elif isinstance(payload, list):
        rows = payload
    else:
        raise ValidationError(
            'import payload must be {"applications": [...]}, a list, '
            'or {"format": "csv", "content": "..."}'
        )
    if not rows:
        raise ValidationError("import contains no applications")
    return rows


def import_applications(store, payload, *, skip_duplicates: bool = True) -> dict:
    rows = parse_import(payload)
    imported, skipped, errors = [], 0, []
    for index, row in enumerate(rows):
        try:
            if not isinstance(row, dict):
                raise ValidationError("each imported application must be an object")
            cleaned = _coerce_row(row)
            if skip_duplicates and store.find_duplicate(
                cleaned["company"], cleaned["role"], cleaned.get("job_url", "")
            ):
                skipped += 1
                continue
            imported.append(store.create_application(cleaned)["id"])
        except ValidationError as exc:
            errors.append({"row": index, "error": str(exc)})
    return {"imported": len(imported), "imported_ids": imported,
            "skipped_duplicates": skipped, "errors": errors}
