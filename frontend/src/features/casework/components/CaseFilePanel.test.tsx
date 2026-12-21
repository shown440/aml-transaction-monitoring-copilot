/**
 * Tests for the case-file panel.
 *
 * MSW rather than a mocked client, so what the UI really builds is what
 * gets asserted — including the multipart upload, which is the one
 * request in the application a hand-rolled fetch would get wrong.
 *
 * The assertions concentrate on what this panel can get dangerously
 * wrong:
 *
 * 1. offering an edit or a delete, when the record is append-only;
 * 2. letting a reversal through without a reason, so the audit trail
 *    says a document vanished and nothing says why;
 * 3. showing a retracted note as though it had never been written;
 * 4. claiming a downloaded document's checksum matched when no checksum
 *    was sent at all.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App as AntApp } from "antd";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { CaseFilePanel } from "@/features/casework/components/CaseFilePanel";
import type { CaseAttachment, CaseNote, User, UserRole } from "@/shared/types/domain";

const API = "http://localhost:8000/api/v1";
const ALERT_ID = "ALT86CE12F70FB5";

const useAuthMock = vi.hoisted(() => vi.fn());

vi.mock("@/features/auth/AuthProvider", () => ({
  useAuth: useAuthMock,
}));

function setupUser(): ReturnType<typeof userEvent.setup> {
  // antd's modal mask reads as unclickable under jsdom.
  return userEvent.setup({ pointerEventsCheck: 0 });
}

const RANK: Readonly<Record<UserRole, number>> = {
  analyst: 0,
  supervisor: 1,
  compliance_officer: 2,
  admin: 3,
};

function buildAuthUser(role: UserRole): User {
  return {
    user_id: "USRCASE",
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

const KINDS = {
  note_kinds: [
    { value: "observation", label: "Observation" },
    { value: "customer_contact", label: "Customer contact" },
    { value: "internal_escalation", label: "Internal escalation" },
    { value: "regulator_correspondence", label: "Regulator correspondence" },
  ],
  attachment_kinds: [
    { value: "statement", label: "Account statement" },
    { value: "other", label: "Other" },
  ],
  accepted_content_types: ["application/pdf", "text/csv"],
  accepted_extensions: [".csv", ".pdf"],
  max_attachments: 20,
};

const NOTE_TEXT = "Called the relationship manager; deposits claimed to be crop sales.";

function buildNote(overrides: Partial<CaseNote> = {}): CaseNote {
  return {
    id: "NOTE1",
    alert_id: ALERT_ID,
    kind: "observation",
    kind_label: "Observation",
    body: NOTE_TEXT,
    author_id: "USRCASE",
    created_at: "2026-12-18T09:00:00Z",
    retracted_at: null,
    retracted_by: null,
    retraction_reason: null,
    ...overrides,
  };
}

function buildAttachment(overrides: Partial<CaseAttachment> = {}): CaseAttachment {
  return {
    id: "ATT1",
    alert_id: ALERT_ID,
    kind: "statement",
    kind_label: "Account statement",
    filename: "statement.pdf",
    content_type: "application/pdf",
    byte_size: 2048,
    content_sha256: "a".repeat(64),
    description: "Branch counter deposit slips",
    uploaded_by: "USRCASE",
    created_at: "2026-12-18T10:00:00Z",
    withdrawn_at: null,
    withdrawn_by: null,
    withdrawal_reason: null,
    ...overrides,
  };
}

/** Captured so a test can assert what the UI actually sent. */
let lastNoteBody: Record<string, unknown> | null = null;
let lastReasonBody: Record<string, unknown> | null = null;
let uploadCalls = 0;
let lastUploadType = "";
let sendChecksum = true;

let notes: CaseNote[] = [buildNote()];
let attachments: CaseAttachment[] = [buildAttachment()];

