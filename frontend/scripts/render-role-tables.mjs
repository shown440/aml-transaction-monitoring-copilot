/**
 * Render §6.6 of the engineering guide from the capture inventory.
 *
 * The prose is written here; every control label, number, role column and
 * image name comes from docs/images/console/inventory.json, which
 * capture-console-screenshots.mjs writes. That split is the point: a
 * reviewer can rewrite a paragraph without touching a figure, and a
 * figure cannot be edited by hand at all — the next capture would
 * overwrite it.
 *
 * Usage:
 *   node scripts/render-role-tables.mjs > /tmp/section.md
 *
 * The output is pasted into ENGINEERING-GUIDE.md under the heading it
 * generates. It is not written into the guide directly: the surrounding
 * chapter is hand-written, and a script that edits a 9,000-line document
 * in place is a script that will one day eat it.
 */

import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, "..", "..");
const IMAGE_DIR = "docs/images/console";

const ROLES = ["analyst", "supervisor", "compliance_officer", "admin"];
const HEAD = { analyst: "analyst", supervisor: "supervisor", compliance_officer: "officer", admin: "admin" };

/** Seeded rows are data, not controls: they change with every reseed. */
const DATA = /^(ALT[0-9A-F…]*|CTR-\d{4}-|STR-\d{4}-|v\d*|R|Mohammad Khaled Hossain)$/;
const SKIP = new Set(["Skip to main content"]);

const BENGALI_DIGITS = ["০", "১", "২", "৩", "৪", "৫", "৬", "৭", "৮", "৯"];
const bn = (value) => String(value).replace(/\d/g, (digit) => BENGALI_DIGITS[Number(digit)]);

