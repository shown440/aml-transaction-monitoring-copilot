# Architecture Decisions

Each entry states the decision, the alternative that was rejected, and the
cost being accepted. A decision record with no cost section is marketing.

---

## ADR-001 · The LLM is excluded from the decision path

**Decision.** Eleven deterministic rules produce every alert. The model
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


---

## ADR-013 · Watchlists are uploaded and versioned, never fetched live

**Decision.** An administrator uploads a list file (CSV, OFAC SDN XML or UN
consolidated XML); a compliance officer who is not the uploader activates it.
Each version carries a validity interval, and screening resolves whichever
version was in force at the run's `as_of`.

**Rejected.** Fetching the published lists directly from OFAC, the UN and the
EU on a schedule.

**Why.** Three reasons, in order of weight. Redistributing a published
sanctions list inside a public repository is a licensing and data-protection
question, not an engineering one. A build that depends on a publisher's URL
breaks without a code change the first time that URL moves, and it breaks in
CI, where nobody is watching the list. And a fetched list has no human in the
loop: the diff that says "this file removes four hundred names" is the control
that catches a truncated download, and it only works if somebody reads it
before the file goes into force.

Resolving by time rather than by a `status` column is what lets `verify_alert`
reproduce an `evidence_hash` that names a list version. Screening last month's
alert against today's list would disagree with the stored evidence while both
answers were correct.

**Cost accepted.** The lists are only as current as the last upload, and
nothing in the system knows a publisher has released a new file. An operational
calendar carries that, not the code. The demonstration list is ten fictional
entries so the feature can be exercised end to end without shipping anybody's
real data.

---

## ADR-014 · A documented phonetic key, not Soundex or Double Metaphone

**Decision.** A short transliteration-tolerant key — digraph folding, vowels
dropped after the first character, runs collapsed — defined by a table in
`constants.py`, used only to *block* candidates before Jaro-Winkler scores
them.

**Rejected.** Soundex, Double Metaphone, or an embedding-based name matcher.

**Why.** Soundex and Double Metaphone are tuned for Anglo-European surnames.
Neither knows that `ph` and `f` are the same sound in a Bengali
transliteration, and both collapse distinctions that matter here. An
embedding-based matcher would score better on paper and could not answer the
question that decides whether an alert survives review: *why* are these two
names the same? A key an auditor can read off a table can be defended; a
vector cannot.

**Cost accepted.** The key is ours, so it has no published evaluation behind
it. It is covered by unit tests over real transliteration families and it is
used only for blocking — a wrong key costs recall on a candidate pair, never a
wrong score — but "we wrote our own phonetic algorithm" is a claim that has to
be justified in a review, and it is justified here rather than assumed.


---

## ADR-015 · A produced filing document is stored once and never re-rendered

**Decision.** The first export of a (filing, format) renders the document,
stores the bytes with their SHA-256 and records the template version that
produced them. Every later request for that format returns those stored
bytes.

**Rejected.** Rendering on demand each time, which is simpler and needs no
`filing_exports` table at all.

**Why.** The regulator holds the first document. "We re-rendered it and it
looked the same" is a different statement from "this is what we sent", and
only the second one survives a question about a filing from last quarter —
a template version, a narrative or a rounding rule can all change underneath
an on-demand renderer. Storing the bytes also makes the checksum meaningful:
the download route carries it, and the console refuses to save a file whose
bytes disagree with the record.

Rendering is byte-identical anyway — no wall clock in the renderer,
timestamps truncated to the second, reportlab's `invariant` flag — so the
stored copy and a fresh render *should* agree. The table is what turns that
"should" into something checkable.

**Cost accepted.** Documents accumulate in the database as `bytea`, and a
template fix does not reach a filing that was already exported: it needs a
new filing, which is the maker-checker path rather than a silent correction.
That is the intended behaviour for a document already in a regulator's hands,
and it is a real cost everywhere else.

---

## ADR-016 · Filing templates are data with a catalogue, not an expression language

**Decision.** A template field names one **source key** from a catalogue
defined in code, plus a label, an optional literal and one of seven
transforms. Two sections only: `header` (once per filing) and `rows` (once
per transaction).

**Rejected.** A small expression language — `{{ customer.full_name | upper }}`
— which is what most templating systems offer and what an administrator
would expect.

**Why.** A template is the one place where somebody outside the development
team decides what goes into a document sent to a regulator. An expression
language there needs a parser, a sandbox, a traversal policy and an
injection story, and the question "what can a template reach?" stops having
an exact answer. A catalogue entry is a key, a scope, a value type and a
documented resolver function, so the answer is a list — and a source outside
it fails validation at authoring time rather than at the submission
deadline.