const server = setupServer(
  http.get(`${API}/cases/kinds`, () => HttpResponse.json(KINDS)),
  http.get(`${API}/cases/${ALERT_ID}`, () => {
    const live = attachments.filter((row) => row.withdrawn_at === null);
    return HttpResponse.json({
      alert_id: ALERT_ID,
      notes,
      attachments,
      attachments_held: live.length,
      attachments_limit: KINDS.max_attachments,
      stored_bytes: live.reduce((total, row) => total + row.byte_size, 0),
    });
  }),
  http.post(`${API}/cases/${ALERT_ID}/notes`, async ({ request }) => {
    lastNoteBody = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json({ note: buildNote({ id: "NOTE2" }) }, { status: 201 });
  }),
  http.post(`${API}/cases/notes/NOTE1/retract`, async ({ request }) => {
    lastReasonBody = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json({
      note: buildNote({ retracted_at: "2026-12-19T09:00:00Z", retraction_reason: "Wrong case." }),
    });
  }),
  http.post(`${API}/cases/${ALERT_ID}/attachments`, ({ request }) => {
    // Only the headers are inspected. Neither `request.formData()` nor
    // `request.text()` resolves for a multipart body under jsdom — the
    // stream never completes — so what this asserts is that the upload
    // went out as multipart with a browser-generated boundary. That the
    // parts themselves arrive correctly is covered where it can be:
    // `tests/integration/test_casework_api.py`, against the real API.
    uploadCalls += 1;
    lastUploadType = request.headers.get("content-type") ?? "";
    return HttpResponse.json({ attachment: buildAttachment({ id: "ATT2" }) }, { status: 201 });
  }),
  http.get(`${API}/cases/attachments/ATT1/content`, () =>
    HttpResponse.arrayBuffer(new TextEncoder().encode("%PDF-1.7\n").buffer as ArrayBuffer, {
      headers: {
        "Content-Type": "application/octet-stream",
        "Content-Disposition": 'attachment; filename="statement.pdf"',
        ...(sendChecksum ? { "X-Content-SHA256": "deadbeef" } : {}),
      },
    }),
  ),
  http.post(`${API}/cases/attachments/ATT1/withdraw`, async ({ request }) => {
    lastReasonBody = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json({
      attachment: buildAttachment({
        withdrawn_at: "2026-12-19T09:00:00Z",
        withdrawal_reason: "Wrong customer.",
      }),
    });
  }),
);

beforeAll(() => {
  server.listen({ onUnhandledRequest: "error" });
});
afterEach(() => {
  server.resetHandlers();
  lastNoteBody = null;
  lastReasonBody = null;
  uploadCalls = 0;
  lastUploadType = "";
  sendChecksum = true;
  notes = [buildNote()];
  attachments = [buildAttachment()];
  vi.clearAllMocks();
});
afterAll(() => {
  server.close();
});

function renderPanel(role: UserRole = "analyst"): ReturnType<typeof render> {
  asRole(role);
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AntApp>
        <CaseFilePanel alertId={ALERT_ID} />
      </AntApp>
    </QueryClientProvider>,
  );
}

describe("the record is append-only", () => {
  it("offers no edit and no delete on a note", async () => {
    renderPanel("admin");
    expect(await screen.findByText(NOTE_TEXT)).toBeInTheDocument();

    expect(screen.queryByRole("button", { name: /^edit$/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^delete$/i })).not.toBeInTheDocument();
  });

  it("keeps a retracted note readable and struck through", async () => {
    notes = [
      buildNote({ retracted_at: "2026-12-19T09:00:00Z", retraction_reason: "Wrong case file." }),
    ];
    renderPanel();

    const body = await screen.findByText(NOTE_TEXT);
    // The text survives: "we wrote this and then withdrew it" is a fact
    // about the case, not something to hide.
    expect(body.className).toContain("line-through");
    expect(screen.getByText(/retracted/i)).toBeInTheDocument();
    // And it cannot be retracted twice.
    expect(screen.queryByRole("button", { name: /retract/i })).not.toBeInTheDocument();
  });
});

