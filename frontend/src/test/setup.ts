import "@testing-library/jest-dom/vitest";

import { afterEach, vi } from "vitest";
import { cleanup, configure } from "@testing-library/react";

// Testing Library polls for an element for one second before giving up.
// That ceiling is independent of the test's own timeout: a test allowed
// thirty seconds still fails after one if it is waiting on `findBy…`.
//
// One second is enough on a developer's machine and not enough on a shared
// CI runner, where mounting a page, answering its requests and painting a
// table can take several. The failure it produces is the worst kind — a
// correct test, red only on the slower machine, with a message ("Unable to
// find role=button") that points at the component rather than at the clock.
//
// Five seconds removes the margin problem without hiding a real one: an
// element that is genuinely absent still fails, four seconds later.
configure({ asyncUtilTimeout: 5000 });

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

// antd measures the scrollbar before it locks the page behind a Modal or a
// Drawer, and rc-util does that by asking for the `::-webkit-scrollbar`
// pseudo-element: `getComputedStyle(element, "::-webkit-scrollbar")`.
//
// jsdom does not implement pseudo-element styles. It does not throw and it
// does not change the result — look at its `getComputedStyle` and you will
// see the pseudo-element argument reported to the virtual console and then
// *ignored*, with the element's own declaration returned either way. What it
// does do is print a seven-frame "Error: Not implemented" stack to stderr on
// every single render that opens a Modal, a Drawer or a scrollable Table.
//
// On a CI run that is hundreds of stack traces with the word "Error" in them,
// sitting in a job whose real failures look exactly the same. Noise that
// looks like a failure trains everyone to stop reading the log, so it is
// removed at the source: drop the argument jsdom ignores anyway. Because
// jsdom ignores it, the value every caller receives is unchanged — this
// silences a message, it does not fake a behaviour.
const computedStyle = window.getComputedStyle.bind(window);
window.getComputedStyle = ((element: Element) =>
  computedStyle(element)) as typeof window.getComputedStyle;

afterEach(() => {
  cleanup();
});