/** Per screen: a Bengali gloss, an English one, and an optional note. */
const PROSE = {
  "login": [
    "সবার আগের পর্দা, কোনো ভূমিকা ছাড়াই।",
    "Before any role exists. Three controls, and a failed attempt counts toward a lockout.",
    null
  ],
  "dashboard": [
    "সবাই একই ড্যাশবোর্ড দেখেন — এখানে ভূমিকা অনুযায়ী কিছু বদলায় না।",
    "Identical for all four roles: the figures are portfolio-wide and no control on it writes anything.",
    null
  ],
  "alert-queue": [
    "তালিকা, ছাঁকনি আর প্রতিটি সারির লিংক — চার ভূমিকাতেই এক।",
    "Identical for all four roles. Every role may read every alert; §6.5 records that there is no per-branch scoping.",
    null
  ],
  "alert-detail": [
    "কেসের পুরো নথি। এখানেই প্রথম ভূমিকা অনুযায়ী পার্থক্য দেখা যায়।",
    "The case file, and the first screen where the roles part company. An analyst works the case; only a supervisor can pull a submitted draft back, and only a compliance officer can withdraw a filing that has already gone out.",
    null
  ],
  "rules-catalogue": [
    "কোন সীমা এখন বলবৎ — পড়ার পর্দা।",
    "The thresholds in force, as the engine holds them. Read-only for everybody; the administrator gets one extra control, which only moves them to the Definitions tab.",
    null
  ],
  "rules-definitions": [
    "রুল তৈরি, বদল ও চালু-বন্ধ — শুধু প্রশাসক।",
    "Authoring. Everyone may read a definition and its history; only an administrator may create one, retune it or switch it off — and switching one off is itself staged for approval.",
    null
  ],
  "rules-tuning": [
    "বিশ্লেষকের সিদ্ধান্ত থেকে সীমা শেখা।",
    "Recommendations derived from dispositions. Everyone may read them; only an administrator may generate a new set, and applying one goes through the same approval path as any other change.",
    null
  ],
  "rules-approvals": [
    "দ্বিতীয় মানুষের অপেক্ষায় থাকা পরিবর্তনগুলো — এখানেই maker-checker চোখে পড়ে।",
    "The maker-checker queue, and the clearest picture in this chapter. The seeded proposal was made by the administrator, so the administrator's own view offers no Approve button at all — it reads *Awaiting someone else*. A compliance officer, who did not make it, gets Approve and Reject.",
    "This is the one screen where the **administrator sees less than a compliance officer**, and it is not an accident: the database `CHECK` in [§6.3](#63-how-it-is-enforced---কীভাবে-কার্যকর-হয়) refuses an approver who is the proposer, whatever their rank. The interface shows that rule rather than letting someone press a button that the database would reject."
  ],
  "watchlists-lists": [
    "কোন তালিকা আছে, কোনটা চালু।",
    "The lists themselves. Everybody reads them and their versions; a compliance officer may switch one on or off, and only an administrator may register a new list or upload a version to it.",
    null
  ],
  "watchlists-name-test": [
    "একটা নাম ঠুকে দেখা — কে মেলে, কত স্কোরে।",
    "Score one name against the active lists. Identical for all four roles: it writes nothing, and an analyst asking \"would this customer have matched?\" is ordinary casework.",
    null
  ],
  "watchlists-exemptions": [
    "একজন গ্রাহককে একটা নামের সঙ্গে না-মেলানোর অনুরোধ, আর তার অনুমোদন।",
    "Exemptions: a case worker argues that a customer is not the listed person, and somebody senior accepts or refuses the argument. The request stays inactive until then, so the match keeps alerting in the meantime.",
    null
  ],
  "filings-register": [
    "সব CTR/STR নথি ও তাদের অবস্থা।",
    "Every filing and its state. An analyst drafts; only a compliance officer gets the Review control that leads to approving, rejecting or transmitting one.",
    null
  ],
  "filings-outstanding": [
    "যে অ্যালার্টগুলোর নথি এখনো তৈরি হয়নি।",
    "Alerts that owe a filing and have not got one. Same split as the register: drafting is open, reviewing is not.",
    null
  ],
  "filings-templates": [
    "কোন ঘর কোথায় বসবে — রপ্তানির ছক।",
    "The export templates. Everyone may read a mapping and its versions; a compliance officer may put a version in force; only an administrator may register a template or edit a mapping.",
    null
  ],
  "screening": [
    "একটা ব্যাচ ঠুকে দিয়ে ইঞ্জিন চালানো।",
    "Paste a batch and run the engine. Identical for all four roles, and the deterministic path writes nothing: it is the fastest way to show that the same input gives the same alerts.",
    null
  ],
  "notifications-channels": [
    "কোথায় খবর যাবে। বিশ্লেষক ও তত্ত্বাবধায়ক এই পর্দাই পান না।",
    "Where notifications go. The route itself is closed below compliance officer, so an analyst or a supervisor typing the address gets the refusal panel rather than a blank screen. An officer reads the destinations; only an administrator may add one, edit one, test one or switch it on.",
    null
  ],
  "notifications-outbox": [
    "কী পাঠানো হলো, কী আটকে গেল।",
    "What was sent and what failed. Same closed route; the retry control appears for an administrator only once a delivery has actually failed, so the seeded demo — where both deliveries succeeded — does not show it.",
    null
  ],
  "audit": [
    "কে কী করেছে, আর শিকল অক্ষত কি না। চারটি ভূমিকাই আলাদা দেখে।",
    "The audit trail, and the only screen where all four roles see something different. An analyst is refused outright — the people being audited do not read the audit. A supervisor reads it and may verify the hash chain. A compliance officer additionally verifies and exports the signed checkpoints. Only an administrator may sign the head on demand.",
    null
  ],
  "users": [
    "অ্যাকাউন্ট, ভূমিকা, পাসওয়ার্ড রিসেট — শুধু প্রশাসক।",
    "Accounts and roles. Closed below administrator at the route, so everybody else gets the refusal panel. Every row carries edit, deactivate and password-reset controls, which is why the administrator's capture has so many more numbers than any other screen.",
    null
  ],
  "demo": [
    "নতুন করে ডেটা বানিয়ে ইঞ্জিন চালানো — উপস্থাপনার জন্য।",
    "Generate a fresh synthetic portfolio and screen it. Identical for all four roles; it is a demonstration aid, and what it writes is fabricated data that the banner above it declares.",
    null
  ],
  "change-password": [
    "নিজের পাসওয়ার্ড বদল — সবাই পারেন, নিজেরটাই।",
    "Everybody, for their own account only. Reachable while a temporary password is in force, which is the one state where no other screen is.",
    null
  ]
};