Scope is the other half of it. A transaction field placed in the header
section is refused at authoring, because "the amount" of an alert covering
nine transactions is not a number, and resolving it to the first row would
be quietly wrong in a filed document.

**Cost accepted.** Anything the catalogue does not expose needs a code
change — a new resolver, a review and a release — where a template language
would have let an administrator improvise. For a regulatory document that is
the right side to err on, but it does mean the catalogue is now a maintained
surface: 50 report fields and 11 transaction fields, each with a help string
the editor shows.

---

## ADR-017 · Queue depths are collected at scrape time, behind a TTL cache

**Decision.** The counters move when the thing they count happens. The
eleven queue numbers — alerts by status, filings by type and status, pending
rule changes, pending exemptions, watchlist entries in force, locked
accounts, audit height — are aggregates over the database, collected when a
scrape arrives and cached for `METRICS_GAUGE_TTL_SECONDS` (default 15).
Collection is serialised by a lock, bounded by a timeout, and on failure the
previous values are served unchanged while
`aml_gauge_refresh_total{outcome="failure"}` increments.

**Rejected.** Maintaining the gauges incrementally, moving them at the same
moment the row changes.

**Why.** An incrementally maintained gauge is a second copy of the data, and
the two diverge the first time a transaction rolls back after the gauge has
already moved, or the first time a row changes through a migration or a
`psql` session. A gauge about compliance queues that is quietly wrong is
worse than one that is briefly stale, because the number is read as an
operational fact. Querying makes the database the single source and keeps
the metric honest at the cost of freshness measured in seconds.

The cache exists because the collection is triggered externally: without it,
a scraper polling every second would run eleven aggregates every second, and
monitoring would become load. Keeping the previous values on failure is the
same instinct — zeroing them would fire every "queue is empty" alert at once
and clear every real one, which is exactly the wrong behaviour during a
database incident.

**Cost accepted.** The numbers can be up to one TTL old, and a dashboard can
be looking at a frozen snapshot during a database failure. That second case
is made visible rather than hidden: a dashboard panel shows the refresh
outcome and a `MetricsGaugesStale` rule fires on repeated failures, because a
frozen queue depth reads exactly like a quiet day. The gauges are also
per-process, so several API replicas would each report their own copy and the
queries would need aggregating — stated in §7.5 rather than left to be
discovered.

---

## ADR-018 · Metric labels are closed vocabularies and route templates

**Decision.** Every label value is drawn from a set fixed in code: rule ids,
risk levels, filing types and statuses, export formats, a login-failure
reason, and HTTP status collapsed to `2xx` / `4xx` / `5xx`. Request metrics
are labelled by the matched **route template** — `/api/v1/alerts/{alert_id}`
— with everything unmatched collapsed into a single `<unmatched>` sentinel.

**Rejected.** Labelling by concrete path and exact status code, which is what
most off-the-shelf FastAPI instrumentation does by default.

**Why.** Two reasons, and the second is the one that matters here.

The first is cost: a Prometheus series exists per distinct label
combination. A concrete path creates one series per alert id, per customer
id, per filing reference. An unauthenticated path scanner would create a new
series per probe, which is a cheap way to exhaust the metrics store from
outside the building.

The second is disclosure. An alert id or an account reference in a metric
label is a customer identifier, copied into a system that is scraped every
fifteen seconds, retained for fifteen days, and read by people who were
never granted access to the case. The AML console is careful about who can
see a case; a metrics endpoint that leaks the same identifiers would quietly
undo that. An integration test asserts no customer identifier appears in the
exposition, and login failures are counted by reason and never by who.

**Cost accepted.** Some questions cannot be answered from metrics at all —
"which alert was slow", "which account failed to screen" — and have to be
answered from the correlated logs instead. That is the correct division:
metrics for rates and shapes, logs for individual events, and the
identifying detail only in the place that has access control around it.

---

## ADR-019 · The counterparty graph is derived per run from account numbers, never from names

**Status.** Accepted.

**Context.** R010 (funnel account) and R011 (circular funds) need to know who
paid whom. A transaction row carries a counterparty name and, when the
sending system provides it, a counterparty account number. Either could be
used to decide that two accounts are connected.

**Decision.** Edges are built from `transactions.counterparty_account_no`
alone. A row without one is counted as an `unlinked_transfer` and reported
with the run, but contributes no edge. Only transaction types that actually
move money between two accounts can become an edge, checked explicitly
through `TxnType.moves_between_accounts` rather than inferred from
credit/debit direction. The mirrored debit and credit of the same real
transfer are collapsed on `(source, target, amount, occurred_at)`, keeping
the lowest transaction id. Self-transfers are dropped. The graph itself is
not stored: it is derived in memory from rows PostgreSQL already holds,
once per screening run, within the widest window either rule needs.

