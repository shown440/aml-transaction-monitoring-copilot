/**
 * Tests for the regulator-response panel.
 *
 * MSW rather than a mocked client, so the request body asserted below is
 * the body the API would actually receive.
 *
 * The assertions concentrate on what this panel can get dangerously
 * wrong:
 *
 * 1. offering to log a response on a filing that was never transmitted;
 * 2. letting an analyst record what the regulator decided;
 * 3. offering `awaiting` as something a regulator can send back;
 * 4. accepting an acceptance or a refusal with no reference of theirs,
 *    or a query with no question — the two shapes the database refuses;
 * 5. showing only the latest letter, so a query that followed an
 *    acceptance looks like the acceptance never happened.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App as AntApp } from "antd";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { RegulatorAcknowledgementPanel } from "@/features/filings/components/RegulatorAcknowledgementPanel";
import type { Filing, FilingAcknowledgement, User, UserRole } from "@/shared/types/domain";

const API = "http://localhost:8000/api/v1";
const FILING_ID = "FIL0ACK0000001";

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
    user_id: "USRACK",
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

function asRole(role: UserRole): void {
  useAuthMock.mockReturnValue({
    user: buildAuthUser(role),
    isLoading: false,
    login: vi.fn(),
    logout: vi.fn(),
    can: (minimum: UserRole) => RANK[role] >= RANK[minimum],
  });
}

function buildFiling(overrides: Partial<Filing> = {}): Filing {
  return {
    id: FILING_ID,
    filing_ref: "STR-2026-000014",
    alert_id: "ALT86CE12F70FB5",
    filing_type: "str",
    status: "submitted",
    narrative_text: "Three sub-threshold cash deposits over three days.",
    evidence_hash: "b".repeat(64),
    narrative_id: null,
    drafted_by: "USRACK",
    drafted_at: "2026-12-01T09:00:00Z",
    approved_by: "USRACK2",
    approved_at: "2026-12-02T09:00:00Z",
    submitted_at: "2026-12-03T09:00:00Z",
    regulator_ack_ref: null,
    rejection_reason: null,
    is_submittable: false,
    ack_state: "awaiting",
    ack_state_label: "Awaiting acknowledgement",
    ack_due_at: "2026-12-08T09:00:00Z",
    acknowledged_at: null,
    is_outstanding: true,
    created_at: "2026-12-01T09:00:00Z",
    updated_at: "2026-12-03T09:00:00Z",
    ...overrides,
  };
}

function buildEntry(overrides: Partial<FilingAcknowledgement> = {}): FilingAcknowledgement {
  return {
    id: "ACK1",
    filing_id: FILING_ID,
    state: "acknowledged",
    state_label: "Acknowledged",
    reference: "BFIU/STR/2026/0001",
    note: "Receipt confirmed by return letter.",
    received_at: "2026-12-04T09:00:00Z",
    recorded_at: "2026-12-05T11:00:00Z",
    recorded_by: "USRACK",
    ...overrides,
  };
}

/** Captured so a test can assert what the UI actually sent. */
let lastBody: Record<string, unknown> | null = null;
let thread: FilingAcknowledgement[] = [];

const server = setupServer(
  http.get(`${API}/filings/${FILING_ID}/acknowledgements`, () =>
    HttpResponse.json({ acknowledgements: thread }),
  ),
  http.post(`${API}/filings/${FILING_ID}/acknowledgements`, async ({ request }) => {
    lastBody = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json({ acknowledgement: buildEntry({ id: "ACK2" }) }, { status: 201 });
  }),
);

beforeAll(() => {
  server.listen({ onUnhandledRequest: "error" });
});
afterEach(() => {
  server.resetHandlers();
  lastBody = null;
  thread = [];
  vi.clearAllMocks();
});
afterAll(() => {
  server.close();
});

function renderPanel(
  role: UserRole = "compliance_officer",
  overrides: Partial<Filing> = {},
): ReturnType<typeof render> {
  asRole(role);
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AntApp>
        <RegulatorAcknowledgementPanel filing={buildFiling(overrides)} />
      </AntApp>
    </QueryClientProvider>,
  );
}

function setupUser(): ReturnType<typeof userEvent.setup> {
  // antd's modal mask reads as unclickable under jsdom.
  return userEvent.setup({ pointerEventsCheck: 0 });
}

/**
 * Pick one of the three outcomes.
 *
 * By radio role: the panel behind the modal shows the filing's current
 * state as a tag, so a bare text query for "awaiting" or "queried" could
 * match the page rather than the form.
 */
async function chooseState(
  user: ReturnType<typeof userEvent.setup>,
  pattern: RegExp,
): Promise<void> {
  await user.click(await screen.findByRole("radio", { name: pattern }));
}

