/**
 * Tests for the ad-hoc screening screen.
 *
 * This screen is where the architecture is demonstrated rather than
 * described, so the tests protect the three claims it makes:
 *
 * 1. **Rules only means rules only.** The deterministic button must post
 *    to the route that runs no model, performs no writes, and the result
 *    must say so — pointing a sceptical reviewer at it is the clearest
 *    answer to "is the LLM deciding this?".
 * 2. **Narrating and storing are opt-in.** A screen that quietly wrote
 *    cases into the shared queue every time somebody experimented with a
 *    batch would make the queue untrustworthy, so the flags default to
 *    false and the page warns before storing.
 * 3. **A float amount never reaches the API.** `0.1 + 0.2` is
 *    `0.30000000000000004`, and a rule that fires at exactly ten lakh
 *    must not depend on which side of a rounding error it lands. The
 *    paste is refused in the browser, with the reason, rather than
 *    returning a 422 that says `Input should be a valid string`.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App as AntApp } from "antd";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { MemoryRouter } from "react-router-dom";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";

import { ScreeningPage } from "@/features/screening/ScreeningPage";
import type { ScreenedAlert, ScreeningResult } from "@/shared/types/domain";

const API = "http://localhost:8000/api/v1";

function buildScreenedAlert(overrides: Partial<ScreenedAlert> = {}): ScreenedAlert {
  return {
    alert_id: "ALT86CE12F70FB5",
    account_no: "0012345678901",
    customer_id: "CUS0000001",
    created_at: "2026-01-05T16:00:00Z",
    as_of: "2026-01-05T16:00:00Z",
    txn_ids: ["TXN0000000001", "TXN0000000002"],
    rule_hits: [
      {
        rule_id: "R001",
        rule_name: "Structuring below the reporting threshold",
        severity: "high",
        score: 30,
        typology: "structuring",
        regulation_ref: "BFIU Circular 26, clause 4",
        evidence: { deposit_count: 2, aggregate_amount: "2100000.00" },
      },
    ],
    rule_ids: ["R001"],
    total_score: 30,
    score_breakdown: { R001: 30 },
    hit_counts: { R001: 1 },
    risk_level: "medium",
    requires_ctr: true,
    requires_str: false,
    evidence_hash: "c".repeat(64),
    status: "open",
    assigned_to: null,
    ...overrides,
  };
}

function buildRun(alerts: readonly ScreenedAlert[]): ScreeningResult {
  return {
    run_id: "RUN0000000001",
    transactions_screened: 2,
    accounts_screened: 1,
    alerts_raised: alerts.length,
    alerts,
    narratives: [],
    rules_duration_ms: 11,
    narrative_duration_ms: 0,
    llm_calls_made: 0,
    llm_calls_avoided: 2,
    flag_rate_pct: 50,
    metrics: null,
  };
}

interface Captured {
  readonly path: string;
  readonly body: Record<string, unknown>;
  readonly idempotencyKey: string | null;
}

/** Every screening request the page made, in order. */
let captured: Captured[] = [];
let rulesOnlyStatus = 200;

const server = setupServer(
  http.post(`${API}/screen/rules-only`, async ({ request }) => {
    captured.push({
      path: "/screen/rules-only",
      body: (await request.json()) as Record<string, unknown>,
      idempotencyKey: request.headers.get("Idempotency-Key"),
    });
    if (rulesOnlyStatus !== 200) {
      return HttpResponse.json({ detail: "The engine is unavailable." }, { status: rulesOnlyStatus });
    }
    return HttpResponse.json([buildScreenedAlert()]);
  }),
  http.post(`${API}/screen`, async ({ request }) => {
    captured.push({
      path: "/screen",
      body: (await request.json()) as Record<string, unknown>,
      idempotencyKey: request.headers.get("Idempotency-Key"),
    });
    return HttpResponse.json(buildRun([buildScreenedAlert()]));
  }),
);

beforeAll(() => {
  server.listen({ onUnhandledRequest: "error" });
});
afterEach(() => {
  server.resetHandlers();
  captured = [];
  rulesOnlyStatus = 200;
});
afterAll(() => {
  server.close();
});

function renderScreening(): ReturnType<typeof render> {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AntApp>
        <MemoryRouter>
          <ScreeningPage />
        </MemoryRouter>
      </AntApp>
    </QueryClientProvider>,
  );
}

function batchBox(): HTMLTextAreaElement {
  return screen.getByLabelText("Transaction batch as JSON");
}

/** Replaces the paste without typing a few hundred characters one by one. */
async function paste(
  user: ReturnType<typeof userEvent.setup>,
  json: string,
): Promise<void> {
  await user.clear(batchBox());
  await user.click(batchBox());
  await user.paste(json);
}