**Rejected.** Linking by counterparty name, and persisting the graph as its
own table or in a graph database.

**Why.** A name is neither unique nor stable — two customers share "Md.
Rahman", and one customer appears in three transliterations. An edge built
from a name is a guess, and a wrong edge here does not merely miss a case:
it *invents* a relationship between two real customers and then raises a
critical alert about it. Name matching is a system of its own, with an
explicit threshold and a published score; that system is R009, and it says
what threshold it used. The graph does not quietly do the same thing without
one.

Deriving rather than storing keeps one source of truth. A persisted
adjacency table would need backfilling, reconciling and its own correctness
proof, and would drift the first time a transaction was corrected. At this
scale derivation costs microseconds over a few thousand edges.

**Cost accepted.** Transfers whose counterparty account is unknown are
invisible to both rules, and the graph is only as wide as the screening
window. Both limits are stated in the evidence of every hit rather than left
for a reader to discover: a relationship the run did not see is recorded as
absent, never as ruled out.

---

## ADR-020 · Hashed evidence may not contain anything that changes as data arrives

**Status.** Accepted. Supersedes nothing; makes explicit a rule the earlier
rules happened to satisfy.

**Context.** Every alert id is derived from `evidence_hash`, a SHA-256 over
the canonical JSON of its rule hits, and `POST /screening/verify/{id}`
re-screens the stored inputs and compares. The first build of R010 and R011
included the graph's own measurements in the hit — how many accounts,
transfers and transactions the snapshot held — because that seemed like
useful context for the analyst reading it.

**Decision.** Hashed evidence contains only facts about the hit itself: the
accounts, amounts, counts and timestamps that made the rule fire. Anything
describing the *run* — how much data the run happened to see — is reported
on `ScreeningResult.network_scope`, outside the hash. Where scope matters
for interpretation, the hit carries a constant note (`SCOPE_NOTE`) stating
the limit in words, which is information without being a measurement.

**Rejected.** Keeping the counts in the hit and excluding them from the hash
by a field allowlist.

**Why.** The graph grows as transactions arrive. With the counts inside the
hash, replaying a *correctly reproduced* alert reported `reproducible:
false`, because evidence that had always been right now hashed differently.
The failure is severe out of proportion to its cause: reproducibility is the
single claim the whole audit chain rests on, and three harmless-looking
numbers broke it silently — the alert still looked fine, only the replay
disagreed.

An allowlist was rejected because it moves the invariant away from the thing
it protects. The next rule author adds a field and has to remember a list in
another module. Keeping hashed evidence free of run-scoped values makes the
property local to the rule: a hit depends on what the hit saw, and on nothing
the database has grown to since.

**Cost accepted.** The analyst reading a single alert does not see the graph's
size in the evidence table; it is on the screening result, one level up. A
unit test grows the graph around an existing alert and asserts the evidence
does not move, so the property fails loudly rather than at replay time.

---

## ADR-021 · A tuning recommendation is evidence, never a change

**Status.** Accepted.

**Decision.** The disposition feedback loop produces a stored recommendation
with its basis and its would-have-been effect attached. Applying it calls the
same `propose_update` path as a threshold typed by hand, so the change is
staged for a compliance officer under maker-checker and audited as a rule
change. There is no flag, confidence level or shadow mode by which a proposed
value becomes an in-force value.

**Rejected.** Auto-apply above a confidence threshold; auto-apply for
"tightening only" changes; a scheduled job that regenerates and applies.

**Why.** The project's one load-bearing claim is that rules decide and the
model only writes. A tuner that moved a threshold on its own would be a second
decision-maker, and the first question asked about an alert that was *not*
raised is who chose the number that suppressed it. "A statistical procedure
chose it, on evidence from ninety days of verdicts" is a worse answer than a
name and a timestamp, even though it is more precise.

Auto-applying tightenings was the tempting middle position and was rejected
for the same reason: a tightening raises more alerts, which costs analyst
hours that nobody budgeted, and the direction of a change does not determine
who is accountable for it.

**Cost accepted.** Nothing improves while the queue of recommendations is
ignored. That is made visible rather than solved —
`aml_tuning_recommendations_open` is exposed as a gauge and the
`TuningRecommendationsUndecided` rule fires at info severity after a week, so
an untouched recommendation reads as a backlog rather than as a quiet
success.

---

## ADR-022 · Each rule declares which of its parameters its evidence can be measured against

**Status.** Accepted.

