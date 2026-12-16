# Code Walkthrough · কোড ওয়াকথ্রু

**বাংলা + English · every file, every calculation, in order.**

Read this once and you can defend any line of this repository in an
interview. একবার পড়লেই যেকোনো লাইন ইন্টারভিউতে ডিফেন্ড করতে পারবেন।

---

## The one sentence that explains everything

> **Rules decide. The LLM only writes it down.**
> **রুল সিদ্ধান্ত নেয়। LLM শুধু সেটা লিখে দেয়।**

Everything below is a consequence of that sentence.

---

## 1 · Where the money math lives

**📁 `backend/src/aml_copilot/core/money.py`**

**EN** — `0.1 + 0.2 ≠ 0.3` in float. On a reporting threshold that is a
**missed regulatory filing**, not a rounding nuisance. So: PostgreSQL
`NUMERIC(20,2)` → Python `Decimal` → JSON exact *string* + integer *paisa* →
TypeScript integer paisa. A float is **rejected at the boundary**, never
quietly rounded.

**BN** — ফ্লোটে `0.1 + 0.2 ≠ 0.3`। রিপোর্টিং থ্রেশহোল্ডে এটা **মিসড ফাইলিং**,
শুধু রাউন্ডিং সমস্যা নয়। তাই পুরো চেইন exact: DB-তে `NUMERIC`, Python-এ
`Decimal`, API-তে string + পয়সা, frontend-এ integer পয়সা। ফ্লোট এলে
**boundary-তেই reject**।

```python
# money.py — the whole argument in four lines
def parse_money(value):
    if isinstance(value, float):
        raise MoneyError("float is not accepted")   # ← the guard
    return Decimal(str(value)).quantize(Decimal("0.01"), ROUND_HALF_UP)
```

> **Interview line:** "A float anywhere in the money path is a latent missed
> filing. I made it a type error instead of a code review item."

**Proof:** `backend/tests/unit/test_money.py::test_the_bug_this_prevents`

---

## 2 · Where the decision is made

**📁 `backend/src/aml_copilot/domain/rules/` — one file per rule**

```
base.py                      ← shared context, computed ONCE per account
registry.py                  ← @register_rule; /rules is generated from this
engine.py                    ← runs every rule, scores, hashes
r001_ctr_threshold.py        ← ≥ threshold cash txn        (+25, MEDIUM)
r002_structuring.py          ← band + 48h sliding window   (+45, HIGH)
r003_high_risk_jurisdiction  ← FATF country                (+40, HIGH)
r004_rapid_movement.py       ← ≥85% out within 24h         (+40, HIGH)
r005_velocity_spike.py       ← >15 txns in a day           (+25, MEDIUM)
r006_round_amounts.py        ← 4+ exact lakh multiples     (+15, LOW)
r007_income_mismatch.py      ← turnover ≥10× KYC income    (+30, MEDIUM)
```

**EN** — No LLM, no network, no database, **no wall clock**, no randomness.
Pure function of (transactions, profile, settings, `as_of`).

**BN** — এখানে LLM নেই, নেটওয়ার্ক নেই, DB নেই, **ঘড়ি নেই**, random নেই।
শুধু ইনপুট থেকে আউটপুট — তাই একই ইনপুটে সবসময় একই ফল।

### The calculations, rule by rule

| Rule | The actual math | Why that way |
|---|---|---|
| **R001** | `amount >= threshold` | `>=` not `>`. `>` misses every filing landing exactly on the limit — and a customer depositing to the limit picks a round number. |
| **R002** | two-pointer sliding window, O(n) | A calendar day is defeated by depositing at 23:00 and 01:00. The nested-loop version is O(n²) and stalls on the account you least want it to. |
| **R003** | `country in frozenset` | O(1). `frozenset` so a rule cannot mutate shared config mid-run. |
| **R004** | `moved >= credit × 0.85` | **Cross-multiplied, never divided.** `849,999.99 / 1,000,000` rounds to `0.8500` and passes an 85% test it should fail. |
| **R005** | `len(day_bucket) > limit` | Strictly greater — a day *at* the limit is within policy. |
| **R006** | `Decimal % multiple == 0` | `500000.0 % 100000.0` is not reliably `0.0` in float. |
| **R007** | `turnover / (income × months) >= 10` | **Silent when income is 0.** Unknown ≠ zero, or every incomplete KYC record becomes an infinite mismatch. |