describe("adding a note", () => {
  it("refuses one that is too short to be a record", async () => {
    const user = setupUser();
    renderPanel();
    await screen.findByText(NOTE_TEXT);

    await user.type(screen.getByLabelText("Note"), "called them");
    await user.click(screen.getByRole("button", { name: /add note/i }));

    expect(await screen.findByText(/at least 15 characters/i)).toBeInTheDocument();
    expect(lastNoteBody).toBeNull();
  });

  it("sends the kind with the body", async () => {
    const user = setupUser();
    renderPanel();
    await screen.findByText(NOTE_TEXT);

    await user.type(screen.getByLabelText("Note"), NOTE_TEXT);
    await user.click(screen.getByRole("button", { name: /add note/i }));

    await waitFor(() => {
      expect(lastNoteBody).toEqual({ kind: "observation", body: NOTE_TEXT });
    });
  });
});

describe("retracting", () => {
  it("is hidden from an analyst and offered to a supervisor", async () => {
    renderPanel("analyst");
    await screen.findByText(NOTE_TEXT);
    expect(screen.queryByRole("button", { name: /retract/i })).not.toBeInTheDocument();

    renderPanel("supervisor");
    await waitFor(() => {
      expect(screen.getAllByRole("button", { name: /retract/i }).length).toBeGreaterThan(0);
    });
  });

  it("will not submit without a reason, then sends the one given", async () => {
    const user = setupUser();
    renderPanel("supervisor");
    await screen.findByText(NOTE_TEXT);

    await user.click(screen.getByRole("button", { name: /retract/i }));
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: /record/i }));
    expect(await within(dialog).findByText(/a reason is required/i)).toBeInTheDocument();
    expect(lastReasonBody).toBeNull();

    await user.type(within(dialog).getByLabelText("Reason"), "Recorded on the wrong case.");
    await user.click(within(dialog).getByRole("button", { name: /record/i }));

    await waitFor(() => {
      expect(lastReasonBody).toEqual({ reason: "Recorded on the wrong case." });
    });
  });
});

describe("attaching a document", () => {
  it("sends the file as multipart with a browser-generated boundary", async () => {
    const user = setupUser();
    renderPanel();
    await screen.findByText(NOTE_TEXT);

    await user.click(screen.getByRole("button", { name: /attach document/i }));
    const dialog = await screen.findByRole("dialog");
    const file = new File(["%PDF-1.7\n"], "deposit.pdf", { type: "application/pdf" });
    await user.upload(within(dialog).getByLabelText("File"), file);
    await user.type(within(dialog).getByLabelText(/what it shows/i), "Counter slips");
    await user.click(within(dialog).getByRole("button", { name: /^attach$/i }));

    await waitFor(() => {
      expect(uploadCalls).toBe(1);
    });
    // The browser sets the boundary itself; a hand-written Content-Type
    // would make the server read every part as one blob.
    expect(lastUploadType).toContain("multipart/form-data; boundary=");
    // And the dialog closes, which is how the analyst knows it landed.
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
  });

  it("limits the file picker to the types the server accepts", async () => {
    const user = setupUser();
    renderPanel();
    await screen.findByText(NOTE_TEXT);

    await user.click(screen.getByRole("button", { name: /attach document/i }));
    const dialog = await screen.findByRole("dialog");

    expect(within(dialog).getByLabelText("File")).toHaveAttribute("accept", ".csv,.pdf");
  });
});