**Decision.** A rule template carries `tuning_observations`: for each tunable
parameter that can be reasoned about statistically, the key in the hit's
evidence it is compared against and the direction of the comparison
(`AT_OR_ABOVE`, `ABOVE`, `AT_OR_BELOW`). A rule with nothing measurable
declares nothing, and the recommender refuses with
`no_observable_parameter` rather than inventing a figure.

**Rejected.** Inferring the pairing by name similarity between parameter and
evidence key; a lookup table in the tuning module; proposing a value for every
numeric parameter regardless of whether the evidence supports one.

**Why.** The pairing is knowledge the rule author has and nobody else does.
`ctr_threshold` happens to be compared against `amount`, but
`pep_activity_floor` is compared against `cash_moved` and
`income_mismatch_multiplier` against `ratio` — name matching gets two of
those three wrong. A table in the tuning module would be the same knowledge
stored away from the code that must keep it true, so a renamed evidence key
would break the tuner silently and at a distance; declared on the template,
the two sit four lines apart and a unit test reads every template and asserts
each declared key exists in the evidence the rule emits.

The direction matters as much as the pairing. R005 fires *strictly above* its
parameter and R010's `network_max_fan_out` is a ceiling rather than a floor.
Both are off-by-one errors in the direction that loses a detection if the
comparison is assumed.

**Cost accepted.** Adding a rule now means deciding whether its parameters are
observable, which is a judgement, not a mechanical step. R003 is the honest
case: its parameter is a list of countries, so it declares nothing, and the
console says there is nothing to tune rather than offering a statistic about
a policy decision.

## ADR-023 · A notification is written in the same transaction as the change it describes

**Status.** Accepted.

**Decision.** Nothing is ever sent from a request path. When a filing is
submitted for approval, a rule change is staged or a critical alert is
raised, the service writes a row into `notification_deliveries` through the
**caller's own session**, so the notification commits or rolls back with the
change. A worker cron job claims due rows every ten seconds with
`SELECT … FOR UPDATE SKIP LOCKED`, delivers them, and records the attempt.
Retries are classified — 5xx, 429, 408 and timeouts are transient; other 4xx
responses are permanent — and are capped at six attempts, after which the row
becomes `dead` rather than being deleted.

**Rejected.** Sending inline from the request handler; publishing to Redis
pub/sub and letting a subscriber send; a background task scheduled after
commit.

**Why.** Each of the rejected options can disagree with the database. Sending
inline couples the approval's latency, and its success, to an endpoint the
bank does not control: a receiver that hangs for thirty seconds makes
approving a filing take thirty seconds, and a receiver that is down either
fails the approval or silently loses the message. Pub/sub and post-commit
tasks both lose the message if the process dies in the gap between the commit
and the publish — the window is small and the loss is exactly the one that
matters, because the events chosen are the five maker-checker pauses and the
critical alert. Writing the row in the same transaction makes "this happened"
and "somebody will be told" one atomic fact, and leaves a queue that can be
inspected, counted on `/metrics` and retried by hand.

Exactly-once delivery is not available over HTTP or SMTP, so duplicates are
made harmless instead of prevented: every row carries a unique `dedupe_key`
and is inserted with `ON CONFLICT DO NOTHING`, which makes a re-run of the
same screening window or a resubmitted filing enqueue nothing new.

**Cost accepted.** Delivery is not ordered — `SKIP LOCKED` lets a later row
overtake a retrying one — and a notification can be delivered twice if the
receiver acknowledges after the connection drops. Both are stated in the
payload's own timestamps and in the documentation rather than papered over
with a lock that would block the whole queue behind one failing endpoint.

## ADR-024 · A notification is a pointer, not a disclosure

**Status.** Accepted.

**Decision.** A delivered message carries the event name, the entity type,
its identifier, a small status detail and a link into the console. It carries
no customer name, no account number, no amount, no narrative text and no
national identifier. A unit test serialises the payload for every event and
asserts the result contains none of `account`, `customer`, `amount`, `name`,
`narrative` or `nid`. Channel secrets are encrypted at rest with Fernet under
`NOTIFICATIONS_SECRET_KEY` and are never returned by any endpoint; the
console is told only whether a secret is stored.

**Rejected.** Including the alert's evidence or the filing's figures so the
recipient can triage from the message; returning the stored secret to the
form so it can be edited in place.

**Why.** A webhook endpoint is a URL somebody typed into a form, and SMTP is
plain text relayed through infrastructure this system does not own. Both are
outside every control the application spends its effort on — RBAC, the audit
log, the fifteen-day narrative retention — so anything placed in a message
has left the compliance boundary and cannot be recalled. The triage argument
is real but it is answered by the link: one click reaches the full case
behind authentication, and the person who cannot sign in is a person who
should not have been reading the amount either.

