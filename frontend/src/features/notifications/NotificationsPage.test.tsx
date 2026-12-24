/**
 * Tests for the notifications screen.
 *
 * MSW rather than a mocked client, so the request the UI really builds is
 * what gets asserted — including the two bodies that are easy to get
 * wrong: a channel draft whose secret is *omitted* rather than sent
 * empty, and a disable call that must carry a reason.
 *
 * The assertions concentrate on what this screen can get dangerously
 * wrong:
 *
 * 1. implying a secret is known to the console, when the API never
 *    returns one;
 * 2. letting a channel be created already enabled, before anybody has
 *    tested it;
 * 3. reporting a failed test as though the request itself had failed;
 * 4. silently disabling a destination, so a CRITICAL alert reaches
 *    nobody with nothing in the record to say why.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App as AntApp } from "antd";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { NotificationsPage } from "@/features/notifications/NotificationsPage";
import type {
  NotificationChannel,
  NotificationDelivery,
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
    user_id: "USRNOTIFY",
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

const EVENTS = {
  count: 6,
  events: [
    { event: "alert.critical", label: "Critical alert raised" },
    { event: "filing.pending_approval", label: "Filing awaiting approval" },
    { event: "filing.submitted", label: "Filing submitted" },
    { event: "rule_change.pending", label: "Rule change awaiting approval" },
    { event: "watchlist_version.pending", label: "Watchlist version awaiting activation" },
    { event: "exemption.pending", label: "Match exemption awaiting approval" },
  ],
};

function buildChannel(overrides: Partial<NotificationChannel> = {}): NotificationChannel {
  return {
    id: "CH1",
    name: "SOC webhook",
    kind: "webhook",
    enabled: true,
    events: ["alert.critical"],
    config: { url: "https://hooks.example.invalid/aml" },
    has_secret: true,
    has_password: false,
    last_success_at: "2026-12-19T09:00:00Z",
    last_failure_at: null,
    last_error: "",
    created_at: "2026-12-01T09:00:00Z",
    updated_at: "2026-12-19T09:00:00Z",
    ...overrides,
  };
}

function buildDelivery(overrides: Partial<NotificationDelivery> = {}): NotificationDelivery {
  return {
    id: "DEL1",
    channel_id: "CH1",
    event: "alert.critical",
    entity_type: "alert",
    entity_id: "ALT86CE12F70FB5",
    status: "dead",
    attempts: 6,
    next_attempt_at: "2026-12-19T10:00:00Z",
    delivered_at: null,
    last_error: "HTTP 404",
    created_at: "2026-12-19T09:00:00Z",
    ...overrides,
  };
}

/** Captured so a test can assert what the UI actually sent. */
let lastCreateBody: Record<string, unknown> | null = null;
let lastUpdateBody: Record<string, unknown> | null = null;
let lastEnableBody: Record<string, unknown> | null = null;
let testCalls = 0;
let retryCalls = 0;

let channels: NotificationChannel[] = [buildChannel()];
let deliveries: NotificationDelivery[] = [buildDelivery()];
let testDelivers = true;

const server = setupServer(
  http.get(`${API}/notifications/events`, () => HttpResponse.json(EVENTS)),
  http.get(`${API}/notifications/channels`, () =>
    HttpResponse.json({ count: channels.length, channels }),
  ),
  http.post(`${API}/notifications/channels`, async ({ request }) => {
    lastCreateBody = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json(buildChannel({ id: "CH2", enabled: false }), { status: 201 });
  }),
  http.put(`${API}/notifications/channels/CH1`, async ({ request }) => {
    lastUpdateBody = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json(buildChannel());
  }),
  http.post(`${API}/notifications/channels/CH1/enable`, async ({ request }) => {
    lastEnableBody = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json(
      buildChannel({ enabled: Boolean((lastEnableBody as { enabled: boolean }).enabled) }),
    );
  }),
  http.post(`${API}/notifications/channels/CH1/test`, () => {
    testCalls += 1;
    return HttpResponse.json(
      testDelivers
        ? { delivered: true, detail: "HTTP 204", retryable: false }
        : { delivered: false, detail: "HTTP 404", retryable: false },
    );
  }),
  http.get(`${API}/notifications/outbox`, () =>
    HttpResponse.json({
      total: deliveries.length,
      counts: {
        pending: 0,
        delivered: 4,
        dead: deliveries.filter((row) => row.status === "dead").length,
      },
      limit: 20,
      offset: 0,
      deliveries,
    }),
  ),
  http.post(`${API}/notifications/outbox/DEL1/retry`, () => {
    retryCalls += 1;
    return HttpResponse.json(buildDelivery({ status: "pending", attempts: 0, last_error: "" }));
  }),
);

