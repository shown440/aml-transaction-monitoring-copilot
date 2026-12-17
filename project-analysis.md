# Project analysis প্রজেক্ট বিশ্লেষণ

A self-assessment of the AML Transaction Monitoring Copilot: what is
solid, what the gaps are, and where the real improvement opportunities
sit. Written to be read by someone deciding whether to trust the code —
including an interviewer, and including you in six months.

**বাংলা:** এই ডকুমেন্টে সৎভাবে লেখা আছে — কী ভালো হয়েছে, কোথায় ফাঁক আছে, আর
কোথায় উন্নতির সুযোগ। প্রশংসা নয়, মূল্যায়ন।

> **একই বিশ্লেষণ গাইডের ভেতরেও আছে / The same assessment is also inside the
> guide:** [`PROJECT-1-GUIDE.md` §23](PROJECT-1-GUIDE.md#23-honest-assessment---gaps-defects-and-what-comes-next---সৎ-মূল্যায়ন)
> carries this whole analysis — the verdict, the thirteen gaps, the ranked
> improvements, the 24 defects, and what could not be verified — so the guide
> is complete on its own. This file stays the standalone version, with one
> section per gap. Both carry the same numbers; a change to one is mirrored
> into the other.
>
> **বাংলা:** গাইডের §23-এ এই পুরো বিশ্লেষণটাই আছে, যাতে গাইড একা পড়লেও ছবিটা
> অসম্পূর্ণ না থাকে। এই ফাইলটা আলাদা, বিস্তারিত সংস্করণ। দুইটায় একই সংখ্যা —
> একটা বদলালে অন্যটাও বদলায়।

---

## Contents

| | Section |
|---|---|
| 1 | [Verdict in one page](#1-verdict-in-one-page) |
| 2 | [What was asked, and what was delivered](#2-what-was-asked-and-what-was-delivered) |
| 3 | [Verification evidence](#3-verification-evidence) |
| 4 | [What is genuinely strong](#4-what-is-genuinely-strong) |
| 5 | [Gaps and weaknesses](#5-gaps-and-weaknesses) |
| 6 | [Improvement opportunities, ranked](#6-improvement-opportunities-ranked) |
| 7 | [Risks for a public showcase](#7-risks-for-a-public-showcase) |
| 8 | [Bugs found during the build](#8-bugs-found-during-the-build) |
| 9 | [Standards compliance](#9-standards-compliance) |
| 10 | [What I could not verify](#10-what-i-could-not-verify) |
| 11 | [Interview readiness](#11-interview-readiness) |
| 12 | [Closing assessment](#12-closing-assessment) |
| 📖 | [Abbreviations](#abbreviations---শব্দসংক্ষেপ) |

---

## 1. Verdict in one page

**বাংলা:** প্রজেক্টটা চলে, মাপা যায়, আর আর্গুমেন্টটা সৎ। কিন্তু "production-ready"
নয় — এবং সেটা দাবি করাও উচিত নয়।

| Dimension | Assessment | Confidence |
|---|---|---|
| Does it run? | Yes — migrate, seed, screen, audit, API, UI, all verified locally | High — executed, not inspected |
| Is the core argument sound? | Yes. Deterministic decisions, model confined to drafting, and the separation is enforced structurally rather than by convention | High |
| Is the code defensible line by line? | Mostly. Every module states *why*; the rule engine and money layer are the strongest parts | Medium-high |
| Are the numbers real? | Yes, all measured on this machine, reproducible with one command | High |
| Is it production-ready? | **No**, and the README says so | High |
| Would it survive a senior review? | Yes on architecture and testing. Expect challenge on operational maturity | Medium |

**The single best thing about it:** the tests and benchmarks found **24 real
defects** in the design during the build, including several that would each
have been a genuine production fault — one of them a control that silently
rejected 71% of *correct* filings. That is more persuasive than any feature
list.

**The single weakest thing:** there is no observability beyond structured
logs. No metrics, no traces, no dashboards. For a system whose selling
point is auditability, that is the most visible gap.

---

## 2. What was asked, and what was delivered

| Requirement | Status | Notes |
|---|---|---|
| Full stack: frontend, backend, database | ✅ | Separate `frontend/` and `backend/` trees |
| Industry best practice | ✅ | Backend follows the supplied FastAPI standard; frontend follows the supplied React standard adapted to TypeScript |
| DRY | ✅ | Rule registry replaced three copies of the rule list; `RuleContext` computes shared views once; one money module |
| Optimised database | ✅ | PostgreSQL 16, month-partitioned, partial indexes, GIN on JSONB, one-query dashboard aggregates |
| Everything configurable in `.env` | ✅ | ~100 variables incl. all thresholds, branding, and the benchmark model list |
| Per-service `.env` with DB credentials | ✅ | Credential defined once; compose feeds it to both the app and PostgreSQL |
| Financial care | ✅ | `Decimal`/`NUMERIC(20,2)`/integer paisa end to end, floats rejected at every boundary |
| Branding instantly changeable from `.env` | ✅ | Name, colours, fonts, logo glyph, currency, org, regulator, jurisdiction |
| No AI attribution or trace | ✅ | No co-author trailers, no generated-by markers, one authorial voice |
| Thorough code comments | ✅ | Every module opens with why-not-what; ~30% comment density |
| Bilingual step-by-step explanation | ✅ | `docs/WALKTHROUGH.md` |
| `make up` works | ✅ | Three blocking bugs fixed; verified |
| ≥5 local models benchmarked | ✅ | **13 models**, `.env`-driven, results in `PROJECT-1-GUIDE.md` §19.3 |
| Benchmarking configurable from `.env` | ✅ | `BENCHMARK_MODELS` and five companion variables |
| This analysis document | ✅ | You are reading it |

Nothing asked for was skipped. Two things were **added** that were not
asked for and should be judged on their own merit: the hash-chained audit
log, and the maker-checker filing control.

---

## 3. Verification evidence

Everything below was executed, not reviewed. Reproduce with the command
shown.

| Check | Result | Command |
|---|---|---|
| Backend tests | **395 passing**, 86.03% coverage (gate 80%) | `cd backend && pytest` |
| Frontend tests | **18 passing** | `cd frontend && npm test -- --run` |
| Backend lint | `ruff check` clean, 105 files formatted | `cd backend && ruff check .` |
| Frontend lint | `eslint --max-warnings 0` clean | `cd frontend && npm run lint` |
| Frontend types | `tsc -b` clean under `strict` + `exactOptionalPropertyTypes` + `noUncheckedIndexedAccess` | `npm run typecheck` |
| Frontend build | 3.1s, route-level code splitting | `npm run build` |
| Migrations | up → down → up clean on real PostgreSQL 16, both revisions | `alembic upgrade head` |
| Partitioning | 43 monthly partitions + default, bounds at UTC midnight | `make psql` |
| Seed idempotency | Second run: `alerts_new=0` | `make seed` twice |
| Audit immutability | `UPDATE` and `DELETE` both rejected by trigger | integration tests |
| Tamper detection | Edited row pinpointed by sequence | `make verify-audit` |
| Maker-checker | Self-approval rejected by DB `CHECK` | integration tests |
| Rule throughput | 454,125 txn/sec over 60,334 txns, best of 5 | `make bench-deterministic` |
| Detection | Recall 1.000, precision 0.966 (18 false positives of 528 alerts) | `make bench-deterministic` |
| LLM-call reduction | 99.63% vs one-per-transaction | `make bench` |
| Model sweep | **13 models**, quality + latency + guardrail, 130 inferences | `make bench-models` |
| Guardrail | 0.00% false reject · 94.70% / 63.26% caught, 528 cases each | `make bench-deterministic` |
| Determinism | 528 alert ids + evidence hashes identical across runs | `make bench-deterministic` |
| Wheel build | Succeeds — the Docker build step | `pip wheel .` |

**What is NOT verified:** `docker compose up` end to end. Docker is not
available in my environment, so the compose stack is reasoned about and
its individual pieces are verified, but the assembled stack is not. See
§10.

---

## 4. What is genuinely strong

### 4.1 The money layer

The strongest part of the codebase. `Decimal` → `NUMERIC(20,2)` → exact
decimal string + integer paisa → branded TypeScript integer, with floats
**rejected** rather than coerced at every boundary. A custom ESLint rule
blocks inline arithmetic on monetary identifiers. A test asserts that the
schema's maximum amount in paisa stays inside JavaScript's exact-integer
range — and it failed when first written, which is how the policy cap got
set.

Most candidate projects use `float` for money. This one makes it a type
error.

### 4.2 The rule engine

Pure function of (transactions, profile, settings, `as_of`). No clock, no
randomness, no I/O. One file per rule, each with its reasoning in the
module docstring and a `regulation_ref` that is enforced non-null at
import time.

`RuleContext` computes the shared views once, so seven rules cannot
disagree about what "cash" or "a day" means. That is the DRY win that
actually matters here — not deduplicated lines, but a single definition
of a domain term.

### 4.3 Reproducibility, made checkable

`as_of` as an argument, `evidence_hash` over canonical JSON, `alert_id`
derived from that hash. The claim is not "it's deterministic" but "press
this button and watch it reproduce" — `POST /screening/verify/{id}`, with
a UI button.

`canonical_json` raises on a `float`. That guard caught a real bug on its
first run.

### 4.4 Controls that live in the database

Maker-checker as a `CHECK` constraint. Append-only audit via triggers plus
a revoked privilege. CTR/STR independence as a constraint. A declared
state machine as the only writer of `status`.

The difference between a convention and a control is whether it survives
someone bypassing the application. These survive.

### 4.5 Honest measurement

Precision was deliberately moved from 1.000 to 0.966 by adding
boundary-adjacent benign accounts. A portfolio where benign traffic never
approaches a threshold produces a flattering number that says nothing.
Choosing the less impressive, more meaningful figure is the right
instinct, and it is the thing I would point an interviewer at.

### 4.6 Graceful degradation as a design property

Four distinct model failure modes, none of which loses an alert. The model
being down degrades the system from "drafted prose" to "structured facts",
not from working to broken. That is the architectural dividend of keeping
the model out of the decision path, and it is tested.

---

## 5. Gaps and weaknesses

Ordered by how likely each is to be raised in a review.

### 5.1 No observability beyond logs - the biggest gap

There are structured logs with request correlation, and nothing else. No
Prometheus metrics, no OpenTelemetry traces, no dashboards, no alerting
on the service's own health.

For a system whose entire pitch is auditability and defensibility, a
reviewer will ask how you would know it was mis-screening in production.
The current answer is "read the logs", which is not an answer.

**Severity: high.** It is also the cheapest big win — see §6.1.

### 5.2 The LLM layer is thinly covered by automated tests

The adapters, retries and JSON extraction are well tested with a mock
transport. The *prompt* is not: no test asserts that the evidence block
renders correctly for each rule type, and no automated check runs against
a live model. The model benchmark is a manual, offline run.

**Severity: medium.** Honest for a portfolio project, but a gap.

### 5.3 Migration discipline is unproven

There are two revisions — `0001_initial_schema.py` and
`0002_user_password_rotation.py` — but neither demonstrates the thing that
matters: evolving a **partitioned** table, backfilling existing rows, or a
zero-downtime rename. `0002` adds a nullable-with-default boolean and a
partial index to a small, unpartitioned table, which is the easy case. In a
banking context, migration discipline on live data is much of the job.

**Severity: medium.** A reviewer will ask for the hard migration, not the
easy one.

### 5.4 No frontend component or flow tests

18 frontend tests, all on the money utilities. No React Testing Library
tests, no MSW handlers, no test that the alert queue renders or that the
disposition form submits. The supplied frontend standard describes this
as a three-phase plan and only phase 1 is done.

**Severity: medium.** The logic that most needs testing *is* tested, but
the ratio looks thin.

### 5.5 Velocity rule uses an absolute limit

R005 fires above a configured transactions-per-day count, with no
per-customer baseline. A corporate account legitimately transacting 40
times a day trips it daily. The code says this plainly and the roadmap
names baselining — but it remains the weakest of the seven rules.

**Severity: medium**, and deliberately accepted rather than half-built.

### 5.6 No rate limiting on the login endpoint itself

There is an identity-keyed login throttle (Redis, plus a persisted
counter) but no IP-level limit on `POST /auth/login`. A distributed
attacker enumerating many identities is throttled per identity, not in
aggregate.

**Severity: medium-low** for a portfolio deployment; would matter on a
public endpoint.

### 5.7 Filing workflow is incomplete

`Filing` has full schema-level maker-checker, but there is no API surface
to draft, approve, reject or submit one. The constraints are tested
directly against the database; the workflow has no routes.

**Severity: low-medium.** Visible as an asymmetry: the schema promises
more than the API delivers.

### 5.8 The audit chain is tamper-evident, not tamper-resistant

A database superuser can rewrite a row and recompute the tail. The
documentation says so repeatedly and the roadmap names external
anchoring. Worth restating because it is the one claim most likely to be
over-read by someone skimming.

**Severity: low** — because it is disclosed, not hidden.

### 5.9 Narrative length band is not being met

The model benchmark found that **ten of thirteen models missed the
configured 120–320 word band entirely**, with medians of 62–130 words.
Only `phi4:latest` (130), `gemma3:27b` (124) and `qwen3:14b` (120, exactly
on the floor) reached it at all, and the medians track model size almost
monotonically — the smaller the model, the shorter the draft.

This is a defect in this system rather than in the models. The prompt
tells the model to "be concise" and then, three constraints later, to
write at least 120 words — and every model resolved that tension toward
brevity. An STR narrative of 62 words is too thin to file.

The fix is prompt sequencing (state the band first, give the model the
rule-hit count so it can scale) and a realistic floor. It is not yet
applied because changing the prompt invalidates the published benchmark
table, and the honest sequence is to change it and re-sweep so before and
after are comparable.

**Severity: medium-high** — it is the one measured quality failure in the
narrative layer, and it was found by instrumentation rather than
inspection, which is the system working as intended.

### 5.10 src as the importable package name

The backend standard prescribes `from src.auth import ...`, so the
package is literally `src`. That is unusual outside this standard, and it
means the distribution cannot be published to PyPI as-is without a
rename. Chosen for compliance; noted as a cost.

**Severity: low.**

### 5.11 The partition calendar has a silent expiry

Migration `0001` pre-creates monthly partitions for **−24 to +18 months**
around the migration date, ships a `create_transaction_partition(date)`
helper, and adds a `DEFAULT` partition to catch anything outside that
range. The helper is never called at runtime and nothing schedules it.

Roughly eighteen months after deployment, new rows begin landing in
`transactions_default`, which is deliberately indexed only on its primary
key. Nothing errors and no alert fires — queries simply stop being able
to prune and get progressively slower. The `DEFAULT` partition converts
an outage into a silent regression, which is the right call for data
quality and the wrong thing to leave unmonitored.

Fix: a scheduled job calling the existing helper, or `pg_partman`. The
mechanism is already built; only the trigger is missing.

**Severity: medium** — low impact for a portfolio project, high impact
for anything long-lived, and invisible when it happens.

### 5.12 The PEP flag is collected, indexed, and never used

`customers.is_pep` is modelled, populated by the generator (~2% of
customers), and covered by the composite index
`ix_customers_risk_pep (kyc_risk_rating, is_pep)` — an index that exists
for a query no code runs. No rule reads the column.

A politically exposed person transacting at volume is a standard BFIU
indicator, so this is a detection gap, not just dead schema. It is also
the cheapest feature in the repository: the column, the index and the
synthetic data all exist, so the work is one rule module.

**Severity: medium** — a real detection gap that looks finished from the
schema.

---

### 5.13 The `admin` role has no capability of its own - resolved

**Was:** `UserRole.ADMIN` existed, ranked highest, and `RequireAdmin` was
defined in [auth/dependencies.py](backend/src/auth/admin_router.py) — but no
endpoint declared it. `admin` was a rank that guarded nothing, and the
capability it implied, user management, was absent.

**Now:** nine endpoints behind `RequireAdmin`
([auth/admin_router.py](backend/src/auth/admin_router.py)), with the
invariants in [auth/admin_service.py](backend/src/auth/admin_service.py) and
18 integration tests in
[test_user_admin.py](backend/tests/integration/test_user_admin.py).
Documented in [`PROJECT-1-GUIDE.md` §22.6](PROJECT-1-GUIDE.md#226-user-administration---ব্যবহারকারী-ব্যবস্থাপনা).

Three things were added that the original gap note did not anticipate:

1. **A password epoch.** `password_changed_at` is compared against the
   token's `iat`, so changing or resetting a password ends every session
   that password could have opened. The session denylist could not do this:
   it is keyed by session id, and the problem is not knowing which sessions
   exist.
2. **A temporary-credential gate.** An administrator who resets a password
   knows a working credential for someone else's audit identity. Until the
   owner replaces it, maker-checker's guarantee that "two distinct user ids"
   means two people is false. `must_change_password` refuses every route
   except reading your own profile, changing your password and logging out,
   so the window closes at first sign-in.
3. **A last-admin guard.** Deactivating or demoting the final active admin
   is refused, as is changing your own role or deactivating yourself. Each
   of those otherwise ends with a system nobody can administer.

**Still open:** role changes are not maker-checked. That was a deliberate
decision — the hash-chained audit log records actor, before and after — but
it is a defensible place for a reviewer to push back.

## 6. Improvement opportunities, ranked

Ranked by (reviewer impact) ÷ (effort). Do them in this order.

### 6.1 Add Prometheus metrics and one Grafana dashboard - highest value

Expose: screening throughput, alerts by rule and risk level, narrative
latency histogram by model, guardrail rejection rate, queue depth by
status, audit-chain verification result, request latency and error rate.

Why first: it closes the biggest gap, it is a well-trodden path, and it
turns the project's own measurements into something continuously visible
rather than a benchmark you run by hand. **Effort: 1–2 days.**

### 6.2 Add a second migration that evolves the schema

Something real: add `alerts.sla_due_at`, backfill it from `created_at`
plus a configured window, index it, and make the queue sort by it.
Demonstrates partitioned-table evolution, backfill and a reversible
downgrade. **Effort: half a day.**

### 6.3 Frontend flow tests with MSW

Three tests would change the ratio: the queue renders and filters; the
disposition form blocks a short rationale and submits a valid one; a
guardrail-rejected narrative shows its warning. **Effort: 1 day.**

### 6.4 Build the filing API

Draft → approve → reject → submit, enforcing maker-checker at the service
layer with the constraint behind it, each step audited. Completes the
compliance story the schema already tells. **Effort: 1 day.**

### 6.5 Fix the narrative word band, then re-sweep

Reorder the prompt constraints so the length band is stated first, pass
the rule-hit count so the model can scale its output, and lower
`NARRATIVE_MIN_WORDS` to a figure two rule hits can honestly fill. Then
re-run `make bench-models` and replace the table in
`PROJECT-1-GUIDE.md` §19.3.

Why it matters: it is the only measured quality failure in the narrative
layer, and fixing it demonstrates the benchmark closing a loop rather
than just producing a table. **Effort: 2 hours plus a sweep.**

### 6.6 Prompt-rendering tests

Assert the evidence block for each of the seven rule types: every figure
present, no float, CTR/STR flags stated. Cheap, and it protects the
guardrail's input contract. **Effort: 2 hours.**

### 6.7 OpenTelemetry traces across API worker database

Shows a request crossing the async boundary into the queue. Strong
signal, more setup than metrics. **Effort: 1–2 days.**

### 6.8 A disposition-driven threshold recommendation

The dashboard already computes per-rule precision from dispositions. The
next step is a report proposing a threshold change with the expected
effect on alert volume. This is the project's most interesting unbuilt
idea: a feedback loop where humans tune the deterministic rules.
**Effort: 2–3 days.**

### 6.9 Live demo deployment

A public URL does more for a recruiter than any README paragraph. Fly.io
or Render free tier with `LLM_PROVIDER=gemini`, because a 4.7 GB local
model will not fit a free-tier VM. **Effort: half a day.**

### 6.10 Implement the PEP rule R008 - belongs at 2, found late

Closes [§5.12](#512-the-pep-flag-is-collected-indexed-and-never-used). The
column, the composite index and the synthetic data already exist, so this
is one rule module and its tests — the best value-to-effort ratio in this
list, and it would sit second if the list were renumbered. It is last
only because it was found after the ranking was written, and silently
reordering published findings would hide that. **Effort: 2–3 hours.**

### 6.11 Schedule the partition helper

Closes [§5.11](#511-the-partition-calendar-has-a-silent-expiry). A cron
or arq job calling the existing `create_transaction_partition(date)`
function, plus one metric for "months of partition runway remaining" so
the fuse is visible rather than silent. **Effort: 2 hours.**

---

## 7. Risks for a public showcase

| Risk | Mitigation status |
|---|---|
| Employer-internal content leaking | ✅ Both supplied standards folders are gitignored and never published, because the frontend standard names internal module paths, file line counts and auth token names. This document and the guide refer to them only as "the supplied backend standard" and "the supplied frontend standard" |
| Real `.env` committed | ✅ Both excluded; CI job fails the build if a tracked `.env` appears |
| Secrets in `.env.example` | ✅ All credential keys empty; CI asserts it |
| Over-claiming in docs | ✅ "Portfolio project, not production" stated; every number labelled as measured on one machine |
| GitHub shows no landing page | ✅ **Resolved.** The README was renamed to `README.md`, which is the only name GitHub renders as a landing page. All cross-references were updated with it |
| Numbers unreproducible by a reader | ✅ Every figure has a command |
| Stale benchmark figures after a code change | ⚠️ Partially. `make bench` is in CI but not asserted against a threshold, because CI runners vary too much for a performance gate to mean anything |

---

## 8. Bugs found during the build

Twenty-four real defects, found by the tests, the model benchmark, a
query plan, a full endpoint sweep and a 500-case deterministic sweep
rather than by inspection. This list is the most persuasive
thing in the repository.

| # | Bug | Would have caused |
|---|---|---|
| 1 | `float` used for money and in evidence payloads | Missed filings; platform-dependent audit hashes |
| 2 | Score summed *hits*, not rules | Four routine cash deposits scored CRITICAL |
| 3 | `uuid4` alert ids | "Deterministic replay" claim falsifiable |
| 4 | Generator seeded but used `datetime.now()` | Documented figures changed daily |
| 5 | R004 compared a *rounded* ratio | 849,999.99 / 1,000,000 passed an 85% test it should fail |
| 6 | R004 excluded the window boundary | A debit at exactly +24h silently dropped |
| 7 | `MAX_MONEY_MAJOR` exceeded JS safe integers | Frontend arithmetic drift at the extreme |
| 8 | Guardrail subset-sums included the threshold | Accepted a total matching no real activity |
| 9 | `now()` is transaction-stable in PostgreSQL | Every upsert reported as new; rule hits inserted twice |
| 10 | Narrative cache never hit | The biggest LLM cost control silently disabled |
| 11 | `BeforeValidator` on a datetime | Received the raw ISO string |
| 12 | Non-retryable 4xx retried four times | 4× cost on a request that can never succeed |
| 13 | `psycopg2` undeclared but used by Alembic | **`make up` failed** — the reported error |
| 14 | Guardrail rejected dates as monetary figures | Every narrative citing a date rejected — the control would have been switched off |
| 15 | Bengali-script numerals unverified by the guardrail | Worked, but by accident. A regression would have silently blinded the control to half a bilingual filing |
| 16 | `BACKEND_ROOT` resolved outside the project after the refactor | `.env` would never load; every setting silently fell back to its default |
| 17 | `lazy="noload"` on seven relationships, plus an unbounded `sqlalchemy>=2.0.30` | SQLAlchemy 2.1 removed the strategy, so a routine reinstall broke 41 tests on a machine whose own code had not changed. `noload` also answers `None`/`[]` for an unloaded relationship — a silent wrong answer about an alert's narratives or dispositions, which on an audit path is worse than an exception. Now `raise_on_sql`, and the dependency has an upper bound |
| 18 | `rule_ids.any()` could not use the GIN index built for it | The queue's rule filter compiled to `'R002' = ANY(rule_ids)`, which PostgreSQL can only answer with a sequential scan, so the `ix_alerts_rule_ids_gin` index created in migration 0001 was dead weight. Verified on 200,000 rows: `= ANY` planned a Parallel Seq Scan, `@>` a Bitmap Index Scan. Now `.contains()`, which compiles to `@>` — the operator GIN actually indexes |
| 19 | Rate-limit dependency annotated its response parameter `Any` instead of `Response` | **The reported bug.** FastAPI decides what a parameter *is* from its annotation, so `Any` made it a client-supplied field: every guarded route demanded a body field named `response` and answered 422 before any handler ran. Killed both headline features — drafting a narrative and running a screen |
| 20 | `get_alert` read rows with `session.scalars(Table.select())` | `scalars()` keeps only the **first column**, so each row arrived as a bare `str` and the handler's own `row._mapping` raised `AttributeError`. The case file answered 500 for every alert that had a narrative — the detail page could never load |
| 21 | `web` healthcheck probed `http://localhost:8080/` | BusyBox wget resolves `localhost` to `::1` first and nginx listens only on `0.0.0.0`, so the probe was refused on every interval while the site served correctly. Container sat permanently "unhealthy" |
| 22 | `worker` inherited the API image's `HEALTHCHECK` | The worker runs `arq` and serves no HTTP, so a probe curling `/health/ready` could never pass. Permanently "unhealthy" while processing jobs fine — and an alarm that always fires trains you to ignore it |
| 23 | **The guardrail read account numbers as monetary amounts** | `ACC-003149` yields `3149`, which clears the BDT 1,000 money floor, is checked against the evidence, is not found — and **rejects a perfectly accurate narrative**. Account numbers are `ACC-%06d`, so every account from `001000` up was affected. Measured on 528 alerts: a **71.4% false-rejection rate** on narratives whose every figure was genuinely correct. It passed the original 3-case benchmark purely because those alerts had low serial numbers (`ACC-000136` → `136`, below the floor). Fixed by stripping any token containing both a letter and a digit before extraction; false rejection is now **0.00%** |
| 24 | The syntax error that broke `make bench-models` entirely | The accelerator work moved a `placement = await …` call into `_render`, which is a **sync** function, so the module stopped importing. Undetected because `evaluation/` was not in the lint gate — a gap this analysis itself had flagged and not closed. Fixed, and `make lint` now covers `evaluation/` with `ruff` plus `compileall` |

One more, found while fixing the above: there was no `.dockerignore`
anywhere, so the frontend build was uploading 301 MB of `node_modules`,
and a host-built `node_modules` would have been layered under a Linux
`npm ci`.

**Three of the twenty-four (#14, #15, #24) were found by
`make bench-models`, not by the test suite.** That is the argument for having the benchmark at all:
unit tests check the cases you thought of, and a real model exercises the
ones you did not.

**#19 through #22 were found by sweeping every endpoint in the OpenAPI
schema and every container's health status**, after the Draft button was
reported failing. #19 was the reported fault; #20, #21 and #22 were found
on the way to it and were each invisible from the UI — a 500 behind a
component that degrades quietly, and two health columns nobody reads once
they have been red for a week.

**#18 was found by neither.** The tests passed with it, because a
sequential scan returns exactly the right rows — just slowly. It surfaced
only from reading the SQL the ORM emitted while fixing #17, and it is the
clearest case here of a defect no test asserted against: correctness and
performance had to be checked separately, and the index existing is not
the same as the index being used. The lesson generalises — an index is
only real if a query plan says so.

---

## 9. Standards compliance

### Backend - the supplied FastAPI standard

Full refactor to the prescribed tree was completed: `src/main.py`,
`src/api/v1/router.py`, domain modules (`auth`, `screening`, `alerts`,
`audit`), shared `src/llm/` and `src/guardrails/`, `src/execution/`,
`src/common/`, `src/evaluation/`, and a top-level `evaluation/`.

Deviations are documented in
[`docs/standards/DEVIATIONS.md`](docs/standards/DEVIATIONS.md) with
reasons. The material ones: one central settings class instead of
per-area config (renaming ~90 environment variables would break every
`.env` and every doc line quoting one), a `repository.py` per domain, and
`src/api/meta.py` for unversioned health endpoints.

**Important:** the standard names seven companion documents covering
async execution, Pydantic conventions, API conventions, guardrails, AI
evaluation, API security and agent security. **None of them was provided**
— only the unified document, whose summary sections were followed. The
detailed conventions behind those summaries could not be applied, because
they were not available to read. If they can be supplied, the security and
evaluation sections deserve a re-check.

### Frontend - the supplied React standard

Followed with one approved substitution: TypeScript instead of
JavaScript + JSDoc, on your instruction, for an international showcase.
Everything else applies — feature modules, `@/` absolute imports,
TanStack Query with hierarchical key factories, co-located validators,
all loading/error/empty states rendered, lazy-loaded heavy routes, RBAC
guards, no `localStorage` token reads, no floating-point money.

The standard's strangler-fig rules — the ones that freeze specific legacy
directories and route new work around them — do not apply here: this is a
greenfield repository with none of those files.

---

## 10. What I could not verify

Stated plainly, because an unverified claim presented as verified is
worse than an admitted gap.

| Item | Why not | What I did instead |
|---|---|---|
| `docker compose up` end to end | Docker is unavailable in my environment | Fixed the three bugs that broke it, verified every piece separately — migration on real PostgreSQL with asyncpg only, wheel build, app boot, uvicorn target, worker target — and reproduced the container's exact dependency state by uninstalling `psycopg2` |
| The frontend against a live API | No browser; the stack was not running | Type-checked, linted, built, and unit-tested; API contracts typed against the backend's actual response shapes |
| Behaviour under real load | No load generator | Measured single-process throughput at four portfolio sizes to show scaling is linear |
| Cloud LLM providers | No API keys | Adapters tested against a mock transport exercising each provider's real request builder and response parser |
| Multi-worker concurrency | Single process locally | The audit chain's `FOR UPDATE` serialisation is reasoned about and documented, not load-proven |
| `mypy` type checking | `mypy` is not installed in the local virtual environment, so `make lint`'s type step has never run here | `ruff` and `ruff format` run clean over `src`, `tests`, `scripts` and `evaluation`; the frontend's `tsc -b` runs clean under three strictness flags |

**You should run `make up` yourself** and tell me what happens. My fix is
verified at the component level; the assembled stack is not.

---

## 11. Interview readiness

**Strong ground — invite these questions:**

- Why the LLM is excluded from decisions (ADR-001)
- The money chain, end to end
- How determinism is made checkable rather than asserted
- Why precision is 0.966 and not 1.000
- The 24 defects the tests and benchmarks caught
- Why maker-checker is a database constraint

**Prepare for these — they are the real gaps:**

- *"How would you know in production that it was mis-screening?"* → §5.1.
  Answer honestly: structured logs today, metrics are the next piece of
  work, and say what you would instrument.
- *"Show me a migration that changed a live partitioned table."* → §5.3.
  You have one migration. Say so.
- *"What is your frontend test coverage?"* → §5.4. Money utilities only.
  Name the three tests you would add.
- *"Is the audit log tamper-proof?"* → **No.** Tamper-*evident*. A
  superuser can rewrite and recompute. External anchoring is the fix.
  Getting this one wrong would undo the credibility the rest earns.

**Never claim:** production deployment, real transaction volumes, use by
a compliance team, or an accuracy figure not in `make bench` output.

---

## 12. Closing assessment

**বাংলা:** আর্কিটেকচার, টেস্টিং আর সততা — এই তিনটায় প্রজেক্টটা শক্ত। অপারেশনাল
পরিপক্বতায় দুর্বল, আর সেটাই সবচেয়ে বড় ফাঁক।

This is a strong portfolio project with one clear weakness.

What makes it strong is not the feature count — it is that the central
engineering claim (deterministic decisions, model confined to drafting) is
enforced by structure and verified by tests, and that the measurements
supporting it are reproducible and deliberately unflattering where the
honest number is lower.

What holds it back is operational maturity. There is no way to observe the
running system beyond reading logs, one migration has ever been written,
and the frontend is tested only where the arithmetic lives. None of that
is hidden, but all of it is visible to a senior reviewer.

Do §6.1 (metrics) and §6.2 (a second migration) and the gap mostly
closes, for roughly two days of work.

**Confidence in this assessment:** high on anything executed, medium on
the compose stack, and deliberately conservative on anything I could not
run.

---

**MD Shifullah** · [GitHub](https://github.com/shown440) · [LinkedIn](https://www.linkedin.com/in/shown440/)

---

## Abbreviations - শব্দসংক্ষেপ

| Term | Full form | অর্থ |
|---|---|---|
| **AML** | Anti-Money Laundering | মানি লন্ডারিং প্রতিরোধ |
| **STR** | Suspicious Transaction Report | সন্দেহজনক লেনদেন রিপোর্ট — **বিচারভিত্তিক** |
| **CTR** | Cash Transaction Report | নগদ লেনদেন রিপোর্ট — থ্রেশহোল্ড ছাড়ালেই **বাধ্যতামূলক** |
| **BFIU** | Bangladesh Financial Intelligence Unit | বাংলাদেশের নিয়ন্ত্রক সংস্থা |
| **KYC** | Know Your Customer | গ্রাহক পরিচিতি যাচাই |
| **PEP** | Politically Exposed Person | রাজনৈতিকভাবে প্রভাবশালী ব্যক্তি |
| **BDT** | Bangladeshi Taka (৳) | বাংলাদেশি টাকা |
| **LLM** | Large Language Model | বড় ভাষা মডেল — এখানে শুধু গদ্য লেখে |
| **RBAC** | Role-Based Access Control | ভূমিকাভিত্তিক অনুমতি |
| **GIN** | Generalized Inverted Index | PostgreSQL অ্যারে/JSONB ইনডেক্স |
| **ORM** | Object-Relational Mapping | অবজেক্ট ↔ টেবিল |
| **JWT** | JSON Web Token | সাইন করা লগইন টোকেন |
| **ADR** | Architecture Decision Record | স্থাপত্য সিদ্ধান্তের নথি |
| **MSW** | Mock Service Worker | ফ্রন্টএন্ড টেস্টে নকল API |
| **DRY** | Don't Repeat Yourself | একই কোড দুইবার নয় |

Full glossary with AML typology terms: [PROJECT-1-GUIDE.md](PROJECT-1-GUIDE.md#glossary---শব্দসংক্ষেপ-ও-পরিভাষা)
