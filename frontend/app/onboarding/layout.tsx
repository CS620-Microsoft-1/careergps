import { CopilotProvider } from "@/components/copilot/copilot-provider";
import { CopilotWorkspace } from "@/components/copilot/copilot-workspace";
import { AccountProvider } from "@/components/layout/account-provider";
import { SetupHeader } from "@/components/setup/setup-shell";

/** Mount the form after the first identity check so a chosen file survives authentication. */
export default function SetupLayout({ children }: LayoutProps<"/onboarding">) {
  return (
    <AccountProvider identityFallback={<p role="status" className="p-6 text-muted-foreground">Loading setup…</p>}>
      <CopilotProvider>
        <CopilotWorkspace setupHeader={<SetupHeader />}>{children}</CopilotWorkspace>
      </CopilotProvider>
    </AccountProvider>
  );
}
