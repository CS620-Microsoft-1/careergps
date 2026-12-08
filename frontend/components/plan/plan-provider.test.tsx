import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PlanProvider, usePlan } from "@/components/plan/plan-provider";
import { useSkillGapAnalysis } from "@/components/skill-gaps/skill-gap-provider";
import { getPlan, getResources, removePlanItem, saveSuggestedPlan, setPlanItem } from "@/lib/api/resources";
import { deleteSavedPlan, followSavedPlan, getSavedPlans, savePlan, setSavedPlanArchived } from "@/lib/api/saved-plans";
import { planItem, resources } from "@/test/fixtures";
import type { SavedPlanCreate, SavedPlanSummary } from "@/types/api";

vi.mock("@/components/skill-gaps/skill-gap-provider", () => ({ useSkillGapAnalysis: vi.fn() }));
vi.mock("@/components/plan/taken-courses-provider", () => ({ useTakenCourses: () => ({ noteTaken: vi.fn() }) }));
vi.mock("@/lib/api/resources", () => ({
  getPlan: vi.fn(), getResources: vi.fn(), removePlanItem: vi.fn(), saveSuggestedPlan: vi.fn(), setPlanItem: vi.fn(),
}));
vi.mock("@/lib/api/saved-plans", () => ({
  deleteSavedPlan: vi.fn(), followSavedPlan: vi.fn(), getSavedPlans: vi.fn(), savePlan: vi.fn(), setSavedPlanArchived: vi.fn(),
}));

const summary = (id: string, done = 0): SavedPlanSummary => ({
  id, job_family: "data_analyst", title: `Plan ${id}`, summary: "", mode: "full", skill_ids: ["sql"], source: "agent",
  saved_at: "2026-12-08T10:00:00Z", archived_at: null, done, total: 2, percent: done * 50,
  status: done === 0 ? "not_started" : done === 2 ? "completed" : "in_progress",
});
const body: SavedPlanCreate = {
  job_family: "data_analyst", title: "Plan new", summary: "", mode: "full", skill_ids: ["sql"], source: "agent",
  skill_gap_run_id: "run-1", steps: [{ resource_id: "sql-course", skill_ids: ["sql"], reason: "" }], alongside: [],
};

/** Shows what the provider exposes, and buttons for its actions. */
function Probe() {
  const plan = usePlan();
  return <div>
    <p>plan: {plan.status}</p>
    <p>items: {plan.items.map((item) => `${item.resource_id}=${item.status}`).join(",")}</p>
    <p>saved plans: {plan.savedPlans.status} {plan.savedPlans.plans.map((p) => `${p.id}:${p.percent}`).join(",")}</p>
    <p>error: {plan.actionError ?? ""}</p>
    <p>archived: {plan.savedPlans.plans.filter((p) => p.archived_at).map((p) => p.id).join(",")}</p>
    <p>positions: {plan.items.map((item) => `${item.resource_id}@${item.position ?? "-"}`).join(",")}</p>
    <button onClick={() => void plan.archiveSavedPlan("a", true)}>archive</button>
    <button onClick={() => void plan.followSavedPlan("a")}>follow</button>
    <button onClick={() => void plan.deleteSavedPlan("a")}>delete</button>
    <button onClick={() => void plan.savePlan(body)}>save</button>
    <button onClick={() => void plan.addSuggested({ steps: ["sql-course", "sql-project"], alongside: [] })}>add all</button>
    <button onClick={() => void plan.setStatus("sql-course", "done")}>done</button>
    <button onClick={() => void plan.setStatus("sql-project", "saved")}>add</button>
    <button onClick={() => void plan.remove("sql-course")}>remove</button>
  </div>;
}

function renderProvider() {
  render(<PlanProvider><Probe /></PlanProvider>);
}

