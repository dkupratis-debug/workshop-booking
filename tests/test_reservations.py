import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

import pytest

from workshop_booking import create_app


def book(client, slot_id, actor="avery", key="booking-1"):
    return client.post(
        "/api/reservations", json={"slot_id": slot_id, "actor": actor, "request_key": key}
    )


def cancel(client, reservation, actor="avery"):
    return client.post(f"/api/reservations/{reservation['id']}/cancel", json={"actor": actor})


def test_seeded_slots_have_stable_utc_ids_and_persist_across_factory_restart(client, store, clock):
    data = client.get("/api/slots").json
    assert data["actors"] == ["avery", "jordan"]
    slots = data["slots"]
    assert len(slots) == 12
    assert slots[0]["starts_at"] == "2030-01-02T16:00:00Z"
    assert slots[-1]["ends_at"] == "2030-01-04T20:00:00Z"
    assert len({slot["id"] for slot in slots}) == 12
    for slot in slots:
        start, end = (datetime.fromisoformat(slot[key]) for key in ("starts_at", "ends_at"))
        assert end - start == timedelta(hours=1)
        assert start.hour in range(16, 20)
        assert slot["reservation"] is None
    reservation = book(client, slots[0]["id"]).json["reservation"]
    second = create_app(store.path, clock=clock, testing=True).test_client()
    restored = second.get("/api/slots").json["slots"]
    assert [slot["id"] for slot in restored] == [slot["id"] for slot in slots]
    assert restored[0]["reservation"] == {
        key: reservation[key] for key in ("id", "actor", "status")
    }
    clock.value += timedelta(days=1)
    third = create_app(store.path, clock=clock, testing=True).test_client()
    assert len(third.get("/api/slots").json["slots"]) == 16


def test_identical_retry_returns_one_record_with_current_status(client, store, slot_ids):
    original = book(client, slot_ids[0])
    retry = book(client, slot_ids[0])
    assert original.status_code == 201
    assert original.json["replayed"] is False
    assert retry.status_code == 200
    assert retry.json == {"reservation": original.json["reservation"], "replayed": True}
    with closing(store.connect()) as connection:
        assert connection.execute("SELECT count(*) FROM reservations").fetchone()[0] == 1


def test_cancelled_retry_never_recreates_booking_or_disturbs_new_holder(client, slot_ids):
    original = book(client, slot_ids[0]).json["reservation"]
    assert cancel(client, original).status_code == 200
    assert client.get("/api/slots").json["slots"][0]["reservation"] is None
    new = book(client, slot_ids[0], "jordan", "new-key")
    assert new.status_code == 201
    replay = book(client, slot_ids[0])
    assert replay.status_code == 200
    assert replay.json["reservation"] == {**original, "status": "cancelled"}
    assert replay.json["replayed"] is True
    current = client.get("/api/slots").json["slots"][0]["reservation"]
    assert current["id"] == new.json["reservation"]["id"]


def test_failed_conflict_does_not_consume_key_and_keys_are_actor_scoped(client, slot_ids):
    first = book(client, slot_ids[0], key="same-key").json["reservation"]
    failed = book(client, slot_ids[0], "jordan", "same-key")
    assert failed.status_code == 409
    assert failed.json["error"]["code"] == "slot_unavailable"
    cancel(client, first)
    retried = book(client, slot_ids[0], "jordan", "same-key")
    assert retried.status_code == 201
    assert retried.json["replayed"] is False
    assert book(client, slot_ids[1], key="another-key").status_code == 201


def test_successful_key_cannot_move_slots_even_after_cancellation(client, slot_ids):
    original = book(client, slot_ids[0]).json["reservation"]
    for cancelled in (False, True):
        if cancelled:
            cancel(client, original)
        conflict = book(client, slot_ids[1])
        assert conflict.status_code == 409
        assert conflict.json["error"]["code"] == "idempotency_mismatch"
    assert client.get("/api/slots").json["slots"][1]["reservation"] is None


