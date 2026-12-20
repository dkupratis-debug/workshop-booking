from datetime import UTC, datetime

import pytest

from workshop_booking import create_app


class Clock:
    def __init__(self):
        self.value = datetime(2030, 1, 1, 12, tzinfo=UTC)

    def __call__(self):
        return self.value


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def app(tmp_path, clock):
    return create_app(tmp_path / "nested" / "workshop.sqlite3", clock=clock, testing=True)


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def store(app):
    return app.extensions["booking_store"]


@pytest.fixture
def slot_ids(client):
    return [slot["id"] for slot in client.get("/api/slots").json["slots"]]