beforeAll(() => {
  server.listen({ onUnhandledRequest: "error" });
});
afterEach(() => {
  server.resetHandlers();
  lastCreateBody = null;
  lastUpdateBody = null;
  lastEnableBody = null;
  testCalls = 0;
  retryCalls = 0;
  channels = [buildChannel()];
  deliveries = [buildDelivery()];
  testDelivers = true;
  vi.clearAllMocks();
});
afterAll(() => {
  server.close();
});

function renderPage(role: UserRole = "admin"): ReturnType<typeof render> {
  asRole(role);
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AntApp>
        <NotificationsPage />
      </AntApp>
    </QueryClientProvider>,
  );
}

describe("NotificationsPage", () => {
  it("states that a notification carries no case detail", async () => {
    renderPage("compliance_officer");
    expect(
      await screen.findByText(/never carries the case: no customer, no account/i),
    ).toBeInTheDocument();
  });

  it("reports a stored secret without claiming to know it", async () => {
    renderPage();
    expect(await screen.findByText("secret stored")).toBeInTheDocument();
    // The value itself is nowhere on the screen, because the API never sent one.
    expect(screen.queryByText(/topsecret/i)).not.toBeInTheDocument();
  });

  it("says plainly when nothing is escalated to anybody", async () => {
    channels = [buildChannel({ enabled: false })];
    renderPage();
    expect(
      await screen.findByText(/No destination is enabled, so nothing is escalated/i),
    ).toBeInTheDocument();
  });

  it("creates a channel without sending an empty secret", async () => {
    const user = setupUser();
    renderPage();

    await user.click(await screen.findByRole("button", { name: /add a destination/i }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/A new destination starts switched off/i)).toBeInTheDocument();

    await user.type(within(dialog).getByLabelText("Name"), "Teams channel");
    await user.click(within(dialog).getByRole("checkbox", { name: "Critical alert raised" }));
    await user.type(within(dialog).getByLabelText("URL"), "https://teams.example.invalid/incoming");
    await user.click(within(dialog).getByRole("button", { name: /save/i }));

    await waitFor(() => {
      expect(lastCreateBody).not.toBeNull();
    });
    expect(lastCreateBody).toEqual({
      name: "Teams channel",
      kind: "webhook",
      events: ["alert.critical"],
      // No `secret` key at all: an empty string would clear a stored one.
      config: { url: "https://teams.example.invalid/incoming" },
    });
  });

  it("refuses to submit a channel subscribed to nothing", async () => {
    const user = setupUser();
    renderPage();

    await user.click(await screen.findByRole("button", { name: /add a destination/i }));
    const dialog = await screen.findByRole("dialog");
    await user.type(within(dialog).getByLabelText("Name"), "Silent channel");
    await user.type(within(dialog).getByLabelText("URL"), "https://example.invalid/hook");
    await user.click(within(dialog).getByRole("button", { name: /save/i }));

    expect(await screen.findByText(/Subscribe to at least one event/i)).toBeInTheDocument();
    expect(lastCreateBody).toBeNull();
  });

  it("tells an editor that a stored secret stays unless replaced", async () => {
    const user = setupUser();
    renderPage();

    await user.click((await screen.findAllByRole("button", { name: /^Edit$/ }))[0]!);
    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getByText(/A secret is stored\. Leave blank to keep it/i),
    ).toBeInTheDocument();
    // And the kind is fixed, with the reason on screen.
    expect(within(dialog).getByText(/The kind cannot change/i)).toBeInTheDocument();

    // Saving without touching the field sends no `secret` key at all, so
    // the stored one survives a rename.
    await user.click(within(dialog).getByRole("button", { name: /save/i }));
    await waitFor(() => {
      expect(lastUpdateBody).not.toBeNull();
    });
    expect(lastUpdateBody).toEqual({
      name: "SOC webhook",
      kind: "webhook",
      events: ["alert.critical"],
      config: { url: "https://hooks.example.invalid/aml" },
    });
  });

  it("reports a failed test as a result, not as a broken request", async () => {
    const user = setupUser();
    testDelivers = false;
    renderPage();

    await user.click((await screen.findAllByRole("button", { name: /send a test/i }))[0]!);
    await waitFor(() => {
      expect(testCalls).toBe(1);
    });
    expect(await screen.findByText(/did not accept the test — HTTP 404/i)).toBeInTheDocument();
  });

  it("will not disable a destination without a reason", async () => {
    const user = setupUser();
    renderPage();

    const switches = await screen.findAllByRole("switch");
    await user.click(switches[0]!);

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/including a CRITICAL alert/i)).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: /stop notifying/i }));
    expect(await screen.findByText(/At least 10 characters/i)).toBeInTheDocument();
    expect(lastEnableBody).toBeNull();

    await user.type(
      within(dialog).getByLabelText("Why"),
      "Receiver decommissioned in the SOC migration",
    );
    await user.click(within(dialog).getByRole("button", { name: /stop notifying/i }));
    await waitFor(() => {
      expect(lastEnableBody).toEqual({
        enabled: false,
        reason: "Receiver decommissioned in the SOC migration",
      });
    });
  });

  it("enables a destination with no reason asked for", async () => {
    const user = setupUser();
    channels = [buildChannel({ enabled: false })];
    renderPage();

    const switches = await screen.findAllByRole("switch");
    await user.click(switches[0]!);
    await waitFor(() => {
      expect(lastEnableBody).toEqual({ enabled: true, reason: "" });
    });
  });

  it("shows an officer the destinations without the controls", async () => {
    renderPage("compliance_officer");
    expect(await screen.findByText("SOC webhook")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /add a destination/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /send a test/i })).not.toBeInTheDocument();
    // The state is still visible, as a tag rather than a switch.
    expect(screen.queryByRole("switch")).not.toBeInTheDocument();
    expect(screen.getByText("on")).toBeInTheDocument();
  });

  it("names the undelivered notifications in the outbox", async () => {
    const user = setupUser();
    renderPage();

    await user.click(await screen.findByRole("tab", { name: /outbox/i }));
    expect(
      await screen.findByText(/gave up after every attempt — somebody was not told/i),
    ).toBeInTheDocument();
    expect(screen.getByText("alert.critical")).toBeInTheDocument();
    expect(screen.getByText("HTTP 404")).toBeInTheDocument();
    expect(screen.getByText("6 attempts")).toBeInTheDocument();
  });

  it("retries only a dead delivery", async () => {
    const user = setupUser();
    renderPage();
    await user.click(await screen.findByRole("tab", { name: /outbox/i }));

    await user.click(await screen.findByRole("button", { name: /^Retry$/ }));
    await waitFor(() => {
      expect(retryCalls).toBe(1);
    });
    expect(await screen.findByText(/fresh attempt budget/i)).toBeInTheDocument();
  });

  it("offers no retry for a queued delivery", async () => {
    const user = setupUser();
    deliveries = [buildDelivery({ status: "pending", attempts: 1, last_error: "HTTP 503" })];
    renderPage();
    await user.click(await screen.findByRole("tab", { name: /outbox/i }));

    expect(await screen.findByText("pending")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Retry$/ })).not.toBeInTheDocument();
  });
});
