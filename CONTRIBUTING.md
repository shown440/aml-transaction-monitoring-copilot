# Contributing

This is a compliance system. A defect here does not render a page wrong —
it either lets laundering through or files a report that cannot be
defended to a regulator. The conventions below exist for that reason, and
most of them are enforced by CI rather than by review.

Read [`README.md`](README.md) for what the system does and
[`ENGINEERING-GUIDE.md`](ENGINEERING-GUIDE.md) for why it is built this
way. This document is narrower: how to set the project up, what a change
must not break, and what has to be true before a pull request is opened.

---

## Contents

| | Section | What it answers |
|---|---|---|
| 1 | [The one rule above all others](#1-the-one-rule-above-all-others) | What this system will not do, whatever the feature request says |
| 2 | [Setting up](#2-setting-up) | From a fresh clone to a running stack |
| 3 | [Everyday commands](#3-everyday-commands) | The `make` targets you will actually use |
| 4 | [Invariants a change must not break](#4-invariants-a-change-must-not-break) | Nine properties the whole design rests on |
| 5 | [Where new code goes](#5-where-new-code-goes) | Backend modules, frontend features, and what belongs in neither |
| 6 | [Backend conventions](#6-backend-conventions) | Typing, formatting, imports, docstrings, settings |
| 7 | [Frontend conventions](#7-frontend-conventions) | Strict TypeScript, query hooks, money, Ant Design |
| 8 | [Changing the database](#8-changing-the-database) | Migrations, downgrades, and live-table DDL |
| 9 | [Adding or changing a rule](#9-adding-or-changing-a-rule) | The registry, the parameters, the evidence |
| 10 | [Tests](#10-tests) | What goes where, and the gates both suites must clear |
| 11 | [Observability changes](#11-observability-changes) | Metric naming, dashboard panels, alert rules |
| 12 | [Documentation you must update](#12-documentation-you-must-update) | Which document, in which language |
| 13 | [Branches, commits and pull requests](#13-branches-commits-and-pull-requests) | The branch model and the commit message standard |
| 14 | [Security and secret hygiene](#14-security-and-secret-hygiene) | What never enters the repository |
| 15 | [Pull request checklist](#15-pull-request-checklist) | The list to run down before opening one |

---

## 1. The one rule above all others

**Rules decide. The model only writes.**

No change may let a language model affect a score, a risk band, a rule
outcome, a status transition or a filing decision. The model receives
evidence from a decision that has already been made and drafts prose
describing it. Its output passes a numeric guardrail before any human
sees it, and the narrative is never an input to anything.

A feature that needs the model to judge something is not a feature this
repository accepts. §4.2 and §10.5 of the engineering guide explain the
reasoning and list what must not be built.

---

## 2. Setting up

Two paths. Docker is the supported one; bare metal is for running the
suites quickly.

### Docker (everything)

```bash
make env            # copies every .env.example to .env, never overwrites
make secret         # prints a JWT_SECRET_KEY — paste it into backend/.env
make up             # postgres, redis, api, worker, web, prometheus, grafana, mailhog
make migrate        # apply all Alembic migrations
make seed           # synthetic portfolio + demo users, then screen it
```

`make up` prints every URL it started. `make down` stops the stack and
keeps the database; `make reset` destroys the volumes.

Two more keys are needed once you touch the features that use them:
`make notify-key` for notification credential encryption, and
`make audit-checkpoint-key` for the Ed25519 key that signs audit
checkpoints. Neither is required to run the stack.

### Bare metal (for the test suites)

```bash
make install        # backend venv with [local,dev], then npm ci
cd backend  && pytest tests/unit     # no PostgreSQL, no Redis, no model
cd frontend && npm run test -- --run
```

The backend unit suite needs nothing but a Python interpreter. That is
not a convenience — it is the architectural claim executed: the decision
path is a pure function, so it can be verified without any service. If a
change makes `pytest tests/unit` require a database, the change has put
I/O inside the decision path and needs rethinking.

### What you need installed

| | Version | Why pinned |
|---|---|---|
| Python | 3.11 or 3.12 | CI runs the unit suite on both |
| Node | ≥ 20 | `engines` in `frontend/package.json` |
| Docker | with Compose v2 | `docker compose`, not `docker-compose` |
| PostgreSQL | 16 | Partitioning and `CREATE INDEX CONCURRENTLY` behaviour are assumed |

---

## 3. Everyday commands

Run `make help` for the full list. These are the ones that matter day to
day:

| Command | What it does |
|---|---|
| `make lint` | ruff, ruff format check, mypy, eslint, tsc — both services |
| `make fmt` | Auto-format and auto-fix both services |
| `make test` | Every suite, backend then frontend |
| `make ci` | `lint` + `test` — everything CI runs |
| `make revision m="…"` | Autogenerate a migration |
| `make psql` | psql shell on the running database |
| `make logs` | Tail api and worker |
| `make metrics` | The raw exposition the scraper sees |
| `make verify-audit` | Re-walk the audit chain and re-check its signed checkpoints |
| `make bench` | Throughput, precision/recall, LLM-call reduction |
| `make bench-deterministic` | 500+ case benchmark of the engine and guardrail, no model needed |

Run `make ci` before opening a pull request. It is the same set of gates,
and it fails faster locally than in a runner.

---

## 4. Invariants a change must not break

These hold across the whole codebase. Each one is load-bearing, and most
have a test that fails loudly when it is violated.

| | Invariant | What breaking it looks like |
|---|---|---|
| 1 | **Money is never a float.** `Decimal` in Python, `NUMERIC(20,2)` in PostgreSQL, an exact decimal string or integer paisa on the wire, a branded `Paisa` type in TypeScript. | A JSON number for an amount; `float()` anywhere near a total; a rounded threshold comparison |
| 2 | **`as_of` is an argument, never the clock.** Every decision path takes the time it is reasoning about. | `datetime.now()` inside a rule, a scorer or a repository query |
| 3 | **Re-running a window cannot create duplicates.** An alert id derives from its evidence hash; ingest uses `ON CONFLICT`. | A new alert row from a second identical run — CI runs the seeder twice and asserts zero new alerts |
| 4 | **The audit log is append-only, enforced by database triggers**, and its head hash is signed with a key the database never holds. | An `UPDATE` or `DELETE` against `audit_log`; a code path that "fixes" an audit row |
| 5 | **Authority rules live in the database as CHECK constraints**, not in service code: an approver is never the drafter, there is no half-approved row, nothing reaches a regulator unapproved. | A maker-checker check implemented only in Python |
| 6 | **Rules are pure functions over a frozen snapshot.** Profile, watchlist, network and baseline are built once per run and passed in via `RuleContext`. | A rule issuing a query, reading settings directly, or seeing "the current list" rather than the version the run pinned |
| 7 | **No outbound calls to any sanctions source.** Watchlists are uploaded, versioned and content-hashed in the console. | An HTTP client pointed at OFAC, UN or EU lists |
| 8 | **Everything configurable is configuration.** Thresholds are administrable rows or `.env` values, never literals in code. | A new magic number in a rule or a service |
| 9 | **Canonical serialisation is canonical.** `canonical_json` sorts keys, uses compact separators, keeps non-ASCII, and refuses floats. Fingerprints and hashes depend on it. | Passing a float into a hashed payload; a second JSON dumper with different settings |

---

## 5. Where new code goes

### Backend

One application, one `src/` package, one `FastAPI()` entry point
(`src/main.py`), one central router (`src/api/v1/router.py`) — no domain
router mounts itself. The arq worker
(`src/execution/background_worker.py`) is not a second entry point: it
calls the same service functions.

A domain module holds the same shapes, in this order of responsibility:

```
src/<domain>/
  constants.py      vocabulary and enums
  models.py         SQLAlchemy models
  schemas.py        Pydantic request/response models
  repository.py     every query for this domain, and nothing else
  service.py        the business logic, pure where it can be
  router.py         HTTP only: parse, delegate, serialise
  dependencies.py   FastAPI dependencies for this domain
```

Shared layers exist once and are consumed by domains: `src/common/`
(money, clock, hashing, logging, cache, schema base — no business logic),
`src/llm/`, `src/guardrails/`, `src/observability/`. Naming in those
layers is provider-neutral: `llm/client.py`, not `ollama_client.py`.

Before adding a file, check whether an existing one is the right home.
Where the layout departs from the supplied backend standard, the
departure is recorded in
[`docs/standards/DEVIATIONS.md`](docs/standards/DEVIATIONS.md) with its
reason — add a row there rather than deviating silently.

### Frontend

One directory per feature under `src/features/<feature>/`:

```
src/features/<feature>/
  <Thing>Page.tsx        route component
  <Thing>Page.test.tsx   its test, beside it
  api/<feature>.queries.ts   every API call for this feature
  components/            feature-local components, each with its test
  lib/                   pure logic worth testing on its own
```

Anything used by two features moves to `src/shared/` — `api/client.ts`,
`components/`, `config/`, `hooks/`, `types/domain.ts`, `utils/`. A
component never calls `fetch`: it receives data and mutation handles from
a hook in `api/`.

---

## 6. Backend conventions

- **Formatting and linting**: `ruff format` and `ruff check` over `src
  tests scripts`, line length 100, target `py311`. The selected rule set
  includes `S` (bandit), `DTZ` (timezone-aware datetimes — critical for
  audit trails), `ASYNC`, `PTH` and `TID`. Both are hard CI gates.
- **Per-file ignores carry a reason.** `pyproject.toml` explains every
  entry in `[tool.ruff.lint.per-file-ignores]`. A new ignore without a
  comment saying why the rule is wrong *there* will be questioned.
- **Typing**: `mypy --strict` with `warn_unreachable`. It is advisory in
  CI while annotations are completed — deliberately visible rather than
  removed — so do not add new untyped code on the strength of that.
- **Imports**: absolute, explicit (`from src.auth import ...`). Relative
  imports to a parent are banned (`ban-relative-imports = "parents"`).
- **Timezones**: every datetime is timezone-aware. `DTZ` enforces it.
- **Module docstrings explain the decision, not the mechanics.** Read the
  docstring of `src/screening/rules/r005_velocity_spike.py` for the
  standard: what the rule exists for, why it has two limits, what it
  deliberately does not do. A reader six months from now needs the
  reasoning, not a restatement of the code.
- **Settings**: one central `Settings` class in `src/config.py`. A new
  tunable gets a typed field there, a line in `backend/.env.example`, and
  a documented bound — not a module-level constant.

---

## 7. Frontend conventions

- **TypeScript is strict**, including `exactOptionalPropertyTypes` and
  `noUncheckedIndexedAccess`. Under the first, an optional property does
  not implicitly accept `undefined`, so filter objects spell `| undefined`
  explicitly. `npm run typecheck` runs `tsc -b --force`, and the image
  build applies the stricter project-reference settings — a type error
  has passed the local check and failed the build before.
- **Imports use the `@/` alias**, kept in step between
  `tsconfig.app.json` and `vite.config.ts`. A relative path four levels
  deep stops being readable and breaks silently when the file moves.
- **Every API call lives in the feature's `api/*.queries.ts`**, behind a
  hierarchical query-key factory, so cache invalidation is reviewable in
  one place.
- **Server responses are parsed with Zod** at the boundary; components
  receive typed data, never raw JSON.
- **Money is the branded `Paisa` type** from `shared/utils/money.ts`.
  Amounts arrive as exact decimal strings and integer paisa. Never
  `Number()` an amount.
- **Ant Design is pinned at 5.21.6.** Use the API that version has —
  `destroyOnClose`, not `destroyOnHidden`. Check the installed version
  before copying a prop from current documentation.
- **A role-gated control inside a screen passes `fallback={null}`.**
  `RoleGuard` without a `fallback` renders the full-page "Not permitted"
  panel, which is right for a route and wrong for a button: four inline
  guards once put three of those panels across the audit card and a
  fourth over a table every role may read. Reserve the bare form for
  route guards in `routes.tsx`.
- **An interactive control carries an accessible name.** A switch in a
  table cell has no label element to borrow one from, so it needs an
  `aria-label` that names its row — `Disable rule R007`, not "switch".
  The screenshot capture reports an unnamed control as the literal word
  *button*, which is the cheapest way to find one.
- **Never hold a `findBy…` result across an `await`.** The query resolves
  the moment a matching node appears, and Ant Design can replace that node
  a tick later while an animation settles, leaving the variable pointing at
  a detached copy. `expect(await screen.findByText(x)).toBeInTheDocument()`
  is also redundant, because the query already fails when nothing matches,
  so write `await screen.findByText(x)`. When the assertion is about the
  node rather than its presence, re-query inside `waitFor` so the lookup and
  the assertion run in the same synchronous callback.
- **ESLint runs with `--max-warnings 0`.** A warning is a failure.
- **The shipped bundle has a hard ceiling of 1,800 KB** of JS and CSS,
  measured from `dist/assets`. It is set from a measurement with the
  breakdown recorded in the workflow. Raise it only with a fresh
  measurement and that breakdown updated — never to turn a red build
  green.

---

## 8. Changing the database

Migrations are numbered sequentially with a descriptive suffix:
`0018_audit_checkpoints.py`. Seed data goes in its own revision
(`0006_seed_pep_rule.py`), separate from the DDL that makes room for it.

**A downgrade is mandatory.** CI runs `alembic upgrade head`,
`alembic downgrade base`, then `alembic upgrade head` again before the
tests. A migration without a working downgrade is a one-way door and will
fail the job.

`transactions` is partitioned and the tables are live. DDL against them
follows the techniques §4.5 and migration `0017` document, because the
naive form takes a lock that stops ingest:

- metadata-only `ADD COLUMN` (no volatile default),
- a trigger first, then a batched backfill in an autocommit block,
- `CHECK … NOT VALID` followed by `VALIDATE CONSTRAINT`,
- indexes as `CREATE INDEX ON ONLY` on the parent, per-partition
  `CREATE INDEX CONCURRENTLY`, then `ALTER INDEX … ATTACH PARTITION`.

Delete behaviour follows one principle rather than convenience: rows that
are only part of a parent cascade, rows that record authorship restrict
(users are deactivated, never deleted), rows that outlive a link are set
null. State the choice for every new foreign key.

Run `make revision m="…"` to autogenerate, then read what it produced.
Autogenerate does not know about partitions, triggers or concurrent
indexes.

---

## 9. Adding or changing a rule

A rule is a pure function registered in the engine, with:

1. **A `ParamSpec` for every threshold it reads**, with bounds and a
   kind, so the administration console can render and validate it. No
   threshold is a literal.
2. **A frozen snapshot as its only context.** If the rule needs new
   derived state — a baseline, a graph, a profile — that state is built
   once per run and attached to `RuleContext`, never queried from the
   rule.
3. **Evidence that explains itself months later.** Publish the numbers the
   decision used, including the parameters and the version of the rule set
   in force, so an alert can still be defended after a threshold changes.
4. **A unit test per branch**, and an integration test if it touches
   persistence.
5. **A row in §4.4 of the engineering guide and in the README's rule
   table**, with its severity, score and trigger.

Changing an existing threshold's meaning is a versioned change: past
alerts must still explain themselves against the version that was in
force on their day.

---

## 10. Tests

| Suite | Command | What it may use |
|---|---|---|
| Backend unit | `pytest tests/unit` | Nothing. No database, no Redis, no model, no network |
| Backend integration | `pytest tests/integration` | Real PostgreSQL and Redis, marked `integration` |
| Frontend | `npm run test -- --run` | jsdom and MSW; no real network |

- Tests mirror `src/`. `evaluation/` is for model benchmarking and is not
  a test suite.
- Coverage gates: backend **80%** (`--cov-fail-under=80`, currently
  89.47%); frontend 80% statements / 75% branches over logic directories
  only. Chasing coverage through presentational components produces tests
  that assert markup and break on every design change.
- `filterwarnings = ["error::DeprecationWarning"]` — a deprecation
  warning fails collection. That is intentional.
- Markers: `integration` (needs live services), `llm` (needs a reachable
  provider; never runs in CI).
- **Frontend timeouts are set once, in `src/test/setup.ts` and
  `vite.config.ts`** — 5 s element polling, 30 s per test. Do not add
  per-test overrides; a tighter per-test timeout silently shadows the
  global one and fails only on a slower machine.
- Controls the database enforces — append-only triggers, the
  maker-checker constraint, partition routing, `ON CONFLICT` idempotency —
  are tested against real PostgreSQL. Mocking them would only assert that
  the mock behaves as the test expects.

---

## 11. Observability changes

A new metric needs a name consistent with the families already exposed, a
registration in `src/observability/metrics.py`, and a reason it is a
gauge, counter or histogram rather than the other two. Read the live
exposition (`make metrics`) after adding one — a gauge has published
state labels under a name that claimed a different state before, and only
reading the output caught it.

A metric that matters operationally also needs:

- a panel in `infra/grafana/dashboards/aml-overview.json`, and
- an alert rule in `infra/prometheus/alerts.yml`, verified with
  `make alert-rules`.

A metric nobody alerts on and nobody plots is a metric nobody reads.

---

## 12. Documentation you must update

Documentation is part of the change, not a follow-up.

| Document | Language | Update it when |
|---|---|---|
| [`ENGINEERING-GUIDE.md`](ENGINEERING-GUIDE.md) | **Bilingual — English and Bengali** | Any behaviour, schema, rule, role, count or measured figure changes. New features get a chapter in §7 |
| [`README.md`](README.md) | English only | A capability, a count, a rule row, the stack or the quick start changes |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | English only | You chose between real alternatives. One ADR, with the alternative rejected and the cost accepted |
| [`docs/WALKTHROUGH.md`](docs/WALKTHROUGH.md) | English only | The code tour no longer matches the files |
| [`docs/standards/DEVIATIONS.md`](docs/standards/DEVIATIONS.md) | English only | You depart from the supplied backend standard |

`ENGINEERING-GUIDE.md` is the only bilingual document in the repository.
Everything else is English. Both languages say the same thing — a Bengali
paragraph is not a summary of the English one.

**Numbers in documentation come from measurement, not memory.** Test
counts, coverage, metric families, panel counts, table counts, endpoint
counts: re-run the command and quote what it printed. §9.3 of the guide
lists the command behind every published figure. Update the counts in the
same commit that changes them.

**If you change a screen, recapture it.** §6.6 of the guide shows every
screen as each of the four roles sees it, with each control outlined,
numbered and listed in a table generated from the capture — not from
prose. After a UI change, run the stack and:

```bash
make screenshots only=filings-templates   # one screen
make screenshots                          # all of them, about 35 minutes
```

The capture needs `playwright` (a dev dependency) with its browser
installed (`npx playwright install chromium`), and writes both the images
and `docs/images/console/inventory.json`. `pngquant`, if present, keeps
each image around a third of its raw size.

Check internal anchors after editing a heading. Both GitHub's and VS
Code's slug rules must resolve, and the guide's Bengali headings only
resolve one way.

---

## 13. Branches, commits and pull requests

### Branches

`development` is the default and integration branch. `staging` and `main`
sit downstream of it. Branch from `development` and open the pull request
back into it.

The workflow is triggered by pull requests to `main` and pushes to `main`,
so a pull request into `development` does **not** run CI. That is exactly
why `make ci` locally is not optional — on this branch it is the only gate
there is.

### Commit messages

A title line that says what changed, then a body that explains it. The
body is the part that matters: what the problem was, what was done, what
was deliberately not done, and how it was verified. Wrap at roughly 72
columns. Look at `git log` for the standard — the existing commits are
the specification.

A commit body is expected to cover, where each applies:

- what was built or fixed, in enough detail to review without the diff;
- which invariants were preserved, and how;
- schema changes, with the migration number;
- verification, with real numbers from real runs;
- what is still not done.

### Pull requests

Describe the change the way the commit body does, and name the risk you
are most worried about. CI will run: both backend suites on Python 3.11
and 3.12, the migration round trip, the idempotent-seeder check, the
audit chain verification, the benchmark script, the frontend lint, type
check, tests and build, the bundle ceiling, both Docker images with a
liveness smoke test and a non-root user check, and the secret-hygiene
scans.

---

## 14. Security and secret hygiene

- **No `.env` file is ever committed.** Every service keeps its own; CI
  fails if one is tracked.
- **Every value in a `.env.example` is a placeholder.** CI fails on a
  populated `JWT_SECRET_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY` or
  `ANTHROPIC_API_KEY`. A real key pasted into a template is the most
  common way one leaks.
- **No API-key-shaped strings in source.** CI greps for them.
- **No real transaction data, ever.** Everything in this repository is
  synthetic and generated by `scripts/seed`. Do not add a fixture derived
  from production data, even anonymised.
- Secrets reach the application through settings and the environment,
  never through a constant, a comment or a test fixture.
- Found a security problem? Report it privately to the maintainer rather
  than opening a public issue.

---

## 15. Pull request checklist

- [ ] `make ci` passes locally — lint, format, types, both test suites
- [ ] No language model influences any decision, score, band or status
- [ ] Money stays `Decimal` / `NUMERIC(20,2)` / decimal string / `Paisa`
- [ ] `as_of` is passed in; no clock reads in a decision path
- [ ] New thresholds are configuration, with bounds and an `.env.example` line
- [ ] Migration has a working downgrade; the round trip was run
- [ ] Live-table DDL uses the documented lock-free techniques
- [ ] New metrics have a panel and an alert rule
- [ ] Tests added: unit for logic, integration for anything the database enforces
- [ ] `ENGINEERING-GUIDE.md` updated in **both** languages; other docs in English
- [ ] Every published number re-measured, not recalled
- [ ] An ADR added if a real alternative was rejected
- [ ] No `.env`, no real data, no key-shaped strings
- [ ] Commit message has a title and a body that explains the reasoning

---

Thank you for reading this far. In a system that produces evidence for a
regulator, the care taken before a change lands is the product.
