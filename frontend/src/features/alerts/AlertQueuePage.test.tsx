/**
 * Tests for the analyst queue.
 *
 * Two properties of this screen are worth protecting, and both are easy
 * to break by accident:
 *
 * 1. **The filters live in the URL, and the server does the filtering.**
 *    A filtered queue is a shareable link between an analyst and a
 *    supervisor, and the list itself reaches tens of thousands of open
 *    cases — so every narrowing has to reach the API as a query
 *    parameter. A regression that filters client-side would still look
 *    right on a three-row fixture, which is why these tests assert the
 *    request the page *made* rather than only the rows it painted.
 *
 * 2. **A malformed page number must not read as "no alerts".**
 *    `?page=` or `?page=abc` parses to `NaN`; an offset of `NaN` returns
 *    nothing, and an empty queue is the one wrong answer an analyst will
 *    believe. The fallback to page 1 is asserted directly.
 *
 * The badges are checked too, because CTR and STR are independent
 * obligations: collapsing them into one "reportable" flag produces either
 * over-filing or under-filing, and it is the most common modelling error
 * in this domain.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App as AntApp } from "antd";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import type { ReactNode } from "react";

import { AlertQueuePage } from "@/features/alerts/AlertQueuePage";
import type { AlertSummary, Paged, RuleCatalogue, ServiceMeta } from "@/shared/types/domain";

const API = "http://localhost:8000/api/v1";
/** `/meta` is served off the root, not behind the v1 prefix. */
const ROOT = "http://localhost:8000";

function buildAlert(overrides: Partial<AlertSummary> = {}): AlertSummary {
  return {
    alert_id: "ALT86CE12F70FB5",
    account_no: "0012345678901",
    customer_id: "CUS0000001",
    created_at: "2026-12-01T09:00:00Z",
    as_of: "2026-12-01T09:00:00Z",
    total_score: 72,
    risk_level: "high",
    rule_ids: ["R001", "R005"],
    requires_ctr: true,
    requires_str: false,
    status: "in_review",
    assigned_to: null,
    txn_count: 14,
    ...overrides,
  };
}

function buildPage(items: readonly AlertSummary[], total = items.length): Paged<AlertSummary> {
  return { items, total, limit: 25, offset: 0, has_more: total > items.length };
}

const CATALOGUE: RuleCatalogue = {
  jurisdiction: "Bangladesh",
  regulator: "BFIU",
  currency: "BDT",
  risk_bands: { medium_from: 30, high_from: 55, critical_from: 80, score_cap: 100 },
  narrate_from_level: "high",
  rule_count: 2,
  rules: [
    {
      rule_id: "R001",
      rule_name: "Structuring below the reporting threshold",
      severity: "high",
      score: 30,
      typology: "structuring",
      regulation_ref: "BFIU Circular 26, clause 4",
      description: "Several sub-threshold cash deposits in a short window.",
      threshold_summary: "3 deposits within 7 days",
      parameters: { structuring_min_deposits: "3", structuring_window_days: "7" },
    },
    {
      rule_id: "R005",
      rule_name: "Velocity spike",
      severity: "medium",
      score: 20,
      typology: "velocity_spike",
      regulation_ref: "BFIU Circular 26, clause 9",
      description: "Transaction count far above the account's own baseline.",
      threshold_summary: "median x 4, floor 20 per day",
      parameters: { velocity_baseline_multiplier: "4.0", velocity_max_txn_per_day: "20" },
    },
  ],
};

const META = {
  branding: { regulator_name: "BFIU" },
  risk_bands: CATALOGUE.risk_bands,
} as unknown as ServiceMeta;

/** Every `/alerts` request the page made, newest last. */
let requests: URL[] = [];
let response: Paged<AlertSummary> = buildPage([]);

const server = setupServer(
  http.get(`${API}/alerts`, ({ request }) => {
    requests.push(new URL(request.url));
    return HttpResponse.json(response);
  }),
  http.get(`${API}/rules`, () => HttpResponse.json(CATALOGUE)),
  http.get(`${ROOT}/meta`, () => HttpResponse.json(META)),
);

beforeAll(() => {
  server.listen({ onUnhandledRequest: "error" });
});
afterEach(() => {
  server.resetHandlers();
  requests = [];
  response = buildPage([]);
});
afterAll(() => {
  server.close();
});

/** Surfaces the router's URL so a filter change can be asserted on it. */
function LocationProbe(): ReactNode {
  const location = useLocation();
  return <span data-testid="url">{`${location.pathname}${location.search}`}</span>;
}

function renderQueue(url = "/alerts"): ReturnType<typeof render> {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AntApp>
        <MemoryRouter initialEntries={[url]}>
          <AlertQueuePage />
          <LocationProbe />
        </MemoryRouter>
      </AntApp>
    </QueryClientProvider>,
  );
}

/** The last `/alerts` request, once at least one has been made. */
async function lastRequest(): Promise<URL> {
  await waitFor(() => {
    expect(requests.length).toBeGreaterThan(0);
  });
  const url = requests[requests.length - 1];
  if (url === undefined) throw new Error("no request was made");
  return url;
}

