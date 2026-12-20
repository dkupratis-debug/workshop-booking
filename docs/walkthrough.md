# Walkthrough and interview practice

Use fictional data throughout. Explain only the parts you understand and describe AI assistance honestly; no customer adoption or measured business impact is claimed.

## A 60-second explanation

Workshop Booking demonstrates a small concurrency problem: two people try to reserve the same predefined workbench slot. The database permits only one active reservation, while the API returns a useful conflict for the other request. A successful request key is recorded atomically with the reservation, so an explicit retry returns the original ID instead of creating another booking. Cancellation keeps that history, which means retrying a cancelled booking cannot recreate it. The interface can send two actual HTTP requests together and display their results. SQLite makes the example easy to reproduce locally, with the deliberate limitation that it serializes writers. The two selectable actors are fictional; production authentication and hosting are outside this demo.

## Show, do not just describe

1. Run the app with a fresh database filename.
2. Reserve one slot, retry it and compare the ID.
3. Cancel it and retry the original request. Show the cancelled response.
4. Run two competing requests against another free slot. Inspect the HTTP outcomes and refresh availability.
5. Open the concurrency tests and the database's unique-index definition. Explain which layer remains authoritative if the UI is bypassed.

## Questions worth practicing

- **Why is disabling the Reserve button insufficient?** Other clients and concurrent requests can still reach the API; the invariant belongs in persistent storage.
- **Why look up the key before checking availability?** An already-successful request owns the now-booked slot. A valid retry must not turn into a fresh availability conflict.
- **What if the network fails after commit?** The client cannot know whether the write succeeded. It retries the same intent/key or refreshes instead of assuming failure.
- **Why not delete cancelled rows?** The retained record and key prevent an old request from becoming a new booking and preserve the demonstration's history.
- **Does SQLite prove the design works across regions?** No. This uses one database file and serialized local writers. Distributed operation needs a different deployment and validation plan.
- **Is selecting Avery authentication?** No. It is a fictional role selector. Secure identity must come from a real authentication system before using the app for people.
- **What changes for arbitrary booking durations?** A unique slot ID no longer proves interval non-overlap. The schema and transactional conflict rules must change, with tests for boundary and overlap cases.
