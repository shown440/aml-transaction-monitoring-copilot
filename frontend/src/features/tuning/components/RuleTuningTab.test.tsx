/**
 * Tests for the tuning tab.
 *
 * MSW rather than a mocked client, so the request the UI really builds is
 * what is asserted — including the reason body, which the backend refuses
 * below ten characters.
 *
 * The assertions concentrate on the three things this screen can get
 * dangerously wrong:
 *
 * 1. reporting a *staged* change as applied, which would have somebody
 *    quote a threshold the engine is not enforcing;
 * 2. presenting the expected effect as a forecast rather than as a count
 *    over alerts already judged;
 * 3. hiding "no proposal" instead of saying why there is none.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App as AntApp } from "antd";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { RuleTuningTab } from "@/features/tuning/components/RuleTuningTab";
import type {
  RuleTuningReview,
  TuningRecommendation,
  TuningReviewPage,
  User,
  UserRole,
} from "@/shared/types/domain";

const API = "http://localhost:8000/api/v1";

const useAuthMock = vi.hoisted(() => vi.fn());

vi.mock("@/features/auth/AuthProvider", () => ({
  useAuth: useAuthMock,
}));

function setupUser(): ReturnType<typeof userEvent.setup> {
  // antd's modal mask reads as unclickable under jsdom; see the note in
  // UserAdminPage.test.tsx.
  return userEvent.setup({ pointerEventsCheck: 0 });
}

function buildUser(role: UserRole): User {
  return {
    user_id: "USRTUNING",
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

const RANK: Readonly<Record<UserRole, number>> = {
  analyst: 0,
  supervisor: 1,
  compliance_officer: 2,
  admin: 3,
};

function asRole(role: UserRole): void {
  useAuthMock.mockReturnValue({
    user: buildUser(role),
    isLoading: false,
    login: vi.fn(),
    logout: vi.fn(),
    can: (minimum: UserRole) => RANK[role] >= RANK[minimum],
  });
}

const NOISY_RULE: RuleTuningReview = {
  rule_id: "R001",
  rule_name: "CTR Threshold Breach",
  template_id: "cash_threshold",
  is_enabled: true,
  current_version: 1,
  alerts: 12,
  dispositioned: 12,
  true_positives: 4,
  false_positives: 8,
  needs_more_info: 0,
  precision: "0.3333",
  is_noisy: true,
  proposals: [
    {
      parameter: "ctr_threshold",
      label: "Reporting threshold",
      kind: "money",
      current: "1000000.00",
      proposed: "1200000.01",
      reduces_detection: true,
      hits_excluded: 8,
      alerts_losing_the_rule: ["ALERT1", "ALERT2"],
      alerts_that_would_not_exist: ["ALERT1", "ALERT2"],
      true_positives_retained: 4,
      basis: {
        evidence_key: "amount",
        observed: "the cash amount that breached",
        comparison: "at_or_above",
        false_positives_considered: 8,
        true_positives_considered: 4,
        false_positive_range: { lowest: "1000000.00", highest: "1200000.00" },
        true_positive_range: { lowest: "7500000.00", highest: "7500000.00" },
        step: "0.01",
      },
    },
  ],
  no_proposal: [],
  open_recommendation_id: "REC1",
};

const QUIET_RULE: RuleTuningReview = {
  rule_id: "R007",
  rule_name: "Income Mismatch",
  template_id: "income_mismatch",
  is_enabled: true,
  current_version: 1,
  alerts: 2,
  dispositioned: 1,
  true_positives: 1,
  false_positives: 0,
  needs_more_info: 0,
  precision: "1.0000",
  is_noisy: false,
  proposals: [],
  no_proposal: [{ parameter: null, reason: "too_few_dispositions", dispositioned: 1, required: 10 }],
  open_recommendation_id: null,
};

const REVIEW: TuningReviewPage = {
  as_of: "2026-12-19T10:00:00Z",
  window_days: 90,
  precision_floor: "0.70",
  min_dispositions: 10,
  count: 2,
  rules: [NOISY_RULE, QUIET_RULE],
};

function buildRecommendation(
  overrides: Partial<TuningRecommendation> = {},
): TuningRecommendation {
  return {
    id: "REC1",
    rule_id: "R001",
    status: "open",
    as_of: "2026-12-19T10:00:00Z",
    window_days: 90,
    rule_version: 1,
    proposed_parameters: { ctr_threshold: "1200000.01" },
    basis: {},
    expected_effect: {},
    applied_change_request_id: null,
    applied_version: null,
    decided_by: null,
    decided_at: null,
    decision_reason: "",
    created_at: "2026-12-19T10:00:00Z",
    ...overrides,
  };
}

/** Captured so a test can assert on what the UI actually sent. */
let lastApplyBody: Record<string, unknown> | null = null;
let lastDismissBody: Record<string, unknown> | null = null;

const server = setupServer(
  http.get(`${API}/tuning/review`, () => HttpResponse.json(REVIEW)),
  http.get(`${API}/tuning/recommendations`, () =>
    HttpResponse.json({ count: 1, recommendations: [buildRecommendation()] }),
  ),
  http.post(`${API}/tuning/recommendations`, () =>
    HttpResponse.json({ created: 1, recommendations: [buildRecommendation()] }, { status: 201 }),
  ),
  http.post(`${API}/tuning/recommendations/REC1/apply`, async ({ request }) => {
    lastApplyBody = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json({
      recommendation: buildRecommendation({ status: "applied" }),
      staged_for_approval: true,
      change_request_id: "CR9",
      rule_version: null,
      detail:
        "Staged for approval: this change reduces detection, so a second person must approve it.",
    });
  }),
  http.post(`${API}/tuning/recommendations/REC1/dismiss`, async ({ request }) => {
    lastDismissBody = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json(buildRecommendation({ status: "dismissed" }));
  }),
);

