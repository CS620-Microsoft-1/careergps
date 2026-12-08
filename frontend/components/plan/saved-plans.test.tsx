import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { usePlan } from "@/components/plan/plan-provider";
import { SavedPlans, modeLabel, savedDate } from "@/components/plan/saved-plans";
import { getSavedPlan } from "@/lib/api/saved-plans";
import { resources } from "@/test/fixtures";
import type { SavedPlanDetail, SavedPlanSummary } from "@/types/api";

vi.mock("@/components/plan/plan-provider", () => ({ usePlan: vi.fn() }));
vi.mock("@/lib/api/saved-plans", () => ({ getSavedPlan: vi.fn() }));

const followSavedPlan = vi.fn();
const archiveSavedPlan = vi.fn();
const deleteSavedPlan = vi.fn();

function summary(id: string, changes: Partial<SavedPlanSummary> = {}): SavedPlanSummary {
  return {
    id, job_family: "data_analyst", title: `Plan ${id}`, summary: "SQL is your biggest gap, so it comes first.",
    mode: "full", skill_ids: ["sql", "dashboarding"], source: "agent", saved_at: "2026-12-08T15:00:00Z",
    archived_at: null, done: 1, total: 3, percent: 33, status: "in_progress", ...changes,
  };
}

function mockPlan(plans: SavedPlanSummary[],
  { status = "ready", pending = [] }: { status?: "ready" | "error"; pending?: string[] } = {}) {
  vi.mocked(usePlan).mockReturnValue({
    family: "data_analyst", status: "ready", resources, items: [], saved: new Map(), pending: new Set(),
    justCompleted: null, justSaved: null, setStatus: vi.fn(), remove: vi.fn(), toggleSaved: vi.fn(), addSuggested: vi.fn(), savePlan: vi.fn(),
    savedPlans: { family: "data_analyst", status, plans }, refreshSavedPlans: vi.fn(),
    savedPlanPending: new Set(pending), archiveSavedPlan, followSavedPlan, deleteSavedPlan,
  });
}

const cardOf = (title: string) => screen.getByRole("button", { name: title }).closest("li")!;
const openMenu = async (title: string) => {
  await userEvent.click(screen.getByRole("button", { name: `Actions for ${title}` }));
  return screen.findAllByRole("menuitem");
};

