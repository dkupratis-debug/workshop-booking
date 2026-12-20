import test from "node:test";
import assert from "node:assert/strict";
import { loadSchedule, raceBookings, sendBooking, sendCancellation } from "../src/workshop_booking/static/api.js";
import { beginBooking, completeBooking, competingRequests, retryBooking } from "../src/workshop_booking/static/model.js";

const request = { slot_id: "slot-1", actor: "avery", request_key: "same-key" };
const response = (body, status = 200) => new Response(JSON.stringify(body), {
  status, headers: { "Content-Type": "application/json" },
});
const saved = (actor = "avery") => ({ id: "reservation-" + actor, slot_id: "slot-1", actor, status: "active" });

test("HTTP conflict is a failed HTTP outcome even though fetch fulfilled", async () => {
  const result = await sendBooking(request, async () =>
    response({ error: { code: "slot_unavailable", message: "This slot is already reserved." } }, 409));
  assert.equal(result.kind, "http");
  assert.equal(result.status, 409);
  assert.equal(result.ok, false);
  assert.equal(result.reservation, undefined);
});

test("network uncertainty does not change the booking key on explicit retry", async () => {
  const sent = [];
  const fetcher = async (_url, options) => {
    sent.push(JSON.parse(options.body));
    if (sent.length === 1) throw new TypeError("Connection lost after the request was sent");
    return response({ reservation: saved(), replayed: true });
  };
  let state = beginBooking(request);
  state = completeBooking(state, await sendBooking(state.request, fetcher));
  assert.equal(state.outcome.kind, "network");
  assert.equal(state.outcome.status, undefined);
  state = retryBooking(state);
  state = completeBooking(state, await sendBooking(state.request, fetcher));
  assert.deepEqual(sent, [request, request]);
  assert.equal(state.outcome.replayed, true);
  assert.equal(state.outcome.reservation.id, "reservation-avery");
});

test("malformed successful replies remain unconfirmed instead of inventing a reservation", async () => {
  for (const reply of [
    response({}),
    response({ reservation: saved() }, 201),
    new Response("<html>unexpected proxy page</html>", { status: 200 }),
  ]) {
    const result = await sendBooking(request, async () => reply);
    assert.equal(result.ok, false);
    assert.equal(result.code, "invalid_response");
    assert.equal(result.reservation, undefined);
  }
});

test("the competing-request demo starts both fetches before either finishes and preserves actual outcomes", async () => {
  const requests = competingRequests("slot-1", () => "test-key");
  const sent = [];
  const resolve = [];
  const pending = raceBookings(requests, (url, options) => {
    sent.push({ url, body: JSON.parse(options.body) });
    return new Promise(done => resolve.push(done));
  });
  assert.equal(sent.length, 2, "both requests must already be in flight");
  assert.deepEqual(sent.map(s => s.body.actor), ["avery", "jordan"]);
  assert.equal(new Set(sent.map(s => s.body.request_key)).size, 2);
  // Jordan responds first with a conflict; order does not create a synthetic winner.
  resolve[1](response({ error: { code: "slot_unavailable", message: "Already reserved" } }, 409));
  resolve[0](response({ reservation: saved(), replayed: false }, 201));
  const results = await pending;
  assert.deepEqual(results.map(r => [r.request.actor, r.outcome.status, r.outcome.ok]),
    [["avery", 201, true], ["jordan", 409, false]]);
});

test("a race with busy and disconnected responses does not report a winner", async () => {
  const results = await raceBookings(competingRequests("slot-1", () => "test-key"), async (_url, options) => {
    const body = JSON.parse(options.body);
    if (body.actor === "jordan") throw new TypeError("Disconnected");
    return response({ error: { code: "database_busy", message: "Database busy" } }, 503);
  });
  assert.ok(results.every(result => !result.outcome.ok && !result.outcome.reservation));
  assert.equal(results[0].outcome.status, 503);
  assert.equal(results[1].outcome.kind, "network");
});

test("cancellation sends only its actor and keeps a replayed cancelled result intact", async () => {
  let sent;
  const result = await sendCancellation("reservation-avery", "avery", async (url, options) => {
    sent = { url, body: JSON.parse(options.body) };
    return response({ reservation: { ...saved(), status: "cancelled" } });
  });
  assert.deepEqual(sent, { url: "/api/reservations/reservation-avery/cancel", body: { actor: "avery" } });
  assert.equal(result.reservation.status, "cancelled");
});

