"""REST JSON API and static web client for Job Application Tracker.

Standard library only: http.server + sqlite3. No runtime dependencies.

Author: Aryanmouli Cherupalli
"""
from __future__ import annotations

import json
import mimetypes
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__
from .exporter import import_applications, to_csv, to_json
from .models import ValidationError
from .seed import seed_demo
from .stats import compute_stats
from .store import NotFoundError, TrackerStore

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
MAX_BODY_BYTES = 2_000_000


def _int_param(query: dict, name: str, default: int) -> int:
    raw = query.get(name, [None])[0]
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValidationError(f"{name} must be an integer") from exc


def make_handler(store: TrackerStore):
    class Handler(BaseHTTPRequestHandler):
        server_version = f"JobApplicationTracker/{__version__}"

        def log_message(self, format, *args):  # keep test and console output clean
            if os.environ.get("TRACKER_DEBUG"):
                super().log_message(format, *args)

        # -- helpers ------------------------------------------------------
        def _send_json(self, status: int, payload) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_text(self, status: int, text: str, content_type: str, filename: str) -> None:
            body = text.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0:
                return {}
            if length > MAX_BODY_BYTES:
                raise ValidationError("request body is too large")
            raw = self.rfile.read(length)
            try:
                return json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValidationError("request body must be valid JSON") from exc

        def _serve_static(self, path: str) -> None:
            relative = "index.html" if path in ("/", "") else path.lstrip("/")
            target = (STATIC_DIR / relative).resolve()
            if STATIC_DIR.resolve() not in target.parents and target != STATIC_DIR.resolve():
                self._send_json(404, {"error": "not found"})
                return
            if not target.is_file():
                self._send_json(404, {"error": "not found"})
                return
            body = target.read_bytes()
            content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            self.send_response(200)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        # -- routing --------------------------------------------------------
        def _dispatch(self, method: str) -> None:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            query = parse_qs(parsed.query)
            try:
                if not path.startswith("/api"):
                    if method != "GET":
                        return self._send_json(405, {"error": "method not allowed"})
                    return self._serve_static(path)

                if path == "/api/health" and method == "GET":
                    return self._send_json(200, {"status": "ok", "version": __version__})

                if path == "/api/stats" and method == "GET":
                    apps = store.list_applications(limit=1000)["items"]
                    followups = store.list_followups(status="all")
                    return self._send_json(200, compute_stats(apps, store.all_history(), followups))

                if path == "/api/seed" and method == "POST":
                    return self._send_json(201, seed_demo(store))

                if path == "/api/export" and method == "GET":
                    fmt = query.get("format", ["json"])[0].lower()
                    apps = store.list_applications(limit=1000, sort="created_at", order="asc")["items"]
                    if fmt == "json":
                        return self._send_text(200, to_json(apps),
                                               "application/json; charset=utf-8",
                                               "applications.json")
                    if fmt == "csv":
                        return self._send_text(200, to_csv(apps),
                                               "text/csv; charset=utf-8", "applications.csv")
                    raise ValidationError("format must be json or csv")

                if path == "/api/import" and method == "POST":
                    return self._send_json(200, import_applications(store, self._read_json()))

                if path == "/api/applications":
                    if method == "GET":
                        result = store.list_applications(
                            search=query.get("search", [""])[0],
                            stage=query.get("stage", [""])[0],
                            source=query.get("source", [""])[0],
                            location=query.get("location", [""])[0],
                            sort=query.get("sort", ["updated_at"])[0],
                            order=query.get("order", ["desc"])[0],
                            limit=_int_param(query, "limit", 200),
                            offset=_int_param(query, "offset", 0),
                        )
                        return self._send_json(200, result)
                    if method == "POST":
                        return self._send_json(201, store.create_application(self._read_json()))

                match = re.fullmatch(r"/api/applications/(\d+)", path)
                if match:
                    app_id = int(match.group(1))
                    if method == "GET":
                        return self._send_json(200, store.get_application(app_id))
                    if method in ("PUT", "PATCH"):
                        return self._send_json(200, store.update_application(app_id, self._read_json()))
                    if method == "DELETE":
                        store.delete_application(app_id)
                        return self._send_json(200, {"deleted": app_id})

                match = re.fullmatch(r"/api/applications/(\d+)/stage", path)
                if match and method == "POST":
                    body = self._read_json()
                    if not isinstance(body, dict) or "stage" not in body:
                        raise ValidationError("stage is required")
                    app = store.change_stage(int(match.group(1)), body["stage"], body.get("note", ""))
                    return self._send_json(200, app)

                match = re.fullmatch(r"/api/applications/(\d+)/history", path)
                if match and method == "GET":
                    return self._send_json(200, {"items": store.stage_history(int(match.group(1)))})

                match = re.fullmatch(r"/api/applications/(\d+)/followups", path)
                if match and method == "POST":
                    followup = store.create_followup(int(match.group(1)), self._read_json())
                    return self._send_json(201, followup)

                if path == "/api/followups" and method == "GET":
                    items = store.list_followups(
                        status=query.get("status", ["all"])[0],
                        today=query.get("today", [None])[0],
                    )
                    return self._send_json(200, {"items": items, "total": len(items)})

                match = re.fullmatch(r"/api/followups/(\d+)/complete", path)
                if match and method == "POST":
                    return self._send_json(200, store.complete_followup(int(match.group(1))))

                match = re.fullmatch(r"/api/followups/(\d+)", path)
                if match and method == "DELETE":
                    store.delete_followup(int(match.group(1)))
                    return self._send_json(200, {"deleted": int(match.group(1))})

                return self._send_json(404, {"error": "not found"})
            except NotFoundError as exc:
                return self._send_json(404, {"error": str(exc)})
            except ValidationError as exc:
                return self._send_json(400, {"error": str(exc)})

        def do_GET(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

        def do_PUT(self):
            self._dispatch("PUT")

        def do_PATCH(self):
            self._dispatch("PATCH")

        def do_DELETE(self):
            self._dispatch("DELETE")

    return Handler


def create_server(host: str = "127.0.0.1", port: int = 8000, db_path: str = "tracker.db"):
    store = TrackerStore(db_path)
    return ThreadingHTTPServer((host, port), make_handler(store)), store


def main() -> None:
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    db_path = os.environ.get("TRACKER_DB", "tracker.db")
    server, _store = create_server(host, port, db_path)
    print(f"Job Application Tracker running at http://{host}:{port} (database: {db_path})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
