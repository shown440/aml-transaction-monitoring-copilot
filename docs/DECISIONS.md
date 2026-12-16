# Architecture Decisions

Each entry states the decision, the alternative that was rejected, and the
cost being accepted. A decision record with no cost section is marketing.

---

## ADR-001 · The LLM is excluded from the decision path

**Decision.** Seven deterministic rules produce every alert. The model
receives an alert that has already been raised and drafts prose about it. It is
never asked whether activity is suspicious.

**Rejected.** An LLM classifier, with or without fine-tuning.

**Why.** A non-deterministic classifier cannot be defended to an examiner: the
same transaction scoring differently on two runs has no explanation that
survives the question "which answer was right?". There is also no traceable
rule to show — a weight matrix is not a regulation reference.

**Cost accepted.** The rules only catch patterns someone has articulated. A
model might surface a typology nobody encoded. That trade is deliberate: an
unexplainable detection is not usable in a filing, so the ceiling on recall is
worth the floor on defensibility.

**Consequence.** If the model is unreachable the system degrades to
deterministic behaviour rather than failing. That property is why
`NarrativeService` has four fallback paths and no error branch for "the model
misbehaved".

---

## ADR-002 · Money is exact decimal end to end, never a float

**Decision.** `NUMERIC(20,2)` in PostgreSQL, `Decimal` in Python, an exact
decimal string plus integer paisa on the wire, integer paisa in TypeScript.
Floats are **rejected** at every boundary, not coerced.

**Rejected.** `float` / `DOUBLE PRECISION`, as the original design used.

**Why.** `0.1 + 0.2 != 0.3`. On a reporting threshold that is a missed
mandatory filing, not a rounding nuisance: an amount stored as `999999.9999`
fails a `>= 1000000` test it should pass.

**Cost accepted.** More ceremony. Every monetary value crosses the API twice
(string for display, integer for arithmetic), and the frontend cannot use
ordinary arithmetic operators on amounts — enforced by a custom ESLint rule.
A policy cap of ~1 trillion was also needed so paisa stay inside
`Number.MAX_SAFE_INTEGER`; a test asserts that relationship holds.

---

## ADR-003 · `alert_id` derives from the evidence hash

**Decision.** `alert_id = "ALT" + sha256(account_no, evidence_hash)[:12]`, and
`as_of` is a required argument no rule may bypass.

**Rejected.** `uuid4()` plus `datetime.now()`.

**Why.** A random id makes the rule *hits* reproducible but not the *alert* —
enough to lose a determinism argument under questioning. Deriving the id also
makes ingest idempotent for free: re-screening unchanged activity upserts the
same row instead of queueing a duplicate case.

**Cost accepted.** Two accounts with genuinely identical evidence are
distinguished only by account number, which is correct here but would need
revisiting if alerts ever spanned accounts. And an alert id cannot be minted
before its evidence exists, so the id is assigned late in the pipeline.

---

## ADR-004 · One file per rule, with a registry

**Decision.** `r001_…` through `r007_…`, each a `Rule` subclass registered by
decorator. `GET /rules` is generated from the registry and the live settings.

**Rejected.** One method per rule on a single `RuleEngine` class, and a
hand-written catalogue endpoint.

**Why.** The hand-written catalogue is the part that drifts. It kept quoting a
threshold the engine had stopped using, which is precisely the discrepancy an
examiner looks for. Generating it makes the documented threshold the enforced
threshold by construction. One file per rule also puts each rule's *reasoning*
next to its code, where a reviewer will actually read it.

**Cost accepted.** Seven files instead of one, and registration depends on an
explicit import list. Directory scanning would be more convenient and would
let a rule fail to load silently — which is a detection gap, so the explicit
list wins.

---

## ADR-005 · Per-rule scoring, not per-hit

**Decision.** A rule contributes its score once, however many times it fires.
Multiplicity is recorded in the evidence.

**Rejected.** `sum(hit.score for hit in hits)`.

**Why.** R001 raises one hit per breaching transaction, because each breach is
its own filing obligation. Summing hits made an account with four routine
large cash deposits score 100 and arrive as CRITICAL — on nothing but
mandatorily-reportable activity. The signal is "this account exhibits
structuring", not "it did so four times".

**Cost accepted.** Some real information stops affecting the score. An analyst
has to read the evidence to see that a pattern repeated, which is the right
place for that judgement but does mean the queue ordering ignores it.

---

## ADR-006 · The audit log is append-only and hash-chained

**Decision.** `BEFORE UPDATE OR DELETE` triggers that raise, a SHA-256 chain
where each row commits to its predecessor, and `REVOKE UPDATE, DELETE` from
the application role.

**Rejected.** An ordinary audit table.

**Why.** An ordinary table records what happened but cannot show it was not
changed afterwards — and someone with database access is exactly who an audit
trail needs to be robust against. Altering any row invalidates every hash
after it, so a rewrite requires recomputing the tail and
`scripts/verify_audit.py` finds where that was not done.

