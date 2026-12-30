import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { Composer } from "../src/components/Composer";
import { SettingsModal } from "../src/components/SettingsModal";
import { INITIAL_MODELS } from "../src/data/initialData";
import { getShortPillModelLabel } from "../src/utils/quotaFormat";

describe("Clean model picker & Settings preferences", () => {
  it("formats compact mobile labels cleanly for all chat models", () => {
    expect(getShortPillModelLabel("Gemini 3.1 Flash-Lite")).toBe("3.1 Lite");
    expect(getShortPillModelLabel("Gemini 3.5 Flash-Lite")).toBe("3.5 Lite");
    expect(getShortPillModelLabel("Gemma 4 31B")).toBe("Gemma 31B");
    expect(getShortPillModelLabel("Gemma 4 26B")).toBe("Gemma 26B");
    expect(getShortPillModelLabel("Gemini 4 Hydrogen")).toBe("4 Hydrogen");
    expect(getShortPillModelLabel("Gemini Helium")).toBe("Helium");
    expect(getShortPillModelLabel("Gemini 3.8 Flash")).toBe("3.8 Flash");
    expect(getShortPillModelLabel("Gemini 3.6 Flash")).toBe("3.6 Flash");
    expect(getShortPillModelLabel("Gemini 3 Flash")).toBe("3 Flash");
  });

  it("renders all 9 chat models with zero quota badges or Live voice tags", async () => {
    const user = userEvent.setup();
    render(
      <Composer
        value=""
        onChange={vi.fn()}
        attachments={[]}
        onAddAttachments={vi.fn()}
        onRemoveAttachment={vi.fn()}
        onSend={vi.fn()}
        onStop={vi.fn()}
        isStreaming={false}
        models={INITIAL_MODELS}
        selectedModelId="gemini-3.1-flash-lite"
        onSelectModel={vi.fn()}
        onVoicePlaceholder={vi.fn()}
        onValidationNotice={vi.fn()}
      />
    );

    expect(screen.queryByTestId("selected-model-quota")).not.toBeInTheDocument();
    await user.click(screen.getByTestId("model-selector-trigger"));
    const dropdown = screen.getByTestId("model-dropdown");

    expect(within(dropdown).getAllByRole("option")).toHaveLength(9);
    expect(within(dropdown).getByText("Gemini 3.1 Flash-Lite")).toBeInTheDocument();
    expect(within(dropdown).getByText("Gemma 4 26B")).toBeInTheDocument();
    expect(within(dropdown).getByText("Gemini 3 Flash")).toBeInTheDocument();
    expect(within(dropdown).queryByText("Gemini 4 Live")).not.toBeInTheDocument();
    expect(within(dropdown).queryByText(/Live voice/i)).not.toBeInTheDocument();
    expect(within(dropdown).queryByText(/0\/20|0\/500|14\.4k|Unlimited/i)).not.toBeInTheDocument();
  });

  it("renders only General & Appearance tabs and the 9 chat / 4 live dropdowns in Settings", async () => {
    const user = userEvent.setup();
    const onSelectDefaultChatModel = vi.fn().mockResolvedValue(undefined);
    const onSelectDefaultVoiceModel = vi.fn().mockResolvedValue(undefined);

    render(
      <SettingsModal
        open={true}
        onClose={vi.fn()}
        models={INITIAL_MODELS}
        defaultChatModelId="gemini-3.1-flash-lite"
        onSelectDefaultChatModel={onSelectDefaultChatModel}
        defaultVoiceModelId="gemini-4-live"
        onSelectDefaultVoiceModel={onSelectDefaultVoiceModel}
        providerMode="gemini"
        ownerUsername="Narvin"
        theme="dark"
        onChangeTheme={vi.fn()}
        onLogout={vi.fn()}
      />
    );

    expect(screen.getByRole("tab", { name: "General" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Appearance" })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "API Usage" })).not.toBeInTheDocument();
    expect(screen.queryByText(/Disabled by policy/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Local quota ceilings/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Save limits/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Save model quotas/i })).not.toBeInTheDocument();

    const chatSelect = screen.getByTestId("default-chat-model-select");
    expect(within(chatSelect).getAllByRole("option")).toHaveLength(9);
    await user.selectOptions(chatSelect, "gemma-4-26b-a4b-it");
    expect(onSelectDefaultChatModel).toHaveBeenCalledWith("gemma-4-26b-a4b-it");

    const voiceSelect = screen.getByTestId("live-model-select");
    expect(within(voiceSelect).getAllByRole("option")).toHaveLength(4);
    expect(voiceSelect).toHaveTextContent("Gemini 4 Live");
    expect(voiceSelect).toHaveTextContent("Gemini 3.8 Live");
    expect(voiceSelect).toHaveTextContent("Gemini 3.8 Live Thinking");
    expect(voiceSelect).toHaveTextContent("Gemini 3 Flash Live");
    expect(voiceSelect).not.toHaveTextContent("Gemini Live 1");
    await user.selectOptions(voiceSelect, "gemini-3.8-live-extended-thinking");
    expect(onSelectDefaultVoiceModel).toHaveBeenCalledWith("gemini-3.8-live-extended-thinking");
  });
});
