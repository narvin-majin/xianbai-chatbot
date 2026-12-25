import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { UsageFooter } from "../src/components/UsageFooter";
import { UsageModal } from "../src/components/UsageModal";
import type { UsageSummary } from "../src/types/chat";

const BASE_USAGE: UsageSummary = {
  conversation_id: "conv-1",
  model: "gemini-2.5-flash",
  context_used: 1200,
  context_limit: 100_000,
  context_estimated: false,
  input_tokens: 900,
  output_tokens: 300,
  daily_input_tokens: 900,
  daily_output_tokens: 300,
  daily_requests: 3,
  daily_request_limit: 100,
  rpm_used: 1,
  rpm_limit: 15,
  tpm_used: 1200,
  tpm_limit: 250_000,
  per_model: [
    {
      model: "gemini-2.5-flash",
      daily_requests: 3,
      rpm_used: 1,
      tpm_used: 1200,
      input_tokens: 900,
      output_tokens: 300,
      measured_requests: 2,
      estimated_requests: 1,
      rpm_limit: 15,
      tpm_limit: 250_000,
      daily_request_limit: 100,
    },
  ],
  recent_requests: [
    {
      id: 1,
      conversation_id: "conv-1",
      model: "gemini-2.5-flash",
      input_tokens: 450,
      output_tokens: 150,
      total_tokens: 600,
      request_type: "chat",
      estimated: false,
      timestamp: "2026-12-23T12:00:00Z",
    },
  ],
  quota_reset_label: "09h 15m",
  quota_reset_timezone: "America/Los_Angeles",
  seconds_until_reset: 33_300,
  voice_duration_seconds: 0,
  voice_duration_label: "0m · Not started",
  api_charges_label: "₹0.00 · Free Tier (No billing linked)",
  billing_status: "Free Tier (No billing linked)",
  measured_requests: 2,
  estimated_requests: 1,
  estimated: true,
  source: "sqlite",
  thresholds: {
    warn_percent: 70,
    summarize_percent: 80,
    hard_limit_percent: 90,
  },
};

describe("UsageFooter and UsageModal", () => {
  it("renders Measured badge and collapse/expand toggle on UsageFooter", async () => {
    const user = userEvent.setup();
    render(<UsageFooter usage={BASE_USAGE} onOpenUsageDetails={vi.fn()} />);

    expect(screen.getByTestId("context-estimation-badge")).toHaveTextContent("Measured");
    expect(screen.getByTestId("context-usage-value")).toHaveTextContent("1,200 / 100,000");
    expect(screen.getByTestId("daily-requests-value")).toHaveTextContent("3 / 100");
    expect(screen.getByTestId("quota-reset-value")).toHaveTextContent("09h 15m");
    expect(screen.getByTestId("usage-stats-row")).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Collapse usage details" }));
    expect(screen.queryByTestId("usage-stats-row")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Expand usage details" }));
    expect(screen.getByTestId("usage-stats-row")).toBeVisible();
  });

  it("renders Unavailable / Unconfigured when limits are null", () => {
    const unconfigured: UsageSummary = {
      ...BASE_USAGE,
      context_limit: null,
      context_estimated: true,
      daily_request_limit: null,
      rpm_limit: null,
      tpm_limit: null,
    };

    render(<UsageFooter usage={unconfigured} onOpenUsageDetails={vi.fn()} />);
    expect(screen.getByTestId("context-estimation-badge")).toHaveTextContent("Estimated");
    expect(screen.getByTestId("context-usage-value")).toHaveTextContent("1,200 / Unconfigured");
    expect(screen.getByTestId("daily-requests-value")).toHaveTextContent("3 / Unconfigured");

    render(<UsageModal open={true} onClose={vi.fn()} usage={unconfigured} />);
    expect(screen.getByTestId("measured-badge")).toHaveTextContent("Measured: 2");
    expect(screen.getByTestId("estimated-badge")).toHaveTextContent("Estimated: 1");
    expect(screen.getByText("0m · Not started")).toBeInTheDocument();
    expect(screen.getAllByText(/Unavailable \/ Unconfigured/).length).toBeGreaterThanOrEqual(4);
    expect(screen.getByText("Per-model breakdown")).toBeInTheDocument();
    expect(screen.getByText("Recent requests")).toBeInTheDocument();
  });
});
