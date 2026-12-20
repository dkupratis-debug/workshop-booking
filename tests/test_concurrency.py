import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from threading import Barrier, Event, Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
from werkzeug.serving import WSGIRequestHandler, make_server

from workshop_booking.storage import BookingError


def test_partial_unique_index_enforces_exclusion_with_independent_database_connections(
    store, slot_ids
):
    ready = Barrier(2)

    def insert(actor):
        # Deliberately bypass BookingStore.reserve and its application-level checks.
        with closing(store.connect()) as connection:
            ready.wait(timeout=5)
            try:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute(
                    "INSERT INTO reservations VALUES (?, ?, ?, 'active', ?)",
                    (actor + "-id", slot_ids[0], actor, actor + "-key"),
                )
                connection.commit()
                return "created"
            except sqlite3.IntegrityError:
                connection.rollback()
                return "constraint_rejected"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(insert, ["avery", "jordan"]))
    assert sorted(results) == ["constraint_rejected", "created"]
    with closing(store.connect()) as connection:
        assert connection.execute("SELECT count(*) FROM reservations").fetchone()[0] == 1
        connection.execute("UPDATE reservations SET status = 'cancelled'")
        connection.execute(
            "INSERT INTO reservations VALUES ('new', ?, 'avery', 'active', 'new-key')",
            (slot_ids[0],),
        )
        assert connection.execute("SELECT count(*) FROM reservations").fetchone()[0] == 2


def test_clock_is_rechecked_after_waiting_for_the_database_write_lock(
    store, clock, slot_ids, monkeypatch
):
    connected = Event()
    original_connect = store.connect

    def notify_connect():
        connection = original_connect()
        connected.set()
        return connection

    with closing(original_connect()) as lock:
        lock.execute("BEGIN IMMEDIATE")
        monkeypatch.setattr(store, "connect", notify_connect)
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(store.reserve, slot_ids[0], "avery", "waited-key")
            assert connected.wait(timeout=5)
            clock.value = datetime.fromisoformat(slot_ids[0])
            lock.commit()
            with pytest.raises(BookingError) as failure:
                future.result(timeout=5)
            assert failure.value.code == "slot_unavailable"


class QuietHandler(WSGIRequestHandler):
    def log(self, _type, _message, *args):
        pass


@pytest.fixture
def http_server(app):
    server = make_server("127.0.0.1", 0, app, threaded=True, request_handler=QuietHandler)
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        assert not thread.is_alive()


@pytest.mark.parametrize("scenario", ["competing_actors", "identical_retry", "key_mismatch"])
def test_real_concurrent_http_requests_are_atomic(http_server, store, slot_ids, scenario):
    first = {"slot_id": slot_ids[0], "actor": "avery", "request_key": "request-1"}
    if scenario == "competing_actors":
        second = {**first, "actor": "jordan", "request_key": "request-2"}
    elif scenario == "key_mismatch":
        second = {**first, "slot_id": slot_ids[1]}
    else:
        second = dict(first)
    ready = Barrier(2)

    def send(payload):
        request = Request(
            http_server + "/api/reservations",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        ready.wait(timeout=5)
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read())

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(send, [first, second]))
    assert sorted(status for status, _ in outcomes) == (
        [200, 201] if scenario == "identical_retry" else [201, 409]
    )
    with closing(store.connect()) as connection:
        rows = connection.execute("SELECT * FROM reservations").fetchall()
    assert len(rows) == 1
    assert rows[0]["status"] == "active"
    if scenario == "identical_retry":
        assert outcomes[0][1]["reservation"] == outcomes[1][1]["reservation"]
        assert sorted(body["replayed"] for _, body in outcomes) == [False, True]
    else:
        error = next(body["error"] for status, body in outcomes if status == 409)
        assert error["code"] == (
            "slot_unavailable" if scenario == "competing_actors" else "idempotency_mismatch"
        )