**Cost accepted, and stated plainly.** This is tamper **evidence**, not
tamper resistance. A superuser can rewrite and recompute. Going further needs
the head hash anchored outside this database — write-once storage or a notary —
which is on the roadmap rather than claimed as done. Appends also serialise on
a row lock, so they do not parallelise; acceptable because an audit entry
accompanies a human action, not a per-transaction event.

---

## ADR-007 · Separation of duties is a database constraint

**Decision.** `CHECK (approved_by IS NULL OR approved_by <> drafted_by)`, plus
a declared state machine (`ALERT_FLOW`) that is the only writer of
`alerts.status`.

**Rejected.** Enforcing maker-checker in the service layer alone.

**Why.** A control that exists only in application code is a convention. The
constraint holds against a migration, a support script, a direct `psql`
session, and any future code path that forgets. The service layer still checks
first, for a clear error message rather than a constraint-violation string.

**Cost accepted.** Changing the workflow means a migration, not just a code
change. For a control this is the right direction of friction.

---

## ADR-008 · Four LLM providers over raw HTTP, no vendor SDKs

**Decision.** Ollama, Gemini, OpenAI and Anthropic adapters built on one
shared `httpx.AsyncClient`. Ollama is the default.

**Rejected.** The four official SDKs.

**Why.** Each SDK brings a transitive dependency tree, its own retry
semantics, its own exception hierarchy, and — for three of the four — a
synchronous client that would block the event loop in an async service. One
transport gives uniform timeouts and retries, real concurrency, and tests that
mock one thing instead of patching four libraries.

Ollama is the default because a narrative prompt contains transaction
evidence. On real data, sending that to a third-party API is a data-residency
decision rather than a technical one.

**Cost accepted.** Four small request builders to maintain, and a provider's
API change needs a local fix rather than an SDK upgrade. The surface is small
and well covered by tests, so this is the cheaper half of the trade.

---

## ADR-009 · An output guardrail, backing the prompt instruction

**Decision.** Every monetary figure in a generated narrative is extracted and
matched against the figures in the rule evidence, plus sums of a rule's
per-transaction amounts. Unsupported figures reject the draft.

**Rejected.** Relying on "cite only these figures" in the system prompt.

**Why.** The instruction reduces invention; it does not prevent it. A
hallucinated amount in an STR is a document sent to the regulator stating a
figure absent from the bank's records — the worst failure this system has.

**Cost accepted.** Tolerances are needed, and each one is a deliberate
loosening: written scales ("10 lakh"), comma formatting, derived subset sums,
and a 1% relative tolerance for prose rounding. Too strict and the guardrail
rejects correct drafts, which gets it switched off — worse than not having it.
A test suite covers both directions for that reason.

---

## ADR-010 · Transactions are RANGE-partitioned by month

**Decision.** `PARTITION BY RANGE (occurred_at)`, monthly, with bounds pinned
to UTC midnight and a helper function to extend the calendar.

**Rejected.** A single table with a timestamp index.

**Why.** Index locality (the planner prunes to the months in range),
retention as metadata (`DROP TABLE transactions_2019_01` versus a multi-hour
`DELETE` plus vacuum), and bulk ingest touching one partition's indexes.

**Cost accepted.** PostgreSQL requires the partition key in every unique
constraint, so the primary key is composite `(txn_id, occurred_at)` — which is
why alerts reference transaction ids as an array rather than by foreign key.
The calendar also has to be extended before it runs out, because an insert
with no matching partition fails outright; a `DEFAULT` partition catches
strays so that is a data-quality question rather than an outage.

---

## ADR-011 · arq for the worker, not Celery

**Decision.** arq for async narrative generation.

**Rejected.** Celery.

**Why.** arq is asyncio-native, so it shares this codebase's async session and
HTTP client directly. Celery's worker is synchronous; bridging it to an async
SQLAlchemy engine and an async provider needs either a thread pool or an event
loop per task.

**Cost accepted.** Celery is far more widely known and has a much richer
feature set — routing, chords, multiple queues, a mature monitoring ecosystem.
At a scale that needs those, Celery is the better answer. This system has one
job type.

---

## ADR-012 · TypeScript strict on the frontend

**Decision.** `strict`, plus `exactOptionalPropertyTypes` and
`noUncheckedIndexedAccess`. Zod validates the environment at startup.

**Rejected.** JavaScript with JSDoc contracts.

**Why.** The API contract has closed vocabularies — seven alert statuses, four
risk levels, four roles — and a status the API can return but the UI has not
handled should be a compile error, not a blank cell in a compliance queue.
`exactOptionalPropertyTypes` caught four real defects on first run.

**Cost accepted.** More friction, especially where a component library's types
disagree with the strict settings (antd's `Select` wants `string | null`, never
`undefined`). Those are normalised at the call site rather than loosening the
compiler.
