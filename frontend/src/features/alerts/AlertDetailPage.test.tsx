/**
 * Tests for the case file, and chiefly for its disposition form.
 *
 * A disposition is the one irreversible thing an analyst does on this
 * screen: it records a conclusion against their name, moves the case, and
 * is read years later by somebody reconstructing why an account was or
 * was not reported. So the form is tested for the mistakes that would
 * damage that record:
 *
 * 1. a conclusion, a destination status or a rationale missing — none of
 *    the three may be inferred, and the request must not leave the
 *    browser without them;
 * 2. a rationale too thin to mean anything ("FP" is not a rationale a
 *    regulator accepts three years later) — the database enforces the
 *    same floor, and the form must not let the analyst discover that
 *    through a 422;
 * 3. the conclusion and the status change arriving as two separate
 *    actions, which is how an audit ends up with a closed case and no
 *    recorded reasoning;
 * 4. the screen offering a transition this role may not perform, which
 *    the API would refuse with a 403.
 *
 * `CaseFilePanel` is stubbed out. It has its own suite, it fetches a
 * vocabulary and an attachment list of its own, and none of that is what
 * these tests are about.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App as AntApp } from "antd";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { AlertDetailPage } from "@/features/alerts/AlertDetailPage";
import { paths } from "@/shared/config/paths";
import type { AlertDetail, ServiceMeta, User, UserRole } from "@/shared/types/domain";

const API = "http://localhost:8000/api/v1";
/** `/meta` is served off the root, not behind the v1 prefix. */
const ROOT = "http://localhost:8000";
const ALERT_ID = "ALT86CE12F70FB5";

const useAuthMock = vi.hoisted(() => vi.fn());

vi.mock("@/features/auth/AuthProvider", () => ({
  useAuth: useAuthMock,
}));

vi.mock("@/features/casework/components/CaseFilePanel", () => ({
  CaseFilePanel: () => null,
}));

const RANK: Readonly<Record<UserRole, number>> = {
  analyst: 0,
  supervisor: 1,
  compliance_officer: 2,
  admin: 3,
};

