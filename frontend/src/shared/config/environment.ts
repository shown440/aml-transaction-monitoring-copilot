/**
 * The only module that reads `import.meta.env`.
 *
 * Every `VITE_*` value is parsed and validated here, once, at module load.
 * A missing or malformed value therefore fails loudly on startup instead
 * of surfacing as `undefined` inside a component — which in this app
 * would mean a blank currency symbol on a filing, or a request to
 * `undefined/api/v1/alerts`.
 *
 * Branding lives here too, which is what makes the UI rebrandable from
 * `frontend/.env` without touching code: the colours feed the antd theme
 * and the CSS custom properties, and the names feed the shell, the login
 * page and the footer.
 *
 * Nothing here is secret. Vite inlines `VITE_*` into the bundle at build
 * time, so every value below is visible to anyone who opens devtools.
 */

import { z } from "zod";

/** A CSS colour. Loose on purpose — any valid colour should work. */
const cssColor = z.string().min(3).max(64);

/**
 * `.env` values are strings, and `"false"` is truthy in JavaScript — so a
 * flag read naively is always on.
 *
 * The default is a parameter rather than a trailing `.default()`: after a
 * `.transform()` the schema's input type is still the string union, so
 * `.default(true)` would not type-check.
 */
const booleanFromString = (defaultValue: boolean) =>
  z
    .enum(["true", "false", "1", "0", ""])
    .optional()
    .transform((value) =>
      value === undefined ? defaultValue : value === "true" || value === "1",
    );

const numberFromString = (min: number, max: number) =>
  z.coerce.number().int().min(min).max(max);

const schema = z.object({
  // ── API ──
  VITE_API_BASE_URL: z.string().url(),
  VITE_API_V1_PREFIX: z.string().startsWith("/").default("/api/v1"),
  VITE_API_TIMEOUT_MS: numberFromString(1_000, 300_000).default(30_000),
  VITE_IDLE_TIMEOUT_MINUTES: numberFromString(1, 480).default(30),
  VITE_IDLE_WARNING_MINUTES: numberFromString(1, 60).default(2),

  // ── Branding ──
  VITE_APP_NAME: z.string().min(1).default("AML Transaction Monitoring Copilot"),
  VITE_APP_SHORT_NAME: z.string().min(1).default("AML Copilot"),
  VITE_APP_TAGLINE: z.string().default("Deterministic rules decide. The LLM only explains."),
  VITE_BRAND_LOGO_GLYPH: z.string().min(1).max(2).default("A"),
  VITE_ORG_NAME: z.string().default("Demo Commercial Bank"),
  VITE_ORG_SHORT_NAME: z.string().default("DCB"),

  VITE_BRAND_PRIMARY: cssColor.default("#4338CA"),
  VITE_BRAND_PRIMARY_HOVER: cssColor.default("#4F46E5"),
  VITE_BRAND_ACCENT: cssColor.default("#0EA5E9"),
  VITE_RISK_LOW_COLOR: cssColor.default("#16A34A"),
  VITE_RISK_MEDIUM_COLOR: cssColor.default("#CA8A04"),
  VITE_RISK_HIGH_COLOR: cssColor.default("#EA580C"),
  VITE_RISK_CRITICAL_COLOR: cssColor.default("#DC2626"),
  VITE_COLOR_SUCCESS: cssColor.default("#16A34A"),
  VITE_COLOR_WARNING: cssColor.default("#CA8A04"),
  VITE_COLOR_ERROR: cssColor.default("#DC2626"),
  VITE_COLOR_INFO: cssColor.default("#0EA5E9"),

  VITE_BRAND_RADIUS_PX: numberFromString(0, 32).default(12),
  VITE_BRAND_FONT_SANS: z.string().default("Inter"),
  VITE_BRAND_FONT_MONO: z.string().default("JetBrains Mono"),
  VITE_DEFAULT_THEME_MODE: z.enum(["light", "dark", "system"]).default("system"),

  // ── Locale ──
  VITE_DEFAULT_LOCALE: z.enum(["en", "bn"]).default("en"),
  VITE_CURRENCY_CODE: z.string().length(3).default("BDT"),
  VITE_CURRENCY_SYMBOL: z.string().min(1).max(4).default("৳"),
  VITE_USE_LAKH_CRORE_GROUPING: booleanFromString(true),
  VITE_DISPLAY_TIMEZONE: z.string().default("Asia/Dhaka"),
  VITE_DATE_FORMAT: z.string().default("DD MMM YYYY"),
  VITE_DATETIME_FORMAT: z.string().default("DD MMM YYYY, HH:mm"),

  // ── Author ──
  VITE_AUTHOR_NAME: z.string().default("MD Shifullah"),
  VITE_AUTHOR_GITHUB_URL: z.string().url().default("https://github.com/shown440"),
  VITE_AUTHOR_LINKEDIN_URL: z
    .string()
    .url()
    .default("https://www.linkedin.com/in/shown440/"),
  VITE_REPO_URL: z
    .string()
    .url()
    .default("https://github.com/shown440/aml-transaction-copilot"),

  // ── Feature flags ──
  VITE_SHOW_SYNTHETIC_DATA_BANNER: booleanFromString(true),
  VITE_ENABLE_THRESHOLD_ADMIN: booleanFromString(true),
  VITE_ENABLE_AUDIT_EXPLORER: booleanFromString(true),
  VITE_ENABLE_DEMO_RUNNER: booleanFromString(true),
  VITE_ENABLE_DEVTOOLS: booleanFromString(false),
  VITE_TABLE_PAGE_SIZE: numberFromString(5, 200).default(25),
  VITE_TABLE_VIRTUAL_THRESHOLD: numberFromString(20, 5_000).default(100),
});

