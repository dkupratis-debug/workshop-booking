import { test, expect } from "@playwright/test";

test("a committed booking survives a lost response and a UI retry", async ({ page, request }) => {
  const initial = await request.get("/__test__/reservations");
  expect(initial.ok()).toBeTruthy();
  expect((await initial.json()).reservations).toEqual([]);

  const sent = [];
  let committed;
  await page.route("**/api/reservations", async route => {
    expect(route.request().method()).toBe("POST");
    sent.push(route.request().postDataJSON());
    if (sent.length === 1) {
      // Forward to the real API and wait for its commit before dropping the reply.
      const response = await route.fetch();
      expect(response.status()).toBe(201);
      committed = await response.json();
      expect(committed.replayed).toBe(false);
      await route.abort("failed");
    } else {
      await route.continue();
    }
  });

  await page.goto("/");
  await page.getByRole("button", { name: /^Reserve / }).first().click();
  await expect(page.locator("#last-booking")).toContainText("No HTTP response");
  await expect(page.locator("#retry-booking")).toBeEnabled();
  expect(sent).toHaveLength(1);
  expect(sent[0].actor).toBe("avery");

  const storedBeforeRetry = await request.get("/__test__/reservations");
  expect(storedBeforeRetry.ok()).toBeTruthy();
  const expectedRow = {
    ...committed.reservation,
    request_key: sent[0].request_key,
  };
  expect((await storedBeforeRetry.json()).reservations).toEqual([expectedRow]);

  // A changed selector must not replace the actor saved with the failed response.
  await page.locator("#actor").selectOption("jordan");
  const [reply] = await Promise.all([
    page.waitForResponse(response => response.url().endsWith("/api/reservations")
      && response.request().method() === "POST"),
    page.locator("#retry-booking").click(),
  ]);
  expect(reply.status()).toBe(200);
  const replayed = await reply.json();
  expect(replayed.replayed).toBe(true);
  expect(replayed.reservation).toEqual(committed.reservation);
  expect(sent).toEqual([sent[0], sent[0]]);
  await expect(page.locator("#last-booking")).toContainText("HTTP 200");
  await expect(page.locator("#last-booking")).toContainText("Reservation " + committed.reservation.id);

  const storedAfterRetry = await request.get("/__test__/reservations");
  expect(storedAfterRetry.ok()).toBeTruthy();
  expect((await storedAfterRetry.json()).reservations).toEqual([expectedRow]);
});
