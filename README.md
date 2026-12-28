# Job Application Tracker

A complete job search pipeline tracker: applications, stages, follow up
reminders, response statistics, and CSV / JSON import and export, with a
clean web dashboard on top of a REST JSON API.

Built with **Python standard library only**. Zero runtime dependencies, so it
runs anywhere Python 3.10 or newer runs, with nothing to install.

**Author:** Aryanmouli Cherupalli
**License:** MIT, Copyright (c) 2026 Aryanmouli Cherupalli

## Features

- **Applications CRUD** with company, role, location, salary range, source,
  job URL, contact, applied date and notes, all validated server side
  (required fields, salary range order, real calendar dates, http/https URLs,
  unknown fields rejected).
- **Stage pipeline**: `saved`, `applied`, `screening`, `interview`, `offer`,
  `rejected`, `withdrawn`, with a full **stage history** recorded for every
  move, including an optional note.
- **Follow up reminders** per application, bucketed as overdue, due today,
  upcoming, open or completed, with one click completion.
- **Search, filter and sort** across company, role, location, source, notes
  and contact, with stage / source / location filters, eight sort fields and
  pagination.
- **Stats dashboard**: total applications, counts per stage, response rate,
  interview rate, offer rate, average days spent in each stage, and open /
  overdue / due today follow up counts. Rates are computed from stage
  history, so an application that reached interview and was later rejected
  still counts correctly.
- **CSV and JSON export and import**, with duplicate skipping (same job URL,
  or same company and role) and per row error reporting on import.
- **Demo seed data**, clearly labelled with `[Demo]` in every company name
  and `DEMO DATA` in every note. Seeding is idempotent.
- **Web client**: dashboard stat cards, pipeline chips, search and filters,
  add application form, inline stage mover, follow up panel, import box and
  export buttons. No build step, plain HTML, CSS and JavaScript.

## How to run

```bash
python3 run.py
```

Then open <http://127.0.0.1:8000> and click **Load demo data** to explore,
or add your first real application.

Configuration through environment variables:

```bash
PORT=9000 TRACKER_DB=/path/to/my-jobs.db python3 run.py
```

`HOST` defaults to `127.0.0.1`, `PORT` to `8000`, and `TRACKER_DB` to
`tracker.db` in the current folder. Your data stays in that one SQLite file.

## Architecture

```
run.py                  entry point
app/
  models.py             stage constants, validation, date and salary rules
  store.py              SQLite persistence (applications, stage_history, followups)
  stats.py              dashboard statistics from applications + history
  exporter.py           CSV / JSON export and import with duplicate handling
  seed.py               clearly labelled demo data
  server.py             REST JSON API (http.server) + static file serving
static/
  index.html            dashboard shell
  styles.css            premium card based styling, responsive
  app.js                fetch based client, no framework, no build step
tests/
  test_store.py         validation, CRUD, search/filter/sort, follow ups, seed
  test_stats_export.py  statistics math, export/import round trips
  test_api.py           live HTTP integration tests on an ephemeral port
```

Design choices worth noting:

- One SQLite connection guarded by a lock, served by a threading HTTP
  server. Simple, safe for a personal tracker, and easy to reason about.
- Foreign keys with `ON DELETE CASCADE`, so deleting an application removes
  its history and follow ups in the same operation.
- Validation lives in one place (`app/models.py`) and is shared by the API,
  the importer and the tests, so every write path enforces the same rules.
- Static file serving resolves paths and refuses anything outside `static/`.

## API

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Service status and version |
| GET | `/api/applications?search=&stage=&source=&location=&sort=&order=&limit=&offset=` | List, search, filter, sort |
| POST | `/api/applications` | Create an application |
| GET | `/api/applications/{id}` | Fetch one application |
| PUT or PATCH | `/api/applications/{id}` | Update fields (stage changes record history) |
| DELETE | `/api/applications/{id}` | Delete with history and follow ups |
| POST | `/api/applications/{id}/stage` | Move stage, body `{"stage": "...", "note": "..."}` |
| GET | `/api/applications/{id}/history` | Stage history |
| POST | `/api/applications/{id}/followups` | Add a follow up, body `{"due_date": "YYYY-MM-DD", "note": "..."}` |
| GET | `/api/followups?status=all\|open\|overdue\|due\|upcoming\|completed&today=YYYY-MM-DD` | Follow up reminders |
| POST | `/api/followups/{id}/complete` | Mark a follow up done |
| DELETE | `/api/followups/{id}` | Delete a follow up |
| GET | `/api/stats` | Dashboard statistics |
| GET | `/api/export?format=json\|csv` | Download all applications |
| POST | `/api/import` | Import `{"applications": [...]}`, a bare list, or `{"format": "csv", "content": "..."}` |
| POST | `/api/seed` | Load the labelled demo data once |

Example:

```bash
curl -X POST http://127.0.0.1:8000/api/applications \
  -H 'Content-Type: application/json' \
  -d '{"company":"Acme","role":"Backend Engineer","location":"Remote",
       "salary_min":95000,"salary_max":125000,"source":"LinkedIn",
       "stage":"applied","applied_date":"2026-12-28"}'

curl http://127.0.0.1:8000/api/stats
```

Errors are JSON with a plain message, for example
`{"error": "salary_min must not be greater than salary_max"}` with HTTP 400,
and `{"error": "application 99 not found"}` with HTTP 404.

## Tests

63 tests, standard library `unittest`, no test dependencies:

```bash
python3 -m unittest discover -s tests
```

Real output from the verification run:

```
...............................................................
----------------------------------------------------------------------
Ran 63 tests in 1.020s

OK
```

Coverage includes validation rules, CRUD, cascade deletes, search / filter /
sort / pagination, follow up status buckets against a fixed date, statistics
math against a hand built history (response rate, interview rate, average
days in stage), CSV and JSON round trips, duplicate skipping, per row import
errors, and live HTTP tests for every route family including path traversal
protection on static files.

A live smoke test with `curl` against a running server verified health,
seeding (6 demo rows), creation, a stage move, follow up creation and the
due list, stats (`response_rate_percent: 66.7` on the seeded plus one real
application), search, CSV export, the dashboard returning HTTP 200, and a
validation failure returning HTTP 400.

## License

MIT License. Copyright (c) 2026 Aryanmouli Cherupalli. See [LICENSE](LICENSE).
