/**
 * Capture one annotated screenshot of every console view, for every role
 * whose view of it actually differs, and write the role matrix that the
 * engineering guide publishes.
 *
 * ## Why a script and not a folder of hand-taken screenshots
 *
 * A hand-taken screenshot is a claim about the interface that nothing
 * re-checks. Six weeks after a control moves behind a different role, the
 * picture in the documentation still shows the old arrangement and
 * nobody notices. This script derives three things from the running
 * application in one pass:
 *
 *  1. the screenshot, with every interactive control outlined and
 *     numbered;
 *  2. the control inventory behind those numbers — label, kind, and
 *     whether it was disabled;
 *  3. the per-role differences, computed by comparing inventories rather
 *     than by reading the source.
 *
 * Re-running it is the only way the guide's role tables get updated, so
 * they cannot drift from the build without somebody deleting the step.
 *
 * ## Why it logs in through the form
 *
 * Injecting a token would be faster and would test nothing. The point of
 * the exercise is to see what a real holder of each role sees, including
 * the screens where the router refuses them, so each role signs in the
 * way a person would.
 *
 * ## Deduplication
 *
 * Four roles over twenty-one views is eighty-four screenshots, most of
 * them identical: an analyst and a supervisor see the same alert queue.
 * A view is captured again for a later role only when its control
 * inventory differs from one already captured. The report records which
 * roles share an image, which is what lets the guide say "identical for
 * analyst and supervisor" and mean it.
 *
 * Usage:
 *   node scripts/capture-console-screenshots.mjs [--base http://localhost:5173]
 *
 * Needs the stack running (`make up`) and a seeded database (`make seed`).
 * Credentials come from backend/.env and are never printed.
 */

import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { spawnSync } from "node:child_process";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, "..", "..");
const IMAGE_DIR = join(REPO_ROOT, "docs", "images", "console");
const REPORT_PATH = join(IMAGE_DIR, "inventory.json");

/** Ranked, lowest first — the same order the backend's role table uses. */
const ROLES = /** @type {const} */ ([
  { role: "analyst", envPrefix: "DEMO_ANALYST" },
  { role: "supervisor", envPrefix: "DEMO_SUPERVISOR" },
  { role: "compliance_officer", envPrefix: "DEMO_OFFICER" },
  { role: "admin", envPrefix: "DEMO_ADMIN" },
]);

/**
 * Every view worth a picture.
 *
 * `tab` is a tab label to click after the route loads: the pages that
 * carry tabs keep the active one in component state rather than in the
 * URL, so there is no address that lands on one directly.
 *
 * `rowLink` opens the first row of a table and captures the detail screen
 * it leads to, which is how the alert detail and its casework panel get
 * captured without hardcoding an alert id that the next seed would
 * invalidate.
 */
const VIEWS = [
  { id: "login", title: "Sign in", path: "/login", anonymous: true },
  { id: "dashboard", title: "Dashboard", path: "/" },
  { id: "alert-queue", title: "Alert queue", path: "/alerts" },
  { id: "alert-detail", title: "Alert detail", path: "/alerts", rowLink: true },
  { id: "rules-catalogue", title: "Rule catalogue · In force now", path: "/rules" },
  { id: "rules-definitions", title: "Rule catalogue · Definitions", path: "/rules", tab: "Definitions" },
  { id: "rules-tuning", title: "Rule catalogue · Tuning", path: "/rules", tab: "Tuning" },
  { id: "rules-approvals", title: "Rule catalogue · Approvals", path: "/rules", tab: "Approvals" },
  { id: "watchlists-lists", title: "Watchlists · Lists", path: "/watchlists" },
  { id: "watchlists-name-test", title: "Watchlists · Test a name", path: "/watchlists", tab: "Test a name" },
  { id: "watchlists-exemptions", title: "Watchlists · Exemptions", path: "/watchlists", tab: "Exemptions" },
  { id: "filings-register", title: "Filings · Register", path: "/filings" },
  { id: "filings-outstanding", title: "Filings · Outstanding", path: "/filings", tab: "Outstanding" },
  { id: "filings-templates", title: "Filings · Export templates", path: "/filings", tab: "Export templates" },
  { id: "screening", title: "Screen a batch", path: "/screening" },
  { id: "notifications-channels", title: "Notifications · Destinations", path: "/notifications" },
  { id: "notifications-outbox", title: "Notifications · Outbox", path: "/notifications", tab: "Outbox" },
  { id: "audit", title: "Audit trail", path: "/audit" },
  { id: "users", title: "Users and roles", path: "/users" },
  { id: "demo", title: "Synthetic run", path: "/demo" },
  { id: "change-password", title: "Change password", path: "/change-password" },
];

