import json
from contextlib import closing

import pytest


def valid(slot_ids):
    return {"slot_id": slot_ids[0], "actor": "avery", "request_key": "valid-key"}


@pytest.mark.parametrize("body", [None, [], [1], True, False, 0, 1.5, "text", {}])
def test_body_must_be_a_complete_object(client, body):
    response = client.post(
        "/api/reservations", data=json.dumps(body), content_type="application/json"
    )
    assert response.status_code == 400
    assert set(response.json) == {"error"}


@pytest.mark.parametrize(
    "field,value",
    [
        ("actor", "unknown"),
        ("actor", "Avery"),
        ("actor", None),
        ("actor", []),
        ("actor", {}),
        ("actor", True),
        ("slot_id", None),
        ("slot_id", []),
        ("slot_id", {}),
        ("slot_id", True),
        ("slot_id", ""),
        ("slot_id", "x" * 65),
        ("slot_id", "bad\x00id"),
        ("slot_id", "bad id"),
        ("request_key", None),
        ("request_key", []),
        ("request_key", {}),
        ("request_key", False),
        ("request_key", 123),
        ("request_key", ""),
        ("request_key", "x" * 65),
        ("request_key", "spaces forbidden"),
        ("request_key", "unicode-\N{SNOWMAN}"),
        ("request_key", "bad\nkey"),
        ("request_key", "bad\x00key"),
    ],
)
def test_invalid_values_are_rejected_without_booking(client, store, slot_ids, field, value):
    body = {**valid(slot_ids), field: value}
    assert client.post("/api/reservations", json=body).status_code == 400
    with closing(store.connect()) as connection:
        assert connection.execute("SELECT count(*) FROM reservations").fetchone()[0] == 0


@pytest.mark.parametrize("operation", ["reserve", "cancel"])
def test_unknown_and_missing_fields_are_rejected(client, slot_ids, operation):
    path = "/api/reservations" if operation == "reserve" else "/api/reservations/missing/cancel"
    body = valid(slot_ids) if operation == "reserve" else {"actor": "avery"}
    assert client.post(path, json={**body, "unexpected": "value"}).status_code == 400
    assert (
        client.post(
            path, json={key: value for key, value in body.items() if key != "actor"}
        ).status_code
        == 400
    )


@pytest.mark.parametrize("raw", ["", " ", "{", '{"actor":}', '{"actor":"avery"} trailing'])
def test_malformed_json_returns_json_400(client, raw):
    response = client.post("/api/reservations", data=raw, content_type="application/json")
    assert response.status_code == 400
    assert response.json["error"]["code"] == "invalid_json"


def test_deeply_nested_json_within_size_limit_returns_400(client):
    body = "[" * 2047 + "0" + "]" * 2047
    assert len(body) < 4096
    response = client.post("/api/reservations", data=body, content_type="application/json")
    assert response.status_code == 400
    assert set(response.json) == {"error"}


@pytest.mark.parametrize("content_type", [None, "text/plain", "application/x-www-form-urlencoded"])
def test_non_json_media_types_are_rejected(client, slot_ids, content_type):
    response = client.post(
        "/api/reservations", data=json.dumps(valid(slot_ids)), content_type=content_type
    )
    assert response.status_code == 415


def test_maximum_key_length_and_json_media_type_are_accepted(client, slot_ids):
    body = {**valid(slot_ids), "request_key": "a_1-" * 16}
    response = client.post(
        "/api/reservations", data=json.dumps(body), content_type="application/vnd.demo+json"
    )
    assert response.status_code == 201
    assert client.post("/api/reservations", json={**body, "slot_id": "x" * 64}).status_code == 409
    assert (
        client.post(
            "/api/reservations", json={**body, "request_key": "unused", "slot_id": "x" * 64}
        ).status_code
        == 404
    )


@pytest.mark.parametrize("size,status", [(4096, 201), (4097, 413)])
def test_exact_request_size_boundary(client, slot_ids, size, status):
    encoded = json.dumps(valid(slot_ids)).encode()
    response = client.post(
        "/api/reservations",
        data=encoded + b" " * (size - len(encoded)),
        content_type="application/json",
    )
    assert response.status_code == status
    if status == 413:
        assert response.json["error"]["code"] == "request_too_large"


