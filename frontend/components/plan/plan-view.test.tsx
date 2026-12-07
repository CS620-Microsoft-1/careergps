import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PlanView } from "@/components/plan/plan-view";
import { usePlan } from "@/components/plan/plan-provider";
import { useSkillGapAnalysis } from "@/components/skill-gaps/skill-gap-provider";
import { profileForAnalysis } from "@/lib/skill-gap-profile";
import { resources, resume, run, user } from "@/test/fixtures";

vi.mock("@/components/plan/plan-provider", () => ({ usePlan: vi.fn() }));
vi.mock("@/components/skill-gaps/skill-gap-provider", () => ({ useSkillGapAnalysis: vi.fn() }));
vi.mock("@/components/plan/roadmap-export-button", () => ({ RoadmapExportButton: () => null }));
vi.mock("@/components/plan/suggested-plan", () => ({
  SuggestedPlan: ({ choose }: { choose?: boolean }) => <div>{choose ? "Chosen gaps panel" : "Suggested plan panel"}</div>,
}));

type Analysis = ReturnType<typeof useSkillGapAnalysis>;

function analysis(overrides: Partial<Analysis> = {}) {
  vi.mocked(useSkillGapAnalysis).mockReturnValue({ family: "data_analyst", run,
    snapshot: profileForAnalysis(user, resume), loaded: true, awaiting: null, submitting: false,
    restoring: false, elapsed: 0, analyze: vi.fn(), changeFamily: vi.fn(), reload: vi.fn(), checkAgain: vi.fn(),
    ...overrides });
}

describe("PlanView suggestions", () => {
  beforeEach(() => {
    analysis();
    vi.mocked(usePlan).mockReturnValue({ family: "data_analyst", status: "ready", resources,
      items: [], saved: new Map(), pending: new Set(), justCompleted: null, justSaved: null,
      setStatus: vi.fn(), remove: vi.fn(), toggleSaved: vi.fn(), addSuggested: vi.fn() });
  });

  it("requires a completed analysis before offering suggestions", () => {
    analysis({ run: null });
    render(<PlanView />);
    expect(screen.getByRole("button", { name: "Suggest a plan" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "or let us suggest a plan" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "or choose the gaps to plan for" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Complete skill gap analysis" })).toHaveAttribute("href", "/gaps");
  });

  it("does not allow suggestions during analysis or for a mismatched résumé or role", () => {
    analysis({ submitting: true });
    const { rerender } = render(<PlanView />);
    expect(screen.getByRole("button", { name: "Suggest a plan" })).toBeDisabled();
    analysis({ run: { ...run, resume_id: "another-resume" } });
    rerender(<PlanView />);
    expect(screen.getByRole("button", { name: "Suggest a plan" })).toBeDisabled();
    analysis({ run: { ...run, job_family: "ai_engineer" } });
    rerender(<PlanView />);
    expect(screen.getByRole("button", { name: "Suggest a plan" })).toBeDisabled();
  });

  it("opens suggestions for a completed analysis matching the role and résumé", async () => {
    render(<PlanView />);
    const button = screen.getByRole("button", { name: "Suggest a plan" });
    expect(button).toBeEnabled();
    await userEvent.click(button);
    await userEvent.click(await screen.findByRole("menuitem", { name: /Your top 8 gaps/ }));
    expect(screen.getByText("Suggested plan panel")).toBeInTheDocument();
  });

  it("offers both plans from the Suggest a plan menu, one panel at a time", async () => {
    render(<PlanView />);
    const open = async (name: RegExp) => {
      await userEvent.click(screen.getByRole("button", { name: "Suggest a plan" }));
      await userEvent.click(await screen.findByRole("menuitem", { name }));
    };
    await open(/Choose your gaps/);
    expect(screen.getByText("Chosen gaps panel")).toBeInTheDocument();
    await open(/Your top 8 gaps/);
    expect(screen.getByText("Suggested plan panel")).toBeInTheDocument();
    expect(screen.queryByText("Chosen gaps panel")).not.toBeInTheDocument();
  });

  it("offers both on an empty plan", async () => {
    render(<PlanView />);
    await userEvent.click(screen.getByRole("button", { name: "or choose the gaps to plan for" }));
    expect(screen.getByText("Chosen gaps panel")).toBeInTheDocument();
  });
});
