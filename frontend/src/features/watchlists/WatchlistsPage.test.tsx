/**
 * Tests for the watchlist screen.
 *
 * MSW rather than a mocked API client, so the request the UI actually
 * builds is the thing under test. A mocked client accepts whatever it is
 * handed, which is precisely how a wrong field name ships.
 *
 * The assertions concentrate on the three claims this screen must not get
 * wrong, because each one would be read as "we are screening" when the
 * institution is not:
 *
 *   1. A registered list with no activated version screens nothing, and
 *      the banner has to say so rather than look like any other list.
 *   2. An upload stores a pending version. Reporting it as uploaded —
 *      without the diff and without naming the approval still owed —
 *      would let an administrator believe a feed is live.
 *   3. A requested exemption is not an exemption. Until a second person
 *      approves it the pairing keeps alerting, and the row says so.
 *
 * Role gating is covered too, but as a courtesy rather than a boundary:
 * every endpoint re-reads the role server-side. See RoleGuard's header.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App as AntApp } from "antd";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { MemoryRouter } from "react-router-dom";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { WatchlistsPage } from "@/features/watchlists/WatchlistsPage";
import type {
  NameTestResult,
  User,
  UserRole,
  Watchlist,
  WatchlistExemption,
  WatchlistUploadResult,
  WatchlistVersion,
} from "@/shared/types/domain";

const API = "http://localhost:8000/api/v1";

const useAuthMock = vi.hoisted(() => vi.fn());

vi.mock("@/features/auth/AuthProvider", () => ({
  useAuth: useAuthMock,
}));

function setupUser(): ReturnType<typeof userEvent.setup> {
  // antd's modal mask carries pointer-events rules jsdom reports in a way
  // user-event reads as "unclickable"; a real browser lays the mask out
  // behind the dialog. Same note as RulesPage.test.tsx.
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

function buildWatchlist(overrides: Partial<Watchlist> = {}): Watchlist {
  return {
    id: "WL1",
    code: "DEMO-SDN",
    name: "Demonstration sanctions list",
    source: "internal",
    description: "Synthetic entries for demonstration only.",
    is_enabled: true,
    current_version: 1,
    created_at: "2026-11-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
    ...overrides,
  };
}

function buildVersion(overrides: Partial<WatchlistVersion> = {}): WatchlistVersion {
  return {
    id: "WLV2",
    watchlist_id: "WL1",
    version: 2,
    status: "pending",
    entry_count: 12,
    added_count: 4,
    removed_count: 2,
    checksum: "9f2b7c1d4e5a6b7c8d9e0f1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e",
    source_filename: "sdn.csv",
    source_format: "csv",
    uploaded_by: "USRADMIN",
    activated_by: null,
    decided_at: null,
    decision_reason: "",
    upload_notes: "Weekly refresh",
    valid_from: null,
    valid_to: null,
    created_at: "2026-12-19T00:00:00Z",
    ...overrides,
  };
}

function buildExemption(overrides: Partial<WatchlistExemption> = {}): WatchlistExemption {
  return {
    id: "EX1",
    customer_id: "CUS-000001",
    watchlist_code: "DEMO-SDN",
    entry_external_id: "DEMO-0001",
    listed_name: "Mohammad Khaled Hossain",
    reason: "Different date of birth and a different national identity number",
    is_active: false,
    requested_by: "USRANALYST",
    approved_by: null,
    approved_at: null,
    expires_at: null,
    created_at: "2026-12-18T00:00:00Z",
    ...overrides,
  };
}

const MATCH_RESULT: NameTestResult = {
  name: "Mohammed Khalid Hussain",
  match_count: 1,
  matches: [
    {
      entry_id: "WLE1",
      watchlist: "DEMO-SDN",
      watchlist_name: "Demonstration sanctions list",
      list_version: 1,
      listed_name: "Mohammad Khaled Hossain",
      listed_id: "DEMO-0001",
      entity_type: "person",
      listed_country: "BD",
      programs: ["DEMO-PROGRAM"],
      // Four decimal places, exactly as the server sent it. If the UI ever
      // renders "0.95" or "0.9492000000000001" this assertion catches it:
      // a score quoted to a regulator has to be the scored figure.
      score: "0.9492",
      basis: "fuzzy",
      shared_tokens: ["mohammad"],
    },
  ],
};

const UPLOAD_RESULT: WatchlistUploadResult = {
  version: buildVersion(),
  is_shrinking: false,
  added_sample: ["DEMO-0011", "DEMO-0012"],
  removed_sample: ["DEMO-0003"],
  skipped: ["row 7: no name"],
  skipped_count: 1,
  duplicate_ids: [],
  duplicate_count: 0,
};

/** Captured so a test can assert on what the UI actually sent. */
let lastEnabledBody: Record<string, unknown> | null = null;
let lastScreenBody: Record<string, unknown> | null = null;
/**
 * The upload request's `Content-Type`, which is all of it that can be
 * inspected here: under msw/node neither `request.text()` nor
 * `request.formData()` ever resolves for a multipart body jsdom built, so
 * a handler that reads one hangs the test. The header is still the thing
 * worth asserting — it proves the client sent `FormData` and let the
 * browser set the boundary instead of forcing `application/json`, which
 * is exactly the mistake a JSON-only client makes here.
 */
