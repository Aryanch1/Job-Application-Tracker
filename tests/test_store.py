import unittest

from app.models import ValidationError, validate_application
from app.seed import seed_demo
from app.store import NotFoundError, TrackerStore


def make_store():
    return TrackerStore(":memory:")


def sample(**overrides):
    data = {"company": "Acme", "role": "Backend Engineer", "location": "Remote",
            "salary_min": 90000, "salary_max": 120000, "source": "LinkedIn",
            "job_url": "https://example.com/jobs/1", "notes": "Good fit"}
    data.update(overrides)
    return data


class ValidationTests(unittest.TestCase):
    def test_company_required(self):
        with self.assertRaises(ValidationError):
            validate_application({"role": "Engineer"})

    def test_role_required(self):
        with self.assertRaises(ValidationError):
            validate_application({"company": "Acme"})

    def test_blank_company_rejected(self):
        with self.assertRaises(ValidationError):
            validate_application(sample(company="   "))

    def test_unknown_field_rejected(self):
        with self.assertRaises(ValidationError):
            validate_application(sample(surprise=True))

    def test_invalid_stage_rejected(self):
        with self.assertRaises(ValidationError):
            validate_application(sample(stage="hired"))

    def test_stage_case_normalized(self):
        self.assertEqual(validate_application(sample(stage="Interview"))["stage"], "interview")

    def test_salary_range_checked(self):
        with self.assertRaises(ValidationError):
            validate_application(sample(salary_min=130000))

    def test_negative_salary_rejected(self):
        with self.assertRaises(ValidationError):
            validate_application(sample(salary_min=-1))

    def test_non_numeric_salary_rejected(self):
        with self.assertRaises(ValidationError):
            validate_application(sample(salary_max="lots"))

    def test_bad_job_url_rejected(self):
        with self.assertRaises(ValidationError):
            validate_application(sample(job_url="notaurl"))

    def test_bad_applied_date_rejected(self):
        with self.assertRaises(ValidationError):
            validate_application(sample(applied_date="2026-02-30"))

    def test_defaults_applied(self):
        cleaned = validate_application({"company": "A", "role": "B"})
        self.assertEqual(cleaned["stage"], "saved")
        self.assertIsNone(cleaned["salary_min"])
        self.assertEqual(cleaned["location"], "")


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.store = make_store()

    def tearDown(self):
        self.store.close()

    def test_create_and_get(self):
        app = self.store.create_application(sample())
        self.assertEqual(app["company"], "Acme")
        self.assertEqual(self.store.get_application(app["id"])["role"], "Backend Engineer")

    def test_create_records_initial_history(self):
        app = self.store.create_application(sample(stage="applied"))
        history = self.store.stage_history(app["id"])
        self.assertEqual(len(history), 1)
        self.assertIsNone(history[0]["from_stage"])
        self.assertEqual(history[0]["to_stage"], "applied")

    def test_get_missing_raises(self):
        with self.assertRaises(NotFoundError):
            self.store.get_application(999)

    def test_update_fields(self):
        app = self.store.create_application(sample())
        updated = self.store.update_application(app["id"], {"location": "New York, NY"})
        self.assertEqual(updated["location"], "New York, NY")
        self.assertEqual(updated["company"], "Acme")

    def test_update_empty_rejected(self):
        app = self.store.create_application(sample())
        with self.assertRaises(ValidationError):
            self.store.update_application(app["id"], {})

    def test_update_salary_cross_field_checked(self):
        app = self.store.create_application(sample())
        with self.assertRaises(ValidationError):
            self.store.update_application(app["id"], {"salary_min": 999999})

    def test_update_stage_records_history(self):
        app = self.store.create_application(sample())
        self.store.update_application(app["id"], {"stage": "applied"})
        history = self.store.stage_history(app["id"])
        self.assertEqual([h["to_stage"] for h in history], ["saved", "applied"])

    def test_change_stage_with_note(self):
        app = self.store.create_application(sample())
        moved = self.store.change_stage(app["id"], "screening", "Recruiter replied")
        self.assertEqual(moved["stage"], "screening")
        self.assertEqual(self.store.stage_history(app["id"])[-1]["note"], "Recruiter replied")

    def test_change_stage_invalid(self):
        app = self.store.create_application(sample())
        with self.assertRaises(ValidationError):
            self.store.change_stage(app["id"], "chief executive")

    def test_delete_application(self):
        app = self.store.create_application(sample())
        self.store.delete_application(app["id"])
        with self.assertRaises(NotFoundError):
            self.store.get_application(app["id"])

    def test_delete_cascades_history_and_followups(self):
        app = self.store.create_application(sample())
        self.store.create_followup(app["id"], {"due_date": "2026-12-30"})
        self.store.delete_application(app["id"])
        self.assertEqual(self.store.list_followups(), [])
        self.assertEqual(self.store.all_history(), [])

    def test_search_matches_company_and_notes(self):
        self.store.create_application(sample())
        self.store.create_application(sample(company="Beta", role="Designer", notes="Portfolio heavy"))
        self.assertEqual(self.store.list_applications(search="acme")["total"], 1)
        self.assertEqual(self.store.list_applications(search="portfolio")["total"], 1)
        self.assertEqual(self.store.list_applications(search="nothing")["total"], 0)

    def test_filter_by_stage_and_source(self):
        self.store.create_application(sample(stage="applied"))
        self.store.create_application(sample(company="Beta", stage="saved", source="Indeed"))
        self.assertEqual(self.store.list_applications(stage="applied")["total"], 1)
        self.assertEqual(self.store.list_applications(source="indeed")["total"], 1)

    def test_filter_invalid_stage_rejected(self):
        with self.assertRaises(ValidationError):
            self.store.list_applications(stage="hired")

    def test_sort_by_company_and_salary(self):
        self.store.create_application(sample(company="Zeta", salary_max=100000))
        self.store.create_application(sample(company="Alpha", salary_max=200000))
        by_company = self.store.list_applications(sort="company", order="asc")["items"]
        self.assertEqual([a["company"] for a in by_company], ["Alpha", "Zeta"])
        by_salary = self.store.list_applications(sort="salary_max", order="desc")["items"]
        self.assertEqual(by_salary[0]["company"], "Alpha")

    def test_sort_invalid_rejected(self):
        with self.assertRaises(ValidationError):
            self.store.list_applications(sort="random")

    def test_pagination(self):
        for index in range(5):
            self.store.create_application(sample(company=f"Co{index}"))
        page = self.store.list_applications(limit=2, offset=2)
        self.assertEqual(page["total"], 5)
        self.assertEqual(len(page["items"]), 2)


