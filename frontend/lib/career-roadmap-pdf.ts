import { percent } from "./career.ts";
import type { CareerRoadmap, RoadmapResource } from "./career-roadmap.ts";

const escape = (value: string) => value.replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[char]!));

function safeLink(value: string | null): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" || url.protocol === "http:" ? url.href : null;
  } catch { return null; }
}

function resourceRow(resource: RoadmapResource, label?: string) {
  const link = safeLink(resource.url);
  const title = escape(resource.title);
  const details = [resource.type, resource.provider, resource.meta].filter(Boolean).map(escape).join(" · ");
  return `<li class="resource">
    ${label ? `<span class="step-label">${escape(label)}</span>` : ""}
    <div><strong>${link ? `<a href="${escape(link)}">${title}</a>` : title}</strong>
    <p class="muted">${details}</p>
    ${resource.skills.length ? `<p class="skills">Skills: ${resource.skills.map(escape).join(", ")}</p>` : ""}</div>
  </li>`;
}

function resourceGroup(title: string, resources: RoadmapResource[], empty: string, label?: (index: number) => string) {
  return `<h3>${escape(title)}</h3>${resources.length
    ? `<ul class="resources">${resources.map((resource, i) => resourceRow(resource, label?.(i))).join("")}</ul>`
    : `<p class="muted">${escape(empty)}</p>`}`;
}

/** Standalone, print-ready HTML. The browser generates a searchable PDF with clickable links. */
export function buildRoadmapPdfHtml(roadmap: CareerRoadmap): string {
  const { role, date, match, gaps, unscoredCount, courses, projects, plan } = roadmap;
  const total = plan.done.length + plan.ahead.length + plan.alongside.length;
  return `<!doctype html><html lang="en"><head><meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>CareerGPS - ${escape(role)} Roadmap</title>
  <style>
    @page {
      size: letter; margin: 15mm;
      @bottom-left { content: "CareerGPS · Career Roadmap"; color: #5c5752; font: 9pt system-ui, sans-serif; }
      @bottom-right { content: "Page " counter(page); color: #5c5752; font: 9pt system-ui, sans-serif; }
    }
    * { box-sizing: border-box; }
    body { margin: 0; color: #111; background: #fff; font: 11pt/1.5 system-ui, sans-serif; overflow-wrap: anywhere; }
    h1, h2, h3, p { margin: 0; }
    header { border-bottom: 2px solid #111; padding-bottom: 13px; margin-bottom: 18px; }
    .brand { font-weight: 800; letter-spacing: .03em; }
    .brand-mark { display: inline-block; background: #c8f169; border: 1px solid #111; width: 12px; height: 12px; border-radius: 50%; margin-right: 6px; }
    h1 { font-size: 27pt; line-height: 1.15; margin: 9px 0 5px; }
    h2 { font-size: 16pt; margin: 24px 0 10px; break-after: avoid; }
    h3 { font-size: 11pt; margin: 14px 0 6px; break-after: avoid; }
    .muted { color: #5c5752; font-size: 10pt; }
    .summary { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; break-inside: avoid; }
    .card { border: 1px solid #e4ddd5; border-radius: 10px; padding: 13px; background: #f7f3ef; }
    .metric { font-weight: 800; font-size: 23pt; line-height: 1.3; }
    .note { margin: 8px 0; color: #5c5752; font-size: 9pt; }
    table { width: 100%; border-collapse: collapse; font-size: 10pt; }
    th, td { text-align: left; vertical-align: top; padding: 8px; border-bottom: 1px solid #e4ddd5; }
    th { background: #f7f3ef; }
    thead { display: table-header-group; }
    tr, .resource { break-inside: avoid; }
    .resources { padding: 0; margin: 0; list-style: none; }
    .resource { display: flex; gap: 10px; padding: 8px 0; border-bottom: 1px solid #e4ddd5; }
    .resource > div { min-width: 0; }
    .step-label { font-size: 9pt; font-weight: 700; color: #111; background: #c8f169; border-radius: 6px; padding: 3px 7px; align-self: start; min-width: 64px; }
    .skills { font-size: 9pt; color: #5c5752; }
    a { color: #111; text-decoration: underline; text-underline-offset: 2px; }
    @media screen { body { max-width: 780px; margin: 24px auto; padding: 16px; } }
    @media print { * { print-color-adjust: exact; -webkit-print-color-adjust: exact; } }
  </style></head><body>
  <header><p class="brand"><span class="brand-mark"></span>CareerGPS</p>
    <h1>Career Roadmap</h1><p>Target role: <strong>${escape(role)}</strong></p><p class="muted">Generated ${escape(date)}</p>
  </header>
  <main>
    <div class="summary"><div class="card"><p class="muted">Current skill match</p><p class="metric">${match === null ? "Not available" : percent(match)}</p></div>
      <div class="card"><p class="muted">Action plan progress</p><p class="metric">${plan.done.length} / ${total}</p><p class="muted">Steps completed</p></div></div>
    <p class="note">Skill match reflects demand-weighted résumé evidence, not the probability of receiving a job offer.</p>
    <h2>Top skill gaps</h2>
    ${gaps.length ? `<table><thead><tr><th>Skill</th><th>Current evidence</th><th>Market demand</th></tr></thead><tbody>
      ${gaps.map((gap) => `<tr><td>${escape(gap.name)}</td><td>${escape(gap.evidence)}</td><td>${percent(gap.demand)}</td></tr>`).join("")}</tbody></table>`
      : `<p class="muted">No ranked skill gaps in this analysis.</p>`}
    ${unscoredCount ? `<p class="note">${unscoredCount} ${unscoredCount === 1 ? "skill needs" : "skills need"} review and ${unscoredCount === 1 ? "is" : "are"} not included in the gap ranking.</p>` : ""}
    <h2>Recommended resources</h2><p class="note">Catalog resources matched to the top gaps. Your saved steps are listed separately.</p>
    ${resourceGroup("Courses", courses, "No matching courses available.")}
    ${resourceGroup("Projects", projects, "No matching projects available.")}
    <h2>Action plan</h2>
    ${total ? `${resourceGroup("Completed", plan.done, "No completed steps yet.", () => "Done")}
      ${resourceGroup("Next steps", plan.ahead, "No upcoming steps.", (i) => `Step ${i + 1}`)}
      ${resourceGroup("Alongside", plan.alongside, "No alongside activities.", () => "Ongoing")}`
      : `<p class="muted">No saved steps yet. Add resources to your action plan to create a personalized route.</p>`}
  </main></body></html>`;
}

/** Invoke from a user click. Choose Save as PDF in the native print dialog. */
export function printCareerRoadmap(roadmap: CareerRoadmap) {
  const preview = window.open("", "_blank");
  if (!preview) throw new Error("The export preview was blocked. Allow pop-ups and try again.");
  preview.opener = null;
  try {
    preview.document.open();
    preview.document.write(buildRoadmapPdfHtml(roadmap));
    preview.document.close();
    preview.focus();
    preview.print();
  } catch (error) {
    preview.close();
    throw error;
  }
}
