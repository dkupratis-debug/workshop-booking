export const actors = ["avery", "jordan"];
export function actorName(actor) {
    return actor === "avery" ? "Avery" : "Jordan";
}
export function beginBooking(request) {
    return { request: { ...request }, pending: true, outcome: null };
}
export function retryBooking(last) {
    // Selector changes never alter an existing request's identity.
    return beginBooking(last.request);
}
export function completeBooking(last, outcome) {
    return { request: { ...last.request }, pending: false, outcome };
}
export function competingRequests(slotId, key) {
    return actors.map(actor => ({
        slot_id: slotId, actor, request_key: "race-" + actor + "-" + key(),
    }));
}
export function groupSlots(slots, zone) {
    const groups = new Map();
    const dates = new Intl.DateTimeFormat("en-US", {
        timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit",
    });
    const labels = new Intl.DateTimeFormat("en-US", {
        timeZone: zone, weekday: "long", month: "long", day: "numeric", year: "numeric",
    });
    const sorted = [...slots].sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at) || a.id.localeCompare(b.id));
    for (const slot of sorted) {
        const date = new Date(slot.starts_at);
        const parts = dates.formatToParts(date);
        const part = (type) => parts.find(p => p.type === type)?.value ?? "";
        const key = part("year") + "-" + part("month") + "-" + part("day");
        let group = groups.get(key);
        if (!group) {
            group = { key, label: labels.format(date), slots: [] };
            groups.set(key, group);
        }
        group.slots.push(slot);
    }
    return [...groups.values()];
}
export function slotTime(slot, zone) {
    const format = new Intl.DateTimeFormat("en-US", {
        timeZone: zone, hour: "numeric", minute: "2-digit",
    });
    return format.format(new Date(slot.starts_at)) + " \u2013 " + format.format(new Date(slot.ends_at));
}
export function slotLabel(slot, zone) {
    const date = new Intl.DateTimeFormat("en-US", {
        timeZone: zone, month: "short", day: "numeric",
    }).format(new Date(slot.starts_at));
    return date + " \u00b7 " + slotTime(slot, zone);
}
export function outcomeTitle(outcome) {
    if (outcome.kind === "network")
        return "Outcome not confirmed";
    if (!outcome.ok)
        return outcome.code === "invalid_response" ? "Response could not be verified" : "Request not accepted";
    if (outcome.replayed) {
        return outcome.reservation?.status === "cancelled" ? "Replay: still cancelled" : "Replay: same reservation";
    }
    return outcome.reservation?.status === "cancelled" ? "Reservation cancelled" : "Reservation confirmed";
}
