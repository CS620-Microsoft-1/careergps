"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { useTakenCourses } from "@/components/plan/taken-courses-provider";
import { useSkillGapAnalysis } from "@/components/skill-gaps/skill-gap-provider";
import { errorMessage } from "@/lib/api/client";
import { getPlan, getResources, removePlanItem, saveSuggestedPlan, setPlanItem } from "@/lib/api/resources";
import {
  deleteSavedPlan as deleteSavedPlanRequest, followSavedPlan as followSavedPlanRequest, getSavedPlans,
  savePlan as createSavedPlan, setSavedPlanArchived,
} from "@/lib/api/saved-plans";
import type { JobFamily, PlanItem, PlanStatus, Resource, SavedPlanCreate, SavedPlanSummary } from "@/types/api";

type PlanState = {
  family: JobFamily | null;
  status: "idle" | "loading" | "ready" | "error";
  resources: Resource[];
  items: PlanItem[];
  error?: string;
};
/** The role's saved plans, loaded on their own so a failure never hides the plan itself. */
type SavedPlansState = {
  family: JobFamily | null;
  status: "idle" | "loading" | "ready" | "error";
  plans: SavedPlanSummary[];
};
type PlanContextValue = PlanState & {
  /** resource_id → its saved item, for quick lookups in cards. */
  saved: Map<string, PlanItem>;
  /** Resource ids with a save or removal in flight. */
  pending: Set<string>;
  /** The step marked done a moment ago, so only its check animates and not every done step on load. */
  justCompleted: string | null;
  /** The resource saved a moment ago, so only its save button confirms it. */
  justSaved: string | null;
  setStatus: (resourceId: string, status: PlanStatus) => Promise<void>;
  remove: (resourceId: string) => Promise<void>;
  toggleSaved: (resourceId: string) => Promise<void>;
  /**
   * "Add all to my plan" from a suggested plan: one request that saves every item, orders the steps 1..N and
   * clears older positions. Creates no saved plan. Resolves false (with actionError set) when it fails;
   * nothing is saved then.
   */
  addSuggested: (plan: SuggestedEntries) => Promise<boolean>;
  /**
   * "Save plan" from a suggested plan: keeps it as a saved plan only; the plan's items are unchanged.
   * Resolves false (with actionError set) when it fails.
   */
  savePlan: (body: SavedPlanCreate) => Promise<boolean>;
  /** Saved plans for the role, newest first (archived ones included), with their status and progress. */
  savedPlans: SavedPlansState;
  /** Reload the saved plans, e.g. after a step's done state changed their progress. */
  refreshSavedPlans: () => Promise<void>;
  /** Saved plan ids with an archive, follow or delete in flight. */
  savedPlanPending: Set<string>;
  /** Archive a saved plan (shown under Archived) or restore it. Resolves false (actionError set) on failure. */
  archiveSavedPlan: (id: string, archived: boolean) => Promise<boolean>;
  /** "Add to my plan": add a saved plan's steps to the plan in its order; the plan's items reorder. */
  followSavedPlan: (id: string) => Promise<boolean>;
  /** Delete a saved plan only; its resources stay in the plan. */
  deleteSavedPlan: (id: string) => Promise<boolean>;
  actionError?: string;
};

/** A suggested plan's resource ids: main-path steps in order, then alongside items. */
export type SuggestedEntries = { steps: string[]; alongside: string[] };

const PlanContext = createContext<PlanContextValue | null>(null);

/** Long enough for an icon's entrance to finish. */
const JUST_CHANGED_MS = 400;