def test_cancel_checks_actor_and_repeat_is_read_only(client, store, slot_ids):
    original = book(client, slot_ids[0]).json["reservation"]
    with closing(store.connect()) as connection:
        connection.executescript("""
            CREATE TABLE cancellation_updates (id TEXT);
            CREATE TRIGGER record_cancel AFTER UPDATE OF status ON reservations
            BEGIN INSERT INTO cancellation_updates VALUES (NEW.id); END;
        """)
    assert cancel(client, original, "jordan").status_code == 403
    first = cancel(client, original)
    assert first.status_code == 200
    assert first.json["reservation"]["status"] == "cancelled"
    assert cancel(client, original).json == first.json
    assert cancel(client, original, "jordan").status_code == 403
    with closing(store.connect()) as connection:
        assert connection.execute("SELECT count(*) FROM cancellation_updates").fetchone()[0] == 1


def test_started_slots_disappear_and_reject_new_bookings_but_replay_survives(
    client, clock, slot_ids
):
    original = book(client, slot_ids[0]).json["reservation"]
    clock.value = datetime.fromisoformat(slot_ids[0])
    assert slot_ids[0] not in [slot["id"] for slot in client.get("/api/slots").json["slots"]]
    assert book(client, slot_ids[0], "jordan", "late-key").status_code == 409
    assert book(client, slot_ids[0]).json == {"reservation": original, "replayed": True}
    cancel(client, original)
    replay = book(client, slot_ids[0])
    assert replay.status_code == 200
    assert replay.json["reservation"]["status"] == "cancelled"
    clock.value += timedelta(days=7)
    assert client.get("/api/slots").json["slots"] == []


def test_missing_resources_have_json_404(client):
    assert book(client, "missing-slot").status_code == 404
    assert (
        client.post("/api/reservations/missing/cancel", json={"actor": "avery"}).status_code == 404
    )


def test_aborted_insert_rolls_back_key_and_returns_no_database_internals(client, store, slot_ids):
    with closing(store.connect()) as connection:
        connection.execute("""CREATE TRIGGER reject_insert BEFORE INSERT ON reservations
                            BEGIN SELECT RAISE(ABORT, 'private-database-diagnostic'); END""")
    failed = book(client, slot_ids[0])
    assert failed.status_code == 500
    assert failed.json["error"]["code"] == "database_error"
    assert "private-database-diagnostic" not in failed.get_data(as_text=True)
    with closing(store.connect()) as connection:
        assert connection.execute("SELECT count(*) FROM reservations").fetchone()[0] == 0
        connection.execute("DROP TRIGGER reject_insert")
    assert book(client, slot_ids[0]).status_code == 201


def test_aborted_cancellation_retains_original_status(client, store, slot_ids):
    original = book(client, slot_ids[0]).json["reservation"]
    with closing(store.connect()) as connection:
        connection.execute("""CREATE TRIGGER reject_cancel BEFORE UPDATE ON reservations
                            BEGIN SELECT RAISE(ABORT, 'private-update-diagnostic'); END""")
    failed = cancel(client, original)
    assert failed.status_code == 500
    assert book(client, slot_ids[0]).json["reservation"]["status"] == "active"


@pytest.mark.parametrize(
    "mutation", ["bad_status", "bad_actor", "bad_key", "missing_slot", "duplicate_key"]
)
def test_storage_constraints_cannot_be_bypassed(store, slot_ids, mutation):
    first, _ = store.reserve(slot_ids[0], "avery", "first-key")
    values = ["independent-id", slot_ids[1], "jordan", "active", "second-key"]
    if mutation == "bad_status":
        values[3] = "unknown"
    elif mutation == "bad_actor":
        values[2] = "unknown"
    elif mutation == "bad_key":
        values[4] = "invalid key"
    elif mutation == "missing_slot":
        values[1] = "nonexistent"
    else:
        values[2], values[4] = first["actor"], "first-key"
    with closing(store.connect()) as connection:
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert connection.execute("PRAGMA busy_timeout").fetchone()[0] == 1000
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO reservations VALUES (?, ?, ?, ?, ?)", values)