Secrets are encrypted rather than hashed because delivery needs the original
value to sign a body or authenticate to a relay, which rules out the usual
answer. Encryption at rest is weaker than hashing and is the strongest option
the requirement allows; the key lives outside the database, so a dumped table
alone does not yield a usable credential.

**Cost accepted.** A recipient cannot judge urgency from the message itself,
so an on-call reader must open the console for every notification. That is
the intended trade: the alternative makes a mailbox a secondary store of
customer financial data, held for as long as the mail server keeps it and
searchable by everybody the mailbox is shared with.

## ADR-025 · A case file is append-only; a mistake is reversed, never erased

**Status.** Accepted.

**Decision.** Case notes and case attachments have no update endpoint and
no delete endpoint. A note is **retracted** — its text stays, struck
through in the interface, and a reverser and a reason are added — and a
document is **withdrawn**, which destroys the stored bytes and keeps the
metadata row, including the uploader, the filename, the size and the
SHA-256. Both reversals require a reason of at least ten characters,
enforced in the service and again by a `CHECK` constraint, and both are
audited under their own label. Retraction needs a supervisor; withdrawal
needs a compliance officer; writing needs only the analyst doing the work.

**Rejected.** An edit endpoint with a revision history; a soft-delete flag
on both tables; allowing the author to retract their own note.

**Why.** A compliance record that can be silently rewritten is worth less
than no record, because its existence implies a guarantee it does not
provide. Asked three years later what the institution believed on the day,
an editable note answers with what somebody believed afterwards. Keeping
the original text and marking it withdrawn answers the real question —
including when the institution got it wrong, which is the case an examiner
is most interested in.

Revision history was the near miss. It preserves the same information and
costs a second table, a diff view and a decision about which version a
filing cites. Retraction answers the question a reviewer actually asks
("was this relied on?") with one nullable triple instead, and the
asymmetry in who may reverse what is a control that a revision history
does not have: an author who can edit their own note can rewrite the
reason a case was closed.

**Cost accepted.** A typo in a note is permanent. The alternative is
either an edit path, which this ADR rejects, or a retract-and-rewrite
cycle, which is what the design intends — and which leaves both entries
visible, so the correction is part of the record rather than a replacement
for it.

## ADR-026 · Case documents are stored in PostgreSQL as `bytea`, with the limit stated as an alert

**Status.** Accepted.

**Decision.** Attachment bytes are stored in `case_attachment_blobs`, a
one-row-per-document table whose primary key *is* its foreign key into
`case_attachments`. Metadata and bytes are therefore separate tables. The
per-document cap is 5 MB, the per-case cap is 20 documents, and the total
held is exposed as `aml_case_attachment_bytes_stored`, with an alert rule
that fires at 2 GiB and says in words that the documents now belong in an
object store.

**Rejected.** S3 or MinIO with the row holding a key; `bytea` in the same
table as the metadata; a filesystem volume shared between the API and the
worker.

**Why.** At this size the database wins on the three properties that
matter for a compliance record. The document and the row that describes
it commit in one transaction, so there is no row pointing at an object
that may not exist. One backup and one restore means a case file restored
to a point in time has exactly the documents it had then; a database and a
bucket are restored separately and can disagree. And the access-control
surface is the one already being governed — RBAC, the audit chain, the
retention rules — rather than a second policy, a second log and a second
way of being left public. A shared filesystem volume loses all three and
adds a container that must not be rescheduled.

The split into two tables is not tidiness. A five-megabyte `bytea` is
stored out of line in TOAST and is not fetched unless the column is
selected — but every `SELECT *` selects it, and `SELECT *` is what an ORM
default, a repository helper and a psql session all emit. With the column
in another table, listing a case file *cannot* read twenty documents into
memory. The split also makes erasure expressible: deleting the blob row
destroys the bytes and leaves the record, where `SET content = NULL` would
have produced a row that no longer distinguishes "withdrawn" from "never
stored".

**Cost accepted.** Table size, backup size and restore time grow with the
documents, and `pg_dump` output grows with them too. The honest framing is
that this is the right trade at this scale and the wrong one at every
scale, so the point where it stops being right is a metric and an alert
rather than a paragraph nobody reads.

## ADR-027 · What the regulator said is a separate axis from the filing's status

**Status.** Accepted.

**Decision.** `filings.ack_state` is a column of its own, carrying
`awaiting`, `acknowledged`, `queried` or `rejected`, and nothing that
happens on it ever changes `filings.status`. A rejected filing stays
`submitted`. Each response is additionally a row in
`filing_acknowledgements`, an append-only correspondence log; the column
and the row are written in one transaction.

