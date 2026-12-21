/**
 * Tests for the rules screen.
 *
 * MSW rather than a mocked API client, so the request the UI actually
 * builds is the thing under test — a wrong parameter name is the exact
 * bug a mocked client hides, because the mock accepts whatever it is
 * handed.
 *
 * The assertions concentrate on the one thing this screen can get
 * dangerously wrong: reporting a staged change as if it had taken effect.
 * An administrator who reads "applied" while a threshold is still pending
 * would quote a figure to a regulator that the engine is not enforcing.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App as AntApp } from "antd";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { MemoryRouter } from "react-router-dom";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { RulesPage } from "@/features/rules/RulesPage";
import type * as EnvironmentModuleShape from "@/shared/config/environment";
import type {
  CheckReport,
  RuleChangeRequest,
  RuleDefinition,
  RuleTemplate,
  User,
  UserRole,
} from "@/shared/types/domain";

type EnvironmentModule = typeof EnvironmentModuleShape;

const API = "http://localhost:8000/api/v1";

const useAuthMock = vi.hoisted(() => vi.fn());

vi.mock("@/features/auth/AuthProvider", () => ({
  useAuth: useAuthMock,
}));

// The admin tab is behind a deployment flag; the tests exercise it, so the
// flag is forced on rather than depending on the local `.env`.
vi.mock("@/shared/config/environment", async (importOriginal) => {
  const actual = await importOriginal<EnvironmentModule>();
  return {
    ...actual,
    features: { ...actual.features, thresholdAdmin: true, tablePageSize: 25 },
  };
});

function setupUser(): ReturnType<typeof userEvent.setup> {
  // antd's modal mask carries pointer-events rules jsdom reports in a way
  // user-event reads as "unclickable"; a real browser lays the mask out
  // behind the dialog. See the note in UserAdminPage.test.tsx.
  return userEvent.setup({ pointerEventsCheck: 0 });
}

function buildUser(role: UserRole, userId = "USRADMIN"): User {
  return {
    user_id: userId,
    email: `${role}@example.com`,
    full_name: `A ${role}`,
    role,
    is_active: true,
    created_at: "2026-01-01T00:00:00Z",
    last_login_at: "2026-02-01T09:00:00Z",
    must_change_password: false,
    is_locked: false,
  };
}

function buildDefinition(overrides: Partial<RuleDefinition> = {}): RuleDefinition {
  return {
    rule_id: "R001",
    template_id: "cash_threshold",
    rule_name: "CTR Threshold Breach",
    description: "A single cash transaction at or above the reporting threshold.",
    regulation_ref: "BFIU Circular — CTR",
    severity: "medium",
    typology: "threshold_breach",
    score: 25,
    parameters: { ctr_threshold: "1000000.00", ctr_score: 25 },
    is_enabled: true,
    is_builtin: true,
    version: 1,
    current_version: 1,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

const TEMPLATE: RuleTemplate = {
  template_id: "cash_threshold",
  rule_id: "R001",
  rule_name: "CTR Threshold Breach",
  description: "A single cash deposit or withdrawal at or above the reporting threshold.",
  severity: "medium",
  typology: "threshold_breach",
  regulation_ref: "BFIU Circular — CTR",
  parameters: [
    {
      name: "ctr_threshold",
      label: "Reporting threshold",
      kind: "money",
      direction: "higher_is_looser",
      minimum: "1.00",
      maximum: "100000000.00",
      unit: "BDT",
      help_text: "A cash transaction at or above this is reportable.",
      current: "1000000.00",
    },
    {
      name: "ctr_score",
      label: "Risk score",
      kind: "integer",
      direction: "lower_is_looser",
      minimum: "0",
      maximum: "100",
      unit: "points",
      help_text: "Points contributed when this rule fires.",
      current: "25",
    },
  ],
};

const PASSING_REPORT: CheckReport = {
  rule_id: "R001",
  template_id: "cash_threshold",
  checked_at: "2026-12-18T00:00:00Z",
  passed: true,
  outcomes: [
    {
      name: "Reporting threshold: fires at exactly 1000000.00",
      passed: true,
      detail: "1 hit(s) at the threshold",
      category: "boundary",
    },
  ],
  backtest: {
    accounts_screened: 120,
    transactions_screened: 2048,
    accounts_flagged: 6,
    hits_total: 7,
    flag_rate_pct: "5.00",
    samples: [],
    portfolio: "synthetic, fixed seed",
  },
};

function buildChangeRequest(overrides: Partial<RuleChangeRequest> = {}): RuleChangeRequest {
  return {
    id: "CR1",
    rule_id: "R002",
    kind: "disable",
    status: "pending",
    proposed: {},
    current: null,
    loosenings: [
      {
        parameter: "is_enabled",
        label: "Rule enabled",
        before: true,
        after: false,
        effect: "the rule stops producing alerts entirely",
      },
    ],
    check_report: null,
    requested_by: "USROTHER",
    request_reason: "false positive storm",
    decided_by: null,
    decided_at: null,
    decision_reason: "",
    created_at: "2026-12-18T00:00:00Z",
    ...overrides,
  };
}

const CATALOGUE = {
  jurisdiction: "Bangladesh",
  regulator: "BFIU",
  currency: "BDT",
  risk_bands: { medium_from: 25, high_from: 50, critical_from: 75, score_cap: 100 },
  narrate_from_level: "high" as const,
  rule_count: 1,
  rules: [
    {
      rule_id: "R001",
      rule_name: "CTR Threshold Breach",
      severity: "medium" as const,
      score: 25,
      typology: "threshold_breach" as const,
      regulation_ref: "BFIU Circular — CTR",
      description: "A single cash transaction at or above the reporting threshold.",
      threshold_summary: "any single cash transaction >= BDT 1,000,000.00",
      parameters: { ctr_threshold: "1000000.00" },
    },
  ],
};

/** Captured so a test can assert on what the UI actually sent. */
let lastPatchBody: Record<string, unknown> | null = null;
let lastEnabledBody: Record<string, unknown> | null = null;

