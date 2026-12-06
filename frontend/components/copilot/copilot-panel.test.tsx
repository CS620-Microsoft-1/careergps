import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { CopilotPanel } from "@/components/copilot/copilot-panel";
import { useCopilot } from "@/components/copilot/copilot-provider";
import { CopilotSession, createCopilotStorage, type CopilotState } from "@/lib/copilot-session";

vi.mock("@/components/copilot/copilot-provider", () => ({ useCopilot: vi.fn() }));

function renderPanel(overrides: Partial<CopilotState> = {}, hasSavedReport = false) {
  const session = new CopilotSession({ ...createCopilotStorage(null), respond: vi.fn() });
  const state = { ...session.getSnapshot(), loaded: true, unavailableReason: null, ...overrides };
  const send = vi.spyOn(session, "send").mockResolvedValue();
  vi.mocked(useCopilot).mockReturnValue({ session, state, canChat: !state.unavailableReason,
    sessionOnly: false, panelId: "test-panel", hasSavedReport });
  render(<CopilotPanel />);
  return send;
}

describe("CopilotPanel", () => {
  it("offers product, career and study questions before a target role is selected", async () => {
    const send = renderPanel();
    expect(screen.getByRole("button", { name: /upload my résumé in CareerGPS/i })).toBeEnabled();
    expect(screen.getByRole("button", { name: /prepare for my first job interview/i })).toBeEnabled();
    const sql = screen.getByRole("button", { name: /practice SQL/i });
    await userEvent.click(sql);
    expect(send).toHaveBeenCalledWith(sql.textContent);
    expect(screen.queryByRole("button", { name: /from my saved résumé|based on my skill gap report/i })).toBeNull();
  });

  it("offers personal questions for the selected résumé and report alongside general help", () => {
    renderPanel({ resumeContext: { jobFamily: "ai_engineer", resumeId: "fake-resume", reportId: "fake-report" } }, true);
    expect(screen.getByText("Target role · AI Engineer")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /from my saved résumé/i })).toBeEnabled();
    expect(screen.getByRole("button", { name: /based on my skill gap report/i })).toBeEnabled();
    expect(screen.getByRole("button", { name: /practice SQL/i })).toBeEnabled();
  });

  it("offers résumé help while a selected analysis has no completed report", () => {
    renderPanel({ resumeContext: { jobFamily: "ai_engineer", resumeId: "fake-resume", reportId: "running" } });
    expect(screen.getByRole("button", { name: /from my saved résumé/i })).toBeEnabled();
    expect(screen.queryByRole("button", { name: /based on my skill gap report/i })).toBeNull();
  });

  it("explains a service outage and blocks both shortcuts and Enter even with a draft", async () => {
    const reason = "Copilot is currently unavailable. Please try again later.";
    const send = renderPanel({ draft: "Hello", unavailableReason: reason });
    expect(screen.getByText(reason)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /practice SQL/i })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Send message" })).toBeDisabled();
    await userEvent.click(screen.getByRole("textbox", { name: "Message CareerGPS Copilot" }));
    await userEvent.keyboard("{Enter}");
    expect(send).not.toHaveBeenCalled();
  });
});