**Rejected.** Extending `FilingStatus` with `acknowledged` and
`regulator_rejected`; a single `regulator_ack_ref` text column with
conventions in it; a boolean `is_acknowledged`.

**Why.** The clearest argument is a word that appears in both
vocabularies. `FilingStatus.REJECTED` means the institution's own checker
refused a draft that never left the building — a closed, internal event.
`AcknowledgementState.REJECTED` means the regulator refused a report that
*was* transmitted — a live, unmet obligation that a replacement filing has
to answer. Those are opposite facts, and a single column would force one
to overwrite the other, destroying the record that the report reached them
at all. That record is the thing a regulator asks about first.

The append-only log exists because a regulator does not amend a letter,
they send a second one. An acknowledgement followed three weeks later by a
query is two facts, and the first is the explanation for the second. A
mutable "current response" field cannot hold that, and a correspondence
record that can be rewritten cannot answer "what did they tell us, and
when?".

**Cost accepted.** Two places now describe the same thing, so they can in
principle disagree. The containment is that the column is written in the
same transaction as the row it summarises, and it is treated as an index
over the log rather than as a second opinion about it — the chase query
reads the column through a partial index precisely so that it does not
aggregate the log for every row.

## ADR-028 · `received_at` is the regulator's date, and the deadline is stored at transmission

**Status.** Accepted.

**Decision.** Every logged response carries two timestamps:
`received_at`, typed in by whoever logs it and required rather than
defaulted, and `recorded_at`, set by the system. The response deadline
`ack_due_at` is computed once, from `FILING_ACK_SLA_DAYS` as it stands at
the moment of submission, and stored on the filing.

**Rejected.** Defaulting `received_at` to now; deriving the deadline on
read from the current setting; storing the SLA in days on the row and
adding it at query time.

**Why.** Both halves protect the same thing — that lateness is measured
against what was actually agreed, by somebody other than the party who was
late.

Defaulting the received date to the logging date would flatter every
delayed response, because the person entering it is the person who delayed
it. A letter dated the 3rd that reaches the console on the 9th was
received on the 3rd. Keeping both dates also makes a second control
weakness visible — a response logged three weeks after it arrived — which
no single timestamp can express.

Deriving the deadline from the current setting would let a configuration
change rewrite history: raise the window from five days to ten and last
month's late filings become punctual; lower it and a hundred filings
become overdue overnight. A deadline is an agreement made at a point in
time, so it is recorded as an instant rather than recomputed from a
setting. Rows that predate the feature are backfilled with a state and
deliberately **no** deadline, because a deadline nobody agreed cannot be
invented; they appear on the chase list as waiting and never as overdue.

**Cost accepted.** A genuine change of policy does not apply to filings
already in flight, so for a window after it there are two populations with
different deadlines. That is the correct behaviour and an awkward thing to
explain on a dashboard; the alert rule therefore reads the stored
deadline rather than any configured number.

## ADR-029 · R005 learns a median baseline, and the day must clear both limits

**Status.** Accepted.

**Decision.** R005 fires only when a day's transaction count exceeds
**both** an absolute floor and a learned per-account limit, computed as
`ceil(median_active_day_count × multiplier)` over a configurable look-back
window. Accounts with fewer than `VELOCITY_BASELINE_MIN_DAYS` of history
fall back to the floor alone. The basis, the median, the active-day count,
the window and the multiplier are all recorded in the evidence.

**Rejected.** A mean rather than a median; counting idle days; replacing
the absolute limit with the learned one; a standard-deviation or z-score
band; computing the baseline inside the rule.

**Why.** The mean is the trap. One 300-transaction day in ninety raises a
mean by more than three, so a handful of the very days under investigation
would raise the account's own limit until the behaviour stops looking
unusual — the rule would learn to excuse what it exists to catch. A median
does not move until half the days move, which is precisely what makes it
safe to compute over a window that contains the batch being screened.

Idle days are excluded because including them collapses every retail
baseline towards zero, at which point the learned limit is below the floor
and the feature has no effect. Ties round down (`median_low`), because a
lower limit is the more sensitive one and sensitivity is the safe
direction to round in for a detection control.

The learned limit never *replaces* the floor. A published threshold is a
regulatory position, not a statistical one; an account cannot earn the
right to exceed it by having exceeded it consistently. A standard-deviation
band was rejected for the same reason the mean was: the deviation is
inflated by the same outliers.

The snapshot is built once per run by the service and passed into the
rule as an argument, the same discipline as `as_of` and the watchlist
version — a rule that fetched its own history would be a rule whose answer
depends on when it ran. A re-posted batch is excluded from its own
baseline, because counting it twice would raise the median and **loosen**
the rule.

