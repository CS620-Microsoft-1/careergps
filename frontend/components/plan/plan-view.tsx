"use client";

import { useState } from "react";
import Link from "next/link";
import NumberFlow from "@number-flow/react";
import { ArrowRight, Check, ChevronDown, CircleCheck, Flag, ListChecks, LoaderCircle, Plus, RotateCcw, Route, X } from "lucide-react";
import { MotionConfig, motion } from "motion/react";

import {
  MatchRing,
  RESOURCE_TYPES,
  ROLE_NAMES,
  ResourceIcon,
  RoutePageHeader,
  numberTiming,
  skillLabel,
} from "@/components/career/route-parts";
import { usePlan } from "@/components/plan/plan-provider";
import { RoadmapExportButton } from "@/components/plan/roadmap-export-button";
import { SavedPlans } from "@/components/plan/saved-plans";
import { SuggestedPlan } from "@/components/plan/suggested-plan";
import { useSkillGapAnalysis } from "@/components/skill-gaps/skill-gap-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { orderPlan, rankGaps, type OrderedPlan, type PlanStep } from "@/lib/career";
import { cn } from "@/lib/utils";

/** How many of the biggest gaps the default suggested plan uses (backend: certifications/ranking.py MAX_GAPS). */
const TOP_GAPS = 8;

/** Steps moving to their new place. Strong ease-in-out: this is movement on screen, not an entrance. */
const STEP_MOVE = { duration: 0.28, ease: [0.77, 0, 0.175, 1] } as const;

