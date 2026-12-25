import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { AuthScreen } from "../src/components/AuthScreen";

describe("AuthScreen", () => {
  it("validates password length and mismatch during first-time owner setup", async () => {
    const user = userEvent.setup();
    const onAuthenticated = vi.fn();

    render(<AuthScreen setupRequired={true} onAuthenticated={onAuthenticated} />);
    expect(
      screen.getByRole("heading", { name: "Create owner account" })
    ).toBeInTheDocument();

    await user.type(screen.getByLabelText("Password"), "short");
    await user.type(screen.getByLabelText("Confirm password"), "short");
    await user.click(screen.getByRole("button", { name: "Create owner account" }));
    expect(screen.getByRole("alert")).toHaveTextContent("at least 8 characters");

    await user.clear(screen.getByLabelText("Password"));
    await user.clear(screen.getByLabelText("Confirm password"));
    await user.type(screen.getByLabelText("Password"), "strongpass123");
    await user.type(screen.getByLabelText("Confirm password"), "different123");
    await user.click(screen.getByRole("button", { name: "Create owner account" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Passwords do not match");
    expect(onAuthenticated).not.toHaveBeenCalled();
  });

  it("renders single-owner sign-in view and submits credentials", async () => {
    const user = userEvent.setup();
    const onAuthenticated = vi.fn();
    const originalFetch = globalThis.fetch;

    globalThis.fetch = vi.fn(() =>
      Promise.resolve(
        new Response(
          JSON.stringify({ authenticated: true, owner: { username: "narvin" } }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
    ) as typeof fetch;

    try {
      render(<AuthScreen setupRequired={false} onAuthenticated={onAuthenticated} />);
      expect(
        screen.getByRole("heading", { name: "Sign in to AI Chat" })
      ).toBeInTheDocument();

      await user.type(screen.getByLabelText("Username"), "narvin");
      await user.type(screen.getByLabelText("Password"), "supersecret123");
      await user.click(screen.getByRole("button", { name: "Sign in" }));

      expect(onAuthenticated).toHaveBeenCalledWith({
        setup_required: false,
        authenticated: true,
        owner: { username: "narvin" },
      });
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});
