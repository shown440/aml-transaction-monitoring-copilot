/**
 * Tests for the head-anchoring panel.
 *
 * Two things here are worth more than the rest.
 *
 * The **unanchored window** must be rendered as the server reports it.
 * "The chain is anchored" is only true up to the last checkpoint, and a
 * screen that printed a green tick while two hundred entries sat
 * uncovered would be the kind of overstatement this whole feature exists
 * to avoid.
 *
 * The **three verdicts** must stay separate. A valid signature made with
 * an untrusted key is not a corrupt row — it is what a re-signed chain
 * looks like — so a UI that collapsed them into one pass/fail would hide
 * the attack inside a tick.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App as AntApp } from "antd";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { CheckpointPanel } from "@/features/audit/components/CheckpointPanel";
import type {
  AuditCheckpoint,
  CheckpointStatus,
  CheckpointVerdict,
  User,
  UserRole,
} from "@/shared/types/domain";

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

const TRUSTED = "abc123def4567890";

function buildAuthUser(role: UserRole): User {
  return {
    user_id: "USRCKPT",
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

function buildCheckpoint(overrides: Partial<AuditCheckpoint> = {}): AuditCheckpoint {
  return {
    checkpoint_id: "CKPT-1",
    head_sequence: 4120,
    chain_head_hash: "a".repeat(64),
    signed_at: "2026-12-22T03:30:00Z",
    environment: "production",
    algorithm: "ed25519",
    signature: "c2lnbmF0dXJl",
    public_key_fingerprint: TRUSTED,
    ...overrides,
  };
}

function buildVerdict(overrides: Partial<CheckpointVerdict> = {}): CheckpointVerdict {
  return {
    checkpoint_id: "CKPT-1",
    head_sequence: 4120,
    signed_at: "2026-12-22T03:30:00Z",
    public_key_fingerprint: TRUSTED,
    signature_valid: true,
    key_is_trusted: true,
    chain_matches: true,
    is_sound: true,
    message: "Signed by the trusted key, and the chain still matches what was signed.",
    ...overrides,
  };
}

let status: CheckpointStatus = {
  is_configured: true,
  trusted_public_key_fingerprint: TRUSTED,
  total_checkpoints: 1,
  latest: buildCheckpoint(),
  entries_since_latest: 0,
  message: "Anchored to sequence 4120, with nothing written since.",
};
let checkpoints: AuditCheckpoint[] = [buildCheckpoint()];
let verdicts: CheckpointVerdict[] = [buildVerdict()];
let signed = 0;

const server = setupServer(
  http.get(`${API}/audit/checkpoints/status`, () => HttpResponse.json(status)),
  http.get(`${API}/audit/checkpoints`, () =>
    HttpResponse.json({
      items: checkpoints,
      total: checkpoints.length,
      limit: 50,
      offset: 0,
      has_more: false,
    }),
  ),
  http.post(`${API}/audit/checkpoints/verify`, () =>
    HttpResponse.json({
      items: verdicts,
      checked: verdicts.length,
      all_sound: verdicts.every((verdict) => verdict.is_sound),
    }),
  ),
  http.post(`${API}/audit/checkpoints`, () => {
    signed += 1;
    return HttpResponse.json(buildCheckpoint({ head_sequence: 4130 }), { status: 201 });
  }),
);

beforeAll(() => {
  server.listen({ onUnhandledRequest: "error" });
});
afterEach(() => {
  server.resetHandlers();
  signed = 0;
  status = {
    is_configured: true,
    trusted_public_key_fingerprint: TRUSTED,
    total_checkpoints: 1,
    latest: buildCheckpoint(),
    entries_since_latest: 0,
    message: "Anchored to sequence 4120, with nothing written since.",
  };
  checkpoints = [buildCheckpoint()];
  verdicts = [buildVerdict()];
  vi.clearAllMocks();
});
afterAll(() => {
  server.close();
});

function renderPanel(role: UserRole = "admin"): ReturnType<typeof render> {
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
        <CheckpointPanel />
      </AntApp>
    </QueryClientProvider>,
  );
}

describe("the head anchoring panel", () => {
  it("reports the server's unanchored window rather than implying none", async () => {
    status = {
      ...status,
      entries_since_latest: 212,
      message: "Anchored to sequence 4120. 212 later entries are not yet covered by a checkpoint.",
    };
    renderPanel();

    expect(await screen.findByText(/212 later entries are not yet covered/)).toBeInTheDocument();
    expect(screen.getByText("212")).toBeInTheDocument();
  });

  it("says plainly when no signing key is configured", async () => {
    status = {
      is_configured: false,
      trusted_public_key_fingerprint: null,
      total_checkpoints: 0,
      latest: null,
      entries_since_latest: null,
      message:
        "No signing key is configured, so the chain's head is not anchored. Tampering remains evident through the hash chain, but a rewrite that recomputed every hash would not be.",
    };
    checkpoints = [];
    renderPanel();

    expect(await screen.findByText("No signing key configured")).toBeInTheDocument();
    expect(screen.getByText(/not anchored/)).toBeInTheDocument();
    // An empty list would otherwise read as "the chain has never been
    // checkpointed", which is a different and better-sounding fact.
    expect(
      screen.getByText(/Checkpointing is not configured, so nothing has been signed/),
    ).toBeInTheDocument();
  });

  it("keeps the three verdicts separate when only the chain changed", async () => {
    verdicts = [
      buildVerdict({
        signature_valid: true,
        key_is_trusted: true,
        chain_matches: false,
        is_sound: false,
        message:
          "The audit entry at this sequence no longer has the hash that was signed: the chain was rewritten after this checkpoint was made.",
      }),
    ];
    renderPanel("compliance_officer");

    await userEvent.click(await screen.findByRole("button", { name: /verify checkpoints/i }));

    // The row itself is sound; the chain is not. Conflating the two would
    // report corruption where the real finding is a rewrite.
    expect(await screen.findByText("chain changed")).toBeInTheDocument();
    expect(screen.getByText("signature")).toBeInTheDocument();
    expect(screen.getByText("trusted key")).toBeInTheDocument();
    expect(screen.getByText(/the chain was rewritten/)).toBeInTheDocument();
  });

  it("flags a checkpoint signed by a key it does not trust", async () => {
    const foreign = "ffffffffffffffff";
    checkpoints = [buildCheckpoint({ public_key_fingerprint: foreign })];
    verdicts = [
      buildVerdict({
        public_key_fingerprint: foreign,
        signature_valid: true,
        key_is_trusted: false,
        chain_matches: true,
        is_sound: false,
        message:
          "The signature is valid, but it was made with a key this deployment does not trust. A re-signed chain looks exactly like this.",
      }),
    ];
    renderPanel("compliance_officer");

    // Marked before anything is even verified: the fingerprint on the row
    // already differs from the configured one.
    expect(await screen.findByText("unexpected")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /verify checkpoints/i }));
    expect(await screen.findByText("untrusted key")).toBeInTheDocument();
    expect(screen.getByText(/does not trust/)).toBeInTheDocument();
  });

  it("lets an admin sign the head on demand", async () => {
    renderPanel("admin");

    await userEvent.click(await screen.findByRole("button", { name: /sign now/i }));
    await waitFor(() => {
      expect(signed).toBe(1);
    });
  });

  it("hides signing from a compliance officer", async () => {
    renderPanel("compliance_officer");

    expect(await screen.findByRole("button", { name: /verify checkpoints/i })).toBeInTheDocument();
    // The endpoint is admin-only. A visible button here would be a
    // guaranteed 403 behind a control that looks available.
    expect(screen.queryByRole("button", { name: /sign now/i })).not.toBeInTheDocument();
    expect(screen.queryByText("Not permitted")).not.toBeInTheDocument();
  });

  it("hides the controls a lower role may not use without announcing it", async () => {
    // Found by screenshotting the console as each role: these three
    // guards had no `fallback`, so a supervisor met three full-page
    // "Not permitted" panels stacked across the card where the buttons
    // belong. Absence is the message for an inline control.
    renderPanel("supervisor");

    await waitFor(() => {
      expect(screen.queryByRole("button", { name: /export/i })).not.toBeInTheDocument();
    });
    expect(screen.queryByText("Not permitted")).not.toBeInTheDocument();
    // The panel itself still renders for them — they may read it.
    expect(screen.getByText("Head anchoring")).toBeInTheDocument();
  });

  it("hides every control from an analyst", async () => {
    renderPanel("analyst");

    await waitFor(() => {
      expect(screen.queryByRole("button", { name: /sign now/i })).not.toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /verify checkpoints/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /export/i })).not.toBeInTheDocument();
    expect(screen.queryByText("Not permitted")).not.toBeInTheDocument();
  });

  it("shows which key and algorithm signed each checkpoint", async () => {
    renderPanel();

    // Twice over: once as the configured trusted key, once on the row.
    // Both are meant to be visible — comparing them is how a reader spots
    // a checkpoint signed by something else.
    await waitFor(() => {
      expect(screen.getAllByText(TRUSTED).length).toBeGreaterThanOrEqual(2);
    });
    expect(screen.getByText("ed25519")).toBeInTheDocument();
  });
});