function buildAuthUser(role: UserRole): User {
  return {
    user_id: "USRDET",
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

function buildAlert(overrides: Partial<AlertDetail> = {}): AlertDetail {
  return {
    alert_id: ALERT_ID,
    account_no: "0012345678901",
    customer_id: "CUS0000001",
    created_at: "2026-12-01T09:00:00Z",
    as_of: "2026-12-01T09:00:00Z",
    total_score: 72,
    risk_level: "high",
    rule_ids: ["R001"],
    requires_ctr: false,
    requires_str: true,
    status: "in_review",
    assigned_to: "USRDET",
    txn_count: 3,
    txn_ids: ["TXN0000000001", "TXN0000000002", "TXN0000000003"],
    evidence_hash: "a".repeat(64),
    rule_hits: [
      {
        rule_id: "R001",
        rule_name: "Structuring below the reporting threshold",
        severity: "high",
        score: 30,
        typology: "structuring",
        regulation_ref: "BFIU Circular 26, clause 4",
        evidence: { deposit_count: 3, window_days: 7, aggregate_amount: "2850000.00" },
      },
    ],
    narratives: [],
    dispositions: [],
    allowed_transitions: ["escalated", "closed_false_positive"],
    ...overrides,
  };
}

const META = {
  branding: { regulator_name: "BFIU" },
  risk_bands: { medium_from: 30, high_from: 55, critical_from: 80, score_cap: 100 },
} as unknown as ServiceMeta;

/** Disposition request bodies, in the order the page sent them. */
let posted: Record<string, unknown>[] = [];
let alert: AlertDetail = buildAlert();
let dispositionStatus = 201;

const server = setupServer(
  http.get(`${API}/alerts/${ALERT_ID}`, () => HttpResponse.json(alert)),
  http.get(`${ROOT}/meta`, () => HttpResponse.json(META)),
  http.post(`${API}/alerts/${ALERT_ID}/disposition`, async ({ request }) => {
    posted.push((await request.json()) as Record<string, unknown>);
    if (dispositionStatus !== 201) {
      return HttpResponse.json(
        { detail: "This case is awaiting supervisor approval." },
        { status: dispositionStatus },
      );
    }
    return HttpResponse.json(
      { alert_id: ALERT_ID, outcome: "true_positive", status: "escalated" },
      { status: 201 },
    );
  }),
);

beforeAll(() => {
  server.listen({ onUnhandledRequest: "error" });
});
afterEach(() => {
  server.resetHandlers();
  posted = [];
  alert = buildAlert();
  dispositionStatus = 201;
  vi.clearAllMocks();
});
afterAll(() => {
  server.close();
});

function renderCase(role: UserRole = "analyst"): ReturnType<typeof render> {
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
        <MemoryRouter initialEntries={[paths.alertDetail(ALERT_ID)]}>
          <Routes>
            <Route path={paths.alertDetail()} element={<AlertDetailPage />} />
          </Routes>
        </MemoryRouter>
      </AntApp>
    </QueryClientProvider>,
  );
}

/** antd's modal mask and dropdowns read as unclickable under jsdom. */
function setupUser(): ReturnType<typeof userEvent.setup> {
  return userEvent.setup({ pointerEventsCheck: 0 });
}

/** Opens the modal, once the case itself has loaded. */
async function openDisposition(
  user: ReturnType<typeof userEvent.setup>,
): Promise<HTMLElement> {
  await screen.findByText(ALERT_ID);
  await user.click(screen.getByRole("button", { name: "Record disposition" }));
  return await screen.findByRole("dialog");
}

/** Picks an option from an antd `Select` by the form label above it. */
async function choose(
  user: ReturnType<typeof userEvent.setup>,
  label: string,
  optionText: string | RegExp,
): Promise<void> {
  await user.click(screen.getByLabelText(label));
  const option = await screen.findByTitle(optionText);
  await user.click(option);
}

describe("the case file", () => {
  it("shows the rule findings and their evidence before anything else", async () => {
    renderCase();

    expect(await screen.findByText("Structuring below the reporting threshold")).toBeInTheDocument();
    expect(screen.getByText("deterministic")).toBeInTheDocument();
    // The citation an auditor walks back to the clause with.
    expect(screen.getByText(/BFIU Circular 26, clause 4/)).toBeInTheDocument();
  });

  it("says plainly when no narrative has been drafted", async () => {
    renderCase();

    expect(await screen.findByText("No narrative yet")).toBeInTheDocument();
  });
});

describe("the disposition form", () => {
  it("refuses to submit without a conclusion, a destination and a rationale", async () => {
    const user = setupUser();
    renderCase();
    const dialog = await openDisposition(user);

    await user.click(within(dialog).getByRole("button", { name: "Record" }));

    expect(await screen.findByText("Choose a conclusion.")).toBeInTheDocument();
    expect(screen.getByText("Choose the next status.")).toBeInTheDocument();
    expect(screen.getByText("A rationale is required.")).toBeInTheDocument();
    // Nothing reached the server: an incomplete disposition is not a
    // disposition the API should have to reject.
    expect(posted).toHaveLength(0);
  });

  it("refuses a rationale too thin to be read in an audit", async () => {
    const user = setupUser();
    renderCase();
    const dialog = await openDisposition(user);

    await choose(user, "Conclusion", /False positive/);
    await choose(user, "Move case to", "Closed False Positive");
    await user.type(screen.getByLabelText("Rationale"), "FP");
    await user.click(within(dialog).getByRole("button", { name: "Record" }));

    expect(await screen.findByText(/at least 10 characters/)).toBeInTheDocument();
    expect(posted).toHaveLength(0);
  });

  it("records the conclusion and the status change as one action", async () => {
    const user = setupUser();
    renderCase();
    const dialog = await openDisposition(user);

    await choose(user, "Conclusion", /True positive/);
    await choose(user, "Move case to", "Escalated");
    await user.type(
      screen.getByLabelText("Rationale"),
      "Three sub-threshold counter deposits over three days, no trade or payroll explanation on file.",
    );
    await user.click(within(dialog).getByRole("button", { name: "Record" }));

    await waitFor(() => {
      expect(posted).toHaveLength(1);
    });
    // One request, carrying both facts. Two requests would leave a window
    // in which the case has moved and nothing says why.
    expect(posted[0]).toEqual({
      outcome: "true_positive",
      next_status: "escalated",
      rationale:
        "Three sub-threshold counter deposits over three days, no trade or payroll explanation on file.",
    });
  });

  it("offers only the transitions this role may actually perform", async () => {
    const user = setupUser();
    alert = buildAlert({ allowed_transitions: ["escalated"] });
    renderCase();
    await openDisposition(user);

    await user.click(screen.getByLabelText("Move case to"));

    expect(await screen.findByTitle("Escalated")).toBeInTheDocument();
    // The API enforces the same list, so offering `filed` here would
    // produce a 403 the analyst cannot act on.
    expect(screen.queryByTitle("Filed")).not.toBeInTheDocument();
    expect(screen.queryByTitle("Closed False Positive")).not.toBeInTheDocument();
  });

  it("cannot be opened on a case with nowhere left to go", async () => {
    alert = buildAlert({ status: "closed_false_positive", allowed_transitions: [] });
    renderCase();

    await screen.findByText(ALERT_ID);
    expect(screen.getByRole("button", { name: "Record disposition" })).toBeDisabled();
    expect(screen.getByText("Case closed")).toBeInTheDocument();
  });

  it("keeps the typed rationale when the server refuses the disposition", async () => {
    const user = setupUser();
    dispositionStatus = 409;
    renderCase();
    const dialog = await openDisposition(user);

    const rationale =
      "Reviewed against the customer's declared cash-intensive retail business; volumes are consistent.";
    await choose(user, "Conclusion", /False positive/);
    await choose(user, "Move case to", "Closed False Positive");
    await user.type(screen.getByLabelText("Rationale"), rationale);
    await user.click(within(dialog).getByRole("button", { name: "Record" }));

    await waitFor(() => {
      expect(posted).toHaveLength(1);
    });
    // The modal stays open with the text intact: retyping a hundred words
    // of reasoning is how an analyst ends up writing ten instead.
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    expect(screen.getByLabelText("Rationale")).toHaveValue(rationale);
  });

  it("shows a recorded disposition in the history", async () => {
    alert = buildAlert({
      dispositions: [
        {
          id: "DSP1",
          outcome: "false_positive",
          rationale: "Salary disbursement confirmed against the employer's payroll file.",
          previous_status: "in_review",
          new_status: "closed_false_positive",
          decided_by: "USRDET",
          created_at: "2026-12-02T09:00:00Z",
        },
      ],
    });
    renderCase();

    expect(await screen.findByText("Disposition history")).toBeInTheDocument();
    expect(
      screen.getByText("Salary disbursement confirmed against the employer's payroll file."),
    ).toBeInTheDocument();
    expect(screen.getByText(/In Review → Closed False Positive/)).toBeInTheDocument();
  });
});