export function PlanView() {
  const { family, run, snapshot, loaded, error, awaiting, submitting, restoring } = useSkillGapAnalysis();
  const plan = usePlan();
  const [view, setView] = useState<"flowchart" | "list">("flowchart");
  // The suggested plan is an add-on: closed until the student asks for it. "top": built from the biggest
  // gaps; "choose": the student picks the gaps first. One panel at a time.
  const [suggesting, setSuggesting] = useState<"top" | "choose" | null>(null);
  const planReady = loaded && Boolean(snapshot) && plan.status === "ready" && plan.family === family;
  // Suggestions require the latest completed analysis for this résumé and destination.
  const canSuggest = planReady && !awaiting && !submitting && !restoring
    && snapshot?.job_family === family && run?.status === "completed" && Boolean(run.report)
    && run.job_family === family && run.report?.job_family === family
    && run.resume_id === snapshot.resume_id && run.user_id === snapshot.user_id;
  const report = run?.status === "completed" ? run.report : null;
  const gaps = report ? rankGaps(report).map((gap) => gap.skill_id) : [];
  // Fewer gaps than the default plan's top TOP_GAPS: it covers them all, so the menu says so.
  const hasGaps = gaps.length > 0;
  const fewGaps = gaps.length < TOP_GAPS;
  // With one gap, choosing would give the same plan as the default.
  const canChoose = gaps.length > 1;
  const ordered = orderPlan(plan.items, plan.resources, gaps);
  const total = ordered.done.length + ordered.ahead.length + ordered.alongside.length;
  const next = ordered.ahead[0] ?? null;
  const role = ROLE_NAMES[family];

  return <>
    <RoutePageHeader title="What to do, in order"
      description={total ? `Built from the ${total} resources you saved. Biggest gaps first, then everything that builds on them.`
        : "Save resources and we’ll put them in the best order."}
      aside={<div className="flex flex-wrap items-center gap-3">
        <div role="group" aria-label="View" className="flex rounded-full bg-sunken p-1">
          {(["flowchart", "list"] as const).map((key) => (
            <button key={key} type="button" aria-pressed={view === key} onClick={() => setView(key)}
              className={cn("h-9 rounded-full px-4 text-sm font-bold text-muted-foreground capitalize transition-colors hover:text-foreground",
                view === key && "bg-card text-foreground shadow-card")}>{key}</button>
          ))}
        </div>
        <Button asChild variant="outline" size="lg"><Link href="/resources"><Plus data-icon="inline-start" />Add resources</Link></Button>
        <RoadmapExportButton key={`${family}:${run?.id ?? ""}`} />
        {planReady && <div className="grid gap-1.5">
          <DropdownMenu>
            <DropdownMenuTrigger asChild disabled={!canSuggest || !hasGaps}>
              <Button variant="outline" size="lg">
                <Route data-icon="inline-start" />Suggest a plan<ChevronDown data-icon="inline-end" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="min-w-64">
              <DropdownMenuItem onSelect={() => setSuggesting("top")}>
                <Route aria-hidden />
                <span className="grid">
                  <span className="font-bold">{fewGaps ? `All your gaps (${gaps.length})` : `Your top ${TOP_GAPS} gaps`}</span>
                  <span className="text-sm text-muted-foreground">
                    {fewGaps ? "A plan for every gap you have" : "A plan for your biggest gaps"}
                  </span>
                </span>
              </DropdownMenuItem>
              {canChoose && <DropdownMenuItem onSelect={() => setSuggesting("choose")}>
                <ListChecks aria-hidden />
                <span className="grid">
                  <span className="font-bold">Choose your gaps</span>
                  <span className="text-sm text-muted-foreground">Pick the ones to focus on</span>
                </span>
              </DropdownMenuItem>}
            </DropdownMenuContent>
          </DropdownMenu>
          {!canSuggest ? <Link href="/gaps" className="text-xs/5 text-muted-foreground link-inline">Complete skill gap analysis</Link>
            : !hasGaps && <p className="text-xs/5 text-muted-foreground">No gaps to plan for</p>}
        </div>}
      </div>} />

    {canSuggest && suggesting && <div className="mb-6">
      {/* Keyed by mode too, so switching panels starts the other one fresh. */}
      <SuggestedPlan key={`${family}:${suggesting}`} family={family} gapOrder={gaps} choose={suggesting === "choose"}
        onClose={() => setSuggesting(null)} />
    </div>}

    {!loaded || plan.status === "loading" ? <p role="status" className="flex items-center gap-2 text-muted-foreground"><LoaderCircle aria-hidden className="size-4 motion-safe:animate-spin" />Loading your plan…</p>
      // No snapshot because the profile couldn't be loaded, not because there's no résumé.
      : !snapshot && error ? <p role="alert" className="rounded-2xl bg-danger-soft p-6">{error}</p>
      : !snapshot ? <p className="rounded-2xl border border-border bg-card p-6">Upload your résumé first. <Link href="/onboarding" className="font-bold link-inline">Upload résumé</Link></p>
      : plan.status === "error" ? <p role="alert" className="rounded-2xl bg-danger-soft p-6">{plan.error}</p>
      // One layout for an empty and a filled plan, so Saved plans stays mounted (and keeps its notice) when
      // "Add to my plan" fills an empty plan or the last step is removed.
      : <div className="grid gap-6">
        {plan.actionError && <p role="alert" className="text-sm text-destructive">{plan.actionError}</p>}
        {total === 0 ? <div className="grid justify-items-center gap-3 rounded-2xl border border-border bg-card px-6 py-14 text-center">
        <h2 className="text-section">Your plan is empty</h2>
        <p className="max-w-md text-muted-foreground">Save a few courses, projects or clubs that close your gaps. We’ll order them so the biggest gap comes first.</p>
        <Button asChild size="lg" className="mt-2"><Link href={gaps[0] ? `/resources?gap=${gaps[0]}` : "/resources"}>Browse resources<ArrowRight data-icon="inline-end" /></Link></Button>
        {canSuggest && hasGaps && !suggesting && <p className="text-sm text-muted-foreground">
          <button type="button" onClick={() => setSuggesting("top")}
            className="min-h-9 link-inline hover:text-foreground">or let us suggest a plan</button>
          {canChoose && <>
            {", "}
            <button type="button" onClick={() => setSuggesting("choose")}
              className="min-h-9 link-inline hover:text-foreground">or choose the gaps to plan for</button>
          </>}
        </p>}
      </div>
        : <div className="grid gap-4 md:grid-cols-2">
          <div className="flex items-center gap-4 rounded-2xl border border-border bg-card px-6 py-5 shadow-card">
            <MatchRing value={ordered.done.length / total} size={52} stroke={6} label={null} reveal className="[&_p]:hidden" />
            <div><p className="font-mono text-xl font-medium"><NumberFlow value={ordered.done.length} {...numberTiming(280)} /> of <NumberFlow value={total} {...numberTiming(280)} /></p><p className="text-sm text-muted-foreground">steps done</p></div>
          </div>
          <div className="rounded-2xl border border-border bg-card px-6 py-5 shadow-card">
            <p className="eyebrow">Next turn</p>
            {next ? <>
              <p className="mt-1 font-bold">{next.resource.title}</p>
              <p className="text-sm text-muted-foreground">{next.skill ? `Closes ${skillLabel(next.skill)}` : RESOURCE_TYPES[next.resource.type].label}</p>
            </> : <p className="mt-1 font-bold">{ordered.alongside.length ? "Keep up your ongoing steps" : "Every saved step is done"}</p>}
          </div>
        </div>}

        {/* Saved plans stay reachable even after every step was removed. */}
        <SavedPlans />

        {total > 0 && <>
        <MotionConfig reducedMotion="user" transition={STEP_MOVE}>
          {view === "flowchart" ? <Flowchart ordered={ordered} role={role} /> : <PlanList ordered={ordered} />}
        </MotionConfig>

        <div className="grid gap-4 md:grid-cols-2">
          <section aria-labelledby="why" className="rounded-2xl bg-sunken p-6">
            <h2 id="why" className="text-title">How we ordered this</h2>
            <p className="mt-2 text-sm/6 text-muted-foreground">
              {next?.skill ? `${skillLabel(next.skill)} is the biggest gap you saved a step for, so it comes first. ` : ""}
              After that, steps follow your gap ranking. Within one gap, projects and courses come before the
              certifications they prepare you for. A suggested plan added with “Add all to my plan” keeps its
              order, and so does a saved plan added with “Add to my plan”.
              Clubs and meetups run alongside everything else.
            </p>
          </section>
          <section aria-labelledby="change" className="rounded-2xl border border-border bg-card p-6 shadow-card">
            <h2 id="change" className="text-title">Want a different order?</h2>
            <p className="mt-2 text-sm/6 text-muted-foreground">Mark steps done as you go, or remove the ones you won’t do. Save others from Resources and they slot in by gap.</p>
            <Link href="/resources" className="mt-3 inline-block font-bold link-inline">Manage saved resources</Link>
          </section>
        </div>
        </>}
      </div>}
  </>;
}