let uploadContentType: string | null = null;

function listHandler(watchlists: readonly Watchlist[]): ReturnType<typeof http.get> {
  return http.get(`${API}/watchlists`, () =>
    HttpResponse.json({
      count: watchlists.length,
      max_upload_bytes: 10 * 1_048_576,
      watchlists,
    }),
  );
}

const server = setupServer(
  listHandler([buildWatchlist()]),
  http.get(`${API}/watchlists/exemptions`, () =>
    HttpResponse.json({ count: 1, exemptions: [buildExemption()] }),
  ),
  http.get(`${API}/watchlists/:code/versions`, ({ params }) =>
    HttpResponse.json({
      code: String(params.code),
      count: 1,
      versions: [buildVersion({ id: "WLV1", version: 1, status: "active" })],
    }),
  ),
  // PATCH, matching the endpoint the service exposes: switching a list in
  // or out of screening changes one field of an existing list.
  http.patch(`${API}/watchlists/:code/enabled`, async ({ request }) => {
    lastEnabledBody = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json({ watchlist: buildWatchlist({ is_enabled: false }) });
  }),
  http.post(`${API}/watchlists/:code/versions`, ({ request }) => {
    uploadContentType = request.headers.get("content-type");
    return HttpResponse.json(UPLOAD_RESULT);
  }),
  http.post(`${API}/watchlists/screen`, async ({ request }) => {
    lastScreenBody = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json(MATCH_RESULT);
  }),
);

beforeAll(() => {
  server.listen({ onUnhandledRequest: "error" });
});
afterEach(() => {
  server.resetHandlers();
  lastEnabledBody = null;
  lastScreenBody = null;
  uploadContentType = null;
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
          <WatchlistsPage />
        </MemoryRouter>
      </AntApp>
    </QueryClientProvider>,
  );
}

async function openTab(name: RegExp): Promise<void> {
  const user = setupUser();
  await user.click(await screen.findByRole("tab", { name }));
}

describe("whether anything is actually being screened", () => {
  it("reports the lists in force", async () => {
    renderPage("analyst");
    expect(await screen.findByText(/1 of 1 lists are being screened/i)).toBeInTheDocument();
  });

  // The failure this guards against is silent: R009 enabled, no version
  // activated, every screen reporting a clean result it never computed.
  it("warns when a registered list has no activated version", async () => {
    server.use(listHandler([buildWatchlist({ current_version: 0 })]));
    renderPage("analyst");

    expect(await screen.findByText(/no list is in force/i)).toBeInTheDocument();
    expect(screen.getByText("not screening")).toBeInTheDocument();
    // And no version link is offered, because there is no version.
    expect(screen.queryByRole("button", { name: /^v1$/ })).not.toBeInTheDocument();
  });
});