class FollowupTests(unittest.TestCase):
    def setUp(self):
        self.store = make_store()
        self.app = self.store.create_application(sample(stage="applied"))

    def tearDown(self):
        self.store.close()

    def test_create_followup(self):
        followup = self.store.create_followup(
            self.app["id"], {"due_date": "2026-12-30", "note": "Check in"})
        self.assertEqual(followup["company"], "Acme")
        self.assertIsNone(followup["completed_at"])

    def test_followup_requires_due_date(self):
        with self.assertRaises(ValidationError):
            self.store.create_followup(self.app["id"], {"note": "soon"})

    def test_followup_bad_date_rejected(self):
        with self.assertRaises(ValidationError):
            self.store.create_followup(self.app["id"], {"due_date": "next week"})

    def test_followup_status_buckets(self):
        self.store.create_followup(self.app["id"], {"due_date": "2026-12-27"})
        self.store.create_followup(self.app["id"], {"due_date": "2026-12-28"})
        self.store.create_followup(self.app["id"], {"due_date": "2027-01-05"})
        today = "2026-12-28"
        self.assertEqual(len(self.store.list_followups(status="overdue", today=today)), 1)
        self.assertEqual(len(self.store.list_followups(status="due", today=today)), 1)
        self.assertEqual(len(self.store.list_followups(status="upcoming", today=today)), 1)
        self.assertEqual(len(self.store.list_followups(status="open", today=today)), 3)

    def test_complete_followup(self):
        followup = self.store.create_followup(self.app["id"], {"due_date": "2026-12-28"})
        done = self.store.complete_followup(followup["id"])
        self.assertIsNotNone(done["completed_at"])
        self.assertEqual(len(self.store.list_followups(status="completed")), 1)
        self.assertEqual(len(self.store.list_followups(status="open")), 0)

    def test_delete_followup(self):
        followup = self.store.create_followup(self.app["id"], {"due_date": "2026-12-28"})
        self.store.delete_followup(followup["id"])
        self.assertEqual(self.store.list_followups(), [])


class SeedTests(unittest.TestCase):
    def test_seed_is_labelled_and_idempotent(self):
        store = make_store()
        first = seed_demo(store)
        second = seed_demo(store)
        self.assertEqual(first["created"], 6)
        self.assertEqual(second["created"], 0)
        items = store.list_applications(limit=100)["items"]
        self.assertTrue(all(a["company"].startswith("[Demo]") for a in items))
        self.assertTrue(all("DEMO" in a["notes"] for a in items))
        store.close()


if __name__ == "__main__":
    unittest.main()
