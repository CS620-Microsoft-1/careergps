import { expect, test, type Page, type TestInfo } from "@playwright/test";

import { hasAccount } from "../support/account";
import { mockApi, type SeededPlan } from "../support/mock-api";

test.skip(!hasAccount, "Set E2E_EMAIL and E2E_PASSWORD to run the signed-in tests.");

const seed = (title: string, steps: [string, string, string][], alongside: [string, string, string][] = []): SeededPlan => ({
  body: {
    job_family: "data_analyst", title, summary: `${title}: the plan's summary.`, mode: "full",
    skill_ids: ["sql", "dashboarding"], source: "agent", skill_gap_run_id: "run-1",
    steps: steps.map(([resource_id, skill, reason]) => ({ resource_id, skill_ids: [skill], reason })),
    alongside: alongside.map(([resource_id, skill, reason]) => ({ resource_id, skill_ids: [skill], reason })),
  },
});

const savedPlans = (page: Page) => page.getByRole("region", { name: "Saved plans" });
const card = (page: Page, title: string) => savedPlans(page).getByRole("listitem").filter({ hasText: title });

/** The Saved plans section at a desktop and a 320px phone width, attached to the test report. */
async function screenshots(page: Page, testInfo: TestInfo, name: string) {
  for (const [label, width] of [["desktop", 1280], ["phone", 320]] as const) {
    await page.setViewportSize({ width, height: 900 });
    // No page may scroll sideways (frontend/README.md).
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    const path = testInfo.outputPath(`${name}-${label}.png`);
    await savedPlans(page).screenshot({ path });
    await testInfo.attach(`${name} (${label})`, { path, contentType: "image/png" });
  }
  await page.setViewportSize({ width: 1280, height: 900 });
}

test("saves a suggested plan, adds its steps separately and tracks its progress", async ({ page }, testInfo) => {
  const api = await mockApi(page);
  await page.goto("/plan");
  await page.getByRole("button", { name: "Suggest a plan", exact: true }).click();
  await page.getByRole("menuitem", { name: /All your gaps|Your top/ }).click();
  await expect(page.getByRole("heading", { name: "SQL first, then dashboards" })).toBeVisible();
  await page.getByRole("button", { name: "Save plan" }).click();

  // Saving only adds the card: the panel stays open and the plan is still empty.
  await expect(page.getByRole("button", { name: "Saved" })).toBeDisabled();
  const saved = card(page, "SQL first, then dashboards");
  await expect(saved).toContainText("Not started");
  await expect(saved).toContainText("0% · 0 of 4 steps done");
  await expect(page.getByRole("heading", { name: "Your plan is empty" })).toBeVisible();
  const request = api.calls.find((call) => call.method === "POST" && call.path === "/plan/saved");
  expect(request?.body).toMatchObject({ title: "SQL first, then dashboards", mode: "full",
    steps: [{ resource_id: "sql-course", reason: "Learn joins and aggregates before you query real data." },
      { resource_id: "sql-project" }, { resource_id: "dashboard-course" }] });

  // Adding the steps is separate, and creates no second card.
  await page.getByRole("button", { name: "Add all to my plan" }).click();
  await expect(page.getByRole("button", { name: "Mark done" }).first()).toBeVisible();
  await expect(savedPlans(page).getByRole("listitem")).toHaveCount(1);
  expect(api.calls.filter((call) => call.method === "POST" && call.path === "/plan/saved")).toHaveLength(1);

  // Marking the first step done on the main plan moves the saved plan's progress.
  await page.getByRole("button", { name: "Mark done" }).first().click();
  await expect(saved).toContainText("In progress");
  await expect(saved).toContainText("25% · 1 of 4 steps done");
  await screenshots(page, testInfo, "saved-plan-in-progress");
});

test("opens, adds, archives and deletes saved plans", async ({ page }, testInfo) => {
  await mockApi(page, { savedPlans: [
    seed("SQL first", [["sql-course", "sql", "Learn joins first."], ["sql-project", "sql", "Prove it on real data."]],
      [["data-club", "dashboarding", "Show your work to peers."]]),
    seed("Dashboards first", [["dashboard-course", "dashboarding", "Start with what managers read."]]),
  ] });
  await page.goto("/plan");
  // Shown even while the plan itself is empty.
  await expect(page.getByRole("heading", { name: "Your plan is empty" })).toBeVisible();
  await expect(savedPlans(page).getByRole("listitem")).toHaveCount(2);
  await screenshots(page, testInfo, "saved-plans");

  // Open: the steps in order, with their reasons.
  await page.getByRole("button", { name: "SQL first", exact: true }).click();
  const panel = page.getByRole("dialog");
  await expect(panel.getByRole("heading", { name: "SQL first" })).toBeVisible();
  await expect(panel.getByRole("list", { name: "Main path, in order" }).getByRole("listitem")).toHaveText([
    /SQL for Data Analysis.*Learn joins first\./, /Analyze a public dataset with SQL.*Prove it on real data\./]);
  await page.keyboard.press("Escape");

  // Add to my plan: the plan gets this saved plan's steps in its order.
  await page.getByRole("button", { name: "Actions for SQL first" }).click();
  await page.getByRole("menuitem", { name: "Add to my plan" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Added “SQL first” to your plan." })).toBeVisible();
  await expect(page.getByText("Now", { exact: true }).first()).toBeVisible();

  // Archive: folded under Archived.
  await page.getByRole("button", { name: "Actions for Dashboards first" }).click();
  await page.getByRole("menuitem", { name: "Archive" }).click();
  await expect(savedPlans(page).getByText("Archived (1)")).toBeVisible();

  // Delete: after confirming; the plan's steps stay.
  await page.getByRole("button", { name: "Actions for SQL first" }).click();
  await page.getByRole("menuitem", { name: "Delete" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Delete plan" }).click();
  await expect(card(page, "SQL first")).toHaveCount(0);
  await expect(page.getByText("SQL for Data Analysis").first()).toBeVisible();
});
