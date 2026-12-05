"use client";

import { useId, useState } from "react";
import { FileDown } from "lucide-react";

import { usePlan } from "@/components/plan/plan-provider";
import { useTakenCourses } from "@/components/plan/taken-courses-provider";
import { useSkillGapAnalysis } from "@/components/skill-gaps/skill-gap-provider";
import { Button } from "@/components/ui/button";
import { buildCareerRoadmap } from "@/lib/career-roadmap";
import { printCareerRoadmap } from "@/lib/career-roadmap-pdf";

export function RoadmapExportButton() {
  const { family, run, snapshot, loaded, awaiting, submitting, restoring } = useSkillGapAnalysis();
  const plan = usePlan();
  const { taken, ready: takenReady, pending: takenPending } = useTakenCourses();
  const [failure, setFailure] = useState<string>();
  const descriptionId = useId();

  // Wait for the selected destination's analysis and saved plan, not those of the previous role.
  const disabledReason = !loaded || awaiting || submitting || restoring || plan.status === "loading" || !takenReady
    ? "Your roadmap is loading."
    : !snapshot || snapshot.job_family !== family || run?.status !== "completed" || !run.report
      || run.job_family !== family || run.report.job_family !== family
      || run.resume_id !== snapshot.resume_id || run.user_id !== snapshot.user_id
      ? "Complete your current role’s skill gap analysis first."
      : plan.status !== "ready" || plan.family !== family
        ? "Your action plan isn’t ready yet."
        : plan.pending.size || takenPending.size
          ? "Wait for your changes to be saved."
          : null;

  function exportPdf() {
    if (disabledReason || !run) return;
    setFailure(undefined);
    try {
      const roadmap = buildCareerRoadmap({ family, run, resources: plan.resources, items: plan.items, takenCourseIds: taken });
      // Keep the print preview inside the user click so browsers don't block it as a pop-up.
      printCareerRoadmap(roadmap);
    } catch (error) {
      setFailure(error instanceof Error ? error.message : "The roadmap could not be exported. Try again.");
    }
  }

  return (
    <div className="grid max-w-60 gap-1.5">
      <Button type="button" variant="outline" size="lg" disabled={disabledReason !== null}
        aria-describedby={descriptionId} onClick={exportPdf}>
        <FileDown data-icon="inline-start" />Export PDF
      </Button>
      <p id={descriptionId} className={disabledReason ? "text-xs/5 text-muted-foreground" : "sr-only"}>
        {disabledReason ?? "Opens a print preview. Select Save as PDF to keep or share your roadmap."}
      </p>
      {!disabledReason && failure && <p role="alert" className="text-xs/5 text-destructive">{failure}</p>}
    </div>
  );
}
