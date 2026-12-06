import { expect, test, type Page } from "@playwright/test";

import { planItem, run, user } from "../../test/fixtures";
import { hasAccount } from "../support/account";
import { mockApi } from "../support/mock-api";

test.skip(!hasAccount, "Set E2E_EMAIL and E2E_PASSWORD to run the signed-in tests.");

/** Keep the real popup and document, but avoid opening the OS print dialog in headless CI. */
async function interceptPrint(page: Page) {
  await page.addInitScript(() => {
    const open = window.open.bind(window);
    window.open = (...args) => {
      const preview = open(...args);
      if (preview) preview.print = () => { preview.document.documentElement.dataset.printRequested = "true"; };
      return preview;
    };
  });
}

async function openRoadmap(page: Page) {
  const button = page.getByRole("button", { name: "Export PDF" });
  await expect(button).toBeEnabled();
  const [preview] = await Promise.all([page.waitForEvent("popup"), button.click()]);
  await expect(preview.locator("html")).toHaveAttribute("data-print-requested", "true");
  return preview;
}

test("exports the saved action plan and generates a PDF without additional Agent requests", async ({ page }) => {
  const api = await mockApi(page, { planItems: [planItem("sql-course", "done"), planItem("sql-project"), planItem("data-club")] });
  await interceptPrint(page);
  await page.goto("/plan");
  const preview = await openRoadmap(page);
  try {
    await expect(preview.getByRole("heading", { name: "Career Roadmap" })).toBeVisible();
    await expect(preview.getByText("Target role:")).toContainText("Data Analyst");
    await expect(preview.getByText("42%", { exact: true })).toBeVisible();
    await expect(preview.getByText("1 / 3", { exact: true })).toBeVisible();
    await expect(preview.getByRole("heading", { name: "Top skill gaps" })).toBeVisible();
    await expect(preview.getByRole("heading", { name: "Recommended resources" })).toBeVisible();
    await expect(preview.getByRole("heading", { name: "Action plan" })).toBeVisible();
    await expect(preview.getByText("Step 1", { exact: true })).toBeVisible();
    await expect(preview.getByText("Ongoing", { exact: true })).toBeVisible();
    await expect(preview.getByRole("link", { name: "SQL for Data Analysis" })).toHaveAttribute("href", "https://example.com/sql");
    await expect(preview.getByText(run.filename, { exact: true })).toHaveCount(0);
    await expect(preview.getByText(user.primary_email, { exact: true })).toHaveCount(0);
    const pdf = await preview.pdf({ preferCSSPageSize: true, printBackground: true });
    expect(pdf.subarray(0, 5).toString()).toBe("%PDF-");
    expect(pdf.length).toBeGreaterThan(1_000);
    expect(api.calls.filter((call) => call.method !== "GET")).toEqual([]);
  } finally {
    await preview.close();
  }
});

test("an empty action plan remains exportable", async ({ page }) => {
  await mockApi(page);
  await interceptPrint(page);
  await page.goto("/plan");
  await expect(page.getByRole("heading", { name: "Your plan is empty" })).toBeVisible();
  const preview = await openRoadmap(page);
  try {
    await expect(preview.getByText("0 / 0", { exact: true })).toBeVisible();
    await expect(preview.getByText(/No saved steps yet/)).toBeVisible();
    await expect(preview.getByText("42%", { exact: true })).toBeVisible();
  } finally {
    await preview.close();
  }
});
