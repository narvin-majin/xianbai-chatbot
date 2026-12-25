import "@testing-library/jest-dom";
import { vi } from "vitest";

// jsdom does not implement scrollIntoView or URL.createObjectURL
Element.prototype.scrollIntoView = vi.fn();

if (!URL.createObjectURL) {
  URL.createObjectURL = vi.fn(() => "blob:mock-artifact");
}
if (!URL.revokeObjectURL) {
  URL.revokeObjectURL = vi.fn();
}

// Default fetch mock so offline unit tests never hit a real backend
globalThis.fetch = vi.fn(() => Promise.reject(new Error("offline test environment"))) as typeof fetch;
