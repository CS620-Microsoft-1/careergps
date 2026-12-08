"use client";

import { useEffect, useRef } from "react";
import { Navbar } from "@/components/layout/navbar";
import { CopilotPanel } from "@/components/copilot/copilot-panel";
import { useCopilot } from "@/components/copilot/copilot-provider";
import { cn } from "@/lib/utils";

/** The page and chat share a layout so both stay keyboard-accessible. */
export function CopilotWorkspace({ children, setupHeader }: { children: React.ReactNode; setupHeader?: React.ReactNode }) {
  const { state, panelId } = useCopilot();
  const root = useRef<HTMLDivElement>(null);
  const nav = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = nav.current;
    if (!element) return;
    const measure = () => root.current?.style.setProperty("--copilot-nav-height", `${element.getBoundingClientRect().height}px`);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return <div ref={root} className="flex min-h-dvh flex-col [--copilot-nav-height:5rem]">
    <div ref={nav} className="sticky top-0 z-30">{setupHeader ?? <Navbar />}</div>
    <div className={cn("grid flex-1 items-start", state.open && "lg:grid-cols-[minmax(0,1fr)_24rem]")}>
      <main id={`${panelId}-page`} tabIndex={-1} className={cn("min-w-0 scroll-mt-32 outline-none",
        setupHeader ? "flex flex-col self-stretch" : "mx-auto w-full max-w-300 px-4 pt-8 pb-24 sm:px-6 sm:pt-10",
        state.open && "@container")}>
        {children}
      </main>
      {state.open && <CopilotPanel />}
    </div>
  </div>;
}
