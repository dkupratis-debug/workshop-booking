# Architecture and tradeoffs

## One invariant, two layers

The business rule is **at most one active reservation for each predefined slot**. The API handles conflicts as a useful `409` response. SQLite enforces the rule with a partial unique index even if another code path writes directly to the table. Cancelled rows retain their history while leaving the indexed set.

This does not solve arbitrary interval overlap. Slots are predetermined, one hour long, and identified by canonical UTC values. Adding variable durations requires a different constraint/locking design and new tests.

## Transaction boundary

A reservation request opens an independent SQLite connection and begins an immediate write transaction. It checks the actor-scoped request key first. A matching successful request returns the existing row's current state. A mismatch is a conflict.

For a new key, the API validates the slot and clock, inserts the reservation and commits. The reservation row also contains its successful request key, so identity and booking cannot commit separately. Any failure rolls the transaction back.

SQLite permits multiple readers but one writer at a time. `BEGIN IMMEDIATE` obtains the write transaction before check-then-write logic; a bounded busy timeout avoids waiting indefinitely. A busy response is retryable and must keep the same request key. The unique index remains the invariant if future code changes the locking approach.

## What idempotency means here

Keys are unique per fictional actor. They identify a successful reservation intent for one slot. The same actor/key/slot returns the original reservation ID, including after cancellation, expiry or a later booking by someone else. The returned status is current; this is not a byte-for-byte cache of the original HTTP response.

Failed booking attempts do not reserve the key. This is a deliberate small-demo policy, not a universal payment-provider contract. A `409` request may succeed on a later explicit retry after the conflicting booking is cancelled. A successful key cannot be redirected to a different slot.

Keys are not secrets. There is no authentication. The UI uses a fresh random key for a deliberate new booking and retains the exact original key for an explicit retry. The server does not use the key as proof of ownership.

## Cancellation

The selected actor must match the reservation's actor. Repeating cancellation is harmless and returns the same cancelled record. Cancellation frees the slot but does not erase the key: replaying the old booking never silently recreates it.

Because actors are caller-selected, this is a demonstration of an ownership check, not secure access control. A production system must derive identity from authenticated credentials and authorize every mutation.

## Interface and unknown outcomes

The race starts two ordinary API requests, then reads the resulting schedule. It distinguishes HTTP conflicts from network failures. A missing response does not prove the transaction failed, so the UI reports an unknown result and offers a refresh/retry path.

The frontend keeps the actor, slot and request key together for retry. Changing the currently selected actor does not change the identity of the previous request. Server messages are rendered as text. Controls expose pending/error states and do not rely on color alone.

## Why SQLite

It makes the concurrency demonstration reproducible on Windows and Linux without provisioning a database or paid service. The tests use independent connections and actual simultaneous HTTP requests. There is no process-local mutex pretending to be a database invariant.

This is not a scale benchmark. Write operations serialize, the database must stay on a local filesystem, and independent database copies do not coordinate. PostgreSQL is a possible later deployment choice, after testing its isolation and constraints separately.

## Reference material

- [SQLite partial indexes](https://www.sqlite.org/partialindex.html)
- [SQLite transactions](https://www.sqlite.org/lang_transaction.html)
- [Flask deployment guidance](https://flask.palletsprojects.com/en/stable/deploying/)
- [TypeScript project configuration](https://www.typescriptlang.org/docs/handbook/tsconfig-json.html)