> **Interview line:** "Every threshold has three tests: at the value, one
> **paisa** below, one above. One *taka* below would pass even with floats."

**Proof:** `backend/tests/unit/test_rules.py` — 76 tests, all boundaries.

### The DRY move that matters

**EN** — `RuleContext.build()` sorts and buckets the account **once**. Seven
rules read the same views, so "cash" and "a day" cannot mean two different
things in two rules.

**BN** — `RuleContext.build()` একবার sort ও bucket করে। সাতটা রুল একই view
পড়ে — তাই "cash" বা "একদিন" দুই রুলে দুই অর্থ হতে পারে না।

---

## 3 · Where reproducibility is guaranteed

**📁 `backend/src/aml_copilot/core/hashing.py`**

Three mechanisms. **তিনটা মেকানিজম।**

| What | Where | Why |
|---|---|---|
| `as_of` is an **argument** | `engine.py` | No rule reads the clock → last month replays exactly |
| `evidence_hash` | `hashing.sha256_hex` | SHA-256 over canonical JSON of every hit |
| `alert_id` **derived** from it | `derive_alert_id` | Re-screening unchanged activity upserts, never duplicates |

**EN** — Evidence payloads carry **zero floats**. A float's shortest-repr can
differ between platforms, so the hash would diverge where nothing changed.
`canonical_json` raises `TypeError` on a float — that guard caught a real bug
on first run.

**BN** — Evidence-এ একটাও float নেই। প্ল্যাটফর্মভেদে float-এর repr বদলায়, তখন
কিছু না বদলালেও hash বদলে যেত। `canonical_json` float পেলে throw করে — প্রথম
রানেই আসল বাগ ধরা পড়েছিল।

```bash
# Verify it yourself
POST /api/v1/screening/verify/{alert_id}   # or click "Verify replay" in the UI
```

> **Interview line:** "A `uuid4` alert id would make the *hits* reproducible
> but not the *alert*. That is enough to lose the argument under questioning."

---

## 4 · Where the LLM is allowed to act

**📁 `backend/src/aml_copilot/services/`**

```
prompts.py      ← evidence as JSON (prose carries slant; JSON has no adverbs)
narrative.py    ← orchestration + 4 degradation paths
guardrail.py    ← ★ rejects any figure not in the evidence
llm/base.py     ← retries, timeouts, JSON extraction — once, for all providers
llm/providers.py← ollama · gemini · openai · anthropic over raw HTTP
```

### The guardrail — the most defensible thing here

**EN** — Telling a model "cite only these figures" reduces invention. It does
not prevent it. A hallucinated amount in an STR is a document sent to the
regulator stating a figure that is not in the bank's records. So every
monetary figure in the draft is extracted and matched against the evidence.
Unsupported → **draft rejected**, template filed, UI says so.

**BN** — "শুধু এই সংখ্যাগুলো ব্যবহার করো" বললে invention কমে, বন্ধ হয় না। STR-এ
ভুল সংখ্যা মানে regulator-কে পাঠানো ভুল তথ্য। তাই draft-এর প্রতিটা টাকার সংখ্যা
evidence-এর সাথে মিলিয়ে দেখা হয়। না মিললে **draft বাতিল**, template যায়, UI-তে
লেখা থাকে।

### Degradation — none of these loses an alert

| Failure | Result |
|---|---|
| Model unreachable | Template from rule evidence |
| No valid JSON | Template |
| Invented a figure | Draft rejected → template |
| Wrong typology | Deterministic label from rule ids kept |

> **Interview line:** "With the model down, the system degrades from *drafted
> prose* to *structured facts* — not from working to broken. That is the
> dividend of keeping it out of the decision path."

**Proof:** `backend/tests/unit/test_narrative.py` + `test_guardrail.py`

---

## 5 · Where the data lives

**📁 `backend/alembic/versions/0001_initial_schema.py`**

```
users              customers          transactions ← PARTITIONED BY RANGE(month)
screening_runs     alerts             rule_hits    ← JSONB evidence + GIN
narratives         alert_dispositions filings      ← maker-checker CHECK
audit_log          ← APPEND-ONLY: triggers + hash chain + REVOKE
```

### The four things the ORM cannot express

1. **Monthly partitions** — index locality + retention as `DROP TABLE`.
   Bounds pinned to **UTC midnight**; the first version used the session
   timezone and filed late-month UTC rows into the next partition.