const BN_TITLES = {
  "login": "সাইন ইন",
  "dashboard": "ড্যাশবোর্ড",
  "alert-queue": "অ্যালার্ট তালিকা",
  "alert-detail": "অ্যালার্টের বিস্তারিত",
  "rules-catalogue": "রুল তালিকা · এখন বলবৎ",
  "rules-definitions": "রুল তালিকা · সংজ্ঞা",
  "rules-tuning": "রুল তালিকা · টিউনিং",
  "rules-approvals": "রুল তালিকা · অনুমোদন",
  "watchlists-lists": "ওয়াচলিস্ট · তালিকাসমূহ",
  "watchlists-name-test": "ওয়াচলিস্ট · নাম যাচাই",
  "watchlists-exemptions": "ওয়াচলিস্ট · অব্যাহতি",
  "filings-register": "ফাইলিং · নথিপত্র",
  "filings-outstanding": "ফাইলিং · বকেয়া",
  "filings-templates": "ফাইলিং · রপ্তানির ছক",
  "screening": "ব্যাচ screening",
  "notifications-channels": "নোটিফিকেশন · গন্তব্য",
  "notifications-outbox": "নোটিফিকেশন · আউটবক্স",
  "audit": "অডিট ট্রেইল",
  "users": "ব্যবহারকারী ও ভূমিকা",
  "demo": "সিনথেটিক রান",
  "change-password": "পাসওয়ার্ড বদল"
};

/**
 * GitHub's heading slug, Bengali included.
 *
 * Each space becomes one hyphen — they are not collapsed. A heading with
 * a "·" in it loses the character and keeps both spaces around it, so
 * "Rule catalogue · Approvals" anchors as "rule-catalogue--approvals"
 * with two. Collapsing them produces a link that silently goes nowhere.
 */
function anchor(text) {
  return (
    "#" +
    text
      .trim()
      .toLowerCase()
      .replace(/[^\w\s\u0980-\u09FF-]/g, "")
      .replace(/\s/g, "-")
  );
}

function controlsOf(view) {
  const rows = new Map();
  for (const role of ROLES) {
    for (const control of view.roles[role]?.controls ?? []) {
      if (control.region !== "main") continue;
      if (SKIP.has(control.label) || DATA.test(control.label)) continue;
      const entry = rows.get(control.label) ?? new Map();
      entry.set(role, control);
      rows.set(control.label, entry);
    }
  }
  return [...rows.entries()].sort((left, right) => {
    const rank = (per) => {
      for (const [index, role] of ROLES.entries()) {
        if (per.has(role)) return index * 1000 + per.get(role).n;
      }
      return 9000;
    };
    return rank(left[1]) - rank(right[1]);
  });
}

function imagesOf(view) {
  const out = [];
  const seen = new Set();
  for (const role of ROLES) {
    const image = view.roles[role]?.image;
    if (image !== undefined && !seen.has(image)) {
      seen.add(image);
      out.push([role, image]);
    }
  }
  return out;
}

const inventory = JSON.parse(readFileSync(join(REPO_ROOT, IMAGE_DIR, "inventory.json"), "utf8"));
const views = inventory.views;
const totalImages = new Set(views.flatMap((view) => imagesOf(view).map(([, image]) => image))).size;
const differing = views.filter((view) => imagesOf(view).length > 1).length;

const out = [];
const w = (line = "") => out.push(line);