describe("PlanProvider saved plans", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(useSkillGapAnalysis).mockReturnValue(
      { snapshot: { job_family: "data_analyst" }, family: "data_analyst" } as unknown as ReturnType<typeof useSkillGapAnalysis>);
    vi.mocked(getResources).mockResolvedValue({ job_family: "data_analyst", resources });
    vi.mocked(getPlan).mockResolvedValue({ job_family: "data_analyst", items: [planItem("sql-course")] });
    vi.mocked(getSavedPlans).mockResolvedValue({ job_family: "data_analyst", saved_plans: [summary("a")] });
  });

  it("loads the role's saved plans with the plan", async () => {
    renderProvider();
    expect(await screen.findByText("saved plans: ready a:0")).toBeInTheDocument();
    expect(screen.getByText("plan: ready")).toBeInTheDocument();
    expect(getSavedPlans).toHaveBeenCalledWith("data_analyst");
  });

  it("still shows the plan when the saved plans can't be loaded", async () => {
    vi.mocked(getSavedPlans).mockRejectedValue(new Error("offline"));
    renderProvider();
    expect(await screen.findByText("saved plans: error")).toBeInTheDocument();
    expect(await screen.findByText("plan: ready")).toBeInTheDocument();
  });

  it("adds a newly saved plan first and leaves the plan's items alone", async () => {
    vi.mocked(savePlan).mockResolvedValue(summary("new"));
    renderProvider();
    await screen.findByText("saved plans: ready a:0");
    await userEvent.click(screen.getByRole("button", { name: "save" }));
    expect(savePlan).toHaveBeenCalledWith(body);
    expect(await screen.findByText("saved plans: ready new:0,a:0")).toBeInTheDocument();
    expect(screen.getByText("items: sql-course=saved")).toBeInTheDocument();
    expect(saveSuggestedPlan).not.toHaveBeenCalled();
  });

  it("adds all of a suggested plan's steps without saving a plan", async () => {
    vi.mocked(saveSuggestedPlan).mockResolvedValue({ job_family: "data_analyst",
      items: [{ ...planItem("sql-course"), position: 1 }, { ...planItem("sql-project"), position: 2 }] });
    renderProvider();
    await screen.findByText("saved plans: ready a:0");
    await userEvent.click(screen.getByRole("button", { name: "add all" }));
    expect(saveSuggestedPlan).toHaveBeenCalledWith("data_analyst", ["sql-course", "sql-project"], []);
    expect(await screen.findByText("positions: sql-course@1,sql-project@2")).toBeInTheDocument();
    expect(savePlan).not.toHaveBeenCalled();
    expect(screen.getByText("saved plans: ready a:0")).toBeInTheDocument();
  });

  it("keeps everything as it was when saving fails", async () => {
    vi.mocked(savePlan).mockRejectedValue(new Error("down"));
    renderProvider();
    await screen.findByText("saved plans: ready a:0");
    await userEvent.click(screen.getByRole("button", { name: "save" }));
    expect(await screen.findByText("error: The plan could not be saved. Try again.")).toBeInTheDocument();
    expect(screen.getByText("saved plans: ready a:0")).toBeInTheDocument();
  });

  it("reloads the saved plans when a step's done state changes, and only then", async () => {
    vi.mocked(setPlanItem).mockImplementation(async (_family, resourceId, status) => planItem(resourceId, status));
    renderProvider();
    await screen.findByText("saved plans: ready a:0");
    expect(getSavedPlans).toHaveBeenCalledTimes(1);

    await userEvent.click(screen.getByRole("button", { name: "add" }));  // a new save changes no progress
    await screen.findByText(/sql-project=saved/);
    expect(getSavedPlans).toHaveBeenCalledTimes(1);

    vi.mocked(getSavedPlans).mockResolvedValue({ job_family: "data_analyst", saved_plans: [summary("a", 1)] });
    await userEvent.click(screen.getByRole("button", { name: "done" }));
    expect(await screen.findByText("saved plans: ready a:50")).toBeInTheDocument();
    expect(getSavedPlans).toHaveBeenCalledTimes(2);

    vi.mocked(getSavedPlans).mockResolvedValue({ job_family: "data_analyst", saved_plans: [summary("a")] });
    await userEvent.click(screen.getByRole("button", { name: "remove" }));  // removing a done step
    expect(await screen.findByText("saved plans: ready a:0")).toBeInTheDocument();
    expect(removePlanItem).toHaveBeenCalledWith("data_analyst", "sql-course");
    await waitFor(() => expect(getSavedPlans).toHaveBeenCalledTimes(3));
  });

  it("archives, follows and deletes a saved plan", async () => {
    vi.mocked(setSavedPlanArchived).mockResolvedValue({ ...summary("a"), archived_at: "2026-12-09T00:00:00Z" });
    vi.mocked(followSavedPlan).mockResolvedValue({ job_family: "data_analyst",
      items: [{ ...planItem("sql-course"), position: 1 }, { ...planItem("sql-project"), position: 2 }] });
    vi.mocked(deleteSavedPlan).mockResolvedValue(undefined);
    renderProvider();
    await screen.findByText("saved plans: ready a:0");

    await userEvent.click(screen.getByRole("button", { name: "archive" }));
    expect(await screen.findByText("archived: a")).toBeInTheDocument();
    expect(setSavedPlanArchived).toHaveBeenCalledWith("a", true);

    await userEvent.click(screen.getByRole("button", { name: "follow" }));
    expect(await screen.findByText("positions: sql-course@1,sql-project@2")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "delete" }));
    expect(await screen.findByText(/^saved plans: ready\s*$/)).toBeInTheDocument();
    expect(deleteSavedPlan).toHaveBeenCalledWith("a");
  });

  it("reports a failed saved-plan action and keeps the plan", async () => {
    vi.mocked(deleteSavedPlan).mockRejectedValue(new Error("down"));
    renderProvider();
    await screen.findByText("saved plans: ready a:0");
    await userEvent.click(screen.getByRole("button", { name: "delete" }));
    expect(await screen.findByText("error: The plan could not be deleted. Try again.")).toBeInTheDocument();
    expect(screen.getByText("saved plans: ready a:0")).toBeInTheDocument();
  });
});
