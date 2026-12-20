"""SQLite storage for predefined slots, not arbitrary overlapping time ranges."""

import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from uuid import uuid4

ACTORS = ("avery", "jordan")


class BookingError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def utc_text(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


class BookingStore:
    def __init__(self, path: str | Path, clock: Callable[[], datetime]):
        if str(path) == ":memory:":
            raise ValueError("Use a file database so independent connections share state.")
        self.path = Path(path).resolve()
        self.clock = clock
        self.busy_timeout_ms = 1000

    def now(self) -> datetime:
        value = self.clock()
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("The clock must return an aware datetime.")
        return value.astimezone(UTC)

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            self.path, timeout=self.busy_timeout_ms / 1000, isolation_level=None
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with closing(self.connect()) as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS slots (
                    id TEXT PRIMARY KEY,
                    starts_at TEXT NOT NULL,
                    ends_at TEXT NOT NULL,
                    CHECK (ends_at > starts_at)
                );
                CREATE TABLE IF NOT EXISTS reservations (
                    id TEXT PRIMARY KEY,
                    slot_id TEXT NOT NULL REFERENCES slots(id),
                    actor TEXT NOT NULL CHECK (actor IN ('avery', 'jordan')),
                    status TEXT NOT NULL CHECK (status IN ('active', 'cancelled')),
                    request_key TEXT NOT NULL CHECK (
                        length(request_key) BETWEEN 1 AND 64
                        AND request_key NOT GLOB '*[^A-Za-z0-9_-]*'
                    ),
                    UNIQUE(actor, request_key)
                );
                CREATE UNIQUE INDEX IF NOT EXISTS one_active_reservation_per_slot
                    ON reservations(slot_id) WHERE status = 'active';
            """)
        today = self.now().date()
        slots = []
        for offset in range(1, 4):
            for hour in range(16, 20):
                start = datetime.combine(today + timedelta(days=offset), time(hour), UTC)
                identifier = utc_text(start)
                slots.append((identifier, identifier, utc_text(start + timedelta(hours=1))))
        with self.transaction() as connection:
            connection.executemany(
                "INSERT INTO slots(id, starts_at, ends_at) VALUES (?, ?, ?) "
                "ON CONFLICT(id) DO NOTHING",
                slots,
            )

    def slots(self) -> list[dict]:
        with closing(self.connect()) as connection:
            rows = connection.execute(
                "SELECT s.id, s.starts_at, s.ends_at, r.id AS reservation_id, r.actor, r.status "
                "FROM slots s LEFT JOIN reservations r ON r.slot_id = s.id AND r.status = 'active' "
                "WHERE s.starts_at > ? ORDER BY s.starts_at, s.id",
                (utc_text(self.now()),),
            ).fetchall()
        return [
            {
                "id": row["id"],
                "starts_at": row["starts_at"],
                "ends_at": row["ends_at"],
                "reservation": {
                    "id": row["reservation_id"],
                    "actor": row["actor"],
                    "status": row["status"],
                }
                if row["reservation_id"]
                else None,
            }
            for row in rows
        ]

    @staticmethod
    def reservation(row: sqlite3.Row) -> dict:
        return {key: row[key] for key in ("id", "slot_id", "actor", "status")}

    def reserve(self, slot_id: str, actor: str, request_key: str) -> tuple[dict, bool]:
        with self.transaction() as connection:
            existing = connection.execute(
                "SELECT * FROM reservations WHERE actor = ? AND request_key = ?",
                (actor, request_key),
            ).fetchone()
            if existing:
                if existing["slot_id"] != slot_id:
                    raise BookingError(
                        409, "idempotency_mismatch", "That key belongs to another slot."
                    )
                return self.reservation(existing), True
            slot = connection.execute("SELECT * FROM slots WHERE id = ?", (slot_id,)).fetchone()
            if slot is None:
                raise BookingError(404, "slot_not_found", "The slot does not exist.")
            # Read the clock after obtaining the write lock, not before waiting for it.
            if slot["starts_at"] <= utc_text(self.now()):
                raise BookingError(409, "slot_unavailable", "The slot has already started.")
            active = connection.execute(
                "SELECT id FROM reservations WHERE slot_id = ? AND status = 'active'", (slot_id,)
            ).fetchone()
            if active:
                raise BookingError(409, "slot_unavailable", "The slot is already reserved.")
            identifier = uuid4().hex
            # The successful key mapping is part of the reservation row itself.
            connection.execute(
                "INSERT INTO reservations(id, slot_id, actor, status, request_key) "
                "VALUES (?, ?, ?, 'active', ?)",
                (identifier, slot_id, actor, request_key),
            )
            return {"id": identifier, "slot_id": slot_id, "actor": actor, "status": "active"}, False

    def cancel(self, identifier: str, actor: str) -> dict:
        with self.transaction() as connection:
            row = connection.execute(
                "SELECT * FROM reservations WHERE id = ?", (identifier,)
            ).fetchone()
            if row is None:
                raise BookingError(404, "reservation_not_found", "The reservation does not exist.")
            if row["actor"] != actor:
                raise BookingError(
                    403, "actor_mismatch", "Choose the actor who made this reservation."
                )
            reservation = self.reservation(row)
            if reservation["status"] == "active":
                connection.execute(
                    "UPDATE reservations SET status = 'cancelled' WHERE id = ?", (identifier,)
                )
                reservation["status"] = "cancelled"
            return reservation

    def health(self) -> None:
        with closing(self.connect()) as connection:
            connection.execute("SELECT id FROM slots LIMIT 1").fetchone()