2. **Maker-checker** — `CHECK (approved_by IS NULL OR approved_by <> drafted_by)`
3. **Append-only audit** — `BEFORE UPDATE OR DELETE` triggers that raise
4. **`REVOKE UPDATE, DELETE`** from the app role

**EN** — The service layer checks maker-checker first, for a clear message.
The **constraint** is what holds against a migration, a support script or a
direct `psql` session.

**BN** — Service layer আগে চেক করে — ভালো error message-এর জন্য। কিন্তু আসল
গ্যারান্টি **constraint**: migration, script বা সোজা `psql` — কোনোটাই পার পায় না।

### The audit chain

```
row_hash(n) = sha256( content(n) || row_hash(n-1) )
```

Alter row 500 → 500 and everything after it breaks.
`make verify-audit` names the first broken sequence.

**Honest limit · সৎ সীমা:** this makes tampering **evident**, not impossible.
A DB superuser can rewrite and recompute the tail. **এটা tamper-evident, tamper-proof নয়।**

**Proof:** `backend/tests/integration/test_persistence.py::TestAuditChain`

---

## 6 · Where the money saving comes from

**📁 `backend/src/aml_copilot/services/screening.py`**

| Strategy | Model calls (16,702 txns) |
|---|---|
| One call per transaction | 16,702 |
| One call per alert | 105 |
| **HIGH+ alerts only** | **61** |

**= 99.63% fewer calls.** Measured, printed on every run as
`llm_calls_avoided`.

**EN** — The rule path costs nothing per transaction (**513,492 txn/sec**), so
the expensive component scales with *findings*, not volume. That is what makes
this deployable at a bank's transaction rate at all.

**BN** — রুল পাথে প্রতি লেনদেনের খরচ শূন্য (**৫,১৩,৪৯২ txn/sec**)। তাই দামি
অংশটা volume-এর সাথে নয়, **finding**-এর সাথে বাড়ে — এজন্যই এটা ব্যাংকের আসল
ভলিউমে চালানো সম্ভব।

Plus: narratives are cached by `evidence_hash`, so identical evidence never
pays twice. **সেই cache প্রথমে ভাঙা ছিল** — computed field serialise হচ্ছিল কিন্তু
read-এ `extra="forbid"` reject করছিল, তাই প্রতিবার miss। টেস্ট ধরেছে।

---

## 7 · Where the frontend keeps money exact

**📁 `frontend/src/shared/utils/money.ts`**

**EN** — The API sends every amount twice: exact decimal **string** for
display, integer **paisa** for arithmetic. All math is on the integer.
`parseFloat("2500000.55")` reintroduces exactly the drift the backend
eliminated, so the string is **never** parsed.

**BN** — API প্রতিটা টাকার মান দুইবার পাঠায়: দেখানোর জন্য exact string, হিসাবের
জন্য integer পয়সা। সব হিসাব integer-এ। string কখনো parse করা হয় না।

```ts
export type Paisa = number & { readonly __brand: "paisa" };  // branded
// A test asserts the schema's max amount in paisa stays inside
// Number.MAX_SAFE_INTEGER. It failed when written — that set the cap.
```

Also: `formatPaisa` uses **lakh-crore grouping** (`12,34,567`). A Bangladeshi
compliance officer reads that at a glance; `1,234,567` makes them count digits.

---

## 8 · Where the UI shows the architecture

**📁 `frontend/src/features/alerts/AlertDetailPage.tsx`**

The layout **is** the argument:

1. **Rule findings first** — the decision, with evidence, tagged
   `deterministic`, with the `evidence_hash` on display
2. **Narrative second** — badged `Model draft` / `Template` / `Draft rejected`
3. **Transactions on demand** — hundreds per alert; evidence already names
   the triggering ones

**EN** — An analyst must never transmit template text believing a model wrote
it, or vice versa. So provenance is a badge, not a footnote.

**BN** — Analyst যেন কখনো template-কে model-এর লেখা ভেবে না পাঠায় — তাই উৎসটা
badge, footnote নয়।

CTR and STR are **two separate badges**. Collapsing them causes over-filing or
under-filing — the classic error in this domain. **দুটো আলাদা badge।**

---

## 9 · Where configuration replaces code

