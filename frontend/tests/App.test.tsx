import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import App from "../src/App";

describe("App shell and model selector", () => {
  it("starts on a blank New chat with no pre-attached file and no bottom usage bar", async () => {
    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByRole("heading", { name: "AI Chat" })).toBeInTheDocument();
    expect(screen.getByTestId("model-selector-trigger")).toHaveTextContent(
      "Gemini 3.1 Flash-Lite"
    );

    // Blank New chat screen on initial load, with NO pre-attached Unit_1.pdf pill
    expect(screen.getByRole("heading", { name: "How can I help today?" })).toBeInTheDocument();
    expect(screen.queryByText("Unit_1.pdf")).not.toBeInTheDocument();
    expect(screen.queryByText("DBMS_notes.md")).not.toBeInTheDocument();

    // Bottom Context Usage horizontal bar removed completely
    expect(screen.queryByTestId("context-usage-value")).not.toBeInTheDocument();
    expect(screen.queryByText(/Daily requests/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Quota reset/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/API charges/i)).not.toBeInTheDocument();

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
  });

  it("switches chat model per conversation and uses Default Chat Model for New chat", async () => {
    const user = userEvent.setup();
    render(<App />);

    const trigger = await screen.findByTestId("model-selector-trigger");
    expect(trigger).toHaveTextContent("Gemini 3.1 Flash-Lite");

    await user.click(trigger);
    const dropdown = screen.getByTestId("model-dropdown");
    expect(within(dropdown).getByText("Chat models")).toBeInTheDocument();

    await user.click(within(dropdown).getByRole("option", { name: /Gemma 4 31B/i }));
    expect(trigger).toHaveTextContent("Gemma 4 31B");

    // Existing conversation loads its own stored model
    await user.click(screen.getByText("AI research"));
    expect(trigger).toHaveTextContent("Gemini 3.8 Flash");

    // New chat resets cleanly to Default Chat Model
    await user.click(screen.getByRole("button", { name: "New chat" }));
    expect(trigger).toHaveTextContent("Gemini 3.1 Flash-Lite");
  });

  it("filters sidebar chats, renames a chat inline, and opens clean Settings modal", async () => {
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
    expect(within(settingsDialog).getByTestId("default-chat-model-select")).toBeInTheDocument();
    expect(within(settingsDialog).getByTestId("live-model-select")).toBeInTheDocument();
    expect(within(settingsDialog).queryByRole("tab", { name: "API Usage" })).not.toBeInTheDocument();
    expect(within(settingsDialog).queryByText("Disabled by policy")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign out" })).toBeInTheDocument();

    // Appearance tab -> Dark mode persists to data-theme + localStorage
    await user.click(within(settingsDialog).getByRole("tab", { name: "Appearance" }));
    await user.click(within(settingsDialog).getByTestId("theme-option-dark"));
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(window.localStorage.getItem("aichat_theme")).toBe("dark");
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