describe("what can be logged at all", () => {
  it("offers nothing on a filing that was never transmitted", () => {
    renderPanel("compliance_officer", {
      status: "approved",
      submitted_at: null,
      ack_state: null,
      ack_state_label: null,
      ack_due_at: null,
      is_outstanding: false,
    });

    expect(screen.getByText(/nothing has been sent yet/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /record response/i })).not.toBeInTheDocument();
  });

  it("does not let an analyst record what the regulator decided", async () => {
    renderPanel("analyst");
    // The thread is readable — an analyst reworking a queried filing has
    // to see what was asked.
    expect(await screen.findByText(/awaiting acknowledgement/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /record response/i })).not.toBeInTheDocument();
  });

  it("warns when the agreed window has already passed", () => {
    renderPanel("compliance_officer", { ack_due_at: "2026-01-01T09:00:00Z" });
    expect(screen.getByText(/no response within the agreed window/i)).toBeInTheDocument();
  });

  it("does not warn while the filing is still inside its window", () => {
    renderPanel("compliance_officer", {
      ack_due_at: new Date(Date.now() + 86_400_000).toISOString(),
    });
    expect(screen.queryByText(/no response within the agreed window/i)).not.toBeInTheDocument();
  });
});

describe("the thread", () => {
  it("keeps every letter rather than only the latest", async () => {
    thread = [
      buildEntry(),
      buildEntry({
        id: "ACK2",
        state: "queried",
        state_label: "Queried by the regulator",
        reference: null,
        note: "Asked for the account opening file.",
        received_at: "2026-12-11T09:00:00Z",
      }),
    ];
    renderPanel("analyst", {
      ack_state: "queried",
      ack_state_label: "Queried by the regulator",
      acknowledged_at: null,
    });

    // Both letters are on screen: the acceptance explains why the query
    // came three weeks later, and dropping it would lose that.
    expect(await screen.findByText(/receipt confirmed by return letter/i)).toBeInTheDocument();
    expect(screen.getByText(/asked for the account opening file/i)).toBeInTheDocument();
  });

  it("says plainly when nothing has come back", async () => {
    renderPanel();
    expect(
      await screen.findByText(/nothing has come back from the regulator yet/i),
    ).toBeInTheDocument();
  });
});

describe("recording a response", () => {
  it("does not offer 'awaiting' as something a regulator sends", async () => {
    const user = setupUser();
    renderPanel();
    await user.click(screen.getByRole("button", { name: /record response/i }));

    const choices = (await screen.findAllByRole("radio")).map(
      (radio) => radio.closest("label")?.textContent ?? "",
    );
    expect(choices).toHaveLength(3);
    expect(choices.some((text) => /^accepted/i.test(text))).toBe(true);
    expect(choices.some((text) => /^rejected/i.test(text))).toBe(true);
    // The state a submission starts in. Logging it would be recording
    // that the regulator told us they had not replied.
    expect(choices.some((text) => /awaiting/i.test(text))).toBe(false);
  });

  it("refuses an acceptance with no reference of theirs", async () => {
    const user = setupUser();
    renderPanel();
    await user.click(screen.getByRole("button", { name: /record response/i }));
    await chooseState(user, /^accepted/i);
    await user.click(screen.getByRole("button", { name: /log response/i }));

    expect(await screen.findByText(/give the reference they quoted/i)).toBeInTheDocument();
    expect(lastBody).toBeNull();
  });

  it("refuses a query with no question recorded", async () => {
    const user = setupUser();
    renderPanel();
    await user.click(screen.getByRole("button", { name: /record response/i }));
    await chooseState(user, /^queried/i);
    await user.click(screen.getByRole("button", { name: /log response/i }));

    expect(await screen.findByText(/record what was asked/i)).toBeInTheDocument();
    expect(lastBody).toBeNull();
  });

  it("sends the state, their date and their reference", async () => {
    const user = setupUser();
    renderPanel();
    await user.click(screen.getByRole("button", { name: /record response/i }));
    await chooseState(user, /^accepted/i);

    await user.type(screen.getByLabelText(/their reference/i), "BFIU/STR/2026/0001");
    // Typed rather than picked from the calendar: the picker's popup
    // calendar is a date grid under jsdom and the input is the same
    // control the component actually reads.
    const dateField = screen.getByLabelText(/date on their response/i);
    await user.type(dateField, "2026-12-04 09:00:00{Enter}");

    await user.click(screen.getByRole("button", { name: /log response/i }));

    await waitFor(() => {
      expect(lastBody).not.toBeNull();
    });
    expect(lastBody).toMatchObject({
      state: "acknowledged",
      reference: "BFIU/STR/2026/0001",
    });
    // Sent as UTC. A local-time string would shift the deadline
    // comparison by the viewer's offset.
    expect(String(lastBody?.received_at)).toMatch(/Z$/);
  });
});
