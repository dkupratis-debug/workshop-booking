# Local API

Base URL: `http://127.0.0.1:8000`. JSON requests are same-origin. These endpoints operate on fictional local data; actors are not authenticated accounts.

## Read availability

`GET /api/slots` returns `slots` and `actors`. Each slot has `id`, `starts_at`, `ends_at` and either `reservation: null` or its active reservation. Times are UTC ISO strings ending in `Z`. Slots that have started are not offered for new bookings.

## Reserve

`POST /api/reservations`, `Content-Type: application/json`:

```json
{"slot_id":"COPY_AN_ID_FROM_THE_SCHEDULE","actor":"avery","request_key":"example-request-1"}
```

Successful response:

```json
{"reservation":{"id":"GENERATED_ID","slot_id":"SCHEDULE_ID","actor":"avery","status":"active"},"replayed":false}
```

- `201`: new booking.
- `200`: same successful actor/key/slot; `replayed` is true and the original ID is returned with its current status.
- `409`: slot already booked or a successful key used for another slot.

Keys contain 1–64 ASCII letters, digits, hyphens or underscores. They are scoped to an actor. A failed conflict does not consume a key. Use a new key only for a deliberate new booking; retain the original on a network error or retryable busy response.

## Cancel

`POST /api/reservations/<id>/cancel`, JSON `{"actor":"avery"}`. Returns the reservation with status `cancelled`. Repeating the request returns `200`; a different selected actor returns `403`. The retained original booking key still points to the cancelled record.

## Errors

Errors have shape `{"error":{"code":"machine_readable_code","message":"A useful explanation."}}`. The API uses `400` for invalid fields/JSON, `404` for unknown records, `409` for booking/key conflicts, `413` for oversized bodies, `415` for unsupported content type, and `503` with `Retry-After: 1` when the database is busy. Unexpected failures do not expose database paths or SQL.

The request body limit is 4096 bytes. Unknown fields, non-object JSON and duplicate field names are rejected before a write. Escaped names count as the same name after JSON decoding. The accepted actor IDs are `avery` and `jordan`.

The interface checks that successful replies match the actor and booking it sent, and that a cancellation is actually cancelled. An inconsistent reply is shown as unverified; it does not change the original retry identity. A schedule with duplicate slot IDs or an end time at or before its start is rejected rather than displayed as trustworthy availability.

## Health

`GET /health` performs a database read and returns `{"status":"ok"}` when successful. It does not reveal the database path or contents.