function Flowchart({ ordered, role }: { ordered: OrderedPlan; role: string }) {
  const [next, ...later] = ordered.ahead;
  const nodes: { step: PlanStep; state: "done" | "next" | "ahead"; label: string }[] = [
    ...ordered.done.map((step) => ({ step, state: "done" as const, label: `Done · ${shortDate(step.item.done_at)}` })),
    ...(next ? [{ step: next, state: "next" as const, label: "Now" }] : []),
    ...later.map((step, index) => ({ step, state: "ahead" as const, label: `Step ${ordered.done.length + index + 2}` })),
  ];
  return (
    <section aria-labelledby="chart" className="rounded-2xl border border-border bg-card p-6 shadow-card sm:p-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h2 id="chart" className="text-section">Your route, step by step</h2>
        <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted-foreground">
          <span className="inline-flex items-center gap-2"><span aria-hidden className="w-6 border-t-2 border-foreground" />Done</span>
          <span className="inline-flex items-center gap-2"><span aria-hidden className="w-6 border-t-2 border-dashed border-line-strong" />Ahead</span>
          <span className="inline-flex items-center gap-2"><span aria-hidden className="size-3.5 rounded-sm border border-dashed border-line-strong" />Runs alongside</span>
        </p>
      </div>

      <div className="mt-8 grid gap-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,0.85fr)]">
        <div>
          <p className="eyebrow mb-4 sm:ml-24">Main path</p>
          <ol className="grid">
            {nodes.map(({ step, state, label }, index) => (
              // layoutId, not just layout: a finished alongside step moves here from the other column.
              <motion.li key={step.resource.id} layout="position" layoutId={`plan-step-${step.resource.id}`} className="grid sm:grid-cols-[6rem_minmax(0,1fr)]">
                <span className={cn("hidden pt-5 pr-4 text-right font-mono text-sm sm:block", state === "next" ? "font-sans font-bold" : "text-muted-foreground")}>{label}</span>
                <div>
                  {index > 0 && <Connector solid={state === "done"} />}
                  <PlanNode step={step} state={state} label={label} />
                </div>
              </motion.li>
            ))}
            <motion.li layout="position" className="grid sm:grid-cols-[6rem_minmax(0,1fr)]">
              <span className="hidden pt-5 pr-4 text-right font-mono text-sm text-muted-foreground sm:block">Goal</span>
              <div>
                {nodes.length > 0 && <Connector solid={false} />}
                <div className="flex items-center gap-4 rounded-xl bg-deep px-6 py-5 text-deep-foreground">
                  <Flag aria-hidden className="size-5 shrink-0 text-accent" />
                  <div><p className="text-title">Destination: {role}</p><p className="text-sm text-deep-muted">Ready to apply for {role.toLowerCase()} roles</p></div>
                </div>
              </div>
            </motion.li>
          </ol>
        </div>

        <div>
          <p className="eyebrow mb-4">Alongside</p>
          {ordered.alongside.length ? <ul className="grid gap-4">
            {ordered.alongside.map((step) => <motion.li key={step.resource.id} layout="position" layoutId={`plan-step-${step.resource.id}`}><PlanNode step={step} state="alongside" label="Alongside" /></motion.li>)}
            <motion.li layout="position" className="text-sm text-muted-foreground">Keep going weekly while you work through the main path.</motion.li>
          </ul> : <p className="rounded-xl border border-dashed border-line-strong p-5 text-sm text-muted-foreground">
            Clubs and meetups you save run here, next to the main path. <Link href="/resources" className="font-bold text-foreground link-inline">Find one</Link>
          </p>}
        </div>
      </div>
    </section>
  );
}

