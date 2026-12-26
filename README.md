# Workshop Booking

[![CI](https://github.com/dkupratis-debug/workshop-booking/actions/workflows/ci.yml/badge.svg)](https://github.com/dkupratis-debug/workshop-booking/actions/workflows/ci.yml)
[![CodeQL](https://github.com/dkupratis-debug/workshop-booking/actions/workflows/codeql.yml/badge.svg)](https://github.com/dkupratis-debug/workshop-booking/actions/workflows/codeql.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

A local reservation app for one fictional model-railroad workbench. Two people request the same slot; the database accepts exactly one active reservation. Retry a successful request without creating another booking, then cancel and let the other person reserve the slot.

**Python · Flask · SQLite · TypeScript.** The interface uses fictional actors and is an engineering demonstration, not a service for real bookings. It runs locally without a cloud account, database server, payment service or external browser resources.

[Portfolio](https://dkupratis-debug.github.io/) · [Follow David on GitHub](https://github.com/dkupratis-debug) · [Architecture](docs/architecture.md) · [Security boundary](SECURITY.md)

![Workshop Booking running locally, with a Durango-inspired workbench introduction and clearly labeled fictional actors.](docs/images/workshop-desktop.png)

![Animated walkthrough of the local Workshop Booking app: Avery reserves a workbench hour, retries the same request, cancels it, retries the cancelled booking, then Avery and Jordan send competing requests for one slot.](assets/demo.gif)

Recorded from the running local app: Avery reserves a slot, retries the same request, cancels it, retries the cancelled booking, then Avery and Jordan send competing requests for one hour. The still poster below is the same walkthrough for reduced-motion viewing.

![Static reduced-motion poster of the Workshop Booking walkthrough, showing the real HTTP 201 and HTTP 409 race results after two competing requests.](assets/demo-poster.png)

## The engineering question

Two requests can both observe an available slot before either writes. A disabled button does not protect against that race. This project puts the invariant in the database and gives a client an explicit way to retry after losing a response.

| Situation | Expected result |
| --- | --- |
| Two actors reserve the same available slot concurrently | One `201 Created`, one `409 Conflict`, one active reservation |
| The same actor retries the same successful key and slot | `200 OK`, the same reservation ID, `replayed: true` |
| A successful key is reused for a different slot | `409 Conflict`; neither booking changes |
| A cancelled reservation is retried with its old key | Its original ID and cancelled status; no new booking |
| A new request arrives after cancellation | A new key can reserve the freed slot |
| The database remains busy beyond its timeout | `503`, `Retry-After: 1`; the client retains its request key |

These are application guarantees covered by tests, not production usage or performance claims. The race button displays actual HTTP responses. If a response is lost, the interface says the outcome is unknown rather than inventing a winner.

## Run locally

Requires Python 3.12 or 3.13. Node is needed only when changing the TypeScript; compiled JavaScript is included in the Python package.

**Windows PowerShell**, from a folder where you keep projects:

```powershell
git clone https://github.com/dkupratis-debug/workshop-booking.git
cd workshop-booking
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\workshop-booking.exe --database .\instance\demo.sqlite3
```

**macOS/Linux shell:**

```bash
git clone https://github.com/dkupratis-debug/workshop-booking.git
cd workshop-booking
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/workshop-booking --database ./instance/demo.sqlite3
```

Open **http://127.0.0.1:8000**. Stop the server with **Ctrl+C**. If that port is already used, add `--port 8001` and open the matching address.

The CLI binds only to the local computer and uses Flask's development server with debug/reload disabled. It is for development and demonstration, not production hosting. There is no live public booking service.

The database persists between starts. To begin a separate demonstration, stop the app and choose a new `--database` filename; keep the old file if you want to retain its history. No reset endpoint deletes bookings.

## Two-minute demonstration

1. Open the app and choose **Avery**. The schedule contains one-hour slots for the next three UTC days, displayed in Denver time or UTC.
2. Reserve an available slot. Use **Retry last booking** and compare the returned ID: a repeat request does not create another reservation.
3. Cancel that booking. Retry its old request again: the result remains cancelled. A deliberate new booking gets a new request key.
4. Pick another available slot for the competing-requests demonstration. Send Avery and Jordan's requests together and inspect the two real HTTP outcomes.
5. Refresh the page to verify the database still contains only the winning active reservation. Select the winner's fictional actor to cancel it.

Actor selection is a **simulation**, not sign-in. Anyone who can call this local API can select either actor. All data is fictional; do not enter personal or customer information.

## Design

```mermaid
flowchart LR
    UI[TypeScript interface] -->|same-origin JSON + request key| API[Flask API]
    API -->|BEGIN IMMEDIATE| DB[(SQLite file)]
    DB --> U[Unique active reservation per slot]
    DB --> K[Unique request key per actor]
    API -->|201 / 200 replay / 409 / 503| UI
```

- A partial unique index allows only one active reservation for a slot. Cancellation retains the row but removes it from that active set.
- The successful request key is stored with the reservation in the same transaction. There is no separate write that can leave a booking without its retry record.
- A retry lookup happens before current slot availability and expiry checks. Replaying an old successful request cannot accidentally become a fresh booking.
- Predefined one-hour UTC slots avoid ambiguous local timestamps. The interface formats them using `Intl.DateTimeFormat`; it does not submit a local clock string as an identifier.
- Every operation uses its own connection. SQLite serializes writers; a database constraint, not a process-local lock, enforces uniqueness.

See [architecture and tradeoffs](docs/architecture.md) and the [API contract](docs/api.md).

## Development and checks

Use Node 22 and Python 3.12/3.13. From the repository root, with the virtual environment active:

```text
python -m pip install -e ".[dev]"
npm ci --ignore-scripts --no-fund
npm run build
npm test
ruff check .
ruff format --check .
pytest
python -m build
python scripts/check_wheel.py
```

After changing `frontend/*.ts`, commit both TypeScript and the generated `src/workshop_booking/static/*.js`. CI rebuilds the files and rejects a mismatch. The application has no runtime npm dependencies. Playwright is a development dependency for the [lost-response browser regression](docs/browser-retry-test.md), which verifies a real committed booking survives a dropped reply and a UI retry without adding a second row.

The checks include separate database connections, real concurrent HTTP requests, repeated request keys, cancellation/retry sequences, input validation and installing the built wheel outside the source tree. CI is configured for Windows and Linux on both supported Python versions; the badges link to actual run results. Static analysis covers Python, JavaScript/TypeScript and workflow files.

The [dated validation record](docs/validation.md) describes the 103 Python tests, 25 frontend tests, Browser checks and their limits.

## Scope and next steps

This version has one fictional resource, two demo actors and predefined one-hour slots. It does not implement arbitrary overlapping ranges, real authentication, reminders, payments, distributed locking or throughput guarantees. Availability is seeded at startup; restart the app to add the next days as time advances. Started slots cannot receive a new booking.

A production design would first need real authentication and authorization, deployment/retention/backup decisions, abuse controls and migration planning. Moving to PostgreSQL would require separate transaction and concurrency validation, not just changing a connection string.

Use the [walkthrough and interview questions](docs/walkthrough.md) to explain the tradeoffs and reproduce the behavior. This project was developed with AI assistance; the repository documents implementation evidence rather than inventing customer adoption, time savings or individual authorship claims.

MIT licensed. Contributions use [issues and pull requests](CONTRIBUTING.md).
