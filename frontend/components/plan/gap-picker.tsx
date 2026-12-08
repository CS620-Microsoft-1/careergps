"use client";

import { Route } from "lucide-react";

import { skillLabel } from "@/components/career/route-parts";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/** Matches the backend's limit (MAX_SELECTED_GAPS in app/schemas/action_plans.py). */
export const MAX_PICKED_GAPS = 8;

/**
 * The first view of a "Choose gaps" plan: the student picks 1..MAX_PICKED_GAPS of their gaps.
 * Chips look like the suggested plan's skill chips: solid when picked, dashed when not.
 * gapOrder: every gap, biggest first (rankGaps), so the numbers match the Gaps page.
 */
export function GapPicker({ gapOrder, picked, onChange, onBuild, onDismiss }: {
  gapOrder: string[];
  picked: string[];
  onChange: (picked: string[]) => void;
  onBuild: () => void;
  onDismiss: () => void;
}) {
  const chosen = new Set(picked);
  const full = picked.length >= MAX_PICKED_GAPS;
  // Kept in gap order, so the request and the summary read biggest gap first.
  const toggle = (skill: string) => onChange(gapOrder.filter((id) => id === skill ? !chosen.has(id) : chosen.has(id)));

  return (
    <div className="mt-6 grid gap-4">
      <p className="text-sm/6 text-muted-foreground" aria-live="polite">
        <span className="font-mono font-medium text-foreground">{picked.length} of {MAX_PICKED_GAPS}</span> picked
        {full && " · that’s the most one plan can focus on"}
      </p>
      <div>
        <p id="gap-picker" className="eyebrow mb-2">Your gaps, biggest first</p>
        <ul aria-labelledby="gap-picker" className="flex flex-wrap gap-2">
          {gapOrder.map((skill, index) => {
            const isPicked = chosen.has(skill);
            return (
              <li key={skill} className="max-w-full">
                <button type="button" aria-pressed={isPicked} disabled={!isPicked && full} onClick={() => toggle(skill)}
                  className={cn("flex min-h-9 max-w-full items-center gap-2 rounded-full py-1 pr-3.5 pl-1 text-left text-sm pressable",
                    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:opacity-50",
                    isPicked ? "bg-card shadow-card hover:bg-card-hover" : "border border-dashed border-line-strong text-muted-foreground enabled:hover:border-foreground enabled:hover:text-foreground")}>
                  <span aria-hidden className={cn("grid size-7 shrink-0 place-items-center rounded-full font-mono text-xs",
                    isPicked ? "bg-foreground text-background" : "border border-dashed border-line-strong")}>
                    {index + 1}
                  </span>
                  <span className="min-w-0">
                    <b className={cn(!isPicked && "font-medium")}>{skillLabel(skill)}</b>
                    {index === 0 && <span className="text-muted-foreground"> · top gap</span>}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      </div>

      <div className="mt-2 flex flex-wrap items-center justify-between gap-4 border-t border-border pt-5">
        <p className="min-w-0 basis-60 text-sm/6 text-muted-foreground">
          Pick up to {MAX_PICKED_GAPS} gaps. The plan closes them, biggest first.
        </p>
        <div className="flex flex-wrap gap-2">
          <Button variant="ghost" size="lg" onClick={onDismiss}>Dismiss</Button>
          <Button size="lg" onClick={onBuild} disabled={picked.length === 0}>
            <Route data-icon="inline-start" />Build plan
          </Button>
        </div>
      </div>
    </div>
  );
}
