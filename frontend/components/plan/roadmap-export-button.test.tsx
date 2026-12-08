import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { usePlan } from "@/components/plan/plan-provider";
import { RoadmapExportButton } from "@/components/plan/roadmap-export-button";
import { useTakenCourses } from "@/components/plan/taken-courses-provider";
import { useSkillGapAnalysis } from "@/components/skill-gaps/skill-gap-provider";
import { profileForAnalysis } from "@/lib/skill-gap-profile";
import { planItem, report, resources, resume, run, user } from "@/test/fixtures";

vi.mock("@/components/plan/plan-provider", () => ({ usePlan: vi.fn() }));
vi.mock("@/components/plan/taken-courses-provider", () => ({ useTakenCourses: vi.fn() }));
vi.mock("@/components/skill-gaps/skill-gap-provider", () => ({ useSkillGapAnalysis: vi.fn() }));

const button = () => screen.getByRole("button", { name: "Export PDF" });

function previewWindow() {
  const preview = {
    opener: window as Window | null,
    document: { open: vi.fn(), write: vi.fn(), close: vi.fn() },
    print: vi.fn(), focus: vi.fn(), close: vi.fn(),
  };
  const open = vi.spyOn(window, "open").mockReturnValue(preview as unknown as Window);
  return { preview, open };
}

beforeEach(() => {
  vi.mocked(useSkillGapAnalysis).mockReturnValue({ family: "data_analyst", run,
    loaded: true, snapshot: profileForAnalysis(user, resume), awaiting: null, submitting: false,
    restoring: false, elapsed: 0, analyze: vi.fn(), changeFamily: vi.fn(), reload: vi.fn(), checkAgain: vi.fn() });
  vi.mocked(usePlan).mockReturnValue({ family: "data_analyst", status: "ready", resources,
    items: [planItem("sql-course")], saved: new Map(), pending: new Set(), justCompleted: null, justSaved: null,
    setStatus: vi.fn(), remove: vi.fn(), toggleSaved: vi.fn(),
    addSuggested: vi.fn(), savePlan: vi.fn().mockResolvedValue(true),
    savedPlans: { family: null, status: "idle", plans: [] }, refreshSavedPlans: vi.fn(), savedPlanPending: new Set(),
      archiveSavedPlan: vi.fn(), followSavedPlan: vi.fn(), deleteSavedPlan: vi.fn(), });
  vi.mocked(useTakenCourses).mockReturnValue({ ready: true, taken: new Set(), pending: new Set(),
    mark: vi.fn(), unmark: vi.fn(), noteTaken: vi.fn() });
});

afterEach(() => vi.restoreAllMocks());

