import type { Page, Route } from "@playwright/test";

import { actionPlanSuggestions, destinations, market, planItem, resources, resume, run, user } from "../../test/fixtures";
import type {
  CertificationRecommendations,
  JobFamily,
  OnlineCourseRecommendations,
  Plan,
  PlanItem,
  ProjectRecommendations,
  Resource,
  ResumeCourseMatches,
  ResumeSummary,
  SavedPlanCreate,
  SavedPlanDetail,
  SavedPlanSummary,
  TakenCourse,
  TakenCourseList,
} from "../../types/api";

/** Where the app sends API calls; the same default as lib/api/client.ts. */
export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/+$/, "");

type Call = { method: string; path: string; body: unknown };
/** json: a JSON body; lines: an NDJSON body, one JSON value per line (a streaming endpoint). */
type Reply = { status: number; json?: unknown; lines?: unknown[] };

type Options = {
  planItems?: PlanItem[];
  /** What GET /resources lists; the shared fixtures when left out. */
  resources?: Resource[];
  /** Certification ids POST /certifications/recommendations picks; none when left out. */
  certificationPicks?: string[];
  /** School course ids the student has already marked taken. */
  takenCourses?: string[];
  /** School course ids GET /me/courses/resume-matches finds in the résumé. */
  resumeCourseMatches?: string[];
  /** Status DELETE /me answers with: 204 (deleted) when left out. The real account is never touched. */
  deleteAccountStatus?: number;
  /** Saved action plans that exist when the page loads, oldest first. */
  savedPlans?: SeededPlan[];
};

/** A saved plan as stored: the request it was saved from, when, and whether it is archived. */
export type SeededPlan = { body: SavedPlanCreate; id?: string; saved_at?: string; archived_at?: string | null };
type StoredPlan = Required<SeededPlan>;

const takenCourse = (course_id: string): TakenCourse => ({ course_id, source: "manual", created_at: "2026-10-02T00:00:00Z" });

/**
 * Answers every FastAPI call from the browser with the shared fixtures, so the end-to-end tests
 * don't need the backend, the database or Azure. Supabase sign-in stays real.
 * Plan items and taken courses live in memory for the test, so a change shows up when they are loaded again.
 */