const server = setupServer(
  http.get(`${API}/rules`, () => HttpResponse.json(CATALOGUE)),
  http.get(`${API}/rules/definitions`, () =>
    HttpResponse.json({
      count: 2,
      definitions: [
        buildDefinition(),
        buildDefinition({
          rule_id: "R100",
          rule_name: "Local cash limit",
          is_builtin: false,
          is_enabled: false,
          current_version: 3,
        }),
      ],
    }),
  ),
  http.get(`${API}/rules/templates`, () =>
    HttpResponse.json({ count: 1, templates: [TEMPLATE] }),
  ),
  http.get(`${API}/rules/change-requests`, () =>
    HttpResponse.json({
      total: 1,
      limit: 25,
      offset: 0,
      change_requests: [buildChangeRequest()],
    }),
  ),
  http.patch(`${API}/rules/R001`, async ({ request }) => {
    lastPatchBody = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json({
      applied: false,
      awaiting_approval: true,
      loosenings: [
        {
          parameter: "ctr_threshold",
          label: "Reporting threshold",
          before: "1000000.00",
          after: "5000000.00",
          effect: "fewer alerts",
        },
      ],
      change_request: buildChangeRequest({ id: "CR2", rule_id: "R001", kind: "update" }),
      check_report: PASSING_REPORT,
    });
  }),
  http.post(`${API}/rules/R001/enabled`, async ({ request }) => {
    lastEnabledBody = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json({
      applied: false,
      awaiting_approval: true,
      change_request: buildChangeRequest({ id: "CR3", rule_id: "R001" }),
    });
  }),
  http.post(`${API}/rules/backtest`, () => HttpResponse.json(PASSING_REPORT)),
);

beforeAll(() => {
  server.listen({ onUnhandledRequest: "error" });
});
afterEach(() => {
  server.resetHandlers();
  lastPatchBody = null;
  lastEnabledBody = null;
});
afterAll(() => {
  server.close();
});

function renderPage(role: UserRole = "admin", userId = "USRADMIN"): void {
  useAuthMock.mockReturnValue({ user: buildUser(role, userId) });

  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });

  render(
    <QueryClientProvider client={queryClient}>
      <AntApp>
        <MemoryRouter>
          <RulesPage />
        </MemoryRouter>
      </AntApp>
    </QueryClientProvider>,
  );
}

async function openTab(name: RegExp): Promise<void> {
  const user = setupUser();
  await user.click(await screen.findByRole("tab", { name }));
}

describe("the catalogue", () => {
  it("shows the thresholds in force", async () => {
    renderPage("analyst");
    expect(
      await screen.findByText("any single cash transaction >= BDT 1,000,000.00"),
    ).toBeInTheDocument();
  });
});

describe("finding the administration controls", () => {
  // The whole feature was reachable and still invisible: antd mounts only
  // the active tab, so an administrator landing on the catalogue saw no
  // authoring control anywhere. The way in is now on the first tab.
  it("offers an administrator a way through to the definitions from the catalogue", async () => {
    const user = setupUser();
    renderPage("admin");

    const through = await screen.findByRole("button", { name: /retune these rules/i });
    await user.click(through);

    expect(await screen.findByRole("button", { name: /create a rule/i })).toBeInTheDocument();
  }, 20_000);

  it("does not offer it to an analyst, who cannot author anything", async () => {
    renderPage("analyst");
    expect(
      await screen.findByText("any single cash transaction >= BDT 1,000,000.00"),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /retune these rules/i })).not.toBeInTheDocument();
  });
});