function Connector({ solid }: { solid: boolean }) {
  return <div aria-hidden className="flex h-10 justify-center">
    <span className={cn("h-full border-l-2", solid ? "border-foreground" : "border-dashed border-line-strong")} />
  </div>;
}

function PlanNode({ step, state, label }: { step: PlanStep; state: "done" | "next" | "ahead" | "alongside"; label: string }) {
  const plan = usePlan();
  const { resource } = step;
  const busy = plan.pending.has(resource.id);
  const kind = RESOURCE_TYPES[resource.type].label;
  const closes = step.skill ? `closes ${skillLabel(step.skill)}` : "";
  return (
    <div className={cn("group/node relative rounded-xl p-5",
      state === "done" && "bg-sunken",
      state === "next" && "border-2 border-foreground bg-card",
      state === "ahead" && "border border-border bg-card",
      state === "alongside" && "border border-dashed border-line-strong bg-card")}>
      <p className="sr-only sm:hidden">{label}</p>
      <div className="flex items-start gap-3">
        {state === "done" ? <CircleCheck aria-hidden className={cn("mt-0.5 size-5 shrink-0 text-success", plan.justCompleted === resource.id && "entrance-pop")} />
          : state !== "next" && <ResourceIcon type={resource.type} className="size-8 bg-sunken" />}
        <div className="min-w-0 flex-1">
          {state === "next" && <div className="mb-2 flex flex-wrap items-center gap-2">
            <Badge variant="brand">Next turn</Badge><span className="eyebrow">{kind} · {resource.meta}</span>
          </div>}
          <p className={cn("font-bold", state === "next" && "text-[1.375rem]/8")}>{resource.title}</p>
          <p className="text-sm text-muted-foreground">{state === "next" ? (step.skill ? <>Closes <b className="text-foreground">{skillLabel(step.skill)}</b></> : kind)
            : [kind, state === "done" ? "" : resource.meta, closes].filter(Boolean).join(" · ")}</p>
        </div>
        {state !== "next" && <Button size="icon-xs" variant="ghost" aria-label={`Remove ${resource.title} from plan`} disabled={busy}
          onClick={() => void plan.remove(resource.id)} className="text-muted-foreground hover:text-foreground"><X /></Button>}
      </div>
      <div className={cn("flex flex-wrap gap-2", state === "next" ? "mt-5" : "mt-3 sm:ml-11")}>
        {state === "next" && resource.url && <Button asChild>
          <a href={resource.url} target="_blank" rel="noreferrer">Start this step<ArrowRight data-icon="inline-end" /></a>
        </Button>}
        {state === "done"
          ? <Button size="xs" variant="raised" disabled={busy} onClick={() => void plan.setStatus(resource.id, "saved")}><RotateCcw data-icon="inline-start" />Not done</Button>
          : <Button size={state === "next" ? "default" : "xs"} variant={state === "next" ? "outline" : "secondary"} disabled={busy}
            onClick={() => void plan.setStatus(resource.id, "done")}>
            {busy ? <LoaderCircle data-icon="inline-start" className="motion-safe:animate-spin" /> : <Check data-icon="inline-start" />}Mark done
          </Button>}
        {state === "next" && <Button variant="ghost" disabled={busy} onClick={() => void plan.remove(resource.id)}>Remove</Button>}
      </div>
    </div>
  );
}

