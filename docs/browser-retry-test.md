# A booking commits, but the response is lost

`browser-tests/lost-response.spec.mjs` connects the real page to the real Flask API
and a fresh SQLite database. Playwright forwards the first reservation request to
the API, waits for HTTP 201, then drops its response before the page receives it.
The database inspection confirms that the reservation already exists.

The test switches the visible actor to Jordan and clicks the page's retry button.
It verifies the original Avery request (actor, slot and key), HTTP 200 with
`replayed: true`, the original reservation ID and exactly one unchanged database
row. This checks the real UI event wiring as well as the API's replay contract.

The fixture binds only to `127.0.0.1:8788`, uses a fixed clock and creates a
temporary database. Its read-only `/__test__/reservations` route exists only in
`scripts/browser_test_server.py`; it is absent from the packaged application's
`create_app`. The test refuses to reuse an already-running server. It never opens
the normal `instance/workshop.sqlite3` database.

## Run from the repository root

With the project's Python virtual environment activated, Python 3.12+ and Node 22+:

```text
python -m pip install -e ".[dev]"
npm ci --ignore-scripts --no-fund
npm run build
npx playwright install chromium
npm run test:browser
```

On Linux, Playwright may also need its system dependencies:
`npx playwright install --with-deps chromium`. CI has a separate **Browser retry
recovery** job on Ubuntu. Failed runs retain a trace and screenshot for three
days. This one Chromium test does not establish Firefox/Safari coverage or
production authentication, network reliability or throughput.
