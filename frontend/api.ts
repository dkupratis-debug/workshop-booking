import { actors, type Actor, type BookingRequest, type Outcome, type Reservation, type Schedule, type Slot } from "./model.js";

export type Fetcher = typeof fetch;
function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
function isActor(value: unknown): value is Actor {
  return actors.some(actor => actor === value);
}
function isId(value: unknown): value is string {
  return typeof value === "string" && value.length > 0 && value.length <= 200;
}
function reservation(value: unknown): value is Reservation {
  return record(value) && isId(value.id) && isId(value.slot_id) &&
    isActor(value.actor) && (value.status === "active" || value.status === "cancelled");
}
function isSlot(value: unknown): value is Slot {
  if (!record(value) || !isId(value.id) ||
      typeof value.starts_at !== "string" || typeof value.ends_at !== "string" ||
      !Number.isFinite(Date.parse(value.starts_at)) || !Number.isFinite(Date.parse(value.ends_at)) ||
      Date.parse(value.ends_at) <= Date.parse(value.starts_at)) return false;
  const saved = value.reservation;
  return saved === null || (record(saved) && isId(saved.id) && isActor(saved.actor) &&
    (saved.status === "active" || saved.status === "cancelled"));
}
function errorText(body: unknown, status: number): string {
  if (record(body) && record(body.error) && typeof body.error.message === "string" && body.error.message) {
    return body.error.message.slice(0, 400);
  }
  return "The server did not accept this request (HTTP " + status + ").";
}
async function json(response: Response): Promise<unknown> {
  try { return await response.json(); } catch { return null; }
}
export async function loadSchedule(fetcher: Fetcher = fetch): Promise<Schedule> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 12_000);
  try {
    const response = await fetcher("/api/slots", { headers: { Accept: "application/json" }, signal: controller.signal, cache: "no-store" });
    const body = await json(response);
    if (!response.ok) throw new Error(errorText(body, response.status));
    if (!record(body) || !Array.isArray(body.slots) || !body.slots.every(isSlot) ||
        new Set(body.slots.map(slot => slot.id)).size !== body.slots.length ||
        !Array.isArray(body.actors) || body.actors.length !== 2 ||
        !actors.every(actor => (body.actors as unknown[]).includes(actor))) {
      throw new Error("The schedule response could not be verified. Try refreshing.");
    }
    return { slots: body.slots, actors: [...actors] };
  } catch (error) {
    if (error instanceof Error && error.name !== "TypeError" && error.name !== "AbortError") throw error;
    throw new Error("Could not reach the local app. Check that it is running, then refresh.");
  } finally { clearTimeout(timeout); }
}
async function post(
  path: string, body: unknown, booking: boolean,
  matchesRequest: (saved: Reservation) => boolean, fetcher: Fetcher,
): Promise<Outcome> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 12_000);
  try {
    const response = await fetcher(path, {
      method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(body), signal: controller.signal,
    });
    const payload = await json(response);
    if (!response.ok) {
      const code = record(payload) && record(payload.error) && typeof payload.error.code === "string"
        ? payload.error.code : undefined;
      const extra = response.status === 503 ? " The database is busy; wait a moment before retrying." : "";
      return { kind: "http", ok: false, status: response.status, message: errorText(payload, response.status) + extra, code };
    }
    if (!record(payload) || !reservation(payload.reservation) || !matchesRequest(payload.reservation) ||
        (booking && typeof payload.replayed !== "boolean")) {
      return { kind: "http", ok: false, status: response.status, code: "invalid_response",
        message: "The response could not be verified. The request may have been applied. Refresh availability or retry the same booking to confirm." };
    }
    return { kind: "http", ok: true, status: response.status, reservation: payload.reservation,
      replayed: booking ? payload.replayed as boolean : undefined,
      message: booking
        ? (payload.replayed ? "The server returned the original reservation and its current status." : "The server created this reservation.")
        : "This reservation is cancelled. Check refreshed availability; another actor may have booked the time." };
  } catch {
    return { kind: "network", ok: false,
      message: "No response was received. The request may have reached the server. Refresh availability or retry the same booking to confirm." };
  } finally { clearTimeout(timeout); }
}
export function sendBooking(request: BookingRequest, fetcher: Fetcher = fetch): Promise<Outcome> {
  const expected = { ...request };
  return post("/api/reservations", expected, true,
    saved => saved.slot_id === expected.slot_id && saved.actor === expected.actor, fetcher);
}
export function sendCancellation(id: string, actor: Actor, fetcher: Fetcher = fetch): Promise<Outcome> {
  return post("/api/reservations/" + encodeURIComponent(id) + "/cancel", { actor }, false,
    saved => saved.id === id && saved.actor === actor && saved.status === "cancelled", fetcher);
}
export interface RaceResult { request: BookingRequest; outcome: Outcome }
export async function raceBookings(requests: readonly BookingRequest[], fetcher: Fetcher = fetch): Promise<RaceResult[]> {
  // Start every request before awaiting any of them. HTTP 409 is a response, not a rejected fetch.
  const pending = requests.map(request => sendBooking(request, fetcher));
  const settled = await Promise.allSettled(pending);
  return settled.map((result, index) => ({
    request: { ...requests[index]! },
    outcome: result.status === "fulfilled" ? result.value : {
      kind: "network", ok: false,
      message: "This request did not produce a confirmed result. Refresh availability before drawing a conclusion.",
    },
  }));
}
