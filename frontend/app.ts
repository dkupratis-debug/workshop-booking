import { loadSchedule, raceBookings, sendBooking, sendCancellation, type RaceResult } from "./api.js";
import { actorName, beginBooking, completeBooking, competingRequests, groupSlots, outcomeTitle, retryBooking, slotLabel, slotTime, type Actor, type BookingRequest, type LastBooking, type Outcome, type Slot, type Zone } from "./model.js";

function byId<T extends HTMLElement>(id: string): T {
  const node = document.getElementById(id);
  if (!node) throw new Error("Missing interface element: " + id);
  return node as T;
}
function element<K extends keyof HTMLElementTagNameMap>(tag: K, className = "", text?: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
const actor = byId<HTMLSelectElement>("actor");
const zone = byId<HTMLSelectElement>("timezone");
const refresh = byId<HTMLButtonElement>("refresh");
const retry = byId<HTMLButtonElement>("retry-booking");
const raceButton = byId<HTMLButtonElement>("race-button");
const raceSelect = byId<HTMLSelectElement>("race-slot");
const schedule = byId("slots");
const lastPanel = byId("last-booking");
const racePanel = byId("race-results");
const activity = byId<HTMLOListElement>("activity");
const warning = byId("load-warning");
const status = byId("schedule-status");
const state: {
  actor: Actor; zone: Zone; slots: Slot[]; busy: boolean; loaded: boolean; fresh: boolean;
  last: LastBooking | null; race: RaceResult[]; racePending: boolean;
} = {
  actor: "avery", zone: "America/Denver", slots: [], busy: true, loaded: false, fresh: false,
  last: null, race: [], racePending: false,
};
let refreshedAt: Date | null = null;
let activityCount = 0;
let slotButtons = new Map<string, HTMLButtonElement>();
let raceButtons = new Map<string, HTMLButtonElement>();
type FocusTarget = (() => HTMLElement | null | undefined) | null;
function announce(message: string): void { status.textContent = message; }
function isAvailable(slot: Slot): boolean { return !slot.reservation || slot.reservation.status !== "active"; }
function captureFocus(): FocusTarget {
  const focused = document.activeElement;
  for (const [slotId, button] of slotButtons) {
    if (focused === button) return () => slotButtons.get(slotId);
  }
  for (const [key, button] of raceButtons) {
    if (focused === button) return () => raceButtons.get(key);
  }
  if (focused instanceof HTMLElement && focused.id) {
    const id = focused.id;
    return () => document.getElementById(id);
  }
  return null;
}
function restoreFocus(target: FocusTarget, fallback: HTMLElement): void {
  // Rendering replaces dynamic controls. Restore the initiating control only
  // when the user has not moved focus elsewhere while the request was pending.
  if (target && document.activeElement === document.body) {
    const candidate = target();
    const unavailable = candidate instanceof HTMLButtonElement || candidate instanceof HTMLSelectElement
      ? candidate.disabled : false;
    (candidate?.isConnected && !unavailable ? candidate : fallback).focus();
  }
}
function outcomeNodes(outcome: Outcome): HTMLElement {
  const wrap = element("div", "outcome " + (outcome.ok ? "is-success" : "is-attention"));
  const line = element("div", "outcome-heading");
  line.append(element("strong", "", outcomeTitle(outcome)),
    element("span", "http-code", outcome.status ? "HTTP " + outcome.status : "No HTTP response"));
  wrap.append(line, element("p", "", outcome.message));
  if (outcome.reservation) {
    wrap.append(element("p", "reservation-detail",
      "Reservation " + outcome.reservation.id + " \u00b7 " + outcome.reservation.status));
  }
  return wrap;
}
function requestDetails(request: BookingRequest): HTMLDetailsElement {
  const details = element("details", "request-details");
  details.dataset.requestIdentity = JSON.stringify([request.actor, request.slot_id, request.request_key]);
  details.append(element("summary", "", "Request identity"));
  const list = element("dl", "identity");
  for (const [name, value] of [["Actor", actorName(request.actor)], ["Slot", request.slot_id], ["Key", request.request_key]]) {
    list.append(element("dt", "", name), element("dd", "", value));
  }
  details.append(list);
  return details;
}
function logActivity(label: string, outcome: Outcome): void {
  if (activityCount === 0) activity.replaceChildren();
  activityCount += 1;
  const item = element("li", "activity-item");
  item.append(element("span", "activity-number", String(activityCount).padStart(2, "0")),
    element("div", "", ""));
  const content = item.lastElementChild!;
  content.append(element("strong", "", label),
    element("p", "", outcomeTitle(outcome) + " \u00b7 " + (outcome.status ? "HTTP " + outcome.status : "Network outcome unknown")));
  activity.prepend(item);
  while (activity.children.length > 8) activity.lastElementChild?.remove();
}
function renderLast(): void {
  lastPanel.replaceChildren();
  if (!state.last) {
    lastPanel.append(element("p", "empty-copy", "Your next booking will appear here, with the exact request and the server's reply."));
  } else {
    const request = state.last.request;
    const slot = state.slots.find(item => item.id === request.slot_id);
    lastPanel.append(element("p", "request-label", actorName(request.actor) + " \u00b7 " +
      (slot ? slotLabel(slot, state.zone) : request.slot_id)));
    if (state.last.pending) lastPanel.append(element("p", "pending-copy", "Sending this booking. The original request key is saved here."));
    else if (state.last.outcome) lastPanel.append(outcomeNodes(state.last.outcome));
    lastPanel.append(requestDetails(request));
  }
  retry.disabled = state.busy || state.last === null;
}
function renderRace(): void {
  racePanel.replaceChildren();
  raceButtons = new Map();
  if (state.racePending) {
    racePanel.append(element("p", "pending-copy", "Both requests are in flight. Waiting for their actual responses."));
  } else if (state.race.length === 0) {
    racePanel.append(element("p", "empty-copy", "No race has run. Choose an available time, then send both requests."));
  } else {
    for (const result of state.race) {
      const card = element("article", "race-result");
      card.append(element("h3", "", actorName(result.request.actor)), outcomeNodes(result.outcome),
        requestDetails(result.request));
      const button = element("button", "button button-small button-quiet", "Retry " + actorName(result.request.actor) + " request");
      button.type = "button";
      button.disabled = state.busy;
      raceButtons.set(result.request.actor + ":" + result.request.request_key, button);
      button.addEventListener("click", () => { void submitBooking(result.request, true); });
      card.append(button);
      racePanel.append(card);
    }
    racePanel.append(element("p", "fine-print", "These are the original race responses. Retry sends only that actor's original request and shows its new result in Last booking."));
  }
}
function renderSchedule(): void {
  schedule.replaceChildren();
  slotButtons = new Map();
  if (!state.loaded) {
    schedule.append(element("div", "schedule-empty", state.busy ? "Reading the local schedule\u2026" : "The schedule is not available yet. Start the local app and select Refresh."));
    return;
  }
  const groups = groupSlots(state.slots, state.zone);
  if (!groups.length) {
    schedule.append(element("p", "schedule-empty", "No upcoming slots were returned. Restart the local app to seed the next three UTC days, then refresh."));
  }
  for (const group of groups) {
    const day = element("section", "day-group");
    const heading = element("h3", "day-heading", group.label);
    heading.id = "day-" + group.key;
    day.setAttribute("aria-labelledby", heading.id);
    const cards = element("div", "slot-grid");
    for (const slot of group.slots) {
      const open = isAvailable(slot);
      const own = !open && slot.reservation?.actor === state.actor;
      const card = element("article", "slot-card" + (open ? "" : " is-reserved"));
      card.append(element("p", "slot-time", slotTime(slot, state.zone)),
        element("p", "slot-caption", "One hour \u00b7 model-railroad workbench"));
      const footer = element("div", "slot-footer");
      footer.append(element("span", "availability " + (open ? "open" : "reserved"),
        open ? "Available" : "Reserved \u00b7 " + actorName(slot.reservation!.actor)));
      if (open || own) {
        const button = element("button", "button button-small " + (open ? "button-primary" : "button-quiet"),
          open ? "Reserve" : "Cancel");
        button.type = "button";
        button.disabled = state.busy || !state.fresh;
        button.setAttribute("aria-label", (open ? "Reserve " : "Cancel ") + slotLabel(slot, state.zone) + " as " + actorName(state.actor));
        if (open) button.addEventListener("click", () => {
          void submitBooking({ slot_id: slot.id, actor: state.actor, request_key: crypto.randomUUID() }, false);
        });
        else button.addEventListener("click", () => { void cancelSlot(slot); });
        slotButtons.set(slot.id, button);
        footer.append(button);
      } else {
        footer.append(element("span", "owner-note", "Select " + actorName(slot.reservation!.actor) + " to cancel"));
      }
      card.append(footer);
      cards.append(card);
    }
    day.append(heading, cards);
    schedule.append(day);
  }
}
function render(): void {
  // A request can finish while someone is reading its identity. Keep that
  // disclosure open and focused rather than sending them back to the schedule.
  const disclosures = [lastPanel, racePanel].flatMap(panel =>
    [...panel.querySelectorAll<HTMLDetailsElement>("details.request-details")].map(details => ({
      panel, identity: details.dataset.requestIdentity, open: details.open,
      focused: details.contains(document.activeElement),
    })));
  const open = state.slots.filter(isAvailable);
  byId("summary-open").textContent = state.loaded ? String(open.length) : "\u2014";
  byId("summary-days").textContent = state.loaded ? String(groupSlots(state.slots, state.zone).length) : "\u2014";
  byId("schedule-zone").textContent = state.zone === "UTC" ? "All times in UTC" : "All times in Durango \u00b7 Mountain time";
  byId("refresh-time").textContent = refreshedAt
    ? "Last read " + new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit", second: "2-digit" }).format(refreshedAt) + " \u00b7 your device time"
    : "Availability is read from your local database.";
  byId("network-state").textContent = state.fresh ? "Schedule connected" : state.busy ? "Reading local data" : "Refresh needed";
  refresh.disabled = state.busy;
  actor.disabled = state.busy;
  schedule.setAttribute("aria-busy", String(state.busy));
  const selected = raceSelect.value;
  raceSelect.replaceChildren();
  raceSelect.append(new Option(open.length ? "Choose an available time" : "No available times", ""));
  for (const slot of open) raceSelect.append(new Option(slotLabel(slot, state.zone), slot.id));
  if (open.some(slot => slot.id === selected)) raceSelect.value = selected;
  raceSelect.disabled = state.busy || !state.fresh || !open.length;
  raceButton.disabled = state.busy || !state.fresh || !raceSelect.value;
  renderSchedule();
  renderLast();
  renderRace();
  for (const saved of disclosures) {
    const details = [...saved.panel.querySelectorAll<HTMLDetailsElement>("details.request-details")]
      .find(item => item.dataset.requestIdentity === saved.identity);
    if (details) {
      details.open = saved.open;
      if (saved.focused && document.activeElement === document.body) details.querySelector("summary")?.focus();
    }
  }
}
async function refreshSchedule(): Promise<boolean> {
  try {
    const result = await loadSchedule();
    state.slots = result.slots;
    state.loaded = true;
    state.fresh = true;
    refreshedAt = new Date();
    warning.hidden = true;
    warning.textContent = "";
    return true;
  } catch (error) {
    state.fresh = false;
    warning.textContent = (error instanceof Error ? error.message : "Could not refresh availability.") +
      (state.loaded ? " The displayed schedule may be out of date. New bookings are paused until refresh succeeds." : "");
    warning.hidden = false;
    return false;
  }
}
async function submitBooking(request: BookingRequest, isRetry: boolean): Promise<void> {
  if (state.busy) return;
  const focus = captureFocus();
  state.busy = true;
  state.last = isRetry ? retryBooking({ request, pending: false, outcome: null }) : beginBooking(request);
  render();
  announce((isRetry ? "Retrying the original request for " : "Sending a booking for ") + actorName(request.actor) + ".");
  const outcome = await sendBooking(state.last.request);
  state.last = completeBooking(state.last, outcome);
  logActivity((isRetry ? "Booking retry \u00b7 " : "New booking \u00b7 ") + actorName(request.actor), outcome);
  const fresh = await refreshSchedule();
  state.busy = false;
  render();
  announce(outcomeTitle(outcome) + ". " + (fresh ? "Availability refreshed." : "Availability refresh failed."));
  restoreFocus(focus, byId("schedule-title"));
}
async function cancelSlot(slot: Slot): Promise<void> {
  if (state.busy || !state.fresh || !slot.reservation) return;
  const focus = captureFocus();
  const sentActor = state.actor;
  state.busy = true;
  render();
  announce("Cancelling " + actorName(sentActor) + "'s reservation.");
  const outcome = await sendCancellation(slot.reservation.id, sentActor);
  logActivity("Cancellation \u00b7 " + actorName(sentActor), outcome);
  // Keep the original booking key available: retrying it must not recreate a cancelled booking.
  const fresh = await refreshSchedule();
  state.busy = false;
  render();
  byId("cancel-result").replaceChildren(outcomeNodes(outcome));
  byId("cancel-result").hidden = false;
  announce(outcomeTitle(outcome) + ". " + (fresh ? "Availability refreshed." : "Availability refresh failed."));
  restoreFocus(focus, byId("schedule-title"));
}
async function runRace(): Promise<void> {
  const slotId = raceSelect.value;
  if (state.busy || !state.fresh || !state.slots.some(slot => slot.id === slotId && isAvailable(slot))) return;
  const focus = captureFocus();
  state.busy = true;
  state.racePending = true;
  state.race = [];
  render();
  announce("Sending two competing requests, one for Avery and one for Jordan.");
  const requests = competingRequests(slotId, () => crypto.randomUUID());
  state.race = await raceBookings(requests);
  for (const result of state.race) logActivity("Race \u00b7 " + actorName(result.request.actor), result.outcome);
  const fresh = await refreshSchedule();
  state.racePending = false;
  state.busy = false;
  render();
  announce("Both requests have finished. Read each result below. " +
    (fresh ? "Availability refreshed." : "Availability refresh failed."));
  restoreFocus(focus, racePanel);
}
actor.addEventListener("change", () => {
  state.actor = actor.value === "jordan" ? "jordan" : "avery";
  render();
  announce("Demo actor changed to " + actorName(state.actor) + ". Last booking retries still use the original actor.");
});
zone.addEventListener("change", () => {
  state.zone = zone.value === "UTC" ? "UTC" : "America/Denver";
  render();
});
raceSelect.addEventListener("change", () => { raceButton.disabled = state.busy || !state.fresh || !raceSelect.value; });
raceButton.addEventListener("click", () => { void runRace(); });
retry.addEventListener("click", () => { if (state.last) void submitBooking(state.last.request, true); });
refresh.addEventListener("click", () => { void refreshOnly(); });
async function refreshOnly(): Promise<void> {
  const focus = captureFocus();
  state.busy = true;
  render();
  announce("Reading availability from the local database.");
  const fresh = await refreshSchedule();
  state.busy = false;
  render();
  announce(fresh ? "Availability refreshed." : "Could not refresh the schedule. Check the message above.");
  restoreFocus(focus, byId("schedule-title"));
}
void refreshOnly();