beforeAll(() => {
  server.listen({ onUnhandledRequest: "error" });
});
afterEach(() => {
  server.resetHandlers();
  lastApplyBody = null;
  lastDismissBody = null;
  vi.clearAllMocks();
});
afterAll(() => {
  server.close();
});

function renderTab(role: UserRole = "admin"): ReturnType<typeof render> {
  asRole(role);
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AntApp>
        <RuleTuningTab />
      </AntApp>
    </QueryClientProvider>,
  );
}

async function expandNoisyRule(user: ReturnType<typeof userEvent.setup>): Promise<void> {
  const row = (await screen.findByText("R001")).closest("tr");
  expect(row).not.toBeNull();
  await user.click(within(row as HTMLElement).getByRole("button", { name: /expand row/i }));
}

describe("RuleTuningTab", () => {
  it("shows each rule's precision and flags the noisy one", async () => {
    renderTab("analyst");

    expect(await screen.findByText("33.3%")).toBeInTheDocument();
    expect(screen.getByText("noisy")).toBeInTheDocument();
    // 100% precision on a single verdict is not flagged.
    expect(screen.getByText("100.0%")).toBeInTheDocument();
  });

  it("says the figures come from recorded dispositions, not a forecast", async () => {
    renderTab("analyst");

    expect(await screen.findByText(/recommendations, not changes/i)).toBeInTheDocument();
    expect(screen.getByText(/last 90 days/i)).toBeInTheDocument();
  });

  it("explains why a rule with too few verdicts has no proposal", async () => {
    const user = setupUser();
    renderTab("analyst");

    const row = (await screen.findByText("R007")).closest("tr");
    await user.click(within(row as HTMLElement).getByRole("button", { name: /expand row/i }));

    expect(await screen.findByText(/Not enough dispositioned alerts/i)).toBeInTheDocument();
    expect(screen.getByText(/1 recorded, 10 needed/i)).toBeInTheDocument();
  });

  it("states the effect over alerts already judged and that no detection is lost", async () => {
    const user = setupUser();
    renderTab("analyst");
    await expandNoisyRule(user);

    expect(await screen.findByText(/already dispositioned/i)).toBeInTheDocument();
    expect(
      screen.getByText(/All 4 confirmed true positives would still have been caught/i),
    ).toBeInTheDocument();
    // The proposed threshold, formatted as money rather than as a raw string.
    expect(screen.getByText(/12,00,000\.01/)).toBeInTheDocument();
  });

  it("marks a proposal that reduces detection before it is applied", async () => {
    const user = setupUser();
    renderTab("admin");
    await expandNoisyRule(user);

    expect(await screen.findByText("reduces detection")).toBeInTheDocument();
  });

  it("reports a staged change as staged, not as applied", async () => {
    const user = setupUser();
    renderTab("admin");
    await expandNoisyRule(user);

    await user.click(await screen.findByRole("button", { name: /Apply through rule admin/i }));
    await user.type(
      await screen.findByLabelText("Reason"),
      "Analysts confirmed eight false positives below twelve lakh.",
    );
    await user.click(screen.getByRole("button", { name: "Apply" }));

    await waitFor(() => {
      expect(lastApplyBody).toEqual({
        reason: "Analysts confirmed eight false positives below twelve lakh.",
      });
    });
    expect(await screen.findByText(/Staged for approval/i)).toBeInTheDocument();
  });

  it("refuses a dismissal reason shorter than the backend accepts", async () => {
    const user = setupUser();
    renderTab("admin");
    await expandNoisyRule(user);

    await user.click(await screen.findByRole("button", { name: /Dismiss, with a reason/i }));
    await user.type(await screen.findByLabelText("Reason"), "noise");
    await user.click(screen.getByRole("button", { name: "Dismiss" }));

    expect(await screen.findByText(/At least 10 characters/i)).toBeInTheDocument();
    expect(lastDismissBody).toBeNull();
  });

  it("sends a dismissal with its reason once it is long enough", async () => {
    const user = setupUser();
    renderTab("admin");
    await expandNoisyRule(user);

    await user.click(await screen.findByRole("button", { name: /Dismiss, with a reason/i }));
    await user.type(
      await screen.findByLabelText("Reason"),
      "CTR reporting is mandatory; this noise is accepted by policy.",
    );
    await user.click(screen.getByRole("button", { name: "Dismiss" }));

    await waitFor(() => {
      expect(lastDismissBody).toEqual({
        reason: "CTR reporting is mandatory; this noise is accepted by policy.",
      });
    });
  });

  it("hides the authoring controls from an analyst", async () => {
    const user = setupUser();
    renderTab("analyst");
    await expandNoisyRule(user);

    expect(screen.queryByRole("button", { name: /Generate recommendations/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /Apply through rule admin/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /Dismiss, with a reason/i })).toBeNull();
  });

  it("lets a compliance officer dismiss but not apply", async () => {
    const user = setupUser();
    renderTab("compliance_officer");
    await expandNoisyRule(user);

    expect(await screen.findByRole("button", { name: /Dismiss, with a reason/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Apply through rule admin/i })).toBeNull();
  });

  it("reports an empty generation run as a result rather than a failure", async () => {
    server.use(
      http.post(`${API}/tuning/recommendations`, () =>
        HttpResponse.json({ created: 0, recommendations: [] }, { status: 201 }),
      ),
    );
    const user = setupUser();
    renderTab("admin");

    await user.click(await screen.findByRole("button", { name: /Generate recommendations/i }));
    expect(await screen.findByText(/do not support a change/i)).toBeInTheDocument();
  });
});
