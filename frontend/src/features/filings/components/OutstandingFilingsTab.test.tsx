/**
 * Tests for the "who do we chase today?" list.
 *
 * What matters here is that the screen does not compute anything it
 * should be told. `days_waiting` and `overdue` come from the server,
 * measured against the deadline stored when the filing was transmitted,
 * so these tests assert the UI *renders* the server's answer rather than
 * deriving one of its own from the clock in the browser.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App as AntApp } from "antd";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { MemoryRouter } from "react-router-dom";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { OutstandingFilingsTab } from "@/features/filings/components/OutstandingFilingsTab";
import type { Filing, OutstandingFiling, User, UserRole } from "@/shared/types/domain";

const API = "http://localhost:8000/api/v1";

const useAuthMock = vi.hoisted(() => vi.fn());

vi.mock("@/features/auth/AuthProvider", () => ({
  useAuth: useAuthMock,
}));

const RANK: Readonly<Record<UserRole, number>> = {
  analyst: 0,
  supervisor: 1,
  compliance_officer: 2,
  admin: 3,
};

function buildAuthUser(role: UserRole): User {
  return {
    user_id: "USROUT",
    email: `${role}@example.com`,
    full_name: `A ${role}`,
    role,
    is_active: true,
    created_at: "2026-01-01T00:00:00Z",
    last_login_at: "2026-12-01T09:00:00Z",
    must_change_password: false,
    is_locked: false,
  };
}

function buildFiling(overrides: Partial<Filing> = {}): Filing {
  return {
    id: "FIL1",
    filing_ref: "STR-2026-000014",
    alert_id: "ALT86CE12F70FB5",
    filing_type: "str",
    status: "submitted",
    narrative_text: "Three sub-threshold cash deposits over three days.",
    evidence_hash: "b".repeat(64),
    narrative_id: null,
    drafted_by: "USROUT",
    drafted_at: "2026-11-01T09:00:00Z",
    approved_by: "USROUT2",
    approved_at: "2026-11-02T09:00:00Z",
    submitted_at: "2026-11-03T09:00:00Z",
    regulator_ack_ref: null,
    rejection_reason: null,
    is_submittable: false,
    ack_state: "awaiting",
    ack_state_label: "Awaiting acknowledgement",
    ack_due_at: "2026-11-08T09:00:00Z",
    acknowledged_at: null,
    is_outstanding: true,
    created_at: "2026-11-01T09:00:00Z",
    updated_at: "2026-11-03T09:00:00Z",
    ...overrides,
  };
}

/** Captured so a test can assert what the UI actually asked for. */
let lastQuery = "";
let page: { total: number; overdue: number; filings: OutstandingFiling[] } = {
  total: 0,
  overdue: 0,
  filings: [],
};

const server = setupServer(
  http.get(`${API}/filings/outstanding`, ({ request }) => {
    lastQuery = new URL(request.url).searchParams.get("overdue_only") ?? "";
    return HttpResponse.json(page);
  }),
);

beforeAll(() => {
  server.listen({ onUnhandledRequest: "error" });
});
afterEach(() => {
  server.resetHandlers();
  lastQuery = "";
  page = { total: 0, overdue: 0, filings: [] };
  vi.clearAllMocks();
});
afterAll(() => {
  server.close();
});

function renderTab(role: UserRole = "analyst"): ReturnType<typeof render> {
  useAuthMock.mockReturnValue({
    user: buildAuthUser(role),
    isLoading: false,
    login: vi.fn(),
    logout: vi.fn(),
    can: (minimum: UserRole) => RANK[role] >= RANK[minimum],
  });
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AntApp>
        <MemoryRouter>
          <OutstandingFilingsTab />
        </MemoryRouter>
      </AntApp>
    </QueryClientProvider>,
  );
}

describe("the chase list", () => {
  it("renders the server's wait and lateness rather than deriving them", async () => {
    page = {
      total: 1,
      overdue: 1,
      // A deliberately inconsistent pair: the deadline below is in the
      // past and `days_waiting` says 48. If the screen were doing its
      // own arithmetic from the dates, it would not print 48.
      filings: [{ filing: buildFiling(), days_waiting: 48, overdue: true }],
    };
    renderTab();

    expect(await screen.findByText(/48 days — overdue/)).toBeInTheDocument();
    expect(screen.getByText("STR-2026-000014")).toBeInTheDocument();
  });

  it("does not call a filing late when the server does not", async () => {
    page = {
      total: 1,
      overdue: 0,
      filings: [{ filing: buildFiling(), days_waiting: 2, overdue: false }],
    };
    renderTab();

    expect(await screen.findByText("2 days")).toBeInTheDocument();
    expect(screen.queryByText(/overdue/)).not.toBeInTheDocument();
  });

  it("asks the server to narrow the list rather than filtering it here", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    page = {
      total: 2,
      overdue: 1,
      filings: [
        { filing: buildFiling(), days_waiting: 48, overdue: true },
        {
          filing: buildFiling({ id: "FIL2", filing_ref: "CTR-2026-000003" }),
          days_waiting: 1,
          overdue: false,
        },
      ],
    };
    renderTab();
    await screen.findByText("STR-2026-000014");

    await user.click(screen.getByRole("switch"));

    await waitFor(() => {
      expect(lastQuery).toBe("true");
    });
  });

  it("says plainly when every transmitted filing has been answered", async () => {
    renderTab();
    expect(
      await screen.findByText(/every transmitted filing has been answered/i),
    ).toBeInTheDocument();
  });
});