describe("RoadmapExportButton", () => {
  it("opens the current role's printable roadmap without changing the plan or triggering analysis", async () => {
    const { preview, open } = previewWindow();
    render(<RoadmapExportButton />);
    expect(button()).toBeEnabled();
    expect(button()).toHaveAccessibleDescription(/Save as PDF/);
    await userEvent.click(button());
    expect(open).toHaveBeenCalledWith("", "_blank");
    expect(preview.opener).toBeNull();
    expect(preview.document.write).toHaveBeenCalledWith(expect.stringContaining("Data Analyst"));
    expect(preview.document.write).toHaveBeenCalledWith(expect.stringContaining("Step 1"));
    expect(preview.document.write).toHaveBeenCalledWith(expect.stringContaining("SQL for Data Analysis"));
    expect(preview.document.close).toHaveBeenCalledOnce();
    expect(preview.focus).toHaveBeenCalledOnce();
    expect(preview.print).toHaveBeenCalledOnce();
    expect(usePlan().setStatus).not.toHaveBeenCalled();
    expect(usePlan().savePlan).not.toHaveBeenCalled();
    expect(usePlan().addSuggested).not.toHaveBeenCalled();
    expect(useSkillGapAnalysis().analyze).not.toHaveBeenCalled();
  });

  it("exports a completed analysis with an empty action plan", async () => {
    vi.mocked(usePlan).mockReturnValue({ ...usePlan(), items: [] });
    const { preview } = previewWindow();
    render(<RoadmapExportButton />);
    await userEvent.click(button());
    expect(preview.document.write).toHaveBeenCalledWith(expect.stringContaining("No saved steps yet"));
    expect(preview.print).toHaveBeenCalledOnce();
  });

  it("waits for analysis and resources to finish loading", async () => {
    const { open } = previewWindow();
    const ready = useSkillGapAnalysis();
    vi.mocked(useSkillGapAnalysis).mockReturnValue({ ...ready, restoring: true });
    const { rerender } = render(<RoadmapExportButton />);
    expect(button()).toBeDisabled();
    expect(screen.getByText("Your roadmap is loading.")).toBeVisible();
    await userEvent.click(button());
    expect(open).not.toHaveBeenCalled();
    vi.mocked(useSkillGapAnalysis).mockReturnValue(ready);
    const plan = usePlan();
    vi.mocked(usePlan).mockReturnValue({ ...plan, status: "loading" });
    rerender(<RoadmapExportButton />);
    expect(button()).toBeDisabled();
    vi.mocked(usePlan).mockReturnValue(plan);
    rerender(<RoadmapExportButton />);
    expect(button()).toBeEnabled();
  });

  it("does not export another role or another resume's saved analysis", async () => {
    const { open, preview } = previewWindow();
    const ready = useSkillGapAnalysis();
    const plan = usePlan();
    const { rerender } = render(<RoadmapExportButton />);
    vi.mocked(useSkillGapAnalysis).mockReturnValue({ ...ready, family: "ai_engineer" });
    rerender(<RoadmapExportButton />);
    expect(button()).toBeDisabled();
    expect(button()).toHaveAccessibleDescription(/Complete your current role/);
    await userEvent.click(button());
    expect(open).not.toHaveBeenCalled();
    vi.mocked(useSkillGapAnalysis).mockReturnValue({ ...ready, run: { ...run, resume_id: "other-resume" } });
    rerender(<RoadmapExportButton />);
    expect(button()).toBeDisabled();
    const aiRun = { ...run, job_family: "ai_engineer" as const, report: { ...report, job_family: "ai_engineer" as const } };
    vi.mocked(useSkillGapAnalysis).mockReturnValue({ ...ready, family: "ai_engineer", run: aiRun,
      snapshot: profileForAnalysis(user, resume, "ai_engineer") });
    vi.mocked(usePlan).mockReturnValue({ ...plan, family: "data_analyst" });
    rerender(<RoadmapExportButton />);
    expect(button()).toBeDisabled();
    vi.mocked(usePlan).mockReturnValue({ ...plan, family: "ai_engineer", items: [], resources: [] });
    rerender(<RoadmapExportButton />);
    expect(button()).toBeEnabled();
    await userEvent.click(button());
    expect(preview.document.write).toHaveBeenCalledWith(expect.stringContaining("AI Engineer"));
    expect(preview.document.write).not.toHaveBeenCalledWith(expect.stringContaining("Data Analyst"));
  });

  it("waits until changes to plan progress and taken courses are saved", () => {
    const plan = usePlan();
    const courses = useTakenCourses();
    vi.mocked(usePlan).mockReturnValue({ ...plan, pending: new Set(["sql-course"]) });
    const { rerender } = render(<RoadmapExportButton />);
    expect(button()).toBeDisabled();
    expect(screen.getByText("Wait for your changes to be saved.")).toBeVisible();
    vi.mocked(usePlan).mockReturnValue(plan);
    vi.mocked(useTakenCourses).mockReturnValue({ ...courses, pending: new Set(["taken-course"]) });
    rerender(<RoadmapExportButton />);
    expect(button()).toBeDisabled();
    vi.mocked(useTakenCourses).mockReturnValue(courses);
    rerender(<RoadmapExportButton />);
    expect(button()).toBeEnabled();
  });

  it("reports a blocked popup and clears the error when the user retries", async () => {
    const { open, preview } = previewWindow();
    const result = preview as unknown as Window;
    open.mockReturnValueOnce(null);
    render(<RoadmapExportButton />);
    await userEvent.click(button());
    expect(screen.getByRole("alert")).toHaveTextContent("blocked");
    expect(button()).toBeEnabled();
    open.mockReturnValue(result);
    await userEvent.click(button());
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(preview.print).toHaveBeenCalledOnce();
  });

  it("closes a failed preview and reports the print error", async () => {
    const { preview } = previewWindow();
    preview.print.mockImplementation(() => { throw new Error("Print unavailable"); });
    render(<RoadmapExportButton />);
    await userEvent.click(button());
    expect(preview.close).toHaveBeenCalledOnce();
    expect(screen.getByRole("alert")).toHaveTextContent("Print unavailable");
  });
});
