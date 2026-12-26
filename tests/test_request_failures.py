import json
import logging
from contextlib import closing

import pytest


@pytest.mark.parametrize("field", ["slot_id", "actor", "request_key"])
def test_duplicate_booking_fields_reject_ambiguity_without_consuming_a_key(
    client, store, slot_ids, field, caplog
):
    original = {"slot_id": slot_ids[0], "actor": "avery", "request_key": "original-key"}
    alternate = {"slot_id": slot_ids[1], "actor": "jordan", "request_key": "alternate-key"}
    raw = (
        json.dumps(original)[:-1]
        + ","
        + json.dumps(field)
        + ":"
        + json.dumps(alternate[field])
        + "}"
    )
    response = client.post("/api/reservations", data=raw, content_type="application/json")
    assert response.status_code == 400
    assert response.json == {
        "error": {"code": "invalid_json", "message": "The body must contain valid JSON."}
    }
    assert caplog.text == ""
    with closing(store.connect()) as connection:
        assert connection.execute("SELECT count(*) FROM reservations").fetchone()[0] == 0
    assert client.post("/api/reservations", json=original).status_code == 201


def test_escaped_duplicate_actor_cannot_change_cancellation(client, slot_ids):
    booked = client.post(
        "/api/reservations",
        json={"slot_id": slot_ids[0], "actor": "avery", "request_key": "booking-key"},
    ).json["reservation"]
    response = client.post(
        f"/api/reservations/{booked['id']}/cancel",
        data=r'{"actor":"jordan","\u0061ctor":"avery"}',
        content_type="application/json",
    )
    assert response.status_code == 400
    assert response.json["error"]["code"] == "invalid_json"
    assert client.get("/api/slots").json["slots"][0]["reservation"]["id"] == booked["id"]


def test_unexpected_exception_logs_safe_context_without_request_or_exception_details(
    client, store, monkeypatch, caplog, slot_ids
):
    def fail(*_args):
        raise RuntimeError("fictional-private-diagnostic")

    monkeypatch.setattr(store, "reserve", fail)
    caplog.set_level(logging.ERROR, logger="workshop_booking")
    response = client.post(
        "/api/reservations?note=fictional-private-query",
        json={"slot_id": slot_ids[0], "actor": "avery", "request_key": "fictional-private-key"},
        headers={"X-Demo-Marker": "fictional-private-header"},
    )
    assert response.status_code == 500
    records = [record for record in caplog.records if record.name == "workshop_booking"]
    assert len(records) == 1
    assert "RuntimeError" in records[0].getMessage()
    assert "endpoint=reserve" in records[0].getMessage()
    assert records[0].exc_info is None
    assert "fictional-private" not in caplog.text
    assert "fictional-private" not in response.get_data(as_text=True)


def test_database_defect_logs_safe_type_and_code_without_path_or_sql(client, store, caplog):
    with closing(store.connect()) as connection:
        connection.execute("DROP TABLE slots")
    caplog.set_level(logging.ERROR, logger="workshop_booking")
    response = client.get("/health")
    assert response.status_code == 500
    records = [record for record in caplog.records if record.name == "workshop_booking"]
    assert len(records) == 1
    assert "endpoint=health" in records[0].getMessage()
    assert "OperationalError" in records[0].getMessage()
    assert "sqlite_code=1" in records[0].getMessage()
    assert "no such table" not in caplog.text
    assert str(store.path) not in caplog.text
    assert records[0].exc_info is None