describe("the controls each role is offered", () => {
  it("offers an administrator the register and upload controls", async () => {
    renderPage("admin");
    expect(await screen.findByRole("button", { name: /register a list/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /upload/i })).toBeInTheDocument();
  });

  it("shows an analyst the state without any way to change it", async () => {
    renderPage("analyst");
    expect(await screen.findByText("Demonstration sanctions list")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /register a list/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /upload/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("switch")).not.toBeInTheDocument();
    // Readable, just not changeable.
    expect(screen.getByText("on")).toBeInTheDocument();
    // The history is still open to them: an analyst working an alert has
    // to be able to see which version raised it.
    expect(screen.getByRole("button", { name: /versions/i })).toBeInTheDocument();
  });

  it("lets a compliance officer stop screening only with a stated reason", async () => {
    const user = setupUser();
    renderPage("compliance_officer", "USROFFICER");

    await user.click(await screen.findByRole("switch"));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/stops being compared/i)).toBeInTheDocument();

    // Submitting with no reason must not reach the server.
    await user.click(within(dialog).getByRole("button", { name: /stop screening/i }));
    expect(await within(dialog).findByText(/a reason is required/i)).toBeInTheDocument();
    expect(lastEnabledBody).toBeNull();

    await user.click(within(dialog).getByRole("textbox"));
    await user.paste("Publisher feed suspended pending review of a truncated download");
    await user.click(within(dialog).getByRole("button", { name: /stop screening/i }));

    await waitFor(() => {
      expect(lastEnabledBody).not.toBeNull();
    });
    expect(lastEnabledBody?.enabled).toBe(false);
  }, 20_000);
});

describe("uploading a version", () => {
  it("shows the diff and the approval still owed rather than reporting success", async () => {
    const user = setupUser();
    renderPage("admin");

    await user.click(await screen.findByRole("button", { name: /upload/i }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/nothing screens as a result/i)).toBeInTheDocument();

    const picker = dialog.querySelector<HTMLInputElement>('input[type="file"]');
    expect(picker).not.toBeNull();
    await user.upload(
      picker!,
      new File(["uid,name\nDEMO-0011,Example Name\n"], "sdn.csv", { type: "text/csv" }),
    );
    await user.click(within(dialog).getByRole("button", { name: /parse and store/i }));

    await waitFor(() => {
      expect(uploadContentType).toMatch(/^multipart\/form-data; boundary=/);
    });

    // The counts, the pending status, and who may activate it — not "done".
    expect(await screen.findByText(/screens nothing until activated/i)).toBeInTheDocument();
    expect(screen.getByText(/cannot be you/i)).toBeInTheDocument();
    expect(screen.getByText("Added")).toBeInTheDocument();
    expect(screen.getByText("Rows skipped")).toBeInTheDocument();
    expect(screen.getByText("row 7: no name")).toBeInTheDocument();
  }, 30_000);

  it("warns when a file removes more names than it adds", async () => {
    const user = setupUser();
    server.use(
      http.post(`${API}/watchlists/:code/versions`, () =>
        HttpResponse.json({
          ...UPLOAD_RESULT,
          is_shrinking: true,
          version: buildVersion({ added_count: 1, removed_count: 400, entry_count: 20 }),
        }),
      ),
    );
    renderPage("admin");

    await user.click(await screen.findByRole("button", { name: /upload/i }));
    const dialog = await screen.findByRole("dialog");
    const picker = dialog.querySelector<HTMLInputElement>('input[type="file"]');
    await user.upload(picker!, new File(["uid,name\n"], "truncated.csv", { type: "text/csv" }));
    await user.click(within(dialog).getByRole("button", { name: /parse and store/i }));

    expect(await screen.findByText(/removes more names than it adds/i)).toBeInTheDocument();
    expect(screen.getByText(/reconcile the row count/i)).toBeInTheDocument();
  }, 30_000);
});