describe("SavedPlans", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    followSavedPlan.mockResolvedValue(true);
    archiveSavedPlan.mockResolvedValue(true);
    deleteSavedPlan.mockResolvedValue(true);
  });

  it("shows nothing while there are no saved plans", () => {
    mockPlan([]);
    const { container } = render(<SavedPlans />);
    expect(container).toBeEmptyDOMElement();
  });

  it("says so when the saved plans can't be loaded", () => {
    mockPlan([], { status: "error" });
    render(<SavedPlans />);
    expect(screen.getByRole("alert")).toHaveTextContent("Your saved plans could not be loaded.");
  });

  it("shows each plan's title, status, gaps, progress and saved date", () => {
    mockPlan([summary("a"), summary("b", { title: "Just SQL", mode: "selected", skill_ids: ["sql"], status: "completed",
      done: 2, total: 2, percent: 100 })]);
    render(<SavedPlans />);
    const first = within(cardOf("Plan a"));
    expect(first.getByText("In progress")).toBeInTheDocument();
    expect(first.getByText("Your top 2 gaps")).toBeInTheDocument();
    expect(first.getByRole("progressbar", { name: "Plan a progress" })).toBeInTheDocument();
    expect(cardOf("Plan a")).toHaveTextContent("33% · 1 of 3 steps done");
    expect(cardOf("Plan a")).toHaveTextContent(`Saved ${savedDate("2026-12-08T15:00:00Z")}`);
    const second = within(cardOf("Just SQL"));
    expect(second.getByText("Completed")).toBeInTheDocument();
    expect(second.getByText("1 chosen gap")).toBeInTheDocument();
    expect(cardOf("Just SQL")).toHaveTextContent("100% · 2 of 2 steps done");
  });

  it("folds archived plans under Archived and offers Restore, not Follow", async () => {
    mockPlan([summary("a"), summary("old", { archived_at: "2026-12-09T00:00:00Z" })]);
    render(<SavedPlans />);
    expect(within(screen.getByRole("list", { name: "Saved plans" })).getAllByRole("listitem")).toHaveLength(1);
    expect(screen.getByText("Archived (1)")).toBeInTheDocument();
    await userEvent.click(screen.getByText("Archived (1)"));
    const items = await openMenu("Plan old");
    expect(items.map((item) => item.textContent)).toEqual(["Open", "Restore", "Delete"]);
    await userEvent.click(screen.getByRole("menuitem", { name: "Restore" }));
    expect(archiveSavedPlan).toHaveBeenCalledWith("old", false);
    expect(await screen.findByRole("status")).toHaveTextContent("Restored “Plan old”.");
  });

  it("adds a saved plan's steps to the plan and says so", async () => {
    mockPlan([summary("a")]);
    render(<SavedPlans />);
    const items = await openMenu("Plan a");
    expect(items.map((item) => item.textContent)).toEqual(["Open", "Add to my plan", "Archive", "Delete"]);
    await userEvent.click(screen.getByRole("menuitem", { name: "Add to my plan" }));
    expect(followSavedPlan).toHaveBeenCalledWith("a");
    expect(await screen.findByRole("status")).toHaveTextContent("Added “Plan a” to your plan.");
  });

  it("archives a plan", async () => {
    mockPlan([summary("a")]);
    render(<SavedPlans />);
    await openMenu("Plan a");
    await userEvent.click(screen.getByRole("menuitem", { name: "Archive" }));
    expect(archiveSavedPlan).toHaveBeenCalledWith("a", true);
  });

  it("deletes only after the student confirms", async () => {
    mockPlan([summary("a")]);
    render(<SavedPlans />);
    await openMenu("Plan a");
    await userEvent.click(screen.getByRole("menuitem", { name: "Delete" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent("Its steps stay in your plan");
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(deleteSavedPlan).not.toHaveBeenCalled();

    await openMenu("Plan a");
    await userEvent.click(screen.getByRole("menuitem", { name: "Delete" }));
    await userEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Delete plan" }));
    expect(deleteSavedPlan).toHaveBeenCalledWith("a");
    expect(await screen.findByRole("status")).toHaveTextContent("Deleted “Plan a”. Its steps stay in your plan.");
  });

  it("disables a card's menu while its action runs", () => {
    mockPlan([summary("a")], { pending: ["a"] });
    render(<SavedPlans />);
    expect(screen.getByRole("button", { name: "Actions for Plan a" })).toBeDisabled();
  });

  it("opens a plan with its steps in order, reasons and done state", async () => {
    const detail: SavedPlanDetail = {
      ...summary("a"), skill_gap_run_id: "run-1",
      steps: [
        { resource_id: "sql-course", skill_ids: ["sql"], reason: "Learn joins first.", resource: resources[0], done: true },
        { resource_id: "gone", skill_ids: ["sql"], reason: "Practise on real data.", resource: null, done: false },
      ],
      alongside: [{ resource_id: "data-club", skill_ids: ["dashboarding"], reason: "", resource: resources[3], done: false }],
    };
    vi.mocked(getSavedPlan).mockResolvedValue(detail);
    mockPlan([summary("a")]);
    render(<SavedPlans />);
    await userEvent.click(screen.getByRole("button", { name: "Plan a" }));
    const panel = await screen.findByRole("dialog");
    expect(within(panel).getByRole("heading", { name: "Plan a" })).toBeInTheDocument();
    const steps = within(await within(panel).findByRole("list", { name: "Main path, in order" })).getAllByRole("listitem");
    expect(steps[0]).toHaveTextContent(resources[0].title);
    expect(steps[0]).toHaveTextContent("Learn joins first.");
    expect(steps[0]).toHaveTextContent("Done");
    expect(steps[1]).toHaveTextContent("No longer available");
    expect(steps[1]).toHaveTextContent("Practise on real data.");
    expect(within(panel).getByRole("list", { name: "Alongside" })).toHaveTextContent(resources[3].title);
    expect(getSavedPlan).toHaveBeenCalledWith("a");
  });
});

describe("saved plan labels", () => {
  it("names what the plan was built for", () => {
    expect(modeLabel({ mode: "full", skill_ids: ["a", "b", "c"] })).toBe("Your top 3 gaps");
    expect(modeLabel({ mode: "full", skill_ids: ["a"] })).toBe("Your top gap");
    expect(modeLabel({ mode: "selected", skill_ids: ["a", "b"] })).toBe("2 chosen gaps");
  });

  it("adds the year only for another year", () => {
    const now = new Date("2026-12-10T12:00:00Z");
    expect(savedDate("2026-12-08T15:00:00Z", now)).not.toMatch(/2026/);
    expect(savedDate("2025-12-08T15:00:00Z", now)).toMatch(/2025/);
    expect(savedDate("not a date", now)).toBe("");
  });
});
