"use client";

import { useState } from "react";
import { Archive, ArchiveRestore, Eye, ListPlus, LoaderCircle, MoreHorizontal, Trash2 } from "lucide-react";

import { usePlan } from "@/components/plan/plan-provider";
import { SavedPlanDetail } from "@/components/plan/saved-plan-detail";
import {
  AlertDialog, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Progress } from "@/components/ui/progress";
import { cn } from "@/lib/utils";
import type { SavedPlanStatus, SavedPlanSummary } from "@/types/api";

export const STATUS: Record<SavedPlanStatus, { label: string; variant: "default" | "brand" | "success" }> = {
  not_started: { label: "Not started", variant: "default" },
  in_progress: { label: "In progress", variant: "brand" },
  completed: { label: "Completed", variant: "success" },
};

const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? "" : "s"}`;

/** What the plan was built for: "Your top 8 gaps" or "2 chosen gaps". */
export function modeLabel(plan: Pick<SavedPlanSummary, "mode" | "skill_ids">) {
  const count = plan.skill_ids.length;
  return plan.mode === "selected" ? plural(count, "chosen gap") : count === 1 ? "Your top gap" : `Your top ${count} gaps`;
}

/** "Dec 8", with the year when it isn't this year. */
export function savedDate(iso: string, now = new Date()) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString(undefined, {
    month: "short", day: "numeric", ...(date.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}),
  });
}

/**
 * The role's saved plans as cards: title, status, what it was built for, progress and the date saved.
 * Archived plans are folded under "Archived". Hidden while there are none.
 */
export function SavedPlans() {
  const plan = usePlan();
  const [open, setOpen] = useState<SavedPlanSummary | null>(null);
  const [deleting, setDeleting] = useState<SavedPlanSummary | null>(null);
  const [notice, setNotice] = useState("");
  const { status, plans } = plan.savedPlans;

  if (status === "error" && !plans.length) {
    return <p role="alert" className="rounded-2xl bg-sunken p-5 text-sm text-muted-foreground">Your saved plans could not be loaded.</p>;
  }
  if (!plans.length) return null;
  const active = plans.filter((p) => !p.archived_at);
  const archived = plans.filter((p) => p.archived_at);

  const follow = async (saved: SavedPlanSummary) => {
    setNotice("");
    if (await plan.followSavedPlan(saved.id)) setNotice(`Added “${saved.title}” to your plan.`);
  };
  const archive = async (saved: SavedPlanSummary, value: boolean) => {
    setNotice("");
    if (await plan.archiveSavedPlan(saved.id, value)) setNotice(value ? `Archived “${saved.title}”.` : `Restored “${saved.title}”.`);
  };
  const confirmDelete = async () => {
    if (!deleting) return;
    const target = deleting;
    if (await plan.deleteSavedPlan(target.id)) {
      setNotice(`Deleted “${target.title}”. Its steps stay in your plan.`);
      setDeleting(null);
    }
  };
  const card = (saved: SavedPlanSummary) => <SavedPlanCard key={saved.id} plan={saved} onOpen={() => setOpen(saved)}
    onFollow={() => void follow(saved)} onArchive={(value) => void archive(saved, value)} onDelete={() => setDeleting(saved)} />;

  return (
    <section aria-labelledby="saved-plans" className="grid gap-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 id="saved-plans" className="text-section">Saved plans</h2>
        <p className="text-sm text-muted-foreground">Progress counts the steps you mark done on your plan. Add a saved plan to start it.</p>
      </div>
      <p role="status" className="text-sm text-muted-foreground empty:hidden">{notice}</p>
      {active.length > 0 && <ul aria-label="Saved plans" className="grid gap-4 md:grid-cols-2">{active.map(card)}</ul>}
      {archived.length > 0 && <details className="group">
        <summary className="min-h-9 cursor-pointer py-2 text-sm font-bold text-muted-foreground hover:text-foreground">
          Archived ({archived.length})
        </summary>
        <ul aria-label="Archived plans" className="mt-2 grid gap-4 md:grid-cols-2">{archived.map(card)}</ul>
      </details>}

      <SavedPlanDetail summary={open && plans.find((p) => p.id === open.id) || null} onClose={() => setOpen(null)} />

      <AlertDialog open={deleting !== null} onOpenChange={(value) => { if (!value) setDeleting(null); }}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle className="text-title font-bold">Delete “{deleting?.title}”?</AlertDialogTitle>
            <AlertDialogDescription className="text-left">
              The saved plan and its reasons are removed. Its steps stay in your plan, and done steps stay done.
            </AlertDialogDescription>
          </AlertDialogHeader>
          {plan.actionError && deleting && <p role="alert" className="text-sm text-destructive">{plan.actionError}</p>}
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <Button variant="destructive" disabled={deleting ? plan.savedPlanPending.has(deleting.id) : false}
              onClick={() => void confirmDelete()}>
              {deleting && plan.savedPlanPending.has(deleting.id) && <LoaderCircle data-icon="inline-start" className="motion-safe:animate-spin" />}
              Delete plan
            </Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  );
}

function SavedPlanCard({ plan: saved, onOpen, onFollow, onArchive, onDelete }: {
  plan: SavedPlanSummary; onOpen: () => void; onFollow: () => void; onArchive: (archived: boolean) => void;
  onDelete: () => void;
}) {
  const { savedPlanPending } = usePlan();
  const busy = savedPlanPending.has(saved.id);
  const status = STATUS[saved.status];
  const isArchived = Boolean(saved.archived_at);
  return (
    <li className={cn("relative grid gap-3 rounded-2xl border border-border bg-card p-5 shadow-card", isArchived && "border-dashed border-line-strong shadow-none")}>
      <div className="flex items-start gap-3">
        <h3 className="min-w-0 flex-1 text-title font-bold">
          {/* The whole card opens the plan; the menu sits above this link. */}
          <button type="button" onClick={onOpen} className="text-left after:absolute after:inset-0 after:rounded-2xl hover:underline">
            {saved.title}
          </button>
        </h3>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button size="icon-sm" variant="ghost" aria-label={`Actions for ${saved.title}`} disabled={busy} className="relative z-10">
              {busy ? <LoaderCircle className="motion-safe:animate-spin" /> : <MoreHorizontal />}
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="min-w-52">
            <DropdownMenuItem onSelect={onOpen}><Eye aria-hidden />Open</DropdownMenuItem>
            {!isArchived && <DropdownMenuItem onSelect={onFollow}><ListPlus aria-hidden />Add to my plan</DropdownMenuItem>}
            <DropdownMenuItem onSelect={() => onArchive(!isArchived)}>
              {isArchived ? <><ArchiveRestore aria-hidden />Restore</> : <><Archive aria-hidden />Archive</>}
            </DropdownMenuItem>
            <DropdownMenuItem variant="destructive" onSelect={onDelete}><Trash2 aria-hidden />Delete</DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant={status.variant}>{status.label}</Badge>
        {isArchived && <Badge variant="outline">Archived</Badge>}
        <span className="text-sm text-muted-foreground">{modeLabel(saved)}</span>
      </div>
      <div className="grid gap-1.5">
        <Progress value={saved.percent} aria-label={`${saved.title} progress`}
          indicatorClassName={saved.status === "completed" ? "bg-success" : undefined} />
        <p className="text-sm text-muted-foreground">
          <span className="font-mono font-medium text-foreground">{saved.percent}%</span> · {saved.done} of {plural(saved.total, "step")} done
        </p>
      </div>
      <p className="text-sm text-muted-foreground">Saved {savedDate(saved.saved_at)}</p>
    </li>
  );
}
