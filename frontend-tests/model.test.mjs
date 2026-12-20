import test from "node:test";
import assert from "node:assert/strict";
import { beginBooking, completeBooking, retryBooking, competingRequests, groupSlots, slotTime, outcomeTitle } from "../src/workshop_booking/static/model.js";

test("an ambiguous network result keeps the original identity available for an explicit retry", () => {
  const request = { slot_id: "slot-a", actor: "avery", request_key: "original-key" };
  const pending = beginBooking(request);
  request.actor = "jordan";
  request.slot_id = "slot-b";
  request.request_key = "new-selector-key";
  const unknown = completeBooking(pending, { kind: "network", ok: false, message: "No response" });
  const retried = retryBooking(unknown);
  assert.deepEqual(retried.request, { slot_id: "slot-a", actor: "avery", request_key: "original-key" });
  assert.equal(retried.pending, true);
  assert.equal(retried.outcome, null);
  assert.equal(unknown.pending, false);
  assert.equal(outcomeTitle(unknown.outcome), "Outcome not confirmed");
});

test("replaying a cancelled reservation is described as cancelled and keeps its original key", () => {
  const request = { slot_id: "slot-a", actor: "avery", request_key: "stable-key" };
  const result = completeBooking(beginBooking(request), {
    kind: "http", status: 200, ok: true, replayed: true, message: "Replayed",
    reservation: { id: "reservation-1", slot_id: "slot-a", actor: "avery", status: "cancelled" },
  });
  assert.equal(outcomeTitle(result.outcome), "Replay: still cancelled");
  assert.deepEqual(retryBooking(result).request, request);
  assert.equal(result.outcome.reservation.id, "reservation-1");
});

test("explicit competing requests use two actors and distinct valid keys", () => {
  const requests = competingRequests("shared-slot", () => "01234567-89ab-cdef-0123-456789abcdef");
  assert.deepEqual(requests.map(r => r.actor), ["avery", "jordan"]);
  assert.equal(new Set(requests.map(r => r.request_key)).size, 2);
  assert.ok(requests.every(r => r.slot_id === "shared-slot" && /^[A-Za-z0-9_-]{1,64}$/.test(r.request_key)));
});

test("timezone grouping uses the local calendar day and preserves slot identity and input order", () => {
  const original = [
    { id: "later", starts_at: "2027-01-02T17:00:00Z", ends_at: "2027-01-02T18:00:00Z", reservation: null },
    { id: "earlier", starts_at: "2027-01-02T00:30:00Z", ends_at: "2027-01-02T01:30:00Z", reservation: null },
  ];
  const utc = groupSlots(original, "UTC");
  const denver = groupSlots(original, "America/Denver");
  assert.deepEqual(utc.map(group => group.key), ["2027-01-02"]);
  assert.deepEqual(utc[0].slots.map(slot => slot.id), ["earlier", "later"]);
  assert.deepEqual(denver.map(group => group.key), ["2027-01-01", "2027-01-02"]);
  assert.deepEqual(original.map(slot => slot.id), ["later", "earlier"]);
  assert.match(slotTime(original[1], "America/Denver"), /5:30 PM/);
});

test("time labels follow daylight saving time rather than a fixed Mountain offset", () => {
  const slot = month => ({ id: month, starts_at: "2027-" + month + "-15T16:00:00Z", ends_at: "2027-" + month + "-15T17:00:00Z", reservation: null });
  assert.match(slotTime(slot("01"), "America/Denver"), /9:00 AM/);
  assert.match(slotTime(slot("07"), "America/Denver"), /10:00 AM/);
});