/** Resources and saved plan items for the selected role, shared by every page that shows them. */
export function PlanProvider({ children }: { children: React.ReactNode }) {
  const { snapshot, family } = useSkillGapAnalysis();
  const activeFamily = snapshot ? family : null;
  const [state, setState] = useState<PlanState>({ family: null, status: "idle", resources: [], items: [] });
  const [pending, setPending] = useState<Set<string>>(new Set());
  const [actionError, setActionError] = useState<string>();
  const { noteTaken } = useTakenCourses();
  const [justCompleted, setJustCompleted] = useState<string | null>(null);
  const [justSaved, setJustSaved] = useState<string | null>(null);
  const [savedPlans, setSavedPlans] = useState<SavedPlansState>({ family: null, status: "idle", plans: [] });
  const [savedPlanPending, setSavedPlanPending] = useState<Set<string>>(new Set());

  useEffect(() => {
    if (!activeFamily) return;
    let active = true;
    void Promise.resolve().then(async () => {
      if (!active) return;
      setState({ family: activeFamily, status: "loading", resources: [], items: [] });
      try {
        const [resources, plan] = await Promise.all([getResources(activeFamily), getPlan(activeFamily)]);
        if (active) setState({ family: activeFamily, status: "ready", resources: resources.resources, items: plan.items });
      } catch (error) {
        if (active) setState({ family: activeFamily, status: "error", resources: [], items: [],
          error: errorMessage(error, "Resources could not be loaded.") });
      }
    });
    return () => { active = false; };
  }, [activeFamily]);

  const loadSavedPlans = useCallback(async (family: JobFamily, isActive: () => boolean = () => true) => {
    try {
      const list = await getSavedPlans(family);
      if (isActive()) setSavedPlans({ family, status: "ready", plans: list.saved_plans });
    } catch {
      // Keep what was shown; the Saved plans section says it couldn't load only when there is nothing.
      if (isActive()) setSavedPlans((current) => current.family === family && current.status === "ready" ? current
        : { family, status: "error", plans: [] });
    }
  }, []);

  useEffect(() => {
    if (!activeFamily) return;
    let active = true;
    void Promise.resolve().then(() => {
      if (!active) return;
      setSavedPlans({ family: activeFamily, status: "loading", plans: [] });
      return loadSavedPlans(activeFamily, () => active);
    });
    return () => { active = false; };
  }, [activeFamily, loadSavedPlans]);

  const refreshSavedPlans = useCallback(async () => {
    if (activeFamily) await loadSavedPlans(activeFamily);
  }, [activeFamily, loadSavedPlans]);

  const track = useCallback(async (resourceId: string, work: () => Promise<void>) => {
    setPending((current) => new Set(current).add(resourceId));
    setActionError(undefined);
    try {
      await work();
    } catch (error) {
      setActionError(errorMessage(error, "Your plan could not be updated. Try again."));
    } finally {
      setPending((current) => {
        const next = new Set(current);
        next.delete(resourceId);
        return next;
      });
    }
  }, []);

  const setStatus = useCallback((resourceId: string, status: PlanStatus) => track(resourceId, async () => {
    if (!state.family) return;
    const wasDone = state.items.some((i) => i.resource_id === resourceId && i.status === "done");
    const item = await setPlanItem(state.family, resourceId, status);
    setState((current) => current.family !== state.family ? current
      : { ...current, items: [...current.items.filter((i) => i.resource_id !== resourceId), item] });
    // The backend records a school course marked done as taken.
    if (status === "done" && state.resources.some((r) => r.id === resourceId && r.type === "school_course")) {
      noteTaken(resourceId);
    }
    // Done state is shared by every saved plan, so their progress may have changed.
    if (status === "done" || wasDone) void refreshSavedPlans();
    const flag = status === "done" ? setJustCompleted : setJustSaved;
    flag(resourceId);
    // Cleared so coming back to the page later doesn't replay it.
    setTimeout(() => flag((current) => current === resourceId ? null : current), JUST_CHANGED_MS);
  }), [noteTaken, refreshSavedPlans, state.family, state.items, state.resources, track]);

  const remove = useCallback((resourceId: string) => track(resourceId, async () => {
    if (!state.family) return;
    const wasDone = state.items.some((i) => i.resource_id === resourceId && i.status === "done");
    await removePlanItem(state.family, resourceId);
    setState((current) => current.family !== state.family ? current
      : { ...current, items: current.items.filter((i) => i.resource_id !== resourceId) });
    // A removed done step no longer counts as done in the saved plans that have it.
    if (wasDone) void refreshSavedPlans();
  }), [refreshSavedPlans, state.family, state.items, track]);

  const saved = useMemo(() => new Map(state.items.map((item) => [item.resource_id, item])), [state.items]);

  const addSuggested = useCallback(async ({ steps, alongside }: SuggestedEntries) => {
    const family = state.family;
    if (!family) return false;
    const ids = [...steps, ...alongside];
    setPending((current) => new Set([...current, ...ids]));
    setActionError(undefined);
    try {
      // The backend returns the whole plan, since older items' positions change too.
      const plan = await saveSuggestedPlan(family, steps, alongside);
      setState((current) => current.family !== family ? current : { ...current, items: plan.items });
      // Done steps a saved plan shares are unchanged, so no saved plan's progress moves.
      return true;
    } catch (error) {
      setActionError(errorMessage(error, "The suggested plan could not be added. Try again."));
      return false;
    } finally {
      setPending((current) => {
        const next = new Set(current);
        ids.forEach((id) => next.delete(id));
        return next;
      });
    }
  }, [state.family]);
  /** Runs one saved-plan action with its id marked pending; false (with actionError set) when it fails. */
  const trackSavedPlan = useCallback(async (id: string, fallback: string, work: () => Promise<void>) => {
    setSavedPlanPending((current) => new Set(current).add(id));
    setActionError(undefined);
    try {
      await work();
      return true;
    } catch (error) {
      setActionError(errorMessage(error, fallback));
      return false;
    } finally {
      setSavedPlanPending((current) => {
        const next = new Set(current);
        next.delete(id);
        return next;
      });
    }
  }, []);

  const replaceSavedPlan = useCallback((updated: SavedPlanSummary) => setSavedPlans((current) =>
    current.family !== updated.job_family ? current
      : { ...current, plans: current.plans.map((p) => p.id === updated.id ? updated : p) }), []);

  const archiveSavedPlan = useCallback((id: string, archived: boolean) => trackSavedPlan(id,
    archived ? "The plan could not be archived. Try again." : "The plan could not be restored. Try again.",
    async () => replaceSavedPlan(await setSavedPlanArchived(id, archived))), [replaceSavedPlan, trackSavedPlan]);

  const followSavedPlan = useCallback((id: string) => trackSavedPlan(id,
    "The plan's order could not be applied. Try again.", async () => {
      const plan = await followSavedPlanRequest(id);
      setState((current) => current.family !== plan.job_family ? current : { ...current, items: plan.items });
    }), [trackSavedPlan]);

  const deleteSavedPlan = useCallback((id: string) => trackSavedPlan(id,
    "The plan could not be deleted. Try again.", async () => {
      await deleteSavedPlanRequest(id);
      setSavedPlans((current) => ({ ...current, plans: current.plans.filter((p) => p.id !== id) }));
    }), [trackSavedPlan]);

  const savePlan = useCallback(async (body: SavedPlanCreate) => {
    const family = state.family;
    if (!family || body.job_family !== family) return false;
    setActionError(undefined);
    try {
      const created = await createSavedPlan(body);
      setSavedPlans((current) => current.family !== family ? current
        : { family, status: "ready", plans: [created, ...current.plans.filter((p) => p.id !== created.id)] });
      return true;
    } catch (error) {
      setActionError(errorMessage(error, "The plan could not be saved. Try again."));
      return false;
    }
  }, [state.family]);

  const toggleSaved = useCallback(
    (resourceId: string) => saved.has(resourceId) ? remove(resourceId) : setStatus(resourceId, "saved"),
    [remove, saved, setStatus],
  );

  const currentSavedPlans = savedPlans.family === activeFamily ? savedPlans
    : { family: activeFamily, status: activeFamily ? "loading" as const : "idle" as const, plans: [] };
  const current = state.family === activeFamily ? state
    : { family: activeFamily, status: activeFamily ? "loading" as const : "idle" as const, resources: [], items: [] };
  return (
    <PlanContext value={{ ...current, saved: current === state ? saved : new Map(), pending, justCompleted, justSaved, setStatus, remove,
      toggleSaved, addSuggested, savePlan, savedPlans: currentSavedPlans, refreshSavedPlans, savedPlanPending, archiveSavedPlan,
      followSavedPlan, deleteSavedPlan, actionError }}>
      {children}
    </PlanContext>
  );
}

export function usePlan() {
  const value = useContext(PlanContext);
  if (!value) throw new Error("usePlan must be inside PlanProvider");
  return value;
}
