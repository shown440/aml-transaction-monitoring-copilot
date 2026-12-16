import "@testing-library/jest-dom/vitest";

import { afterEach, vi } from "vitest";
import { cleanup } from "@testing-library/react";

// Vite only injects import.meta.env for the app build, so tests need the
// required values set explicitly. The environment module validates them,
// which means a test run also proves the schema accepts a minimal config.
Object.assign(import.meta.env, {
  VITE_API_BASE_URL: "http://localhost:8000",
  VITE_CURRENCY_SYMBOL: "৳",
  VITE_USE_LAKH_CRORE_GROUPING: "true",
});

// antd's responsive components read matchMedia, which jsdom does not
// implement. Without this every render that touches a Grid throws.
Object.defineProperty(window, "matchMedia", {
  writable: true,
  value: vi.fn().mockImplementation((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })),
});

afterEach(() => {
  cleanup();
});
