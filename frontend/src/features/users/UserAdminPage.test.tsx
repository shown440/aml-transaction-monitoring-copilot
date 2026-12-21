/**
 * Tests for the user directory.
 *
 * MSW rather than a mocked API client, so the request the UI actually
 * builds is the thing under test: a wrong query parameter name is the
 * exact bug a mocked client hides, because the mock accepts whatever it
 * is handed.
 */

import { App as AntApp } from "antd";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setupServer } from "msw/node";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router-dom";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { UserAdminPage } from "@/features/users/UserAdminPage";
import type { User } from "@/shared/types/domain";

const API = "http://localhost:8000/api/v1";

const useAuthMock = vi.hoisted(() => vi.fn());

vi.mock("@/features/auth/AuthProvider", () => ({
  useAuth: useAuthMock,
}));

function buildUser(overrides: Partial<User> = {}): User {
  return {
    user_id: "USR1",
    email: "analyst@example.com",
    full_name: "An Analyst",
    role: "analyst",
    is_active: true,
    created_at: "2026-01-01T00:00:00Z",
    last_login_at: "2026-02-01T09:00:00Z",
    must_change_password: false,
    is_locked: false,
    ...overrides,
  };
}

/**
 * Fill a text field in one event.
 *
 * `user.type` sends a keystroke at a time, and every keystroke re-renders
 * the form and re-runs its validators — enough, in jsdom, to push a
 * three-field form past the default test timeout. Pasting is the same
 * thing from the form's point of view and roughly fifteen times cheaper.
 */
async function fill(field: HTMLElement, value: string): Promise<void> {
  const user = setupUser();
  await user.click(field);
  await user.paste(value);
}

/**
 * A user-event session that can click inside an antd modal.
 *
 * `pointerEventsCheck: 0` is needed because antd's modal mask carries
 * `pointer-events` rules that jsdom reports in a way user-event reads as
 * "this element cannot be clicked", and the click then never resolves. A
 * real browser lays the mask out behind the dialog and the click lands;
 * the check is protecting against a layout problem that does not exist
 * here. Everything else about the interaction stays realistic.
 */
function setupUser(): ReturnType<typeof userEvent.setup> {
  return userEvent.setup({ pointerEventsCheck: 0 });
}

/** Captures the query string of the last list request, for assertions. */
let lastListQuery = "";

const server = setupServer(
  http.get(`${API}/admin/users`, ({ request }) => {
    lastListQuery = new URL(request.url).search;
    return HttpResponse.json({
      users: [
        buildUser(),
        buildUser({
          user_id: "USR2",
          email: "boss@example.com",
          full_name: "A Supervisor",
          role: "supervisor",
          is_locked: true,
          must_change_password: true,
        }),
      ],
      total: 2,
      limit: 25,
      offset: 0,
    });
  }),
);

beforeAll(() => {
  server.listen({ onUnhandledRequest: "error" });
});
afterEach(() => {
  server.resetHandlers();
});
afterAll(() => {
  server.close();
});

function renderPage(): void {
  useAuthMock.mockReturnValue({
    user: buildUser({ user_id: "USRADMIN", role: "admin", full_name: "An Admin" }),
  });

  // `retry: false` so a deliberate failure in a test fails fast rather
  // than being retried three times behind a timeout.
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });

  render(
    <QueryClientProvider client={queryClient}>
      <AntApp>
        <MemoryRouter>
          <UserAdminPage />
        </MemoryRouter>
      </AntApp>
    </QueryClientProvider>,
  );
}

describe("UserAdminPage", () => {
  it("lists users with their role and account state", async () => {
    renderPage();

    expect(await screen.findByText("An Analyst")).toBeInTheDocument();
    expect(screen.getByText("A Supervisor")).toBeInTheDocument();

    // The two states an administrator acts on must be visible without
    // opening a row: a lockout to clear, and a password to rotate.
    expect(screen.getByText("Locked")).toBeInTheDocument();
    expect(screen.getByText("Must rotate")).toBeInTheDocument();
  });

  it("sends the filters as query parameters the backend understands", async () => {
    const user = setupUser();
    renderPage();
    await screen.findByText("An Analyst");

    await user.type(
      screen.getByLabelText("Search users by name or email"),
      "boss{Enter}",
    );

    await waitFor(() => {
      expect(lastListQuery).toContain("q=boss");
    });
    // Paging is the server's job, so the request carries both bounds.
    expect(lastListQuery).toContain("limit=");
    expect(lastListQuery).toContain("offset=0");
  });

  it("shows the one-time password once, and only lets it be dismissed deliberately", async () => {
    const user = setupUser();
    server.use(
      http.post(`${API}/admin/users`, () =>
        HttpResponse.json(
          {
            user: buildUser({ user_id: "USR9", email: "new@example.com", full_name: "New Hire" }),
            temporary_password: "Temp-Horse-Battery-9",
            note: "Pass this on over a channel you trust.",
          },
          { status: 201 },
        ),
      ),
    );

    renderPage();
    await screen.findByText("An Analyst");

    await user.click(screen.getByRole("button", { name: /create user/i }));

    const dialog = await screen.findByRole("dialog");
    await fill(within(dialog).getByLabelText("Email"), "new@example.com");
    await fill(within(dialog).getByLabelText("Full name"), "New Hire");
    await user.click(within(dialog).getByRole("button", { name: /create and issue/i }));

    // The password is masked until revealed, so it is not sitting in
    // plain text on a screen somebody may be sharing.
    expect(await screen.findByText("One-time password issued")).toBeInTheDocument();
    expect(screen.queryByText("Temp-Horse-Battery-9")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /reveal password/i }));
    expect(await screen.findByText("Temp-Horse-Battery-9")).toBeInTheDocument();

    // Dismissing requires acknowledging the handover: this value exists
    // nowhere else, and a modal closed by accident loses it for good.
    const done = screen.getByRole("button", { name: "Done" });
    expect(done).toBeDisabled();
    await user.click(screen.getByRole("checkbox"));
    expect(done).toBeEnabled();
  }, 20_000);

  it("surfaces the server's refusal rather than inventing one", async () => {
    const user = setupUser();
    server.use(
      http.post(`${API}/admin/users`, () =>
        HttpResponse.json(
          {
            error: {
              code: "conflict",
              message: "An account already exists for that email address.",
              details: { email: "taken@example.com" },
            },
          },
          { status: 409 },
        ),
      ),
    );

    renderPage();
    await screen.findByText("An Analyst");

    await user.click(screen.getByRole("button", { name: /create user/i }));
    const dialog = await screen.findByRole("dialog");
    await fill(within(dialog).getByLabelText("Email"), "taken@example.com");
    await fill(within(dialog).getByLabelText("Full name"), "Someone Else");
    await user.click(within(dialog).getByRole("button", { name: /create and issue/i }));

    expect(
      await screen.findByText("An account already exists for that email address."),
    ).toBeInTheDocument();
  }, 20_000);
});