/** Read KEY=value pairs from an env file without exporting them anywhere. */
function readEnvFile(path) {
  /** @type {Record<string, string>} */
  const values = {};
  if (!existsSync(path)) return values;
  for (const rawLine of readFileSync(path, "utf8").split("\n")) {
    const line = rawLine.trim();
    if (line === "" || line.startsWith("#")) continue;
    const eq = line.indexOf("=");
    if (eq === -1) continue;
    values[line.slice(0, eq).trim()] = line.slice(eq + 1).trim().replace(/^["']|["']$/g, "");
  }
  return values;
}

/**
 * Outline and number every interactive control, then describe them.
 *
 * Runs inside the page. The overlay is drawn as absolutely positioned
 * siblings rather than by styling the controls themselves, so nothing
 * reflows and the screenshot shows the real layout.
 */
function annotateInPage() {
  const SELECTOR = [
    "button:not([aria-hidden='true'])",
    "[role='tab']",
    "a[href]",
    "input[type='checkbox']",
    ".ant-switch",
    ".ant-select-selector",
    ".ant-picker",
    "input[type='text']",
    "input[type='password']",
    "input[type='search']",
    "textarea",
    "input[type='file']",
  ].join(",");

  document.querySelectorAll("[data-capture-overlay]").forEach((node) => {
    node.remove();
  });

  const overlay = document.createElement("div");
  overlay.setAttribute("data-capture-overlay", "true");
  overlay.style.cssText =
    "position:absolute;inset:0;pointer-events:none;z-index:2147483647;font:700 12px/1 ui-sans-serif,system-ui,sans-serif";
  document.body.appendChild(overlay);

  const seen = new Set();
  const controls = [];
  /** First number given to a label, so a table's 40 identical row buttons are one entry. */
  const firstSeenAt = new Map();
  let index = 0;

  for (const element of Array.from(document.querySelectorAll(SELECTOR))) {
    const box = element.getBoundingClientRect();
    if (box.width < 12 || box.height < 12) continue;
    const style = window.getComputedStyle(element);
    if (style.visibility === "hidden" || style.display === "none" || style.opacity === "0") continue;

    // A control inside another matched control (an icon button wrapped in
    // a link, say) would be numbered twice and outlined twice.
    if (Array.from(seen).some((other) => other !== element && other.contains(element))) continue;
    seen.add(element);

    const label =
      (element.getAttribute("aria-label") ??
        element.getAttribute("title") ??
        element.getAttribute("placeholder") ??
        element.textContent ??
        "")
        .replace(/\s+/g, " ")
        .trim()
        // A tab label carries its Badge count in the same text node, so
        // "Filings3" and "Filings7" are the same control on two days.
        // The count is data; keeping it would report a difference in the
        // database as a difference in permissions.
        .replace(/(\D)\d+$/, "$1")
        .trim()
        .slice(0, 80) || element.tagName.toLowerCase();

    const kind = element.matches("[role='tab']")
      ? "tab"
      : element.matches(".ant-switch")
        ? "switch"
        : element.matches("a[href]")
          ? "link"
          : element.matches("button")
            ? "button"
            : element.matches(".ant-select-selector, .ant-picker")
              ? "select"
              : "field";

    const disabled =
      element.hasAttribute("disabled") ||
      element.getAttribute("aria-disabled") === "true" ||
      element.classList.contains("ant-switch-disabled") ||
      element.closest("[aria-disabled='true']") !== null;

    // Where the control sits decides how a reader finds it again.
    const region = element.closest("aside, .ant-layout-sider")
      ? "sidebar"
      : element.closest("header, .ant-layout-header")
        ? "header"
        : element.closest(".ant-drawer")
          ? "drawer"
          : element.closest(".ant-modal")
            ? "modal"
            : element.closest("footer, .ant-layout-footer")
              ? "footer"
              : "main";

    // The footer holds the author's links, not console functionality.
    if (region === "footer") continue;

    // A table renders the same control once per row. Numbering each one
    // buries the screenshot under badges and tells a reader nothing the
    // first one did not; count the repeats instead.
    const identity = `${region}|${kind}|${label}|${String(disabled)}`;
    const alreadyAt = firstSeenAt.get(identity);
    if (alreadyAt !== undefined) {
      const entry = controls.find((control) => control.n === alreadyAt);
      if (entry !== undefined) entry.count += 1;
      continue;
    }

    index += 1;
    firstSeenAt.set(identity, index);
    controls.push({ n: index, kind, label, disabled, region, count: 1 });

    const marker = document.createElement("div");
    const colour = disabled ? "#94a3b8" : "#be123c";
    marker.style.cssText = [
      "position:absolute",
      `left:${String(box.left + window.scrollX - 3)}px`,
      `top:${String(box.top + window.scrollY - 3)}px`,
      `width:${String(box.width + 6)}px`,
      `height:${String(box.height + 6)}px`,
      `border:2px solid ${colour}`,
      "border-radius:6px",
    ].join(";");

    const badge = document.createElement("div");
    badge.textContent = String(index);
    badge.style.cssText = [
      "position:absolute",
      `left:${String(Math.max(box.left + window.scrollX - 11, 2))}px`,
      `top:${String(Math.max(box.top + window.scrollY - 11, 2))}px`,
      "min-width:18px",
      "height:18px",
      "padding:0 4px",
      "border-radius:9px",
      `background:${colour}`,
      "color:#fff",
      "display:flex",
      "align-items:center",
      "justify-content:center",
      "box-shadow:0 1px 3px rgba(0,0,0,.35)",
    ].join(";");

    overlay.append(marker, badge);
  }

  return controls;
}

/** Remove the overlay so the next capture starts from a clean page. */
function clearOverlayInPage() {
  document.querySelectorAll("[data-capture-overlay]").forEach((node) => {
    node.remove();
  });
}

/**
 * What makes two roles' view of one screen different.
 *
 * Only the main region counts. The sidebar also differs by role — an
 * analyst has no Audit trail entry — but it differs identically on every
 * screen, so including it would force four near-identical copies of all
 * twenty views to record one fact. The navigation is captured and
 * described once, on its own.
 */
function signatureOf(controls, headline) {
  const body = controls
    .filter((control) => control.region === "main")
    .map((control) => `${control.kind}:${control.label}:${control.disabled ? "off" : "on"}`)
    .join("|");
  return createHash("sha256").update(`${headline}::${body}`).digest("hex").slice(0, 12);
}

/**
 * Shrink a capture, if the machine has pngquant.
 *
 * A console screenshot is flat colour and text, so quantising to a
 * 256-colour palette is visually lossless at roughly a third of the
 * bytes — and these files live in the repository for good. Without
 * pngquant the capture still succeeds, just larger.
 */
function compress(path) {
  const result = spawnSync("pngquant", ["--force", "--skip-if-larger", "--quality", "60-90", "--output", path, path], {
    stdio: "ignore",
  });
  return result.status === 0;
}

/** Wait for the data a screen needs, without guessing at a fixed delay. */
async function settle(page) {
  await page.waitForLoadState("networkidle").catch(() => undefined);
  // Ant Design animates panels in; a capture during the transition shows
  // half-faded controls, and the overlay boxes land where the control was
  // rather than where it ends up.
  await page.waitForTimeout(450);
}

async function main() {
  const baseArgIndex = process.argv.indexOf("--base");
  const base = baseArgIndex === -1 ? "http://localhost:5173" : process.argv[baseArgIndex + 1];

  // Recapturing one screen after a UI change should not cost a full run,
  // and a partial run merges into the existing inventory rather than
  // replacing it.
  const onlyIndex = process.argv.indexOf("--only");
  const only = onlyIndex === -1 ? null : new Set(process.argv[onlyIndex + 1].split(","));
  const views = only === null ? VIEWS : VIEWS.filter((view) => only.has(view.id));
  if (views.length === 0) {
    console.error(`--only matched no view. Known ids: ${VIEWS.map((view) => view.id).join(", ")}`);
    process.exit(2);
  }

  let chromium;
  try {
    ({ chromium } = await import("playwright"));
  } catch {
    console.error(
      "playwright is not installed. Run:\n  npm install --save-dev playwright\n  npx playwright install chromium",
    );
    process.exit(2);
  }

  const env = readEnvFile(join(REPO_ROOT, "backend", ".env"));
  const missing = ROLES.filter(
    (entry) => (env[`${entry.envPrefix}_EMAIL`] ?? "") === "" || (env[`${entry.envPrefix}_PASSWORD`] ?? "") === "",
  );
  if (missing.length > 0) {
    console.error(
      `backend/.env is missing credentials for: ${missing.map((entry) => entry.role).join(", ")}`,
    );
    process.exit(2);
  }

  mkdirSync(IMAGE_DIR, { recursive: true });

  const browser = await chromium.launch();
  /** signature → { file, roles[] } */
  const bySignature = new Map();
  let compressed = false;
  /** view id → role → capture */
  const report = { base, captured_at: new Date().toISOString(), views: [] };

  for (const view of views) {
    const perRole = {};

    for (const { role, envPrefix } of ROLES) {
      const context = await browser.newContext({
        viewport: { width: 1440, height: 980 },
        colorScheme: "light",
        reducedMotion: "reduce",
      });
      const page = await context.newPage();

      try {
        if (view.anonymous === true) {
          await page.goto(`${base}${view.path}`, { waitUntil: "domcontentloaded" });
        } else {
          await page.goto(`${base}/login`, { waitUntil: "domcontentloaded" });
          await page.fill("#email", env[`${envPrefix}_EMAIL`]);
          await page.fill("#password", env[`${envPrefix}_PASSWORD`]);
          await page.click("button[type='submit']");
          await page.waitForURL((url) => !url.pathname.endsWith("/login"), { timeout: 20_000 });
          await page.goto(`${base}${view.path}`, { waitUntil: "domcontentloaded" });
        }
        await settle(page);

        if (view.rowLink === true) {
          // The queue renders its identifier column as a link to the
          // detail screen; taking the first one keeps the capture working
          // across reseeds.
          const firstRow = page.locator("tbody tr td a").first();
          if ((await firstRow.count()) > 0) {
            await firstRow.click();
            await settle(page);
          }
        }

        if (view.tab !== undefined) {
          const tab = page.getByRole("tab", { name: new RegExp(view.tab, "i") });
          if ((await tab.count()) > 0) {
            await tab.first().click();
            await settle(page);
          }
        }

        const headline =
          (await page.locator("#main-content h1, #main-content h2, #main-content h3").first().textContent().catch(() => "")) ?? "";
        // The exact copy ForbiddenState renders — see
        // src/shared/components/states.tsx. A looser pattern matched the
        // ordinary screens too, and reported nothing as refused.
        const forbidden =
          (await page.getByText(/This screen is available to the .* role and above/i).count()) > 0;

        const controls = await page.evaluate(annotateInPage);
        const signature = signatureOf(controls, headline.trim());

        const existing = bySignature.get(`${view.id}:${signature}`);
        if (existing !== undefined) {
          existing.roles.push(role);
          perRole[role] = { image: existing.file, signature, controls, forbidden, same_as: existing.roles[0] };
          await page.evaluate(clearOverlayInPage);
        } else {
          const file = `${view.id}--${role}.png`;
          await page.screenshot({ path: join(IMAGE_DIR, file), fullPage: true });
          compressed = compress(join(IMAGE_DIR, file)) || compressed;
          bySignature.set(`${view.id}:${signature}`, { file, roles: [role] });
          perRole[role] = { image: file, signature, controls, forbidden };
        }

        process.stdout.write(
          `${view.id.padEnd(24)} ${role.padEnd(19)} ${String(controls.length).padStart(3)} controls  ${perRole[role].same_as === undefined ? "captured" : `same as ${perRole[role].same_as}`}\n`,
        );
      } catch (error) {
        perRole[role] = { error: String(error).split("\n")[0] };
        process.stdout.write(`${view.id.padEnd(24)} ${role.padEnd(19)} FAILED ${perRole[role].error}\n`);
      } finally {
        await context.close();
      }

      if (view.anonymous === true) break; // one capture is the whole story
    }

    report.views.push({ id: view.id, title: view.title, path: view.path, tab: view.tab ?? null, roles: perRole });
  }

  await browser.close();
  report.compressed = compressed;
  if (only !== null && existsSync(REPORT_PATH)) {
    const previous = JSON.parse(readFileSync(REPORT_PATH, "utf8"));
    const captured = new Map(report.views.map((view) => [view.id, view]));
    report.views = previous.views.map((view) => captured.get(view.id) ?? view);
    for (const view of captured.values()) {
      if (!previous.views.some((earlier) => earlier.id === view.id)) report.views.push(view);
    }
  }
  writeFileSync(REPORT_PATH, `${JSON.stringify(report, null, 2)}\n`);
  if (!compressed) {
    process.stdout.write("pngquant was not found, so the captures are unoptimised. brew install pngquant\n");
  }
  process.stdout.write(`\nInventory written to ${REPORT_PATH}\n`);
}

await main();
