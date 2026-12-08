"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import Link from "next/link";
import { Bookmark, Check, ChevronDown, CircleCheck, ListChecks, LoaderCircle, Plus, RotateCcw, X } from "lucide-react";

import { RESOURCE_TYPES, ResourceIcon, skillLabel } from "@/components/career/route-parts";
import { type SuggestedEntries, usePlan } from "@/components/plan/plan-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { GapPicker } from "@/components/plan/gap-picker";
import { PlanBuilding } from "@/components/plan/plan-building";
import { streamActionPlanSuggestions } from "@/lib/api/action-plans";
import { errorMessage } from "@/lib/api/client";
import { savedPlanBody } from "@/lib/api/saved-plans";
import { cn } from "@/lib/utils";
import type { ActionPlan, ActionPlanBuildStage, ActionPlanItem, ActionPlanSuggestions, JobFamily, Resource } from "@/types/api";

type State =
  | { status: "choosing" }
  | { status: "loading"; stages: ActionPlanBuildStage[] }
  | { status: "ready"; suggestions: ActionPlanSuggestions }
  | { status: "error"; message: string };

const names = (skillIds: string[]) => skillIds.map(skillLabel).join(", ");
/** A stagger delay, applied only when motion is allowed (see the motion-safe:[animation-delay] classes). */
const delay = (ms: number) => ({ "--delay": `${ms}ms` }) as React.CSSProperties;
const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? "" : "s"}`;

/** "Add all" keeps the plan's order; a card added on its own slots in by gap like any saved resource. */
const entriesFor = (plan: ActionPlan): SuggestedEntries => ({
  steps: plan.steps.map((item) => item.resource_id),
  alongside: plan.alongside.map((item) => item.resource_id),
});

/**
 * An optional suggested plan on the Action plan page. It asks the backend once when it opens; nothing changes
 * until the student acts. Two separate actions: "Save plan" keeps it under Saved plans (title, summary, steps
 * with their reasons) and leaves the plan as it is; "Add all to my plan" adds its steps to the plan in its
 * order and saves no plan. A card added on its own slots in by gap like any saved resource.
 * gapOrder: the student's gaps, biggest first (rankGaps), to order the skills strip.
 * choose: the student first picks the gaps (GapPicker), and the plan is built for those only.
 */
export function SuggestedPlan({ family, gapOrder, onClose, choose = false }: {
  family: JobFamily; gapOrder: string[]; onClose: () => void; choose?: boolean;
}) {
  const plan = usePlan();
  const [state, setState] = useState<State>(choose ? { status: "choosing" } : { status: "loading", stages: [] });
  const [picked, setPicked] = useState<string[]>([]);
  const [busy, setBusy] = useState<"saving" | "adding" | null>(null);
  // The suggestion that was saved; a new one (Change gaps, Try again) can be saved again.
  const [savedFor, setSavedFor] = useState<ActionPlanSuggestions | null>(null);
  const controller = useRef<AbortController | null>(null);

  const load = useCallback((skillIds?: string[]) => {
    controller.current?.abort();
    const current = new AbortController();
    controller.current = current;
    setState({ status: "loading", stages: [] });
    const onStage = (stage: ActionPlanBuildStage) => {
      if (!current.signal.aborted) {
        setState((previous) => previous.status === "loading" ? { ...previous, stages: [...previous.stages, stage] } : previous);
      }
    };
    const options = skillIds ? { mode: "selected" as const, skillIds } : {};
    streamActionPlanSuggestions(family, onStage, { ...options, signal: current.signal })
      .then((suggestions) => { if (!current.signal.aborted) setState({ status: "ready", suggestions }); })
      .catch((error: unknown) => {
        if (!current.signal.aborted) {
          setState({ status: "error", message: errorMessage(error, "A plan could not be suggested. Try again.") });
        }
      });
  }, [family]);

  useEffect(() => {
    // Started after mount, not during render; a cancel or unmount aborts the request.
    // A "choose" panel waits for the student's picks instead.
    if (!choose) void Promise.resolve().then(() => load());
    return () => controller.current?.abort();
  }, [load, choose]);

  const build = () => load(choose ? picked : undefined);
  // Back to the picker with the same picks.
  const changeGaps = () => {
    controller.current?.abort();
    setState({ status: "choosing" });
  };
  const cancel = () => {
    if (choose) return changeGaps();
    controller.current?.abort();
    onClose();
  };

  const suggested = state.status === "ready" ? state.suggestions.plans[0] ?? null : null;

  const entries = suggested ? entriesFor(suggested) : null;
  const allInPlan = Boolean(entries) && [...entries!.steps, ...entries!.alongside].every((id) => plan.saved.has(id));
  const saved = state.status === "ready" && savedFor === state.suggestions;

  // Saving keeps the panel open, so the student can still add the steps. It works even when every resource is
  // already in the plan: the saved plan keeps its own title, order and reasons.
  const save = async () => {
    if (!suggested || state.status !== "ready") return;
    setBusy("saving");
    const ok = await plan.savePlan(savedPlanBody(state.suggestions, suggested, gapOrder));
    setBusy(null);
    if (ok) setSavedFor(state.suggestions);
  };
  // Adding closes the panel, so the plan underneath shows the new order.
  const addAll = async () => {
    if (!entries) return;
    setBusy("adding");
    const ok = await plan.addSuggested(entries);
    setBusy(null);
    if (ok) onClose();
  };

  return (
    <section aria-labelledby="suggested-plan" className="rounded-2xl border border-border bg-card p-5 shadow-card sm:p-8">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="eyebrow">Suggested plan</p>
          <h2 id="suggested-plan" className="mt-1 text-section">
            {suggested ? suggested.title : state.status === "choosing" ? "Choose the gaps to plan for"
              : choose ? "A plan for the gaps you chose" : "A plan for your biggest gaps"}
          </h2>
          {suggested && <p className="mt-2 max-w-3xl text-muted-foreground">{suggested.summary}</p>}
        </div>
        <Button size="icon-sm" variant="ghost" aria-label="Close suggested plan" onClick={() => { controller.current?.abort(); onClose(); }}><X /></Button>
      </div>

      {state.status === "choosing" && <GapPicker gapOrder={gapOrder} picked={picked} onChange={setPicked}
        onBuild={build} onDismiss={onClose} />}

      {state.status === "loading" && <PlanBuilding stages={state.stages} onCancel={cancel} />}

      {state.status === "error" && <div className="mt-6 grid justify-items-start gap-3">
        <p role="alert" className="rounded-xl bg-danger-soft px-4 py-3">{state.message}</p>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={build}><RotateCcw data-icon="inline-start" />Try again</Button>
          {choose && <Button variant="ghost" onClick={changeGaps}><ListChecks data-icon="inline-start" />Change gaps</Button>}
        </div>
      </div>}

      {state.status === "ready" && !suggested && <p className="mt-6 rounded-xl bg-sunken px-4 py-3 text-muted-foreground">
        {state.suggestions.uncovered_skill_ids.length
          ? `No resource closes ${names(state.suggestions.uncovered_skill_ids)} yet, so there is nothing to suggest.`
          : "You have no gaps left to plan for. Nice work."}
      </p>}

      {suggested && state.status === "ready" && <>
        <SkillsHighlight plan={suggested} uncovered={state.suggestions.uncovered_skill_ids} gapOrder={gapOrder} chosen={choose} />
        {plan.actionError && <p role="alert" className="mt-4 text-sm text-destructive">{plan.actionError}</p>}
        {/* One column: the main path, then what runs alongside it. */}
        <div className="mt-8 grid gap-8">
          <div>
            <p id="suggested-steps" className="eyebrow mb-3">Main path, in order</p>
            <ol aria-labelledby="suggested-steps" className="grid gap-2">
              {suggested.steps.map((item, index) => (
                <SuggestedItem key={item.resource_id} item={item} step={index + 1} order={index} full={index === 0} />
              ))}
            </ol>
          </div>
          {suggested.alongside.length > 0 && <div>
            <p id="suggested-alongside" className="eyebrow mb-3">Alongside</p>
            <ul aria-labelledby="suggested-alongside" className="grid gap-2">
              {suggested.alongside.map((item, index) => (
                <SuggestedItem key={item.resource_id} item={item} order={suggested.steps.length + index} />
              ))}
            </ul>
          </div>}
        </div>

        <div className="mt-6 flex flex-wrap items-center justify-between gap-4 border-t border-border pt-5">
          <p className="min-w-0 basis-60 text-sm/6 text-muted-foreground">
            {state.suggestions.source === "rules" ? "Built from your gap ranking."
              : "Save it for later, or add the steps to your plan now."}
          </p>
          <div className="flex flex-wrap gap-2">
            {choose && <Button variant="ghost" size="lg" onClick={changeGaps} disabled={busy !== null}>
              <ListChecks data-icon="inline-start" />Change gaps
            </Button>}
            <Button variant="ghost" size="lg" onClick={onClose} disabled={busy !== null}>Dismiss</Button>
            <Button variant="outline" size="lg" onClick={() => void save()} disabled={busy !== null || saved}>
              {busy === "saving" ? <LoaderCircle data-icon="inline-start" className="motion-safe:animate-spin" />
                : saved ? <Check data-icon="inline-start" /> : <Bookmark data-icon="inline-start" />}
              {busy === "saving" ? "Saving…" : saved ? "Saved" : "Save plan"}
            </Button>
            <Button size="lg" onClick={() => void addAll()} disabled={busy !== null || allInPlan}>
              {busy === "adding" ? <LoaderCircle data-icon="inline-start" className="motion-safe:animate-spin" />
                : allInPlan ? <Check data-icon="inline-start" /> : <Plus data-icon="inline-start" />}
              {allInPlan ? "All in your plan" : "Add all to my plan"}
            </Button>
          </div>
        </div>
      </>}
    </section>
  );
}

/**
 * The plan's headline: which gaps it closes, in the student's gap order, and how much work it is.
 * Every number is counted from the plan's items or computed by the backend; none comes from the Agent.
 * chosen: the plan is for the gaps the student picked, so it counts those, not all their gaps.
 */
function SkillsHighlight({ plan, uncovered, gapOrder, chosen = false }: {
  plan: ActionPlan; uncovered: string[]; gapOrder: string[]; chosen?: boolean;
}) {
  const rank = (skill: string) => {
    const index = gapOrder.indexOf(skill);
    return index < 0 ? Number.POSITIVE_INFINITY : index;
  };
  const skills = [...new Set([...plan.covered_skill_ids, ...uncovered])].sort((a, b) => rank(a) - rank(b));
  const onMainPath = (skill: string) => plan.steps.some((item) => item.skill_ids.includes(skill));
  const covered = new Set(plan.covered_skill_ids);
  // All the student's gaps, as the Gaps page counts them; the plan targets only the biggest ones.
  // A chosen plan's backend gaps are exactly the picks (covered + uncovered).
  const allGaps = chosen ? skills.length : Math.max(gapOrder.length, skills.length);
  const others = allGaps - skills.length;
  const stats = [
    { value: `${covered.size} of ${allGaps}`, label: chosen ? "chosen gaps covered" : "gaps covered" },
    { value: plural(plan.steps.length, "step"), label: plan.alongside.length ? `+ ${plan.alongside.length} alongside` : "" },
    ...(plan.project_hours !== null ? [{ value: `≈ ${plan.project_hours} h`, label: "of project work" }] : []),
  ];

  return (
    <div className="entrance-settle mt-6 grid gap-4">
      {/* One line of figures; it wraps between figures, never inside one. */}
      <p className="text-sm/6 text-muted-foreground">
        {stats.map((stat, index) => (
          <span key={stat.value}>
            {index > 0 && " · "}
            <span className="whitespace-nowrap">
              <span className="font-mono font-medium text-foreground">{stat.value}</span>{stat.label && ` ${stat.label}`}
            </span>
          </span>
        ))}
      </p>
      <div>
        <p id="suggested-skills" className="eyebrow mb-2">Skills this plan builds</p>
        <ul aria-labelledby="suggested-skills" className="flex flex-wrap gap-2">
          {skills.map((skill, index) => {
            const isCovered = covered.has(skill);
            const order = rank(skill);
            const detail = !isCovered ? "not covered yet" : onMainPath(skill) ? "" : "alongside";
            return (
              <li key={skill} style={delay(150 + index * 60)}
                className={cn("entrance-pop motion-safe:[animation-delay:var(--delay)] flex min-h-9 max-w-full items-center gap-2 rounded-full py-1 pr-3.5 pl-1 text-sm",
                !isCovered ? "border border-dashed border-line-strong text-muted-foreground"
                  : "bg-card")}>
                <span aria-hidden className={cn("grid size-7 shrink-0 place-items-center rounded-full font-mono text-xs",
                  isCovered ? "bg-foreground text-background" : "border border-dashed border-line-strong")}>
                  {Number.isFinite(order) ? order + 1 : "·"}
                </span>
                <span className="min-w-0">
                  <b className={cn(!isCovered && "font-medium")}>{skillLabel(skill)}</b>
                  <span className="text-muted-foreground">{[order === 0 && " · top gap", detail && ` · ${detail}`]}</span>
                </span>
              </li>
            );
          })}
        </ul>
        {others > 0 && <p className="mt-3 text-sm text-muted-foreground">
          This plan focuses on your {plural(skills.length, "biggest gap")}. The other {others} {others === 1 ? "is" : "are"} on
          the <Link href="/gaps" className="font-bold text-foreground underline underline-offset-4">Gaps page</Link>.
        </p>}
      </div>
    </div>
  );
}

/** Numbers ("20 h", "$59/mo …") are monospaced; words ("Self-paced", "Free") stay in the body font. */
const hasNumber = (text: string) => /\d/.test(text);

/**
 * Provider, then time · cost · level, always in that order so cards compare at a glance. A detail a type
 * doesn't have is skipped.
 */
export function ResourceDetails({ resource }: { resource: Resource }) {
  const parts = [
    resource.provider && { key: "provider", text: resource.provider, mono: false },
    resource.time && { key: "time", text: resource.time, mono: hasNumber(resource.time) },
    resource.cost && { key: "cost", text: resource.cost, mono: hasNumber(resource.cost) },
    resource.level && { key: "level", text: resource.level, mono: false },
  ].filter((part): part is { key: string; text: string; mono: boolean } => Boolean(part));
  if (!parts.length) return null;
  return (
    <p className="text-sm text-muted-foreground">
      {parts.map((part, index) => (
        <span key={part.key}>{index > 0 && " · "}<span className={cn(part.mono && "font-mono")}>{part.text}</span></span>
      ))}
    </p>
  );
}

/** Delay between cards sliding in when the plan arrives, so it reads as the plan being laid out. */
const REVEAL_STAGGER_MS = 70;

/**
 * One suggested resource. full: the first step, shown as a card with its skills and reason. The rest are
 * one line each; "Why" opens the same skills and reason, so no explanation is lost.
 * step: the step number on the main path; none for alongside items. order: its place in the reveal.
 */
function SuggestedItem({ item, step, order, full = false }: {
  item: ActionPlanItem; step?: number; order: number; full?: boolean;
}) {
  const { resource } = item;
  const [open, setOpen] = useState(false);
  const whyId = useId();
  const title = (
    <p className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
      <span className="font-bold">{step && <span className="sr-only">Step {step}: </span>}{resource.title}</span>
      <Badge>{RESOURCE_TYPES[resource.type].label}</Badge>
    </p>
  );
  const why = <>
    <p className="text-sm">Closes <b>{names(item.skill_ids)}</b></p>
    {/* Lime marks only the one next step (step 1); everything else stays neutral. */}
    {item.reason && <p className={cn("mt-2 rounded-lg px-3 py-2 text-sm/6", full ? "bg-accent" : "bg-sunken")}>{item.reason}</p>}
  </>;
  return (
    <li className={cn("entrance-rise motion-safe:[animation-delay:var(--delay)]", step && "grid grid-cols-[1.25rem_minmax(0,1fr)] gap-2 sm:grid-cols-[2rem_minmax(0,1fr)] sm:gap-3")}
      style={delay(order * REVEAL_STAGGER_MS)}>
      {step && <span aria-hidden className={cn("text-right font-mono text-sm text-muted-foreground", full ? "pt-4" : "pt-3.5")}>{step}</span>}
      <div className={cn("rounded-xl bg-card", full ? "p-4" : "px-4 py-2.5",
        step ? "border border-border" : "border border-dashed border-line-strong")}>
        {full ? <>
          <div className="flex items-start gap-3">
            <ResourceIcon type={resource.type} className="size-8 bg-sunken" />
            <div className="min-w-0 flex-1">{title}<ResourceDetails resource={resource} /></div>
          </div>
          <div className="mt-3">{why}</div>
          <div className="mt-3 flex justify-end"><AddButton item={item} /></div>
        </> : <>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <div className="min-w-0 flex-1 basis-56">{title}<ResourceDetails resource={resource} /></div>
            {/* Wraps under the title on narrow cards and stays right-aligned, never past the card edge. */}
            <div className="ml-auto flex flex-wrap items-center justify-end gap-1">
              <Button type="button" size="sm" variant="ghost" aria-expanded={open} aria-controls={whyId}
                onClick={() => setOpen((value) => !value)}>
                Why<span className="sr-only">: {resource.title}</span>
                <ChevronDown data-icon="inline-end" className={cn("motion-safe:transition-transform", open && "rotate-180")} />
              </Button>
              <AddButton item={item} />
            </div>
          </div>
          <div id={whyId} hidden={!open} className="mt-2 border-t border-border pt-3 pb-1">{why}</div>
        </>}
      </div>
    </li>
  );
}

/** Add to plan, as a toggle: a card added on its own slots in by gap, like any saved resource. */
function AddButton({ item }: { item: ActionPlanItem }) {
  const plan = usePlan();
  const saved = plan.saved.get(item.resource_id);
  const busy = plan.pending.has(item.resource_id);
  if (saved?.status === "done") {
    return <span className="inline-flex h-9 items-center gap-1.5 text-sm font-bold text-success"><CircleCheck aria-hidden className="size-4" />Done</span>;
  }
  return (
    <Button type="button" size="sm" variant={saved ? "secondary" : "outline"} aria-pressed={Boolean(saved)}
      disabled={busy} onClick={() => void plan.toggleSaved(item.resource_id)}>
      {busy ? <LoaderCircle data-icon="inline-start" className="motion-safe:animate-spin" />
        : saved ? <Check data-icon="inline-start" /> : <Plus data-icon="inline-start" />}
      {saved ? "In your plan" : "Add to plan"}<span className="sr-only">: {item.resource.title}</span>
    </Button>
  );
}