w("## 6.6 Every screen, control by control - প্রতিটি পর্দা, প্রতিটি বোতাম");
w();
w('> **আপনার প্রশ্ন / Your question:** *"every frontend page er kon menu, submenu,');
w('> button, sob options theke role wise k ki ki kaj korte parbe?"*');
w();
w("**বাংলা:** [§6.2](#62-who-can-do-what---কোন-পদ-কী-পারে) বলেছে **কোন কাজ** কে করতে");
w("পারে। এই অংশটা দেখায় সেটা **পর্দায় কেমন দেখায়** — কোন বোতামটা কার চোখে পড়ে, কোনটা");
w("ধূসর, আর কোন পর্দাটা কারও জন্য একেবারেই খোলে না। প্রতিটা ছবি চালু কনসোল থেকে তোলা,");
w("প্রতিটা বোতামের গায়ে নম্বর বসানো, আর নিচের টেবিলটা সেই নম্বর ধরে ধরে বলে কে কী পায়।");
w();
w("**English:** §6.2 says which *actions* each role may take. This section shows what that");
w("looks like on the glass: which control a role is offered, which is greyed, and which");
w("screen does not open for them at all. Every picture below was taken from the running");
w("console, with each interactive control outlined and numbered, and every table is");
w("generated from the same capture rather than written by hand.");
w();
w("### How these pictures were made - ছবিগুলো কীভাবে তোলা");
w();
w("**বাংলা:** হাতে তোলা স্ক্রিনশট ছয় সপ্তাহ পরেই মিথ্যা হয়ে যায় — কেউ টের পায় না। তাই");
w("এগুলো একটা স্ক্রিপ্ট দিয়ে তোলা, যেটা চারটে ভূমিকায় সত্যিকারের লগইন করে, প্রতিটা পর্দায়");
w("যায়, প্রতিটা বোতামের চারপাশে বাক্স আঁকে, আর কোন ভূমিকা কী দেখল তার তালিকা JSON-এ");
w("লিখে রাখে। নিচের সব টেবিল ওই JSON থেকে তৈরি।");
w();
w("**English:** A hand-taken screenshot is a claim nothing re-checks. These are produced by");
w("[frontend/scripts/capture-console-screenshots.mjs](frontend/scripts/capture-console-screenshots.mjs),");
w("which signs in through the form as each of the four demo roles, visits every screen,");
w("outlines and numbers each interactive control, and writes what it saw to");
w("[docs/images/console/inventory.json](docs/images/console/inventory.json).");
w("[render-role-tables.mjs](frontend/scripts/render-role-tables.mjs) turns that file into the");
w("tables below.");
w();
w("| Convention | Meaning / মানে |");
w("|---|---|");
w("| **Red outline and number** | The control is there and usable for that role<br>**বাংলা:** বোতামটা আছে এবং ব্যবহারযোগ্য |");
w("| **Grey outline and number** | The control is there but disabled — present, refused<br>**বাংলা:** আছে, কিন্তু নিষ্ক্রিয় |");
w("| **Not in the picture** | The role is not offered it at all<br>**বাংলা:** এই ভূমিকার জন্য বোতামটা আঁকাই হয়নি |");
w('| **"same as analyst"** | The capture compared the control inventories and found no difference, so one image serves both roles<br>**বাংলা:** দুই ভূমিকার জন্য একই ছবি, কারণ পার্থক্য পাওয়া যায়নি |');
w();
w(`**বাংলা:** ${bn(views.length)}টা পর্দা × ৪টা ভূমিকা = ৮৪টা সম্ভাব্য ছবি। কিন্তু বেশিরভাগ পর্দা`);
w("দুই ভূমিকার চোখে হুবহু এক, তাই আলাদা ছবি তোলা হয়েছে শুধু তখনই যখন সত্যিই পার্থক্য আছে —");
w(`মোট **${bn(totalImages)}টা ছবি**, যার মধ্যে **${bn(differing)}টা পর্দায়** ভূমিকাভেদে তফাত পাওয়া গেছে।`);
w();
w("**English:** Two screens needed demo data before they could show anything: the approvals");
w("queue and the exemptions tab are maker-checker queues, and a seeded database that had");
w("already settled every decision showed empty tables where the Approve and Reject controls");
w("belong. `scripts/seed.py` now leaves one rule change and one exemption waiting for a");
w("second person, and resolves neither — a seed that approved its own proposal would");
w("demonstrate the opposite of the rule it illustrates.");
w();
w("```bash");
w("make screenshots                  # recapture everything (needs `make up` and `make seed`)");
w("make screenshots only=audit       # recapture one screen after a UI change");
w("```");
w();
w("> **বাংলা:** ছবির প্রতিটা নাম, হিসাব আর লেনদেন **বানানো** — স্থির seed থেকে তৈরি");
w("> সিনথেটিক ডেটা। কোনো আসল গ্রাহকের তথ্য এখানে নেই, আর প্রতিটা পর্দার উপরে সেই");
w("> ঘোষণাটা স্থায়ীভাবে দেখানো থাকে।");
w("> **English:** Every name, account and amount in these pictures is fabricated from a");
w("> fixed seed, and the banner saying so is not dismissible.");
w();
w("### What is in this section - এই অংশে কী আছে");
w();
w("| # | Screen | বাংলা | Roles that see something different |");
w("|---|---|---|---|");
views.forEach((view, index) => {
  const heading = `${view.title} - ${BN_TITLES[view.id]}`;
  const images = imagesOf(view);
  const differs =
    images.length === 1
      ? "none — one picture serves all four"
      : images.map(([role]) => HEAD[role]).join(", ");
  w(`| ${index + 1} | [${view.title}](${anchor(heading)}) | ${BN_TITLES[view.id]} | ${differs} |`);
});
w();
w("### The navigation itself - মেনুতে কে কী পায়");
w();
w("**বাংলা:** পর্দায় ঢোকার আগে মেনু। বাঁ পাশের ছয়টা এন্ট্রি সবাই পান; বাকি তিনটে ভূমিকা");
w("অনুযায়ী যোগ হয়। মেনু লুকানো মানে **সুবিধা**, নিরাপত্তা নয় — কেউ সরাসরি ঠিকানা লিখে");
w("ঢুকতে চাইলে route guard আর API দুটোই আলাদা করে আটকায়।");
w();
w("**English:** Six entries for everybody, three added by role. Hiding one is a courtesy, not");
w("a control: typing the address still meets the route guard, and the endpoints behind it");
w("refuse independently. Source:");
w("[AppShell.tsx](frontend/src/app/layout/AppShell.tsx).");
w();
w("| Menu entry | Path | analyst | supervisor | officer | admin |");
w("|---|---|:-:|:-:|:-:|:-:|");
for (const [label, path, floor] of [
  ["Dashboard", "/", null],
  ["Alert queue", "/alerts", null],
  ["Rule catalogue", "/rules", null],
  ["Watchlists", "/watchlists", null],
  ["Filings", "/filings", null],
  ["Screen a batch", "/screening", null],
  ["Audit trail", "/audit", "supervisor"],
  ["Notifications", "/notifications", "compliance_officer"],
  ["Users and roles", "/users", "admin"],
  ["Synthetic run", "/demo", null],
]) {
  const cells = ROLES.map((role) =>
    floor === null || ROLES.indexOf(role) >= ROLES.indexOf(floor) ? "yes" : "-",
  );
  w(`| ${label} | \`${path}\` | ${cells.join(" | ")} |`);
}
w();
w("**বাংলা:** *Audit trail* আর *Synthetic run* দুটো feature flag-এর পিছনেও আছে");
w("(`VITE_ENABLE_AUDIT_EXPLORER`, `VITE_ENABLE_DEMO_RUNNER`) — ভূমিকা ঠিক থাকলেও flag");
w("বন্ধ থাকলে এন্ট্রিটা আসে না।");
w();
w("**English:** Two of these also sit behind feature flags, so the right role is necessary");
w("and not sufficient. The header carries four more controls that no role changes: collapse");
w("the sidebar, the narrative-layer indicator, the theme toggle, and the account menu, which");
w("holds *Change password* and *Sign out*.");
w();

