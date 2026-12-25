import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import App from "../src/App";

describe("App shell and model selector", () => {
  it("starts on a blank New chat with no pre-attached file and opens sidebar chats on click", async () => {
    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByRole("heading", { name: "AI Chat" })).toBeInTheDocument();
    expect(screen.getByTestId("model-selector-trigger")).toHaveTextContent(
      "Gemini Flash-Lite"
    );

    // Blank New chat screen on initial load, with NO pre-attached Unit_1.pdf pill
    expect(screen.getByRole("heading", { name: "How can I help today?" })).toBeInTheDocument();
    expect(screen.queryByText("Unit_1.pdf")).not.toBeInTheDocument();
    expect(screen.queryByText("DBMS_notes.md")).not.toBeInTheDocument();

    expect(screen.getByRole("button", { name: "New chat" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Search chats" })).toBeInTheDocument();
    expect(screen.getByText("Today")).toBeInTheDocument();
    expect(screen.getByText("Yesterday")).toBeInTheDocument();
    expect(screen.getByText("Python automation")).toBeInTheDocument();
    expect(screen.getByText("DBMS revision")).toBeInTheDocument();
    expect(screen.getByText("Docker learning")).toBeInTheDocument();
    expect(screen.getByText("AI research")).toBeInTheDocument();
    expect(screen.getByTestId("incognito-toggle")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "API usage" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open settings" })).toBeInTheDocument();

    // Existing conversations open only when clicked
    await user.click(screen.getByText("DBMS revision"));
    expect(
      screen.getByText("Summarise my DBMS notes and create a Markdown file.")
    ).toBeInTheDocument();
    expect(screen.getByText("DBMS_notes.md")).toBeInTheDocument();

    expect(screen.getByTestId("context-usage-value")).toHaveTextContent(
      "24,500 / 100,000"
    );
    expect(screen.getByText("12 / 100")).toBeInTheDocument();
    expect(screen.getByText("08h 42m")).toBeInTheDocument();
    expect(screen.getByText("₹0.00 · Free Tier (No billing linked)")).toBeInTheDocument();
  });

  it("changes selected model manually and preserves it when switching chats", async () => {
    const user = userEvent.setup();
    render(<App />);

    const trigger = await screen.findByTestId("model-selector-trigger");
    expect(trigger).toHaveTextContent("Gemini Flash-Lite");

    await user.click(trigger);
    const dropdown = screen.getByTestId("model-dropdown");
    expect(within(dropdown).getByText("Manual selection only")).toBeInTheDocument();

    await user.click(within(dropdown).getByRole("option", { name: /Gemini Pro/i }));
    expect(trigger).toHaveTextContent("Gemini Pro");

    // Switching conversations must NEVER auto-switch the user's selected model
    await user.click(screen.getByText("AI research"));
    expect(trigger).toHaveTextContent("Gemini Pro");

    await user.click(screen.getByRole("button", { name: "New chat" }));
    expect(trigger).toHaveTextContent("Gemini Pro");
  });

  it("filters sidebar chats, renames a chat inline, and opens Settings and Usage modals", async () => {
    const user = userEvent.setup();
    render(<App />);

    await screen.findByRole("heading", { name: "AI Chat" });

    // Inline rename
    await user.click(screen.getByRole("button", { name: "Rename Docker learning" }));
    const renameInput = screen.getByRole("textbox", { name: "Rename Docker learning" });
    await user.clear(renameInput);
    await user.type(renameInput, "Docker containers{Enter}");
    expect(screen.getByText("Docker containers")).toBeInTheDocument();

    // Search
    await user.click(screen.getByRole("button", { name: "Search chats" }));
    const searchInput = screen.getByRole("searchbox", { name: "Search chats" });
    await user.type(searchInput, "Docker");

    expect(screen.getByText("Docker containers")).toBeInTheDocument();
    expect(screen.queryByText("Python automation")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Open settings" }));
    const settingsDialog = screen.getByRole("dialog", { name: "Settings" });
    expect(settingsDialog).toBeInTheDocument();
    expect(screen.getByText("Disabled by policy")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign out" })).toBeInTheDocument();

    // Appearance tab -> Dark mode persists to data-theme + localStorage
    await user.click(within(settingsDialog).getByRole("tab", { name: "Appearance" }));
    await user.click(within(settingsDialog).getByTestId("theme-option-dark"));
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(window.localStorage.getItem("aichat_theme")).toBe("dark");

    // API Usage tab lives inside Settings
    await user.click(within(settingsDialog).getByRole("tab", { name: "API Usage" }));
    expect(within(settingsDialog).getByTestId("measured-badge")).toBeInTheDocument();
    expect(within(settingsDialog).getByText("Free Tier (No billing linked)")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Close settings" }));

    // Collapsing sidebar on desktop renders slim icon rail without duplicate sidebar toggle
    await user.click(screen.getByRole("button", { name: "Hide sidebar" }));
    const rail = screen.getByRole("navigation", { name: "Collapsed sidebar shortcuts" });
    expect(rail).toBeInTheDocument();
    expect(within(rail).queryByRole("button", { name: /sidebar/i })).not.toBeInTheDocument();
    expect(within(rail).getByRole("button", { name: "New chat" })).toBeInTheDocument();
    expect(within(rail).getByRole("button", { name: "Open settings" })).toBeInTheDocument();
    // Single sidebar toggle remains in top-left header
    expect(screen.getByRole("button", { name: "Show sidebar" })).toBeInTheDocument();
  });
});
