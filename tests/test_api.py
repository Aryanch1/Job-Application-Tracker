import json
import threading
import unittest
import urllib.error
import urllib.request

from app.server import create_server


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server, cls.store = create_server("127.0.0.1", 0, ":memory:")
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.store.close()

    def request(self, method, path, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", data=data, method=method,
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                body = response.read().decode()
                try:
                    return response.status, json.loads(body)
                except json.JSONDecodeError:
                    return response.status, body
        except urllib.error.HTTPError as error:
            body = error.read().decode()
            try:
                return error.code, json.loads(body)
            except json.JSONDecodeError:
                return error.code, body

    def create(self, company="ApiCo"):
        status, app = self.request("POST", "/api/applications",
                                   {"company": company, "role": "Engineer", "stage": "applied"})
        self.assertEqual(status, 201)
        return app

    def test_health(self):
        status, body = self.request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "ok")

    def test_create_get_update_delete_flow(self):
        app = self.create("FlowCo")
        status, fetched = self.request("GET", f"/api/applications/{app['id']}")
        self.assertEqual((status, fetched["company"]), (200, "FlowCo"))
        status, updated = self.request("PATCH", f"/api/applications/{app['id']}",
                                       {"location": "Remote"})
        self.assertEqual(updated["location"], "Remote")
        status, _ = self.request("DELETE", f"/api/applications/{app['id']}")
        self.assertEqual(status, 200)
        status, _ = self.request("GET", f"/api/applications/{app['id']}")
        self.assertEqual(status, 404)

    def test_create_validation_error_is_400(self):
        status, body = self.request("POST", "/api/applications", {"role": "Engineer"})
        self.assertEqual(status, 400)
        self.assertIn("company", body["error"])

    def test_list_search_and_filter(self):
        self.create("SearchableCo")
        status, body = self.request("GET", "/api/applications?search=searchable&stage=applied")
        self.assertEqual(status, 200)
        self.assertEqual(body["total"], 1)

    def test_stage_change_and_history(self):
        app = self.create("StageCo")
        status, moved = self.request("POST", f"/api/applications/{app['id']}/stage",
                                     {"stage": "interview", "note": "Onsite booked"})
        self.assertEqual((status, moved["stage"]), (200, "interview"))
        status, history = self.request("GET", f"/api/applications/{app['id']}/history")
        self.assertEqual([h["to_stage"] for h in history["items"]], ["applied", "interview"])

    def test_followup_flow(self):
        app = self.create("FollowCo")
        status, followup = self.request(
            "POST", f"/api/applications/{app['id']}/followups",
            {"due_date": "2020-01-01", "note": "Long overdue"})
        self.assertEqual(status, 201)
        status, listing = self.request("GET", "/api/followups?status=overdue&today=2026-12-28")
        self.assertTrue(any(f["id"] == followup["id"] for f in listing["items"]))
        status, done = self.request("POST", f"/api/followups/{followup['id']}/complete")
        self.assertIsNotNone(done["completed_at"])

    def test_stats_endpoint(self):
        self.create("StatsCo")
        status, stats = self.request("GET", "/api/stats")
        self.assertEqual(status, 200)
        self.assertIn("counts_per_stage", stats)
        self.assertIn("response_rate_percent", stats)

    def test_export_json_and_csv(self):
        self.create("ExportCo")
        status, body = self.request("GET", "/api/export?format=json")
        self.assertEqual(status, 200)
        self.assertTrue(any(a["company"] == "ExportCo" for a in body["applications"]))
        status, body = self.request("GET", "/api/export?format=csv")
        self.assertEqual(status, 200)
        self.assertIn("ExportCo", body)

    def test_export_bad_format_is_400(self):
        status, _ = self.request("GET", "/api/export?format=xml")
        self.assertEqual(status, 400)

    def test_import_endpoint(self):
        status, result = self.request("POST", "/api/import", {"applications": [
            {"company": "ImportedCo", "role": "Developer"}]})
        self.assertEqual((status, result["imported"]), (200, 1))

    def test_seed_endpoint(self):
        status, result = self.request("POST", "/api/seed")
        self.assertEqual(status, 201)
        self.assertIn("created", result)

    def test_unknown_route_is_404(self):
        status, _ = self.request("GET", "/api/nope")
        self.assertEqual(status, 404)

    def test_static_index_served(self):
        status, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("Job Application Tracker", body)

    def test_static_path_traversal_blocked(self):
        status, _ = self.request("GET", "/../app/server.py")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
