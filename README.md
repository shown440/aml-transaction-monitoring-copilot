# AML Transaction Monitoring Copilot

<!--
  The project's single README. The original build plan — annotated with
  what changed during implementation and why — is in ENGINEERING-GUIDE.md.
-->

> A hybrid AML screening system where a **deterministic rule engine makes every
> decision** and an **LLM only drafts the narrative** — because in a regulated
> context, a non-deterministic classifier is a liability, not a feature.

[![CI](https://github.com/shown440/aml-transaction-monitoring-copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/shown440/aml-transaction-monitoring-copilot/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![TypeScript](https://img.shields.io/badge/typescript-5.6-3178c6.svg)](https://www.typescriptlang.org/)
[![PostgreSQL 16](https://img.shields.io/badge/postgresql-16-336791.svg)](https://www.postgresql.org/)
[![Tests](https://img.shields.io/badge/tests-413%20passing-success.svg)](#testing)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**All data in this project is synthetic.** No real customer, account or
transaction data is used anywhere.

---

## Contents

| | Section | What it answers |
|---|---|---|
| 1 | [The problem](#the-problem) | Why the obvious LLM design fails in a regulated context |
| 2 | [The architecture](#the-architecture) | What replaces it, and where the model sits |
| 3 | [Measured, not asserted](#measured-not-asserted) | Throughput, recall, precision, LLM-call reduction — reproducible |
| 4 | [What is here](#what-is-here) | The repository tree |
| 5 | [Quick start](#quick-start) | Running it, at zero cost |
| 6 | [The seven rules](#the-seven-rules) | Each rule, its severity, score and trigger |
| 7 | [Engineering decisions worth reading](#engineering-decisions-worth-reading) | Ten decisions, each with its cost |
| 8 | [Testing](#testing) | 395 backend and 18 frontend tests, and the bugs they caught |
| 9 | [Stack](#stack) | Every technology, and why |
| 10 | [Everything configurable is configuration](#everything-configurable-is-configuration) | What lives in `.env`, and why nothing is hardcoded |
| 11 | [Scope and honesty](#scope-and-honesty) | What this is not, and what is deliberately unbuilt |
| 12 | [Roadmap](#roadmap) | What comes next |
| 📖 | [Abbreviations](#abbreviations) | STR, CTR, BFIU — every short form |

**Further reading**

| Document | What it is |
|---|---|
| [`docs/WALKTHROUGH.md`](docs/WALKTHROUGH.md) | A code tour: every file, every calculation, in order |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | 12 architecture decisions, each with the alternative rejected and the cost accepted |
| [`docs/standards/DEVIATIONS.md`](docs/standards/DEVIATIONS.md) | Where the code departs from the supplied backend standard, and why |
| [`ENGINEERING-GUIDE.md` §23](ENGINEERING-GUIDE.md#23-honest-assessment---gaps-defects-and-what-comes-next---সৎ-মূল্যায়ন) | Honest self-assessment: what is solid, all thirteen gaps, the 24 defects found during the build, and what could not be verified |
| [`ENGINEERING-GUIDE.md`](ENGINEERING-GUIDE.md) | The full engineering guide: architecture, every rule, the database, the three controls, RBAC, the model benchmarks and the honest assessment |

---

## The problem

Most LLM compliance demos are shaped like this:

```
Transaction → LLM → "Is this suspicious?" → Decision
```

That fails in a regulated environment for five reasons:

| Failure | Consequence |
|---|---|
| Non-deterministic | The same transaction scores differently on two runs |
| Not auditable | No traceable rule to show an examiner |
| Hallucination-prone | The model can misstate an amount in a filing |
| Expensive | One inference per transaction does not reach millions |
| No threshold guarantee | A mandatory reporting threshold can be silently missed |

## The architecture

```
                      ┌────────────────────────────┐
  Transactions ──────▶│  DETERMINISTIC RULE ENGINE │──▶ Alert + rule ids
  (batch or API)      │  7 rules · pure Python     │    + structured evidence
                      │  no LLM, no network, no    │    + regulation refs
                      │  clock, no randomness      │    + evidence_hash
                      └─────────────┬──────────────┘
                                    │  HIGH / CRITICAL only (~0.4% of volume)
                                    ▼
                      ┌────────────────────────────┐
                      │  NARRATIVE LAYER (LLM)     │──▶ STR draft · Bengali
                      │  explains, never decides   │    summary · typology
                      │  + output guardrail        │    · next actions
                      └────────────────────────────┘
                                    │
                      ┌─────────────▼──────────────┐
                      │  CASE WORKFLOW             │──▶ triage → disposition
                      │  RBAC · maker-checker      │    → approval → filing
                      │  hash-chained audit log    │
                      └────────────────────────────┘
```

The rule engine is the system of record. The LLM is a drafting assistant.
**If the model is unreachable, alerts are still raised and still actionable** —
the system degrades to deterministic behaviour rather than failing.

---

## Measured, not asserted

Every number below came from `make bench` and `make bench-deterministic` on
an Apple M-series laptop. The rule, precision/recall and guardrail rows are a
**528-case sweep**, not a spot check. Reproduce them with one command; they
are not copied from anywhere.

| Metric | Result | How it is measured |
|---|---|---|
| Rule-engine throughput | **454,125 txn/sec** | 60,334 transactions, 3,400 customers, best of 5 timed runs |
| Scaling | **flat to 60k txns** | 533k → 454k txn/sec from 100 to 3,400 customers |
| Recall | **1.000** | **528 planted typologies, 0 missed** |
| Precision | **0.966** | 18 false positives, against near-miss accounts built to sit just under every threshold |
| Guardrail — false rejection | **0.00%** | 528 narratives whose every figure is genuinely correct; none refused |
| Guardrail — fabrication caught | **94.70%** | 528 narratives carrying an arbitrary invented figure |
| Guardrail — plausible fake caught | **63.26%** | 528 narratives where the fake is derived from real evidence (`base × 1.37 + 13`) — the honest worst case |
| LLM-call reduction | **99.63%** | 61 calls vs 16,702 for one-per-transaction |
| Narrative models compared | **13 local models** | Guardrail, JSON, typology, Bengali, English and latency — [`ENGINEERING-GUIDE.md` §19](ENGINEERING-GUIDE.md#19-local-model-benchmarks---লোকাল-মডেল-বেঞ্চমার্ক) |
| Access control | **4 ranked roles** | analyst / supervisor / compliance officer / admin, enforced at route, state machine and DB — [`ENGINEERING-GUIDE.md` §22](ENGINEERING-GUIDE.md#22-roles-and-permissions---rbac---কে-কী-করতে-পারবে) |
| User administration | **9 endpoints** | Create, role change, deactivate, password reset and unlock, with a forced rotation of any credential an admin has seen — [§22.6](ENGINEERING-GUIDE.md#226-user-administration---ব্যবহারকারী-ব্যবস্থাপনা) |
| Deterministic replay | **byte-identical** | `evidence_hash` equal across runs and input orderings |
| Tests | **413 passing** | 395 backend (86.03% coverage, gate 80%) + 18 frontend |

<details>
<summary><b>Why precision is not 1.000 — and why that matters</b></summary>

An earlier version of the synthetic generator produced only *clean* benign
traffic, which never came within sight of a threshold. Precision read 1.000 —
a number that said more about the generator's politeness than the engine's
selectivity.

The portfolio now includes **near-miss accounts**: cash deposits just below
the structuring band floor, a day at exactly the velocity limit, a large
credit whose outflow lands just after the window closes, large but untidy
(non-round) amounts, and benign cross-border corridors. Those accounts are
excluded from ground truth, so any alert on one is a genuine false positive.

Precision 0.966 with 18 false positives over 528 alerts is a figure worth
quoting. 1.000 was not.

**What these numbers still do not tell you:** they are measured on data whose
patterns this project also wrote. They demonstrate internal consistency and
boundary correctness — not real-world performance on a bank's book.
</details>

---

## What is here

```
aml-transaction-monitoring-copilot/
├── backend/                 Python 3.11+ · FastAPI · PostgreSQL 16 · Redis
│   ├── src/aml_copilot/
│   │   ├── core/            config, money, enums, hashing, security, clock
│   │   ├── domain/          contracts + the rule engine (NO LLM reaches here)
│   │   │   └── rules/       one file per rule: r001_… through r007_…
│   │   ├── services/        LLM adapters, narrative, guardrail, screening, audit
│   │   ├── db/              SQLAlchemy 2 models + repositories
│   │   ├── api/             routers, dependencies, middleware, error mapping
│   │   └── worker/          arq worker for async narrative generation
│   ├── alembic/             migrations, incl. partitioning + audit triggers
│   ├── scripts/             seed · benchmark · verify_audit
│   └── tests/               unit (no services) + integration (real PG/Redis)
├── frontend/                React 18 · TypeScript strict · Ant Design 5
│   └── src/
│       ├── shared/          api client, money utils, types, components
│       ├── app/             providers, router, shell
│       └── features/        auth · dashboard · alerts · rules · audit · demo
├── docs/                    architecture, ADRs, code walkthrough
└── docker-compose.yml       postgres · redis · api · worker · web (+ ollama)
```

---

## Quick start

```bash
git clone https://github.com/shown440/aml-transaction-monitoring-copilot.git
cd aml-transaction-monitoring-copilot

make env          # copy every .env.example → .env
make secret       # print a JWT_SECRET_KEY to paste into backend/.env
make up           # postgres, redis, api, worker, web — migrations run first
make seed         # 3,489 synthetic transactions, 4 demo users, one screening
```

- Console → <http://localhost:5173>
- API docs → <http://localhost:8000/docs>

Sign in with the analyst account in `backend/.env`. Four roles are seeded so
separation of duties is demonstrable immediately.

### Running at zero cost

The default stack has **no model** and costs nothing. Narratives fall back to
templates built from rule evidence, and every alert is still raised with
complete evidence. For real narratives, locally and free:

```bash
make up-llm       # adds Ollama and pulls llama3.1:8b (~4.7 GB)
```

Ollama is the default provider deliberately: a narrative prompt contains
transaction evidence, and on real data sending that to a third-party API is a
data-residency decision rather than a technical one.

### The deterministic path, with no database and no model

```bash
curl -X POST localhost:8000/api/v1/screen/rules-only \
  -H 'Authorization: Bearer <token>' -H 'Content-Type: application/json' \
  -d '{"transactions":[{"txn_id":"T1","account_no":"ACC-1","customer_id":"C1",
       "occurred_at":"2026-05-30T10:00:00Z","amount":"2500000.00",
       "txn_type":"cash_deposit"}]}'
```

Same input, same output, every time — including the `evidence_hash`.

---

## The seven rules

Each returns **structured evidence** (a dict, never prose) and a
**regulation reference**, so an alert traces end to end.

| ID | Rule | Severity | Score | Triggers when |
|---|---|---|---|---|
| R001 | CTR Threshold Breach | Medium | 25 | A single cash transaction ≥ the reporting threshold |
| R002 | Structuring / Smurfing | High | 45 | 3+ cash txns in the band below the threshold, inside a 48h sliding window |
| R003 | High-Risk Jurisdiction | High | 40 | Any counterparty in a FATF-listed country |
| R004 | Rapid Movement | High | 40 | ≥85% of a material credit leaving within 24h |
| R005 | Velocity Spike | Medium | 25 | More than 15 transactions on one day |
| R006 | Round Amounts | Low | 15 | 4+ exact lakh-multiple transactions |
| R007 | Income Mismatch | Medium | 30 | Turnover ≥10× declared KYC income |

`GET /api/v1/rules` is **generated from the live rule objects and the live
settings**, so what is documented is by construction what is enforced. A
hand-maintained catalogue drifts the first time a limit changes — and a
published threshold that differs from the enforced one is exactly the
discrepancy an examiner looks for.

---

## Engineering decisions worth reading

<details open>
<summary><b>The LLM never decides</b></summary>

It receives JSON evidence for an alert that has <i>already</i> been raised and
is asked to explain it. It is never asked whether something is suspicious.
Evidence is handed over as JSON rather than prose because prose carries
rhetorical slant — "a suspiciously round deposit" nudges the model toward a
conclusion; `{"amount":"500000.00","multiple_of":"100000.00"}` does not.
</details>

<details>
<summary><b>Money is never a float — anywhere in the stack</b></summary>

`0.1 + 0.2 !== 0.3`. On a reporting threshold that is not a rounding
nuisance: an amount stored as `999999.9999` fails a `>= 1000000` test it
should pass, and the institution misses a mandatory filing.

| Layer | Representation |
|---|---|
| PostgreSQL | `NUMERIC(20,2)` — exact decimal, never `float8` |
| Python | `decimal.Decimal`, `ROUND_HALF_UP`, floats **rejected at the boundary** |
| JSON | exact decimal **string** + integer **paisa** |
| TypeScript | integer paisa, branded type, exact to `MAX_SAFE_INTEGER` |

A test asserts that the schema's maximum amount in paisa stays inside
JavaScript's exact-integer range. It failed when first written, which is how
the policy cap was set.
</details>

<details>
<summary><b>Deterministic replay, made checkable</b></summary>

Three mechanisms, each doing one job:

- **`as_of` is an argument.** No rule reads the wall clock, so last month's
  data screened with last month's reference time gives last month's answer.
- **`evidence_hash`** fingerprints the verdict — SHA-256 over the canonical
  form of every rule hit. Evidence payloads contain **no floats**, because a
  float's shortest-repr can differ between platforms and the hash would
  diverge where nothing had changed.
- **`alert_id` derives from that hash**, so re-screening an unchanged account
  upserts the same alert rather than queueing a duplicate case. Ingest is
  idempotent as a property of the design.

`POST /api/v1/screening/verify/{alert_id}` re-runs a stored alert and compares
hashes. There is a button for it in the UI.
</details>

<details>
<summary><b>The audit log is append-only and hash-chained</b></summary>

Each row commits to its predecessor's hash:

```
row_hash(n) = sha256( content(n) || row_hash(n-1) )
```

Altering row 500 invalidates 500 and everything after it.
`make verify-audit` walks the chain and names the first broken sequence.

Three layers: `BEFORE UPDATE OR DELETE` triggers that raise, the hash chain
itself, and `REVOKE UPDATE, DELETE` from the application role.

**What this proves and does not:** it makes tampering *evident*, not
impossible. A database superuser can rewrite a row and recompute the tail.
Going further needs the head hash anchored outside this database — noted in
the roadmap rather than claimed here.
</details>

<details>
<summary><b>An output guardrail, not just a prompt instruction</b></summary>

Telling a model "cite only the figures in the evidence" reduces invention. It
does not prevent it, and a hallucinated amount in an STR narrative is a
document sent to the regulator stating a figure that does not exist in the
bank's records.

So every monetary figure in a generated narrative is extracted and matched
against the figures actually present in the evidence — plus sums of a rule's
per-transaction amounts, since the model is explicitly asked to state
aggregates. An unsupported figure means the draft is **rejected** and the
deterministic template is used instead, with the UI saying so.
</details>

<details>
<summary><b>CTR and STR are independent, in the schema</b></summary>

A threshold breach is mandatorily *reportable* without being *suspicious*.
Collapsing the two is the most common modelling error in this domain: it
produces either over-filing until the regulator stops reading you, or
under-filing the cases that matter.

They are separate flags, separate filing rows, separate badges in the UI, and
a `CHECK` constraint enforces that `requires_ctr` can only be set when R001
actually fired.
</details>

<details>
<summary><b>Separation of duties is a database constraint</b></summary>

```sql
CHECK (approved_by IS NULL OR approved_by <> drafted_by)
```

The service layer checks it first for a clear error message. The constraint is
what holds against a migration, a support script or a direct `psql` session —
a control that exists only in application code is a convention.
</details>

<details>
<summary><b>Per-rule scoring, not per-hit</b></summary>

R001 raises one hit per breaching transaction, because each breach is its own
filing obligation. If the score summed *hits*, an account with four routine
large cash deposits would score 4 × 25 = 100 and arrive as CRITICAL on nothing
but mandatorily-reportable activity.

The risk signal is "this account exhibits structuring", not "it did so four
times". Multiplicity lives in the evidence, where an analyst can weigh it.
This was caught by a test, after the first implementation got it wrong.
</details>

<details>
<summary><b>Transactions are RANGE-partitioned by month</b></summary>

Index locality (the planner prunes to the months in range), retention as
metadata (`DROP TABLE transactions_2019_01` instead of a multi-hour `DELETE`),
and bulk ingest touching one partition's indexes.

The cost, stated plainly: the primary key must include the partition key, so
it is composite `(txn_id, occurred_at)` — which is why alerts reference
transaction ids as an array rather than by foreign key.

Partition bounds are pinned to **UTC midnight** explicitly. The first version
resolved them in the session timezone, putting the boundary at 00:00 +06 and
filing late-month UTC transactions into the next partition.
</details>

<details>
<summary><b>Four LLM providers, no vendor SDKs</b></summary>

Ollama, Gemini, OpenAI and Anthropic all speak JSON over HTTPS. One
`httpx.AsyncClient` gives uniform timeouts, uniform retries, genuine
concurrency, and a test suite that mocks one transport instead of
monkey-patching four libraries. Three of the four SDKs are synchronous and
would block the event loop.

Switching provider is one environment variable. A non-retryable 4xx is never
retried — on a metered provider that would multiply the cost of a request
that can never succeed.

| Provider | Cost | Intended use |
|---|---|---|
| **Ollama** (default) | $0, fully local, private | Development, and any real data |
| Google Gemini | Free tier | Cloud deploy, where a 4.7 GB local model will not fit |
| OpenAI | Paid | Optional |
| Anthropic | Paid | Optional |
</details>

---

## Testing

```bash
make test             # 413 tests (395 backend + 18 frontend)
cd backend && pytest tests/unit --no-cov -q     # no DB, no Redis, no model
cd backend && pytest -m integration             # real PostgreSQL + Redis
```

**The unit suite needs no services at all** — no database, no Redis, no model,
no network. That is a property of keeping the rule engine pure, not a
shortcut, and CI runs it on Python 3.11 and 3.12 with nothing provisioned.

Every threshold is tested at the value, **one paisa below**, and one paisa
above. One taka below would pass even if the engine compared floats; one paisa
below is the test that catches it.

<details>
<summary><b>Bugs the test suite caught during development</b></summary>

Listed because the tests existing is less interesting than them working:

1. **Floats in evidence payloads** — would have made the audit hash
   platform-dependent.
2. **Score inflation** — four legitimate large cash deposits scored 100 and
   arrived as CRITICAL.
3. **A rounded outflow ratio** — `849,999.99 / 1,000,000.00` rounded to
   exactly `0.8500` and passed an 85% test it should have failed. Fixed by
   cross-multiplying instead of dividing.
4. **An excluded window boundary** — a debit at exactly `credit + 24h` was
   dropped by `bisect_left`.
5. **`MAX_MONEY_MAJOR` past JavaScript's safe integer range** — the frontend's
   exact-arithmetic guarantee did not hold at the extreme.
6. **Guardrail subset-sums including the reporting threshold** — let the model
   state a total matching no real activity.
7. **`now()` is transaction-stable in PostgreSQL** — so comparing
   `created_at` to `updated_at` reported every upsert as new, and rule hits
   were inserted twice.
8. **The narrative cache never hit** — computed fields were serialised but
   rejected by `extra="forbid"` on read, silently disabling the biggest LLM
   cost control in the system.
9. **A `BeforeValidator` on a datetime** — received the raw ISO string.
10. **4xx retried four times** — multiplying cost on a request that could
    never succeed.
11. **`tsc --noEmit` against a solution-style tsconfig checked nothing** — the
    frontend type gate was passing while eight real type errors existed.
</details>

---

## Stack

**Backend** · Python 3.11+ · FastAPI · Pydantic v2 · SQLAlchemy 2 (async) ·
PostgreSQL 16 · Redis 7 · Alembic · arq · Argon2id · PyJWT · structlog · pytest

**Frontend** · React 18 · TypeScript 5.6 (strict, `exactOptionalPropertyTypes`,
`noUncheckedIndexedAccess`) · Ant Design 5 · TanStack Query 5 · Zod · Tailwind ·
Vite · Vitest

**Infrastructure** · Docker multi-stage (non-root) · docker-compose ·
GitHub Actions · nginx

---

## Everything configurable is configuration

No regulatory limit, credential or brand value is a constant in the source.

| File | Owns |
|---|---|
| `backend/.env` | DB credentials, JWT keys, LLM keys, **every AML threshold**, branding, jurisdiction |
| `frontend/.env` | API URL, **all branding** — name, colours, fonts, logo, currency, locale, feature flags |
| `.env` (root) | docker-compose port mappings only. No secrets. |

The database credential is defined **once**: compose reads `backend/.env` for
both the API and the postgres container, because the `POSTGRES_*` names the
image expects are the same ones the application uses.

Thresholds default to Bangladesh (BFIU). Change `JURISDICTION`,
`REGULATOR_NAME`, `CURRENCY_CODE` and the limits, and the same engine screens
a different jurisdiction — no code change, including in the LLM prompts.

---

## Scope and honesty

**This is a portfolio project on synthetic data, not a deployed production
system.** The domain modelling — CTR/STR workflow, structuring typologies, KYC
consistency, maker-checker — draws on professional experience in banking
compliance systems. The architecture, tests, constraints and measurements in
this repository are real and reproducible. No claim of production deployment
is made.

**What is deliberately not built**, rather than built badly:

- Per-customer behavioural baselining for R005 (needs a profiling store and a
  warm-up policy; an absolute limit is the honest version without them)
- Cross-account aggregation for one customer
- Alert prioritisation ranking within CRITICAL
- Head-hash anchoring outside the database
- Real regulator submission transport

---

## Roadmap

- [ ] Anchor the audit head hash in write-once storage, for tamper *resistance*
- [ ] Analyst disposition feedback loop that proposes threshold changes
- [ ] Per-customer behavioural baselines alongside the absolute velocity limit
- [ ] ML for alert *prioritisation* — ranking the queue, rules still deciding
- [ ] Cross-account and cross-customer network view
- [ ] OpenTelemetry traces across API, worker and database

---

## License

MIT — see [LICENSE](LICENSE).

## Author

**MD Shifullah** — Senior Software Engineer, R&D & Data Science

[GitHub](https://github.com/shown440) · [LinkedIn](https://www.linkedin.com/in/shown440/)

| Document | What it is |
|---|---|
| [`docs/WALKTHROUGH.md`](docs/WALKTHROUGH.md) | A code tour: every file, every calculation, in order |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | 12 architecture decisions, each with the alternative rejected and the cost accepted |
| [`ENGINEERING-GUIDE.md`](ENGINEERING-GUIDE.md) | The full engineering guide: how it is built, why each decision was made, and what is still missing |

---

## Abbreviations

| Term | Full form | What it means here |
|---|---|---|
| **AML** | Anti-Money Laundering | The whole discipline this system serves |
| **STR** | Suspicious Transaction Report | Filed on **judgement**, when activity looks like laundering |
| **CTR** | Cash Transaction Report | **Mandatory** the moment a cash transaction crosses the threshold, suspicious or not |
| **BFIU** | Bangladesh Financial Intelligence Unit | The regulator whose thresholds ship as the defaults |
| **KYC** | Know Your Customer | The declared customer profile the rules check activity against |
| **PEP** | Politically Exposed Person | Flagged in the schema; no rule reads it yet |
| **BDT** | Bangladeshi Taka (৳) | The default currency, changeable from `.env` |
| **LLM** | Large Language Model | Here it only drafts prose; it never decides |
| **RBAC** | Role-Based Access Control | Four ranked roles, enforced at route, state machine and database |
| **GIN** | Generalized Inverted Index | The PostgreSQL index type used for arrays and JSONB |
| **ORM** | Object-Relational Mapping | SQLAlchemy 2, async |
| **JWT** | JSON Web Token | The signed session token |
| **ADR** | Architecture Decision Record | One per decision, in `docs/DECISIONS.md` |
| **MSW** | Mock Service Worker | Would fake the API in frontend tests; not yet added |
| **DRY** | Don't Repeat Yourself | One rule registry, one money module, one settings class |

Full glossary with AML typology terms: [ENGINEERING-GUIDE.md](ENGINEERING-GUIDE.md#glossary---শব্দসংক্ষেপ-ও-পরিভাষা)