const ONE_VALID = JSON.stringify([
  {
    txn_id: "TXN0000000001",
    account_no: "0012345678901",
    customer_id: "CUS0000001",
    occurred_at: "2026-01-05T10:15:00Z",
    amount: "1200000.00",
    txn_type: "cash_deposit",
  },
]);

describe("the screening screen", () => {
  it("counts the pasted batch before anything is run", async () => {
    renderScreening();

    // The shipped sample, parsed on render: the count and any problem are
    // visible before a button is pressed rather than after a round trip.
    expect(await screen.findByText("2 transactions ready.")).toBeInTheDocument();
    expect(captured).toHaveLength(0);
  });

  it("loads a sample batch on request", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    renderScreening();

    await user.click(screen.getByRole("button", { name: "Circular transfers" }));

    // Three legs around a cycle — the batch for the two graph rules.
    expect(await screen.findByText("3 transactions ready.")).toBeInTheDocument();
    expect(batchBox().value).toContain("counterparty_account_no");
  });

  it("refuses a float amount in the browser, and says why", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    renderScreening();

    await paste(
      user,
      '[{"txn_id":"T1","account_no":"A1","customer_id":"C1","occurred_at":"2026-01-05T10:15:00Z","amount":1200000.10,"txn_type":"cash_deposit"}]',
    );

    expect(await screen.findByText(/A JSON number is a float and is refused/)).toBeInTheDocument();
    // Both routes are closed while the batch is unusable, so the mistake
    // is never explained by a 422 from the server.
    expect(screen.getByRole("button", { name: /Run rules only/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: /Run full pipeline/ })).toBeDisabled();
    expect(captured).toHaveLength(0);
  });

  it("runs the deterministic route with no model and no writes", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    renderScreening();

    await paste(user, ONE_VALID);
    await screen.findByText("1 transactions ready.");
    await user.click(screen.getByRole("button", { name: /Run rules only/ }));

    await waitFor(() => {
      expect(captured).toHaveLength(1);
    });
    expect(captured[0]?.path).toBe("/screen/rules-only");
    // No `narrate` and no `persist`: this route cannot do either, and
    // sending them would imply it could.
    expect(captured[0]?.body).toEqual({
      transactions: JSON.parse(ONE_VALID),
      customers: [],
    });
    expect(await screen.findByText("Deterministic result · 1 alerts")).toBeInTheDocument();
    expect(await screen.findByText(/nothing was stored/)).toBeInTheDocument();
  });

  it("leaves narrating and storing off unless they are ticked", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    renderScreening();

    await paste(user, ONE_VALID);
    await screen.findByText("1 transactions ready.");
    await user.click(screen.getByRole("button", { name: /Run full pipeline/ }));

    await waitFor(() => {
      expect(captured).toHaveLength(1);
    });
    expect(captured[0]?.body).toMatchObject({ narrate: false, persist: false });
    // Minted per attempt: a request retried after a timeout must not
    // ingest the same batch twice and double-count every metric from it.
    expect(captured[0]?.idempotencyKey).toMatch(/\S/);
  });

  it("sends the flags the analyst actually ticked, and warns before storing", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    renderScreening();

    await paste(user, ONE_VALID);
    await screen.findByText("1 transactions ready.");
    await user.click(screen.getByRole("checkbox", { name: "Draft narratives" }));
    await user.click(screen.getByRole("checkbox", { name: "Store the run" }));

    // The warning appears before the run, not after it.
    expect(await screen.findByText(/appear in the queue for every analyst/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Run full pipeline/ }));

    await waitFor(() => {
      expect(captured).toHaveLength(1);
    });
    expect(captured[0]?.path).toBe("/screen");
    expect(captured[0]?.body).toMatchObject({ narrate: true, persist: true });
    expect(await screen.findByText("Pipeline result · 1 alerts")).toBeInTheDocument();
    // The run statistics, including the claim this project is built on.
    expect(screen.getByText("Model calls")).toBeInTheDocument();
    expect(screen.getByText(/2 avoided/)).toBeInTheDocument();
  });

  it("surfaces a failed run instead of an empty result", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    rulesOnlyStatus = 503;
    renderScreening();

    await paste(user, ONE_VALID);
    await screen.findByText("1 transactions ready.");
    await user.click(screen.getByRole("button", { name: /Run rules only/ }));

    expect(await screen.findByRole("button", { name: /Try again|Retry/ })).toBeInTheDocument();
    // No result panel: a failed run must not read as "no alerts found".
    expect(screen.queryByText(/Deterministic result/)).not.toBeInTheDocument();
  });
});
