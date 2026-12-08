import assert from "node:assert/strict";
import { afterEach, it } from "node:test";

import { ApiError } from "./client.ts";
import {
  deleteSavedPlan, followSavedPlan, getSavedPlan, getSavedPlans, savedPlanBody, savePlan, setSavedPlanArchived,
} from "./saved-plans.ts";
import type { ActionPlan, ActionPlanItem, ActionPlanSuggestions, Resource } from "@/types/api";

const realFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = realFetch; });

function recordFetch(status = 200, body: unknown = {}) {
  const calls: { url: string; init: RequestInit }[] = [];
  globalThis.fetch = (async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    return new Response(status === 204 ? null : JSON.stringify(body), { status });
  }) as typeof fetch;
  return calls;
}

const sent = (init: RequestInit) => JSON.parse(String(init.body));

const entry = (resource_id: string, skill_ids: string[], reason = ""): ActionPlanItem =>
  ({ resource_id, skill_ids, reason, resource: { id: resource_id } as Resource });

const plan: ActionPlan = {
  strategy: "balanced",
  title: "SQL first, then dashboards",
  summary: "SQL is your biggest gap, so it comes first.",
  steps: [entry("sqlbolt", ["sql"], "Learn SQL first."), entry("tableau-course", ["data_visualization"])],
  alongside: [entry("uw-data-science-hub", ["data_analysis"])],
  covered_skill_ids: ["data_visualization", "sql", "data_analysis"],
  project_hours: null,
};
const suggestions: ActionPlanSuggestions = {
  job_family: "data_analyst", skill_gap_run_id: "11111111-1111-1111-1111-111111111111", mode: "selected",
  source: "agent", generated_at: "2026-12-08T10:00:00Z", plans: [plan], uncovered_skill_ids: ["statistics"],
};

it("builds the save request from a suggested plan, without the resource cards", () => {
  assert.deepEqual(savedPlanBody(suggestions, plan, ["sql", "statistics", "data_visualization", "data_analysis"]), {
    job_family: "data_analyst",
    title: "SQL first, then dashboards",
    summary: "SQL is your biggest gap, so it comes first.",
    mode: "selected",
    skill_ids: ["sql", "statistics", "data_visualization", "data_analysis"],
    source: "agent",
    skill_gap_run_id: "11111111-1111-1111-1111-111111111111",
    steps: [{ resource_id: "sqlbolt", skill_ids: ["sql"], reason: "Learn SQL first." },
      { resource_id: "tableau-course", skill_ids: ["data_visualization"], reason: "" }],
    alongside: [{ resource_id: "uw-data-science-hub", skill_ids: ["data_analysis"], reason: "" }],
  });
});

it("keeps every gap a step closes, and puts gaps missing from the ranking last", () => {
  const body = savedPlanBody(suggestions, { ...plan, covered_skill_ids: [] }, ["data_analysis"]);
  assert.deepEqual(body.skill_ids, ["data_analysis", "statistics", "sql", "data_visualization"]);
});

it("saves a plan with one POST", async () => {
  const calls = recordFetch(201, { saved_plan: { id: "p1" }, plan: { items: [] } });
  const body = savedPlanBody(suggestions, plan);
  assert.deepEqual(await savePlan(body), { saved_plan: { id: "p1" }, plan: { items: [] } });
  assert.ok(calls[0].url.endsWith("/plan/saved"));
  assert.equal(calls[0].init.method, "POST");
  assert.deepEqual(sent(calls[0].init), body);
});

it("lists a role's plans and reads one", async () => {
  const calls = recordFetch(200, { saved_plans: [] });
  await getSavedPlans("data_analyst");
  await getSavedPlan("p 1");
  assert.ok(calls[0].url.endsWith("/plan/saved?job_family=data_analyst"));
  assert.ok(calls[1].url.endsWith("/plan/saved/p%201"));
  assert.deepEqual([calls[0].init.method, calls[1].init.method], ["GET", "GET"]);
});

it("archives, follows and deletes by id", async () => {
  const calls = recordFetch(200, {});
  await setSavedPlanArchived("p1", true);
  await followSavedPlan("p1");
  const deletes = recordFetch(204);
  await deleteSavedPlan("p1");
  assert.equal(calls[0].init.method, "PATCH");
  assert.ok(calls[0].url.endsWith("/plan/saved/p1"));
  assert.deepEqual(sent(calls[0].init), { archived: true });
  assert.equal(calls[1].init.method, "POST");
  assert.ok(calls[1].url.endsWith("/plan/saved/p1/follow"));
  assert.equal(deletes[0].init.method, "DELETE");
  assert.ok(deletes[0].url.endsWith("/plan/saved/p1"));
});

it("passes the backend's detail on errors", async () => {
  recordFetch(409, { detail: "None of this plan's steps is available any more" });
  await assert.rejects(followSavedPlan("p1"), (error: unknown) =>
    error instanceof ApiError && error.status === 409 && error.detail === "None of this plan's steps is available any more");
});
