import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LoginForm } from "@/components/auth/login-form";
import { homeFor } from "@/lib/auth/account";
import { getSupabase } from "@/lib/supabase/client";

const replace = vi.fn();
const signInWithPassword = vi.fn();

vi.mock("next/navigation", () => ({ useRouter: () => ({ replace }) }));
vi.mock("@/lib/auth/account", () => ({ homeFor: vi.fn() }));
vi.mock("@/lib/supabase/client", () => ({ getSupabase: vi.fn() }));

const renderForm = () => render(<LoginForm />);

async function fillIn(email: string, password: string) {
  await userEvent.type(screen.getByLabelText("Email"), email);
  await userEvent.type(screen.getByLabelText("Password"), password);
  await userEvent.click(screen.getByRole("button", { name: "Log in" }));
}

describe("LoginForm", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(getSupabase).mockReturnValue(
      { auth: { signInWithPassword, signOut: vi.fn().mockResolvedValue({}) } } as unknown as ReturnType<typeof getSupabase>,
    );
    vi.mocked(homeFor).mockResolvedValue("/dashboard");
  });

  it("asks for an email and password before signing in", async () => {
    renderForm();
    await userEvent.click(screen.getByRole("button", { name: "Log in" }));
    expect(await screen.findByText("Enter a valid email address.")).toBeInTheDocument();
    expect(screen.getByText("Enter your password.")).toBeInTheDocument();
    expect(signInWithPassword).not.toHaveBeenCalled();
  });

  it("signs in and goes to the student's home", async () => {
    const signedInUser = { id: "auth-user-1" };
    signInWithPassword.mockResolvedValue({ data: { user: signedInUser }, error: null });
    renderForm();
    await fillIn("student@example.edu", "correct horse");
    expect(signInWithPassword).toHaveBeenCalledWith({ email: "student@example.edu", password: "correct horse" });
    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith("/dashboard"));
    expect(homeFor).toHaveBeenCalledWith(null, signedInUser.id);
  });

  it("shows the sign-in error and stays on the page", async () => {
    signInWithPassword.mockResolvedValue({
      error: { name: "AuthApiError", status: 400, code: "invalid_credentials", message: "Invalid login credentials" },
    });
    renderForm();
    await fillIn("student@example.edu", "wrong");
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(replace).not.toHaveBeenCalled();
  });

  it("links to the password reset with the email typed so far", async () => {
    renderForm();
    const link = screen.getByRole("link", { name: "Forgot password?" });
    expect(link).toHaveAttribute("href", "/forgot-password");
    await userEvent.type(screen.getByLabelText("Email"), "student+cs@example.edu");
    expect(link).toHaveAttribute("href", "/forgot-password?email=student%2Bcs%40example.edu");
  });
});
