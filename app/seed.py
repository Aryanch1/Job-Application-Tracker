"""Clearly labelled demo seed data for Job Application Tracker.

Author: Aryanmouli Cherupalli
"""
from __future__ import annotations

from datetime import date, timedelta

DEMO_APPLICATIONS = [
    {"company": "[Demo] Northwind Labs", "role": "Backend Engineer", "location": "Remote (US)",
     "salary_min": 95000, "salary_max": 125000, "source": "LinkedIn", "stage": "interview",
     "notes": "DEMO DATA. Second round scheduled with the platform team."},
    {"company": "[Demo] BrightCart", "role": "Full Stack Developer", "location": "New York, NY",
     "salary_min": 90000, "salary_max": 120000, "source": "Company site", "stage": "screening",
     "notes": "DEMO DATA. Recruiter screen booked."},
    {"company": "[Demo] Cloudhaven", "role": "Software Engineer", "location": "Austin, TX",
     "salary_min": 100000, "salary_max": 135000, "source": "Referral", "stage": "applied",
     "notes": "DEMO DATA. Referred by a former teammate."},
    {"company": "[Demo] MedBridge Health", "role": "AI Engineer", "location": "Remote (US)",
     "salary_min": 110000, "salary_max": 145000, "source": "Wellfound", "stage": "saved",
     "notes": "DEMO DATA. Tailor resume toward RAG experience before applying."},
    {"company": "[Demo] Finch Financial", "role": "Software Developer", "location": "Chicago, IL",
     "salary_min": 85000, "salary_max": 110000, "source": "Indeed", "stage": "rejected",
     "notes": "DEMO DATA. Closed after first interview, ask for feedback."},
    {"company": "[Demo] OrbitWorks", "role": "Backend Developer", "location": "Seattle, WA",
     "salary_min": 105000, "salary_max": 140000, "source": "Company site", "stage": "offer",
     "notes": "DEMO DATA. Verbal offer received, written offer pending."},
]


def seed_demo(store, *, today: date | None = None) -> dict:
    """Insert demo applications once. Existing demo rows are skipped."""
    today = today or date.today()
    created = []
    for index, demo in enumerate(DEMO_APPLICATIONS):
        if store.find_duplicate(demo["company"], demo["role"]):
            continue
        payload = dict(demo)
        payload["applied_date"] = (
            None if demo["stage"] == "saved" else (today - timedelta(days=3 + index * 2)).isoformat()
        )
        app = store.create_application(payload)
        created.append(app["id"])
        if demo["stage"] in ("applied", "screening", "interview"):
            store.create_followup(app["id"], {
                "due_date": (today + timedelta(days=index)).isoformat(),
                "note": "DEMO follow-up: send a polite check-in message.",
            })
    return {"created": len(created), "created_ids": created,
            "message": "Demo data is labelled with [Demo] in the company name."}