describe("the alert queue", () => {
  it("renders the server's verdict for each row", async () => {
    response = buildPage([buildAlert()]);
    renderQueue();

    const row = await screen.findByRole("row", { name: /ALT86CE12F70FB5/ });
    // Severity and score together: the band is what an analyst triages
    // on, the score is the tie-break within it.
    expect(within(row).getByText("HIGH · 72")).toBeInTheDocument();
    expect(within(row).getByText("In Review")).toBeInTheDocument();
    expect(within(row).getByText("0012345678901")).toBeInTheDocument();
    expect(within(row).getByText("14")).toBeInTheDocument();
  });

  it("keeps the two reporting obligations apart", async () => {
    response = buildPage([
      buildAlert({ alert_id: "ALTCTRONLY", requires_ctr: true, requires_str: false }),
      buildAlert({ alert_id: "ALTSTRONLY", requires_ctr: false, requires_str: true }),
      buildAlert({ alert_id: "ALTNEITHER", requires_ctr: false, requires_str: false }),
    ]);
    renderQueue();

    const ctrRow = await screen.findByRole("row", { name: /ALTCTRONLY/ });
    expect(within(ctrRow).getByText("CTR")).toBeInTheDocument();
    expect(within(ctrRow).queryByText("STR")).not.toBeInTheDocument();

    const strRow = screen.getByRole("row", { name: /ALTSTRONLY/ });
    expect(within(strRow).getByText("STR")).toBeInTheDocument();
    expect(within(strRow).queryByText("CTR")).not.toBeInTheDocument();

    const neitherRow = screen.getByRole("row", { name: /ALTNEITHER/ });
    expect(within(neitherRow).queryByText("CTR")).not.toBeInTheDocument();
    expect(within(neitherRow).queryByText("STR")).not.toBeInTheDocument();
  });

  it("asks the server for exactly the filters named in the URL", async () => {
    response = buildPage([buildAlert()]);
    renderQueue(
      "/alerts?status=open&status=in_review&risk=critical&rule=R005&account=0012345678901&mine=1&str=1",
    );

    const url = await lastRequest();
    // Repeated rather than comma-joined: the API reads these as a list,
    // and a joined value would silently match nothing.
    expect(url.searchParams.getAll("status")).toEqual(["open", "in_review"]);
    expect(url.searchParams.getAll("risk_level")).toEqual(["critical"]);
    expect(url.searchParams.get("rule_id")).toBe("R005");
    expect(url.searchParams.get("account_no")).toBe("0012345678901");
    expect(url.searchParams.get("assigned_to_me")).toBe("true");
    expect(url.searchParams.get("requires_str")).toBe("true");
  });

  it("leaves a filter out of the request when the URL does not set it", async () => {
    response = buildPage([buildAlert()]);
    renderQueue();

    const url = await lastRequest();
    expect(url.searchParams.has("status")).toBe(false);
    expect(url.searchParams.has("rule_id")).toBe(false);
    expect(url.searchParams.has("account_no")).toBe(false);
    // `requires_str` is absent rather than `false`: "not filtered on" and
    // "only alerts with no STR obligation" are different questions.
    expect(url.searchParams.has("requires_str")).toBe(false);
  });

  it("pages on the server, by offset", async () => {
    response = { ...buildPage([buildAlert()], 140), offset: 50 };
    renderQueue("/alerts?page=3");

    const url = await lastRequest();
    expect(url.searchParams.get("limit")).toBe("25");
    expect(url.searchParams.get("offset")).toBe("50");
  });

  it("falls back to the first page when the page number is malformed", async () => {
    response = buildPage([buildAlert()], 140);
    renderQueue("/alerts?page=not-a-number");

    const url = await lastRequest();
    // Not `NaN`, which the API would reject, and not an empty table —
    // which an analyst would read as "nothing is open".
    expect(url.searchParams.get("offset")).toBe("0");
    expect(await screen.findByText("ALT86CE12F70FB5")).toBeInTheDocument();
  });

  it("treats a page number below one the same way", async () => {
    response = buildPage([buildAlert()], 140);
    renderQueue("/alerts?page=0");

    expect((await lastRequest()).searchParams.get("offset")).toBe("0");
  });

  it("returns to the first page when a filter changes", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    response = buildPage([buildAlert()], 140);
    renderQueue("/alerts?page=4");

    await screen.findByText("ALT86CE12F70FB5");
    await user.click(screen.getByRole("checkbox", { name: "Assigned to me" }));

    await waitFor(() => {
      expect(screen.getByTestId("url").textContent).toContain("mine=1");
    });
    // Staying on page 4 of a narrower result set shows an empty table
    // that reads as "no alerts".
    expect(screen.getByTestId("url").textContent).not.toContain("page=");
    await waitFor(() => {
      expect(requests[requests.length - 1]?.searchParams.get("offset")).toBe("0");
    });
  });

  it("filters by rule when a rule tag is clicked", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    response = buildPage([buildAlert()]);
    renderQueue();

    const row = await screen.findByRole("row", { name: /ALT86CE12F70FB5/ });
    await user.click(within(row).getByText("R005"));

    await waitFor(() => {
      expect(screen.getByTestId("url").textContent).toContain("rule=R005");
    });
    await waitFor(() => {
      expect(requests[requests.length - 1]?.searchParams.get("rule_id")).toBe("R005");
    });
  });

  it("explains an empty queue instead of showing a bare table", async () => {
    response = buildPage([]);
    renderQueue();

    expect(await screen.findByText(/No alerts match these filters/)).toBeInTheDocument();
  });

  it("offers a retry rather than an empty queue when the request fails", async () => {
    server.use(
      http.get(`${API}/alerts`, () =>
        HttpResponse.json({ detail: "Service unavailable" }, { status: 503 }),
      ),
    );
    renderQueue();

    expect(await screen.findByRole("button", { name: /Try again|Retry/ })).toBeInTheDocument();
  });
});