test("schedule validation rejects malformed availability instead of displaying it as empty", async () => {
  await assert.rejects(() => loadSchedule(async () => response({ actors: ["avery", "jordan"], slots: "not-a-list" })),
    /could not be verified/);
  await assert.rejects(() => loadSchedule(async () => response({ actors: ["avery", "jordan"], slots: [
    { id: "s", starts_at: "not-a-date", ends_at: "also-not-a-date", reservation: null },
  ] })), /could not be verified/);
  const empty = await loadSchedule(async () => response({ actors: ["avery", "jordan"], slots: [] }));
  assert.deepEqual(empty.slots, []);
});

test("a repeated cancellation does not claim availability when someone else now holds the slot", async () => {
  const fetcher = async url => url === "/api/slots"
    ? response({ actors: ["avery", "jordan"], slots: [{
      id: "slot-1", starts_at: "2027-01-02T16:00:00Z", ends_at: "2027-01-02T17:00:00Z",
      reservation: { id: "reservation-jordan", actor: "jordan", status: "active" },
    }] })
    : response({ reservation: { ...saved(), status: "cancelled" } });
  const receipt = await sendCancellation("reservation-avery", "avery", fetcher);
  const current = await loadSchedule(fetcher);
  assert.equal(receipt.reservation.status, "cancelled");
  assert.match(receipt.message, /Check refreshed availability/);
  assert.doesNotMatch(receipt.message, /available again|time is free/i);
  assert.equal(current.slots[0].reservation.actor, "jordan");
  assert.equal(current.slots[0].reservation.status, "active");
});

for (const replayed of [false, true]) {
  for (const [label, mismatch] of [
    ["actor", { actor: "jordan" }],
    ["slot", { slot_id: "slot-2" }],
  ]) {
    test(`booking ${replayed ? "replay" : "creation"} rejects a different ${label}`, async () => {
      const result = await sendBooking(request, async () =>
        response({ reservation: { ...saved(), ...mismatch }, replayed }, replayed ? 200 : 201));
      assert.equal(result.kind, "http");
      assert.equal(result.status, replayed ? 200 : 201);
      assert.equal(result.ok, false);
      assert.equal(result.code, "invalid_response");
      assert.equal(result.reservation, undefined);
      assert.equal(result.replayed, undefined);
      assert.match(result.message, /may have been applied/);
      const retry = retryBooking(completeBooking(beginBooking(request), result));
      assert.deepEqual(retry.request, request, "an unverified response must not change retry identity");
    });
  }
}

for (const [label, mismatch] of [
  ["active status", { status: "active" }],
  ["different reservation ID", { id: "reservation-someone-else" }],
  ["different actor", { actor: "jordan" }],
]) {
  test(`cancellation rejects ${label} instead of reporting success`, async () => {
    const result = await sendCancellation("reservation-avery", "avery", async () =>
      response({ reservation: { ...saved(), status: "cancelled", ...mismatch } }));
    assert.equal(result.kind, "http");
    assert.equal(result.status, 200);
    assert.equal(result.ok, false);
    assert.equal(result.code, "invalid_response");
    assert.equal(result.reservation, undefined);
    assert.match(result.message, /may have been applied/);
  });
}

test("a matching booking replay can return its current cancelled status", async () => {
  const cancelled = { ...saved(), status: "cancelled" };
  const result = await sendBooking(request, async () => response({ reservation: cancelled, replayed: true }));
  assert.equal(result.ok, true);
  assert.equal(result.status, 200);
  assert.equal(result.replayed, true);
  assert.deepEqual(result.reservation, cancelled);
});

const availableSlot = (overrides = {}) => ({
  id: "slot-1", starts_at: "2027-01-02T16:00:00Z", ends_at: "2027-01-02T17:00:00Z",
  reservation: null, ...overrides,
});
for (const [label, slots] of [
  ["duplicate slot IDs", [availableSlot(), availableSlot({ starts_at: "2027-01-03T16:00:00Z", ends_at: "2027-01-03T17:00:00Z" })]],
  ["a backwards time range", [availableSlot({ ends_at: "2027-01-02T15:00:00Z" })]],
  ["a zero-length time range", [availableSlot({ ends_at: "2027-01-02T16:00:00Z" })]],
]) {
  test(`schedule validation rejects ${label}`, async () => {
    await assert.rejects(() => loadSchedule(async () => response({ actors: ["avery", "jordan"], slots })),
      /could not be verified/);
  });
}

test("valid distinct schedule slots preserve availability and reservation identity", async () => {
  const slots = [availableSlot(), availableSlot({
    id: "slot-2", starts_at: "2027-01-03T16:00:00Z", ends_at: "2027-01-03T17:00:00Z",
    reservation: { id: "reservation-jordan", actor: "jordan", status: "active" },
  })];
  const result = await loadSchedule(async () => response({ actors: ["jordan", "avery"], slots }));
  assert.deepEqual(result.slots, slots);
  assert.deepEqual(result.actors, ["avery", "jordan"]);
});
