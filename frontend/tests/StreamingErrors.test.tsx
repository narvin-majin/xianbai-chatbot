import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "../src/App";

function createSseResponse(events: Array<{ event: string; data: Record<string, unknown> }>) {
  const payload = events
    .map((item) => `event: ${item.event}\ndata: ${JSON.stringify(item.data)}\n\n`)
    .join("");
  const encoder = new TextEncoder();
  const stream = new ReadableStream({
    start(controller) {
      controller.enqueue(encoder.encode(payload));
      controller.close();
    },
  });
  return new Response(stream, {
    status: 200,
    headers: { "Content-Type": "text/event-stream; charset=utf-8" },
  });
}

describe("Phase 3 streaming error handling", () => {
  it("displays 429 banner, restores user prompt, and never auto-switches model", async () => {
    const user = userEvent.setup();
    const originalFetch = globalThis.fetch;

    globalThis.fetch = vi.fn((input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/chat/stream")) {
        return Promise.resolve(
          createSseResponse([
            {
              event: "error",
              data: {
                code: "rate_limited",
                status_code: 429,
                retryable: true,
                message:
                  "Gemini rate limit or free-tier quota exceeded (HTTP 429). Your selected model was not changed automatically.",
              },
            },
          ])
        );
      }
      return Promise.reject(new Error("offline test environment"));
    }) as typeof fetch;

    try {
      render(<App />);
      const trigger = await screen.findByTestId("model-selector-trigger");

      // Manually switch to Gemma 4 31B
      await user.click(trigger);
      const dropdown = screen.getByTestId("model-dropdown");
      await user.click(within(dropdown).getByRole("option", { name: /Gemma 4 31B/i }));
      expect(trigger).toHaveTextContent("Gemma 4 31B");

      const composer = screen.getByRole("textbox", { name: "Message input" });
      await user.type(composer, "Explain B+ trees in detail");
      await user.click(screen.getByRole("button", { name: "Send message" }));

      const banner = await screen.findByTestId("error-banner");
      expect(banner).toHaveTextContent("HTTP 429");
      expect(banner).toHaveClass("rate-limit");

      // User prompt restored cleanly so it is never lost
      expect(composer).toHaveValue("Explain B+ trees in detail");
      // Selected model MUST remain Gemma 4 31B (never auto-switched!)
      expect(trigger).toHaveTextContent("Gemma 4 31B");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});