@pytest.mark.parametrize("kind,status", [("exact", 201), ("overflow", 413), ("malformed", 413)])
def test_streamed_body_without_content_length_is_still_bounded(client, slot_ids, kind, status):
    import io

    encoded = json.dumps(valid(slot_ids)).encode()
    if kind == "exact":
        encoded += b" " * (4096 - len(encoded))
    elif kind == "overflow":
        encoded += b" " * 100_000
    else:
        encoded = b"{" * 100_000

    class BoundedInput(io.BytesIO):
        def __init__(self, value):
            super().__init__(value)
            self.bytes_read = 0

        def read(self, size=-1):
            assert 0 <= size <= 4097
            data = super().read(size)
            self.bytes_read += len(data)
            return data

        def readinto(self, buffer):
            assert len(buffer) <= 4096
            count = super().readinto(buffer)
            self.bytes_read += count
            return count

    stream = BoundedInput(encoded)
    response = client.open(
        "/api/reservations",
        method="POST",
        environ_overrides={
            "wsgi.input": stream,
            "wsgi.input_terminated": True,
            "CONTENT_LENGTH": "",
            "HTTP_TRANSFER_ENCODING": "chunked",
            "CONTENT_TYPE": "application/json",
        },
    )
    assert response.status_code == status
    assert stream.bytes_read <= 4097
    if status == 413:
        assert response.json["error"]["code"] == "request_too_large"


def test_busy_database_returns_retry_after_and_does_not_consume_key(client, store, slot_ids):
    store.busy_timeout_ms = 20
    with closing(store.connect()) as lock:
        lock.execute("BEGIN IMMEDIATE")
        response = client.post("/api/reservations", json=valid(slot_ids))
        assert response.status_code == 503
        assert response.headers["Retry-After"] == "1"
        assert response.json["error"]["code"] == "database_busy"
        assert str(store.path) not in response.get_data(as_text=True)
        lock.rollback()
    assert client.post("/api/reservations", json=valid(slot_ids)).status_code == 201


def test_health_checks_real_database_and_unexpected_defects_are_not_busy(client, store):
    assert client.get("/health").json == {"status": "ok"}
    with closing(store.connect()) as connection:
        connection.execute("DROP TABLE slots")
    response = client.get("/health")
    assert response.status_code == 500
    assert response.json["error"]["code"] == "database_error"
    assert "Retry-After" not in response.headers
    assert "no such table" not in response.get_data(as_text=True)


@pytest.mark.parametrize(
    "host",
    [
        "example.test",
        "localhost.example.test",
        "evil.localhost",
        "127.0.0.1.example.test",
        "[::1]:8000",
    ],
)
def test_untrusted_hosts_return_json_and_security_headers(client, host):
    response = client.get("/api/slots", headers={"Host": host})
    assert response.status_code == 400
    assert response.is_json
    assert response.headers["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize("host", ["localhost:8000", "127.0.0.1:8000"])
def test_explicit_loopback_hosts_are_accepted(client, host):
    assert client.get("/api/slots", base_url="http://" + host).status_code == 200


@pytest.mark.parametrize(
    "origin",
    [
        "null",
        "https://localhost:8000",
        "http://localhost:8001",
        "http://example.test",
        "http://localhost:8000/",
        "http://127.0.0.1:8000",
    ],
)
def test_writes_require_exact_origin_when_present(client, slot_ids, origin):
    response = client.post(
        "/api/reservations",
        json=valid(slot_ids),
        base_url="http://localhost:8000",
        headers={"Origin": origin},
    )
    assert response.status_code == 403
    assert response.json["error"]["code"] == "origin_forbidden"


def test_same_origin_writes_work_but_cross_site_metadata_is_rejected(client, slot_ids):
    assert (
        client.post(
            "/api/reservations", json=valid(slot_ids), headers={"Sec-Fetch-Site": "cross-site"}
        ).status_code
        == 403
    )
    response = client.post(
        "/api/reservations",
        json=valid(slot_ids),
        base_url="http://localhost:8000",
        headers={"Origin": "http://localhost:8000"},
    )
    assert response.status_code == 201


@pytest.mark.parametrize("path", ["/health", "/api/slots", "/not-present"])
def test_security_headers_are_consistent_without_cors(client, path):
    response = client.get(path)
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    policy = response.headers["Content-Security-Policy"]
    assert "default-src 'none'" in policy
    assert "frame-ancestors 'none'" in policy
    assert "unsafe-inline" not in policy
    assert "Access-Control-Allow-Origin" not in response.headers


def test_unexpected_application_exception_has_no_diagnostics(client, store, monkeypatch):
    def failure():
        raise RuntimeError("private-operation-detail")

    monkeypatch.setattr(store, "health", failure)
    response = client.get("/health")
    assert response.status_code == 500
    assert response.json["error"]["code"] == "internal_error"
    assert "private-operation-detail" not in response.get_data(as_text=True)
