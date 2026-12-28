import json
import unittest
from datetime import datetime, timezone

from app.exporter import import_applications, to_csv, to_json
from app.models import ValidationError
from app.stats import compute_stats
from app.store import TrackerStore


def seeded_store():
    store = TrackerStore(":memory:")
    a = store.create_application(
        {"company": "A", "role": "Engineer", "stage": "saved"},
        now="2026-12-01T09:00:00+00:00")
    store.change_stage(a["id"], "applied", now="2026-12-03T09:00:00+00:00")
    store.change_stage(a["id"], "screening", now="2026-12-05T09:00:00+00:00")
    store.change_stage(a["id"], "interview", now="2026-12-09T09:00:00+00:00")
    b = store.create_application(
        {"company": "B", "role": "Developer", "stage": "applied"},
        now="2026-12-02T09:00:00+00:00")
    store.create_application(
        {"company": "C", "role": "Analyst", "stage": "saved"},
        now="2026-12-02T09:00:00+00:00")
    store.create_followup(b["id"], {"due_date": "2026-12-20"})
    return store


class StatsTests(unittest.TestCase):
    def setUp(self):
        self.store = seeded_store()
        self.stats = compute_stats(
            self.store.list_applications(limit=100)["items"],
            self.store.all_history(),
            self.store.list_followups(today="2026-12-28"),
            now=datetime(2026, 12, 11, 9, 0, tzinfo=timezone.utc),
        )

    def tearDown(self):
        self.store.close()

    def test_total_and_counts(self):
        self.assertEqual(self.stats["total"], 3)
        self.assertEqual(self.stats["counts_per_stage"]["interview"], 1)
        self.assertEqual(self.stats["counts_per_stage"]["applied"], 1)
        self.assertEqual(self.stats["counts_per_stage"]["saved"], 1)
        self.assertEqual(self.stats["counts_per_stage"]["offer"], 0)

    def test_response_and_interview_rates(self):
        # 2 applied-or-beyond (A, B); 1 responded and interviewed (A).
        self.assertEqual(self.stats["applied_total"], 2)
        self.assertEqual(self.stats["response_rate_percent"], 50.0)
        self.assertEqual(self.stats["interview_rate_percent"], 50.0)
        self.assertEqual(self.stats["offer_rate_percent"], 0.0)

    def test_avg_days_in_stage(self):
        # A spent 2 days in applied, B is still applied since Dec 2 (9 days
        # at Dec 11), so the applied average is (2 + 9) / 2 = 5.5.
        self.assertEqual(self.stats["avg_days_in_stage"]["applied"], 5.5)
        self.assertEqual(self.stats["avg_days_in_stage"]["screening"], 4.0)
        self.assertGreater(self.stats["avg_days_in_stage"]["saved"], 2.0)
        self.assertIsNone(self.stats["avg_days_in_stage"]["offer"])

    def test_followup_counts(self):
        self.assertEqual(self.stats["followups_open"], 1)
        self.assertEqual(self.stats["followups_overdue"], 1)

    def test_empty_stats(self):
        stats = compute_stats([], [], [])
        self.assertEqual(stats["total"], 0)
        self.assertEqual(stats["response_rate_percent"], 0.0)


class ExportImportTests(unittest.TestCase):
    def setUp(self):
        self.store = TrackerStore(":memory:")
        self.store.create_application({
            "company": "Acme, Inc", "role": "Backend Engineer", "location": "Remote",
            "salary_min": 90000, "salary_max": 120000, "source": "LinkedIn",
            "stage": "applied", "applied_date": "2026-12-20", "notes": "Line one",
        })

    def tearDown(self):
        self.store.close()

    def apps(self):
        return self.store.list_applications(limit=100)["items"]

    def test_json_export_round_trip_shape(self):
        payload = json.loads(to_json(self.apps()))
        self.assertEqual(payload["applications"][0]["company"], "Acme, Inc")

    def test_csv_export_has_header_and_quoted_company(self):
        text = to_csv(self.apps())
        self.assertTrue(text.startswith("id,company,role"))
        self.assertIn('"Acme, Inc"', text)

    def test_import_json_into_fresh_store(self):
        fresh = TrackerStore(":memory:")
        result = import_applications(fresh, json.loads(to_json(self.apps())))
        self.assertEqual(result["imported"], 1)
        self.assertEqual(fresh.list_applications()["items"][0]["stage"], "applied")
        fresh.close()

    def test_import_csv_into_fresh_store(self):
        fresh = TrackerStore(":memory:")
        result = import_applications(fresh, {"format": "csv", "content": to_csv(self.apps())})
        self.assertEqual(result["imported"], 1)
        imported = fresh.list_applications()["items"][0]
        self.assertEqual(imported["company"], "Acme, Inc")
        self.assertEqual(imported["salary_max"], 120000)
        fresh.close()

    def test_import_skips_duplicates(self):
        result = import_applications(self.store, json.loads(to_json(self.apps())))
        self.assertEqual(result["imported"], 0)
        self.assertEqual(result["skipped_duplicates"], 1)

    def test_import_reports_row_errors(self):
        result = import_applications(self.store, {"applications": [
            {"company": "New Co", "role": "Engineer"},
            {"role": "Missing company"},
        ]})
        self.assertEqual(result["imported"], 1)
        self.assertEqual(len(result["errors"]), 1)
        self.assertEqual(result["errors"][0]["row"], 1)

    def test_import_empty_rejected(self):
        with self.assertRaises(ValidationError):
            import_applications(self.store, {"applications": []})

    def test_import_bad_shape_rejected(self):
        with self.assertRaises(ValidationError):
            import_applications(self.store, {"nope": True})


if __name__ == "__main__":
    unittest.main()
