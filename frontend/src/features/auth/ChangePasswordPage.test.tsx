/**
 * Tests for the change-password screen.
 *
 * Two behaviours are worth pinning down. A forced rotation must offer no
 * way back into the application, because every other endpoint is refused
 * and a "back to the dashboard" link would just produce a 403. And a
 * successful change must sign the user out, because the server stops
 * honouring the token this page is holding the moment it succeeds — a
 * screen that carried on would start failing a request at a time.
 */

import { App as AntApp } from "antd";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setupServer } from "msw/node";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router-dom";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { ChangePasswordPage } from "@/features/auth/ChangePasswordPage";
import type { User } from "@/shared/types/domain";

const API = "http://localhost:8000/api/v1";

const useAuthMock = vi.hoisted(() => vi.fn());
const logoutMock = vi.hoisted(() => vi.fn());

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
    last_login_at: null,
    must_change_password: false,
    is_locked: false,
    ...overrides,
  };
}

const server = setupServer();

beforeAll(() => {
  server.listen({ onUnhandledRequest: "error" });
});
afterEach(() => {
  server.resetHandlers();
});
afterAll(() => {
  server.close();
});

beforeEach(() => {
  logoutMock.mockReset();
  logoutMock.mockResolvedValue(undefined);
});

/** See the user-admin test for why the pointer-events check is off. */
function setupUser(): ReturnType<typeof userEvent.setup> {
  return userEvent.setup({ pointerEventsCheck: 0 });
}

function renderPage(mustChangePassword: boolean): void {
  useAuthMock.mockReturnValue({
    user: buildUser({ must_change_password: mustChangePassword }),
    logout: logoutMock,
  });

  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });

  render(
    <QueryClientProvider client={queryClient}>
      <AntApp>
        <MemoryRouter>
          <ChangePasswordPage />
        </MemoryRouter>
      </AntApp>
    </QueryClientProvider>,
  );
}

async function fill(label: string | RegExp, value: string): Promise<void> {
  const user = setupUser();
  await user.click(screen.getByLabelText(label));
  await user.paste(value);
}

describe("ChangePasswordPage", () => {
  it("offers no way back into the application during a forced rotation", () => {
    renderPage(true);

    expect(screen.getByText("A temporary password is in use")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign out instead" })).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Back to the dashboard" }),
    ).not.toBeInTheDocument();
  });

  it("lets a voluntary change be abandoned", () => {
    renderPage(false);

    expect(screen.queryByText("A temporary password is in use")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Back to the dashboard" })).toBeInTheDocument();
  });

  it("signs the user out after a successful change", async () => {
    server.use(http.post(`${API}/auth/change-password`, () => HttpResponse.json(buildUser())));

    const user = setupUser();
    renderPage(true);

    await fill("Temporary password", "Issued-By-Admin-1!");
    await fill("New password", "Chosen-By-Me-9!");
    await fill("Repeat the new password", "Chosen-By-Me-9!");
    await user.click(screen.getByRole("button", { name: "Change password" }));

    await waitFor(() => {
      expect(logoutMock).toHaveBeenCalledTimes(1);
    });
  }, 20_000);

  it("puts a weak-password rejection on the field that caused it", async () => {
    server.use(
      http.post(`${API}/auth/change-password`, () =>
        HttpResponse.json(
          {
            error: {
              code: "weak_password",
              message: "Password must contain a symbol.",
            },
          },
          { status: 401 },
        ),
      ),
    );

    const user = setupUser();
    renderPage(false);

    await fill("Current password", "Known-Only-To-Me-1!");
    // Passes the client-side rules so the request is actually made; the
    // server is the one rejecting it here.
    await fill("New password", "Another-Valid-1!");
    await fill("Repeat the new password", "Another-Valid-1!");
    await user.click(screen.getByRole("button", { name: "Change password" }));

    expect(await screen.findByText("Password must contain a symbol.")).toBeInTheDocument();
    // A field-level rejection must not also end the session.
    expect(logoutMock).not.toHaveBeenCalled();
  }, 20_000);

  it("catches a mismatched repeat before any request is made", async () => {
    const user = setupUser();
    renderPage(false);

    await fill("Current password", "Known-Only-To-Me-1!");
    await fill("New password", "Chosen-By-Me-9!");
    await fill("Repeat the new password", "Mistyped-By-Me-9!");
    await user.click(screen.getByRole("button", { name: "Change password" }));

    // No MSW handler is registered for the endpoint, so a request would
    // fail the suite outright — which is the assertion.
    expect(await screen.findByText("The two passwords do not match.")).toBeInTheDocument();
  }, 20_000);
});
