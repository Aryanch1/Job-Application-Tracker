"""Dashboard statistics for Job Application Tracker.

Author: Aryanmouli Cherupalli
"""
from __future__ import annotations

from datetime import datetime, timezone

from .models import STAGES

RESPONDED_STAGES = {"screening", "interview", "offer"}
APPLIED_OR_BEYOND = {"applied", "screening", "interview", "offer", "rejected"}


def _parse_ts(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def compute_stats(applications: list[dict], history: list[dict], followups: list[dict],
                  *, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    counts = {stage: 0 for stage in STAGES}
    for app in applications:
        if app["stage"] in counts:
            counts[app["stage"]] += 1

    stages_seen: dict[int, set[str]] = {}
    for entry in history:
        stages_seen.setdefault(entry["application_id"], set()).add(entry["to_stage"])
    for app in applications:  # safety net if history is ever incomplete
        stages_seen.setdefault(app["id"], set()).add(app["stage"])

    applied = sum(1 for seen in stages_seen.values() if seen & APPLIED_OR_BEYOND)
    responded = sum(1 for seen in stages_seen.values() if seen & RESPONDED_STAGES)
    interviewed = sum(1 for seen in stages_seen.values() if "interview" in seen or "offer" in seen)
    offers = sum(1 for seen in stages_seen.values() if "offer" in seen)

    def rate(numerator: int) -> float:
        return round(100.0 * numerator / applied, 1) if applied else 0.0

    # Average days spent in each stage: completed intervals from history,
    # plus the current open interval for each application up to `now`.
    durations: dict[str, list[float]] = {stage: [] for stage in STAGES}
    by_app: dict[int, list[dict]] = {}
    for entry in history:
        by_app.setdefault(entry["application_id"], []).append(entry)
    for entries in by_app.values():
        entries.sort(key=lambda e: (e["changed_at"], e["id"]))
        for index, entry in enumerate(entries):
            start = _parse_ts(entry["changed_at"])
            end = _parse_ts(entries[index + 1]["changed_at"]) if index + 1 < len(entries) else now
            days = max(0.0, (end - start).total_seconds() / 86400.0)
            if entry["to_stage"] in durations:
                durations[entry["to_stage"]].append(days)
    avg_days = {
        stage: (round(sum(values) / len(values), 2) if values else None)
        for stage, values in durations.items()
    }

    open_followups = [f for f in followups if not f.get("completed_at")]
    return {
        "total": len(applications),
        "counts_per_stage": counts,
        "applied_total": applied,
        "responded_total": responded,
        "interviewed_total": interviewed,
        "offers_total": offers,
        "response_rate_percent": rate(responded),
        "interview_rate_percent": rate(interviewed),
        "offer_rate_percent": rate(offers),
        "avg_days_in_stage": avg_days,
        "followups_open": len(open_followups),
        "followups_overdue": sum(1 for f in open_followups if f.get("status") == "overdue"),
        "followups_due_today": sum(1 for f in open_followups if f.get("status") == "due"),
    }
