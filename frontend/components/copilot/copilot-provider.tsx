"use client";

import { createContext, useContext, useEffect, useId, useLayoutEffect, useState, useSyncExternalStore } from "react";
import { useAccount } from "@/components/layout/account-provider";
import { useSkillGapAnalysis } from "@/components/skill-gaps/skill-gap-provider";
import { createCopilotResponder, getCopilotCapabilities } from "@/lib/api/copilot";
import { CopilotSession, createCopilotStorage, type CopilotState } from "@/lib/copilot-session";
import { selectedCopilotReportId, type CopilotResumeContext } from "@/lib/copilot-types";
import { roleFamily } from "@/lib/skill-gap-profile";

const CopilotContext = createContext<{
  session: CopilotSession; state: CopilotState; sessionOnly: boolean; canChat: boolean; panelId: string;
  hasSavedReport: boolean;
} | null>(null);

/** Only the workspace has a selected destination and a report that Copilot can reference. */
export function WorkspaceCopilotProvider({ children }: { children: React.ReactNode }) {
  const { authUserId, user } = useAccount();
  const { snapshot, family, loaded, run, awaiting } = useSkillGapAnalysis();
  const ownSnapshot = snapshot?.user_id === authUserId ? snapshot : null;
  const knownResume = ownSnapshot?.job_family === family ? ownSnapshot : null;
  // The gaps view defaults to software_engineer even for accounts without a destination.
  const accountFamily = user ? roleFamily(user.target_role) : null;
  const hasSelectedRole = Boolean(ownSnapshot) || family === accountFamily;
  const reportId = selectedCopilotReportId(authUserId, family, knownResume, run);
  const resumeContext = loaded && !awaiting && hasSelectedRole ? {
    jobFamily: family,
    ...(knownResume ? { resumeId: knownResume.resume_id, confirmedAt: knownResume.confirmed_at } : {}),
    ...(reportId ? { reportId } : {}),
  } : null;
  const hasSavedReport = !!resumeContext?.reportId && run?.status === "completed" && !!run.report;
  return <CopilotProvider resumeContext={resumeContext} hasSavedReport={hasSavedReport}>{children}</CopilotProvider>;
}

export function CopilotProvider({ children, resumeContext = null, hasSavedReport = false }: {
  children: React.ReactNode; resumeContext?: CopilotResumeContext | null; hasSavedReport?: boolean;
}) {
  const { authUserId, status } = useAccount();
  return <OwnerConversation key={authUserId} userId={authUserId} ready={status === "ready"}
    resumeContext={resumeContext} hasSavedReport={hasSavedReport}>
    {children}
  </OwnerConversation>;
}

function OwnerConversation({ userId, ready, resumeContext, hasSavedReport, children }: {
  userId: string | null; ready: boolean; resumeContext: CopilotResumeContext | null; hasSavedReport: boolean; children: React.ReactNode;
}) {
  const panelId = useId();
  const [session] = useState(() => new CopilotSession({
    ...createCopilotStorage(userId ? `user:${userId}` : null), respond: createCopilotResponder(userId ?? ""),
  }));
  const [enabled, setEnabled] = useState<boolean | null>(null);
  useEffect(() => {
    if (!ready || !userId) return;
    const controller = new AbortController();
    void getCopilotCapabilities(userId, controller.signal).then(capabilities => {
      if (!controller.signal.aborted) setEnabled(capabilities.dataReadsEnabled);
    }).catch(() => {
      if (!controller.signal.aborted) setEnabled(false);
    });
    return () => controller.abort();
  }, [userId, ready]);
  const unavailableReason = !ready ? "Loading your account. Please wait."
    : !userId ? "Sign in to use Copilot."
    : enabled === null ? "Connecting to Copilot…"
    : !enabled ? "Copilot is currently unavailable. Please try again later."
    : null;
  useLayoutEffect(() => {
    session.setResumeContext(resumeContext, unavailableReason);
  }, [session, resumeContext, unavailableReason]);
  const state = useSyncExternalStore(session.subscribe, session.getSnapshot, session.getServerSnapshot);
  useEffect(() => {
    if (ready) session.initialize();
    return () => session.cancel();
  }, [session, ready]);
  return <CopilotContext value={{ session, state, sessionOnly: !userId, canChat: !unavailableReason, panelId, hasSavedReport }}>
    {children}
  </CopilotContext>;
}

export function useCopilot() {
  const value = useContext(CopilotContext);
  if (!value) throw new Error("useCopilot must be inside CopilotProvider");
  return value;
}