export async function mockApi(page: Page, options: Options = {}) {
  const items = [...(options.planItems ?? [])];
  const listed = options.resources ?? resources;
  const taken = new Set(options.takenCourses ?? []);
  const savedPlans: StoredPlan[] = (options.savedPlans ?? []).map((seed, index) => ({
    id: `saved-${index + 1}`, saved_at: `2026-12-0${Math.min(index + 1, 9)}T15:00:00Z`, archived_at: null, ...seed,
  }));
  let held: Promise<void> = Promise.resolve();
  const calls: Call[] = [];
  const basePath = new URL(API_URL).pathname.replace(/\/+$/, "");

  /** Like plans.apply_order: steps get 1..N, every other item loses its position, done items stay done. */
  const applyOrder = (steps: string[], alongside: string[]) => {
    const kept: PlanItem[] = items.map((i) => ({ ...i, position: null }));
    for (const id of [...steps, ...alongside]) {
      if (!kept.some((i) => i.resource_id === id)) kept.push(planItem(id, "saved"));
    }
    for (const i of kept) i.position = steps.includes(i.resource_id) ? steps.indexOf(i.resource_id) + 1 : null;
    items.splice(0, items.length, ...kept);
  };
  const ids = (plan: StoredPlan) => [...plan.body.steps, ...plan.body.alongside].map((item) => item.resource_id);
  /** Like saved_plans.progress: only resources still listed count; done comes from the plan items. */
  const summarize = (plan: StoredPlan): SavedPlanSummary => {
    const counted = ids(plan).filter((id) => listed.some((r) => r.id === id));
    const done = counted.filter((id) => items.some((i) => i.resource_id === id && i.status === "done")).length;
    const total = counted.length;
    const { job_family, title, summary, mode, skill_ids, source } = plan.body;
    return { job_family, title, summary, mode, skill_ids, source, id: plan.id, saved_at: plan.saved_at, archived_at: plan.archived_at, done, total,
      percent: total ? Math.round((done * 100) / total) : 0,
      status: done === 0 ? "not_started" : done === total ? "completed" : "in_progress" };
  };
  const findPlan = (id: string) => savedPlans.find((plan) => plan.id === decodeURIComponent(id));

  const reply = (method: string, path: string, query: URLSearchParams, body: unknown): Reply => {
    const family = (query.get("job_family") ?? "data_analyst") as JobFamily;
    const ok = (json?: unknown) => ({ status: 200, json });
    const notFound = (detail: string) => ({ status: 404, json: { detail } });
    let match: RegExpMatchArray | null;

    if (method === "GET" && path === "/health/db") return ok({ status: "ok", database: "connected" });
    if (method === "GET" && path === "/me") return ok({ user });
    if (method === "PATCH" && path === "/me") return ok({ ...user, ...(body as object) });
    if (method === "DELETE" && path === "/me") {
      const status = options.deleteAccountStatus ?? 204;
      return status === 204 ? { status } : { status, json: { detail: "We couldn't delete your account. Try again." } };
    }
    if (method === "GET" && path === "/me/resume") return ok(resume);
    if (method === "GET" && path === "/me/destinations") return ok(destinations);
    if (method === "GET" && path === "/me/resumes") {
      return ok([{ id: resume.id, label: null, original_filename: resume.original_filename, file_type: resume.file_type,
        created_at: resume.created_at, destinations: ["data_analyst"] }] satisfies ResumeSummary[]);
    }
    if (method === "GET" && path === "/skill-gaps/runs/latest") {
      return family === run.job_family ? ok(run) : notFound("No analysis for this role yet.");
    }
    if (method === "GET" && path === `/skill-gaps/runs/${run.id}`) return ok(run);
    if (method === "GET" && (match = path.match(/^\/skill-gaps\/market\/(\w+)$/))) {
      return ok({ ...market, job_family: match[1] as JobFamily });
    }
    if (method === "GET" && path === "/resources") return ok({ job_family: family, resources: listed });
    if (method === "GET" && path === "/me/courses") {
      return ok({ courses: [...taken].map(takenCourse) } satisfies TakenCourseList);
    }
    if (method === "GET" && path === "/me/courses/resume-matches") {
      return ok({ course_ids: options.resumeCourseMatches ?? [] } satisfies ResumeCourseMatches);
    }
    if (method === "PUT" && (match = path.match(/^\/me\/courses\/([^/]+)$/))) {
      const id = decodeURIComponent(match[1]);
      taken.add(id);
      return ok(takenCourse(id));
    }
    if (method === "DELETE" && (match = path.match(/^\/me\/courses\/([^/]+)$/))) {
      taken.delete(decodeURIComponent(match[1]));
      return { status: 204 };
    }
    if (method === "GET" && path === "/plan") return ok({ job_family: family, items } satisfies Plan);
    if (method === "PUT" && (match = path.match(/^\/plan\/items\/(.+)$/))) {
      const { status } = body as { status: PlanItem["status"] };
      const previous = items.find((i) => i.resource_id === decodeURIComponent(match![1]));
      // Like the backend: an item keeps its position.
      const item = { ...planItem(decodeURIComponent(match[1]), status), position: previous?.position ?? null };
      items.splice(0, items.length, ...items.filter((i) => i.resource_id !== item.resource_id), item);
      return ok(item);
    }
    if (method === "PUT" && path === "/plan/suggested") {
      // Like the backend: steps get 1..N, every other item loses its position, done items stay done.
      const { steps, alongside } = body as { steps: string[]; alongside: string[] };
      applyOrder(steps, alongside);
      return ok({ job_family: family, items } satisfies Plan);
    }
    if (method === "POST" && path === "/plan/saved") {
      const created: StoredPlan = { body: body as SavedPlanCreate, id: `saved-${savedPlans.length + 1}`,
        saved_at: new Date().toISOString(), archived_at: null };
      savedPlans.push(created);
      applyOrder(created.body.steps.map((i) => i.resource_id), created.body.alongside.map((i) => i.resource_id));
      return { status: 201, json: { saved_plan: summarize(created),
        plan: { job_family: created.body.job_family, items } satisfies Plan } };
    }
    if (method === "GET" && path === "/plan/saved") {
      const mine = savedPlans.filter((plan) => plan.body.job_family === family)
        .sort((a, b) => b.saved_at.localeCompare(a.saved_at));
      return ok({ job_family: family, saved_plans: mine.map(summarize) });
    }
    if ((match = path.match(/^\/plan\/saved\/([^/]+)(\/follow)?$/))) {
      const plan = findPlan(match[1]);
      if (!plan) return notFound("Saved plan not found");
      if (method === "GET" && !match[2]) {
        const detail = (item: SavedPlanCreate["steps"][number]) => {
          const resource = listed.find((r) => r.id === item.resource_id) ?? null;
          return { ...item, resource,
            done: items.some((i) => i.resource_id === item.resource_id && i.status === "done") };
        };
        return ok({ ...summarize(plan), skill_gap_run_id: plan.body.skill_gap_run_id,
          steps: plan.body.steps.map(detail), alongside: plan.body.alongside.map(detail) } satisfies SavedPlanDetail);
      }
      if (method === "PATCH" && !match[2]) {
        const { archived } = body as { archived: boolean };
        plan.archived_at = archived ? (plan.archived_at ?? new Date().toISOString()) : null;
        return ok(summarize(plan));
      }
      if (method === "POST" && match[2]) {
        applyOrder(plan.body.steps.map((i) => i.resource_id), plan.body.alongside.map((i) => i.resource_id));
        return ok({ job_family: plan.body.job_family, items } satisfies Plan);
      }
      if (method === "DELETE" && !match[2]) {
        savedPlans.splice(savedPlans.indexOf(plan), 1);
        return { status: 204 };
      }
    }
    if (method === "DELETE" && (match = path.match(/^\/plan\/items\/(.+)$/))) {
      const id = decodeURIComponent(match[1]);
      items.splice(0, items.length, ...items.filter((i) => i.resource_id !== id));
      return { status: 204 };
    }
    if (method === "POST" && path === "/certifications/recommendations") {
      return ok({ job_family: family, skill_gap_run_id: run.id, generated_at: run.created_at,
        recommendations: (options.certificationPicks ?? []).map((certification_id) => ({ certification_id, skill_ids: [] })),
      } satisfies CertificationRecommendations);
    }
    if (method === "POST" && path === "/resources/online-courses/from-skill-gap") {
      return ok({ recommendations: [] } satisfies OnlineCourseRecommendations);
    }
    if (method === "POST" && path === "/action-plans/suggestions") return ok(actionPlanSuggestions);
    if (method === "POST" && path === "/action-plans/suggestions/stream") {
      return { status: 200, lines: [
        { type: "stage", stage: "gaps", gaps: [{ skill_id: "sql", skill_name: "SQL" },
          { skill_id: "dashboarding", skill_name: "Dashboard development" }] },
        { type: "stage", stage: "candidates", counts: { project: 1, online_course: 2, student_org: 1 },
          samples: listed.map((resource) => ({ title: resource.title, type: resource.type })) },
        { type: "stage", stage: "agent" },
        { type: "stage", stage: "checking" },
        { type: "result", suggestions: actionPlanSuggestions },
      ] };
    }
    if (method === "POST" && path === "/resources/projects/from-skill-gap") {
      return ok({ source: "rules", recommendations: [], no_match_reason: null } satisfies ProjectRecommendations);
    }
    return notFound(`No mock for ${method} ${path}`);
  };

  await page.route((url) => url.href.startsWith(`${API_URL}/`), async (route: Route) => {
    const request = route.request();
    // The app calls the API cross-origin with an Authorization header, so answer CORS too.
    const headers = {
      "access-control-allow-origin": (await request.headerValue("origin")) ?? "*",
      "access-control-allow-headers": "authorization, content-type",
      "access-control-allow-methods": "GET, POST, PUT, PATCH, DELETE, OPTIONS",
    };
    if (request.method() === "OPTIONS") return route.fulfill({ status: 204, headers });

    const url = new URL(request.url());
    const path = url.pathname.slice(basePath.length);
    const body = request.postData() ? request.postDataJSON() : undefined;
    calls.push({ method: request.method(), path, body });
    // Recorded above, answered only once a test that is holding course saves lets go.
    if (request.method() === "PUT" && path.startsWith("/me/courses/")) await held;
    const { status, json, lines } = reply(request.method(), path, url.searchParams, body);
    if (lines) {
      return route.fulfill({ status, headers: { ...headers, "content-type": "application/x-ndjson" },
        body: lines.map((line) => JSON.stringify(line)).join("\n") + "\n" });
    }
    return json === undefined ? route.fulfill({ status, headers }) : route.fulfill({ status, headers, json });
  });

  /** Keep PUT /me/courses/{id} unanswered until the returned function is called. */
  const holdCourseSaves = () => {
    let release = () => {};
    held = new Promise<void>((resolve) => { release = resolve; });
    return release;
  };

  return { items, calls, taken, holdCourseSaves };
}
