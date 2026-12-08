import { demandShare, evidenceLevel, EVIDENCE_LABELS, needsReview, orderPlan, rankGaps, resourcesForSkill, withoutTaken } from "./career.ts";
import { SKILL_LABELS } from "./skill-gap-labels.ts";
import type { JobFamily, PlanItem, Resource, ResourceType, SkillGapRun } from "../types/api";

const ROLE_NAMES: Record<JobFamily, string> = {
  software_engineer: "Software Engineer",
  data_analyst: "Data Analyst",
  ai_engineer: "AI Engineer",
};

const RESOURCE_NAMES: Record<ResourceType, string> = {
  project: "Project", school_course: "University course", online_course: "Online course",
  certification: "Certification", student_org: "Student organization",
};

const skillName = (id: string) => SKILL_LABELS[id] ?? id.replaceAll("_", " ");

export type RoadmapResource = {
  title: string;
  type: string;
  provider: string;
  meta: string;
  skills: string[];
  url: string | null;
};

export type CareerRoadmap = {
  role: string;
  date: string;
  match: number | null;
  unscoredCount: number;
  gaps: { name: string; evidence: string; demand: number }[];
  courses: RoadmapResource[];
  projects: RoadmapResource[];
  plan: { done: RoadmapResource[]; ahead: RoadmapResource[]; alongside: RoadmapResource[] };
};

type RoadmapInput = {
  family: JobFamily;
  run: SkillGapRun;
  resources: Resource[];
  items: PlanItem[];
  takenCourseIds?: ReadonlySet<string>;
  generatedAt?: Date;
};

function resourceSummary(resource: Resource, skills = resource.skills): RoadmapResource {
  return {
    title: resource.title, type: RESOURCE_NAMES[resource.type], provider: resource.provider,
    meta: resource.meta, skills: skills.map(skillName), url: resource.url,
  };
}

/** Build a shareable snapshot of the current role; never include résumé text, identity or internal IDs. */
export function buildCareerRoadmap({ family, run, resources, items, takenCourseIds = new Set(),
  generatedAt = new Date() }: RoadmapInput): CareerRoadmap {
  if (run.status !== "completed" || !run.report || run.job_family !== family || run.report.job_family !== family) {
    throw new Error("Complete the skill gap analysis for your selected role before exporting.");
  }

  const ranked = rankGaps(run.report);
  const topGaps = ranked.slice(0, 5);
  const gapIds = topGaps.map((gap) => gap.skill_id);
  const ordered = orderPlan(items, resources, ranked.map((gap) => gap.skill_id));
  const completed = new Set(ordered.done.map((step) => step.resource.id));
  const eligible = withoutTaken(resources, takenCourseIds).filter((resource) => !completed.has(resource.id));
  // Catalog suggestions use the same skill mapping as Resources. No Agent request is made.
  const candidates = new Map<string, Resource>();
  for (const id of gapIds) {
    for (const resource of resourcesForSkill(eligible, id)) {
      if (!candidates.has(resource.id)) candidates.set(resource.id, resource);
    }
  }
  const picks = [...candidates.values()];
  const summarize = (resource: Resource) => resourceSummary(resource, resource.skills.filter((id) => gapIds.includes(id)));
  const steps = (group: typeof ordered.ahead) => group.map(({ resource, skill }) => resourceSummary(resource, skill ? [skill] : []));

  return {
    role: ROLE_NAMES[family],
    date: generatedAt.toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" }),
    match: run.match?.score ?? null,
    unscoredCount: needsReview(run.report).length,
    gaps: topGaps.map((gap) => ({
      name: SKILL_LABELS[gap.skill_id] ?? gap.skill_name,
      evidence: EVIDENCE_LABELS[evidenceLevel(gap.resume_evidence_strength!)],
      demand: demandShare(gap),
    })),
    courses: picks.filter((r) => r.type === "school_course" || r.type === "online_course").slice(0, 5).map(summarize),
    projects: picks.filter((r) => r.type === "project").slice(0, 5).map(summarize),
    plan: { done: steps(ordered.done), ahead: steps(ordered.ahead), alongside: steps(ordered.alongside) },
  };
}
