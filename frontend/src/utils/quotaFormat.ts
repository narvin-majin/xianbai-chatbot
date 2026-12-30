export type QuotaTone = "normal" | "warn" | "exhausted";

export function formatCompactLimit(limit: number | null | undefined): string {
  if (limit === null || limit === undefined || limit <= 0) {
    return "Unlimited";
  }
  if (limit >= 1000) {
    const k = limit / 1000;
    const rounded = Math.round(k * 10) / 10;
    const text = Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(1);
    return `${text}k`;
  }
  return String(limit);
}

export function formatCompactQuotaBadge(
  used: number,
  limit: number | null | undefined
): string {
  const safeUsed = Math.max(0, Math.floor(used || 0));
  return `${safeUsed}/${formatCompactLimit(limit)}`;
}

export function getQuotaTone(
  used: number,
  limit: number | null | undefined,
  exhausted = false
): QuotaTone {
  if (exhausted) return "exhausted";
  if (limit === null || limit === undefined || limit <= 0) return "normal";
  if (used >= limit) return "exhausted";
  if (used / limit >= 0.8) return "warn";
  return "normal";
}

export function formatQuotaTooltip(params: {
  used: number;
  limit: number | null | undefined;
  remaining?: number | null;
  exhausted?: boolean;
  resetsAtPt?: string | null;
}): string {
  const resetText = params.resetsAtPt
    ? `Resets ${new Date(params.resetsAtPt).toLocaleTimeString([], {
        hour: "2-digit",
        minute: "2-digit",
      })} local time`
    : "Resets midnight Pacific Time";

  if (params.exhausted) {
    return `Daily quota reached (${params.used} used) · ${resetText}`;
  }
  if (params.limit === null || params.limit === undefined || params.limit <= 0) {
    return `${params.used} used today · Unlimited RPD · ${resetText}`;
  }
  const rem =
    params.remaining !== null && params.remaining !== undefined
      ? params.remaining
      : Math.max(0, params.limit - params.used);
  return `${rem.toLocaleString("en-US")} remaining today (${params.used}/${params.limit}) · ${resetText}`;
}

export function getShortPillModelLabel(label: string): string {
  const clean = label.trim();
  const liteMatch = clean.match(/^Gemini\s+(\d+(?:\.\d+)?)\s+Flash-Lite$/i);
  if (liteMatch) return `${liteMatch[1]} Lite`;
  const gemmaMatch = clean.match(/^Gemma\s+\d+\s+([0-9]+[A-Za-z]?)$/i);
  if (gemmaMatch) return `Gemma ${gemmaMatch[1]}`;
  return clean.replace(/^Gemini\s+/i, "");
}
