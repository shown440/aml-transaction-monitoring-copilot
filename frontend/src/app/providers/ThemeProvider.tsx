/**
 * Theme: antd tokens plus the CSS custom properties Tailwind reads.
 *
 * Both are derived from `frontend/.env`, which is what makes a rebrand an
 * environment change. The alternative — hex values scattered through
 * components and a Tailwind config — means a rebrand is a search-and-
 * replace that always misses something.
 *
 * Dark mode follows the OS by default and is overridable, persisted
 * per-browser. Analysts work long shifts in alert queues; this is a real
 * request, not decoration.
 */

import { ConfigProvider, theme as antdTheme } from "antd";
import enUS from "antd/locale/en_US";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { branding, theme } from "@/shared/config/environment";

export type ThemeMode = "light" | "dark";

interface ThemeContextValue {
  readonly mode: ThemeMode;
  readonly isFollowingSystem: boolean;
  toggle: () => void;
  followSystem: () => void;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

/** Per-viewer preference only. Nothing here is state the server needs. */
const STORAGE_KEY = "aml-copilot:theme-mode";

function readStoredMode(): ThemeMode | null {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    return stored === "light" || stored === "dark" ? stored : null;
  } catch {
    // Private windows and blocked site data both throw. A missing theme
    // preference must never stop the console from rendering.
    return null;
  }
}

function systemMode(): ThemeMode {
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

/** Palette per mode. Brand colours come from configuration; neutrals do not. */
function neutrals(mode: ThemeMode): Record<string, string> {
  return mode === "dark"
    ? {
        "--text-ink": "#E5E7EB",
        "--text-slate": "#9CA3AF",
        "--bg-soft": "#111827",
        "--bg-panel": "#1F2937",
        "--border-hairline": "#374151",
      }
    : {
        "--text-ink": "#111827",
        "--text-slate": "#6B7280",
        "--bg-soft": "#F9FAFB",
        "--bg-panel": "#FFFFFF",
        "--border-hairline": "#E5E7EB",
      };
}

function applyCssVariables(mode: ThemeMode): void {
  const root = document.documentElement;
  const variables: Record<string, string> = {
    "--brand-primary": theme.primary,
    "--brand-primary-hover": theme.primaryHover,
    "--brand-accent": theme.accent,
    "--risk-low": theme.risk.low,
    "--risk-medium": theme.risk.medium,
    "--risk-high": theme.risk.high,
    "--risk-critical": theme.risk.critical,
    "--font-sans": theme.fontSans,
    "--font-mono": theme.fontMono,
    "--radius-brand": `${String(theme.radiusPx)}px`,
    ...neutrals(mode),
  };
  for (const [name, value] of Object.entries(variables)) {
    root.style.setProperty(name, value);
  }
  root.setAttribute("data-theme", mode);
  root.style.colorScheme = mode;
}

export function ThemeProvider({ children }: { children: ReactNode }): ReactNode {
  const [storedMode, setStoredMode] = useState<ThemeMode | null>(() =>
    theme.defaultMode === "system" ? readStoredMode() : theme.defaultMode,
  );
  const [resolvedSystem, setResolvedSystem] = useState<ThemeMode>(systemMode);

  const mode = storedMode ?? resolvedSystem;

  // Track the OS preference so "follow system" keeps following it.
  useEffect(() => {
    const query = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = (event: MediaQueryListEvent): void => {
      setResolvedSystem(event.matches ? "dark" : "light");
    };
    query.addEventListener("change", onChange);
    return () => {
      query.removeEventListener("change", onChange);
    };
  }, []);

  useEffect(() => {
    applyCssVariables(mode);
  }, [mode]);

  // The tab title follows the configured app name.
  useEffect(() => {
    document.title = branding.appShortName;
  }, []);

  const toggle = useCallback(() => {
    setStoredMode((current) => {
      const next: ThemeMode = (current ?? systemMode()) === "dark" ? "light" : "dark";
      try {
        window.localStorage.setItem(STORAGE_KEY, next);
      } catch {
        // Preference not persisted; the session still honours it.
      }
      return next;
    });
  }, []);

  const followSystem = useCallback(() => {
    try {
      window.localStorage.removeItem(STORAGE_KEY);
    } catch {
      // Nothing to clear.
    }
    setStoredMode(null);
  }, []);

  const antdConfig = useMemo(
    () => ({
      algorithm: mode === "dark" ? antdTheme.darkAlgorithm : antdTheme.defaultAlgorithm,
      token: {
        colorPrimary: theme.primary,
        colorPrimaryHover: theme.primaryHover,
        colorSuccess: theme.success,
        colorWarning: theme.warning,
        colorError: theme.error,
        colorInfo: theme.info,
        borderRadius: theme.radiusPx,
        fontFamily: `'${theme.fontSans}', system-ui, -apple-system, sans-serif`,
        fontFamilyCode: `'${theme.fontMono}', ui-monospace, monospace`,
        fontSize: 14,
      },
      components: {
        // Denser tables: an alert queue is read as a list of many rows,
        // and antd's default padding shows far fewer per screen.
        Table: { cellPaddingBlock: 10, headerBg: "transparent" },
        Card: { paddingLG: 20 },
        Descriptions: { labelBg: "transparent" },
      },
    }),
    [mode],
  );

  const value = useMemo<ThemeContextValue>(
    () => ({ mode, isFollowingSystem: storedMode === null, toggle, followSystem }),
    [mode, storedMode, toggle, followSystem],
  );

  return (
    <ThemeContext.Provider value={value}>
      <ConfigProvider theme={antdConfig} locale={enUS}>
        {children}
      </ConfigProvider>
    </ThemeContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useThemeMode(): ThemeContextValue {
  const context = useContext(ThemeContext);
  if (context === null) {
    throw new Error("useThemeMode must be used inside <ThemeProvider>.");
  }
  return context;
}