describe("withdrawing a document", () => {
  it("is hidden from an analyst", async () => {
    renderPanel("analyst");
    expect(await screen.findByText("statement.pdf")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /withdraw/i })).not.toBeInTheDocument();
  });

  it("warns that the bytes are destroyed and the record is not", async () => {
    const user = setupUser();
    renderPanel("compliance_officer");
    await screen.findByText("statement.pdf");

    await user.click(screen.getByRole("button", { name: /withdraw/i }));

    expect(await screen.findByText(/stored bytes are destroyed/i)).toBeInTheDocument();
    expect(screen.getByText(/the record of the document/i)).toBeInTheDocument();
  });

  it("shows a withdrawn document as withdrawn rather than removing it", async () => {
    attachments = [
      buildAttachment({
        withdrawn_at: "2026-12-19T09:00:00Z",
        withdrawal_reason: "Wrong customer.",
      }),
    ];
    renderPanel("compliance_officer");

    expect(await screen.findByText("statement.pdf")).toBeInTheDocument();
    expect(screen.getByText(/^withdrawn/i)).toBeInTheDocument();
    // No download: the bytes are gone, and offering the button would be
    // offering a 409.
    expect(screen.queryByRole("button", { name: /download/i })).not.toBeInTheDocument();
  });

  it("does not count a withdrawn document against the per-case limit", async () => {
    attachments = [
      buildAttachment({
        withdrawn_at: "2026-12-19T09:00:00Z",
        withdrawal_reason: "Wrong customer.",
      }),
    ];
    renderPanel();

    expect(await screen.findByText(/0 of 20 documents/)).toBeInTheDocument();
  });
});

describe("downloading", () => {
  it("says the bytes were not checked when the response carries no checksum", async () => {
    const user = setupUser();
    sendChecksum = false;
    // jsdom implements no object URLs. Only these two methods are
    // replaced — swapping the whole `URL` global would take its
    // constructor with it, which every later request needs.
    const createObjectURL = vi.fn(() => "blob:stub");
    const original = Object.getOwnPropertyDescriptor(URL, "createObjectURL");
    Object.defineProperty(URL, "createObjectURL", { value: createObjectURL, configurable: true });
    Object.defineProperty(URL, "revokeObjectURL", { value: vi.fn(), configurable: true });
    // Saving is an anchor click, and jsdom answers a click on an anchor by
    // trying to navigate to its href. It cannot navigate, so it prints a
    // "Not implemented" stack that reads like a failure in a passing test.
    // Recording the click instead both silences that and asserts the thing
    // the test is actually about: that the save was triggered.
    const anchorClick = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => undefined);

    try {
      renderPanel();
      await screen.findByText("statement.pdf");
      await user.click(screen.getByRole("button", { name: /download/i }));

      expect(await screen.findByText(/carried no checksum/i)).toBeInTheDocument();
      expect(createObjectURL).toHaveBeenCalledTimes(1);
      expect(anchorClick).toHaveBeenCalledTimes(1);
    } finally {
      anchorClick.mockRestore();
      if (original !== undefined) Object.defineProperty(URL, "createObjectURL", original);
    }
  }, 30_000);

  it("refuses to save bytes whose checksum does not match", async () => {
    const user = setupUser();
    const createObjectURL = vi.fn(() => "blob:stub");
    const original = Object.getOwnPropertyDescriptor(URL, "createObjectURL");
    Object.defineProperty(URL, "createObjectURL", { value: createObjectURL, configurable: true });
    Object.defineProperty(URL, "revokeObjectURL", { value: vi.fn(), configurable: true });
    // Saving is an anchor click, and jsdom answers a click on an anchor by
    // trying to navigate to its href. It cannot navigate, so it prints a
    // "Not implemented" stack that reads like a failure in a passing test.
    // Recording the click instead both silences that and asserts the thing
    // the test is actually about: that the save was triggered.
    const anchorClick = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => undefined);

    try {
      renderPanel();
      await screen.findByText("statement.pdf");
      await user.click(screen.getByRole("button", { name: /download/i }));

      expect(await screen.findByText(/do not match their checksum/i)).toBeInTheDocument();
      // The file is not saved: a corrupted document reaching a filing is
      // worse than a download that fails with a reason.
      expect(createObjectURL).not.toHaveBeenCalled();
      expect(anchorClick).not.toHaveBeenCalled();
    } finally {
      anchorClick.mockRestore();
      if (original !== undefined) Object.defineProperty(URL, "createObjectURL", original);
    }
  }, 30_000);
});