describe("the definitions tab", () => {
  it("marks a custom rule as custom and a disabled one as off", async () => {
    renderPage("admin");
    await openTab(/definitions/i);
    expect(await screen.findByText("Local cash limit")).toBeInTheDocument();
    expect(screen.getByText("custom")).toBeInTheDocument();
  });

  it("offers an administrator the create and retune controls", async () => {
    renderPage("admin");
    await openTab(/definitions/i);
    expect(await screen.findByRole("button", { name: /create a rule/i })).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /retune/i }).length).toBeGreaterThan(0);
  });

  it("hides them from an analyst, who still sees the rules", async () => {
    renderPage("analyst");
    await openTab(/definitions/i);
    expect(await screen.findByText("Local cash limit")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /create a rule/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /retune/i })).not.toBeInTheDocument();
    // The state is still readable, just not changeable.
    expect(screen.getAllByText(/^(on|off)$/).length).toBeGreaterThan(0);
  });

  it("asks for a reason before disabling, and says the rule is still in force", async () => {
    const user = setupUser();
    renderPage("admin");
    await openTab(/definitions/i);

    const switches = await screen.findAllByRole("switch");
    const enabledSwitch = switches.find((node) => node.getAttribute("aria-checked") === "true");
    expect(enabledSwitch).toBeDefined();
    await user.click(enabledSwitch!);

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/keeps firing until a second person/i)).toBeInTheDocument();

    const reason = within(dialog).getByRole("textbox");
    await user.click(reason);
    await user.paste("Superseded by R108 and double counting the same typology");
    await user.click(within(dialog).getByRole("button", { name: /submit for approval/i }));

    await waitFor(() => {
      expect(lastEnabledBody).not.toBeNull();
    });
    expect(lastEnabledBody?.enabled).toBe(false);
    // The warning must say it has *not* taken effect.
    expect(await screen.findByText(/still in force/i)).toBeInTheDocument();
  }, 20_000);
});

describe("retuning a rule", () => {
  it("sends the threshold as an exact decimal string and reports the change as pending", async () => {
    const user = setupUser();
    renderPage("admin");
    await openTab(/definitions/i);

    await user.click((await screen.findAllByRole("button", { name: /retune/i }))[0]!);
    const dialog = await screen.findByRole("dialog");

    const threshold = within(dialog).getByLabelText(/reporting threshold/i);
    await user.tripleClick(threshold);
    await user.paste("5000000.00");

    const reason = within(dialog).getByLabelText(/^reason$/i);
    await user.click(reason);
    await user.paste("Regulator raised the reporting limit");

    await user.click(within(dialog).getByRole("button", { name: /submit change/i }));

    await waitFor(() => {
      expect(lastPatchBody).not.toBeNull();
    });
    // A string, not a number: a float threshold is a missed filing waiting
    // to happen, and this is the boundary where that would be introduced.
    const parameters = lastPatchBody?.parameters as Record<string, unknown>;
    expect(parameters.ctr_threshold).toBe("5000000.00");
    expect(typeof parameters.ctr_threshold).toBe("string");
    // Counts stay numbers, which JSON represents exactly.
    expect(parameters.ctr_score).toBe(25);

    // And the screen must not claim the change took effect.
    expect(await screen.findByText(/takes effect only once a compliance officer/i)).toBeInTheDocument();
  }, 25_000);
});

describe("the approval queue", () => {
  it("lists what a pending change would loosen", async () => {
    renderPage("compliance_officer");
    await openTab(/approvals/i);
    expect(await screen.findByText(/stops producing alerts entirely/i)).toBeInTheDocument();
  });

  it("lets a compliance officer approve someone else's request", async () => {
    renderPage("compliance_officer", "USROFFICER");
    await openTab(/approvals/i);
    expect(await screen.findByRole("button", { name: /^approve$/i })).toBeInTheDocument();
  });

  it("refuses the requester their own approval", async () => {
    // Same id as `requested_by` on the pending request.
    renderPage("compliance_officer", "USROTHER");
    await openTab(/approvals/i);
    expect(await screen.findByRole("button", { name: /awaiting someone else/i })).toBeDisabled();
    expect(screen.queryByRole("button", { name: /^approve$/i })).not.toBeInTheDocument();
  });

  it("hides the decision buttons from an analyst", async () => {
    renderPage("analyst");
    await openTab(/approvals/i);
    expect(await screen.findByText(/stops producing alerts entirely/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^approve$/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^reject$/i })).not.toBeInTheDocument();
  });
});