**Cost accepted.** An account with a genuinely rising volume is compared
against a window that lags it, so it trips while the baseline catches up;
the window length is administrable for exactly that reason. The baseline
also costs one grouped query per run, which is why the derived
`occurred_on` column and its `(account_no, occurred_on)` index exist.

## ADR-030 · A derived day column, added to a live partitioned table

**Status.** Accepted.

**Decision.** `transactions.occurred_on DATE` is derived from
`occurred_at`, maintained by a `BEFORE INSERT OR UPDATE` trigger on the
partitioned parent, never written by the application, and indexed with
`account_no`. Migration `0017` adds it in five steps: metadata-only
`ADD COLUMN`; the trigger **before** the backfill; a ctid-batched backfill
inside an autocommit block; `CHECK … NOT VALID` then `VALIDATE CONSTRAINT`;
`CREATE INDEX ON ONLY` the parent plus `CONCURRENTLY` per partition and
`ATTACH PARTITION`.

**Rejected.** Grouping on `date(occurred_at)` at query time; an expression
index on `date(occurred_at AT TIME ZONE 'UTC')`; computing the column in
the application; `SET NOT NULL`; building the index without
`CONCURRENTLY`.

**Why.** The baseline query groups by account and day over ninety days of
a partitioned table; grouping on an expression cannot use the composite
index that makes it cheap, and an expression index over a partitioned
parent has to be created per partition anyway — at which point the column
is the simpler object, and it is visible in `\d`.

Each step of the migration is chosen for the lock it avoids rather than
for brevity. The trigger exists before the backfill so that no row written
during a long backfill is missed. The backfill runs in batches outside a
single transaction so it never holds one open against vacuum. The
`NOT VALID` constraint followed by `VALIDATE` takes `SHARE UPDATE
EXCLUSIVE`, where `SET NOT NULL` would take `ACCESS EXCLUSIVE` and block
every writer for the length of a full scan. The index is attached per
partition because that is the only way to build an index across a
partitioned table without locking out writes.

**Cost accepted.** The column is redundant data, and a trigger is a second
place where behaviour lives. The containment is that the application never
writes it, a `CHECK` guarantees it is present, and a test asserts the
trigger overwrites a supplied value — so the only way it can disagree with
`occurred_at` is if somebody disables the trigger.

## ADR-031 · The partition calendar is maintained by a job, and its runway is a metric

**Status.** Accepted.

**Decision.** A daily worker job extends the monthly partition calendar,
also running at startup. Runway is defined as the number of **contiguous**
months covered from today, and two gauges publish the state: months ahead,
and the row count in the default partition.

**Rejected.** Leaving the migration's pre-created window as the plan;
relying on the `DEFAULT` partition as a safety net; measuring runway as
the furthest partition; adopting `pg_partman` at this scale.

**Why.** A pre-created window is a fuse with a delay and no alarm: once it
expires, nothing errors and no alert fires — queries simply stop pruning.
The `DEFAULT` partition is not a net either. It is invisible to partition
pruning, and while rows for a month sit in it the correct partition for
that month **cannot be attached**, so the recovery is a manual data move
rather than a `CREATE TABLE`. That is why rows in the default partition are
treated as critical rather than as a warning.

Runway is contiguity, not a maximum, because a hole in next month means
zero months of usable runway no matter how far the calendar reaches past
it — a `max()` would report eighteen while the next insert falls through.
The job also runs at startup because a month boundary crossed while the
worker was down must not leave the calendar short until the next slot, and
the first insert past the boundary does not wait for a schedule.

**Cost accepted.** A `CREATE TABLE` loop is a crude partition manager
compared with `pg_partman`, and it does not detach or archive old
partitions. Retention is a policy this project does not have, and
inventing one would be worse than naming the omission.

## ADR-032 · The audit head is signed with a key the database never holds

**Status.** Accepted.

**Decision.** A daily job signs the audit chain head — sequence, head
hash, instant and environment, canonicalised with `canonical_json` — using
an **Ed25519** private key read from a filesystem path. Checkpoints are
append-only, carry the public key and its fingerprint, and are exportable
as a self-contained file. Verification reports three independent facts:
signature validity, key trust, and whether the chain still matches.

**Rejected.** HMAC with a shared secret; the private key in an environment
variable; a foreign key from `head_sequence` to `audit_log.sequence`;
anchoring with a third-party notary or a blockchain; a single boolean
verdict; signing at worker startup.

**Why.** The chain already catches an edit from inside, but a superuser can
rewrite a row and recompute every hash after it, and the chain then
verifies perfectly against itself. What is needed is a statement the
database cannot reproduce. HMAC cannot provide one: whoever can verify can
also forge. Ed25519 gives a small, fixed-size signature with no parameters
to get wrong.

