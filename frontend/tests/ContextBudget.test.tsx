import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "../src/App";
import { UsageFooter } from "../src/components/UsageFooter";
import { UsageModal } from "../src/components/UsageModal";
import { INITIAL_USAGE } from "../src/data/initialData";

function createSseResponse(events: Array<{ event: string; data: Record<string, unknown> }>) {
  const payload = events
    .map((item) => `event: ${item.event}\ndata: ${JSON.stringify(item.data)}\n\n`)
    .join("");
  const encoder = new TextEncoder();
  return new Response(
    new ReadableStream({
      start(controller) {
        controller.enqueue(encoder.encode(payload));
        controller.close();
      },
    }),
    {
      status: 200,
      headers: { "Content-Type": "text/event-stream; charset=utf-8" },
    }
  );
}

describe("Phase 6 context budgeting and summaries", () => {
  it("shows Summarised pill in UsageFooter and summary token badge in UsageModal", () => {
    const usage = {
      ...INITIAL_USAGE,
      context_summary_active: true,
      context_summary_tokens: 420,
      context_used: 3100,
      context_limit: 4000,
    };

    render(<UsageFooter usage={usage} onOpenUsageDetails={vi.fn()} />);
    expect(screen.getByTestId("context-summary-pill")).toHaveTextContent("Summarised");

    render(<UsageModal open={true} onClose={vi.fn()} usage={usage} />);
    expect(screen.getByTestId("modal-summary-badge")).toHaveTextContent("Summary active · 420 tok");
  });

  it("renders 90% critical context banner with New chat button from SSE context event", async () => {
    const user = userEvent.setup();
    const originalFetch = globalThis.fetch;

    globalThis.fetch = vi.fn((input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/chat/stream")) {
        return Promise.resolve(
          createSseResponse([
            {
              event: "context",
              data: {
                system_tokens: 120,
                tool_tokens: 220,
                summary_tokens: 180,
                history_tokens: 400,
                attachment_tokens: 0,
                reserved_output_tokens: 2048,
                total_tokens: 2968,
                context_limit: 3200,
                usage_percent: 92.8,
                level: "critical",
                summary_active: true,
                blocked: false,
                summarized_this_turn: true,
                summary_failed: false,
                warning: null,
                message:
                  "Context usage is at 93%. Older turns were compressed, and starting a new chat is recommended soon.",
              },
            },
            { event: "token", data: { delta: "Here is the reply." } },
            { event: "done", data: { conversation_id: "conv-dbms-revision", model: "gemini-2.5-flash-lite", artifact_ids: [], finish_reason: "stop" } },
          ])
        );
      }
      return Promise.reject(new Error("offline test environment"));
    }) as typeof fetch;

    try {
      render(<App />);
      const composer = await screen.findByRole("textbox", { name: "Message input" });
      await user.type(composer, "Continue our discussion");
      await user.click(screen.getByRole("button", { name: "Send message" }));

      const banner = await screen.findByTestId("context-banner");
      expect(banner).toHaveClass("critical");
      expect(banner).toHaveTextContent("93%");
      expect(banner).toHaveTextContent("starting a new chat is recommended");

      const newChatButtons = screen.getAllByRole("button", { name: "New chat" });
      expect(newChatButtons.length).toBeGreaterThanOrEqual(2);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});