for (const view of views) {
  const heading = `${view.title} - ${BN_TITLES[view.id]}`;
  const [bnGloss, enGloss, note] = PROSE[view.id];
  const refused = ROLES.filter((role) => view.roles[role]?.forbidden === true);

  w(`### ${heading}`);
  w();
  w(`\`${view.path}\`${view.tab === null ? "" : ` · tab **${view.tab}**`}`);
  w();
  w(`**বাংলা:** ${bnGloss}`);
  w();
  w(`**English:** ${enGloss}`);
  w();
  if (refused.length > 0) {
    w(`> **Refused outright / একেবারে বন্ধ:** ${refused.map((role) => HEAD[role]).join(", ")}. **বাংলা:** ঠিকানা লিখে ঢুকলেও`);
    w('> পর্দার বদলে *"Not permitted"* প্যানেল দেখায়, ফাঁকা পর্দা নয় — কার কাছে যেতে হবে');
    w("> সেটা বলা থাকে।");
    w();
  }
  for (const [role, image] of imagesOf(view)) {
    w(`![${view.title}, as the ${HEAD[role]} role sees it](${IMAGE_DIR}/${image})`);
    w();
    w(`*${view.title} — the ${HEAD[role]} view.*`);
    w();
  }
  w("| In the picture | Control | analyst | supervisor | officer | admin |");
  w("|---|---|:-:|:-:|:-:|:-:|");
  for (const [label, per] of controlsOf(view)) {
    const first = ROLES.filter((role) => per.has(role)).map((role) => per.get(role))[0];
    const numbers = new Set([...per.values()].map((control) => control.n));
    const where =
      per.size === ROLES.length && numbers.size === 1
        ? `**${first.n}**`
        : ROLES.filter((role) => per.has(role))
            .map((role) => `${HEAD[role]} **${per.get(role).n}**`)
            .join(", ");
    const cells = ROLES.map((role) =>
      !per.has(role) ? "—" : per.get(role).disabled ? "grey" : "yes",
    );
    const repeats = (first.count ?? 1) > 1 ? ` (×${first.count} rows)` : "";
    const shown = label === "button" || label === "input" ? "unnamed icon button" : label;
    w(`| ${where} | ${shown}${repeats} · *${first.kind}* | ${cells.join(" | ")} |`);
  }
  w();
  if (note !== null) {
    w(`> ${note}`);
    w();
  }
}

process.stdout.write(out.join("\n") + "\n");