function PlanList({ ordered }: { ordered: OrderedPlan }) {
  const plan = usePlan();
  const rows = [...ordered.ahead, ...ordered.alongside, ...ordered.done];
  return (
    <section aria-label="Plan steps" className="rounded-2xl border border-border bg-card shadow-card">
      <ol className="divide-y divide-border">
        {rows.map((step) => {
          const done = step.item.status === "done";
          const busy = plan.pending.has(step.resource.id);
          return (
            <motion.li key={step.resource.id} layout="position" className="flex flex-wrap items-center gap-3 px-5 py-4 sm:px-6">
              <input type="checkbox" checked={done} disabled={busy} aria-label={`${step.resource.title} done`}
                onChange={() => void plan.setStatus(step.resource.id, done ? "saved" : "done")}
                className="size-5 shrink-0 accent-foreground" />
              <div className="min-w-0 flex-1 basis-56">
                <p className={cn("font-bold", done && "text-muted-foreground line-through")}>{step.resource.title}</p>
                <p className="text-sm text-muted-foreground">
                  {[RESOURCE_TYPES[step.resource.type].label, step.resource.alongside ? "alongside" : "",
                    step.skill ? `closes ${skillLabel(step.skill)}` : ""].filter(Boolean).join(" · ")}
                </p>
              </div>
              {step.resource.url && <Button asChild size="sm" variant="secondary"><a href={step.resource.url} target="_blank" rel="noreferrer">Open</a></Button>}
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => void plan.remove(step.resource.id)}>Remove</Button>
            </motion.li>
          );
        })}
      </ol>
    </section>
  );
}

function shortDate(iso: string | null) {
  const date = iso ? new Date(iso) : null;
  return date && !Number.isNaN(date.getTime()) ? date.toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "";
}