/**
 * Drop blank values so a declared-but-empty variable uses its default.
 *
 * `FOO=` in a `.env` file produces `""`, not `undefined`, and zod only
 * applies a `.default()` when the key is absent. Without this, commenting
 * out a value by emptying it fails startup with "must contain at least 3
 * characters" — which is a confusing way to learn that a default existed
 * all along.
 */
function withoutBlanks(source: Record<string, unknown>): Record<string, unknown> {
  return Object.fromEntries(
    Object.entries(source).filter(
      ([, value]) => !(typeof value === "string" && value.trim() === ""),
    ),
  );
}

function parseEnvironment(): z.infer<typeof schema> {
  const result = schema.safeParse(withoutBlanks(import.meta.env));

  if (!result.success) {
    // Fail at startup with the field names, rather than letting the app
    // mount and misbehave somewhere unrelated.
    const problems = result.error.issues
      .map((issue) => `  - ${issue.path.join(".")}: ${issue.message}`)
      .join("\n");
    throw new Error(
      `Invalid frontend configuration. Check frontend/.env against ` +
        `frontend/.env.example:\n${problems}`,
    );
  }
  return result.data;
}

const env = parseEnvironment();

/** API connection. */
export const api = {
  baseUrl: env.VITE_API_BASE_URL.replace(/\/$/, ""),
  prefix: env.VITE_API_V1_PREFIX,
  timeoutMs: env.VITE_API_TIMEOUT_MS,
  /** Fully-qualified v1 URL for a path such as `/alerts`. */
  url(path: string): string {
    return `${this.baseUrl}${this.prefix}${path.startsWith("/") ? path : `/${path}`}`;
  },
  /** Fully-qualified URL for a root-level path such as `/health`. */
  rootUrl(path: string): string {
    return `${this.baseUrl}${path.startsWith("/") ? path : `/${path}`}`;
  },
} as const;

/** Names, links and the logo mark. */
export const branding = {
  appName: env.VITE_APP_NAME,
  appShortName: env.VITE_APP_SHORT_NAME,
  tagline: env.VITE_APP_TAGLINE,
  logoGlyph: env.VITE_BRAND_LOGO_GLYPH,
  orgName: env.VITE_ORG_NAME,
  orgShortName: env.VITE_ORG_SHORT_NAME,
  authorName: env.VITE_AUTHOR_NAME,
  githubUrl: env.VITE_AUTHOR_GITHUB_URL,
  linkedinUrl: env.VITE_AUTHOR_LINKEDIN_URL,
  repoUrl: env.VITE_REPO_URL,
} as const;

/** Colour, shape and type tokens. Feeds both antd and the CSS variables. */
export const theme = {
  primary: env.VITE_BRAND_PRIMARY,
  primaryHover: env.VITE_BRAND_PRIMARY_HOVER,
  accent: env.VITE_BRAND_ACCENT,
  success: env.VITE_COLOR_SUCCESS,
  warning: env.VITE_COLOR_WARNING,
  error: env.VITE_COLOR_ERROR,
  info: env.VITE_COLOR_INFO,
  radiusPx: env.VITE_BRAND_RADIUS_PX,
  fontSans: env.VITE_BRAND_FONT_SANS,
  fontMono: env.VITE_BRAND_FONT_MONO,
  defaultMode: env.VITE_DEFAULT_THEME_MODE,
  /** Semantic risk palette, keyed to the backend's `RiskLevel`. */
  risk: {
    low: env.VITE_RISK_LOW_COLOR,
    medium: env.VITE_RISK_MEDIUM_COLOR,
    high: env.VITE_RISK_HIGH_COLOR,
    critical: env.VITE_RISK_CRITICAL_COLOR,
  },
} as const;

/** Formatting. The backend remains the source of truth for the currency. */
export const locale = {
  default: env.VITE_DEFAULT_LOCALE,
  currencyCode: env.VITE_CURRENCY_CODE,
  currencySymbol: env.VITE_CURRENCY_SYMBOL,
  useLakhCroreGrouping: env.VITE_USE_LAKH_CRORE_GROUPING,
  timezone: env.VITE_DISPLAY_TIMEZONE,
  dateFormat: env.VITE_DATE_FORMAT,
  dateTimeFormat: env.VITE_DATETIME_FORMAT,
} as const;

/** Feature flags and UI limits. */
export const features = {
  showSyntheticDataBanner: env.VITE_SHOW_SYNTHETIC_DATA_BANNER,
  thresholdAdmin: env.VITE_ENABLE_THRESHOLD_ADMIN,
  auditExplorer: env.VITE_ENABLE_AUDIT_EXPLORER,
  demoRunner: env.VITE_ENABLE_DEMO_RUNNER,
  devtools: env.VITE_ENABLE_DEVTOOLS,
  tablePageSize: env.VITE_TABLE_PAGE_SIZE,
  tableVirtualThreshold: env.VITE_TABLE_VIRTUAL_THRESHOLD,
} as const;

/** Auto-logout. An unattended analyst console is an open case queue. */
export const session = {
  idleTimeoutMs: env.VITE_IDLE_TIMEOUT_MINUTES * 60_000,
  idleWarningMs: env.VITE_IDLE_WARNING_MINUTES * 60_000,
} as const;

export const isDevelopment = import.meta.env.DEV;
