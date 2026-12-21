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
//
// `addListener` and `removeListener` are the pre-2019 spelling, deprecated
// in the DOM standard but still what antd's responsive observer calls. A
// mock with only the modern pair satisfies the type and then throws
// `mql.addListener is not a function` the moment a Grid or a responsive
// Table mounts, so both pairs are present.
Object.defineProperty(window, "matchMedia", {
  writable: true,
  value: vi.fn().mockImplementation((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })),
});

afterEach(() => {
  cleanup();
});