describe("testing a name", () => {
  it("sends the name in the body and reports the score exactly as scored", async () => {
    const user = setupUser();
    renderPage("analyst");
    await openTab(/test a name/i);

    const field = await screen.findByPlaceholderText("Mohammad Khaled Hossain");
    await user.click(field);
    await user.paste("  Mohammed Khalid Hussain  ");
    await user.click(screen.getByRole("button", { name: /screen this name/i }));

    await waitFor(() => {
      expect(lastScreenBody).not.toBeNull();
    });
    // Trimmed, and in the body — not a query string that a proxy logs.
    expect(lastScreenBody?.name).toBe("Mohammed Khalid Hussain");

    expect(await screen.findByText("Mohammad Khaled Hossain")).toBeInTheDocument();
    expect(screen.getByText("0.9492")).toBeInTheDocument();
    expect(screen.getByText("Fuzzy")).toBeInTheDocument();
  }, 20_000);

  it("refuses a name too short to match anything usefully", async () => {
    const user = setupUser();
    renderPage("analyst");
    await openTab(/test a name/i);

    const field = await screen.findByPlaceholderText("Mohammad Khaled Hossain");
    await user.click(field);
    await user.paste("Mo");
    await user.click(screen.getByRole("button", { name: /screen this name/i }));

    expect(await screen.findByText(/at least 3 characters/i)).toBeInTheDocument();
    expect(lastScreenBody).toBeNull();
  }, 20_000);

  it("says plainly when nothing on the list reaches the threshold", async () => {
    const user = setupUser();
    server.use(
      http.post(`${API}/watchlists/screen`, () =>
        HttpResponse.json({ name: "Rahim Uddin Ahmed", match_count: 0, matches: [] }),
      ),
    );
    renderPage("analyst");
    await openTab(/test a name/i);

    await user.click(await screen.findByPlaceholderText("Mohammad Khaled Hossain"));
    await user.paste("Rahim Uddin Ahmed");
    await user.click(screen.getByRole("button", { name: /screen this name/i }));

    expect(await screen.findByText(/no active list entry scores at or above/i)).toBeInTheDocument();
  }, 20_000);
});

describe("exemptions", () => {
  it("marks an unapproved request as still alerting", async () => {
    renderPage("compliance_officer", "USROFFICER");
    await openTab(/exemptions/i);

    expect(await screen.findByText("awaiting approval")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /approve/i })).toBeInTheDocument();
    // Not "revoke": there is nothing in force to revoke yet.
    expect(screen.queryByRole("button", { name: /revoke/i })).not.toBeInTheDocument();
  });

  it("leaves the decision to compliance when an analyst looks", async () => {
    renderPage("analyst");
    await openTab(/exemptions/i);

    expect(await screen.findByText("awaiting approval")).toBeInTheDocument();
    expect(screen.getByText("compliance decides")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /approve/i })).not.toBeInTheDocument();
  });

  it("shows an in-force exemption with its expiry and a way to revoke it", async () => {
    server.use(
      http.get(`${API}/watchlists/exemptions`, () =>
        HttpResponse.json({
          count: 1,
          exemptions: [
            buildExemption({
              is_active: true,
              approved_by: "USROFFICER",
              approved_at: "2026-12-18T10:00:00Z",
              expires_at: "2027-12-18T10:00:00Z",
            }),
          ],
        }),
      ),
    );
    renderPage("compliance_officer", "USROFFICER");
    await openTab(/exemptions/i);

    expect(await screen.findByText("in force")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /revoke/i })).toBeInTheDocument();
  });
});