| File | Owns |
|---|---|
| `backend/.env` | DB creds · JWT · LLM keys · **every AML threshold** · jurisdiction |
| `frontend/.env` | API URL · **all branding** — name, colours, fonts, logo, currency |
| `.env` (root) | compose ports only — **no secrets** |

**EN** — Regulatory limits move by circular. Hardcoding BDT 10,00,000 would
mean a code deploy to follow a rule change, and would make the engine
Bangladesh-only. Change `JURISDICTION`, `REGULATOR_NAME`, `CURRENCY_CODE` and
the limits → the same engine screens a different country, **including the LLM
prompts**.

**BN** — সার্কুলারে থ্রেশহোল্ড বদলায়। হার্ডকোড করলে rule change-এর জন্য code
deploy লাগত, আর ইঞ্জিন শুধু বাংলাদেশের জন্যই থাকত। তিনটা লাইন বদলালেই অন্য
দেশের জন্য চলবে — **LLM prompt সহ**।

The DB password exists in **exactly one file**: compose reads `backend/.env`
for both the API *and* the postgres container.

---

## 10 · Navigate the code in 60 seconds

```
Want to understand…              Open this
─────────────────────────────────────────────────────────────────
the whole argument               README.md
money correctness                backend/.../core/money.py
a rule's math                    backend/.../domain/rules/r00N_*.py
why a rule is written that way   the module docstring of that file
reproducibility                  backend/.../core/hashing.py
the anti-hallucination control   backend/.../services/guardrail.py
degradation paths                backend/.../services/narrative.py
the cost saving                  backend/.../services/screening.py
DB constraints & controls        backend/alembic/versions/0001_*.py
boundary tests                   backend/tests/unit/test_rules.py
DB-level controls, proven        backend/tests/integration/test_persistence.py
frontend money contract          frontend/src/shared/utils/money.ts
the UI making the point          frontend/.../alerts/AlertDetailPage.tsx
```

Every module starts with a docstring explaining **why**, not what. **প্রতিটা
ফাইলের শুরুতে "কেন" লেখা আছে, "কী" নয়।**

---

## 11 · The five answers to have ready

**Q: Why not fine-tune a model to classify suspicion?**
No labelled production data, a fine-tuned model is still non-deterministic,
and a regulator needs a traceable rule — not a weight matrix. With labels I
would use ML to **prioritise** the queue, not to replace the rules.

**Q: How do you know the rules work?**
The generator plants labelled typologies **and** boundary-adjacent benign
accounts, so precision and recall are measured, not asserted. `make bench`
prints them. Recall 1.000, precision 0.952 — and precision is not 1.000
*because* the near-miss accounts make it a real number.

**Q: How did you handle hallucination?**
Structurally, three times over. The model only ever sees that alert's
evidence. Every figure in its output is matched against that evidence and an
unsupported one rejects the draft. And it decides nothing, so a bad draft is a
drafting error an analyst catches — not a missed filing.

**Q: What would you change for production?**
Anchor the audit head hash outside the database for tamper *resistance*. Add
per-customer behavioural baselines beside the absolute velocity limit. Build
the disposition feedback loop into threshold proposals. Add OpenTelemetry
traces across API, worker and DB.

**Q: Is this a real system?**
No. A portfolio project on synthetic data. The domain modelling comes from
banking compliance work; the architecture, tests, constraints and measurements
are real and reproducible. I claim nothing about production deployment.

---

## ⚠️ Honesty rules · সততার নিয়ম

| ❌ Never say | ✅ Say instead |
|---|---|
| "Deployed at my bank" | "Portfolio project; domain modelling from my AML work" |
| "Processes 1M txns daily in production" | "513,492 txn/sec measured on my laptop — script included" |
| "99% accurate" | "Recall 1.000, precision 0.952 against injected synthetic typologies — with the limits of synthetic data" |
| "Used by compliance teams" | "Designed around the CTR/STR workflow I know from practice" |

**EN** — One exposed exaggeration destroys the credibility of every project you
show. Honest, your domain depth is already the impressive part.

**BN** — একটা ধরা-পড়া বাড়াবাড়ি আপনার সব প্রজেক্টের বিশ্বাসযোগ্যতা শেষ করে দেয়।
সৎ থাকলে আপনার domain depth-ই যথেষ্ট।

---

**MD Shifullah** · [GitHub](https://github.com/shown440) · [LinkedIn](https://www.linkedin.com/in/shown440/)
