"use client";

import { useEffect, useState } from "react";
import { CircleCheck, Circle, LoaderCircle } from "lucide-react";

import { RESOURCE_TYPES, ResourceIcon, skillLabel } from "@/components/career/route-parts";
import { ResourceDetails } from "@/components/plan/suggested-plan";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { errorMessage } from "@/lib/api/client";
import { getSavedPlan } from "@/lib/api/saved-plans";
import { cn } from "@/lib/utils";
import type { SavedPlanDetail as Detail, SavedPlanItem, SavedPlanSummary } from "@/types/api";

type State = { status: "loading" } | { status: "ready"; detail: Detail } | { status: "error"; message: string };

/**
 * One saved plan in a side panel: its summary, then the steps in order with the mentor's reasons and whether
 * each is done. Read-only: steps are marked done on the main plan, so there is one place to do it.
 * summary: the card that was opened; the panel loads the rest when it opens.
 */
export function SavedPlanDetail({ summary, onClose }: { summary: SavedPlanSummary | null; onClose: () => void }) {
  return (
    <Sheet open={summary !== null} onOpenChange={(open) => { if (!open) onClose(); }}>
      <SheetContent side="right" className="overflow-y-auto sm:max-w-xl">
        {summary && <DetailBody key={summary.id} summary={summary} />}
      </SheetContent>
    </Sheet>
  );
}

function DetailBody({ summary }: { summary: SavedPlanSummary }) {
  const [state, setState] = useState<State>({ status: "loading" });

  useEffect(() => {
    let active = true;
    getSavedPlan(summary.id)
      .then((detail) => { if (active) setState({ status: "ready", detail }); })
      .catch((error: unknown) => {
        if (active) setState({ status: "error", message: errorMessage(error, "This plan could not be loaded.") });
      });
    return () => { active = false; };
  }, [summary.id]);

  // One block that doesn't shrink: the sheet is a flex column, and its children would otherwise be squeezed
  // to the screen's height instead of scrolling.
  return <div className="shrink-0">
    <SheetHeader className="gap-2 p-6 pr-14">
      <p className="eyebrow">Saved plan</p>
      <SheetTitle className="text-section">{summary.title}</SheetTitle>
      {summary.summary && <SheetDescription className="text-base text-muted-foreground">{summary.summary}</SheetDescription>}
      <p className="text-sm text-muted-foreground">
        <span className="font-mono">{summary.percent}%</span> done · {summary.done} of {summary.total} steps
      </p>
    </SheetHeader>

    <div className="grid gap-8 px-6 pb-8">
      {state.status === "loading" && <p role="status" className="flex items-center gap-2 text-muted-foreground">
        <LoaderCircle aria-hidden className="size-4 motion-safe:animate-spin" />Loading the steps…
      </p>}
      {state.status === "error" && <p role="alert" className="rounded-xl bg-danger-soft px-4 py-3">{state.message}</p>}
      {state.status === "ready" && <>
        <div>
          <p id="saved-plan-steps" className="eyebrow mb-3">Main path, in order</p>
          <ol aria-labelledby="saved-plan-steps" className="grid gap-2">
            {state.detail.steps.map((item, index) => <Step key={item.resource_id} item={item} label={`Step ${index + 1}`} />)}
          </ol>
        </div>
        {state.detail.alongside.length > 0 && <div>
          <p id="saved-plan-alongside" className="eyebrow mb-3">Alongside</p>
          <ul aria-labelledby="saved-plan-alongside" className="grid gap-2">
            {state.detail.alongside.map((item) => <Step key={item.resource_id} item={item} label="Alongside" />)}
          </ul>
        </div>}
        <p className="text-sm text-muted-foreground">Mark steps done on your plan; every saved plan with that step counts it.</p>
      </>}
    </div>
  </div>;
}

function Step({ item, label }: { item: SavedPlanItem; label: string }) {
  const { resource } = item;
  const closes = item.skill_ids.map(skillLabel).join(", ");
  return (
    <li className={cn("rounded-xl border border-border p-4", item.done && "bg-sunken")}>
      <div className="flex items-start gap-3">
        {resource ? <ResourceIcon type={resource.type} className="size-8 bg-sunken" />
          : <span aria-hidden className="size-8 shrink-0" />}
        <div className="min-w-0 flex-1">
          <p className="eyebrow">{label}{resource ? ` · ${RESOURCE_TYPES[resource.type].label}` : ""}</p>
          <p className={cn("font-bold", !resource && "text-muted-foreground")}>
            {resource ? resource.title : "No longer available"}
          </p>
          {resource && <ResourceDetails resource={resource} />}
          {closes && <p className="mt-1 text-sm text-muted-foreground">Closes {closes}</p>}
          {item.reason && <p className="mt-2 text-sm/6">{item.reason}</p>}
        </div>
        {resource && (item.done
          ? <span className="inline-flex shrink-0 items-center gap-1 text-sm font-bold text-success"><CircleCheck aria-hidden className="size-4" />Done</span>
          : <span className="inline-flex shrink-0 items-center gap-1 text-sm text-muted-foreground"><Circle aria-hidden className="size-4" />To do</span>)}
      </div>
    </li>
  );
}
