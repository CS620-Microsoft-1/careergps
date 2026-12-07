import { useState } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { GapPicker, MAX_PICKED_GAPS } from "@/components/plan/gap-picker";

const GAPS = ["sql", "dashboarding", "statistics", "python", "excel", "tableau", "power_bi", "etl", "spark", "r"];

/** The picker with real state, as the panel holds it. */
function renderPicker(initial: string[] = []) {
  const onBuild = vi.fn();
  const onDismiss = vi.fn();
  const changes: string[][] = [];
  function Harness() {
    const [picked, setPicked] = useState(initial);
    return <GapPicker gapOrder={GAPS} picked={picked} onBuild={onBuild} onDismiss={onDismiss}
      onChange={(next) => { changes.push(next); setPicked(next); }} />;
  }
  render(<Harness />);
  return { onBuild, onDismiss, changes };
}

const chip = (name: RegExp) => screen.getByRole("button", { name });

describe("GapPicker", () => {
  it("starts with nothing picked and Build plan disabled", () => {
    renderPicker();
    expect(screen.getAllByRole("button", { pressed: false })).toHaveLength(GAPS.length);
    expect(screen.getByRole("button", { name: "Build plan" })).toBeDisabled();
    expect(screen.getByText(`0 of ${MAX_PICKED_GAPS}`)).toBeInTheDocument();
    expect(chip(/top gap/)).toHaveAccessibleName(/^SQL/);
  });

  it("keeps picks in gap order, whatever the click order", async () => {
    const { changes, onBuild } = renderPicker();
    await userEvent.click(chip(/^Statistics/));
    await userEvent.click(chip(/^SQL/));
    expect(changes.at(-1)).toEqual(["sql", "statistics"]);
    expect(chip(/^SQL/)).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(screen.getByRole("button", { name: "Build plan" }));
    expect(onBuild).toHaveBeenCalledOnce();
  });

  it("toggles a pick off again with the keyboard", async () => {
    const { changes } = renderPicker(["sql"]);
    chip(/^SQL/).focus();
    await userEvent.keyboard("{Enter}");
    expect(changes.at(-1)).toEqual([]);
  });

  it("stops at the maximum, but a picked gap can still be removed", async () => {
    renderPicker(GAPS.slice(0, MAX_PICKED_GAPS));
    expect(screen.getByText(/the most one plan can focus on/)).toBeInTheDocument();
    expect(chip(/^spark/i)).toBeDisabled();
    expect(chip(/^SQL/)).toBeEnabled();
    await userEvent.click(chip(/^SQL/));
    expect(chip(/^spark/i)).toBeEnabled();
  });

  it("dismisses", async () => {
    const { onDismiss } = renderPicker();
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(onDismiss).toHaveBeenCalledOnce();
  });
});
