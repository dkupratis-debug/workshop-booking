"""Loopback-only browser-test fixture with a fresh disposable database.

The database inspection route exists only in this script, never in create_app
or the packaged application. It exposes fictional test rows to the test runner.

Playwright sends SIGINT on Linux so normal shutdown removes the temporary
database. Windows process termination and forced kills can leave that disposable
directory behind; no normal application database is opened by this fixture.
"""

from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from flask import jsonify
from werkzeug.serving import make_server

from workshop_booking import create_app


def main():
    with TemporaryDirectory(prefix="workshop-browser-test-") as directory:
        app = create_app(
            Path(directory) / "test.sqlite3",
            clock=lambda: datetime(2030, 1, 1, tzinfo=UTC),
        )

        @app.get("/__test__/reservations")
        def inspect_reservations():
            with closing(app.extensions["booking_store"].connect()) as connection:
                rows = connection.execute(
                    "SELECT id, slot_id, actor, status, request_key FROM reservations ORDER BY id"
                ).fetchall()
            return jsonify(reservations=[dict(row) for row in rows])

        server = make_server("127.0.0.1", 8788, app, threaded=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()


if __name__ == "__main__":
    main()