The key is configured as a **path** rather than as its own value because an
environment variable appears in process listings, crash dumps and every
debug page that prints the environment; a path discloses a location that is
already assumed. The public key is stored both on the row — so an export
verifies with no access to this system — and pinned in configuration, so a
signature made with some other key is reported as untrusted rather than
quietly accepted.

`head_sequence` is deliberately not a foreign key: a checkpoint has to keep
describing a row that has been deleted, and a foreign key would either
block the delete or cascade the evidence away. The three facts are reported
separately because collapsing them hides which one failed, and the
difference between "the chain was rewritten" and "an unknown key signed
this" is the whole content of an investigation.

Third-party anchoring was rejected on the project's standing rule that
nothing leaves the deployment: it would make the audit trail depend on an
external service being reachable and send a hash of this deployment's
activity outside it. The exportable file provides the useful half —
independent copies anybody can verify offline — with no outbound call.

**Cost accepted.** Filesystem access to the host yields the signing key,
and a checkpoint says nothing about the interval between checkpoints. Both
are stated in the feature chapter and in the gap table rather than papered
over; an HSM or a KMS is a deployment decision this project cannot
demonstrate honestly.

## ADR-033 · Login is throttled by source as well as by identity

**Status.** Accepted.

**Decision.** A second Redis counter, keyed on the request's source
address, shares one base class with the identity throttle. It is checked
**before** the Argon2id verification, has a deliberately higher ceiling,
and a successful login does not clear it.

**Rejected.** Raising the identity ceiling instead; one counter keyed on
identity-and-address; clearing the source counter on success; claiming the
control stops distributed attacks.

**Why.** Password spraying is designed around per-identity counters: one
password tried once against a thousand accounts trips no identity ceiling
at all. Only a counter that aggregates by source sees it.

The ordering is the control. Checking the source first means a spray is
refused before any password hashing happens, so it costs the server almost
nothing — and, more importantly, the swept accounts are never locked. A
source check performed *after* the identity check would let an attacker
lock out an arbitrary set of users by guessing against them, turning a
brute-force defence into a denial-of-service tool.

The ceiling is higher than the identity ceiling because an address may be
an entire office behind one NAT, and a success does not clear it because
one correct guess inside a sweep is not evidence that the sweep was
legitimate.

**Cost accepted.** A shared NAT can be locked out by one user's bad
afternoon, and a distributed botnet making one attempt per address defeats
per-address counting entirely. The limit is written into the code and the
documentation rather than implied away; closing it needs device or
behavioural signals, which this project does not have.

---

## ADR-034 · An append-only table needs a `TRUNCATE` trigger, not only a `REVOKE`

**Context.** `audit_log` and `audit_checkpoints` were defended in three
layers: a hash chain, `BEFORE UPDATE` and `BEFORE DELETE` row triggers, and
a `REVOKE UPDATE, DELETE, TRUNCATE` from the application role. Running the
attack against the live database rather than reading the claim showed the
third layer does not hold for `TRUNCATE`: the privilege belongs to the
table's owner, the application role owns these tables, and a role cannot
revoke its own privileges — revision 0001's own comment says the statement
is allowed to fail with a notice. `TRUNCATE` also fires neither row-level
trigger, because it is not a row-level operation. One statement emptied the
whole chain with no error and nothing left in the table to record it.

**Decision.** Add a statement-level `BEFORE TRUNCATE` trigger to both audit
tables, with its own function — a statement trigger has no `OLD` or `NEW`,
so the existing `forbid_audit_mutation`, which reports `OLD.sequence`,
cannot be reused.

**Rejected.** Moving the audit tables to a role that does not own them; a
`GRANT`-only application role with a separate migration owner; relying on
the signed checkpoints to make the wipe detectable after the fact.

**Why.** Separating ownership from use is the stronger answer and is where
a production deployment should end up, but it changes how every migration
runs and how the container bootstraps — a schema-ownership split is a
deployment decision, not a defect fix, and the defect needed closing now.
Relying on detection alone accepts that the trail can be destroyed as long
as somebody later notices, which is not what "append-only" claims. The
trigger binds the owner too, which is exactly the hole the `REVOKE` left.

**Cost accepted.** `DROP TABLE`, `ALTER TABLE ... DETACH`, and dropping the
trigger itself remain available to whoever holds the table: no trigger
defends against its own removal. That is why the chain head is signed with
a key the database never holds — a schema-level attack is detectable from
outside, which is the layer a trigger cannot reach. The guard also makes a
legitimate bulk purge a two-step operation, which for a table under a
five-year statutory retention is the correct friction.
