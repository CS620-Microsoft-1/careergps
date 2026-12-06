"use client";

import { Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useCopilot } from "@/components/copilot/copilot-provider";

export function CopilotLauncher() {
  const { session, state, panelId } = useCopilot();
  return <Button id={`${panelId}-launcher`} variant={state.open ? "accent" : "outline"} size="icon-sm"
    className="sm:w-auto sm:gap-1.5 sm:px-3.5" aria-label="Copilot"
    disabled={!state.loaded} aria-expanded={state.open} aria-controls={panelId}
    onClick={() => {
      session.setOpen(!state.open);
      if (!state.open) requestAnimationFrame(() => document.getElementById(`${panelId}-input`)?.focus());
    }}>
    <Sparkles aria-hidden /><span className="hidden sm:inline">Copilot</span>
  </Button>;
}
