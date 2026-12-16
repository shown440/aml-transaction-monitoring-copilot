/**
 * Session state.
 *
 * The access token lives in memory inside the API client, never in
 * `localStorage`. On a page reload there is no token, so the provider
 * calls `/auth/refresh` once: the browser sends the httpOnly refresh
 * cookie, a new access token comes back, and the session is restored
 * without a durable credential ever having been readable by script.
 */

import { message } from "antd";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import {
  ApiError,
  apiClient,
  SESSION_EXPIRED_EVENT,
  setAccessToken,
} from "@/shared/api/client";
import type { LoginResponse, User, UserRole } from "@/shared/types/domain";
import { roleAtLeast } from "@/shared/types/domain";

interface AuthContextValue {
  readonly user: User | null;
  /** True until the initial refresh attempt settles — render nothing yet. */
  readonly isRestoring: boolean;
  readonly isAuthenticated: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  /** UX gating only. Every endpoint enforces its own role server-side. */
  can: (minimumRole: UserRole) => boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }): ReactNode {
  const [user, setUser] = useState<User | null>(null);
  const [isRestoring, setIsRestoring] = useState(true);

  // ── Restore on load ──
  useEffect(() => {
    // An AbortController rather than a mutable flag: React 18's strict
    // mode mounts effects twice, and the second run must be able to see
    // that the first was torn down.
    const controller = new AbortController();
    const isCancelled = (): boolean => controller.signal.aborted;

    async function restore(): Promise<void> {
      try {
        const refreshed = await apiClient.refreshSession();
        if (!refreshed || isCancelled()) return;

        const current = await apiClient.get<User>("/auth/me", {
          signal: controller.signal,
        });
        if (!isCancelled()) setUser(current);
      } catch {
        // No valid session. Normal on a first visit, so it is silent —
        // an error toast here would greet every new visitor.
        if (!isCancelled()) setAccessToken(null);
      } finally {
        if (!isCancelled()) setIsRestoring(false);
      }
    }

    void restore();
    return () => {
      controller.abort();
    };
  }, []);

  // ── React to a session the client could not recover ──
  useEffect(() => {
    const onExpired = (): void => {
      setUser(null);
      // Told, not silently redirected: an analyst mid-disposition needs
      // to know why the screen changed.
      message.warning("Your session has expired. Please sign in again.");
    };
    window.addEventListener(SESSION_EXPIRED_EVENT, onExpired);
    return () => {
      window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
    };
  }, []);

  const login = useCallback(async (email: string, password: string): Promise<void> => {
    // `skipAuthRetry`: a 401 here means wrong credentials, and attempting
    // a token refresh would be meaningless.
    const response = await apiClient.post<LoginResponse>(
      "/auth/login",
      { email, password },
      { skipAuthRetry: true },
    );
    setAccessToken(response.access_token);
    setUser(response.user);
  }, []);

  const logout = useCallback(async (): Promise<void> => {
    try {
      await apiClient.post<undefined>("/auth/logout");
    } catch (error) {
      // Clearing local state regardless: a user who clicked "sign out"
      // must end up signed out even if the server call failed.
      if (error instanceof ApiError && !error.isAuthError) {
        message.error("Sign-out could not be recorded on the server.");
      }
    } finally {
      setAccessToken(null);
      setUser(null);
    }
  }, []);

  const can = useCallback(
    (minimumRole: UserRole): boolean => (user ? roleAtLeast(user.role, minimumRole) : false),
    [user],
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isRestoring,
      isAuthenticated: user !== null,
      login,
      logout,
      can,
    }),
    [user, isRestoring, login, logout, can],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

// A provider and its hook belong together; splitting them for fast
// refresh would be churn for no benefit.
// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (context === null) {
    throw new Error("useAuth must be used inside <AuthProvider>.");
  }
  return context;
}
