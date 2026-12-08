// Relative import (not "@/"), so node --test can load this file.
import { apiDelete, apiGet, apiPatch, apiPost } from "./client.ts";
import type {
  ActionPlan, ActionPlanItem, ActionPlanSuggestions, JobFamily, Plan, SavedPlanCreate, SavedPlanDetail,
  SavedPlanList, SavedPlanSummary,
} from "@/types/api";

// backend: app/api/routes/saved_plans.py

const path = (id: string) => `/plan/saved/${encodeURIComponent(id)}`;

const item = ({ resource_id, skill_ids, reason }: ActionPlanItem) => ({ resource_id, skill_ids, reason });

/**
 * The save request for one suggested plan. skill_ids are the gaps it was built for (the ones it covers
 * and the ones nothing could cover), in gapOrder, the student's gap ranking; gaps missing from it go last.
 */
export function savedPlanBody(suggestions: ActionPlanSuggestions, plan: ActionPlan, gapOrder: string[] = []): SavedPlanCreate {
  const targeted = new Set([...plan.covered_skill_ids, ...suggestions.uncovered_skill_ids,
    ...[...plan.steps, ...plan.alongside].flatMap((entry) => entry.skill_ids)]);
  const rank = (skillId: string) => {
    const index = gapOrder.indexOf(skillId);
    return index === -1 ? gapOrder.length : index;
  };
  return {
    job_family: suggestions.job_family,
    title: plan.title,
    summary: plan.summary,
    mode: suggestions.mode,
    // A stable sort keeps the backend's order among gaps gapOrder doesn't know.
    skill_ids: [...targeted].sort((a, b) => rank(a) - rank(b)),
    source: suggestions.source,
    skill_gap_run_id: suggestions.skill_gap_run_id,
    steps: plan.steps.map(item),
    alongside: plan.alongside.map(item),
  };
}

/** Save a suggested plan as a snapshot only; the student's plan is unchanged ("Add all" adds the steps). */
export function savePlan(body: SavedPlanCreate) {
  return apiPost<SavedPlanSummary>("/plan/saved", { json: body });
}

/** The role's saved plans, newest first, archived ones included (archived_at set). */
export function getSavedPlans(family: JobFamily) {
  return apiGet<SavedPlanList>(`/plan/saved?job_family=${encodeURIComponent(family)}`);
}

/** One saved plan with its steps in order, their reasons, resource cards and done state. */
export function getSavedPlan(id: string) {
  return apiGet<SavedPlanDetail>(path(id));
}

export function setSavedPlanArchived(id: string, archived: boolean) {
  return apiPatch<SavedPlanSummary>(path(id), { json: { archived } });
}

/** Add this plan's steps to the student's plan in its order ("Add to my plan"). Returns the whole plan. */
export function followSavedPlan(id: string) {
  return apiPost<Plan>(`${path(id)}/follow`);
}

/** Delete the snapshot only; its resources stay in the plan. */
export function deleteSavedPlan(id: string) {
  return apiDelete(path(id));
}
