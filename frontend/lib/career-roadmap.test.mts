import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { buildCareerRoadmap } from "./career-roadmap.ts";
import { buildRoadmapPdfHtml } from "./career-roadmap-pdf.ts";
import { planItem, report, resources, run, user } from "../test/fixtures.ts";
import type { CoreSkillResult, Resource, SkillGapRun } from "../types/api";

const generatedAt = new Date(2026, 11, 1, 12);
const input = { family: "data_analyst" as const, run, resources, items: [], generatedAt };

describe("buildCareerRoadmap", () => {
  it("exports the current match and ranked gaps, excluding strengths and unscored skills", () => {
    const roadmap = buildCareerRoadmap(input);
    assert.equal(roadmap.role, "Data Analyst");
    assert.equal(roadmap.date, "December 1, 2026");
    assert.equal(roadmap.match, 0.42);
    assert.equal(roadmap.unscoredCount, 1);
    assert.deepEqual(roadmap.gaps, [
      { name: "SQL", evidence: "Listed only", demand: 0.7 },
      { name: "Dashboard development", evidence: "Some evidence", demand: 0.3 },
    ]);
  });

  it("keeps plan order and distinguishes completed, upcoming and alongside activities", () => {
    const roadmap = buildCareerRoadmap({ ...input, items: [
      planItem("dashboard-course"), planItem("sql-course", "done"), planItem("sql-project"),
      planItem("data-club"), planItem("missing-resource"),
    ] });
    assert.deepEqual(roadmap.plan.done.map((r) => r.title), ["SQL for Data Analysis"]);
    assert.deepEqual(roadmap.plan.ahead.map((r) => r.title), ["Analyze a public dataset with SQL", "Building Dashboards"]);
    assert.deepEqual(roadmap.plan.alongside.map((r) => r.title), ["Data Science Club"]);
    assert.deepEqual(roadmap.courses.map((r) => r.title), ["Building Dashboards"]);
  });

  it("filters taken courses and deduplicates resources that match multiple gaps", () => {
    const course: Resource = { ...resources[0], id: "taken", type: "school_course", title: "Taken university course" };
    const shared: Resource = { ...resources[1], id: "shared", title: "Shared project", skills: ["sql", "dashboarding"] };
    const roadmap = buildCareerRoadmap({ ...input, resources: [...resources, course, shared], takenCourseIds: new Set(["taken"]) });
    assert.ok(!roadmap.courses.some((r) => r.title === course.title));
    assert.equal(roadmap.projects.filter((r) => r.title === shared.title).length, 1);
    assert.deepEqual(roadmap.projects.find((r) => r.title === shared.title)?.skills, ["SQL", "Dashboard development"]);
  });

  it("limits gaps and each recommended resource category to five", () => {
    const skills: CoreSkillResult[] = Array.from({ length: 7 }, (_, index) => ({
      ...report.skills[0], skill_id: `custom_${index}`, skill_name: `Custom ${index}`, priority: 7 - index,
    }));
    const customRun: SkillGapRun = { ...run, report: { ...report, core_skill_count: skills.length, skills } };
    const picks: Resource[] = Array.from({ length: 7 }, (_, index) => [
      { ...resources[0], id: `course-${index}`, title: `Course ${index}`, skills: ["custom_0"] },
      { ...resources[1], id: `project-${index}`, title: `Project ${index}`, skills: ["custom_0"] },
    ]).flat();
    const roadmap = buildCareerRoadmap({ ...input, run: customRun, resources: picks });
    assert.deepEqual(roadmap.gaps.map((gap) => gap.name), ["Custom 0", "Custom 1", "Custom 2", "Custom 3", "Custom 4"]);
    assert.equal(roadmap.courses.length, 5);
    assert.equal(roadmap.projects.length, 5);
  });

  it("refuses incomplete runs and reports for a different destination", () => {
    for (const invalid of [
      { ...run, status: "running" as const }, { ...run, report: null },
      { ...run, job_family: "ai_engineer" as const },
      { ...run, report: { ...report, job_family: "software_engineer" as const } },
    ]) {
      assert.throws(() => buildCareerRoadmap({ ...input, run: invalid }), /Complete the skill gap analysis/);
    }
  });

  it("does not expose the resume filename, user identity, hash or internal identifiers", () => {
    const serialized = JSON.stringify(buildCareerRoadmap(input));
    for (const value of [run.filename, run.id, run.resume_id, run.user_id, run.resume_hash, user.full_name, user.primary_email]) {
      assert.ok(value && !serialized.includes(value), `personal or internal value leaked: ${value}`);
    }
  });
});

describe("buildRoadmapPdfHtml", () => {
  it("includes the data, clear scoring caveat and clickable resource links", () => {
    const html = buildRoadmapPdfHtml(buildCareerRoadmap({ ...input, items: [planItem("sql-course")] }));
    for (const content of ["Career Roadmap", "Data Analyst", "42%", "0 / 1", "Top skill gaps", "70%", "Recommended resources",
      "SQL for Data Analysis", 'href="https://example.com/sql"', "Action plan", "Step 1", "not the probability", "1 skill needs review"]) {
      assert.ok(html.includes(content), `missing ${content}`);
    }
    assert.ok(!html.includes(run.filename));
  });

  it("renders empty recommendations, an empty plan and unknown match without inventing a score", () => {
    const emptyRun = { ...run, match: null, report: { ...report, skills: [], core_skill_count: 0 } };
    const html = buildRoadmapPdfHtml(buildCareerRoadmap({ ...input, run: emptyRun, resources: [] }));
    for (const content of ["Not available", "No ranked skill gaps", "No matching courses", "No matching projects", "No saved steps yet"]) {
      assert.ok(html.includes(content), `missing ${content}`);
    }
    assert.ok(!html.includes("NaN%"));
  });

  it("escapes special characters in resource text and leaves non-web URLs unlinked", () => {
    const custom: Resource = { ...resources[0], title: 'Learn <SQL> & "data"', provider: "A & B", url: "mailto:student@example.edu" };
    const html = buildRoadmapPdfHtml(buildCareerRoadmap({ ...input, resources: [custom] }));
    assert.ok(html.includes("Learn &lt;SQL&gt; &amp; &quot;data&quot;"));
    assert.ok(html.includes("A &amp; B"));
    assert.ok(!html.includes("mailto:"));
    assert.ok(!html.includes("<SQL>"));
  });

  it("keeps every long action plan step in the print document", () => {
    const many: Resource[] = Array.from({ length: 25 }, (_, index) => ({
      ...resources[1], id: `long-${index}`, title: `Long project ${index + 1}: ${"Detailed project objective ".repeat(20)}`,
    }));
    const html = buildRoadmapPdfHtml(buildCareerRoadmap({ ...input, resources: many, items: many.map((r) => planItem(r.id)) }));
    assert.ok(html.includes("0 / 25"));
    assert.ok(html.includes("Step 25"));
    for (const item of many) assert.ok(html.includes(item.title));
    assert.ok(html.includes("break-inside: avoid"));
    assert.ok(html.includes("counter(page)"));
  });
});
