import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { Composer } from "../src/components/Composer";

describe("Composer", () => {
  it("supports removing attachment pills and disables send when empty", async () => {
    const user = userEvent.setup();
    const onRemove = vi.fn();
    const onSend = vi.fn();

    render(
      <Composer
        value=""
        onChange={vi.fn()}
        attachments={[
          {
            id: "att-1",
            filename: "Unit_1.pdf",
            content_type: "application/pdf",
            size_bytes: 4096,
          },
        ]}
        onAddAttachments={vi.fn()}
        onRemoveAttachment={onRemove}
        onSend={onSend}
        onStop={vi.fn()}
        isStreaming={false}
        onVoicePlaceholder={vi.fn()}
        onValidationNotice={vi.fn()}
      />
    );

    expect(screen.getByText("Unit_1.pdf")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Send message" })).toBeDisabled();

    await user.click(screen.getByRole("button", { name: "Remove Unit_1.pdf" }));
    expect(onRemove).toHaveBeenCalledWith("att-1");
  });

  it("shows stop button when streaming", async () => {
    const user = userEvent.setup();
    const onStop = vi.fn();

    render(
      <Composer
        value="hello"
        onChange={vi.fn()}
        attachments={[]}
        onAddAttachments={vi.fn()}
        onRemoveAttachment={vi.fn()}
        onSend={vi.fn()}
        onStop={onStop}
        isStreaming={true}
        onVoicePlaceholder={vi.fn()}
        onValidationNotice={vi.fn()}
      />
    );

    await user.click(screen.getByRole("button", { name: "Stop generating" }));
    expect(onStop).toHaveBeenCalledTimes(1);
  });
});
