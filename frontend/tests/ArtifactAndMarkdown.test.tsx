import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ChatMessage } from "../src/components/ChatMessage";
import type { ChatMessage as ChatMessageType } from "../src/types/chat";

describe("ChatMessage sanitized Markdown and artifacts", () => {
  it("strips unsafe HTML scripts while rendering safe Markdown and artifact card", async () => {
    const user = userEvent.setup();
    const onPreview = vi.fn();
    const onRegenerate = vi.fn();

    const message: ChatMessageType = {
      id: "msg-1",
      role: "assistant",
      content: "### Safe Heading\n\nHello **world** <script>alert('xss')</script>\n\n`code()`",
      timestamp: "2026-12-23T12:00:00Z",
      artifacts: [
        {
          id: "mock-dbms-notes",
          filename: "DBMS_notes.md",
          mime_type: "text/markdown",
          size_bytes: 120,
          content: "# Notes\n\nClean content",
          download_url: "/api/artifacts/mock-dbms-notes/download",
        },
      ],
    };

    const { container } = render(
      <ChatMessage
        message={message}
        onPreviewArtifact={onPreview}
        onRegenerate={onRegenerate}
      />
    );

    expect(screen.getByRole("heading", { name: "Safe Heading" })).toBeInTheDocument();
    expect(screen.getByText("world")).toBeInTheDocument();
    expect(screen.getByText("code()")).toBeInTheDocument();
    expect(container.querySelector("script")).toBeNull();

    await user.click(screen.getByText("DBMS_notes.md"));
    expect(onPreview).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole("button", { name: "Regenerate response" }));
    expect(onRegenerate).toHaveBeenCalledTimes(1);
  });
});
