# AML Transaction Monitoring Copilot - Engineering Guide

## Start here - এখান থেকে শুরু করুন

**বাংলা — এক মিনিটে পুরো ব্যাপারটা:** ব্যাংকের একজন বিশ্লেষক দিনে ~২০০টা
সন্দেহজনক লেনদেনের সতর্কবার্তা পড়েন, আর প্রতিটার জন্য হাতে রিপোর্ট লেখেন।
এই প্রজেক্ট সেই **লেখার কাজটা** AI দিয়ে করায় — কিন্তু **সিদ্ধান্তের কাজটা নয়**।

**English — the whole thing in one minute:** a bank analyst reads ~200
alerts a day and hand-writes a report for each. This project automates the
**writing**, and deliberately not the **deciding**.

| | |
|---|---|
| **The problem**<br>**সমস্যা** | Analysts hand-write every suspicious-activity report<br>**বাংলা:** প্রতিটা রিপোর্ট হাতে লিখতে হয় — ধীর, ক্লান্তিকর, অসামঞ্জস্যপূর্ণ |
| **The one idea**<br>**মূল ধারণা** | **Rules decide. The model only writes.**<br>**বাংলা:** **নিয়ম সিদ্ধান্ত নেয়। মডেল শুধু লেখে।** |
| **Why that matters**<br>**কেন গুরুত্বপূর্ণ** | A regulator can be shown the exact threshold. An LLM cannot be cross-examined<br>**বাংলা:** নিয়ন্ত্রককে ঠিক কোন সীমা ব্যবহার হয়েছে দেখানো যায়। "মডেল বলেছে" বলা যায় না |
| **What AI is allowed to do**<br>**AI কী করতে পারে** | Draft prose, in English and Bengali — nothing else<br>**বাংলা:** শুধু গদ্য লেখা, ইংরেজি ও বাংলায় — আর কিছুই নয় |

### The five numbers that matter - যে পাঁচটা সংখ্যা মনে রাখবেন

| Number | Meaning / মানে |
|---|---|
| **454,125 txn/sec** | Rule-engine speed<br>**বাংলা:** নিয়ম যাচাইয়ের গতি |
| **Recall 1.000 · Precision 0.966** | 528 planted cases: none missed, 18 false alarms<br>**বাংলা:** ৫২৮টা পরিকল্পিত কেসের একটাও বাদ যায়নি, ১৮টা মিথ্যা সংকেত |
| **99.63% fewer LLM calls** | Only HIGH-risk alerts reach the model<br>**বাংলা:** শুধু উচ্চ-ঝুঁকির alert মডেল পর্যন্ত যায় |
| **0.00% false rejection** | The figure-checking guardrail never blocks a correct draft<br>**বাংলা:** সঠিক খসড়া কখনো আটকায় না |
| **413 tests, 86% coverage** | 395 backend + 18 frontend<br>**বাংলা:** টেস্টের সংখ্যা ও আওতা |

### How to read this document - এই ডকুমেন্ট কীভাবে পড়বেন

**বাংলা:** পুরোটা পড়ার দরকার নেই। আপনি কী জানতে চান, সেই অনুযায়ী সরাসরি
যান — নিচের টেবিলটাই আপনার মানচিত্র।

| If you are… / আপনি যদি… | Read / পড়ুন |
|---|---|
| **Completely new to this**<br>**একদম নতুন** | [Glossary](#glossary---শব্দসংক্ষেপ-ও-পরিভাষা) → then [§20 The whole project in one read](#20-the-whole-project-in-one-read---এক-পড়াতেই-পুরো-প্রজেক্ট)<br>**বাংলা:** আগে শব্দার্থ, তারপর §২০ — এই দুটোতেই পুরো ছবি পাবেন |
| **In a hurry (10 minutes)**<br>**তাড়াহুড়োয়** | [§20.1 Summary in sixty seconds](#201-summary-in-sixty-seconds---ষাট-সেকেন্ডে-সারসংক্ষেপ) and [§20.3 The flow](#203-the-flow---প্রবাহ) |
| **A reviewer or interviewer**<br>**রিভিউয়ার বা ইন্টারভিউয়ার** | [§2 The core insight](#2-the-core-engineering-insight---মূল-সিদ্ধান্ত) → [§21 The three controls](#21-the-three-controls-in-detail---তিনটি-নিয়ন্ত্রণ---বিস্তারিত) → [§23 The honest assessment](#23-honest-assessment---gaps-defects-and-what-comes-next---সৎ-মূল্যায়ন) |
| **Building it yourself**<br>**নিজে বানাতে চান** | [§4 Step 0](#4-step-0-project-setup---প্রজেক্ট-সেটআপ) onward, in order |
| **Only interested in the AI part**<br>**শুধু AI অংশে আগ্রহী** | [§9 Narrative layer](#9-step-5-llm-narrative-and-typology-layer---llm-ন্যারেটিভ-লেয়ার) → [§19 Model benchmarks](#19-local-model-benchmarks---লোকাল-মডেল-বেঞ্চমার্ক) → [§21.2 The guardrail](#212-guardrail---the-figure-check---সংখ্যা-যাচাই) |
| **Asking who is allowed to do what**<br>**কার কী অনুমতি, জানতে** | [§22 Roles and permissions - RBAC](#22-roles-and-permissions---rbac---কে-কী-করতে-পারবে)<br>**বাংলা:** চারটা পদ, কে কী পারে, আর কীভাবে ঠেকানো হয় |
| **Wondering if it actually works**<br>**সত্যিই কাজ করে কি না, জানতে** | [§19.3 Results](#193-results---ফলাফল) and [§21.5 Every benchmark column explained](#215-every-benchmark-column-explained---বেঞ্চমার্কের-প্রতিটা-কলাম) |

> **একটা কথা মনে রাখুন / One thing to remember:** এই ডকুমেন্টের প্রতিটা
> সংখ্যা **মাপা**, দাবি করা নয়। যেখানে সীমাবদ্ধতা আছে, সেখানে সেটাও লেখা
> আছে। Every number here was measured, and every limitation is stated
> next to it.

---

> ## ⚠️ This is the original plan, not the built system
>
> The project described here has been **built and extended**. Read
> [`README.md`](README.md) for what actually exists, and
> [`docs/WALKTHROUGH.md`](docs/WALKTHROUGH.md) for a tour of the code,
> file by file.
>
> This document is kept because the reasoning in it is still correct — and
> because the differences are worth knowing.
>
> **What the build added beyond this plan**
>
> | Area | Planned here | Built |
> |---|---|---|
> | Persistence | none (roadmap item) | PostgreSQL 16, month-partitioned, 10 tables |
> | Audit | none | append-only, SHA-256 hash-chained, trigger-enforced |
> | Auth | none | JWT (JSON Web Token) + Argon2id, 4 roles, refresh rotation with reuse detection |
> | User administration | none | 9 admin endpoints; forced rotation of any password an admin has seen |
> | Workflow | none | declared state machine, maker-checker as a DB `CHECK` |
> | Frontend | none | React 18 + TypeScript strict + Ant Design 5 |
> | Guardrail | roadmap item | implemented — rejects figures absent from evidence |
> | Rule structure | one method per rule in one class | one file per rule + a registry |
> | `/rules` | hand-written list | generated from the live rules and settings |
> | Money | `float` | `Decimal` / `NUMERIC(20,2)` / integer paisa end to end |
> | Tests | ~40 | 413, with a real PostgreSQL integration suite |
>
> **Eleven bugs in the code on this page were found by the test suite during
> the build.** They are listed in [`README.md`](README.md#testing). Four worth
> naming here, because they would each have been a defect in production:
>
> 1. **`float` for money.** `amount_bdt: float` and `evidence` dicts holding
>    floats. `0.1 + 0.2 ≠ 0.3`, so a threshold comparison is unreliable and an
>    evidence hash becomes platform-dependent. Now `Decimal` throughout, with
>    floats rejected at the boundary.
> 2. **Score inflation.** `total = sum(h.score for h in hits)` sums *hits*, but
>    R001 raises one hit per breaching transaction — so four routine large cash
>    deposits scored 4 × 25 = 100 and arrived as CRITICAL. Scoring is now per
>    *rule*.
> 3. **Non-reproducible alerts.** `alert_id=uuid4()` and
>    `created_at=datetime.now()` make the rule *hits* reproducible but not the
>    *alert* — enough to lose a "deterministic replay" claim under
>    questioning. The id now derives from the evidence hash, and `as_of` is an
>    argument no rule may bypass.
> 4. **A non-reproducible dataset.** The generator seeds `random` but builds
>    timestamps from `datetime.now()`, so the "reproducible" demo portfolio
>    changes every day. It now derives every timestamp from a fixed anchor.
>
> Also: `r002_structuring` was O(n²) (now a two-pointer window),
> `r004_rapid_movement` compared a *rounded* ratio (now cross-multiplied, which
> was failing a one-paisa boundary test), and `r005_velocity` bucketed by naive
> local date (now explicit UTC, published in the evidence).

---

## সম্পূর্ণ ইমপ্লিমেন্টেশন গাইড বাংলা English

**বাংলা:** নিচে প্রজেক্টের পরিচয়পত্র — কে বানিয়েছে, কত সময় লেগেছে, খরচ কত।
লক্ষ্য করুন খরচ **শূন্য**, কারণ মডেলটা নিজের মেশিনেই চলে।

**Repo name:** `aml-transaction-copilot`
**Author:** MD Shifullah (Shaif)
**Level:** Foundation project — LLM (Large Language Model) + Structured Output + Rule Engine
**Build time:** 3–5 days
**Cost:** $0 (local Ollama) or ~$0.50 (optional cloud API)

---

# TABLE OF CONTENTS

| # | Section | বাংলা |
|---|---------|-------|
| 🚀 | [Start here - how to read this](#start-here---এখান-থেকে-শুরু-করুন) | এখান থেকে শুরু করুন |
| 📖 | [Glossary — every abbreviation](#glossary---শব্দসংক্ষেপ-ও-পরিভাষা) | শব্দসংক্ষেপ ও পরিভাষা |
| 1 | [Why This Project Wins Interviews](#1-why-this-project-wins-interviews---কেন-এই-প্রজেক্ট-কাজ-করে) | কেন এই প্রজেক্ট কাজ করে<br>**বাংলা:** বাদ পড়া filing; আর audit hash মেশিনভেদে আলাদা হয়ে যেত |
| 2 | [The Core Engineering Insight](#2-the-core-engineering-insight---মূল-সিদ্ধান্ত) | মূল সিদ্ধান্ত<br>**বাংলা:** চারটা সাধারণ নগদ জমা মিলে স্কোর CRITICAL হয়ে যেত |
| 3 | [Architecture](#3-architecture---আর্কিটেকচার) | আর্কিটেকচার |
| 4 | [Step 0: Project Setup](#4-step-0-project-setup---প্রজেক্ট-সেটআপ) | প্রজেক্ট সেটআপ<br>**বাংলা:** ডকুমেন্টে লেখা সংখ্যাগুলো প্রতিদিন বদলে যেত |
| 5 | [Step 1: Config & LLM Provider Layer](#5-step-1-config-and-llm-provider-layer---কনফিগ-ও-llm-লেয়ার) | কনফিগ ও LLM লেয়ার |
| 6 | [Step 2: Data Models (Pydantic)](#6-step-2-data-models-pydantic---ডেটা-মডেল) | ডেটা মডেল |
| 7 | [Step 3: Synthetic Data Generator](#7-step-3-synthetic-data-generator---সিনথেটিক-ডেটা-জেনারেটর) | সিনথেটিক ডেটা জেনারেটর<br>**বাংলা:** চরম অঙ্কে frontend-এর হিসাব সরে যেত |
| 8 | [Step 4: Deterministic Rule Engine](#8-step-4-deterministic-rule-engine---রুল-ইঞ্জিন) | রুল ইঞ্জিন<br>**বাংলা:** এমন একটা মোট অঙ্ক গ্রহণ করত যা আসলে কোনো লেনদেনের সাথেই মেলে না |
| 9 | [Step 5: LLM Narrative & Typology Layer](#9-step-5-llm-narrative-and-typology-layer---llm-ন্যারেটিভ-লেয়ার) | LLM ন্যারেটিভ লেয়ার<br>**বাংলা:** প্রতিটা upsert নতুন হিসেবে গোনা হতো; rule hit দুইবার ঢুকত |
| 10 | [Step 6: Orchestration Pipeline](#10-step-6-orchestration-pipeline---অর্কেস্ট্রেশন) | অর্কেস্ট্রেশন<br>**বাংলা:** LLM-এর সবচেয়ে বড় খরচ-নিয়ন্ত্রণটা নীরবে বন্ধ ছিল |
| 11 | [Step 7: FastAPI Service](#11-step-7-fastapi-service---api-সার্ভিস) | API সার্ভিস |
| 12 | [Step 8: Tests](#12-step-8-tests---টেস্ট) | টেস্ট<br>**বাংলা:** যে অনুরোধ কখনোই সফল হবে না, তাতে চার গুণ খরচ |
| 13 | [Step 9: Docker & docker-compose](#13-step-9-docker-and-docker-compose---ডকার) | ডকার<br>**বাংলা:** **`make up` ব্যর্থ হতো** — এটাই মূল অভিযোগ ছিল |
| 14 | [Step 10: GitHub Actions CI](#14-step-10-github-actions-ci---ci-পাইপলাইন) | CI পাইপলাইন<br>**বাংলা:** তারিখ লেখা আছে এমন প্রতিটা খসড়া বাতিল হতো — ঠিক এই ধরনের মিথ্যা প্রত্যাখ্যানের কারণেই নিয়ন্ত্রণ বন্ধ করে দেওয়া হয় |
| 15 | [Step 11: Deploy Free to Cloud](#15-step-11-deploy-free-to-cloud---ফ্রি-ক্লাউড-ডিপ্লয়) | ফ্রি ক্লাউড ডিপ্লয়<br>**বাংলা:** কাজ করছিল, কিন্তু দুর্ঘটনাক্রমে। একটা regression হলেই নিয়ন্ত্রণটা দ্বিভাষিক filing-এর অর্ধেকের প্রতি নীরবে অন্ধ হয়ে যেত |
| 16 | [Step 12: Benchmark & Measure](#16-step-12-benchmark-and-measure---বেঞ্চমার্ক) | বেঞ্চমার্ক<br>**বাংলা:** `.env` কখনো লোড হতো না; প্রতিটা সেটিং নীরবে ডিফল্টে নেমে যেত |
| 17 | [What to Say in Interviews](#17-what-to-say-in-interviews---ইন্টারভিউতে-কী-বলবেন) | ইন্টারভিউতে কী বলবেন<br>**বাংলা:** SQLAlchemy 2.1 ওই কৌশলটা তুলে দেওয়ায় নিজের কোড না বদলেও একটা সাধারণ reinstall-এ ৪১টা টেস্ট ভেঙেছিল। তার চেয়েও খারাপ: `noload` অলোড সম্পর্কের উত্তরে `None`/`[]` দেয় — অর্থাৎ **নীরবে ভুল উত্তর**, যা audit-এর পথে exception-এর চেয়েও খারাপ |
| 18 | [Troubleshooting](#18-troubleshooting---সমস্যা-সমাধান) | সমস্যা সমাধান<br>**বাংলা:** queue-র rule ছাঁকনি `'R002' = ANY(rule_ids)`-এ রূপ নিত, যার উত্তর PostgreSQL কেবল sequential scan দিয়েই দিতে পারে — তাই migration 0001-এ বানানো `ix_alerts_rule_ids_gin` index-টা অকেজো পড়ে ছিল। ২ লাখ সারিতে যাচাই: `= ANY` দিল Parallel Seq Scan, `@>` দিল Bitmap Index Scan। এখন `.contains()`, যা `@>`-তে রূপ নেয় — GIN সত্যিই যে operator-টা index করে |

### Added after the build - measured, not planned

| # | Section | বাংলা |
|---|---------|-------|
| 19 | [Local Model Benchmarks](#19-local-model-benchmarks---লোকাল-মডেল-বেঞ্চমার্ক) | লোকাল মডেল বেঞ্চমার্ক<br>**বাংলা:** **এটাই রিপোর্ট করা বাগ।** FastAPI annotation দেখেই ঠিক করে একটা প্যারামিটার **কী** — তাই `Any` লেখায় ওটা client-এর পাঠানো ফিল্ড হয়ে গেল: প্রতিটা সুরক্ষিত route শরীরে `response` নামে একটা ফিল্ড চাইত আর handler চলার আগেই 422 দিত। দুইটা মূল ফিচারই মরে গিয়েছিল |
| 19.1 | [How to run it yourself](#191-how-to-run-it-yourself---নিজে-কীভাবে-চালাবেন) | নিজে কীভাবে চালাবেন |
| 19.2 | [What is measured, and why](#192-what-is-measured-and-why---কী-মাপা-হয়-এবং-কেন) | কী মাপা হয় এবং কেন |
| 19.3 | [Results](#193-results---ফলাফল) | ফলাফল |
| 19.4 | [What the numbers say](#194-what-the-numbers-say---সংখ্যাগুলো-কী-বলছে) | সংখ্যাগুলো কী বলছে |
| 19.5 | [Changing the sweep from `.env`](#195-changing-the-sweep-from-env---env-থেকে-বদলানো) | `.env` থেকে বদলানো |
| 19.6 | [Choosing a model](#196-choosing-a-model---কোন-মডেল-বাছবেন) | কোন মডেল বাছবেন |
| 19.7 | [CPU vs GPU, selected from `.env`](#197-cpu-vs-gpu-selected-from-env---cpu-না-gpu---env-থেকে-নির্বাচন) | CPU না GPU — `.env` থেকে নির্বাচন |
| 20 | [The Whole Project in One Read](#20-the-whole-project-in-one-read---এক-পড়াতেই-পুরো-প্রজেক্ট) | এক পড়াতেই পুরো প্রজেক্ট<br>**বাংলা:** `scalars()` শুধু **প্রথম কলামটা** রাখে, তাই প্রতিটা সারি এল একটা খালি `str` হয়ে আর handler-এর `row._mapping` `AttributeError` দিল। যে alert-এ narrative আছে, তার প্রতিটার জন্য 500 — detail পাতাটা কখনোই খুলত না |
| 20.1 | [Summary in sixty seconds](#201-summary-in-sixty-seconds---ষাট-সেকেন্ডে-সারসংক্ষেপ) | ষাট সেকেন্ডে সারসংক্ষেপ |
| 20.2 | [Why rules decide and the model only writes](#202-why-rules-decide-and-the-model-only-writes---কেন-ai-সিদ্ধান্ত-নেয়-না) | কেন AI সিদ্ধান্ত নেয় না |
| 20.3 | [The flow](#203-the-flow---প্রবাহ) | প্রবাহ |
| 20.4 | [The business logic — all seven rules](#204-the-business-logic---all-seven-rules---সাতটি-রুল) | সাতটি রুল |
| 20.5 | [The database](#205-the-database---ডেটাবেস---erd) | ডেটাবেস — ERD |
| 20.6 | [Where every piece of code lives](#206-where-every-piece-of-code-lives---কোন-কোড-কোথায়) | কোন কোড কোথায় |
| 20.7 | [How it scales](#207-how-it-scales---স্কেল-কীভাবে-করা-হলো) | স্কেল কীভাবে করা হলো |
| 20.8 | [What a novice should take away](#208-what-a-novice-should-take-away---নতুনদের-জন্য-সারকথা) | নতুনদের জন্য সারকথা |
| 20.9 | [Run it yourself in four commands](#209-run-it-yourself-in-four-commands---চালিয়ে-দেখুন) | চালিয়ে দেখুন |
| 20.10 | [What else could be built](#2010-what-else-could-be-built---আর-কী-কী-ফিচার-যোগ-করা-যেত) | আর কী কী ফিচার যোগ করা যেত |
| 20.11 | [How it scales further](#2011-how-it-scales-further---আরও-স্কেল-কীভাবে-করা-যাবে) | আরও স্কেল কীভাবে করা যাবে |
| 21 | [The Three Controls in Detail](#21-the-three-controls-in-detail---তিনটি-নিয়ন্ত্রণ---বিস্তারিত) | তিনটি নিয়ন্ত্রণ — বিস্তারিত<br>**বাংলা:** BusyBox-এর `wget` আগে `::1` ধরে, আর nginx শোনে শুধু `0.0.0.0`-তে — তাই সাইট ঠিকঠাক চললেও probe প্রতিবার প্রত্যাখ্যাত হতো। কন্টেইনার চিরকাল "unhealthy" |
| 21.1 | [Validation — the input gate](#211-validation---the-input-gate---ইনপুট-যাচাই) | ইনপুট যাচাই |
| 21.2 | [Guardrail — the figure check](#212-guardrail---the-figure-check---সংখ্যা-যাচাই) | সংখ্যা যাচাই |
| 21.3 | [Maker-checker — the authority check](#213-maker-checker---the-authority-check---অনুমোদন-যাচাই) | অনুমোদন যাচাই |
| 21.4 | [The three together](#214-the-three-together---তিনটা-একসাথে) | তিনটা একসাথে |
| 21.5 | [Every benchmark column explained](#215-every-benchmark-column-explained---বেঞ্চমার্কের-প্রতিটা-কলাম) | বেঞ্চমার্কের প্রতিটা কলাম |
| 22 | [Roles and Permissions](#22-roles-and-permissions---rbac---কে-কী-করতে-পারবে) | কে কী করতে পারবে<br>**বাংলা:** worker `arq` চালায়, কোনো HTTP দেয় না — তাই `/health/ready`-তে probe কখনোই পাস করত না। কাজ ঠিকঠাক করেও চিরকাল "unhealthy" — আর যে অ্যালার্ম সবসময় বাজে, সেটা উপেক্ষা করতে শেখায় |
| 22.1 | [The four roles](#221-the-four-roles---চারটি-ভূমিকা) | চারটি ভূমিকা |
| 22.2 | [Who can do what](#222-who-can-do-what---কোন-পদ-কী-পারে) | কোন পদ কী পারে |
| 22.3 | [How it is enforced](#223-how-it-is-enforced---কীভাবে-কার্যকর-হয়) | কীভাবে কার্যকর হয় |
| 22.4 | [The case lifecycle, role by role](#224-the-case-lifecycle-role-by-role---কেস-কোন-পথে-এগোয়) | কেস কোন পথে এগোয় |
| 22.5 | [What RBAC here does not do](#225-what-rbac-here-does-not-do---যা-এই-rbac-করে-না) | যা এই RBAC করে না |
| 22.6 | [User administration](#226-user-administration---ব্যবহারকারী-ব্যবস্থাপনা) | ব্যবহারকারী ব্যবস্থাপনা |
| 23 | [Honest Assessment - gaps, defects, what comes next](#23-honest-assessment---gaps-defects-and-what-comes-next---সৎ-মূল্যায়ন) | সৎ মূল্যায়ন<br>**বাংলা:** `ACC-003149` থেকে `3149` বের হয়, যা ১,০০০ টাকার সীমা পেরোয়, প্রমাণে খোঁজা হয়, পাওয়া যায় না — আর **একটা সম্পূর্ণ সঠিক খসড়া বাতিল হয়ে যায়**। অ্যাকাউন্ট নম্বর `ACC-%06d` ছকে, তাই `001000` থেকে উপরের সব অ্যাকাউন্টই আক্রান্ত। ৫২৮টা alert-এ মাপা: **৭১.৪% মিথ্যা প্রত্যাখ্যান**। আগের ৩-কেসের বেঞ্চমার্কে ধরা পড়েনি শুধু এই কারণে যে ওই alert-গুলোর ক্রমিক নম্বর ছোট ছিল। এখন **০.০০%** |
| 23.1 | [The verdict in one page](#231-the-verdict-in-one-page---এক-পাতায়-রায়) | এক পাতায় রায় |
| 23.2 | [What was asked and what was delivered](#232-what-was-asked-and-what-was-delivered---যা-চাওয়া-হয়েছিল) | যা চাওয়া হয়েছিল |
| 23.3 | [Verification evidence](#233-verification-evidence---প্রতিটা-সংখ্যার-পেছনের-কমান্ড) | প্রতিটা সংখ্যার পেছনের কমান্ড |
| 23.4 | [What is genuinely strong](#234-what-is-genuinely-strong---যেগুলো-সত্যিই-শক্ত) | যেগুলো সত্যিই শক্ত |
| 23.5 | [The gaps — all thirteen](#235-the-gaps---তেরোটি-ফাঁক) | তেরোটি ফাঁক |
| 23.6 | [Improvement opportunities, ranked](#236-improvement-opportunities-ranked---উন্নতির-সুযোগ-ক্রম-অনুসারে) | উন্নতির সুযোগ ক্রম অনুসারে |
| 23.7 | [Risks for a public showcase](#237-risks-for-a-public-showcase---পাবলিক-repo-র-ঝুঁকি) | পাবলিক repo-র ঝুঁকি |
| 23.8 | [The 24 defects found during the build](#238-the-twenty-four-defects-found-during-the-build---যে-২৪টি-বাগ-ধরা-পড়েছে) | যে ২৪টি বাগ ধরা পড়েছে |
| 23.9 | [What could not be verified](#239-what-could-not-be-verified---যা-যাচাই-করা-যায়নি) | যা যাচাই করা যায়নি |
| 23.10 | [Interview readiness](#2310-interview-readiness---ইন্টারভিউয়ের-প্রস্তুতি) | ইন্টারভিউয়ের প্রস্তুতি |
| 23.11 | [Standards compliance](#2311-standards-compliance---দেওয়া-মান-কতটা-মানা-হয়েছে) | দেওয়া মান কতটা মানা হয়েছে |
| 23.12 | [Closing assessment](#2312-closing-assessment---শেষ-কথা) | শেষ কথা |

**Also read**

| Document | What it is |
|---|---|
| [`README.md`](README.md) | The project's README — what actually exists |
| [`docs/WALKTHROUGH.md`](docs/WALKTHROUGH.md) | Code tour in English, file by file |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | 12 ADRs, each with the cost accepted |
| [`docs/standards/DEVIATIONS.md`](docs/standards/DEVIATIONS.md) | Where the code departs from the backend standard<br>**বাংলা:** কোড কোথায় দেওয়া backend স্ট্যান্ডার্ড থেকে সরেছে, আর কেন |

---

---

# Glossary - শব্দসংক্ষেপ ও পরিভাষা

**বাংলা:** এই ডকুমেন্টে ব্যবহৃত প্রতিটা সংক্ষিপ্ত রূপ এখানে একবারে আছে। নিচের
যেকোনো অধ্যায়ে আটকে গেলে এখানে ফিরে আসুন।

**English:** Every abbreviation used in this guide, in one place. The
regulatory terms come first because they are the ones that actually block
a reader — the technical ones are mostly guessable.

### Regulatory and AML domain - নিয়ন্ত্রক ও AML পরিভাষা

| Term | Full form | অর্থ (সংক্ষেপে) |
|---|---|---|
| **AML** | Anti-Money Laundering | মানি লন্ডারিং প্রতিরোধ |
| **STR** | **Suspicious Transaction Report** | সন্দেহজনক লেনদেন রিপোর্ট — ব্যাংক সন্দেহ হলে নিয়ন্ত্রককে পাঠায়। **বিচারভিত্তিক** |
| **CTR** | **Cash Transaction Report** | নগদ লেনদেন রিপোর্ট — থ্রেশহোল্ড (৳১০ লক্ষ) ছাড়ালেই **বাধ্যতামূলক**, সন্দেহ লাগে না |
| **BFIU** | Bangladesh Financial Intelligence Unit | বাংলাদেশ ব্যাংকের অধীন নিয়ন্ত্রক সংস্থা — STR/CTR এখানেই জমা হয় |
| **KYC** | Know Your Customer | গ্রাহক পরিচিতি যাচাই |
| **PEP** | Politically Exposed Person | রাজনৈতিকভাবে প্রভাবশালী ব্যক্তি — উচ্চ ঝুঁকি |
| **BDT** | Bangladeshi Taka (৳) | বাংলাদেশি টাকা |
| **NID** | National ID | জাতীয় পরিচয়পত্র |
| **TXN** | Transaction | লেনদেন |
| **Typology** | — | সন্দেহজনক আচরণের *ধরন* (structuring, layering ইত্যাদি) |
| **Structuring / Smurfing** | — | রিপোর্টিং থ্রেশহোল্ড এড়াতে বড় অঙ্ককে ছোট ছোট ভাগে ভেঙে লেনদেন |
| **Layering** | — | উৎস ঢাকতে টাকা বহু অ্যাকাউন্টে ঘোরানো |
| **Pass-through** | — | টাকা ঢুকেই দ্রুত বেরিয়ে যাওয়া (অ্যাকাউন্ট শুধু "নালী") |
| **Maker-checker** | — | যে ড্রাফট করে সে-ই অনুমোদন করতে পারে না — দুইজন লাগবেই |
| **Disposition** | — | অ্যালার্টে বিশ্লেষকের চূড়ান্ত সিদ্ধান্ত |
| **False positive** | — | অ্যালার্ট উঠেছে কিন্তু আসলে সন্দেহজনক নয় |

> **STR বনাম CTR — পার্থক্যটা এই প্রজেক্টের কেন্দ্রে / The one distinction that matters:**
> **CTR** is *mandatory and mechanical* — cross the threshold, file it, no
> judgement involved. **STR** is *judgement* — someone must believe the
> activity is suspicious. They are tracked as two independent flags with a
> database `CHECK` constraint, because an alert can require one, both, or
> neither.

### Technical - কারিগরি

| Term | Full form | অর্থ (সংক্ষেপে) |
|---|---|---|
| **LLM** | Large Language Model | বড় ভাষা মডেল — এখানে শুধু *গদ্য লেখে*, সিদ্ধান্ত নেয় না |
| **API** | Application Programming Interface | সফটওয়্যার-এ-সফটওয়্যার ইন্টারফেস |
| **RBAC** | Role-Based Access Control | ভূমিকাভিত্তিক অনুমতি (analyst / supervisor / admin) |
| **JWT** | JSON Web Token | সাইন করা লগইন টোকেন |
| **ORM** | Object-Relational Mapping | পাইথন অবজেক্ট ↔ ডেটাবেস টেবিল |
| **JSON / JSONB** | JavaScript Object Notation (B = binary) | ডেটা ফরম্যাট; `JSONB` = PostgreSQL-এর ইনডেক্সযোগ্য বাইনারি রূপ |
| **GIN** | Generalized Inverted Index | PostgreSQL ইনডেক্স — অ্যারে/JSONB-র ভিতরে খোঁজার জন্য |
| **PK / FK** | Primary Key / Foreign Key | মূল চাবি / বহিঃচাবি |
| **UTC** | Coordinated Universal Time | আদর্শ সময় অঞ্চল — টাইমজোন বিভ্রান্তি এড়াতে সর্বত্র ব্যবহৃত |
| **CI** | Continuous Integration | প্রতি পুশে স্বয়ংক্রিয় টেস্ট/লিন্ট |
| **CPU / GPU** | Central / Graphics Processing Unit | মডেল কোথায় চলবে (§19.7) |
| **VRAM** | Video RAM | GPU-র নিজস্ব মেমোরি |
| **CUDA** | Compute Unified Device Architecture | NVIDIA GPU কম্পিউট প্ল্যাটফর্ম |
| **Metal** | — | Apple Silicon-এর GPU API |
| **DRY** | Don't Repeat Yourself | একই কোড দুইবার নয় |
| **ADR** | Architecture Decision Record | স্থাপত্য সিদ্ধান্তের লিখিত নথি |
| **MSW** | Mock Service Worker | ফ্রন্টএন্ড টেস্টে নকল API |
| **SLA** | Service Level Agreement | সেবার সময়সীমার প্রতিশ্রুতি |
| **NDA** | Non-Disclosure Agreement | গোপনীয়তা চুক্তি |

# 1. Why This Project Wins Interviews - কেন এই প্রজেক্ট কাজ করে

**বাংলায়:**
আপনার সাত বছরের fintech/AML অভিজ্ঞতা আছে কিন্তু NDA-র কারণে কোনো কোড দেখাতে পারেন না। এই প্রজেক্ট সেই সমস্যার সমাধান — এটি **সম্পূর্ণ সিনথেটিক ডেটা** ব্যবহার করে, তাই কোনো NDA সমস্যা নেই, কিন্তু আপনার domain depth স্পষ্টভাবে দেখা যায়।

আরও গুরুত্বপূর্ণ: বেশিরভাগ junior candidate "ChatGPT wrapper" বানায় — একটা prompt, একটা response। এই প্রজেক্ট দেখায় আপনি বোঝেন **LLM (Large Language Model) কোথায় ব্যবহার করা উচিত আর কোথায় নয়** — যেটা senior engineer-এর চিহ্ন।

**English:**
You have seven years of fintech/AML experience but cannot show code due to NDA. This project solves that: it runs on **100% synthetic data**, so there is no NDA exposure, yet your domain depth is unmistakable.

More importantly: most junior candidates build a "ChatGPT wrapper" — one prompt, one response. This project demonstrates that you understand **where an LLM belongs and where it does not** — which is the mark of a senior engineer.

**বাংলা:** এটাই আসল কথা। বেশিরভাগ junior প্রার্থী বানান একটা "ChatGPT wrapper" —
একটা prompt, একটা উত্তর। এই প্রজেক্ট দেখায় যে আপনি জানেন **LLM কোথায় বসে আর
কোথায় বসে না** — আর এই বোধটাই senior ইঞ্জিনিয়ারের চিহ্ন।

### What a reviewer sees in 60 seconds

**বাংলা:** একজন রিভিউয়ার এক মিনিটে কী কী দেখবেন, আর প্রজেক্টটা কীভাবে প্রতিটা
দাবি প্রমাণ করে — এই টেবিলটাই সারাংশ।

| Signal / যা দেখা হয় | How this project proves it / কীভাবে প্রমাণ হয় |
|--------|---------------------------|
| Domain expertise<br>**বিষয়ভিত্তিক দক্ষতা** | BFIU (Bangladesh Financial Intelligence Unit) thresholds, CTR/STR workflow, structuring typologies<br>**বাংলা:** বাংলাদেশের আসল নিয়ন্ত্রক সীমা, CTR/STR প্রক্রিয়া, structuring ধরন |
| Engineering judgement<br>**ইঞ্জিনিয়ারিং বিচারবুদ্ধি** | Rules decide, LLM explains — not the reverse<br>**বাংলা:** rule সিদ্ধান্ত নেয়, LLM শুধু ব্যাখ্যা লেখে — উল্টোটা নয় |
| Production thinking<br>**বাস্তব ব্যবহারের চিন্তা** | Pydantic validation, audit trail, deterministic replay<br>**বাংলা:** ইনপুট যাচাই, অডিট ট্রেইল, হুবহু পুনরাবৃত্তি |
| Testing discipline<br>**টেস্টের শৃঙ্খলা** | Rule engine has 100% deterministic test coverage<br>**বাংলা:** rule engine-এর পুরোটাই টেস্টে ঢাকা |
| DevOps capability<br>**ডেপ্লয় দক্ষতা** | Docker, CI, free cloud deploy<br>**বাংলা:** Docker, CI, বিনা খরচে ক্লাউডে ডিপ্লয় |
| Cost awareness<br>**খরচের হিসাব** | Runs at $0 locally; cloud optional<br>**বাংলা:** লোকালি চালালে খরচ শূন্য; ক্লাউড ঐচ্ছিক |

---

# 2. The Core Engineering Insight - মূল সিদ্ধান্ত

**এটাই এই প্রজেক্টের সবচেয়ে গুরুত্বপূর্ণ অংশ। ইন্টারভিউতে এটাই আপনার গল্প।**

### The naive approach what most people build

```
Transaction → LLM → "Is this suspicious?" → Decision
```

**এটা কেন ভুল / Why this fails:**

| Problem | বাংলায় | Consequence |
|---------|--------|-------------|
| Non-deterministic | একই transaction দুইবার দিলে ভিন্ন উত্তর আসতে পারে | Regulator কে কী বলবেন? |
| Not auditable | কেন flag হলো তার কোনো traceable rule নেই | Audit fail |
| Hallucination risk | LLM (Large Language Model) টাকার হিসাব ভুল করতে পারে | Wrong CTR (Cash Transaction Report) filing |
| Expensive | প্রতিটা transaction-এ API call | 1M txn/day = অসম্ভব |
| No threshold guarantee | BDT (Bangladeshi Taka) 10 lakh rule মিস করতে পারে | Regulatory breach |

### The correct architecture what you build

```
                    ┌─────────────────────────┐
Transaction ───────▶│  DETERMINISTIC RULES    │──── Decision + Rule IDs
                    │  (Python, no LLM)       │     (100% reproducible)
                    └───────────┬─────────────┘
                                │
                                │ Only for FLAGGED cases
                                ▼
                    ┌─────────────────────────┐
                    │  LLM NARRATIVE LAYER    │──── Human-readable STR draft
                    │  (explains, never       │     + typology classification
                    │   decides)              │     + Bengali translation
                    └─────────────────────────┘
```

**বাংলায় ব্যাখ্যা:**
- **Rule engine** সিদ্ধান্ত নেয়। এটা pure Python — deterministic, testable, auditable। BDT 10 lakh threshold কখনো মিস হবে না।
- **LLM** শুধু সেই সিদ্ধান্তটা মানুষের ভাষায় লেখে। STR (Suspicious Transaction Report) narrative draft বানায়, typology শনাক্ত করে, বাংলায় অনুবাদ করে।
- ফলে: **regulator-safe + 1000x cheaper + explainable**

**English:**
- The **rule engine** decides. Pure Python — deterministic, testable, auditable. The BDT 10 lakh threshold can never be missed.
- The **LLM** only writes that decision in human language: drafts the STR narrative, classifies typology, translates to Bengali.
- Result: **regulator-safe, ~1000x cheaper, fully explainable**

> **Interview line:** "I deliberately kept the LLM out of the decision path. In AML (Anti-Money Laundering), a non-deterministic classifier is a regulatory liability. The rules are the system of record; the LLM is a drafting assistant that reduces analyst writing time."
>
> **বাংলা — ইন্টারভিউতে এই লাইনটাই বলবেন:** "আমি ইচ্ছা করেই LLM-কে সিদ্ধান্তের
> পথ থেকে সরিয়ে রেখেছি। AML-এ এমন একটা classifier যেটা প্রতিবার ভিন্ন উত্তর দিতে
> পারে, সেটা নিয়ন্ত্রকের কাছে দায়। **নিয়মগুলোই নথি**; LLM শুধু খসড়া লেখার
> সহকারী, যে বিশ্লেষকের লেখার সময় কমায়।"

---

# 3. Architecture - আর্কিটেকচার

**বাংলা:** নিচের গাছটা পুরো প্রজেক্টের মানচিত্র। একটা জিনিস খেয়াল করুন —
`rules.py` ফাইলটায় **LLM-এর কোনো ছোঁয়া নেই**, আর `narrative.py` **কোনো
সিদ্ধান্ত নেয় না**। এই বিভাজনটাই পুরো ডিজাইনের ভিত্তি; বাকি সব এর ফল।

```
aml-transaction-copilot/
├── src/aml_copilot/
│   ├── __init__.py
│   ├── config.py            # Settings: provider, thresholds, env
│   ├── llm.py               # Hybrid LLM client (Ollama | Gemini | OpenAI | Anthropic)
│   ├── models.py            # Pydantic: Transaction, Alert, Narrative, Typology
│   ├── generator.py         # Synthetic transaction + typology injection
│   ├── rules.py             # Deterministic rule engine (NO LLM)
│   ├── narrative.py         # LLM narrative + typology + Bengali translation
│   ├── pipeline.py          # Orchestration: generate → rules → narrative
│   └── api.py               # FastAPI service
├── tests/
│   ├── test_rules.py        # Deterministic — must be 100% pass
│   ├── test_models.py
│   ├── test_generator.py
│   └── test_api.py
├── data/
│   └── .gitkeep
├── scripts/
│   ├── seed.py              # Generate demo dataset
│   └── benchmark.py         # Measure latency + cost
├── .env.example
├── .github/workflows/ci.yml
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml
├── README.md
└── LICENSE
```

### Data flow - ডেটা কোন পথে যায়

**বাংলা:** চারটা ধাপ, একটাই দিক — তৈরি → যাচাই → লেখা → পরিবেশন। খেয়াল করুন
ধাপ ৩-এ **শুধু চিহ্নিত alert-গুলোই** LLM পর্যন্ত যায়, সব লেনদেন নয়। এই এক
সিদ্ধান্তেই LLM কল ৯৯%-এর বেশি কমে।

```
1. GENERATE    scripts/seed.py → 5,000 synthetic transactions
                                  (with 8 known typologies injected)

2. SCREEN      rules.py → for each txn, run 7 rules
                          → Alert(rule_ids, risk_score, evidence)
                          → ~4% flag rate (realistic)

3. NARRATE     narrative.py → ONLY flagged alerts go to LLM
                              → STR draft (EN) + Bengali summary
                              → typology label + confidence

4. SERVE       api.py → POST /screen, POST /narrate, GET /alerts
```

---

# 4. Step 0: Project Setup - প্রজেক্ট সেটআপ

**বাংলা:** ফোল্ডার বানানো, virtual environment তৈরি করা, আর ইনস্টল যাচাই —
এই তিনটা কাজ। নিচের কমান্ডগুলো উপর থেকে নিচে একটার পর একটা চালালেই হবে।

```bash
# ── Create the repo ──
mkdir -p aml-transaction-copilot/src/aml_copilot
cd aml-transaction-copilot
mkdir -p tests data scripts .github/workflows

# ── Python environment ──
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# ── Verify ──
python --version                    # Need 3.11+
```

### pyproject.toml

**বাংলা:** প্যাকেজের পরিচয় আর নির্ভরতার তালিকা — কোন লাইব্রেরি কোন ভার্সনে লাগবে, সেটা এখানে বাঁধা। `[local]`, `[cloud]`, `[dev]` আলাদা দল, যাতে শুধু যা দরকার তাই ইনস্টল হয়।

```toml
[project]
name = "aml-transaction-copilot"
version = "1.0.0"
description = "Hybrid rule-engine + LLM copilot for AML transaction monitoring"
requires-python = ">=3.11"
authors = [{name = "MD Shifullah"}]
license = {text = "MIT"}

dependencies = [
    "pydantic>=2.7",
    "pydantic-settings>=2.3",
    "fastapi>=0.111",
    "uvicorn[standard]>=0.30",
    "httpx>=0.27",
    "python-dotenv>=1.0",
    "faker>=25.0",
    "rich>=13.7",
]

[project.optional-dependencies]
# Local LLM (default, $0)
local = ["ollama>=0.3"]
# Optional cloud providers
cloud = [
    "google-generativeai>=0.7",
    "openai>=1.35",
    "anthropic>=0.30",
]
dev = [
    "pytest>=8.2",
    "pytest-asyncio>=0.23",
    "pytest-cov>=5.0",
    "ruff>=0.5",
    "mypy>=1.10",
]

[build-system]
requires = ["setuptools>=69"]
build-backend = "setuptools.build_meta"

[tool.ruff]
line-length = 100
target-version = "py311"

[tool.ruff.lint]
select = ["E", "F", "I", "N", "UP", "B", "SIM"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-v --cov=src/aml_copilot --cov-report=term-missing"

[tool.mypy]
python_version = "3.11"
strict = true
ignore_missing_imports = true
```

```bash
# ── Install ──
pip install -e ".[local,dev]"

# Optional: add cloud providers later
# pip install -e ".[local,cloud,dev]"
```

### .env.example

**বাংলা:** আসল `.env` কখনো git-এ যায় না — এটা তার **নমুনা**। প্রতিটা সেটিং এখানে ফাঁকা বা নিরাপদ মান নিয়ে বসে আছে, যাতে নতুন কেউ `make env` চালিয়েই শুরু করতে পারে।

```bash
# ───────────────────────────────────────────────
# LLM PROVIDER — "ollama" (default, free, local)
#                "gemini" | "openai" | "anthropic"
# ───────────────────────────────────────────────
LLM_PROVIDER=ollama
OLLAMA_MODEL=llama3.1:8b
OLLAMA_HOST=http://localhost:11434

# Cloud (optional — leave blank for $0 operation)
GEMINI_API_KEY=
OPENAI_API_KEY=
ANTHROPIC_API_KEY=

# ───────────────────────────────────────────────
# AML THRESHOLDS (BFIU Bangladesh defaults)
# ───────────────────────────────────────────────
CTR_THRESHOLD_BDT=1000000          # 10 lakh — cash transaction report
STRUCTURING_WINDOW_HOURS=48
STRUCTURING_MIN_COUNT=3
STRUCTURING_BAND_PCT=0.20          # within 20% below CTR threshold
VELOCITY_MAX_TXN_PER_DAY=15
HIGH_RISK_COUNTRIES=IR,KP,MM,AF,SY

APP_ENV=development
LOG_LEVEL=INFO
```

```bash
cp .env.example .env
```

### .gitignore

**বাংলা:** কোন ফাইলগুলো git-এ **ঢুকবে না** তার তালিকা। সবচেয়ে গুরুত্বপূর্ণ লাইনটা `.env` — গোপন চাবি একবার git-এ ঢুকে গেলে ইতিহাস থেকে মোছা কঠিন।

```
.venv/
__pycache__/
*.pyc
.env
.pytest_cache/
.coverage
htmlcov/
data/*.json
data/*.db
.ruff_cache/
.mypy_cache/
```

---

# 5. Step 1: Config and LLM Provider Layer - কনফিগ ও LLM লেয়ার

## src - aml_copilot - config.py

**কী করে:** সব setting একজায়গায়। Environment variable থেকে পড়ে, type-validated।
**Why it matters:** Hardcoded threshold মানে production-এ change করতে redeploy লাগবে। এটা config-driven।

```python
"""Central configuration — all settings validated at startup."""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment / .env file.

    Every AML threshold is configurable because regulatory limits change.
    Hardcoding BDT 10,00,000 would mean a code deploy for a circular update.
    """

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # ── LLM provider ──
    llm_provider: str = "ollama"
    ollama_model: str = "llama3.1:8b"
    ollama_host: str = "http://localhost:11434"
    gemini_api_key: str = ""
    openai_api_key: str = ""
    anthropic_api_key: str = ""

    # ── AML thresholds (BFIU defaults) ──
    ctr_threshold_bdt: int = 1_000_000
    structuring_window_hours: int = 48
    structuring_min_count: int = 3
    structuring_band_pct: float = 0.20
    velocity_max_txn_per_day: int = 15
    high_risk_countries: str = "IR,KP,MM,AF,SY"

    # ── App ──
    app_env: str = "development"
    log_level: str = "INFO"

    @property
    def high_risk_country_set(self) -> set[str]:
        """Parse the comma-separated country list into a set for O(1) lookup."""
        return {c.strip().upper() for c in self.high_risk_countries.split(",") if c.strip()}

    @property
    def structuring_floor_bdt(self) -> float:
        """Lower bound of the 'just under CTR' band.

        Structuring = deliberately keeping each deposit just below the
        reporting threshold. We look for amounts in
        [threshold * (1 - band), threshold).
        """
        return self.ctr_threshold_bdt * (1 - self.structuring_band_pct)


@lru_cache
def get_settings() -> Settings:
    """Cached singleton — parsed once per process."""
    return Settings()
```

## src - aml_copilot - llm.py

**কী করে:** এক interface, চার provider। Local (free) default, cloud optional।
**Why it matters:** Reviewer দেখবে আপনি vendor lock-in এড়িয়েছেন — architecture maturity-র চিহ্ন।

```python
"""Hybrid LLM client — one interface, four providers.

Design goal: the application code never knows which provider is active.
Switching from local Ollama to a cloud API is a single env var change,
with no code modification. This is deliberate: it lets a reviewer run
the project at zero cost, while proving the code is production-portable.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from .config import get_settings

log = logging.getLogger(__name__)


class LLMError(RuntimeError):
    """Raised when the provider is unreachable or misconfigured."""


class LLMClient:
    """Provider-agnostic chat client.

    Supported providers:
        ollama     — local, free, private (DEFAULT)
        gemini     — Google AI Studio free tier
        openai     — paid
        anthropic  — paid

    Only two methods are needed by the rest of the app:
        complete()      → plain text
        complete_json() → validated dict
    """

    def __init__(self, provider: str | None = None) -> None:
        s = get_settings()
        self.provider = (provider or s.llm_provider).lower()
        self.settings = s
        self._client: Any = None
        self._init_provider()

    # ── Provider initialisation ──────────────────────────────────

    def _init_provider(self) -> None:
        if self.provider == "ollama":
            try:
                import ollama
            except ImportError as e:
                raise LLMError("pip install ollama") from e
            self._client = ollama.Client(host=self.settings.ollama_host)
            self.model = self.settings.ollama_model

        elif self.provider == "gemini":
            if not self.settings.gemini_api_key:
                raise LLMError("GEMINI_API_KEY not set in .env")
            import google.generativeai as genai
            genai.configure(api_key=self.settings.gemini_api_key)
            self._client = genai
            self.model = "gemini-1.5-flash"

        elif self.provider == "openai":
            if not self.settings.openai_api_key:
                raise LLMError("OPENAI_API_KEY not set in .env")
            from openai import OpenAI
            self._client = OpenAI(api_key=self.settings.openai_api_key)
            self.model = "gpt-4o-mini"

        elif self.provider == "anthropic":
            if not self.settings.anthropic_api_key:
                raise LLMError("ANTHROPIC_API_KEY not set in .env")
            import anthropic
            self._client = anthropic.Anthropic(api_key=self.settings.anthropic_api_key)
            self.model = "claude-3-5-haiku-20241022"

        else:
            raise LLMError(
                f"Unknown provider '{self.provider}'. "
                "Use: ollama | gemini | openai | anthropic"
            )

        log.info("LLM ready: provider=%s model=%s", self.provider, self.model)

    # ── Public API ───────────────────────────────────────────────

    def complete(
        self,
        prompt: str,
        system: str = "",
        temperature: float = 0.2,
        max_tokens: int = 1500,
    ) -> str:
        """Return plain-text completion.

        temperature defaults to 0.2: for compliance drafting we want
        consistency, not creativity.
        """
        try:
            if self.provider == "ollama":
                msgs = []
                if system:
                    msgs.append({"role": "system", "content": system})
                msgs.append({"role": "user", "content": prompt})
                r = self._client.chat(
                    model=self.model,
                    messages=msgs,
                    options={"temperature": temperature, "num_predict": max_tokens},
                )
                return r["message"]["content"].strip()

            if self.provider == "gemini":
                m = self._client.GenerativeModel(
                    self.model, system_instruction=system or None
                )
                r = m.generate_content(
                    prompt,
                    generation_config={
                        "temperature": temperature,
                        "max_output_tokens": max_tokens,
                    },
                )
                return r.text.strip()

            if self.provider == "openai":
                msgs = []
                if system:
                    msgs.append({"role": "system", "content": system})
                msgs.append({"role": "user", "content": prompt})
                r = self._client.chat.completions.create(
                    model=self.model,
                    messages=msgs,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                return (r.choices[0].message.content or "").strip()

            # anthropic
            r = self._client.messages.create(
                model=self.model,
                system=system or "",
                messages=[{"role": "user", "content": prompt}],
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return r.content[0].text.strip()

        except Exception as e:
            raise LLMError(f"{self.provider} completion failed: {e}") from e

    def complete_json(
        self, prompt: str, system: str = "", temperature: float = 0.0
    ) -> dict:
        """Return a parsed JSON object.

        LLMs frequently wrap JSON in markdown fences or add prose.
        We strip both rather than failing, because a retry costs latency.
        temperature=0.0: structured extraction should be deterministic.
        """
        guard = (
            "\n\nRespond with ONLY a valid JSON object. "
            "No markdown fences, no explanation before or after."
        )
        raw = self.complete(prompt + guard, system=system, temperature=temperature)

        # Strip markdown fences if present
        if "```" in raw:
            parts = raw.split("```")
            for part in parts:
                cleaned = part.removeprefix("json").strip()
                if cleaned.startswith("{"):
                    raw = cleaned
                    break

        # Fall back to slicing the outermost braces
        start, end = raw.find("{"), raw.rfind("}")
        if start != -1 and end > start:
            raw = raw[start : end + 1]

        try:
            return json.loads(raw)
        except json.JSONDecodeError as e:
            raise LLMError(f"Model did not return valid JSON: {raw[:300]}") from e
```

**টেস্ট করুন:**

```bash
python -c "
from src.aml_copilot.llm import LLMClient
c = LLMClient()
print(c.complete('In one sentence, what is structuring in AML?'))
"
```

---

# 6. Step 2: Data Models Pydantic - ডেটা মডেল

## src - aml_copilot - models.py

**কী করে:** প্রতিটা data structure-এর contract। Pydantic validate করে, তাই invalid data কখনো pipeline-এ ঢুকবে না।
**Why it matters:** "Fail fast at the boundary" — production system-এর মৌলিক নীতি।

```python
"""Pydantic data contracts.

Every object crossing a module boundary is a validated model, not a dict.
This means a malformed transaction is rejected at ingestion, not three
layers deep when a rule tries to compare a string to an int.
"""
from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator


class TxnType(StrEnum):
    CASH_DEPOSIT = "cash_deposit"
    CASH_WITHDRAWAL = "cash_withdrawal"
    WIRE_IN = "wire_in"
    WIRE_OUT = "wire_out"
    ATM = "atm"
    TRANSFER = "transfer"


class RiskLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class Typology(StrEnum):
    """AML typologies this system can label.

    'none' is explicit rather than null: an alert with no typology is a
    meaningful outcome (threshold breach with no pattern), not missing data.
    """
    STRUCTURING = "structuring"
    RAPID_MOVEMENT = "rapid_movement"
    HIGH_RISK_JURISDICTION = "high_risk_jurisdiction"
    ROUND_AMOUNT = "round_amount"
    DORMANT_REACTIVATION = "dormant_reactivation"
    VELOCITY_SPIKE = "velocity_spike"
    THRESHOLD_BREACH = "threshold_breach"
    NONE = "none"


class Customer(BaseModel):
    customer_id: str
    name: str
    account_opened: datetime
    kyc_risk_rating: RiskLevel = RiskLevel.LOW
    occupation: str
    declared_monthly_income_bdt: float = Field(ge=0)
    is_pep: bool = False          # Politically Exposed Person
    country: str = "BD"


class Transaction(BaseModel):
    txn_id: str
    account_no: str
    customer_id: str
    timestamp: datetime
    amount_bdt: float = Field(gt=0, description="Must be positive; direction is in txn_type")
    txn_type: TxnType
    counterparty_country: str = "BD"
    counterparty_name: str | None = None
    channel: str = "branch"
    branch_code: str = "0001"

    @field_validator("counterparty_country")
    @classmethod
    def _upper(cls, v: str) -> str:
        """Normalise at the boundary so rules never do .upper() themselves."""
        return v.strip().upper()


class RuleHit(BaseModel):
    """One rule firing, with the evidence that caused it.

    `evidence` is a dict, not a string, so it can be asserted on in tests
    and rendered in an audit UI without parsing prose.
    """
    rule_id: str
    rule_name: str
    severity: RiskLevel
    score: int = Field(ge=0, le=100)
    evidence: dict = Field(default_factory=dict)
    regulation_ref: str = ""


class Alert(BaseModel):
    """Output of the deterministic rule engine. No LLM involved."""
    alert_id: str
    account_no: str
    customer_id: str
    created_at: datetime
    txn_ids: list[str]
    rule_hits: list[RuleHit]
    total_score: int = Field(ge=0)
    risk_level: RiskLevel
    requires_ctr: bool = False
    requires_str: bool = False

    @property
    def rule_ids(self) -> list[str]:
        return [h.rule_id for h in self.rule_hits]


class Narrative(BaseModel):
    """Output of the LLM layer.

    Note what is NOT here: no `is_suspicious`, no `should_file`.
    The LLM never makes those calls — the Alert already did.
    """
    alert_id: str
    typology: Typology
    typology_confidence: float = Field(ge=0.0, le=1.0)
    summary_en: str
    summary_bn: str
    str_draft_en: str
    recommended_actions: list[str]
    model_used: str
    generated_at: datetime


class ScreeningResult(BaseModel):
    """Full pipeline output."""
    transactions_screened: int
    alerts_raised: int
    alerts: list[Alert]
    narratives: list[Narrative] = Field(default_factory=list)
    processing_ms: float
```

---

# 7. Step 3: Synthetic Data Generator - সিনথেটিক ডেটা জেনারেটর

## src - aml_copilot - generator.py

**কী করে:** বাস্তবসম্মত synthetic transaction বানায়, এবং **জানা typology ইনজেক্ট করে** — যাতে আপনি রুল engine যাচাই করতে পারেন।
**Why it matters:** এটা শুধু fake data নয়, এটা **labelled test fixture**। আপনি জানেন কোন account-এ structuring আছে, তাই precision/recall মাপতে পারেন। এটাই এই প্রজেক্টকে "demo" থেকে "engineered system" বানায়।

```python
"""Synthetic transaction generator with injected, labelled typologies.

Why injected typologies matter:
    Random data alone cannot validate a rule engine — you would never know
    whether a rule failed to fire or there was simply nothing to find.
    By injecting known patterns and recording ground truth, the rule engine
    becomes measurable: precision, recall, and per-rule hit rate.

All data is fabricated by Faker. No real customer data is used anywhere.
"""
from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta

from faker import Faker

from .config import get_settings
from .models import Customer, RiskLevel, Transaction, TxnType, Typology

fake = Faker()


class SyntheticDataGenerator:
    """Generates customers, clean transactions, and labelled suspicious patterns."""

    def __init__(self, seed: int = 42) -> None:
        """Fixed seed by default so the demo dataset is reproducible.

        A reviewer cloning the repo gets the exact numbers in the README.
        """
        random.seed(seed)
        Faker.seed(seed)
        self.settings = get_settings()
        self.ground_truth: dict[str, Typology] = {}  # account_no → injected typology

    # ── Customers ────────────────────────────────────────────────

    def make_customers(self, n: int = 200) -> list[Customer]:
        occupations = [
            "Garments Worker", "Small Trader", "Govt Officer", "Teacher",
            "Rice Mill Owner", "Remittance Beneficiary", "Farmer",
            "Construction Contractor", "Pharmacy Owner", "Freelancer",
        ]
        out = []
        for i in range(n):
            income = random.choice([15_000, 25_000, 40_000, 75_000, 150_000, 400_000])
            out.append(
                Customer(
                    customer_id=f"CUST{i:05d}",
                    name=fake.name(),
                    account_opened=fake.date_time_between(start_date="-6y", end_date="-1m"),
                    kyc_risk_rating=random.choices(
                        [RiskLevel.LOW, RiskLevel.MEDIUM, RiskLevel.HIGH],
                        weights=[70, 25, 5],
                    )[0],
                    occupation=random.choice(occupations),
                    declared_monthly_income_bdt=income,
                    is_pep=random.random() < 0.02,
                    country="BD",
                )
            )
        return out

    # ── Normal activity ──────────────────────────────────────────

    def make_normal_txns(
        self, customers: list[Customer], per_customer: int = 20
    ) -> list[Transaction]:
        """Benign transactions sized against declared income.

        Amounts are drawn relative to income so the dataset is internally
        coherent — a garments worker does not casually move BDT 50 lakh.
        """
        out = []
        for c in customers:
            acct = f"ACC-{c.customer_id[-6:]}"
            for _ in range(random.randint(per_customer // 2, per_customer)):
                base = c.declared_monthly_income_bdt
                amount = round(random.uniform(0.02, 0.8) * base, -2)
                out.append(
                    Transaction(
                        txn_id=f"TXN{uuid.uuid4().hex[:12].upper()}",
                        account_no=acct,
                        customer_id=c.customer_id,
                        timestamp=fake.date_time_between(start_date="-90d", end_date="now"),
                        amount_bdt=max(amount, 100),
                        txn_type=random.choices(
                            list(TxnType), weights=[25, 20, 10, 10, 20, 15]
                        )[0],
                        counterparty_country="BD",
                        channel=random.choice(["branch", "atm", "online", "agent"]),
                    )
                )
        return out

    # ── Injected typologies (labelled) ───────────────────────────

    def inject_structuring(self, customer: Customer, n_deposits: int = 4) -> list[Transaction]:
        """Several cash deposits just under the CTR threshold, within 48h.

        This is the classic evasion pattern: each deposit is individually
        unreportable, but the aggregate is not.
        """
        acct = f"ACC-{customer.customer_id[-6:]}"
        self.ground_truth[acct] = Typology.STRUCTURING
        t0 = datetime.now() - timedelta(hours=40)
        thresh = self.settings.ctr_threshold_bdt
        out = []
        for i in range(n_deposits):
            amount = round(random.uniform(thresh * 0.85, thresh * 0.98), -3)
            out.append(
                Transaction(
                    txn_id=f"TXN{uuid.uuid4().hex[:12].upper()}",
                    account_no=acct,
                    customer_id=customer.customer_id,
                    timestamp=t0 + timedelta(hours=i * 9),
                    amount_bdt=amount,
                    txn_type=TxnType.CASH_DEPOSIT,
                    counterparty_country="BD",
                    channel=random.choice(["branch", "agent"]),
                    branch_code=f"{random.randint(1, 50):04d}",  # different branches
                )
            )
        return out

    def inject_rapid_movement(self, customer: Customer) -> list[Transaction]:
        """Large credit followed by near-total withdrawal within hours.

        'Pass-through' behaviour: the account is a conduit, not a store.
        """
        acct = f"ACC-{customer.customer_id[-6:]}"
        self.ground_truth[acct] = Typology.RAPID_MOVEMENT
        t0 = datetime.now() - timedelta(days=3)
        amount = round(random.uniform(2_500_000, 8_000_000), -3)
        return [
            Transaction(
                txn_id=f"TXN{uuid.uuid4().hex[:12].upper()}",
                account_no=acct, customer_id=customer.customer_id,
                timestamp=t0, amount_bdt=amount, txn_type=TxnType.WIRE_IN,
                counterparty_country="AE", counterparty_name=fake.company(),
            ),
            Transaction(
                txn_id=f"TXN{uuid.uuid4().hex[:12].upper()}",
                account_no=acct, customer_id=customer.customer_id,
                timestamp=t0 + timedelta(hours=5),
                amount_bdt=round(amount * 0.96, -2),
                txn_type=TxnType.CASH_WITHDRAWAL, counterparty_country="BD",
            ),
        ]

    def inject_high_risk_jurisdiction(self, customer: Customer) -> list[Transaction]:
        """Wires to/from a sanctioned or high-risk country."""
        acct = f"ACC-{customer.customer_id[-6:]}"
        self.ground_truth[acct] = Typology.HIGH_RISK_JURISDICTION
        country = random.choice(sorted(self.settings.high_risk_country_set))
        return [
            Transaction(
                txn_id=f"TXN{uuid.uuid4().hex[:12].upper()}",
                account_no=acct, customer_id=customer.customer_id,
                timestamp=datetime.now() - timedelta(days=random.randint(1, 20)),
                amount_bdt=round(random.uniform(500_000, 3_000_000), -3),
                txn_type=random.choice([TxnType.WIRE_IN, TxnType.WIRE_OUT]),
                counterparty_country=country, counterparty_name=fake.company(),
            )
            for _ in range(random.randint(1, 3))
        ]

    def inject_velocity_spike(self, customer: Customer) -> list[Transaction]:
        """Abnormal transaction count in a single day."""
        acct = f"ACC-{customer.customer_id[-6:]}"
        self.ground_truth[acct] = Typology.VELOCITY_SPIKE
        day = datetime.now() - timedelta(days=5)
        n = self.settings.velocity_max_txn_per_day + random.randint(8, 20)
        return [
            Transaction(
                txn_id=f"TXN{uuid.uuid4().hex[:12].upper()}",
                account_no=acct, customer_id=customer.customer_id,
                timestamp=day + timedelta(minutes=i * 17),
                amount_bdt=round(random.uniform(20_000, 180_000), -2),
                txn_type=TxnType.TRANSFER, counterparty_country="BD",
                channel="online",
            )
            for i in range(n)
        ]

    def inject_threshold_breach(self, customer: Customer) -> list[Transaction]:
        """A single cash transaction above the CTR threshold.

        Not inherently suspicious — but mandatorily reportable.
        Included so the dataset distinguishes 'reportable' from 'suspicious'.
        """
        acct = f"ACC-{customer.customer_id[-6:]}"
        self.ground_truth[acct] = Typology.THRESHOLD_BREACH
        return [
            Transaction(
                txn_id=f"TXN{uuid.uuid4().hex[:12].upper()}",
                account_no=acct, customer_id=customer.customer_id,
                timestamp=datetime.now() - timedelta(days=2),
                amount_bdt=round(
                    random.uniform(
                        self.settings.ctr_threshold_bdt * 1.1,
                        self.settings.ctr_threshold_bdt * 4,
                    ), -3,
                ),
                txn_type=TxnType.CASH_DEPOSIT, counterparty_country="BD",
            )
        ]

    # ── Full dataset ─────────────────────────────────────────────

    def build_dataset(
        self, n_customers: int = 200, n_suspicious: int = 25
    ) -> tuple[list[Customer], list[Transaction], dict[str, Typology]]:
        """Return (customers, transactions, ground_truth).

        ground_truth maps account_no → the typology that was injected,
        which lets tests and benchmarks compute real precision/recall.
        """
        customers = self.make_customers(n_customers)
        txns = self.make_normal_txns(customers)

        injectors = [
            self.inject_structuring,
            self.inject_rapid_movement,
            self.inject_high_risk_jurisdiction,
            self.inject_velocity_spike,
            self.inject_threshold_breach,
        ]
        targets = random.sample(customers, min(n_suspicious, len(customers)))
        for i, cust in enumerate(targets):
            txns.extend(injectors[i % len(injectors)](cust))

        txns.sort(key=lambda t: t.timestamp)
        return customers, txns, dict(self.ground_truth)
```

---

# 8. Step 4: Deterministic Rule Engine - রুল ইঞ্জিন

## src - aml_copilot - rules.py

**এটা সিস্টেমের হৃদয়। কোনো LLM (Large Language Model) নেই। সম্পূর্ণ deterministic।**

```python
"""Deterministic AML rule engine — the system of record.

Design principles:
    1. NO LLM anywhere in this module. Decisions must be reproducible.
    2. Every rule returns structured evidence, not prose.
    3. Every rule carries a regulation_ref so an auditor can trace it.
    4. Scores are additive and bounded, so risk level is explainable
       as a sum of named contributions.

If this module is correct, the system is defensible to a regulator
regardless of how the LLM layer behaves.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timedelta

from .config import get_settings
from .models import Alert, RiskLevel, RuleHit, Transaction, TxnType

CASH_TYPES = {TxnType.CASH_DEPOSIT, TxnType.CASH_WITHDRAWAL}


class RuleEngine:
    """Runs all rules over an account's transaction history."""

    def __init__(self) -> None:
        self.settings = get_settings()

    # ── Individual rules ─────────────────────────────────────────

    def r001_ctr_threshold(self, txns: list[Transaction]) -> list[RuleHit]:
        """R001 — single cash transaction at or above the CTR threshold.

        Mandatory reporting, not a suspicion judgement.
        """
        hits = []
        for t in txns:
            if t.txn_type in CASH_TYPES and t.amount_bdt >= self.settings.ctr_threshold_bdt:
                hits.append(
                    RuleHit(
                        rule_id="R001",
                        rule_name="CTR Threshold Breach",
                        severity=RiskLevel.MEDIUM,
                        score=25,
                        evidence={
                            "txn_id": t.txn_id,
                            "amount_bdt": t.amount_bdt,
                            "threshold_bdt": self.settings.ctr_threshold_bdt,
                            "txn_type": t.txn_type.value,
                            "timestamp": t.timestamp.isoformat(),
                        },
                        regulation_ref="BFIU Circular — Cash Transaction Report (CTR)",
                    )
                )
        return hits

    def r002_structuring(self, txns: list[Transaction]) -> list[RuleHit]:
        """R002 — multiple cash deposits just under the threshold in a window.

        Detection: slide a window of `structuring_window_hours` over cash
        transactions whose amount falls in [floor, threshold). If the count
        in any window reaches `structuring_min_count`, the pattern fires.

        Why a sliding window rather than a calendar day: structuring is
        timed to evade, so a fixed daily bucket is trivially defeated by
        depositing at 11pm and 1am.
        """
        s = self.settings
        candidates = sorted(
            (
                t for t in txns
                if t.txn_type in CASH_TYPES
                and s.structuring_floor_bdt <= t.amount_bdt < s.ctr_threshold_bdt
            ),
            key=lambda t: t.timestamp,
        )
        if len(candidates) < s.structuring_min_count:
            return []

        window = timedelta(hours=s.structuring_window_hours)
        best: list[Transaction] = []
        for i, anchor in enumerate(candidates):
            group = [t for t in candidates[i:] if t.timestamp - anchor.timestamp <= window]
            if len(group) > len(best):
                best = group

        if len(best) < s.structuring_min_count:
            return []

        total = sum(t.amount_bdt for t in best)
        branches = {t.branch_code for t in best}
        return [
            RuleHit(
                rule_id="R002",
                rule_name="Structuring / Smurfing Pattern",
                severity=RiskLevel.HIGH,
                score=45,
                evidence={
                    "txn_count": len(best),
                    "total_bdt": total,
                    "window_hours": s.structuring_window_hours,
                    "individual_amounts": [t.amount_bdt for t in best],
                    "distinct_branches": len(branches),
                    "threshold_bdt": s.ctr_threshold_bdt,
                    "txn_ids": [t.txn_id for t in best],
                },
                regulation_ref="BFIU — Suspicious Transaction Report (STR), structuring",
            )
        ]

    def r003_high_risk_jurisdiction(self, txns: list[Transaction]) -> list[RuleHit]:
        """R003 — cross-border activity with a listed high-risk country."""
        risk_set = self.settings.high_risk_country_set
        flagged = [t for t in txns if t.counterparty_country in risk_set]
        if not flagged:
            return []
        return [
            RuleHit(
                rule_id="R003",
                rule_name="High-Risk Jurisdiction Exposure",
                severity=RiskLevel.HIGH,
                score=40,
                evidence={
                    "countries": sorted({t.counterparty_country for t in flagged}),
                    "txn_count": len(flagged),
                    "total_bdt": sum(t.amount_bdt for t in flagged),
                    "txn_ids": [t.txn_id for t in flagged],
                },
                regulation_ref="FATF high-risk and monitored jurisdictions",
            )
        ]

    def r004_rapid_movement(self, txns: list[Transaction]) -> list[RuleHit]:
        """R004 — large credit followed by near-total debit within 24h.

        Threshold of 85% out: allows for fees and small residuals while
        still capturing pass-through behaviour.
        """
        credits = [t for t in txns if t.txn_type in {TxnType.WIRE_IN, TxnType.CASH_DEPOSIT}]
        debits = [t for t in txns if t.txn_type in {TxnType.WIRE_OUT, TxnType.CASH_WITHDRAWAL}]
        hits = []
        for c in credits:
            if c.amount_bdt < 500_000:
                continue
            after = [
                d for d in debits
                if 0 <= (d.timestamp - c.timestamp).total_seconds() <= 86_400
            ]
            out = sum(d.amount_bdt for d in after)
            if out >= c.amount_bdt * 0.85:
                hits.append(
                    RuleHit(
                        rule_id="R004",
                        rule_name="Rapid Movement of Funds (Pass-Through)",
                        severity=RiskLevel.HIGH,
                        score=40,
                        evidence={
                            "credit_txn_id": c.txn_id,
                            "credit_bdt": c.amount_bdt,
                            "debited_within_24h_bdt": out,
                            "outflow_ratio": round(out / c.amount_bdt, 3),
                            "debit_txn_ids": [d.txn_id for d in after],
                        },
                        regulation_ref="BFIU — STR, pass-through / layering indicator",
                    )
                )
                break  # one hit per account is enough to raise the alert
        return hits

    def r005_velocity(self, txns: list[Transaction]) -> list[RuleHit]:
        """R005 — transaction count on any single day exceeds the limit."""
        by_day: dict[str, list[Transaction]] = defaultdict(list)
        for t in txns:
            by_day[t.timestamp.date().isoformat()].append(t)

        limit = self.settings.velocity_max_txn_per_day
        worst_day, worst = max(by_day.items(), key=lambda kv: len(kv[1]), default=("", []))
        if len(worst) <= limit:
            return []
        return [
            RuleHit(
                rule_id="R005",
                rule_name="Transaction Velocity Spike",
                severity=RiskLevel.MEDIUM,
                score=25,
                evidence={
                    "date": worst_day,
                    "txn_count": len(worst),
                    "daily_limit": limit,
                    "total_bdt": sum(t.amount_bdt for t in worst),
                },
                regulation_ref="Internal — behavioural velocity monitoring",
            )
        ]

    def r006_round_amounts(self, txns: list[Transaction]) -> list[RuleHit]:
        """R006 — repeated suspiciously round large amounts.

        Legitimate commerce produces untidy numbers (invoices, taxes).
        A run of exact lakh-multiples suggests manual, artificial movement.
        """
        rounds = [
            t for t in txns
            if t.amount_bdt >= 100_000 and t.amount_bdt % 100_000 == 0
        ]
        if len(rounds) < 4:
            return []
        return [
            RuleHit(
                rule_id="R006",
                rule_name="Repeated Round-Amount Transactions",
                severity=RiskLevel.LOW,
                score=15,
                evidence={
                    "count": len(rounds),
                    "amounts": [t.amount_bdt for t in rounds][:10],
                    "total_bdt": sum(t.amount_bdt for t in rounds),
                },
                regulation_ref="Internal — artificial amount pattern",
            )
        ]

    def r007_income_mismatch(
        self, txns: list[Transaction], declared_monthly_income_bdt: float
    ) -> list[RuleHit]:
        """R007 — turnover far exceeds declared income (KYC inconsistency).

        Ratio of 10x monthly income over the observed period is the trigger;
        this is the rule most likely to need tuning per portfolio, which is
        why the multiplier is explicit in the evidence.
        """
        if declared_monthly_income_bdt <= 0 or not txns:
            return []
        span_days = max((max(t.timestamp for t in txns) - min(t.timestamp for t in txns)).days, 1)
        months = max(span_days / 30.0, 1.0)
        turnover = sum(t.amount_bdt for t in txns)
        expected = declared_monthly_income_bdt * months
        ratio = turnover / expected
        if ratio < 10:
            return []
        return [
            RuleHit(
                rule_id="R007",
                rule_name="Turnover vs Declared Income Mismatch",
                severity=RiskLevel.MEDIUM,
                score=30,
                evidence={
                    "observed_turnover_bdt": round(turnover, 2),
                    "declared_monthly_income_bdt": declared_monthly_income_bdt,
                    "period_months": round(months, 1),
                    "ratio": round(ratio, 1),
                    "multiplier_trigger": 10,
                },
                regulation_ref="BFIU — KYC / customer profile consistency",
            )
        ]

    # ── Scoring & aggregation ────────────────────────────────────

    @staticmethod
    def _risk_level(score: int) -> RiskLevel:
        """Map an additive score to a level.

        Bands are explicit constants rather than a formula so that the
        mapping can be shown to a compliance officer without explaining code.
        """
        if score >= 80:
            return RiskLevel.CRITICAL
        if score >= 50:
            return RiskLevel.HIGH
        if score >= 25:
            return RiskLevel.MEDIUM
        return RiskLevel.LOW

    def screen_account(
        self,
        account_no: str,
        customer_id: str,
        txns: list[Transaction],
        declared_monthly_income_bdt: float = 0.0,
    ) -> Alert | None:
        """Run every rule for one account. Returns None if nothing fires."""
        if not txns:
            return None

        hits: list[RuleHit] = []
        hits += self.r001_ctr_threshold(txns)
        hits += self.r002_structuring(txns)
        hits += self.r003_high_risk_jurisdiction(txns)
        hits += self.r004_rapid_movement(txns)
        hits += self.r005_velocity(txns)
        hits += self.r006_round_amounts(txns)
        hits += self.r007_income_mismatch(txns, declared_monthly_income_bdt)

        if not hits:
            return None

        total = min(sum(h.score for h in hits), 100)
        level = self._risk_level(total)
        rule_ids = {h.rule_id for h in hits}

        return Alert(
            alert_id=f"ALT{uuid.uuid4().hex[:10].upper()}",
            account_no=account_no,
            customer_id=customer_id,
            created_at=datetime.now(),
            txn_ids=[t.txn_id for t in txns],
            rule_hits=hits,
            total_score=total,
            risk_level=level,
            # CTR is a threshold fact; STR is a suspicion judgement
            requires_ctr="R001" in rule_ids,
            requires_str=level in {RiskLevel.HIGH, RiskLevel.CRITICAL},
        )

    def screen_portfolio(
        self,
        txns: list[Transaction],
        income_by_customer: dict[str, float] | None = None,
    ) -> list[Alert]:
        """Group transactions by account and screen each one."""
        income_by_customer = income_by_customer or {}
        by_account: dict[str, list[Transaction]] = defaultdict(list)
        for t in txns:
            by_account[t.account_no].append(t)

        alerts = []
        for acct, acct_txns in by_account.items():
            cust = acct_txns[0].customer_id
            alert = self.screen_account(
                acct, cust, acct_txns, income_by_customer.get(cust, 0.0)
            )
            if alert:
                alerts.append(alert)

        alerts.sort(key=lambda a: a.total_score, reverse=True)
        return alerts
```

---

# 9. Step 5: LLM Narrative and Typology Layer - LLM ন্যারেটিভ লেয়ার

## src - aml_copilot - narrative.py

**কী করে:** শুধু flagged alert নিয়ে LLM-কে দিয়ে STR (Suspicious Transaction Report) narrative draft বানায় + বাংলায় সারসংক্ষেপ।
**গুরুত্বপূর্ণ:** LLM (Large Language Model) কখনো "suspicious কি না" ঠিক করে না। সেটা rule engine আগেই ঠিক করেছে।

```python
"""LLM narrative layer — turns a deterministic Alert into readable output.

Contract with the rest of the system:
    INPUT  — an Alert that the rule engine already decided on
    OUTPUT — prose: an STR draft, a Bengali summary, a typology label

The LLM is never asked "is this suspicious?". That question is already
answered. It is asked "explain this finding to a compliance officer",
which is a writing task LLMs are genuinely good at.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime

from .llm import LLMClient, LLMError
from .models import Alert, Narrative, Typology

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a senior AML compliance analyst at a commercial bank in Bangladesh.

You write Suspicious Transaction Report (STR) narratives for submission to the
Bangladesh Financial Intelligence Unit (BFIU).

Rules you must follow:
1. You are given findings that a deterministic rule engine has ALREADY produced.
   Do not re-assess whether the activity is suspicious. Explain the findings.
2. Cite only the figures present in the evidence. Never invent amounts, dates,
   names, or account numbers.
3. Write in factual, non-accusatory regulatory language. Say "the pattern is
   consistent with" rather than "the customer is laundering money".
4. Be concise. A BFIU narrative is typically 150-250 words.
5. Where the evidence is thin, say so explicitly rather than padding.
"""


class NarrativeGenerator:
    """Generates STR drafts, Bengali summaries, and typology labels."""

    def __init__(self, provider: str | None = None) -> None:
        self.llm = LLMClient(provider)

    # ── Prompt construction ──────────────────────────────────────

    @staticmethod
    def _evidence_block(alert: Alert) -> str:
        """Render the alert as a compact, unambiguous evidence block.

        We hand the model JSON rather than prose because JSON has no
        rhetorical slant — it cannot accidentally suggest a conclusion.
        """
        lines = [
            f"ALERT ID: {alert.alert_id}",
            f"ACCOUNT: {alert.account_no}",
            f"RISK LEVEL: {alert.risk_level.value.upper()} (score {alert.total_score}/100)",
            f"CTR REQUIRED: {alert.requires_ctr}",
            f"STR REQUIRED: {alert.requires_str}",
            f"TRANSACTIONS IN SCOPE: {len(alert.txn_ids)}",
            "",
            "RULES TRIGGERED:",
        ]
        for h in alert.rule_hits:
            lines.append(
                f"  [{h.rule_id}] {h.rule_name} "
                f"(severity={h.severity.value}, score={h.score})"
            )
            lines.append(f"      regulation: {h.regulation_ref}")
            lines.append(f"      evidence: {json.dumps(h.evidence, default=str)}")
        return "\n".join(lines)

    # ── Typology classification ──────────────────────────────────

    def classify_typology(self, alert: Alert) -> tuple[Typology, float]:
        """Ask the LLM to label the dominant typology.

        Note the fallback: if the model returns anything unexpected, we
        derive the typology from the rule IDs instead. The system degrades
        to deterministic behaviour rather than failing — the LLM is an
        enhancement, never a dependency.
        """
        valid = [t.value for t in Typology]
        prompt = f"""{self._evidence_block(alert)}

Classify the DOMINANT AML typology for this alert.

Valid values: {", ".join(valid)}

Return JSON:
{{"typology": "<one of the valid values>", "confidence": <0.0-1.0>, "reason": "<one sentence>"}}"""

        try:
            data = self.llm.complete_json(prompt, system=SYSTEM_PROMPT)
            typ = Typology(data.get("typology", "none"))
            conf = float(data.get("confidence", 0.5))
            return typ, max(0.0, min(conf, 1.0))
        except (LLMError, ValueError, TypeError) as e:
            log.warning("Typology classification fell back to rules: %s", e)
            return self._typology_from_rules(alert), 1.0

    @staticmethod
    def _typology_from_rules(alert: Alert) -> Typology:
        """Deterministic fallback mapping, highest severity first."""
        ids = set(alert.rule_ids)
        for rule_id, typ in [
            ("R002", Typology.STRUCTURING),
            ("R004", Typology.RAPID_MOVEMENT),
            ("R003", Typology.HIGH_RISK_JURISDICTION),
            ("R005", Typology.VELOCITY_SPIKE),
            ("R006", Typology.ROUND_AMOUNT),
            ("R001", Typology.THRESHOLD_BREACH),
        ]:
            if rule_id in ids:
                return typ
        return Typology.NONE

    # ── Narrative generation ─────────────────────────────────────

    def generate(self, alert: Alert) -> Narrative:
        """Produce the full narrative package for one alert."""
        typ, conf = self.classify_typology(alert)
        evidence = self._evidence_block(alert)

        prompt = f"""{evidence}

IDENTIFIED TYPOLOGY: {typ.value}

Produce the following, as JSON:

{{
  "summary_en": "<2-3 sentence factual summary for the case file>",
  "summary_bn": "<the same summary in Bengali (বাংলা)>",
  "str_draft_en": "<150-250 word STR narrative suitable for BFIU submission>",
  "recommended_actions": ["<action 1>", "<action 2>", "<action 3>"]
}}

Constraints:
- Use only figures from the evidence above.
- The STR draft must state WHAT was observed, WHICH rules fired, and WHY the
  pattern warrants reporting — in that order.
- recommended_actions must be concrete operational steps (e.g. "Request source
  of funds documentation for the four cash deposits"), not generic advice.
"""
        try:
            data = self.llm.complete_json(prompt, system=SYSTEM_PROMPT, temperature=0.2)
            return Narrative(
                alert_id=alert.alert_id,
                typology=typ,
                typology_confidence=conf,
                summary_en=data.get("summary_en", "").strip(),
                summary_bn=data.get("summary_bn", "").strip(),
                str_draft_en=data.get("str_draft_en", "").strip(),
                recommended_actions=list(data.get("recommended_actions", []))[:5],
                model_used=f"{self.llm.provider}:{self.llm.model}",
                generated_at=datetime.now(),
            )
        except LLMError as e:
            log.error("Narrative generation failed for %s: %s", alert.alert_id, e)
            return self._fallback_narrative(alert, typ)

    def _fallback_narrative(self, alert: Alert, typ: Typology) -> Narrative:
        """Template narrative when the LLM is unavailable.

        The alert is still actionable without the LLM — an analyst gets the
        rules and evidence, just not the polished prose. This is the whole
        point of keeping the LLM out of the decision path.
        """
        rules = ", ".join(f"{h.rule_id} ({h.rule_name})" for h in alert.rule_hits)
        text = (
            f"Account {alert.account_no} was flagged at risk level "
            f"{alert.risk_level.value.upper()} with a score of {alert.total_score}/100. "
            f"Rules triggered: {rules}. "
            f"Transactions in scope: {len(alert.txn_ids)}. "
            f"Manual analyst review required — automated narrative unavailable."
        )
        return Narrative(
            alert_id=alert.alert_id,
            typology=typ,
            typology_confidence=1.0,
            summary_en=text,
            summary_bn=(
                f"অ্যাকাউন্ট {alert.account_no} — ঝুঁকির মাত্রা "
                f"{alert.risk_level.value.upper()}, স্কোর {alert.total_score}/100। "
                f"ম্যানুয়াল পর্যালোচনা প্রয়োজন।"
            ),
            str_draft_en=text,
            recommended_actions=["Manual analyst review", "Verify source of funds"],
            model_used="fallback:template",
            generated_at=datetime.now(),
        )
```

---

# 10. Step 6: Orchestration Pipeline - অর্কেস্ট্রেশন

## src - aml_copilot - pipeline.py

**বাংলা:** এই ফাইলটা নিজে কোনো সিদ্ধান্ত নেয় না — শুধু ধাপগুলোকে **সঠিক ক্রমে** জোড়া লাগায়: যাচাই → rule → স্কোর → (দরকার হলে) খসড়া। অর্কেস্ট্রেশন মানে এটুকুই।

```python
"""Pipeline orchestration — wires the stages together.

The key design decision visible here: narratives are generated ONLY for
alerts above a risk floor. On a realistic portfolio this reduces LLM calls
by roughly 95% versus narrating every alert, and by ~99.9% versus asking
an LLM about every transaction.
"""
from __future__ import annotations

import logging
import time

from .generator import SyntheticDataGenerator
from .models import Alert, Customer, RiskLevel, ScreeningResult, Transaction
from .narrative import NarrativeGenerator
from .rules import RuleEngine

log = logging.getLogger(__name__)

NARRATE_LEVELS = {RiskLevel.HIGH, RiskLevel.CRITICAL}


class AMLPipeline:
    """End-to-end: screen transactions, then narrate the serious alerts."""

    def __init__(self, llm_provider: str | None = None, enable_llm: bool = True) -> None:
        self.rules = RuleEngine()
        self.enable_llm = enable_llm
        self.narrator = NarrativeGenerator(llm_provider) if enable_llm else None

    def run(
        self,
        txns: list[Transaction],
        customers: list[Customer] | None = None,
        narrate: bool = True,
    ) -> ScreeningResult:
        t0 = time.perf_counter()

        income = (
            {c.customer_id: c.declared_monthly_income_bdt for c in customers}
            if customers else {}
        )

        alerts = self.rules.screen_portfolio(txns, income)
        log.info("Screened %d txns → %d alerts", len(txns), len(alerts))

        narratives = []
        if narrate and self.narrator:
            targets = [a for a in alerts if a.risk_level in NARRATE_LEVELS]
            log.info("Narrating %d/%d alerts (HIGH+ only)", len(targets), len(alerts))
            for a in targets:
                narratives.append(self.narrator.generate(a))

        return ScreeningResult(
            transactions_screened=len(txns),
            alerts_raised=len(alerts),
            alerts=alerts,
            narratives=narratives,
            processing_ms=(time.perf_counter() - t0) * 1000,
        )

    def run_demo(
        self, n_customers: int = 200, n_suspicious: int = 25, narrate: bool = True
    ) -> tuple[ScreeningResult, dict]:
        """Generate a synthetic portfolio, screen it, and score the engine.

        Returns (result, metrics) where metrics contains precision/recall
        against the injected ground truth.
        """
        gen = SyntheticDataGenerator()
        customers, txns, truth = gen.build_dataset(n_customers, n_suspicious)
        result = self.run(txns, customers, narrate=narrate)
        return result, self.evaluate(result.alerts, truth)

    @staticmethod
    def evaluate(alerts: list[Alert], ground_truth: dict[str, str]) -> dict:
        """Measure the rule engine against injected typologies.

        This is what separates a demo from an engineered system: the rule
        engine has a measurable detection rate, not just vibes.
        """
        flagged = {a.account_no for a in alerts}
        truth_accounts = set(ground_truth)

        tp = len(flagged & truth_accounts)
        fp = len(flagged - truth_accounts)
        fn = len(truth_accounts - flagged)

        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0

        return {
            "injected_suspicious": len(truth_accounts),
            "alerts_raised": len(flagged),
            "true_positives": tp,
            "false_positives": fp,
            "false_negatives": fn,
            "precision": round(precision, 3),
            "recall": round(recall, 3),
            "f1": round(f1, 3),
        }
```

## scripts - seed.py

**বাংলা:** কৃত্রিম লেনদেন বানিয়ে ডেটাবেসে ভরে, তারপর screening চালায়। **জেনে-বুঝে** কিছু সন্দেহজনক ধরন বসানো হয় — তাই পরে মাপা যায় ইঞ্জিন কয়টা ধরতে পারল।

```python
"""Generate a demo dataset and print a screening report."""
import json
import logging
from pathlib import Path

from rich.console import Console
from rich.table import Table

from src.aml_copilot.pipeline import AMLPipeline

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s — %(message)s")
console = Console()


def main() -> None:
    console.rule("[bold cyan]AML Transaction Monitoring Copilot — Demo Run")

    pipeline = AMLPipeline(enable_llm=True)
    result, metrics = pipeline.run_demo(n_customers=200, n_suspicious=25, narrate=True)

    # ── Summary ──
    console.print(f"\n[bold]Screened:[/bold] {result.transactions_screened:,} transactions")
    console.print(f"[bold]Alerts:[/bold] {result.alerts_raised}")
    console.print(f"[bold]Narratives:[/bold] {len(result.narratives)}")
    console.print(f"[bold]Time:[/bold] {result.processing_ms:.0f} ms\n")

    # ── Rule engine metrics ──
    t = Table(title="Rule Engine Performance vs Injected Ground Truth")
    t.add_column("Metric"); t.add_column("Value", justify="right")
    for k, v in metrics.items():
        t.add_row(k.replace("_", " ").title(), str(v))
    console.print(t)

    # ── Top alerts ──
    t2 = Table(title="Top 10 Alerts")
    t2.add_column("Alert"); t2.add_column("Account"); t2.add_column("Score", justify="right")
    t2.add_column("Level"); t2.add_column("Rules"); t2.add_column("CTR"); t2.add_column("STR")
    for a in result.alerts[:10]:
        t2.add_row(
            a.alert_id, a.account_no, str(a.total_score), a.risk_level.value,
            ",".join(a.rule_ids), "✓" if a.requires_ctr else "", "✓" if a.requires_str else "",
        )
    console.print(t2)

    # ── Sample narrative ──
    if result.narratives:
        n = result.narratives[0]
        console.rule("[bold green]Sample STR Draft")
        console.print(f"[bold]Typology:[/bold] {n.typology.value} "
                      f"(confidence {n.typology_confidence:.2f})")
        console.print(f"[bold]Model:[/bold] {n.model_used}\n")
        console.print(f"[bold]English:[/bold]\n{n.str_draft_en}\n")
        console.print(f"[bold]বাংলা:[/bold]\n{n.summary_bn}\n")
        console.print("[bold]Recommended actions:[/bold]")
        for i, act in enumerate(n.recommended_actions, 1):
            console.print(f"  {i}. {act}")

    # ── Persist ──
    out = Path("data/demo_result.json")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(
        {"metrics": metrics, "result": result.model_dump(mode="json")},
        indent=2, ensure_ascii=False,
    ))
    console.print(f"\n[dim]Saved → {out}[/dim]")


if __name__ == "__main__":
    main()
```

```bash
# ── Run it ──
python scripts/seed.py
```

---

# 11. Step 7: FastAPI Service - API সার্ভিস

## src - aml_copilot - api.py

**বাংলা:** বাইরের জগতের সাথে যোগাযোগের একমাত্র দরজা। এখানে কোনো ব্যবসায়িক যুক্তি নেই — অনুরোধ যাচাই করে ভেতরের স্তরে পাঠায়, উত্তর ফেরত দেয়।

```python
"""FastAPI service exposing the screening pipeline."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .config import get_settings
from .models import Alert, Customer, Narrative, ScreeningResult, Transaction
from .pipeline import AMLPipeline

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

_pipeline: AMLPipeline | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialise the pipeline once at startup, not per request.

    Building the LLM client per request would add provider handshake
    latency to every call.
    """
    global _pipeline
    s = get_settings()
    log.info("Starting AML Copilot — provider=%s", s.llm_provider)
    try:
        _pipeline = AMLPipeline(enable_llm=True)
    except Exception as e:
        log.warning("LLM unavailable, running rules-only: %s", e)
        _pipeline = AMLPipeline(enable_llm=False)
    yield
    log.info("Shutting down")


app = FastAPI(
    title="AML Transaction Monitoring Copilot",
    description=(
        "Hybrid AML screening: a deterministic rule engine makes every "
        "decision; an LLM drafts the STR narrative. All demo data is synthetic."
    ),
    version="1.0.0",
    lifespan=lifespan,
)


def pipeline() -> AMLPipeline:
    if _pipeline is None:
        raise HTTPException(503, "Pipeline not initialised")
    return _pipeline

# ── Request models ───────────────────────────────────────────────

class ScreenRequest(BaseModel):
    transactions: list[Transaction]
    customers: list[Customer] = Field(default_factory=list)
    narrate: bool = True


class DemoRequest(BaseModel):
    n_customers: int = Field(default=100, ge=10, le=2000)
    n_suspicious: int = Field(default=15, ge=1, le=200)
    narrate: bool = True

# ── Endpoints ────────────────────────────────────────────────────

@app.get("/health")
def health() -> dict:
    s = get_settings()
    return {
        "status": "ok",
        "llm_provider": s.llm_provider,
        "llm_enabled": _pipeline.enable_llm if _pipeline else False,
        "ctr_threshold_bdt": s.ctr_threshold_bdt,
    }


@app.post("/screen", response_model=ScreeningResult)
def screen(req: ScreenRequest) -> ScreeningResult:
    """Screen a batch of transactions through the rule engine."""
    if not req.transactions:
        raise HTTPException(400, "No transactions supplied")
    return pipeline().run(req.transactions, req.customers or None, narrate=req.narrate)


@app.post("/screen/rules-only", response_model=list[Alert])
def screen_rules_only(req: ScreenRequest) -> list[Alert]:
    """Rule engine only — deterministic, no LLM, no network.

    Exposed separately because this is the path a bank would run at
    volume: millions of transactions, zero inference cost.
    """
    income = {c.customer_id: c.declared_monthly_income_bdt for c in req.customers}
    return pipeline().rules.screen_portfolio(req.transactions, income)


@app.post("/narrate", response_model=Narrative)
def narrate(alert: Alert) -> Narrative:
    """Generate an STR narrative for an already-raised alert."""
    p = pipeline()
    if not p.narrator:
        raise HTTPException(503, "LLM layer disabled or unavailable")
    return p.narrator.generate(alert)


@app.post("/demo")
def demo(req: DemoRequest) -> dict:
    """Run the synthetic demo and return results plus engine metrics."""
    result, metrics = pipeline().run_demo(req.n_customers, req.n_suspicious, req.narrate)
    return {"metrics": metrics, "result": result.model_dump(mode="json")}


@app.get("/rules")
def list_rules() -> list[dict]:
    """Document every rule, so the engine is self-describing."""
    s = get_settings()
    return [
        {"rule_id": "R001", "name": "CTR Threshold Breach", "severity": "medium",
         "score": 25, "threshold": f"BDT {s.ctr_threshold_bdt:,}",
         "ref": "BFIU Cash Transaction Report"},
        {"rule_id": "R002", "name": "Structuring / Smurfing", "severity": "high",
         "score": 45, "threshold": f"{s.structuring_min_count}+ deposits in "
         f"{s.structuring_window_hours}h within {int(s.structuring_band_pct*100)}% below CTR",
         "ref": "BFIU STR — structuring"},
        {"rule_id": "R003", "name": "High-Risk Jurisdiction", "severity": "high",
         "score": 40, "threshold": f"any txn with {sorted(s.high_risk_country_set)}",
         "ref": "FATF high-risk jurisdictions"},
        {"rule_id": "R004", "name": "Rapid Movement", "severity": "high", "score": 40,
         "threshold": "≥85% of a ≥BDT 5 lakh credit withdrawn within 24h",
         "ref": "BFIU STR — layering"},
        {"rule_id": "R005", "name": "Velocity Spike", "severity": "medium", "score": 25,
         "threshold": f">{s.velocity_max_txn_per_day} txns in one day",
         "ref": "Internal behavioural monitoring"},
        {"rule_id": "R006", "name": "Round Amounts", "severity": "low", "score": 15,
         "threshold": "4+ exact lakh-multiple txns ≥BDT 1 lakh",
         "ref": "Internal artificial-amount pattern"},
        {"rule_id": "R007", "name": "Income Mismatch", "severity": "medium", "score": 30,
         "threshold": "turnover ≥10× declared income for the period",
         "ref": "BFIU KYC consistency"},
    ]
```

```bash
# ── Run the API ──
uvicorn src.aml_copilot.api:app --reload --port 8000

# Open the interactive docs
# → http://localhost:8000/docs

# Try it
curl -s localhost:8000/health | python -m json.tool
curl -s localhost:8000/rules | python -m json.tool
curl -s -X POST localhost:8000/demo \
  -H 'Content-Type: application/json' \
  -d '{"n_customers": 50, "n_suspicious": 8, "narrate": false}' | python -m json.tool
```

---

# 12. Step 8: Tests - টেস্ট

**কেন গুরুত্বপূর্ণ:** Rule engine deterministic, তাই এর test 100% pass করা উচিত। এটাই reviewer-কে বোঝায় আপনি testing বোঝেন।

## tests - test_rules.py

**বাংলা:** সবচেয়ে গুরুত্বপূর্ণ টেস্ট ফাইল। প্রতিটা সীমার **ঠিক গায়ে** পরীক্ষা করা হয় — ১০,০০,০০০ টাকায় ধরা পড়বে কিন্তু ৯,৯৯,৯৯৯-এ নয়। `>=` না `>` — এই এক অক্ষরের ভুলই নিয়ন্ত্রক সীমা লঙ্ঘন।

```python
"""Deterministic rule engine tests.

These must pass 100% of the time. No LLM, no network, no randomness.
If any of these fail, the system is not fit for a compliance context.
"""
from datetime import datetime, timedelta

import pytest

from src.aml_copilot.config import get_settings
from src.aml_copilot.models import RiskLevel, Transaction, TxnType
from src.aml_copilot.rules import RuleEngine

S = get_settings()


def txn(
    amount: float,
    ttype: TxnType = TxnType.CASH_DEPOSIT,
    hours_ago: int = 0,
    country: str = "BD",
    branch: str = "0001",
    txn_id: str | None = None,
) -> Transaction:
    """Test factory — keeps each test to its single relevant variable."""
    return Transaction(
        txn_id=txn_id or f"T{amount:.0f}-{hours_ago}-{ttype.value}",
        account_no="ACC-000001",
        customer_id="CUST00001",
        timestamp=datetime.now() - timedelta(hours=hours_ago),
        amount_bdt=amount,
        txn_type=ttype,
        counterparty_country=country,
        branch_code=branch,
    )


@pytest.fixture
def engine() -> RuleEngine:
    return RuleEngine()

# ── R001: CTR threshold ──────────────────────────────────────────

class TestR001CTRThreshold:
    def test_fires_at_exact_threshold(self, engine):
        """Boundary: >= threshold must fire. Off-by-one here is a breach."""
        hits = engine.r001_ctr_threshold([txn(S.ctr_threshold_bdt)])
        assert len(hits) == 1
        assert hits[0].rule_id == "R001"

    def test_fires_above_threshold(self, engine):
        assert len(engine.r001_ctr_threshold([txn(S.ctr_threshold_bdt + 1)])) == 1

    def test_silent_below_threshold(self, engine):
        assert engine.r001_ctr_threshold([txn(S.ctr_threshold_bdt - 1)]) == []

    def test_ignores_non_cash(self, engine):
        """A wire above the threshold is not a CTR event."""
        big_wire = txn(S.ctr_threshold_bdt * 5, TxnType.WIRE_IN)
        assert engine.r001_ctr_threshold([big_wire]) == []

    def test_evidence_contains_amount_and_threshold(self, engine):
        hits = engine.r001_ctr_threshold([txn(S.ctr_threshold_bdt * 2)])
        ev = hits[0].evidence
        assert ev["amount_bdt"] == S.ctr_threshold_bdt * 2
        assert ev["threshold_bdt"] == S.ctr_threshold_bdt

# ── R002: Structuring ────────────────────────────────────────────

class TestR002Structuring:
    def test_fires_on_classic_pattern(self, engine):
        """4 deposits at 95% of threshold, 9h apart → within 48h window."""
        amt = S.ctr_threshold_bdt * 0.95
        txns = [txn(amt, hours_ago=h, txn_id=f"S{h}") for h in (36, 27, 18, 9)]
        hits = engine.r002_structuring(txns)
        assert len(hits) == 1
        assert hits[0].evidence["txn_count"] == 4
        assert hits[0].severity == RiskLevel.HIGH

    def test_silent_below_min_count(self, engine):
        amt = S.ctr_threshold_bdt * 0.95
        txns = [txn(amt, hours_ago=h, txn_id=f"S{h}") for h in (20, 10)]
        assert engine.r002_structuring(txns) == []

    def test_silent_when_spread_beyond_window(self, engine):
        """Same amounts, spread over weeks → not structuring."""
        amt = S.ctr_threshold_bdt * 0.95
        txns = [txn(amt, hours_ago=h, txn_id=f"S{h}") for h in (0, 200, 400, 600)]
        assert engine.r002_structuring(txns) == []

    def test_silent_when_amounts_outside_band(self, engine):
        """Small deposits are not structuring, however many."""
        txns = [txn(10_000, hours_ago=h, txn_id=f"S{h}") for h in (30, 20, 10, 5)]
        assert engine.r002_structuring(txns) == []

    def test_records_distinct_branches(self, engine):
        """Multi-branch deposits are an aggravating detail — must be captured."""
        amt = S.ctr_threshold_bdt * 0.93
        txns = [
            txn(amt, hours_ago=h, branch=f"{i:04d}", txn_id=f"S{h}")
            for i, h in enumerate((30, 20, 10), start=1)
        ]
        hits = engine.r002_structuring(txns)
        assert hits[0].evidence["distinct_branches"] == 3

# ── R003: High-risk jurisdiction ─────────────────────────────────

class TestR003HighRiskJurisdiction:
    def test_fires_on_listed_country(self, engine):
        country = sorted(S.high_risk_country_set)[0]
        hits = engine.r003_high_risk_jurisdiction(
            [txn(500_000, TxnType.WIRE_OUT, country=country)]
        )
        assert len(hits) == 1
        assert country in hits[0].evidence["countries"]

    def test_silent_on_domestic(self, engine):
        assert engine.r003_high_risk_jurisdiction([txn(500_000, country="BD")]) == []

    def test_normalises_lowercase_country(self, engine):
        """Pydantic uppercases at the boundary, so the rule never has to."""
        country = sorted(S.high_risk_country_set)[0].lower()
        t = txn(500_000, TxnType.WIRE_IN, country=country)
        assert len(engine.r003_high_risk_jurisdiction([t])) == 1

# ── R004: Rapid movement ─────────────────────────────────────────

class TestR004RapidMovement:
    def test_fires_on_pass_through(self, engine):
        txns = [
            txn(3_000_000, TxnType.WIRE_IN, hours_ago=10, txn_id="IN"),
            txn(2_900_000, TxnType.CASH_WITHDRAWAL, hours_ago=5, txn_id="OUT"),
        ]
        hits = engine.r004_rapid_movement(txns)
        assert len(hits) == 1
        assert hits[0].evidence["outflow_ratio"] >= 0.85

    def test_silent_when_funds_retained(self, engine):
        txns = [
            txn(3_000_000, TxnType.WIRE_IN, hours_ago=10, txn_id="IN"),
            txn(200_000, TxnType.CASH_WITHDRAWAL, hours_ago=5, txn_id="OUT"),
        ]
        assert engine.r004_rapid_movement(txns) == []

    def test_silent_when_outflow_after_24h(self, engine):
        txns = [
            txn(3_000_000, TxnType.WIRE_IN, hours_ago=50, txn_id="IN"),
            txn(2_900_000, TxnType.CASH_WITHDRAWAL, hours_ago=5, txn_id="OUT"),
        ]
        assert engine.r004_rapid_movement(txns) == []

    def test_silent_below_materiality_floor(self, engine):
        """Small credits are excluded to keep the false-positive rate sane."""
        txns = [
            txn(100_000, TxnType.WIRE_IN, hours_ago=10, txn_id="IN"),
            txn(99_000, TxnType.CASH_WITHDRAWAL, hours_ago=5, txn_id="OUT"),
        ]
        assert engine.r004_rapid_movement(txns) == []

# ── R005 / R006 / R007 ───────────────────────────────────────────

class TestR005Velocity:
    def test_fires_above_daily_limit(self, engine):
        n = S.velocity_max_txn_per_day + 5
        base = datetime.now().replace(hour=9, minute=0, second=0, microsecond=0)
        txns = [
            Transaction(
                txn_id=f"V{i}", account_no="ACC-000001", customer_id="CUST00001",
                timestamp=base + timedelta(minutes=i * 5), amount_bdt=50_000,
                txn_type=TxnType.TRANSFER,
            )
            for i in range(n)
        ]
        hits = engine.r005_velocity(txns)
        assert len(hits) == 1
        assert hits[0].evidence["txn_count"] == n

    def test_silent_at_limit(self, engine):
        base = datetime.now().replace(hour=9, minute=0, second=0, microsecond=0)
        txns = [
            Transaction(
                txn_id=f"V{i}", account_no="ACC-000001", customer_id="CUST00001",
                timestamp=base + timedelta(minutes=i * 5), amount_bdt=50_000,
                txn_type=TxnType.TRANSFER,
            )
            for i in range(S.velocity_max_txn_per_day)
        ]
        assert engine.r005_velocity(txns) == []


class TestR006RoundAmounts:
    def test_fires_on_four_round_amounts(self, engine):
        txns = [txn(500_000, hours_ago=h, txn_id=f"R{h}") for h in (100, 80, 60, 40)]
        assert len(engine.r006_round_amounts(txns)) == 1

    def test_silent_on_three(self, engine):
        txns = [txn(500_000, hours_ago=h, txn_id=f"R{h}") for h in (100, 80, 60)]
        assert engine.r006_round_amounts(txns) == []

    def test_silent_on_untidy_amounts(self, engine):
        txns = [txn(513_427, hours_ago=h, txn_id=f"R{h}") for h in (100, 80, 60, 40)]
        assert engine.r006_round_amounts(txns) == []


class TestR007IncomeMismatch:
    def test_fires_when_turnover_dwarfs_income(self, engine):
        txns = [txn(5_000_000, hours_ago=h, txn_id=f"I{h}") for h in (700, 350, 1)]
        hits = engine.r007_income_mismatch(txns, declared_monthly_income_bdt=25_000)
        assert len(hits) == 1
        assert hits[0].evidence["ratio"] >= 10

    def test_silent_when_consistent(self, engine):
        txns = [txn(20_000, hours_ago=h, txn_id=f"I{h}") for h in (700, 350, 1)]
        assert engine.r007_income_mismatch(txns, declared_monthly_income_bdt=400_000) == []

    def test_silent_when_income_unknown(self, engine):
        """Missing KYC income must not produce a divide-by-zero or a false hit."""
        txns = [txn(5_000_000, txn_id="I1")]
        assert engine.r007_income_mismatch(txns, declared_monthly_income_bdt=0) == []

# ── Scoring & aggregation ────────────────────────────────────────

class TestScoring:
    @pytest.mark.parametrize(
        "score,expected",
        [
            (0, RiskLevel.LOW), (24, RiskLevel.LOW),
            (25, RiskLevel.MEDIUM), (49, RiskLevel.MEDIUM),
            (50, RiskLevel.HIGH), (79, RiskLevel.HIGH),
            (80, RiskLevel.CRITICAL), (100, RiskLevel.CRITICAL),
        ],
    )
    def test_band_boundaries(self, engine, score, expected):
        assert engine._risk_level(score) == expected

    def test_score_is_capped_at_100(self, engine):
        """Many rules firing must not produce a score above the scale."""
        amt = S.ctr_threshold_bdt * 0.95
        country = sorted(S.high_risk_country_set)[0]
        txns = [
            txn(amt, hours_ago=h, txn_id=f"M{h}") for h in (36, 27, 18, 9)
        ] + [
            txn(S.ctr_threshold_bdt * 3, hours_ago=5, txn_id="BIG"),
            txn(2_000_000, TxnType.WIRE_OUT, hours_ago=2, country=country, txn_id="HR"),
        ]
        alert = engine.screen_account("ACC-000001", "CUST00001", txns, 25_000)
        assert alert is not None
        assert alert.total_score == 100
        assert alert.risk_level == RiskLevel.CRITICAL

    def test_returns_none_on_clean_account(self, engine):
        txns = [txn(5_000, hours_ago=h, txn_id=f"C{h}") for h in (100, 50, 10)]
        assert engine.screen_account("ACC-000001", "CUST00001", txns, 50_000) is None

    def test_ctr_and_str_flags_are_independent(self, engine):
        """A threshold breach alone is reportable (CTR) but not suspicious (STR)."""
        alert = engine.screen_account(
            "ACC-000001", "CUST00001", [txn(S.ctr_threshold_bdt * 1.2)], 500_000
        )
        assert alert is not None
        assert alert.requires_ctr is True
        assert alert.requires_str is False


class TestDeterminism:
    def test_same_input_same_output(self, engine):
        """The defining property: screening is reproducible.

        An auditor must be able to re-run last month's data and get
        byte-identical rule hits.
        """
        amt = S.ctr_threshold_bdt * 0.95
        txns = [txn(amt, hours_ago=h, txn_id=f"D{h}") for h in (36, 27, 18, 9)]
        a1 = engine.screen_account("ACC-000001", "CUST00001", txns, 25_000)
        a2 = engine.screen_account("ACC-000001", "CUST00001", txns, 25_000)
        assert a1 is not None and a2 is not None
        assert a1.total_score == a2.total_score
        assert a1.rule_ids == a2.rule_ids
        assert [h.evidence for h in a1.rule_hits] == [h.evidence for h in a2.rule_hits]
```

## tests - test_generator.py

**বাংলা:** জেনারেটর যা বসিয়েছে বলে দাবি করে, সত্যিই সেটাই বসিয়েছে কি না — তা যাচাই করে। জেনারেটর ভুল হলে বাকি সব মাপজোখ অর্থহীন।

```python
"""Generator tests — the fixture itself must be trustworthy."""
from src.aml_copilot.generator import SyntheticDataGenerator
from src.aml_copilot.models import Typology
from src.aml_copilot.rules import RuleEngine


def test_dataset_is_reproducible():
    """Same seed → same dataset. The README numbers must be stable."""
    a = SyntheticDataGenerator(seed=7).build_dataset(30, 5)
    b = SyntheticDataGenerator(seed=7).build_dataset(30, 5)
    assert [t.txn_id for t in a[1]] == [t.txn_id for t in b[1]]


def test_ground_truth_is_recorded():
    _, _, truth = SyntheticDataGenerator().build_dataset(50, 10)
    assert len(truth) == 10
    assert all(isinstance(v, Typology) for v in truth.values())


def test_injected_structuring_is_detected():
    """End-to-end sanity: the pattern we inject is the pattern we catch."""
    gen = SyntheticDataGenerator(seed=1)
    customers = gen.make_customers(1)
    txns = gen.inject_structuring(customers[0], n_deposits=4)
    alert = RuleEngine().screen_account(
        txns[0].account_no, customers[0].customer_id, txns,
        customers[0].declared_monthly_income_bdt,
    )
    assert alert is not None
    assert "R002" in alert.rule_ids


def test_injected_rapid_movement_is_detected():
    gen = SyntheticDataGenerator(seed=2)
    customers = gen.make_customers(1)
    txns = gen.inject_rapid_movement(customers[0])
    alert = RuleEngine().screen_account(
        txns[0].account_no, customers[0].customer_id, txns, 25_000
    )
    assert alert is not None
    assert "R004" in alert.rule_ids


def test_normal_txns_have_low_flag_rate():
    """Guard against a generator that makes everything look suspicious."""
    gen = SyntheticDataGenerator(seed=3)
    customers = gen.make_customers(100)
    txns = gen.make_normal_txns(customers)
    income = {c.customer_id: c.declared_monthly_income_bdt for c in customers}
    alerts = RuleEngine().screen_portfolio(txns, income)
    assert len(alerts) / len(customers) < 0.25
```

## tests - test_api.py

**বাংলা:** API স্তরের টেস্ট — ভুল ইনপুট সত্যিই `422` ফেরত দেয় কি না, আর সঠিক ইনপুট সঠিক আকারে উত্তর দেয় কি না।

```python
"""API tests — LLM-independent paths only, so CI never needs a model."""
from fastapi.testclient import TestClient

from src.aml_copilot.api import app

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_rules_endpoint_documents_all_seven():
    r = client.get("/rules")
    assert r.status_code == 200
    ids = {x["rule_id"] for x in r.json()}
    assert ids == {"R001", "R002", "R003", "R004", "R005", "R006", "R007"}


def test_screen_rules_only_needs_no_llm():
    """This is the path CI exercises — pure Python, no network."""
    body = {
        "transactions": [
            {
                "txn_id": "T1", "account_no": "ACC-000001", "customer_id": "C1",
                "timestamp": "2026-01-15T10:00:00", "amount_bdt": 2_500_000,
                "txn_type": "cash_deposit", "counterparty_country": "BD",
            }
        ],
        "customers": [],
    }
    r = client.post("/screen/rules-only", json=body)
    assert r.status_code == 200
    alerts = r.json()
    assert len(alerts) == 1
    assert "R001" in [h["rule_id"] for h in alerts[0]["rule_hits"]]


def test_screen_rejects_empty_batch():
    r = client.post("/screen", json={"transactions": [], "customers": []})
    assert r.status_code == 400


def test_invalid_amount_is_rejected_by_schema():
    """Negative amounts must fail validation, not reach the rule engine."""
    body = {
        "transactions": [
            {
                "txn_id": "T1", "account_no": "ACC-000001", "customer_id": "C1",
                "timestamp": "2026-01-15T10:00:00", "amount_bdt": -500,
                "txn_type": "cash_deposit",
            }
        ],
        "customers": [],
    }
    assert client.post("/screen/rules-only", json=body).status_code == 422
```

```bash
# ── Run tests ──
pytest                      # all, with coverage
pytest tests/test_rules.py -v
pytest --cov-report=html && open htmlcov/index.html
```

---

# 13. Step 9: Docker and docker-compose - ডকার

## Dockerfile

**বাংলা:** দুই ধাপের build — প্রথম ধাপে নির্ভরতা কম্পাইল হয়, দ্বিতীয় ধাপে শুধু চালানোর জিনিসটুকু থাকে। ফলে image ছোট হয়, আর ভেতরে কম্পাইলার থাকে না। চলে **non-root** ব্যবহারকারী হিসেবে।

```dockerfile
# ── Multi-stage build: compile deps once, ship a slim runtime ──
FROM python:3.11-slim AS builder

WORKDIR /build
RUN pip install --no-cache-dir --upgrade pip setuptools wheel

COPY pyproject.toml .
COPY src/ src/
# Build a wheel so the runtime stage needs no compiler
RUN pip wheel --no-cache-dir --wheel-dir /wheels ".[local]"


FROM python:3.11-slim AS runtime

# Run as a non-root user — basic container hygiene a reviewer will look for
RUN useradd --create-home --shell /bin/bash app
WORKDIR /app

COPY --from=builder /wheels /wheels
RUN pip install --no-cache-dir --no-index --find-links=/wheels \
        aml-transaction-copilot \
    && rm -rf /wheels

COPY --chown=app:app src/ src/
COPY --chown=app:app scripts/ scripts/

USER app
EXPOSE 8000

# Health check so orchestrators know when the app is actually ready
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import httpx; httpx.get('http://localhost:8000/health').raise_for_status()"

CMD ["uvicorn", "src.aml_copilot.api:app", "--host", "0.0.0.0", "--port", "8000"]
```

## docker-compose.yml

**বাংলা:** পুরো স্ট্যাক এক কমান্ডে — postgres, redis, api, worker, web। প্রতিটার health check আছে, যাতে একটা তৈরি না হওয়া পর্যন্ত পরেরটা শুরু না হয়।

```yaml
services:
  # ── Local LLM: keeps the whole stack at $0 and offline-capable ──
  ollama:
    image: ollama/ollama:latest
    container_name: aml-ollama
    ports:
      - "11434:11434"
    volumes:
      - ollama_models:/root/.ollama
    healthcheck:
      test: ["CMD-SHELL", "ollama list || exit 1"]
      interval: 15s
      timeout: 10s
      retries: 10
    # Uncomment if you have an NVIDIA GPU — 10-50x faster inference
    # deploy:
    #   resources:
    #     reservations:
    #       devices:
    #         - driver: nvidia
    #           count: all
    #           capabilities: [gpu]

  # ── One-shot: pull the model on first start ──
  model-init:
    image: ollama/ollama:latest
    depends_on:
      ollama:
        condition: service_healthy
    environment:
      OLLAMA_HOST: http://ollama:11434
    entrypoint: ["sh", "-c", "ollama pull llama3.1:8b"]
    restart: "no"

  api:
    build: .
    container_name: aml-api
    ports:
      - "8000:8000"
    environment:
      LLM_PROVIDER: ${LLM_PROVIDER:-ollama}
      OLLAMA_HOST: http://ollama:11434
      OLLAMA_MODEL: ${OLLAMA_MODEL:-llama3.1:8b}
      GEMINI_API_KEY: ${GEMINI_API_KEY:-}
      CTR_THRESHOLD_BDT: ${CTR_THRESHOLD_BDT:-1000000}
      LOG_LEVEL: ${LOG_LEVEL:-INFO}
    depends_on:
      ollama:
        condition: service_healthy
    volumes:
      - ./data:/app/data

volumes:
  ollama_models:
```

```bash
# ── Run the whole stack ──
docker compose up -d
docker compose logs -f api

# First run pulls llama3.1:8b (~4.7 GB) — takes a few minutes
curl localhost:8000/health

# Rules-only mode: no LLM, no model download needed
LLM_PROVIDER=ollama docker compose up -d api
```

---

# 14. Step 10: GitHub Actions CI - CI পাইপলাইন

## .github - workflows - ci.yml

```yaml
name: CI

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false
      matrix:
        python-version: ["3.11", "3.12"]

    steps:
      - uses: actions/checkout@v4

      - name: Set up Python ${{ matrix.python-version }}
        uses: actions/setup-python@v5
        with:
          python-version: ${{ matrix.python-version }}
          cache: pip

      - name: Install
        run: pip install -e ".[dev]"

      - name: Lint (ruff)
        run: ruff check src tests

      - name: Format check
        run: ruff format --check src tests

      - name: Type check (mypy)
        run: mypy src
        continue-on-error: true   # advisory until fully annotated

      # No LLM in CI: the rule engine is deterministic and needs no model.
      # This is a deliberate design property, not a shortcut.
      - name: Test
        run: pytest --cov=src/aml_copilot --cov-report=xml --cov-report=term

      - name: Upload coverage
        uses: codecov/codecov-action@v4
        with:
          files: coverage.xml
          fail_ci_if_error: false

  docker:
    runs-on: ubuntu-latest
    needs: test
    steps:
      - uses: actions/checkout@v4

      - name: Build image
        run: docker build -t aml-copilot:ci .

      - name: Smoke test the container
        run: |
          docker run -d --name smoke -p 8000:8000 \
            -e LLM_PROVIDER=ollama aml-copilot:ci
          for i in $(seq 1 20); do
            if curl -sf localhost:8000/health; then echo "OK"; exit 0; fi
            sleep 2
          done
          echo "Health check failed"; docker logs smoke; exit 1
```

**এই CI কী প্রমাণ করে:**
- Multi-version Python testing
- Lint + format + type check
- **CI-তে কোনো LLM (Large Language Model) লাগে না** — কারণ rule engine deterministic। এটা architecture-এর সুফল, এবং reviewer-কে বলার মতো একটা পয়েন্ট।
- Docker image build + smoke test

---

# 15. Step 11: Deploy Free to Cloud - ফ্রি ক্লাউড ডিপ্লয়

**এটাই আপনার "no cloud production experience" gap পূরণ করবে।**

## Option A: Fly.io recommended - generous free tier

**বাংলা:** Fly.io-র ফ্রি সীমা তুলনামূলক উদার, তাই এটাই প্রথম পছন্দ। নিচের ধাপগুলো হুবহু অনুসরণ করলেই চলবে।

```bash
# Install flyctl
curl -L https://fly.io/install.sh | sh

fly auth signup     # or: fly auth login
fly launch --no-deploy   # generates fly.toml
```

### fly.toml

**বাংলা:** Fly.io-তে ডিপ্লয়ের সেটিং — কোন অঞ্চলে চলবে, কত মেমোরি, কোন পোর্ট।

```toml
app = "aml-copilot-shaif"
primary_region = "sin"          # Singapore — lowest latency from Dhaka

[build]
  dockerfile = "Dockerfile"

[env]
  # Cloud deploy uses Gemini free tier: a 4.7 GB local model will not fit
  # in a free-tier VM. This is exactly the kind of trade-off worth
  # mentioning in an interview.
  LLM_PROVIDER = "gemini"
  APP_ENV = "production"
  LOG_LEVEL = "INFO"

[http_service]
  internal_port = 8000
  force_https = true
  auto_stop_machines = "stop"    # scale to zero → stays free
  auto_start_machines = true
  min_machines_running = 0

  [[http_service.checks]]
    interval = "30s"
    timeout = "5s"
    grace_period = "10s"
    method = "GET"
    path = "/health"

[[vm]]
  size = "shared-cpu-1x"
  memory = "512mb"
```

```bash
# Set the secret (never commit it)
fly secrets set GEMINI_API_KEY=your_key_here

fly deploy
fly open                 # opens https://aml-copilot-shaif.fly.dev/docs
fly logs
```

## Option B: Render simplest

### render.yaml

**বাংলা:** Render-এ ডিপ্লয়ের একই কাজের বিকল্প ফাইল। দুটোর যেকোনো একটা বেছে নিলেই হয়।

```yaml
services:
  - type: web
    name: aml-copilot
    runtime: docker
    plan: free
    region: singapore
    healthCheckPath: /health
    envVars:
      - key: LLM_PROVIDER
        value: gemini
      - key: GEMINI_API_KEY
        sync: false          # set in the dashboard
      - key: APP_ENV
        value: production
```

Push to GitHub → connect the repo in Render → it deploys on every push.

## Add the live link to your README

```markdown
**Live demo:** https://aml-copilot-shaif.fly.dev/docs
```

> একটা live link আপনার README-তে থাকলে recruiter ক্লিক করে নিজে চালিয়ে দেখবে। এটা দশটা paragraph-এর চেয়ে বেশি কাজ করে।

---

# 16. Step 12: Benchmark and Measure - বেঞ্চমার্ক

## scripts - benchmark.py

**কেন দরকার:** README-তে "fast" লেখা মূল্যহীন। "4,892 txn/sec on the rules path" মূল্যবান।

```python
"""Measure throughput, latency, and LLM cost reduction.

Numbers from this script go straight into the README. Claims in a
portfolio README should be measured, not asserted.
"""
import statistics
import time

from rich.console import Console
from rich.table import Table

from src.aml_copilot.generator import SyntheticDataGenerator
from src.aml_copilot.models import RiskLevel
from src.aml_copilot.narrative import NarrativeGenerator
from src.aml_copilot.rules import RuleEngine

console = Console()


def bench_rules(n_customers: int = 1000) -> dict:
    """Throughput of the deterministic path (no LLM, no network)."""
    gen = SyntheticDataGenerator(seed=99)
    customers, txns, truth = gen.build_dataset(n_customers, n_customers // 10)
    income = {c.customer_id: c.declared_monthly_income_bdt for c in customers}
    engine = RuleEngine()

    runs = []
    for _ in range(5):
        t0 = time.perf_counter()
        alerts = engine.screen_portfolio(txns, income)
        runs.append(time.perf_counter() - t0)

    median = statistics.median(runs)
    flagged = {a.account_no for a in alerts}
    tp = len(flagged & set(truth))

    return {
        "transactions": len(txns),
        "accounts": len(customers),
        "median_seconds": round(median, 4),
        "txn_per_second": int(len(txns) / median),
        "alerts": len(alerts),
        "flag_rate_pct": round(100 * len(alerts) / len(customers), 2),
        "injected": len(truth),
        "detected": tp,
        "recall_pct": round(100 * tp / len(truth), 1) if truth else 0.0,
    }


def bench_llm_savings(rules_stats: dict) -> dict:
    """Quantify the architectural saving.

    Compare three strategies on the same portfolio:
        naive     — one LLM call per transaction
        per-alert — one LLM call per alert
        ours      — one LLM call per HIGH+ alert
    """
    gen = SyntheticDataGenerator(seed=99)
    customers, txns, _ = gen.build_dataset(1000, 100)
    income = {c.customer_id: c.declared_monthly_income_bdt for c in customers}
    alerts = RuleEngine().screen_portfolio(txns, income)
    serious = [a for a in alerts if a.risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL}]

    naive = len(txns)
    per_alert = len(alerts)
    ours = len(serious)

    return {
        "naive_llm_calls": naive,
        "per_alert_llm_calls": per_alert,
        "our_llm_calls": ours,
        "reduction_vs_naive_pct": round(100 * (1 - ours / naive), 2) if naive else 0,
        "reduction_vs_per_alert_pct": round(100 * (1 - ours / per_alert), 2) if per_alert else 0,
    }


def bench_narrative_latency(samples: int = 3) -> dict | None:
    """Per-narrative latency. Skipped cleanly if no LLM is reachable."""
    gen = SyntheticDataGenerator(seed=5)
    customers, txns, _ = gen.build_dataset(100, 20)
    income = {c.customer_id: c.declared_monthly_income_bdt for c in customers}
    alerts = [
        a for a in RuleEngine().screen_portfolio(txns, income)
        if a.risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL}
    ][:samples]

    if not alerts:
        return None

    try:
        narrator = NarrativeGenerator()
    except Exception as e:
        console.print(f"[yellow]LLM unavailable, skipping latency bench: {e}[/yellow]")
        return None

    times = []
    for a in alerts:
        t0 = time.perf_counter()
        narrator.generate(a)
        times.append(time.perf_counter() - t0)

    return {
        "samples": len(times),
        "mean_seconds": round(statistics.mean(times), 2),
        "median_seconds": round(statistics.median(times), 2),
        "model": f"{narrator.llm.provider}:{narrator.llm.model}",
    }


def main() -> None:
    console.rule("[bold cyan]Benchmark")

    r = bench_rules()
    t = Table(title="Rule Engine (deterministic path)")
    t.add_column("Metric"); t.add_column("Value", justify="right")
    for k, v in r.items():
        t.add_row(k.replace("_", " ").title(), f"{v:,}" if isinstance(v, int) else str(v))
    console.print(t)

    s = bench_llm_savings(r)
    t2 = Table(title="LLM Call Reduction (architectural saving)")
    t2.add_column("Strategy"); t2.add_column("LLM calls", justify="right")
    t2.add_row("Naive: 1 call per transaction", f"{s['naive_llm_calls']:,}")
    t2.add_row("Per alert", f"{s['per_alert_llm_calls']:,}")
    t2.add_row("[green]Ours: HIGH+ alerts only[/green]", f"{s['our_llm_calls']:,}")
    console.print(t2)
    console.print(f"[bold green]→ {s['reduction_vs_naive_pct']}% fewer LLM calls "
                  f"than the naive approach[/bold green]\n")

    lat = bench_narrative_latency()
    if lat:
        t3 = Table(title="Narrative Latency")
        t3.add_column("Metric"); t3.add_column("Value", justify="right")
        for k, v in lat.items():
            t3.add_row(k.replace("_", " ").title(), str(v))
        console.print(t3)


if __name__ == "__main__":
    main()
```

```bash
python scripts/benchmark.py
```

**আপনার আসল সংখ্যাগুলো README-তে বসান। কখনো অনুমান করা সংখ্যা লিখবেন না** — interviewer জিজ্ঞাসা করলে ধরা পড়বেন।

---

# 17. What to Say in Interviews - ইন্টারভিউতে কী বলবেন

### The 30-second pitch - ৩০ সেকেন্ডের উত্তর

**বাংলা:** ইন্টারভিউতে "প্রজেক্টটা বলুন" জিজ্ঞেস করলে এই কথাগুলোই বলবেন —
মূল কথা একটাই: **LLM-কে সিদ্ধান্তের পথ থেকে সরিয়ে রাখা হয়েছে**। কমপ্লায়েন্সে
একই লেনদেনে দুইবার দুই উত্তর মানেই নিয়ন্ত্রকের কাছে জবাবদিহির সংকট। পাশাপাশি
এই সিদ্ধান্তেই LLM কল **৯৯%-এর বেশি কমেছে**, কারণ শুধু HIGH মাত্রার alert
মডেল পর্যন্ত পৌঁছায়।

> "I built an AML (Anti-Money Laundering) transaction monitoring copilot. The interesting decision was keeping the LLM (Large Language Model) out of the decision path entirely — a deterministic rule engine makes every call, and the LLM only drafts the STR (Suspicious Transaction Report) narrative. In compliance, a non-deterministic classifier is a regulatory liability: you can't explain to a regulator why the same transaction scored differently on Tuesday. Keeping the decision deterministic also cut LLM calls by over 99% versus the naive approach, because only HIGH-severity alerts ever reach the model."

### Likely follow-ups and strong answers - সম্ভাব্য প্রশ্ন ও শক্ত উত্তর

**বাংলা:** ইন্টারভিউয়ার সাধারণত এই প্রশ্নগুলোই করেন। উত্তরগুলো মুখস্থ করার
চেয়ে **যুক্তিটা** বুঝে নিন — প্রতিটা উত্তরেই একটা সিদ্ধান্ত আর তার কারণ আছে।

| Question / প্রশ্ন | Your answer / আপনার উত্তর |
|----------|-------------|
| *"Why not fine-tune a model to classify suspicion?"*<br>**"সন্দেহ শনাক্ত করতে মডেল fine-tune করলেন না কেন?"** | "Three reasons: no labelled production data available to me, a fine-tuned model is still non-deterministic, and regulators need a traceable rule — not a weight matrix. If I had a labelled dataset, I'd use ML to *prioritise* the alert queue, not to replace the rules." |
| *"How do you know your rules work?"*<br>**"আপনার rule কাজ করছে, বুঝলেন কীভাবে?"** | "The generator injects labelled typologies, so I measure precision and recall against ground truth. `scripts/benchmark.py` prints both. The rule tests cover every threshold boundary — the `>=` vs `>` on the CTR (Cash Transaction Report) threshold is a one-line bug that would be a regulatory breach." |
| *"What would you change for real production?"*<br>**"সত্যিকারের প্রোডাকশনে কী বদলাতেন?"** | "Four things: move alerts into Postgres with an immutable audit log, add a feedback loop where analyst dispositions tune rule weights, put the narrative generation on a queue instead of inline, and add an LLM output guardrail that rejects any narrative containing figures not present in the evidence." |
| *"How did you handle hallucination?"*<br>**"মডেল বানিয়ে বললে কী হবে — সেটা সামলালেন কীভাবে?"** | "Structurally. The LLM only receives JSON evidence and is instructed to cite only those figures. It cannot invent an amount it was never given a path to. And since it doesn't decide anything, a hallucinated narrative is a drafting error an analyst catches — not a missed filing." |
| *"Why synthetic data?"*<br>**"কৃত্রিম ডেটা কেন?"** | "I work in a bank; production data is under NDA. Synthetic data was the right call anyway — it let me inject known typologies and actually measure detection rate, which real unlabelled data would not." |
| *"Is this a real system?"*<br>**"এটা কি সত্যিকারের চালু সিস্টেম?"** | "No — it's a portfolio project on synthetic data. The domain modelling comes from seven years in banking, but I'd never claim production deployment. What's real is the architecture, the tests, and the measurements." |

### ️ Honesty rules - never break these

| ❌ Never say / যা কখনো বলবেন না | ✅ Say instead / যা বলবেন |
|-------------|---------------|
| "Deployed at my bank"<br>**"আমার ব্যাংকে চালু আছে"** | "Built as a portfolio project; the domain modelling draws on my AML experience"<br>**"পোর্টফোলিও প্রজেক্ট হিসেবে বানানো; ডোমেইন জ্ঞানটা আমার AML অভিজ্ঞতা থেকে"** |
| "Processes 1M transactions daily in production"<br>**"প্রোডাকশনে দিনে ১০ লাখ লেনদেন চালায়"** | "Benchmarked at N txn/sec on my laptop — script included"<br>**"আমার ল্যাপটপে সেকেন্ডে N লেনদেন মাপা হয়েছে — স্ক্রিপ্টও দেওয়া আছে"** |
| "99% accuracy"<br>**"৯৯% নির্ভুল"** | "Recall of X% against injected synthetic typologies — measured, with the limits of synthetic data"<br>**"কৃত্রিম ডেটায় বসানো ধরনগুলোর X% ধরা পড়েছে — মাপা, এবং কৃত্রিম ডেটার সীমাবদ্ধতাসহ"** |
| "Used by compliance teams"<br>**"কমপ্লায়েন্স টিম ব্যবহার করে"** | "Designed around the CTR/STR workflow I know from practice"<br>**"বাস্তবে যে CTR/STR প্রক্রিয়া জানি, তার আদলে ডিজাইন করা"** |

> একটা ধরা-পড়া মিথ্যা আপনার সব project-এর credibility শেষ করে দেবে। Honest হলে আপনার domain depth-ই যথেষ্ট impressive।

---

# 18. Troubleshooting - সমস্যা সমাধান

| Problem | কারণ | Fix |
|---------|------|-----|
| `LLMError: pip install ollama` | ollama package নেই | `pip install -e ".[local]"` |
| `could not connect to ollama` | server চলছে না | `ollama serve` (বা `docker compose up ollama`) |
| `model not found: llama3.1:8b` | model download হয়নি | `ollama pull llama3.1:8b` |
| Narratives খুব ধীর | মডেল CPU-তে চলছে / model is running on the CPU | `make llm-info` দিয়ে confirm করুন — এটা requested আর actual দুটোই দেখায়। CPU হলে `LLM_ACCELERATOR=gpu`, নাহলে ছোট `OLLAMA_MODEL`, নাহলে `LLM_PROVIDER=gemini` |
| `Model did not return valid JSON` | ছোট model format follow করছে না | `mistral:7b` ব্যবহার করুন (JSON-এ ভালো), বা cloud provider |
| Out of memory | 8B model + 8GB RAM টাইট | `ollama pull phi3:mini` এবং `OLLAMA_MODEL=phi3:mini` |
| `pytest` এ import error | package install হয়নি | `pip install -e ".[local,dev]"` |
| Docker build slow | প্রতিবার dep rebuild | multi-stage build আছে; `docker build --progress=plain` দিয়ে দেখুন কোথায় আটকাচ্ছে |
| Fly.io deploy OOM | 512MB-এ local model ঢুকবে না | `LLM_PROVIDER=gemini` (cloud deploy-এ local model চলবে না) |
| CI fail on mypy | annotation অসম্পূর্ণ | `continue-on-error: true` আছে; ধীরে ধীরে annotate করুন |

---

---

# 19. Local Model Benchmarks - লোকাল মডেল বেঞ্চমার্ক

**বাংলা:** একই ১৩টা মডেল, একই ১০টা alert, একই prompt — শুধু `OLLAMA_MODEL`
বদলায়। মোট ১৩০টা আসল inference। তাই টেবিলের পার্থক্যটা মডেলের পার্থক্য,
আর কিছু নয়।

**English:** Thirteen models, the same ten alerts, the same prompt — 130 real
inferences. Only `OLLAMA_MODEL` changes between sweeps, so a difference in
the table is a difference in the model and nothing else.

Every figure below was measured on the machine named under
[Results](#193-results---ফলাফল). None is copied from a vendor benchmark.

**বাংলা:** এই অধ্যায়ের প্রশ্নটা সহজ — **কোন লোকাল মডেলকে STR-এর খসড়া লেখার
দায়িত্ব দেওয়া যায়?** উত্তরটা অনুমান নয়, মাপা। প্রতিটা মডেলকে একই alert, একই
prompt, একই সেটিংস দেওয়া হয়েছে; শুধু `OLLAMA_MODEL` বদলেছে। তাই টেবিলের
পার্থক্যটুকুই মডেলের পার্থক্য।

মনে রাখার মতো একটা কথা: এখানে **গতি সবচেয়ে বড় মাপকাঠি নয়**। যে মডেল দ্রুত
লেখে কিন্তু টাকার অঙ্ক বানায়, সে ধীর ও সঠিক মডেলের চেয়ে খারাপ — কারণ এটা
আর্থিক নথি, ব্লগ পোস্ট নয়।

## 19.1 How to run it yourself - নিজে কীভাবে চালাবেন

```bash
# Models must be pulled first; a missing one is reported as skipped.
for m in gemma3n:e2b gemma3n:e4b gemma3:4b gemma3:12b gemma3:27b \
         llama3.1:8b mistral:7b qwen2.5:7b qwen2.5:14b \
         qwen3:4b qwen3:8b qwen3:14b phi4:latest; do ollama pull "$m"; done

make bench-models
```

**বাংলা:** রিপোর্ট JSON হিসেবে `evaluation/reports/` এ লেখা হয়, host আর পুরো
configuration সহ — তাই দুইটা রিপোর্ট ভুল করে ভিন্ন হার্ডওয়্যারের মধ্যে তুলনা করা
যাবে না।

**English:** The report is written as JSON to `evaluation/reports/`,
recording the host and the full configuration, so two reports can never
be silently compared across different hardware.

**বাংলা — কমান্ড দুটো কী করছে:**

| কমান্ড | কাজ |
|---|---|
| `ollama pull <model>` | মডেলের ওজন নামায়। আগে না নামালে সেই মডেলটা রিপোর্টে **skipped** হিসেবে লেখা হয় — চুপচাপ বাদ পড়ে না, এটাই চাই |
| `make bench-models` | `.env`-এর `BENCHMARK_MODELS` তালিকার প্রতিটা মডেল **একটার পর একটা** চালায় |

**বাংলা:** একসাথে চালানো হয় না ইচ্ছাকৃতভাবে — দুইটা মডেল একই GPU ভাগ করলে
latency-র সংখ্যাটা আর কোনো কিছুই বোঝাত না।

## 19.2 What is measured, and why - কী মাপা হয় এবং কেন

**বাংলা:** শুধু latency মাপলে আসল প্রশ্নটার উত্তর পাওয়া যায় না — প্রশ্নটা হলো
*এই মডেলকে filing draft করার জন্য বিশ্বাস করা যায় কি না*।

| Metric | Why it is here |
|---|---|
| **p50 / p95 latency** | Whether the model is usable interactively at all. The same 14B model is an interactive button on a GPU and a batch job on a CPU, which is why the accelerator is recorded next to every figure.<br>**বাংলা:** মডেলটা আদৌ হাতে-হাতে ব্যবহারযোগ্য কি না। একই 14B মডেল GPU-তে একটা বোতাম, CPU-তে একটা ব্যাচ জব — তাই প্রতিটা সংখ্যার পাশে accelerator লেখা আছে। |
| **Guardrail pass rate** | How often the model stayed inside the evidence. A failure means it invented a monetary figure — the worst outcome this system has, so this column outranks speed.<br>**বাংলা:** মডেল কতবার প্রমাণের ভেতরে থেকেছে। ব্যর্থ মানে সে টাকার অঙ্ক **বানিয়েছে** — এই সিস্টেমের সবচেয়ে খারাপ ফলাফল, তাই এই কলামটা গতির চেয়েও গুরুত্বপূর্ণ। |
| **JSON first try** | Whether it honoured the output contract without the fence-stripping repair path. A model needing repair every time is fragile.<br>**বাংলা:** প্রথমবারেই সঠিক JSON দিয়েছে কি না, মেরামতের কোড ছাড়া। যে মডেলের প্রতিবার মেরামত লাগে, সে ভঙ্গুর। |
| **Typology agreement** | How often its label matched the deterministic one derived from the rule ids. A low rate means the label cannot be trusted without the rule fallback.<br>**বাংলা:** মডেলের দেওয়া typology rule id থেকে হিসাব করা typology-র সাথে কতবার মিলেছে। কম মানে মডেলের লেবেল rule fallback ছাড়া বিশ্বাস করা যায় না। |
| **Bengali rate** | Whether the Bengali summary is actually Bengali. Measured as ≥15% of characters in the U+0980–U+09FF block, because several models answer in English or transliterate.<br>**বাংলা:** বাংলা সারাংশটা সত্যিই বাংলা কি না। U+0980–U+09FF ব্লকে ≥১৫% অক্ষর থাকলে গোনা হয় — কারণ কিছু মডেল ইংরেজিতে বা বাংলিশে উত্তর দেয়। |
| **English rate** | Whether the English summary is actually English. Measured as ≥60% of its letters in Latin script, because a model asked for two languages sometimes returns one — and Qwen models occasionally answer in Chinese.<br>**বাংলা:** ইংরেজি সারাংশটা সত্যিই ইংরেজি কি না — অক্ষরের ≥৬০% ল্যাটিন লিপিতে। দুই ভাষা চাইলে কোনো মডেল একটাই দেয়, আর Qwen মাঝেমধ্যে চীনা ভাষায় উত্তর দেয়। |
| **Both languages** | The column that matches the actual requirement: **one draft correct in both languages at once**. A model can score well on each language separately and still rarely get both right in the same draft.<br>**বাংলা:** আসল শর্তটা এই কলামেই ধরা — **একই draft-এ দুই ভাষাই ঠিক**। আলাদা আলাদা ভাষায় ভালো স্কোর করেও একই draft-এ দুটো একসাথে ঠিক না-ও হতে পারে। |
| **Median words** | Against the configured `NARRATIVE_MIN_WORDS`–`NARRATIVE_MAX_WORDS` band. A filing of 40 words or 900 is unusable either way.<br>**বাংলা:** `.env`-এ ঠিক করা শব্দসীমার সাপেক্ষে। ৪০ শব্দের filing আর ৯০০ শব্দের filing — দুটোই অব্যবহার্য। |
| **Fallbacks** | Times the model failed outright and a template was filed instead. The alert and its evidence are unaffected — that is the whole point of the architecture.<br>**বাংলা:** কতবার মডেল পুরোপুরি ব্যর্থ হয়ে template দিয়ে কাজ চালাতে হয়েছে। alert আর তার প্রমাণ অটুট থাকে — এটাই এই আর্কিটেকচারের মূল কথা। |

## 19.3 Results - ফলাফল

**Measured 2026-12-16 · CPython 3.15.3 · Darwin arm64 (Apple M4 Pro) ·
10 alerts per model · temperature 0.2 · guardrail on**

**বাংলা:** নিচের প্রতিটা সংখ্যা **এই মেশিনে, এই দিনে** মাপা — কোনো ভেন্ডরের
বেঞ্চমার্ক থেকে কপি করা নয়। তাই সংখ্যাগুলো উদ্ধৃত করলে সাথে হার্ডওয়্যারটাও বলবেন,
নাহলে তুলনাটা অর্থহীন।

**Accelerator: requested `auto`, observed 84% GPU / 16% CPU.** Two fields,
not one, and this run shows why: the server reports a *partial* offload,
not a clean "GPU". A report that recorded only what was asked for would
say "GPU" about a sweep where roughly a sixth of the work ran on the CPU,
and every latency below would be quietly unexplainable.

Alert sample (identical for every model): `ALT07FE06A37FF3`,
`ALT10616A20A751`, `ALT1D5A94FDB715`, `ALT1D8EE92B2279`, `ALT2204C6F8FCB1`,
`ALT4064C72F1172`, `ALT59B355E4CDEA`, `ALT5C5C5C74F010`, `ALT5E218E8CC49C`,
`ALT721F10B73189`

Ordered smallest to largest parameter count. **Bold** marks the best value
in a column.

**বাংলা:** প্রতিটা মডেলকে **হুবহু একই দশটা alert** দেওয়া হয়েছে, একই prompt-এ।
তাই টেবিলের পার্থক্য = মডেলের পার্থক্য। সাজানো হয়েছে ছোট থেকে বড় parameter
অনুযায়ী। **মোটা অক্ষর** মানে ওই কলামে ওটাই সেরা। কলামগুলোর মানে বিস্তারিত
বোঝানো আছে [§21.5](#215-every-benchmark-column-explained---বেঞ্চমার্কের-প্রতিটা-কলাম)-এ।

| Model | Params | p50 s | p95 s | Guardrail | JSON 1st | Typology | Bengali | English | Both | Median words | Fallbacks |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `gemma3n:e2b` | 2B | **12.7** | 17.5 | 30% | 90% | 70% | 90% | 90% | 90% | 62 | 1 |
| `qwen3:4b` | 4B | 86.8 | 91.2 | 0% | 0% | 0% | 0% | 0% | 0% | — | 10 |
| `gemma3:4b` | 3.9B | 14.5 | 18.0 | 10% | **100%** | 90% | **100%** | **100%** | **100%** | 62 | **0** |
| `gemma3n:e4b` | 4B | 46.9 | 91.3 | 40% | **100%** | **100%** | **100%** | **100%** | **100%** | 66 | **0** |
| `mistral:7b` | 7.2B | 23.7 | 43.8 | 30% | 80% | 70% | 80% | 80% | 80% | 71 | 2 |
| `qwen2.5:7b` | 7.6B | 21.8 | 38.6 | 50% | 80% | 70% | 80% | 80% | 80% | 84 | 2 |
| `llama3.1:8b` | 8.0B | 15.0 | 19.2 | **90%** | **100%** | 80% | **100%** | **100%** | **100%** | 93 | **0** |
| `qwen3:8b` | 8.2B | 57.7 | 66.8 | 70% | 90% | 90% | 90% | 90% | 90% | 95 | 1 |
| `gemma3:12b` | 12B | 33.6 | 39.6 | 80% | **100%** | 70% | **100%** | **100%** | **100%** | 107 | **0** |
| `qwen3:14b` | 14.8B | 107.2 | 112.3 | 70% | **100%** | **100%** | **100%** | **100%** | **100%** | 120 | **0** |
| `qwen2.5:14b` | 14.8B | 37.9 | 97.1 | 80% | 80% | 80% | 80% | 80% | 80% | 99 | 2 |
| `phi4:latest` | 14.7B | 47.4 | 61.6 | **90%** | **100%** | 80% | **100%** | **100%** | **100%** | 130 | **0** |
| `gemma3:27b` | 27B | 100.8 | 476.8 | **90%** | **100%** | **100%** | **100%** | **100%** | **100%** | 124 | **0** |

Full JSON, including per-sample latencies, is in
`evaluation/reports/model-benchmark-*.json`. Total sweep time: **1,573 s**
for 130 inferences.

**বাংলা:** প্রতিটা নমুনার আলাদা latency সহ পুরো তথ্য ওই JSON ফাইলে আছে — টেবিলটা
শুধু সারাংশ, মূল প্রমাণ নয়।

> **`qwen3:4b` কেন সব কলামে শূন্য? / Why is `qwen3:4b` zero everywhere?**
>
> **বাংলা:** এটা মডেলের দোষ নয়, **প্রত্যাশার অমিল**। qwen3 একটা "thinking"
> মডেল — উত্তরের আগে নিজের চিন্তা `<think>…</think>` ট্যাগে লিখে দেয়। এই
> প্রজেক্টের parser কঠোরভাবে JSON চায়, তাই দশবারই ব্যর্থ হয়েছে আর দশবারই
> template বসেছে। **লক্ষ্য করুন: একটা alert-ও হারায়নি** — সিদ্ধান্ত, স্কোর,
> প্রমাণ সব অক্ষত, শুধু গদ্যটা template-এ নেমেছে। এটাই architecture-টার
> মূল দাবির প্রমাণ।
>
> **English:** Not a broken model — a contract mismatch. `qwen3:4b` emits a
> `<think>` block before its answer, and this project's parser demands
> strict JSON. Ten attempts, ten fallbacks. **No alert was lost**: the
> decision, score and evidence are untouched and only the prose fell back
> to a template. That is the architecture's central claim being tested in
> public rather than asserted. Supporting it would mean stripping reasoning
> tags in the provider adapter — a worthwhile change, listed honestly as
> not yet made.

## 19.4 What the numbers say - সংখ্যাগুলো কী বলছে

### Finding 1 - the guardrail is not decoration

**বাংলা:** ১৩০টা draft-এর মধ্যে guardrail pass rate ০% থেকে ৯০% — গড়ে **৫৬%**।
অর্থাৎ প্রায় **প্রতি দুটো draft-এর একটাতে** evidence-এ নেই এমন টাকার অঙ্ক ছিল।
একটা মডেলও ১০০% ছোঁয়নি। prompt-এ স্পষ্ট করে লেখা ছিল শুধু evidence-এর সংখ্যা
ব্যবহার করতে, আর লেখা ছিল যে সংখ্যা স্বয়ংক্রিয়ভাবে যাচাই হবে।

**English:** Across 130 drafts from 13 models the guardrail pass rate ranged
from 0% to 90% and averaged **56%**. Put plainly: **roughly one draft in two
contained a monetary figure that is not in the evidence**, and not one model
reached 100% — despite a prompt that states the constraint explicitly and
warns that every figure is checked automatically.

This is the single most important number in the table, and the larger sample
made it worse rather than better. Telling a model "cite only these figures"
reduces invention; it does not prevent it. **A prompt instruction is not a
control.** The control is the string comparison in
`backend/src/guardrails/service.py`, which runs after the model and does not
care what the model was told.

**বাংলা:** টেবিলের সবচেয়ে গুরুত্বপূর্ণ সংখ্যা এটাই — আর নমুনা বাড়ানোয় সংখ্যাটা
ভালো নয়, **খারাপ** হয়েছে। মডেলকে "শুধু এই অঙ্কগুলোই লিখবে" বললে বানানো কমে,
**বন্ধ হয় না**। **prompt-এর নির্দেশ কোনো নিয়ন্ত্রণ নয়।** আসল নিয়ন্ত্রণ হলো
`backend/src/guardrails/service.py`-এর সেই string তুলনা, যেটা মডেলের পরে চলে
আর মডেলকে কী বলা হয়েছিল তাতে তার কিছুই যায়-আসে না।

### Finding 2 - parameter count predicts almost nothing

**বাংলা:** 8B-এর `llama3.1:8b` guardrail-এ ৯০% — 27B-এর `gemma3:27b`-র সমান,
অথচ ৬.৭ গুণ দ্রুত। আর একই পরিবারের ভেতরে 3.9B-র `gemma3:4b` (১০%) 2B-র
`gemma3n:e2b`-র (৩০%) চেয়ে **খারাপ**।

**English:** `llama3.1:8b` tied `gemma3:27b` for the best guardrail score
(90% each) at 6.7× the speed. Inside one family the ordering inverts:
`gemma3:4b` (3.9B) scored 10% while `gemma3n:e2b` (2B) scored 30%. Scaling
up `gemma3` from 4B to 12B to 27B does move the guardrail (10% → 80% → 90%),
so size helps *within* a family — but it buys nothing across families, and
one 8B model bought all of it. Benchmark the model on your own task;
a parameter count is not a prediction.

### Finding 3 - llama3.1:8b is the surprise

**বাংলা:** guardrail ৯০% (যৌথ সেরা), JSON ১০০%, দুই ভাষায় ১০০%, fallback শূন্য,
p50 মাত্র ১৫.০ সেকেন্ড আর p95 ১৯.২ — সবচেয়ে আঁটসাঁট লেজ। শুধু typology-তে
৮০%-এ থেমেছে।

**English:** It is the one model on this list that is not a trade-off: joint
best guardrail at 90%, 100% JSON on the first try, 100% in both languages,
zero fallbacks, a 15.0s p50 — and, more valuable than any of those, the
tightest tail in the sweep at 19.2s p95. Its only soft number is typology
agreement at 80%, which costs nothing operationally because the typology
shown to the analyst comes from the rule engine, not the model. If this
project ran one model in production, it would run this one.

**Note the reversal.** The previous, smaller sweep named `gemma3:4b` the
surprise of this list on a 67% guardrail score. At ten samples it reads 10%.
Both numbers are reported honestly; the three-sample figure was simply too
small to carry the claim, and this is what sample size does to a benchmark.

**বাংলা:** আগের ছোট sweep-এ `gemma3:4b`-কেই চমক বলা হয়েছিল — guardrail ৬৭%।
দশটা নমুনায় সেটা ১০%। দুটোই সৎভাবে লেখা আছে; তিনটা নমুনা দাবিটা বইতে পারেনি।
নমুনার আকার বেঞ্চমার্কের সাথে এটাই করে।

### Finding 4 - a negative result: almost every model under-writes

**বাংলা:** ১৩টার মধ্যে ১০টা মডেল configured word band (১২০–৩২০) মিস করেছে।
Median ৬২–১৩০ শব্দ। এটা মডেলের দোষ নয় — এটা আমার prompt বা band-এর সমস্যা,
আর এটা বড় নমুনাতেও টিকে গেছে।

**English:** Ten of thirteen models missed the configured 120–320 word band,
with medians from 62 to 130 words. Only `phi4:latest` (130), `gemma3:27b`
(124) and `qwen3:14b` (120, exactly on the floor) reached it at all, and the
medians track model size almost monotonically — the band is not being
ignored, it is being out-competed by brevity in every model that cannot
easily fill it.

This is a finding about **this system**, not about the models, and the
thirteen-model sweep confirms rather than overturns it. Either the
instruction is not forceful enough against an evidence block of this size,
or a 120-word floor is unrealistic for an alert with two or three rule hits.
Both are testable:

**বাংলা:** এটা **এই সিস্টেমের** ত্রুটি, মডেলের নয় — আর ১৩টা মডেলের sweep সেটাকে
উল্টে দেয়নি, নিশ্চিত করেছে। হয় এত বড় প্রমাণের পাশে নির্দেশটা যথেষ্ট জোরালো নয়,
নয়তো দুই-তিনটা rule hit-ওয়ালা alert-এর জন্য ১২০ শব্দের সীমাটাই অবাস্তব। দুটোই
পরীক্ষা করে দেখা সম্ভব:

### Finding 5 - Bengali numerals appear unprompted

**বাংলা:** `mistral:7b` বাংলা সংখ্যায় (`৭,৫০,০০০`) লিখেছে, যদিও prompt-এ Western
digits চাওয়া হয়েছিল। Guardrail দুই লিপিই বোঝে, তাই সঠিক অঙ্ক পাস করে আর বানানো
অঙ্ক ধরা পড়ে।

**English:** In an earlier sweep `mistral:7b` wrote figures in Bengali-script digits
(`৭,৫০,০০০`) despite the prompt asking for Western digits so figures stay
machine-checkable. The guardrail handles both scripts — Python's `Decimal`
parses Unicode decimal digits, so `৯৫০০০০` and `950000` resolve to the
same value. A correct Bengali figure passes; an invented one is caught.

Found by this benchmark, and now covered by
`tests/unit/test_guardrail.py::TestBengaliNumerals`.

### What the benchmark fixed in the code

**বাংলা:** এই sweep চালিয়েই দুইটা আসল বাগ ধরা পড়েছে।

Running this sweep found two real defects that the unit tests had not:

1. **The guardrail rejected dates as monetary figures.** A correct
   narrative saying "on 2026-05-30" had `2026` checked against the
   evidence as an amount and the draft rejected. Every narrative citing a
   date would have failed — the exact false-rejection failure that gets a
   control switched off. Dates are now stripped before extraction, and a
   bare four-digit year in 1900–2099 is excluded while `2026.50` is still
   checked.

   **বাংলা:** একটা **সঠিক** খসড়ায় "on 2026-05-30" লেখা থাকলে guardrail `2026`
   সংখ্যাটাকে টাকার অঙ্ক ভেবে প্রমাণে খুঁজত, না পেয়ে খসড়াটা বাতিল করত। তারিখ
   লেখা আছে এমন **প্রতিটা** খসড়াই আটকে যেত — ঠিক এই ধরনের মিথ্যা প্রত্যাখ্যানের
   কারণেই মানুষ নিয়ন্ত্রণ বন্ধ করে দেয়। এখন তারিখ আগেই সরিয়ে নেওয়া হয়।

2. **Bengali numerals were unverified territory.** They turned out to
   work, but by accident rather than by design. Now asserted.

   **বাংলা:** বাংলা সংখ্যা (`৭,৫০,০০০`) কাজ করছিল ঠিকই, কিন্তু **দুর্ঘটনাক্রমে** —
   ডিজাইন করে নয়। এখন টেস্ট দিয়ে নিশ্চিত করা আছে।

## 19.5 Changing the sweep from .env - .env থেকে বদলানো

**বাংলা:** কোনো কোড বদলাতে হবে না। `backend/.env` এ এই ভ্যারিয়েবলগুলো আছে।

Nothing is hardcoded. Edit `backend/.env`:

```bash
# Models to sweep, in order. Add, remove or reorder freely.
BENCHMARK_MODELS=gemma3n:e2b,qwen3:4b,gemma3:4b,gemma3n:e4b,mistral:7b,qwen2.5:7b,llama3.1:8b,qwen3:8b,gemma3:12b,qwen3:14b,qwen2.5:14b,phi4:latest,gemma3:27b

# Alerts per model. Each is a real inference, so this multiplies runtime.
BENCHMARK_ALERTS_PER_MODEL=10

# Portfolio the benchmark alerts are drawn from.
BENCHMARK_PORTFOLIO_CUSTOMERS=300
BENCHMARK_PORTFOLIO_SUSPICIOUS=45

# Seconds before one narrative is abandoned.
BENCHMARK_TIMEOUT_SECONDS=300

# Where the JSON report lands, relative to backend/.
BENCHMARK_REPORT_DIR=../evaluation/reports
```

Then `make bench-models`. To benchmark a model that is not in the list,
`ollama pull` it and add its name — that is the whole change.

**বাংলা:** এরপর `make bench-models` চালান। তালিকায় নেই এমন মডেল মাপতে চাইলে
`ollama pull` করে নামটা যোগ করে দিন — পরিবর্তন বলতে এটুকুই, কোনো কোড ছোঁয়ার
দরকার নেই।

**Variables that also affect the result** (same file): `LLM_TEMPERATURE`,
`NARRATIVE_GUARDRAIL_ENABLED`, `NARRATIVE_MIN_WORDS`,
`NARRATIVE_MAX_WORDS`, `NARRATE_MIN_RISK_LEVEL`. Each is recorded in the
report's `configuration` block, so a report always carries the settings
that produced it.

**বাংলা:** উপরের ভ্যারিয়েবলগুলোও ফলাফল বদলে দেয়। প্রতিটা রিপোর্টের
`configuration` ব্লকে সেগুলো লেখা থাকে — অর্থাৎ রিপোর্ট নিজের সাথেই বয়ে নিয়ে
চলে কোন সেটিংসে সে তৈরি হয়েছিল। এটা ইচ্ছাকৃত: সেটিংস ছাড়া একটা সংখ্যার কোনো
মানে নেই।

## 19.6 Choosing a model - কোন মডেল বাছবেন

**বাংলা:** এটা নির্ভর করে আপনি কী চান — দ্রুত iteration, না নির্ভরযোগ্য draft।

| If you want | Use | Because |
|---|---|---|
| A fast development loop<br>**দ্রুত ডেভেলপমেন্ট** | `gemma3n:e2b` or `gemma3:4b` | 12.7s and 14.5s p50. Both write clean JSON in both languages. Use them while iterating on prompts, never for a draft an analyst will read — their guardrail pass rates are 30% and 10%<br>**বাংলা:** p50 ১২.৭ ও ১৪.৫ সেকেন্ড। দুটোই দুই ভাষায় পরিষ্কার JSON লেখে। prompt নিয়ে কাজ করার সময় ব্যবহার করুন — analyst-এর পড়ার draft-এর জন্য নয়, কারণ guardrail-এ ওরা মাত্র ৩০% ও ১০% |
| The best draft per second<br>**সেকেন্ড প্রতি সেরা draft** | `llama3.1:8b` | The outlier of this sweep: 90% guardrail — joint best, matching models three times its size — at 15.0s p50, with 100% JSON, zero fallbacks and both languages every time. If you run one model, run this one<br>**বাংলা:** এই sweep-এর ব্যতিক্রম: guardrail ৯০% — যৌথভাবে সেরা, তিনগুণ বড় মডেলের সমান — তাও p50 মাত্র ১৫.০ সেকেন্ডে, JSON ১০০%, fallback শূন্য, প্রতিবার দুই ভাষা। একটাই মডেল চালালে এটাই চালান |
| The most trustworthy draft<br>**সবচেয়ে নির্ভরযোগ্য draft** | `gemma3:27b` | The only model at 90% guardrail *and* 100% on JSON, typology and both languages. Costs 100.8s p50 and a 476.8s p95 tail — acceptable for a nightly batch, not for an analyst waiting at a screen<br>**বাংলা:** একমাত্র মডেল যার guardrail ৯০% **এবং** JSON, typology ও দুই ভাষায় ১০০%। দাম: p50 ১০০.৮ সেকেন্ড, p95 লেজ ৪৭৬.৮ সেকেন্ড — রাতের batch-এর জন্য ঠিক আছে, পর্দার সামনে বসা analyst-এর জন্য নয় |
| A balance<br>**মাঝামাঝি** | `phi4:latest` | 90% guardrail, 100% JSON and both languages, at 47.4s p50 — a third of `gemma3:27b`'s latency for the same guardrail score, giving up only typology agreement (80% against 100%)<br>**বাংলা:** guardrail ৯০%, JSON ও দুই ভাষায় ১০০%, p50 ৪৭.৪ সেকেন্ড — `gemma3:27b`-এর এক-তৃতীয়াংশ সময়ে একই guardrail স্কোর; শুধু typology-তে ছাড় (৮০% বনাম ১০০%) |
| To demonstrate why the guardrail exists<br>**guardrail কেন দরকার, দেখাতে** | `gemma3:4b` | 10% guardrail against 100% JSON. It writes perfectly formed, perfectly bilingual prose containing figures that are not in the evidence — the exact failure a reviewer's eye misses and a string comparison does not<br>**বাংলা:** guardrail ১০%, অথচ JSON ১০০%। সে নিখুঁত গঠনের, নিখুঁত দ্বিভাষিক গদ্য লেখে — যার ভেতরের অঙ্ক প্রমাণে নেই। ঠিক এই ভুলটাই মানুষের চোখ এড়ায়, string তুলনা এড়ায় না |
| To see a contract mismatch<br>**contract অমিল দেখতে** | `qwen3:4b` | Zero on every quality column, 10/10 fallbacks, because it emits `<think>` tags the strict JSON parser rejects. Not a bad model — an unsupported one, and the fallback path held<br>**বাংলা:** প্রতিটা মানের কলামে শূন্য, ১০-এ ১০ fallback — কারণ সে `<think>` ট্যাগ লেখে, যা কড়া JSON parser নেয় না। খারাপ মডেল নয় — অসমর্থিত মডেল; আর fallback পথটা ধরে রেখেছিল |

**Two findings worth stating plainly / দুটো কথা সোজাসুজি:**

1. **Size does not buy accuracy here.** `llama3.1:8b` at 8B matched
   `gemma3:27b` at 27B on guardrail (90% each) while running 6.7× faster.
   `gemma3:4b` at 3.9B scored 10% while `gemma3n:e2b` at 2B scored 30% —
   the same family, the smaller model ahead. Benchmark your own task;
   parameter count predicts little about it.
   **বাংলা:** এখানে বড় মডেল মানেই ভালো নয়। 8B-এর `llama3.1:8b` guardrail-এ
   27B-এর `gemma3:27b`-র সমান (দুটোই ৯০%), অথচ ৬.৭ গুণ দ্রুত। নিজের কাজের
   উপর নিজে মাপুন — parameter সংখ্যা দিয়ে অনুমান চলে না।

2. **The p95 tail, not the p50, decides the UX.** `gemma3:27b` is 100.8s
   at p50 but 476.8s at p95 — a near-eight-minute wait once in twenty.
   `llama3.1:8b` moves from 15.0s to 19.2s. Quote p95 in an SLO; quoting
   p50 hides the request that gets the complaint.
   **বাংলা:** ব্যবহারকারীর অভিজ্ঞতা ঠিক করে p95, p50 নয়। `gemma3:27b`-র
   p50 ১০০.৮ সেকেন্ড হলেও p95 ৪৭৬.৮ — বিশে একবার প্রায় আট মিনিটের অপেক্ষা।
   `llama3.1:8b`-র ক্ষেত্রে ১৫.০ থেকে ১৯.২ সেকেন্ড। SLO-তে p95 লিখুন।

**বাংলা:** এবং গুরুত্বপূর্ণ কথা — যেকোনো মডেল বেছে নিলেও **সিদ্ধান্ত বদলায় না**।
rule engine deterministic; মডেল শুধু গদ্য লেখে।

**English:** And the point worth repeating: **none of this changes a
decision.** Every alert, every score, every rule hit and every CTR/STR
flag in this table's runs was identical regardless of model, because the
rule engine produced them before any model was called. The table measures
only how well each model *writes up* a decision already made — which is
why a 0% guardrail score is a drafting problem an analyst catches, not a
missed filing.

## 19.7 CPU vs GPU, selected from .env - CPU না GPU - .env থেকে নির্বাচন

**বাংলা:** মডেল CPU-তে চলবে না GPU-তে, সেটা `backend/.env` থেকেই ঠিক করা
যায় — কোড বদলানো লাগে না, server restart-ও লাগে না। কিন্তু একটা সৎ সীমা
আছে: **Metal আর CUDA-র মধ্যে আপনি বাছতে পারবেন না।** ওটা ঠিক করে আপনার
hardware আর Ollama build। `.env` যা নিয়ন্ত্রণ করে তা হলো GPU আদৌ ব্যবহার
হবে কি না, কত layer যাবে, কোন device, আর CPU/memory knob-গুলো।

**English:** Whether the model runs on the CPU or the GPU is set in
`backend/.env`. One honest limitation first, because it is the question
people actually ask: you cannot choose *between* Metal and CUDA here.
Metal is what an Apple Silicon host offers, CUDA is what an NVIDIA host
offers, and the server binds to whichever its build supports. No client
setting can change that. What these variables do control is whether the
GPU is used at all, how much of the model goes to it, which device on a
multi-GPU host, and the CPU/memory knobs.

### The variables

**বাংলা:** নিচের ভ্যারিয়েবলগুলো `backend/.env`-এ। ফাঁকা রাখা মানে **"সার্ভার
নিজে ঠিক করুক"** — শূন্য (`0`) বসানোর সমান নয়, এটা মনে রাখা জরুরি।

| Variable / ভ্যারিয়েবল | Values / মান | What it does / কী করে |
|---|---|---|
| `LLM_ACCELERATOR` | `auto` (default), `gpu`, `cpu` | `auto` sends nothing and lets the server detect the hardware. `gpu` requests every layer. `cpu` forces zero GPU offload.<br>**বাংলা:** `auto` — সার্ভার নিজে হার্ডওয়্যার খুঁজে নেয়। `gpu` — সব স্তর GPU-তে। `cpu` — GPU একদমই নয় |
| `LLM_GPU_LAYERS` | blank (default), `0`, `1`–`999` | Layers to offload. Blank leaves it to the server. **Set explicitly, this overrides `LLM_ACCELERATOR`** — useful when the model is bigger than the VRAM and a partial offload is the right answer.<br>**বাংলা:** কয়টা স্তর GPU-তে যাবে। মান বসালে এটা `LLM_ACCELERATOR`-কে **অগ্রাহ্য করে** — মডেল VRAM-এর চেয়ে বড় হলে আংশিক offload-ই সঠিক উত্তর |
| `LLM_MAIN_GPU` | `0` (default)–`15` | Device index on a multi-GPU host. Ignored on Apple Silicon, which presents one unified-memory device.<br>**বাংলা:** একাধিক GPU থাকলে কোনটা। Apple Silicon-এ অগ্রাহ্য, কারণ সেখানে একটাই unified-memory ডিভাইস |
| `LLM_CPU_THREADS` | blank (default), `1`–`256` | Threads for the CPU-resident layers. Blank lets the server pick.<br>**বাংলা:** CPU-তে থাকা স্তরগুলোর জন্য কয়টা thread। ফাঁকা হলে সার্ভার বেছে নেয় |
| `LLM_NUM_CTX` | blank (default), `512`+ | Context window. Larger costs memory; too small silently truncates the evidence block.<br>**বাংলা:** মডেল একসাথে কতটুকু পড়তে পারবে। বড় করলে মেমোরি বেশি লাগে; **ছোট হলে প্রমাণের অংশটা চুপচাপ কেটে যায়** — এটাই বিপজ্জনক |
| `LLM_LOW_VRAM` | `false` (default), `true` | Trades speed for a smaller VRAM footprint on a constrained GPU.<br>**বাংলা:** কম VRAM-এর GPU-তে গতি কমিয়ে মেমোরি বাঁচায় |
| `LLM_FLASH_ATTENTION` | `false` (default), `true` | Faster attention where the build supports it.<br>**বাংলা:** সমর্থন থাকলে attention দ্রুত করে |

Blank means *"let the runtime decide"*, and that is deliberately not the
same as zero. Emptying a value to restore the default must not break
startup, so an empty string is normalised to "unset" rather than rejected.

**বাংলা:** ফাঁকা রাখা মানে **"রানটাইম নিজে ঠিক করুক"** — আর সেটা শূন্য লেখার
সমান নয়, ইচ্ছাকৃতভাবেই। ডিফল্টে ফেরার জন্য কেউ মান মুছে দিলে অ্যাপ চালু হতে
ব্যর্থ হওয়া উচিত নয়, তাই ফাঁকা স্ট্রিংকে বাতিল না করে "সেট করা হয়নি" ধরা হয়।

### Verifying it, instead of trusting it

**বাংলা:** `.env`-এর মান একটা **অনুরোধ**, নিশ্চয়তা নয়। তাই আসল অবস্থা দেখার
আলাদা কমান্ড আছে:

```bash
make llm-info
```

**English:** The configured value is a *request*. A CUDA-less machine
ignores `LLM_ACCELERATOR=gpu` without complaining, and a model larger
than the available VRAM is split across both devices whatever was asked
for. So `make llm-info` prints two tables: what was requested from
`.env`, and what the server reports about the model it actually loaded —
derived from the resident footprint it holds in VRAM versus in RAM. When
they disagree, the server is right.

On the M4 Pro this project was measured on:

| `LLM_ACCELERATOR` | Options sent | Placement the server reported |
|---|---|---|
| `auto` | `{}` | 100% GPU |
| `gpu` | `{"num_gpu": 999}` | 100% GPU |
| `cpu` | `{"num_gpu": 0}` | 100% CPU |

Those are observed, not predicted — the same model loaded three times and
read back from the server each time.

**বাংলা:** এই সংখ্যাগুলো **পর্যবেক্ষণ করা, অনুমান নয়** — একই মডেল তিনবার লোড
করে প্রতিবার সার্ভার থেকে পড়ে নেওয়া হয়েছে।

### The Docker caveat worth knowing before you debug it

**বাংলা:** macOS-এ container-এর ভিতরে Ollama চালালে **GPU পাবেন না**, যত
যাই set করুন।

**English:** Docker Desktop on macOS runs containers inside a Linux VM,
and that VM is not given access to Metal. A containerised model server on
a Mac is therefore CPU-only, and `LLM_ACCELERATOR=gpu` has no effect
there. This is a platform boundary, not a bug in this project, and it
catches people out because nothing errors — the narratives are simply slow.

To use the Apple GPU, run the model server on the host and point the
containers at it:

**বাংলা:** Apple GPU ব্যবহার করতে হলে মডেল সার্ভারটা **হোস্টে** চালান, আর
container-গুলোকে সেদিকে দেখিয়ে দিন:

```bash
ollama serve                 # on the host, not in a container
docker compose up -d         # without the llm profile
# backend/.env: OLLAMA_HOST=http://host.docker.internal:11434
```

On a Linux host with an NVIDIA GPU the container *can* reach it: uncomment
the `deploy.resources.reservations.devices` block on the `ollama` service
in `docker-compose.yml` (it needs the NVIDIA Container Toolkit installed),
after which `LLM_ACCELERATOR` and `LLM_GPU_LAYERS` apply normally.

**বাংলা:** Linux হোস্টে NVIDIA GPU থাকলে container **পৌঁছাতে পারে** —
`docker-compose.yml`-এ `ollama` সার্ভিসের `deploy.resources.reservations.devices`
অংশটা খুলে দিন (NVIDIA Container Toolkit লাগবে)। এরপর `LLM_ACCELERATOR` আর
`LLM_GPU_LAYERS` স্বাভাবিকভাবেই কাজ করবে।

### Why these are per-request, not startup flags

**বাংলা:** Ollama প্রতিটা কলেই hardware-সংক্রান্ত option নেয়, তাই সার্ভার
আলাদা করে কনফিগার না করে এই প্রজেক্ট প্রতি request-এ সেগুলো পাঠায়। ফল: CPU
থেকে GPU-তে বদলাতে শুধু `.env` এডিট করে API রিস্টার্ট করলেই হয় — মডেল সার্ভার
রিস্টার্ট বা আবার ডাউনলোড করতে হয় না।

রিপোর্টে **দুইটা** আলাদা ফিল্ড রাখা হয়েছে — কী চাওয়া হয়েছিল
(`accelerator_requested`) আর আসলে কী ব্যবহার হয়েছে (`accelerator_observed`)।
একটা ফিল্ড হলে রিপোর্ট "GPU" লিখে রাখত অথচ রান হয়তো চুপচাপ CPU-তে নেমে
গিয়েছিল — আর কোনটায় চলেছে না জানলে latency-র সংখ্যার কোনো মানে নেই।

**English:** Ollama accepts placement options on each call, so this
project sends them per request rather than configuring the server. The
practical consequence: changing the accelerator needs an edited `.env`
and a restarted API — not a restarted or re-pulled model server. The
accelerator a benchmark actually ran on is recorded in its JSON report for
the same reason, under `host.accelerator_requested` and
`host.accelerator_observed`. Two fields rather than one, because a report
that conflated them could state "GPU" about a run that quietly fell back
to the CPU, and latency figures are meaningless without knowing which
produced them.

---

# 20. The Whole Project in One Read - এক পড়াতেই পুরো প্রজেক্ট

> **আপনার প্রশ্ন / Your questions:** *"where are you adding code and
> calculation? full business logics, full project summary in very short,
> impact, flow diagram, ERD, how are you doing, keno eibave korlam? and
> r o ki ki feature add korte partam or r ki ki feature add korle best
> hobe? and scale kivabe kora holo? and further scale kivabe kora jabe?
> … jeno ekjon novice o just ekbar reading porle full project er sob
> kisui clearly bujhte pare."*
>
> এই অধ্যায়টা সেই উত্তর — উপরের ১–১৯ অধ্যায় হলো *কীভাবে বানাবেন*, আর এটা হলো
> *কী বানানো হয়েছে এবং কেন*। নতুন কেউ শুধু এই একটা অধ্যায় পড়লেই পুরো সিস্টেম
> বুঝে যাবে।
>
> Chapters 1–19 are the build. This one is the finished system: what it
> does, where every calculation lives, and why each decision went the way
> it did. Read only this and you can navigate the whole repository.

## 20.1 Summary in sixty seconds - ষাট সেকেন্ডে সারসংক্ষেপ

**বাংলা:** ব্যাংকের লেনদেন থেকে সন্দেহজনক আচরণ ধরা হয় **নির্দিষ্ট নিয়ম (rules)
দিয়ে — AI দিয়ে নয়**। AI শুধু ধরা-পড়া কেসের রিপোর্ট লেখে। তাই সিদ্ধান্ত সবসময়
একই, যাচাইযোগ্য ও নিয়ন্ত্রকের কাছে ব্যাখ্যাযোগ্য।

**English:** Transactions go in. Seven deterministic rules decide what is
suspicious. An LLM (Large Language Model) writes *only* the prose of the report. The decision is
never the model's.

| | |
|---|---|
| **Problem**<br>**সমস্যা** | An analyst reads ~200 alerts/day and writes each STR (Suspicious Transaction Report) by hand<br>**বাংলা:** একজন বিশ্লেষককে দিনে ~২০০টা alert পড়তে হয়, আর প্রতিটা STR হাতে লিখতে হয় |
| **What it does**<br>**এটা কী করে** | Screens transactions, scores alerts, drafts a bilingual STR, routes it maker-checker<br>**বাংলা:** লেনদেন যাচাই করে, alert-এ স্কোর বসায়, দুই ভাষায় STR-এর খসড়া লেখে, আর maker-checker পথে পাঠায় |
| **The one idea**<br>**মূল কথা একটাই** | **Rules decide. The model only writes.**<br>**বাংলা:** **নিয়ম সিদ্ধান্ত নেয়। মডেল শুধু লেখে।** |
| **Measured**<br>**মাপা ফলাফল** | 454k txn/sec · recall 1.000 · precision 0.966 · 99.63% fewer LLM calls — **528-case sweep**<br>**বাংলা:** সেকেন্ডে ৪.৫৪ লাখ লেনদেন · recall ১.০০০ · precision ০.৯৬৬ · LLM কল ৯৯.৬৩% কম — **৫২৮টা কেসে মাপা** |
| **Stack**<br>**প্রযুক্তি** | FastAPI · PostgreSQL 16 · Redis · React 18 · Ollama (local, $0)<br>**বাংলা:** সবটাই লোকাল, খরচ শূন্য — কোনো cloud API লাগে না |
| **Scale proof**<br>**স্কেলের প্রমাণ** | 3,490 txns, 26 alerts, 45 audit rows live right now; 733 txns screened in **2.0 ms**<br>**বাংলা:** এই মুহূর্তে ডেটাবেসে ৩,৪৯০টা লেনদেন, ২৬টা alert, ৪৫টা audit সারি; ৭৩৩টা লেনদেন যাচাই হয়েছে **২.০ মিলিসেকেন্ডে** |

## 20.2 Why rules decide and the model only writes - কেন AI সিদ্ধান্ত নেয় না

**বাংলা:** একটা STR ভুল হলে ব্যাংকের জরিমানা হয়, লাইসেন্স যায়। LLM একই প্রশ্নে
দুইবার দুই উত্তর দিতে পারে — নিয়ন্ত্রককে "মডেল এমন বলেছে" বলা যায় না।

**English:** This is the decision the whole repository is built around, so
it is worth one honest paragraph.

| Question a regulator asks | Rule engine | LLM |
|---|---|---|
| "Why was this flagged?"<br>**"এটা কেন চিহ্নিত হলো?"** | `R002: 3 deposits of 850,000 in 41h` | "It seemed unusual"<br>**"অস্বাভাবিক লাগল"** |
| "Run it again — same answer?"<br>**"আবার চালান — একই উত্তর আসবে?"** | Byte-identical, always<br>**বাংলা:** হুবহু এক, সবসময় | Not guaranteed<br>**বাংলা:** কোনো নিশ্চয়তা নেই |
| "Show the threshold you used"<br>**"কোন সীমা ব্যবহার করেছেন, দেখান"** | `BDT 1,000,000, >= inclusive` | Cannot<br>**বাংলা:** দেখাতে পারে না |
| "Who is accountable?"<br>**"দায় কার?"** | A documented, version-controlled rule<br>**বাংলা:** লিখিত, version-নিয়ন্ত্রিত একটা rule | Nobody<br>**বাংলা:** কারো না |

**বাংলা:** তাই **মডেল কোনো সিদ্ধান্ত দেখেই না**। সিদ্ধান্ত আগেই নেওয়া একটা
alert তার হাতে আসে, সে শুধু গদ্যটা লেখে। মডেল বন্ধ থাকলে, ভুল করলে বা একেবারে
না থাকলেও alert, স্কোর, typology আর CTR/STR পতাকা অপরিবর্তিত থাকে — শুধু গদ্যটা
template-এ নেমে আসে। এজন্যই `status: fallback` একটা **স্বীকৃত অবস্থা**, কোনো
বিভ্রাট নয়।

So: **the model never sees a decision.** It receives an already-decided
alert and writes the narrative. If the model is down, wrong, or absent,
the alert, score, typology and CTR/STR flags are unchanged — only the
prose falls back to a template. That is why `status: fallback` is a
supported state and not an outage.

## 20.3 The flow - প্রবাহ

```mermaid
flowchart TD
    A["Transactions<br/>(CSV / API / generator)"] --> B{"Pydantic validation<br/>floats REJECTED"}
    B -->|invalid| B1["422 — never reaches the engine"]
    B -->|valid| C["Rule Engine<br/>R001…R007, pure functions"]
    C --> D["Score per RULE, not per hit<br/>cap 100"]
    D --> E{"Risk band"}
    E -->|"< 25"| F["low — no alert"]
    E -->|">= 25"| G["Alert created<br/>alert_id = f(evidence_hash)"]
    G --> H["Persist: alerts + rule_hits<br/>+ append-only audit_log"]
    H --> I{"risk >= HIGH?"}
    I -->|no| J["Stop. 99.63% stop here."]
    I -->|yes| K["LLM drafts narrative<br/>EN + BN"]
    K --> L{"Guardrail:<br/>every figure in evidence?"}
    L -->|no| M["REJECT -> template fallback"]
    L -->|yes| N["Narrative stored"]
    M --> O["Analyst reviews"]
    N --> O
    O --> P{"Maker-checker<br/>approver != drafter"}
    P --> Q["Filing: CTR / STR"]
```

**The same diagram, step by step / উপরের ছবিটা ধাপে ধাপে:**

| Step<br>**ধাপ** | What happens<br>**কী হয়** | Why<br>**কেন** |
|---|---|---|
| 1<br>**১** | Transactions arrive — CSV, API or the generator<br>**বাংলা:** লেনদেন আসে (CSV / API / জেনারেটর) | One entrance, so one place to validate<br>**বাংলা:** ঢোকার একটাই দরজা |
| 2<br>**২** | Pydantic validation — **floats rejected**<br>**বাংলা:** Pydantic যাচাই — **float বাতিল** | Bad input never reaches the engine at all<br>**বাংলা:** ভুল ইনপুট ইঞ্জিন পর্যন্ত পৌঁছায়ই না |
| 3<br>**৩** | The rule engine runs R001 to R007<br>**বাংলা:** Rule engine R001–R007 চলে | Pure functions, no side effects, no I/O<br>**বাংলা:** বিশুদ্ধ ফাংশন, কোনো পার্শ্বপ্রতিক্রিয়া নেই |
| 4<br>**৪** | Score **once per rule**, capped at 100<br>**বাংলা:** স্কোর — **প্রতি rule-এ একবার**, সর্বোচ্চ ১০০ | Counting the same rule repeatedly inflates the score<br>**বাংলা:** একই rule বারবার গুনলে স্কোর ফুলে যেত |
| 5<br>**৫** | Below 25, no alert is raised<br>**বাংলা:** ২৫-এর নিচে হলে alert হয় না | Most transactions stop right here<br>**বাংলা:** অধিকাংশ লেনদেন এখানেই থেমে যায় |
| 6<br>**৬** | Alert created, `alert_id = f(evidence_hash)`<br>**বাংলা:** Alert তৈরি, `alert_id = f(evidence_hash)` | Same evidence gives the same id, always<br>**বাংলা:** একই প্রমাণ → একই id, সবসময় |
| 7<br>**৭** | Persisted: alert, rule hits and an append-only audit row<br>**বাংলা:** সংরক্ষণ: alert + rule_hits + append-only audit_log | Nothing can be edited or deleted afterwards<br>**বাংলা:** মুছে ফেলা বা বদলানো যায় না |
| 8<br>**৮** | If the risk is below HIGH, **it ends here**<br>**বাংলা:** ঝুঁকি HIGH না হলে **এখানেই শেষ** | 99.63% stop here — the model is never called<br>**বাংলা:** ৯৯.৬৩% এখানে থামে — LLM ডাকাই হয় না |
| 9<br>**৯** | The LLM drafts the narrative in English and Bengali<br>**বাংলা:** LLM ইংরেজি + বাংলা খসড়া লেখে | Prose only, never a decision<br>**বাংলা:** শুধু গদ্য, কোনো সিদ্ধান্ত নয় |
| 10<br>**১০** | Guardrail: is every figure present in the evidence?<br>**বাংলা:** Guardrail: প্রতিটা অঙ্ক প্রমাণে আছে কি? | If not, the draft is rejected and a template is filed<br>**বাংলা:** না থাকলে খসড়া বাতিল, template বসে |
| 11<br>**১১** | An analyst reads it<br>**বাংলা:** বিশ্লেষক পড়েন | A human has the last word<br>**বাংলা:** মানুষ শেষ কথা বলে |
| 12<br>**১২** | Maker-checker: the approver is not the drafter<br>**বাংলা:** Maker-checker: অনুমোদনকারী ≠ খসড়াকারী | The database itself refuses the violation<br>**বাংলা:** ডেটাবেস নিজেই আটকায় |
| 13<br>**১৩** | Filing: CTR or STR<br>**বাংলা:** Filing: CTR / STR | The two are independent; neither depends on the other<br>**বাংলা:** দুটো স্বাধীন, একটা আরেকটার উপর নির্ভর করে না |

**বাংলা:** লক্ষ্য করুন তিনটা জায়গায় "না" বলা হয় — validation-এ, guardrail-এ,
আর maker-checker-এ। প্রতিটা আলাদা ধরনের ভুল আটকায়।

**English:** Three independent refusals, each catching a different class
of error: bad *input*, invented *figures*, unchecked *authority*. None can
cover for another, which is why all three exist.

## 20.4 The business logic - all seven rules - সাতটি রুল

**বাংলা:** প্রতিটা রুল একটা করে ফাইল, একটা করে বিশুদ্ধ ফাংশন। থ্রেশহোল্ড সব
`.env`-এ, তাই নিয়ম বদলালে কোড বদলাতে হয় না।

**English:** One rule, one file, one pure function. Every threshold is an
`.env` variable, so a regulatory change is a config edit, not a release.

| Rule | Name<br>**নাম** | Fires when<br>**কখন ধরা পড়ে** | Severity | Score | Code |
|---|---|---|---|---|---|
| **R001** | CTR (Cash Transaction Report) Threshold Breach<br>**নগদ লেনদেনের সীমা ছাড়ানো** | Any single cash transaction **≥ BDT (Bangladeshi Taka) 1,000,000**<br>**বাংলা:** একটি নগদ লেনদেনই **১০ লাখ টাকা বা তার বেশি** | medium | 25 | [r001_ctr_threshold.py](backend/src/screening/rules/r001_ctr_threshold.py) |
| **R002** | Structuring, also called smurfing<br>**ভাগ করে জমা দেওয়া** | **3 or more** cash transactions inside **[800,000, 1,000,000)** within any **48h** window<br>**বাংলা:** যেকোনো **৪৮ ঘণ্টায় ৩টি বা বেশি** নগদ লেনদেন, প্রতিটি ৮ লাখ থেকে ১০ লাখের মধ্যে — সীমার ঠিক নিচে থেকে বাঁচার চেষ্টা | high | 45 | [r002_structuring.py](backend/src/screening/rules/r002_structuring.py) |
| **R003** | High-risk jurisdiction<br>**উচ্চঝুঁকির দেশ** | The counterparty sits in **AF, IR, KP, MM or SY**<br>**বাংলা:** লেনদেনের অন্য প্রান্তটি উচ্চঝুঁকির তালিকাভুক্ত দেশে | high | 40 | [r003_high_risk_jurisdiction.py](backend/src/screening/rules/r003_high_risk_jurisdiction.py) |
| **R004** | Rapid movement, or pass-through<br>**টাকা ঢুকেই বেরিয়ে যাওয়া** | **85% or more** of a credit of **≥ 500,000** leaves again within **24h**<br>**বাংলা:** ৫ লাখ বা বেশি টাকা ঢোকার **২৪ ঘণ্টার মধ্যেই ৮৫%+ বেরিয়ে যায়** — অ্যাকাউন্টটা আসলে কেবল একটা সেতু | high | 40 | [r004_rapid_movement.py](backend/src/screening/rules/r004_rapid_movement.py) |
| **R005** | Velocity spike<br>**হঠাৎ লেনদেনের ঝড়** | **More than 15** transactions on any UTC calendar day<br>**বাংলা:** এক দিনে **১৫টির বেশি** লেনদেন | medium | 25 | [r005_velocity_spike.py](backend/src/screening/rules/r005_velocity_spike.py) |
| **R006** | Round amounts<br>**ছকে বাঁধা গোল অঙ্ক** | **4 or more** transactions of ≥ 100,000 that are exact multiples of **100,000**<br>**বাংলা:** **৪টি বা বেশি** লেনদেন, প্রতিটিই ঠিক লাখের গুণিতক — স্বাভাবিক ব্যবসায় এত নিখুঁত গোল অঙ্ক বিরল | low | 15 | [r006_round_amounts.py](backend/src/screening/rules/r006_round_amounts.py) |
| **R007** | Income mismatch<br>**আয়ের সাথে অমিল** | Turnover is **10 times or more** the declared monthly income multiplied by the months observed<br>**বাংলা:** ঘোষিত মাসিক আয়ের তুলনায় লেনদেনের পরিমাণ **১০ গুণ বা বেশি** | medium | 30 | [r007_income_mismatch.py](backend/src/screening/rules/r007_income_mismatch.py) |

**Risk bands:** `< 25` low (no alert) · `≥ 25` medium · `≥ 50` high ·
`≥ 80` critical · capped at **100**. Narration starts at **high**.

**বাংলা:** ঝুঁকির স্তর — ২৫-এর নিচে low (কোনো alert নয়) · ২৫+ medium ·
৫০+ high · ৮০+ critical · সর্বোচ্চ **১০০**। **high** থেকেই কেবল LLM
খসড়া লেখা শুরু করে — তার নিচে template।

### The four calculations that are easy to get wrong

**বাংলা:** এই চারটাই আসলে বাগ ছিল — ধরা পড়েছে, ঠিক হয়েছে, টেস্ট লেখা হয়েছে।

**English:** Each of these was a real defect found during the build. They
are the places where "obviously correct" code is wrong.

**1 — Score per rule, never per hit** · [scoring.py](backend/src/screening/scoring.py)

**বাংলা:** একই rule যতবারই ধরুক, স্কোরে সে **একবারই** গোনা হবে — তার সর্বোচ্চ
মানটা। তারপর সব rule-এর অবদান যোগ, শেষে সর্বোচ্চ ১০০-তে সীমা।

```python
# WRONG: four routine deposits each hit R001 -> 4 x 25 = 100 = CRITICAL
# RIGHT: collapse to one contribution PER RULE, then sum, then cap.
def score_by_rule(hits):
    contributions = {}
    for hit in hits:
        contributions[hit.rule_id] = max(contributions.get(hit.rule_id, 0), hit.score)
    return contributions

total = min(sum(score_by_rule(hits).values()), settings.risk_score_cap)  # cap 100
```
> Four ordinary salary deposits are not a crisis. Summing hits made the
> system scream at its own normal traffic.
>
> **বাংলা:** চারটা সাধারণ বেতন জমা কোনো সংকট নয়। hit যোগ করলে সিস্টেমটা নিজের
> স্বাভাবিক লেনদেন দেখেই চিৎকার করত।

**2 — Ratios by cross-multiplication, never division** · [r004_rapid_movement.py](backend/src/screening/rules/r004_rapid_movement.py)

**বাংলা:** ভাগ করে অনুপাত বের করলে গোল করতে হয়, আর গোল করলেই সীমার ঠিক নিচের
অঙ্কটা সীমা পেরিয়ে যায়। তাই ভাগ নয় — **গুণ করে** তুলনা, হুবহু।

```python
# WRONG: round(849_999.99 / 1_000_000, 4) == 0.8500 -> passes an 85% test it must fail
# RIGHT: never produce a ratio at all. Cross-multiply, exactly.
required = Decimal(str(settings.rapid_movement_outflow_ratio))   # 0.85
if moved < credit.amount * required:
    continue        # below threshold; the ratio is only computed for the
                    # evidence payload afterwards, never for the decision
```
> Rounding decided a filing. Cross-multiplying keeps it exact.
>
> **বাংলা:** গোল করার সিদ্ধান্তটাই filing-এর সিদ্ধান্ত হয়ে গিয়েছিল। গুণ করলে
> হিসাবটা নিখুঁত থাকে।

**3 — Money is `Decimal`, end to end, floats rejected** · [money.py](backend/src/common/money.py)

**বাংলা:** টাকা শুরু থেকে শেষ পর্যন্ত `Decimal` — ডেটাবেস থেকে ব্রাউজার পর্যন্ত।
কোথাও float এলে সেটা **রূপান্তর নয়, বাতিল**।

```
NUMERIC(20,2) -> Decimal (ROUND_HALF_UP) -> exact string + integer paisa -> branded TS Paisa
```
> `0.1 + 0.2 != 0.3`. A float anywhere in this chain makes the audit hash
> platform-dependent, so a float is a **validation error**, not a cast.
>
> **বাংলা:** `0.1 + 0.2` আর `0.3` সমান নয়। এই শেকলের যেকোনো জায়গায় একটা float
> ঢুকলে audit hash মেশিনভেদে বদলে যায় — তাই float এখানে **যাচাই-ত্রুটি**,
> রূপান্তরের বিষয় নয়।

**4 — Determinism: no wall clock, no random id** · [hashing.py](backend/src/common/hashing.py)

**বাংলা:** সময় ঘড়ি থেকে পড়া হয় না, id এলোমেলোভাবে বানানো হয় না। `as_of`
বাইরে থেকে দেওয়া হয়, আর `alert_id` প্রমাণের hash থেকেই তৈরি।

```python
evidence_hash = sha256_hex(evidence)                        # canonical_json inside:
                                                           # sorted keys, fixed separators
alert_id      = derive_alert_id(account_no, evidence_hash)  # NOT uuid4()
```
> `as_of` is an *argument*, never `datetime.now()`. Same input + same
> `as_of` = same `alert_id`, forever. That is what makes replay a proof.
>
> **বাংলা:** `as_of` একটা **argument**, কখনো `datetime.now()` নয়। একই ইনপুট
> আর একই `as_of` মানেই চিরকাল একই `alert_id` — এই কারণেই পুনরায় চালানোটা
> দাবি নয়, **প্রমাণ**।

## 20.5 The database - ডেটাবেস - ERD

**বাংলা:** ১০টা ডোমেইন টেবিল (+ `alembic_version`)। `transactions`
মাসভিত্তিক partitioned, `audit_log` append-only ও hash-chained।

**English:** Ten domain tables plus Alembic's own version table. The two
that carry the design: `transactions` is RANGE-partitioned by month, and
`audit_log` is append-only and hash-chained.

```mermaid
erDiagram
    CUSTOMERS      ||--o{ TRANSACTIONS : "has"
    SCREENING_RUNS ||--o{ ALERTS       : "produced"
    ALERTS         ||--o{ RULE_HITS    : "evidence for"
    ALERTS         ||--o{ NARRATIVES   : "drafts of"
    ALERTS         ||--o{ ALERT_DISPOSITIONS : "decisions on"
    ALERTS         ||--o{ FILINGS      : "reported as"
    NARRATIVES     ||--o| FILINGS      : "text of"
    USERS          ||--o{ ALERT_DISPOSITIONS : "decides"
    USERS          ||--o{ FILINGS      : "drafts / approves"
    USERS          ||--o{ AUDIT_LOG    : "acts in"

    CUSTOMERS {
        string id PK
        string customer_id UK
        numeric declared_monthly_income
        string kyc_risk_rating
        bool is_pep
    }
    TRANSACTIONS {
        string txn_id PK
        string account_no FK
        timestamptz occurred_at "RANGE partition key"
        numeric amount "NUMERIC(20,2)"
        string txn_type
        string counterparty_country
    }
    ALERTS {
        string id PK "ALT + 12 hex = f(account_no, evidence_hash)"
        string run_id FK
        string account_no
        timestamptz as_of "an argument, never now()"
        int total_score "0-100, capped"
        string risk_level
        string status
        bool requires_ctr "independent of STR"
        bool requires_str
        string evidence_hash "sha256 of canonical JSON"
        text rule_ids "varchar[] in PG, GIN indexed"
    }
    RULE_HITS {
        string alert_id FK
        string rule_id
        jsonb evidence "GIN indexed"
        int score
    }
    NARRATIVES {
        string alert_id FK
        text summary_en
        text summary_bn
        string status "generated | fallback | rejected"
        string model_used
    }
    ALERT_DISPOSITIONS {
        string alert_id FK
        string decided_by FK
        string outcome
        text rationale
        string previous_status
        string new_status
    }
    FILINGS {
        string filing_ref PK
        string alert_id FK
        string narrative_id FK
        string filing_type "CTR | STR"
        string status
        string drafted_by FK
        string approved_by FK "CHECK <> drafted_by"
        timestamptz submitted_at "CHECK requires approval"
    }
    AUDIT_LOG {
        bigint sequence PK
        string row_hash "sha256(content || prev_hash)"
        string prev_hash
        string action
    }
```

### Three database decisions worth defending - তিনটি ডেটাবেস সিদ্ধান্ত

**বাংলা:** ডেটাবেস ডিজাইনের তিনটা সিদ্ধান্ত, যেগুলো ইন্টারভিউতে ব্যাখ্যা করতে
পারলে আলাদা করে নজরে পড়বে। প্রতিটার পেছনে কারণ আছে — শখ নয়।

| Decision / সিদ্ধান্ত | Why / কেন | Where / কোথায় |
|---|---|---|
| **`transactions` RANGE-partitioned monthly**, bounds pinned to UTC midnight<br>**`transactions` টেবিল মাসে-মাসে ভাগ করা, সীমানা UTC মধ্যরাতে বাঁধা** | A monitoring query is always "this account, this window". Partition pruning turns a full scan into one or two partitions. Bounds at UTC midnight so a DST shift cannot move a row between months<br>**বাংলা:** AML-এর প্রশ্ন সবসময় "এই অ্যাকাউন্ট, এই সময়সীমা" — তাই মাসভিত্তিক ভাগ করলে পুরো টেবিল না খুঁজে এক-দুইটা ভাগ দেখলেই চলে। সীমানা UTC মধ্যরাতে বাঁধা, যাতে ঘড়ি এগোনো-পেছানোয় কোনো সারি ভুল মাসে চলে না যায় | [0001_initial_schema.py](backend/alembic/versions/0001_initial_schema.py) |
| **`audit_log` append-only + hash-chained**, `BEFORE UPDATE/DELETE` triggers + `REVOKE`<br>**`audit_log` শুধু যোগ হয়, hash-শিকলে বাঁধা** | `row_hash(n) = sha256(content(n) ‖ row_hash(n-1))`. Editing row 40 invalidates 41…n, so tampering is *located*, not just detected. Honest limit: tamper-**evident**, not tamper-proof — a superuser could recompute the tail. Anchoring the head externally is in the roadmap<br>**বাংলা:** প্রতিটা সারির hash-এ আগের সারির hash মেশানো। তাই ৪০ নম্বর সারি কেউ বদলালে ৪১ থেকে শেষ পর্যন্ত সব hash ভেঙে যায় — কারচুপি শুধু **ধরা পড়ে না, কোথায় হয়েছে সেটাও বলে দেয়**। সৎ স্বীকারোক্তি: এটা কারচুপি **প্রমাণযোগ্য** করে, **অসম্ভব** করে না — superuser চাইলে পুরো শিকলটা আবার হিসাব করে নিতে পারে | [models.py](backend/src/audit/models.py) |
| **Maker-checker as `CHECK` constraints on `filings`**, not service code<br>**অনুমোদনের নিয়ম ডেটাবেসে, সার্ভিস কোডে নয়** | Three constraints, not one: `approved_by <> drafted_by` (nobody approves their own filing), `(approved_by IS NULL) = (approved_at IS NULL)` (no half-approved row), and `submitted_at IS NULL OR approved_by IS NOT NULL` (nothing reaches the regulator unapproved). Service code can be bypassed by a script, a migration, or next year's refactor. A constraint cannot<br>**বাংলা:** একটা নয়, **তিনটা** নিয়ম — (১) নিজের খসড়া নিজে অনুমোদন করা যাবে না, (২) অর্ধেক-অনুমোদিত সারি থাকতে পারবে না, (৩) অনুমোদন ছাড়া কিছু নিয়ন্ত্রকের কাছে যাবে না। সার্ভিস কোড স্ক্রিপ্ট, migration বা আগামী বছরের রিফ্যাক্টরে বাইপাস হয়ে যায় — constraint হয় না | [filing_models.py](backend/src/alerts/filing_models.py) |

**বাংলা:** শেষেরটা মনে রাখার মতো — নিয়ম সার্ভিস লেয়ারে লিখলে কেউ স্ক্রিপ্ট দিয়ে
বাইপাস করতে পারে, কিন্তু ডেটাবেস constraint কেউ পারে না।

## 20.6 Where every piece of code lives - কোন কোড কোথায়

**বাংলা:** একটা জিনিস খুঁজছেন? এই টেবিলটাই যথেষ্ট।

**English:** The navigation map. Find anything in one hop.

| You want… | Go to |
|---|---|
| **Every threshold, every setting** (~100 vars)<br>**প্রতিটা থ্রেশহোল্ড ও সেটিং** | [backend/.env.example](backend/.env.example) → [config.py](backend/src/config.py) |
| **The decision logic**<br>**সিদ্ধান্তের যুক্তি — প্রতি rule-এ একটা ফাইল** | [screening/rules/](backend/src/screening/rules/) — one file per rule |
| **Scoring & risk bands**<br>**স্কোর ও ঝুঁকির স্তর** | [scoring.py](backend/src/screening/scoring.py) |
| **Determinism (hashes, ids)**<br>**hash ও id — পুনরাবৃত্তিযোগ্যতা** | [hashing.py](backend/src/common/hashing.py) |
| **Money handling**<br>**টাকার হিসাব** | [money.py](backend/src/common/money.py) · TS: [money.ts](frontend/src/shared/utils/money.ts) |
| **The pipeline that wires it together**<br>**পুরোটা জোড়া লাগানোর pipeline** | [screening/service.py](backend/src/screening/service.py) |
| **LLM prompt**<br>**LLM-কে দেওয়া নির্দেশ** | [prompts/narrative.py](backend/src/llm/prompts/narrative.py) |
| **Provider adapters** (ollama/gemini/openai/anthropic)<br>**কোন প্রোভাইডার — অদলবদলযোগ্য** | [providers.py](backend/src/llm/providers.py) |
| **CPU/GPU selection**<br>**CPU না GPU বাছাই** | [config.py](backend/src/config.py) → §19.7 · verify with `make llm-info` |
| **The guardrail that catches invented figures**<br>**বানানো অঙ্ক ধরার guardrail** | [guardrails/service.py](backend/src/guardrails/service.py) |
| **Audit chain + tamper check**<br>**অডিট চেইন ও কারচুপি যাচাই** | [audit/service.py](backend/src/audit/service.py) · `make verify-audit` |
| **HTTP surface**<br>**HTTP এন্ডপয়েন্ট** | [api/v1/router.py](backend/src/api/v1/router.py) |
| **Schema & migrations**<br>**ডেটাবেস স্কিমা ও migration** | [backend/alembic/versions/](backend/alembic/versions/) |
| **The UI**<br>**ইউজার ইন্টারফেস** | [frontend/src/features/](frontend/src/features/) |
| **Tests**<br>**টেস্ট** | [backend/tests/](backend/tests/) — 395 backend + 18 frontend |
| **Honest self-assessment, 24 defects**<br>**সৎ আত্মসমালোচনা** | [§23 of this guide](#23-honest-assessment---gaps-defects-and-what-comes-next---সৎ-মূল্যায়ন) |

## 20.7 How it scales - স্কেল কীভাবে করা হলো

**বাংলা:** সবচেয়ে বড় খরচ ছিল LLM কল। সেটা ৯৯.৬৩% কমানো হয়েছে — মডেল দ্রুত করে
নয়, **মডেলকে কম ডেকে**।

**English:** The interesting scaling work was not making anything faster.
It was removing work that never needed doing.

| Lever<br>**কৌশল** | Effect<br>**ফল** | How<br>**কীভাবে** |
|---|---|---|
| **Narrate only at HIGH and above**<br>**শুধু HIGH থেকে খসড়া** | **99.63% fewer LLM calls**<br>**বাংলা:** LLM কল ৯৯.৬৩% কম | A low or medium alert gets a template. The expensive path runs only where a human will actually read prose<br>**বাংলা:** low বা medium alert-এ template বসে। দামি পথটা কেবল সেখানেই চলে যেখানে মানুষ সত্যিই গদ্যটা পড়বে |
| **Cache keyed on `evidence_hash`**<br>**প্রমাণের hash দিয়ে cache** | Re-drafting identical evidence costs nothing<br>**বাংলা:** একই প্রমাণ আবার লিখতে খরচ শূন্য | Same evidence gives the same hash gives the same narrative. Deterministic ids make the cache *correct*, not merely fast<br>**বাংলা:** একই প্রমাণ → একই hash → একই খসড়া। deterministic id থাকার কারণেই cache-টা শুধু দ্রুত নয়, **নির্ভুল** |
| **Rules are pure and in-process**<br>**rule বিশুদ্ধ, একই প্রসেসে** | **422k–513k txn/sec**<br>**বাংলা:** সেকেন্ডে ৪.২২–৫.১৩ লাখ লেনদেন | No I/O inside a rule. Measured, not estimated<br>**বাংলা:** কোনো rule-এর ভেতরে ডিস্ক বা নেটওয়ার্ক নেই। মাপা, অনুমান নয় |
| **Monthly partitions and GIN (Generalized Inverted Index) indexes**<br>**মাসভিত্তিক পার্টিশন ও GIN ইনডেক্স** | Queue filters stay flat as rows grow<br>**বাংলা:** সারি বাড়লেও queue-র ছাঁকনি ধীর হয় না | `rule_ids @> ARRAY['R002']` hits the GIN index — verified on 200,000 rows: a Bitmap Index Scan, not a Seq Scan<br>**বাংলা:** ২ লাখ সারিতে query plan দেখে যাচাই করা হয়েছে — index সত্যিই ব্যবহার হচ্ছে |
| **The arq worker sits off the request path**<br>**worker অনুরোধের পথের বাইরে** | The API stays responsive<br>**বাংলা:** API সাড়া দিতে থাকে | A 19-second narrative never blocks an HTTP response<br>**বাংলা:** ১৯ সেকেন্ডের খসড়া লেখা কোনো HTTP উত্তরকে আটকে রাখে না |
| **Idempotency keys**<br>**পুনরাবৃত্তি ঠেকানোর চাবি** | A retry cannot double-ingest<br>**বাংলা:** আবার পাঠালেও দুইবার ঢোকে না | Protects the metrics, which is what makes every number above trustworthy<br>**বাংলা:** মাপগুলোকেই রক্ষা করে — এই কারণেই উপরের সংখ্যাগুলো বিশ্বাসযোগ্য |

**বাংলা:** লক্ষ্য করুন — গতি বাড়ানো নয়, *কাজ বাদ দেওয়া*। এটাই আসল স্কেলিং।

### The honest numbers

**বাংলা:** এই সংখ্যাগুলোর পাশে **সীমাবদ্ধতাও** লেখা আছে — ইচ্ছাকৃতভাবে। যে
সংখ্যার কোনো শর্ত নেই, সেটা সাধারণত মাপা হয়নি, দাবি করা হয়েছে।

| Metric / মাপকাঠি | Value / মান | Caveat / শর্ত |
|---|---|---|
| Rule throughput<br>**rule engine-এর গতি** | 454,125–513,492 txn/sec | In-process, Apple M4 Pro. The low end is the 60,334-transaction sweep, the high end a smaller one<br>**বাংলা:** একই প্রসেসে, Apple M4 Pro-তে। নিচের সংখ্যাটা ৬০,৩৩৪ লেনদেনের বড় sweep থেকে, উপরেরটা ছোট sweep থেকে — বড় ডেটায় গতি একটু কমে |
| Recall<br>**কতটা ধরতে পেরেছে** | **1.000** | 528 planted typologies, 0 missed. On synthetic data<br>**বাংলা:** ৫২৮টা পরিকল্পিত সন্দেহজনক ধরনের একটাও বাদ যায়নি। তবে এটা **কৃত্রিম ডেটা** |
| Precision<br>**কতটা নির্ভুলভাবে ধরেছে** | **0.966** (18 false positives of 528 alerts) | Deliberately lowered from 1.000 — see below<br>**বাংলা:** ৫২৮টার মধ্যে ১৮টা মিথ্যা সংকেত। ১.০০০ থেকে **ইচ্ছা করে নামানো** — কারণ নিচে |
| LLM call reduction<br>**LLM কল কতটা কমেছে** | **99.63%** | Versus narrating every alert<br>**বাংলা:** প্রতিটা alert-এ মডেল ডাকলে যা হতো, তার তুলনায় |
| Narrative latency<br>**একটা খসড়া লিখতে সময়** | ~19 s p50 | `llama3.1:8b` on the Metal GPU. A p50 is the middle value, not the worst — see [§19.3](#193-results---ফলাফল) for the p95 tail of every model<br>**বাংলা:** `llama3.1:8b`, Metal GPU-তে। অর্ধেক ক্ষেত্রে ১৯ সেকেন্ডের কমে — তবে p50 মাঝের মান, সবচেয়ে খারাপ নয় |

**Why precision was deliberately lowered from 1.000 to 0.966:** the
generator was too polite. Perfect precision measured *its* politeness, not
the engine's selectivity. Near-miss benign accounts were added until the
engine produced real false positives — a number that means something is
worth more than a perfect one that does not.

**বাংলা — কেন নিখুঁত স্কোর খারাপ লক্ষণ:** প্রথমে ডেটা জেনারেটর এত "ভদ্র" ছিল যে
নিরীহ লেনদেন কোনো সীমার ধারেকাছেও যেত না। তখন precision ১.০০০ এসেছিল — কিন্তু
সেটা ইঞ্জিনের গুণ মাপেনি, **জেনারেটরের ভদ্রতা** মেপেছিল। এরপর সীমার ঠিক
নিচে-নিচে থাকা নিরীহ অ্যাকাউন্ট যোগ করা হয়েছে, যতক্ষণ না ইঞ্জিন সত্যিকারের ভুল
করতে শুরু করে। **যে সংখ্যা কিছু বোঝায়, সেটা নিখুঁত কিন্তু অর্থহীন সংখ্যার
চেয়ে দামি।**

## 20.8 What a novice should take away - নতুনদের জন্য সারকথা

**বাংলা:** পাঁচটা কথা মনে রাখলেই যথেষ্ট।

| # | The lesson | Why it matters here |
|---|---|---|
| 1 | **Put the AI where it cannot do harm**<br>**AI-কে এমন জায়গায় বসান যেখানে সে ক্ষতি করতে পারে না** | The model writes prose; rules decide. Every regulator question has an answer.<br>**বাংলা:** মডেল গদ্য লেখে, সিদ্ধান্ত নেয় rule। তাই নিয়ন্ত্রকের যেকোনো প্রশ্নের উত্তর দেওয়া যায় |
| 2 | **Determinism is a feature you design for**<br>**একই ফলাফল বারবার — এটা ডিজাইন করে আনতে হয়** | No wall clock, no `uuid4`, canonical JSON. Replay becomes a proof.<br>**বাংলা:** ঘড়ির সময় নয়, `uuid4` নয়, canonical JSON। ফলে পুনরায় চালানোটাই একটা প্রমাণ হয়ে দাঁড়ায় |
| 3 | **Money is never a float**<br>**টাকা কখনো float নয়** | Rejected at every boundary, not cast.<br>**বাংলা:** প্রতিটা সীমানায় float **বাতিল** করা হয় — চুপচাপ রূপান্তর করা হয় না। রূপান্তর করলে ভুলটা লুকিয়ে যেত |
| 4 | **Put invariants in the database**<br>**অপরিবর্তনীয় নিয়ম ডেটাবেসে রাখুন** | A `CHECK` constraint outlives the service code that was supposed to enforce it.<br>**বাংলা:** `CHECK` constraint সার্ভিস কোডের চেয়ে বেশি দিন টেকে। কোড রিফ্যাক্টর হয়, constraint থেকে যায় |
| 5 | **Measure, then report honestly**<br>**মেপে দেখুন, তারপর সৎভাবে বলুন** | 24 defects, a 56% average guardrail pass rate, a model that failed 10 out of 10, and ten of thirteen models missing the word band are all published. A benchmark you cannot fail is marketing.<br>**বাংলা:** ২৪টা ত্রুটি, guardrail-এ গড়ে ৫৬%, একটা মডেলের ১০-এ ১০ ব্যর্থতা, আর ১৩টার মধ্যে ১০টা মডেলের শব্দসীমা মিস — সব প্রকাশ করা হয়েছে। যে বেঞ্চমার্কে ফেল করা অসম্ভব, সেটা বেঞ্চমার্ক নয়, বিজ্ঞাপন |

### The three refusals, one last time

```
Pydantic  -> bad INPUT           (floats, negatives, unknown types) -> 422
Guardrail -> invented FIGURES    (a number not in the evidence)     -> fallback
DB CHECK  -> unchecked AUTHORITY (approver == drafter)              -> 409
```

**বাংলা:** তিনটা "না" তিনটা আলাদা স্তরে — schema, service, database।
এটা ইচ্ছাকৃত: একটা ভুল, একটা রিফ্যাক্টর বা একটা শর্টকাট দিয়ে একসাথে দুটো
নিয়ন্ত্রণ বন্ধ করা যায় না। একই স্তরে তিনটা রাখলে একটা ভুলই তিনটাকে অকেজো
করে দিতে পারত।

Each lives in a different layer on purpose — schema, service, and
database — so no single mistake, refactor or bypass can disable more than
one of them.

**English:** If you remember one diagram from this guide, make it that
one. Everything else is implementation.

**বাংলা:** এই গাইড থেকে যদি একটাই ছবি মনে রাখেন, ওটাই রাখুন। বাকি সবটুকু
কেবল বাস্তবায়ন।

## 20.9 Run it yourself in four commands - চালিয়ে দেখুন

```bash
make env          # create .env files from the examples
make secret       # generate JWT_SECRET_KEY, paste into backend/.env
make up           # postgres + redis + api + worker + web, migrated
make llm-info     # confirm whether the model is on CPU or GPU
```

Then: <http://localhost:5173> · API docs at <http://localhost:8000/docs>

**বাংলা:** LLM ন্যারেটিভ চাইলে হোস্টে `ollama serve` চালান এবং রুট `.env`-এ
`COMPOSE_OLLAMA_HOST=http://host.docker.internal:11434` সেট করুন — Mac-এ
GPU পাওয়ার এটাই একমাত্র উপায় (§19.7)।

**English:** Without a model server the API runs rules-only and narratives
fall back to templates — a supported mode, not a failure. To get real
drafts on a Mac *with the GPU*, run `ollama serve` on the host and set
`COMPOSE_OLLAMA_HOST=http://host.docker.internal:11434` in the root
`.env`, because a container on macOS cannot reach Metal.

| Verify | Command | Proves |
|---|---|---|
| Tests<br>**টেস্ট** | `make test` | 395 backend + 18 frontend<br>**বাংলা:** সব টেস্ট পাশ করছে কি না |
| Audit integrity<br>**অডিট অখণ্ডতা** | `make verify-audit` | Hash chain INTACT, tampering located<br>**বাংলা:** hash চেইন অটুট কি না, আর কেউ ঘাঁটলে ঠিক কোন সারিতে — সেটা দেখায় |
| Determinism<br>**পুনরাবৃত্তিযোগ্যতা** | `POST /api/v1/screening/verify/{alert_id}` | Stored verdict reproduces exactly<br>**বাংলা:** সংরক্ষিত সিদ্ধান্ত হুবহু আবার তৈরি হয় কি না |
| Accelerator<br>**CPU না GPU** | `make llm-info` | Requested *vs* actually used<br>**বাংলা:** আপনি যা চেয়েছেন আর সার্ভার আসলে যা ব্যবহার করছে — দুটো মিলছে কি না |
| Model quality<br>**মডেলের মান** | `make bench-models` | Per-model guardrail / JSON / Bengali rates<br>**বাংলা:** প্রতি মডেলের guardrail / JSON / বাংলার হার |

## 20.10 What else could be built - আর কী কী ফিচার যোগ করা যেত

> **আপনার প্রশ্ন / Your question:** *"r o ki ki feature add korte partam or
> r ki ki feature add korle best hobe?"*

**বাংলা:** তালিকা বানানো সহজ — কিন্তু আসল প্রশ্ন হলো **কোনটা আগে**। নিচে
value ÷ effort দিয়ে সাজানো, আর শেষে আছে **কোনটা যোগ করা উচিত নয়** — সেটাই
সবচেয়ে গুরুত্বপূর্ণ অংশ।

**English:** Anyone can list features. The useful answer is the order, and
the refusals. Ranked by value ÷ effort, with an honest "do not build this"
list at the end.

### Tier 1 - build these - এগুলো আগে

**বাংলা:** এই চারটা আগে। কারণ প্রতিটার **ভিত্তি ইতিমধ্যেই তৈরি** — ডেটা আছে,
স্কিমা আছে, এমনকি index পর্যন্ত আছে; শুধু শেষ টুকরোটা নেই। সবচেয়ে কম পরিশ্রমে
সবচেয়ে বেশি লাভ এখানেই।

| # | Feature / ফিচার | Why it is first / কেন আগে | Effort / পরিশ্রম |
|---|---|---|---|
| **1** | **PEP (Politically Exposed Person) rule (R008)**<br>**রাজনৈতিকভাবে প্রভাবশালী ব্যক্তির rule** | `customers.is_pep` is already stored, already populated, and there is even a composite index **`ix_customers_risk_pep`** built for it — but **no rule reads it**. An index exists for a query nobody runs. A PEP moving large sums is a textbook BFIU (Bangladesh Financial Intelligence Unit) indicator. The data, the index and the schema are done; only ~60 lines of rule are missing<br>**বাংলা:** কলামটা আছে, ডেটাও ভরা আছে, এমনকি ওর জন্য একটা composite index পর্যন্ত বানানো — **কিন্তু কোনো rule ওটা পড়েই না**। যে query কেউ চালায় না, তার জন্য index বসে আছে। প্রভাবশালী ব্যক্তি বড় অঙ্ক সরালে সেটা BFIU-র পাঠ্যবইয়ের সংকেত। ডেটা, index, schema — সব তৈরি; শুধু ~৬০ লাইনের rule-টা নেই | **Hours** |
| **2** | **Sanctions and watchlist name screening**<br>**নিষেধাজ্ঞা তালিকায় নাম মেলানো** | The largest *functional* gap. R003 screens the counterparty's **country**, not their **name**. No bank can operate without OFAC, UN and EU name screening, and fuzzy matching — Jaro-Winkler plus phonetic — on transliterated Bengali names is a genuinely hard and genuinely impressive problem<br>**বাংলা:** সবচেয়ে বড় **কার্যকরী** ফাঁক। R003 দেখে অন্য প্রান্তের **দেশ**, তার **নাম** নয়। নাম মিলিয়ে দেখা ছাড়া কোনো ব্যাংক চলতে পারে না — আর বাংলা নাম ইংরেজি বানানে লেখা হলে সেটা মেলানো সত্যিকারের কঠিন সমস্যা | Medium |
| **3** | **Filing export, CTR and STR to a file**<br>**CTR/STR ফাইল আকারে তৈরি করা** | There is a `filings` table, a maker-checker constraint, and no way to produce the document. A filing you cannot submit is not a filing. XML or CSV for the regulator, PDF for the case file<br>**বাংলা:** `filings` টেবিল আছে, maker-checker শর্ত আছে — কিন্তু নথিটা বানানোর কোনো উপায় নেই। যে filing জমা দেওয়া যায় না, সেটা filing নয় | Medium |
| **4** | **Prometheus metrics and one dashboard**<br>**পর্যবেক্ষণের মাপকাঠি ও ড্যাশবোর্ড** | The biggest *engineering* gap, already written up as [§23.6 item 1](#236-improvement-opportunities-ranked---উন্নতির-সুযোগ-ক্রম-অনুসারে). You cannot operate what you cannot see<br>**বাংলা:** সবচেয়ে বড় **কারিগরি** ফাঁক। যা দেখা যায় না, তা চালানোও যায় না | Low |

### Tier 2 - strong, once Tier 1 is done - Tier 1 শেষ হলে এগুলো

**বাংলা:** Tier 1 শেষ না করে এগুলোতে হাত দেওয়ার মানে নেই। এর মধ্যে ৫ নম্বরটা
সবচেয়ে গুরুত্বপূর্ণ — ওটাই একমাত্র ফিচার যা **নতুন ধরনের** অপরাধ ধরতে পারে।

| # | Feature / ফিচার | What it buys you / কী লাভ |
|---|---|---|
| 5 | **Counterparty network / graph analysis**<br>**কে কার সাথে লেনদেন করছে — জালের বিশ্লেষণ** | Catches what per-account rules structurally **cannot**: layering spread across many accounts. A ring of accounts each staying under every threshold is invisible to R001–R007 by design. This is the one feature that adds a *new class* of detection<br>**বাংলা:** অ্যাকাউন্ট-ভিত্তিক rule যা **গঠনগতভাবেই ধরতে পারে না** — অনেক অ্যাকাউন্টে ছড়িয়ে দেওয়া layering। একদল অ্যাকাউন্ট যদি প্রত্যেকে সব সীমার নিচে থাকে, R001–R007 তাদের দেখতেই পাবে না |
| 6 | **Disposition feedback → threshold tuning**<br>**বিশ্লেষকের সিদ্ধান্ত থেকে সীমা শেখা** | Analysts already record outcomes. Feeding "confirmed false positive" back into a recommended threshold closes the loop and makes precision improve with use ([§23.6 item 8](#236-improvement-opportunities-ranked---উন্নতির-সুযোগ-ক্রম-অনুসারে))<br>**বাংলা:** বিশ্লেষকরা এমনিতেই ফলাফল লিখে রাখেন। "এটা মিথ্যা সংকেত ছিল" তথ্যটা ফিরিয়ে দিলে সীমা নিজে থেকেই উন্নত হয় |
| 7 | **Alerting: email / webhook on CRITICAL**<br>**জরুরি alert-এ ইমেইল বা webhook** | Nothing currently pushes. A critical alert waits for someone to open a browser<br>**বাংলা:** এখন কিছুই নিজে থেকে জানায় না — কেউ ব্রাউজার না খোলা পর্যন্ত জরুরি alert বসে থাকে |
| 8 | **Case notes, attachments, full case lifecycle**<br>**কেস নোট, সংযুক্তি, পুরো কেস জীবনচক্র** | Dispositions exist; the narrative *around* a decision does not<br>**বাংলা:** সিদ্ধান্ত রাখার ব্যবস্থা আছে, কিন্তু সিদ্ধান্তের **আশেপাশের** নথি রাখার নেই |
| 9 | **Regulator acknowledgement tracking**<br>**নিয়ন্ত্রক পেয়েছে কি না, তার হিসাব** | `regulator_ack_ref` is a column with no workflow behind it<br>**বাংলা:** `regulator_ack_ref` কলামটা আছে, কিন্তু পেছনে কোনো কাজের প্রবাহ নেই |

### Tier 3 - the honest probably not - যেগুলো যোগ করা উচিত নয়

**বাংলা:** এই অংশটাই ইন্টারভিউতে সবচেয়ে কাজে দেবে — কী **বাদ** দিয়েছেন আর কেন।

| Tempting feature<br>**লোভনীয় ফিচার** | Why it is a trap here<br>**কেন এটা ফাঁদ** |
|---|---|
| **ML anomaly detection deciding alerts**<br>**ML দিয়ে alert-এর সিদ্ধান্ত নেওয়া** | It breaks the one idea the whole system rests on. "The model flagged it" is not an answer to a regulator. If added at all it must be **advisory only** — a hint on the analyst's screen that never creates, scores or closes an alert. The moment it influences a decision, every claim in §20.2 is void<br>**বাংলা:** পুরো সিস্টেমটা যে একটামাত্র ভাবনার উপর দাঁড়ানো, এটা সেটাই ভেঙে দেয়। "মডেল চিহ্নিত করেছে" — নিয়ন্ত্রকের কাছে এটা কোনো উত্তর নয়। যোগ করতেই হলে **শুধু পরামর্শ হিসেবে** — বিশ্লেষকের পর্দায় একটা ইঙ্গিত, যা কোনো alert তৈরি করে না, স্কোর দেয় না, বন্ধও করে না |
| **An LLM reading transactions to "find" suspicion**<br>**LLM দিয়ে সন্দেহ "খুঁজে বের করা"** | The same failure, worse: non-deterministic, unauditable, and unable to cite a threshold<br>**বাংলা:** একই ভুল, আরও খারাপ রূপে — প্রতিবার ভিন্ন উত্তর, নিরীক্ষার অযোগ্য, আর কোন সীমা মেনে বলল সেটা দেখাতেই পারে না |
| **Multi-tenancy**<br>**একাধিক প্রতিষ্ঠান এক সিস্টেমে** | Real cost, no portfolio value. A bank runs one instance<br>**বাংলা:** খরচ সত্যিকারের, পোর্টফোলিওতে লাভ শূন্য। একটা ব্যাংক একটাই instance চালায় |
| **Splitting into microservices**<br>**মাইক্রোসার্ভিসে ভাঙা** | The bottleneck is not the monolith ([§20.11](#2011-how-it-scales-further---আরও-স্কেল-কীভাবে-করা-যাবে)). Splitting now buys network calls and distributed-tracing problems in exchange for nothing<br>**বাংলা:** আটকে যাওয়ার জায়গাটা monolith নয়। এখন ভাঙলে পাবেন নেটওয়ার্ক কল আর distributed tracing-এর ঝামেলা — বিনিময়ে কিছুই না |

**English:** The refusals are the point. A system that says *no* to an LLM
making decisions, with reasons, is more credible than one that says yes to
every feature on a slide.

**বাংলা:** **না বলাটাই আসল কথা।** যে সিস্টেম কারণসহ LLM-কে সিদ্ধান্ত নিতে
"না" বলে, সে স্লাইডের প্রতিটা ফিচারে "হ্যাঁ" বলা সিস্টেমের চেয়ে বেশি
বিশ্বাসযোগ্য।

## 20.11 How it scales further - আরও স্কেল কীভাবে করা যাবে

> **আপনার প্রশ্ন / Your question:** *"and further scale kivabe kora jabe?"*

**বাংলা:** §20.7-এ আছে **যা করা হয়েছে**। এটা হলো **এরপর কী ভাঙবে, কোন ক্রমে,
আর তখন কী করতে হবে**। অনুমান নয় — প্রতিটা দাবি কোডের সাথে মিলিয়ে দেখা।

**English:** §20.7 is what was done. This is what breaks next, in the
order it will actually break. Each claim below is checked against the
code, not guessed.

### The thing most people get wrong about this system's limits

**বাংলা:** রুল ইঞ্জিন সেকেন্ডে ~৫ লাখ লেনদেন করে। তাই **রুল কখনোই bottleneck
নয়** — ingestion আর database write আগে ভাঙবে, অনেক আগে।

**English:** The rule engine does 422k–513k txn/sec in-process. Nothing
else in the stack is within two orders of magnitude of that. So the
engine is **never** the constraint — and optimising it further would be
pure waste. Everything below is about the layers around it.

### Where it breaks, in order

**বাংলা:** স্কেল বাড়ালে **কোনটা আগে ভাঙবে, সেই ক্রমে** সাজানো। এটাই আসল
উত্তর — "আরও সার্ভার যোগ করব" নয়। যেটা আগে ভাঙে সেটা না সারিয়ে পরেরটা
সারানো অর্থহীন।

| # | Limit hit first / যা আগে ভাঙবে | Symptom / লক্ষণ | The fix / সমাধান |
|---|---|---|---|
| **1** | **Ingestion: HTTP, JSON and row-by-row inserts**<br>**ডেটা ঢোকানো — এক সারি করে** | Rules sit idle while inserts queue up<br>**বাংলা:** insert-এর সারি জমে, আর rule engine বসে থাকে | `COPY`-based bulk ingest instead of `INSERT`, and batch the upsert. The single biggest win available, because it attacks the actual bottleneck<br>**বাংলা:** `INSERT`-এর বদলে `COPY` দিয়ে একসাথে ঢোকানো। সবচেয়ে বড় লাভ এখানেই — কারণ এটাই আসল আটকে যাওয়ার জায়গা |
| **2** | **The partition calendar runs out**<br>**পার্টিশনের পঞ্জিকা ফুরিয়ে যায়** | Rows silently land in the unindexed `transactions_default`; queries get slow and **nothing errors**<br>**বাংলা:** সারিগুলো নীরবে index-হীন `transactions_default`-এ পড়তে থাকে; query ধীর হয়, কিন্তু **কোনো ত্রুটি দেখায় না** | Migration `0001` pre-creates **−24 to +18 months** and ships a `create_transaction_partition(date)` helper — but **nothing calls it at runtime**. Add a scheduled job, or `pg_partman`. A fuse with an eighteen-month delay and no alarm on it<br>**বাংলা:** যন্ত্রটা আগেই বানানো আছে, শুধু কেউ চালায় না। প্রায় ১৮ মাসের একটা নীরব ফিউজ — বাজবে না, শুধু ধীরে ধীরে ধীর হবে |
| **3** | **One Postgres serving both writes and the dashboard**<br>**লেখা আর ড্যাশবোর্ড একই ডেটাবেসে** | Queue and statistics queries compete with ingestion<br>**বাংলা:** queue আর পরিসংখ্যানের query ডেটা ঢোকানোর সাথে প্রতিযোগিতা করে | A read replica for the queue and dashboard, plus `BRIN` on `occurred_at` alongside partition pruning<br>**বাংলা:** পড়ার জন্য আলাদা replica, আর `occurred_at`-এ `BRIN` index |
| **4** | **Stateful rules need the account's history**<br>**কিছু rule-এর অ্যাকাউন্টের ইতিহাস লাগে** | R002, R004 and R005 load a window per account; memory and query cost grow with history<br>**বাংলা:** প্রতি অ্যাকাউন্টে একটা সময়-জানালা পড়তে হয়; ইতিহাস বাড়লে মেমরি আর query-র খরচও বাড়ে | Move from "load the account's transactions" to incremental state — Redis sorted sets per account, or Kafka with a streaming windower. **The rules stay pure functions**; only how their input is assembled changes<br>**বাংলা:** পুরো ইতিহাস পড়ার বদলে চলমান অবস্থা রাখা। **rule-গুলো বিশুদ্ধ ফাংশনই থাকে** — শুধু তাদের ইনপুট জোগাড়ের পদ্ধতি বদলায় |
| **5** | **LLM throughput**<br>**LLM-এর ক্ষমতা** | A narrative backlog builds up under an alert spike<br>**বাংলা:** alert-এর ঢল নামলে খসড়ার সারি জমে যায় | Already restricted to HIGH and above, a 99.63% reduction. Beyond that: more worker replicas, more Ollama replicas, or a hosted provider. The ~19 s per draft is irreducible<br>**বাংলা:** আগে থেকেই শুধু HIGH+ — ৯৯.৬৩% কম। এর পরে একটাই পথ: আরও worker, আরও Ollama, বা cloud provider। প্রতি খসড়ার ~১৯ সেকেন্ড কমানোর উপায় নেই |
| **6** | **The audit hash chain is a serialisation point**<br>**audit শেকল একসাথে দুইজন লিখতে পারে না** | One writer only, by construction<br>**বাংলা:** গঠনগতভাবেই একজনই লিখতে পারে | A real architectural tension, not an oversight: `row_hash(n)` depends on `row_hash(n-1)`, so the chain **cannot** be written in parallel. At volume, shard the chain — per day, or per entity type — and anchor each shard's head periodically. Parallelism costs you a single total order; that is the trade, and it should be made deliberately<br>**বাংলা:** এটা ভুলে যাওয়া নয়, সত্যিকারের স্থাপত্য-দ্বন্দ্ব: প্রতিটা সারির hash আগেরটার উপর নির্ভর করে, তাই সমান্তরালে লেখা **অসম্ভব**। বেশি চাপে শেকলটা ভাগ করতে হবে (দিন বা ধরন অনুযায়ী)। সমান্তরালতার দাম হলো একটাই সর্বজনীন ক্রম হারানো — এটা জেনে-বুঝে নেওয়ার সিদ্ধান্ত |

### What already scales without any work

**বাংলা:** কিছু জিনিস আগে থেকেই ঠিক করা আছে — নতুন করে কিছু করতে হবে না।

| Component<br>**অংশ** | Why it is already fine<br>**কেন এখনই ঠিক আছে** |
|---|---|
| **API** | Stateless. No in-process session, cache or counter. Add replicas behind a load balancer; nothing to change<br>**বাংলা:** কোনো অবস্থা মনে রাখে না — session, cache বা counter কিছুই প্রসেসের ভেতরে নেই। load balancer-এর পেছনে replica যোগ করুন, কোড বদলাতে হবে না |
| **Worker** | arq with Redis. `docker compose up --scale worker=N` and the jobs distribute themselves<br>**বাংলা:** arq আর Redis। একটা কমান্ডেই N সংখ্যক worker, আর কাজগুলো নিজেরাই ভাগ হয়ে যায় |
| **Rate limiting**<br>**অনুরোধের সীমা** | Redis-backed and keyed on the principal, so it is correct across replicas rather than per-process<br>**বাংলা:** Redis-এ রাখা আর ব্যবহারকারী ধরে গোনা — তাই অনেকগুলো replica চললেও হিসাবটা ঠিক থাকে |
| **Idempotency**<br>**পুনরাবৃত্তি ঠেকানো** | Keyed, so a retry landing on *any* replica cannot double-ingest<br>**বাংলা:** চাবি দিয়ে গোনা হয়, তাই আবার পাঠানো অনুরোধ যে replica-তেই পড়ুক, দুইবার ঢুকবে না |
| **Rules**<br>**রুল** | Pure functions with no I/O. They parallelise trivially because they share no state<br>**বাংলা:** বিশুদ্ধ ফাংশন, কোনো I/O নেই। কিছুই ভাগাভাগি করে না বলে সমান্তরালে চালানো তুচ্ছ কাজ |

### The order to do it in

```
1. COPY-based bulk ingest        <- attacks the real bottleneck
2. Schedule the partition helper <- removes a silent 18-month fuse
3. Prometheus metrics            <- you cannot tune what you cannot measure
4. Read replica                  <- only once metrics show contention
5. Streaming window state        <- only once per-account history actually hurts
```

**English:** Note that step 3 is instrumentation, not capacity. Every
step after it is conditional on what the metrics say — because the fastest
way to waste a month is to scale the part that was never slow.

**বাংলা:** লক্ষ্য করুন ৩ নম্বর ধাপটা ক্ষমতা বাড়ানো নয়, **মাপার ব্যবস্থা করা**।
তার পরের প্রতিটা ধাপ নির্ভর করে মাপ কী বলছে তার উপর — কারণ এক মাস নষ্ট করার
সবচেয়ে দ্রুত উপায় হলো যে অংশটা কখনো ধীর ছিল না, সেটাকে স্কেল করা।

**বাংলা:** আর সবচেয়ে বড় কথা — **রুল ইঞ্জিন কখনো অপ্টিমাইজ করতে যাবেন না**।
ওটা ইতিমধ্যেই বাকি স্ট্যাকের চেয়ে ১০০ গুণ দ্রুত।

---

# 21. The Three Controls in Detail - তিনটি নিয়ন্ত্রণ - বিস্তারিত

> **আপনার প্রশ্ন / Your question:** *"validation, guardrail, maker-checker
> k ki kaj kortese segula o detail likhe dio"*

**বাংলা:** §20.8-এ তিনটা "না বলার জায়গা" সংক্ষেপে আছে। এই অধ্যায়ে প্রতিটার
**ঠিক কী আটকায়, কোথায় বসে, কী আটকায় না** — মাপা সংখ্যাসহ।

**English:** §20.8 named the three refusals. This chapter is what each one
actually does: the exact inputs it rejects, the layer it sits in, and —
the part most documents skip — what it does **not** catch.

| | Control / নিয়ন্ত্রণ | Layer / স্তর | Answers with / উত্তর | Catches / কী আটকায় |
|---|---|---|---|---|
| 1 | **Validation**<br>**ইনপুট যাচাই** | Schema (Pydantic)<br>**স্কিমা স্তরে** | `422` | Bad **input**<br>**ভুল ইনপুট** — float, ঋণাত্মক, অজানা ধরন<br>**বাংলা:** বাদ পড়া filing; আর audit hash মেশিনভেদে আলাদা হয়ে যেত |
| 2 | **Guardrail**<br>**সংখ্যা যাচাই** | Service<br>**সার্ভিস স্তরে** | template fallback<br>**খসড়া বাতিল, template বসে** | Invented **figures**<br>**বানানো অঙ্ক** — প্রমাণে নেই এমন টাকা<br>**বাংলা:** চারটা সাধারণ নগদ জমা মিলে স্কোর CRITICAL হয়ে যেত |
| 3 | **Maker-checker**<br>**অনুমোদন যাচাই** | Database `CHECK`<br>**ডেটাবেস স্তরে** | `409` | Unchecked **authority**<br>**নিজের খসড়া নিজে অনুমোদন** |

Three different layers on purpose. A refactor, a bypassed service call or
a direct SQL write can defeat one — not all three.

**বাংলা:** তিনটা আলাদা স্তরে রাখা হয়েছে ইচ্ছাকৃতভাবে। একটা রিফ্যাক্টর, সার্ভিস
এড়িয়ে সরাসরি কল, বা সরাসরি SQL লেখা — যেকোনো একটাকে হারাতে পারে, তিনটাকে নয়।
তিনটাই যদি একই স্তরে থাকত, একটা ভুলেই তিনটা অকেজো হয়ে যেত।

## 21.1 Validation - the input gate - ইনপুট যাচাই

**বাংলা:** খারাপ ডেটা যেন ইঞ্জিনে **ঢুকতেই না পারে**। সবচেয়ে কড়া নিয়ম: টাকার
অঙ্কে `float` **কখনো** গ্রহণ করা হয় না — convert-ও করা হয় না, সরাসরি reject।

**Code:** [money.py](backend/src/common/money.py) · [schemas.py](backend/src/screening/schemas.py)

### What it rejects, exactly

| Input<br>**ইনপুট** | Verdict<br>**রায়** | Why<br>**কেন** |
|---|---|---|
| `2500000.55` (a JSON **float**) | **Rejected**<br>**বাতিল** | Binary floating point cannot hold `0.01`. `0.1 + 0.2 == 0.30000000000000004`. It is **not converted** — a conversion would hide that precision was already lost upstream<br>**বাংলা:** বাইনারি float `0.01` ধরে রাখতে পারে না। এটা **রূপান্তর করা হয় না** — রূপান্তর করলে ঢেকে যেত যে নির্ভুলতা আগেই হারিয়ে গেছে |
| `"-500.00"` | Rejected<br>**বাতিল** | A negative amount is a direction, not a value. Direction is `txn_type`<br>**বাংলা:** ঋণাত্মক অঙ্ক আসলে একটা দিক, পরিমাণ নয়। দিক বলার জন্য `txn_type` আছে |
| `"abc"`, `NaN`, `Infinity` | Rejected<br>**বাতিল** | Not a finite decimal<br>**বাংলা:** এগুলো কোনো সসীম দশমিক সংখ্যাই নয় |
| `"1000000000000.00"` | Rejected<br>**বাতিল** | Exceeds `MAX_MONEY_MAJOR` = `999999999999.99`, the `NUMERIC(20,2)` range **and** the JavaScript safe-integer limit in paisa<br>**বাংলা:** সর্বোচ্চ সীমা পেরিয়ে যায় — ডেটাবেসের `NUMERIC(20,2)` **এবং** পয়সায় হিসাব করলে JavaScript-এর নিরাপদ পূর্ণসংখ্যার সীমা, দুটোই |
| `"crypto_swap"` as `txn_type` | Rejected<br>**বাতিল** | Not in the enum — an unknown instrument must not be screened by rules written for known ones<br>**বাংলা:** তালিকায় নেই। অজানা ধরনের লেনদেনকে জানা ধরনের জন্য লেখা rule দিয়ে যাচাই করা চলে না |
| `"BGD"` as a country | Rejected<br>**বাতিল** | Must be ISO-3166-1 **alpha-2** (`BD`). A 3-letter code silently never matches the high-risk list<br>**বাংলা:** দুই অক্ষরের কোড লাগবে (`BD`)। তিন অক্ষরের কোড দিলে উচ্চঝুঁকির তালিকার সাথে **নীরবে** কখনোই মিলবে না |
| `"2500000.00"` (string) | **Accepted** → `Decimal("2500000.00")`<br>**গৃহীত** | Exact<br>**বাংলা:** হুবহু, কোনো ক্ষয় নেই |

```python
# The whole argument, in one function. From money.py:
if isinstance(value, float):
    raise MoneyError(
        "float is not accepted for a monetary amount — pass a string, "
        "int or Decimal (binary floating point cannot hold 0.01 exactly)"
    )
```

> **বাংলা:** লক্ষ্য করুন — float কে `Decimal`-এ **রূপান্তর করা হয় না**, বরং
> সরাসরি ভুল ধরা হয়। কারণ রূপান্তর করলে উপরের স্তরে যে নির্ভুলতা ইতিমধ্যে
> হারিয়েছে, সেটা ঢাকা পড়ে যেত।

### What validation does not catch

It checks **shape**, never **truth**. A perfectly-formed transaction
claiming BDT 900,000 that never happened passes every check here. Input
validation is not reconciliation, and nothing in this system pretends
otherwise.

**বাংলা:** এটা **গঠন** যাচাই করে, **সত্যতা** নয়। ৯,০০,০০০ টাকার একটা লেনদেন
যদি কখনো ঘটেই না থাকে, কিন্তু ফর্ম্যাট ঠিক থাকে — এই স্তর সেটা আটকাবে না।
ইনপুট যাচাই আর হিসাব মেলানো (reconciliation) এক জিনিস নয়, আর এই সিস্টেম
সেটা নিয়ে কোনো ভান করে না।

## 21.2 Guardrail - the figure check - সংখ্যা যাচাই

**বাংলা:** মডেল গদ্য লেখার সময় একটা **টাকার অঙ্ক বানিয়ে ফেলতে পারে**। এই
নিয়ন্ত্রণ ন্যারেটিভের প্রতিটা অঙ্ক evidence-এর সাথে মিলিয়ে দেখে। না মিললে
ড্রাফট বাতিল, template বসে।

**Code:** [guardrails/service.py](backend/src/guardrails/service.py)

### How it works, step by step

```
1. Strip IDENTIFIERS   ACC-003149, CUST000001, R001, ALT3AE04EC5FEA0
                       -> a token with BOTH a letter and a digit is an id
2. Strip DATES         2026-05-30, 2026  -> a year is not an amount
3. Expand SCALES       "10 lakh" -> 1000000 ; "2.5 crore" -> 25000000
4. Extract NUMBERS     2,500,000.00 / 850000 / ৳ 38,00,000
5. Drop < BDT 1,000    counts, percentages, hour counts, rule numbers
6. Compare to evidence exact match, 1% rounding tolerance,
                       or a sum of <= 4 evidence amounts
7. Any figure left unsupported -> REJECT the whole draft
```

**বাংলা:** ধাপ ১ আর ২ না থাকলে ভুল হতো — অ্যাকাউন্ট নম্বর আর সাল দুটোই
সংখ্যা, কিন্তু টাকা নয়।

### Measured over 528 alerts - ৫২৮টি অ্যালার্টে মাপা

Run it yourself: `make bench-deterministic`

| What was tested<br>**কী পরীক্ষা করা হলো** | Result<br>**ফল** | Reading<br>**ব্যাখ্যা** |
|---|---|---|
| **Clean** drafts — every figure genuinely in the evidence<br>**নির্ভুল খসড়া — প্রতিটা অঙ্কই সত্যিই প্রমাণে আছে** | **0.00%** wrongly rejected<br>**ভুল করে বাতিল ০.০০%** | The control costs nothing in false alarms<br>**বাংলা:** নিয়ন্ত্রণটা মিথ্যা সংকেতের দিক থেকে সম্পূর্ণ বিনামূল্যে |
| **Plausible** fake — a figure derived from a real amount (`base × 1.37`)<br>**বিশ্বাসযোগ্য মিথ্যা — আসল অঙ্ক থেকে বানানো** | **63.26%** caught<br>**৬৩.২৬% ধরা পড়ে** | The hard case. A mis-transcription stays close to a true value, so it can coincide with a legitimate sum of other evidence<br>**বাংলা:** এটাই কঠিন ক্ষেত্র। ভুল করে লেখা অঙ্ক আসল মানের কাছাকাছিই থাকে, তাই সেটা অন্য প্রমাণের বৈধ যোগফলের সাথে মিলে যেতে পারে |
| **Arbitrary** fake — an amount unrelated to any evidence<br>**একদম অসংলগ্ন মিথ্যা** | **94.70%** caught<br>**৯৪.৭০% ধরা পড়ে** | Outright hallucination is caught almost always<br>**বাংলা:** পুরোপুরি বানানো অঙ্ক প্রায় সবসময়ই ধরা পড়ে |

> **The honest limitation / সৎ স্বীকারোক্তি:** **বাংলা:** মডেল যদি একদম
> উল্টাপাল্টা অঙ্ক লেখে, ৯৫% ধরা পড়ে। কিন্তু যদি সত্যিকারের অঙ্কের *কাছাকাছি*
> ভুল লেখে, মাত্র ৬৩% ধরা পড়ে।
>
> **English:** This control is strong against hallucination and only
> moderate against transcription error — exactly the opposite of what you
> would assume from the name. The cause is step 6: allowing a figure to
> match a **sum of up to four** evidence amounts is necessary (a narrative
> legitimately says "deposits totalling X"), but it also means a wrong
> number near a right one can land on some subset sum by coincidence.
>
> Tightening it would raise false rejections, and a control that blocks
> correct filings is one an analyst switches off. **This number is
> published rather than tuned**, because 63% stated plainly is worth more
> than a tuned 99% that hides which failure mode it was tuned against.

### What the guardrail does not catch

| Not caught<br>**যা ধরা পড়ে না** | Why<br>**কেন** |
|---|---|
| A **wrong narrative with right numbers**<br>**সঠিক অঙ্ক, ভুল ব্যাখ্যা** | It checks figures, not reasoning. "Structuring" written over rapid-movement evidence passes<br>**বাংলা:** এটা অঙ্ক মেলায়, যুক্তি নয়। rapid-movement-এর প্রমাণের উপর "structuring" লিখে দিলেও পাস করে যাবে |
| A figure **below BDT 1,000**<br>**১,০০০ টাকার নিচের অঙ্ক** | Below the money floor; treated as a count rather than an amount<br>**বাংলা:** টাকার সর্বনিম্ন সীমার নিচে, তাই ওটাকে পরিমাণ নয় — গণনা ধরা হয় |
| **Omitted** evidence<br>**বাদ পড়া প্রমাণ** | It verifies what is present, never that everything material was mentioned<br>**বাংলা:** যা লেখা আছে তা যাচাই করে; যা লেখা **উচিত ছিল** অথচ লেখা হয়নি, সেটা ধরতে পারে না |
| **Typology** or risk-level claims<br>**ধরন বা ঝুঁকির স্তরের দাবি** | Those come from the rules, not the model — so there is nothing for the guardrail to verify<br>**বাংলা:** ওগুলো rule থেকে আসে, মডেল থেকে নয় — তাই guardrail-এর যাচাই করার কিছুই নেই |

**বাংলা:** মনে রাখবেন — এটা **গদ্য** পাহারা দেয়, **সিদ্ধান্ত** নয়। সিদ্ধান্ত
rule engine আগেই নিয়েছে।

## 21.3 Maker-checker - the authority check - অনুমোদন যাচাই

**বাংলা:** যে ফাইলিং ড্রাফট করেছে, সে নিজে সেটা **অনুমোদন করতে পারবে না**।
দুইজন আলাদা মানুষ লাগবেই। এটা সার্ভিস কোডে নয় — **ডেটাবেস constraint**-এ।

**Code:** [filing_models.py](backend/src/alerts/filing_models.py)

### Three constraints, not one

```sql
-- 1. Nobody approves their own filing.
CHECK (approved_by IS NULL OR approved_by <> drafted_by)

-- 2. No half-approved row: approver and timestamp arrive together.
CHECK ((approved_by IS NULL) = (approved_at IS NULL))

-- 3. Nothing reaches the regulator unapproved.
CHECK (submitted_at IS NULL OR approved_by IS NOT NULL)
```

**বাংলা:** উপরের তিনটা SQL নিয়ম ডেটাবেসেই বসানো। নিচে দেখুন কে কী চেষ্টা করলে
কী হয় — এগুলো অনুমান নয়, টেস্ট দিয়ে যাচাই করা।

| Attempt / যা চেষ্টা করা হলো | Outcome / ফলাফল |
|---|---|
| Analyst A drafts, Analyst A approves<br>**A খসড়া করল, A-ই অনুমোদন করল** | **Rejected** — constraint 1<br>**বাতিল** — নিজের খসড়া নিজে অনুমোদন করা যায় না |
| Approver set, `approved_at` left null<br>**অনুমোদনকারী আছে, সময় নেই** | **Rejected** — constraint 2<br>**বাতিল** — অর্ধেক-অনুমোদিত সারি থাকতে পারে না |
| `submitted_at` set, never approved<br>**অনুমোদন ছাড়াই জমা** | **Rejected** — constraint 3<br>**বাতিল** — অনুমোদন ছাড়া নিয়ন্ত্রকের কাছে কিছু যায় না |
| Analyst A drafts, Supervisor B approves<br>**A খসড়া করল, B অনুমোদন করল** | Accepted<br>**গৃহীত** — এটাই সঠিক পথ |

### Why in the database and not in the service

**বাংলা:** সার্ভিস কোড বাইপাস করা যায় — একটা স্ক্রিপ্ট, একটা migration, বা
পরের বছরের refactor। ডেটাবেস constraint বাইপাস করা যায় না।

**English:** This is the single most defensible decision in the project,
and the reasoning generalises far beyond AML:

- A service check protects **one code path**. The constraint protects the
  **table** — from the API, a migration, a maintenance script, a future
  refactor, and a developer with `psql` open.
- It cannot drift. Service code and its tests can both be changed by the
  same commit that breaks the rule; a constraint fails the write itself.
- It is **provable to an auditor**. "We validate this in the service" is a
  claim requiring a code review. `\d+ filings` is evidence.

**বাংলা — একই তিনটা কারণ:**

- সার্ভিসের যাচাই **একটা পথ** পাহারা দেয়। constraint পাহারা দেয় **টেবিলটাকে** —
  API, migration, রক্ষণাবেক্ষণের স্ক্রিপ্ট, ভবিষ্যতের refactor, আর `psql` খোলা
  ডেভেলপার — সবার হাত থেকে।
- এটা সরে যেতে পারে না। যে commit নিয়মটা ভাঙে, সেই একই commit সার্ভিসের কোড আর
  তার টেস্ট দুটোই বদলে দিতে পারে; constraint লেখাটাকেই ব্যর্থ করে দেয়।
- নিরীক্ষকের কাছে এটা **প্রমাণ করা যায়**। "আমরা সার্ভিসে যাচাই করি" — এটা একটা
  দাবি, যা যাচাই করতে কোড পড়তে হয়। `\d+ filings` নিজেই প্রমাণ।

> **Interview line:** "The maker-checker rule is a `CHECK` constraint, not
> a service-layer check. Service code protects a code path; a constraint
> protects the table. In compliance, the thing you must guarantee is that
> *no* path can write a self-approved filing — and only the database can
> promise that."
>
> **বাংলা:** "maker-checker নিয়মটা একটা `CHECK` constraint, সার্ভিসের যাচাই নয়।
> সার্ভিসের কোড একটা পথ রক্ষা করে; constraint রক্ষা করে টেবিলটাকে। কমপ্লায়েন্সে
> যা নিশ্চিত করতেই হয় তা হলো — **কোনো** পথ দিয়েই নিজে-অনুমোদিত filing লেখা যাবে
> না। আর এই প্রতিশ্রুতি একমাত্র ডেটাবেসই দিতে পারে।"

### What maker-checker does not do

It enforces that **two distinct user ids** were involved. It cannot know
whether the second person actually *read* anything, nor stop two
colleagues from rubber-stamping each other. Segregation of duties is a
control over *identity*, not over *diligence* — and conflating the two is
how compliance theatre starts.

**বাংলা:** এটা নিশ্চিত করে **দুইজন আলাদা মানুষ** জড়িত ছিল — ব্যস, এটুকুই।
দ্বিতীয়জন আদৌ পড়েছে কি না, সেটা জানার কোনো উপায় নেই; দুই সহকর্মী চোখ বুজে
একে অপরের কাজ অনুমোদন করে দিলেও আটকাবে না। দায়িত্ব পৃথকীকরণ **পরিচয়ের**
উপর নিয়ন্ত্রণ, **মনোযোগের** উপর নয় — এই দুটোকে এক ভাবলেই লোকদেখানো
কমপ্লায়েন্স শুরু হয়।

## 21.4 The three together - তিনটা একসাথে

**বাংলা:** একটা ভুল ধরা পড়ে **একবারই** — কিন্তু তিনটা আলাদা স্তরে বসানোর কারণ
হলো, একটা স্তর ভেঙে গেলেও বাকিগুলো দাঁড়িয়ে থাকে।

| | Validation | Guardrail | Maker-checker |
|---|---|---|---|
| **Lives in**<br>**কোথায় থাকে** | Pydantic schema | Service | PostgreSQL |
| **Runs**<br>**কখন চলে** | Every request<br>**প্রতি অনুরোধে** | Every narrative<br>**প্রতি খসড়ায়** | Every filing write<br>**প্রতি filing লেখায়** |
| **Failure**<br>**ব্যর্থ হলে** | `422` | Template fallback<br>**template বসে** | `409` |
| **Catches**<br>**কী ধরে** | Malformed input<br>**ভুল গড়নের ইনপুট** | Invented figures<br>**বানানো অঙ্ক** | Self-approval<br>**নিজের কাজ নিজে অনুমোদন** |
| **Measured**<br>**মাপা ফল** | 368 tests<br>**৩৬৮টি টেস্ট** | 0% false reject · 94.7% / 63.3% detection<br>**মিথ্যা প্রত্যাখ্যান ০%** | 3 constraints, test-verified<br>**৩টি constraint, টেস্টে যাচাই করা** |
| **Bypassable by**<br>**এড়ানো যায় কীভাবে** | Nothing (framework-level)<br>**কোনোভাবেই নয়** | Disabling the flag — logged, never silent<br>**বাংলা:** সুইচটা বন্ধ করে — তবে সেটা লগে থেকে যায়, নীরবে হয় না | Nothing short of `ALTER TABLE`<br>**বাংলা:** `ALTER TABLE` ছাড়া কোনোভাবেই নয় |
| **Cannot catch**<br>**যা ধরতে পারে না** | A well-formed lie<br>**সঠিক গড়নের মিথ্যা** | Wrong reasoning, right numbers<br>**ভুল যুক্তি, সঠিক অঙ্ক** | Rubber-stamping<br>**না পড়েই সই করে দেওয়া** |

### The order matters

```
Input  --> [Validation]  reject shape errors before anything is computed
            |
Decision -> rules only; no control needed because no model is involved
            |
Prose  --> [Guardrail]   reject invented figures before a human reads them
            |
Filing --> [Maker-checker] reject unchecked authority before submission
```

**বাংলা:** খেয়াল করুন — **সিদ্ধান্তের ধাপে কোনো নিয়ন্ত্রণ নেই**। দরকার নেই,
কারণ ওখানে কোনো মডেল নেই। নিয়ন্ত্রণ লাগে শুধু সেখানে যেখানে হয় বাইরের ইনপুট,
নয়তো মডেল, নয়তো মানুষ জড়িত।

**English:** The decision step has no control on it — and does not need
one, because nothing non-deterministic happens there. Controls exist
exactly where something outside the rules enters: external input, a
model, or a person. That is not an accident of the design; it **is** the
design.

## 21.5 Every benchmark column explained - বেঞ্চমার্কের প্রতিটা কলাম

> **আপনার প্রশ্ন / Your question:** *"existing bench mark er kon column er
> name ki bujhaite kaj a lage, segula o details bujai bole dio, jeno ekjon
> novice dekhle o clear bujhte pare"*

**বাংলা:** §19.3-এর টেবিলে প্রতিটা কলাম কী মাপে, **ভালো মানে কত**, আর কম হলে
**আসলে কী সমস্যা** — সব নিচে।

### The two benchmarks, and why they are separate

**বাংলা:** দুইটা আলাদা বেঞ্চমার্ক, কারণ খরচ আকাশ-পাতাল আলাদা।

| | `make bench-deterministic` | `make bench-models` |
|---|---|---|
| **Tests**<br>**কী পরীক্ষা করে** | The rule engine and the guardrail<br>**rule engine আর guardrail** | The LLM narrative layer<br>**LLM-এর গদ্য লেখার স্তর** |
| **Needs a model?**<br>**মডেল লাগে?** | **No**<br>**না** | Yes<br>**হ্যাঁ** |
| **Cost per case**<br>**প্রতি কেসে খরচ** | ~2 microseconds<br>**~২ মাইক্রোসেকেন্ড** | ~20 **seconds**<br>**~২০ সেকেন্ড** |
| **Sample size**<br>**নমুনার আকার** | **528 cases**<br>**৫২৮টি কেস** | 10 per model<br>**প্রতি মডেলে ১০টি** |
| **Why that size**<br>**এই আকার কেন** | Free, so test exhaustively<br>**বাংলা:** খরচ নেই, তাই যতটা সম্ভব বেশি | 13 models × 10 ≈ 1 hour; 500 each would be ~50 hours<br>**বাংলা:** ১৩ মডেল × ১০ = প্রায় এক ঘণ্টা; প্রতিটায় ৫০০ করলে প্রায় ৫০ ঘণ্টা |

> **এটাই আর্কিটেকচারের মূল যুক্তি / This asymmetry is the architecture's
> whole argument:** the parts that **decide** are cheap enough to test on
> 500+ cases; the part that is expensive to test **cannot decide
> anything**. If the model made decisions, the decision layer would be the
> one you could only afford to test 10 times.

### Deterministic benchmark columns

| Column | Measures | Good | What a bad number means |
|---|---|---|---|
| **Transactions screened**<br>**কতগুলো লেনদেন যাচাই হলো** | The sample size behind the throughput figure<br>**গতির সংখ্যাটা কত লেনদেনের উপর মাপা** | 60,334 | — |
| **Alerts raised**<br>**কতগুলো alert উঠল** | Test cases produced<br>**কতগুলো পরীক্ষার কেস তৈরি হলো** | ≥ 500 | Below 500 the rates are not statistics<br>**বাংলা:** ৫০০-র কম হলে হারগুলো আর পরিসংখ্যান থাকে না |
| **Throughput**<br>**গতি** | Transactions per second, best of 5 runs<br>**সেকেন্ডে কত লেনদেন, ৫ বারের সেরা** | ~458,000/s | A low value means a rule is doing I/O it should not<br>**বাংলা:** কম হলে বুঝতে হবে কোনো rule এমন I/O করছে যা তার করার কথা নয় |
| **Recall**<br>**কতটা ধরতে পারল** | Injected suspicious accounts caught, divided by all injected<br>**বসানো সন্দেহজনক অ্যাকাউন্টের কতভাগ ধরা পড়ল** | **1.000** | Below 1 means real laundering is **missed** — the worst failure there is<br>**বাংলা:** ১-এর নিচে মানে সত্যিকারের অপরাধ **বাদ পড়েছে** — সবচেয়ে খারাপ ব্যর্থতা |
| **Precision**<br>**কতটা নির্ভুলভাবে ধরল** | Truly suspicious, divided by all flagged<br>**চিহ্নিতদের কতভাগ সত্যিই সন্দেহজনক** | **0.966** | Low means analysts drown in false alerts and stop trusting the queue<br>**বাংলা:** কম হলে বিশ্লেষকরা মিথ্যা alert-এর স্রোতে ডুবে যান, আর সারিটাকেই অবিশ্বাস করতে শুরু করেন |
| **False positives**<br>**মিথ্যা সংকেত** | Flagged but benign<br>**চিহ্নিত, অথচ নিরীহ** | 18 | Deliberately non-zero — see below<br>**বাংলা:** ইচ্ছাকৃতভাবেই শূন্য নয় — কারণ নিচে |
| **False negatives**<br>**বাদ পড়া সন্দেহ** | Suspicious but missed<br>**সন্দেহজনক, অথচ ধরা পড়েনি** | **0** | Any value here is a regulatory failure<br>**বাংলা:** এখানে শূন্য ছাড়া যেকোনো সংখ্যাই নিয়ন্ত্রক-ব্যর্থতা |
| **False rejection rate**<br>**ভুল করে বাতিলের হার** | Correct drafts the guardrail wrongly blocked<br>**সঠিক খসড়া যেগুলো guardrail অন্যায়ভাবে আটকেছে** | **0.00%** | High means analysts switch the control off<br>**বাংলা:** বেশি হলে বিশ্লেষকরা নিয়ন্ত্রণটাই বন্ধ করে দেন |
| **Detection, plausible fake**<br>**বিশ্বাসযোগ্য মিথ্যা ধরা** | An evidence-derived wrong figure caught<br>**আসল অঙ্ক থেকে বানানো ভুল অঙ্ক ধরা পড়ল কি না** | 63.26% | The hard case; see [§21.2](#212-guardrail---the-figure-check---সংখ্যা-যাচাই)<br>**বাংলা:** এটাই কঠিন ক্ষেত্র |
| **Detection, arbitrary fake**<br>**অসংলগ্ন মিথ্যা ধরা** | An unrelated invented figure caught<br>**সম্পর্কহীন বানানো অঙ্ক ধরা পড়ল কি না** | 94.70% | Low means the control does not work at all<br>**বাংলা:** কম হলে বুঝতে হবে নিয়ন্ত্রণটা আদৌ কাজ করছে না |
| **Determinism**<br>**পুনরাবৃত্তি** | The same input screened twice<br>**একই ইনপুট দুইবার যাচাই করা** | **IDENTICAL** | Anything else voids the replay claim<br>**বাংলা:** অন্য কিছু হলে "আবার চালালে একই ফল" দাবিটাই বাতিল |

> **কেন precision ইচ্ছে করে কমানো হলো / Why precision was deliberately
> lowered:** **বাংলা:** জেনারেটর "ভদ্র" ছিল — তাই precision ১.০০০ আসত, কিন্তু
> সেটা ইঞ্জিনের দক্ষতা নয়, জেনারেটরের ভদ্রতা মাপত।
>
> **English:** `near_miss_accounts` were added — accounts built to *look*
> suspicious while breaching no rule. They push precision from 1.000 to
> 0.966 and produce those 18 false positives. A perfect score that measures
> your test data is worth less than an imperfect one that measures your
> engine.

### Model benchmark columns

| Column | Measures | Good | What a bad number means |
|---|---|---|---|
| **p50 s** | Median seconds per narrative<br>**প্রতি খসড়ায় মাঝারি সময়** | < 25 s | Above ~30 s it is a batch job, not a button<br>**বাংলা:** ~৩০ সেকেন্ড পেরোলে ওটা আর বোতাম নয়, রাতের batch |
| **p95 s** | The slowest one in twenty<br>**বিশটার মধ্যে সবচেয়ে ধীরটা** | Close to p50<br>**p50-র কাছাকাছি** | A big gap means unpredictable latency — worse for a queue than being uniformly slow<br>**বাংলা:** ব্যবধান বড় হলে দেরিটা অনিশ্চিত — সারির জন্য সেটা সমানভাবে ধীর হওয়ার চেয়েও খারাপ |
| **Guardrail** | Drafts where **every** figure traced back to the evidence<br>**যে খসড়াগুলোর প্রতিটা অঙ্ক প্রমাণে পাওয়া গেছে** | **100%** | **The most important column.** Below 100% the model invented money. **No model reached 100%**; the best were 90% and the average across 13 models was 56%<br>**বাংলা:** **সবচেয়ে গুরুত্বপূর্ণ কলাম।** ১০০%-এর নিচে মানেই মডেল টাকার অঙ্ক বানিয়েছে। **একটা মডেলও ১০০% ছোঁয়নি** — সেরা ৯০%, আর ১৩টার গড় ৫৬% |
| **JSON 1st** | Valid JSON without the repair path<br>**মেরামতের কোড ছাড়াই সঠিক JSON** | 100% | Low means fragile: it only works because of the fence-stripping repair<br>**বাংলা:** কম মানে ভঙ্গুর — মেরামতের কোড না থাকলে চলতই না |
| **Typology** | Agreement with the deterministic label<br>**rule থেকে পাওয়া লেবেলের সাথে মিল** | High<br>**বেশি** | Low means the label cannot be trusted; the rule-derived value is used instead, so this is a *quality* signal rather than a correctness risk<br>**বাংলা:** কম মানে মডেলের লেবেল বিশ্বাস করা যায় না — তখন rule থেকে পাওয়া মানটাই ব্যবহার হয়। তাই এটা **মানের** ইঙ্গিত, শুদ্ধতার ঝুঁকি নয় |
| **Bengali** | `summary_bn` really is Bengali — at least 15% of characters in U+0980–U+09FF<br>**বাংলা সারাংশটা সত্যিই বাংলা কি না** | 100% | The model answered in English or transliterated — unusable for a Bengali-reading officer<br>**বাংলা:** কম মানে মডেল ইংরেজিতে বা বাংলিশে উত্তর দিয়েছে — বাংলা-পড়া কর্মকর্তার কোনো কাজে আসবে না |
| **English** | `summary_en` really is Latin script — at least 60% of its letters<br>**ইংরেজি সারাংশটা সত্যিই ইংরেজি কি না** | 100% | The model answered in Bengali — or, as seen with Qwen models, in **Chinese**<br>**বাংলা:** কম মানে মডেল বাংলায় উত্তর দিয়েছে — কিংবা Qwen-এর ক্ষেত্রে দেখা গেছে, **চীনা ভাষায়** |
| **Both** | **One draft correct in both languages at once**<br>**একই খসড়ায় দুই ভাষাই ঠিক** | 100% | A model can score well on each language separately and still rarely get both right in the same draft. This is the column that reflects the actual requirement<br>**বাংলা:** আলাদা আলাদা ভাষায় ভালো স্কোর করেও একই খসড়ায় দুটো একসাথে ঠিক না-ও হতে পারে। আসল শর্তটা এই কলামেই ধরা পড়ে |
| **Words** | Median word count of the STR draft<br>**খসড়ার মাঝারি শব্দসংখ্যা** | 120–320 | Outside the band the filing is unusable in either direction — too thin to file, or too long to read<br>**বাংলা:** সীমার বাইরে গেলে দুইদিকেই অব্যবহার্য — হয় জমা দেওয়ার মতো পাতলা, নয় পড়ার মতো দীর্ঘ |
| **Fallback** | The model failed outright and a template was filed instead<br>**মডেল পুরোপুরি ব্যর্থ, template বসেছে** | **0** | Non-zero is survivable — the alert, its score and its evidence are unaffected. That is the architecture working, not failing<br>**বাংলা:** শূন্য না হলেও বিপদ নেই — alert, স্কোর আর প্রমাণ অটুট থাকে। এটা আর্কিটেকচারের ব্যর্থতা নয়, **কাজ করার প্রমাণ** |

> **একটা কলাম বাকিদের চেয়ে গুরুত্বপূর্ণ / One column outranks the rest:**
> **Guardrail**. A slow model is an inconvenience. A model that invents a
> monetary figure in a regulatory filing is a liability — and the weakest
> scores on this list (`gemma3:4b` at 10%, `gemma3n:e2b` and `mistral:7b`
> at 30%) are kept in the table precisely to show the control catching
> every one of them.

### Reading the rates honestly - হার পড়ার সময় সতর্কতা

**বাংলা:** n=10 মানে প্রতিটা হার ১০%-এর ধাপে ওঠানামা করে — ৯০% আর ১০০%-এর
পার্থক্য **একটা মাত্র** ড্রাফট।

**English:** With n=10 per model, every rate moves in steps of 10
percentage points and the 95% confidence interval is roughly ±30pp. So:

- **Trust** large gaps — 0% versus 100% guardrail is a real difference.
- **Do not trust** small ones — 90% versus 100% is one draft, not a
  ranking.
- The deterministic numbers above (n=528) *can* carry a fine distinction.
  The model numbers cannot, and are labelled with their sample size for
  exactly that reason.

**বাংলা — হার পড়ার তিনটা নিয়ম:**

- **বড় পার্থক্য বিশ্বাস করুন** — guardrail-এ ০% আর ১০০% সত্যিকারের পার্থক্য।
- **ছোট পার্থক্য বিশ্বাস করবেন না** — ৯০% আর ১০০% মানে একটা মাত্র খসড়ার তফাত,
  কোনো ক্রম নয়।
- উপরের deterministic সংখ্যাগুলো (n=৫২৮) সূক্ষ্ম পার্থক্য বইতে পারে। মডেলের
  সংখ্যাগুলো পারে না — তাই প্রতিটার পাশে নমুনার আকার লেখা আছে।

# 22. Roles and Permissions - RBAC - কে কী করতে পারবে

> **আপনার প্রশ্ন / Your question:** *"ei project a RBAC thakle kon role ki ki
> kaj korte parbe and kivabe korte parbe?"*

**বাংলা:** RBAC = **R**ole **B**ased **A**ccess **C**ontrol, অর্থাৎ ভূমিকা-ভিত্তিক
অনুমতি। সহজ কথায়: **কে** কী করতে পারবে, সেটা তার **পদ** দিয়ে ঠিক হয় — ব্যক্তি
দিয়ে নয়। এখানে চারটা ভূমিকা আছে, আর সেগুলো সাজানো **সিঁড়ির মতো**।

**English:** Four roles, ranked. The split is not decorative: an AML function
where one person can raise, clear and file an alert has no control at all.

## 22.1 The four roles - চারটি ভূমিকা

**বাংলা:** নিচের র‍্যাঙ্ক সংখ্যাটাই আসল চাবি। অনুমতি যাচাই হয়
**"অন্তত এই পদ"** নিয়মে — সমান হতে হয় না, বড় হলেও চলে।

| Rank | Role | বাংলা নাম | What this role is for / এই পদের কাজ |
|---|---|---|---|
| **0** | `analyst` | বিশ্লেষক | Works the queue: reviews alerts, investigates, drafts<br>**বাংলা:** সতর্কবার্তা পড়েন, তদন্ত করেন, খসড়া লেখেন। দিনের কাজটা এরাই করেন |
| **1** | `supervisor` | তত্ত্বাবধায়ক | Closes cases and sends drafts back for rework<br>**বাংলা:** কেস বন্ধ করতে পারেন, আর খসড়া ফেরত পাঠাতে পারেন। বিশ্লেষক নিজে কেস বন্ধ করতে পারেন না |
| **2** | `compliance_officer` | কমপ্লায়েন্স অফিসার | **The only role that can transmit a filing to the regulator**<br>**বাংলা:** **একমাত্র এই পদ নিয়ন্ত্রকের কাছে রিপোর্ট পাঠাতে পারে।** এটাই সবচেয়ে গুরুত্বপূর্ণ সীমারেখা |
| **3** | `admin` | প্রশাসক | Highest rank, inherits everything<br>**বাংলা:** সর্বোচ্চ পদ, সব অনুমতি পায় |

**Source:** [auth/constants.py](backend/src/auth/constants.py)

```python
_ROLE_RANK: dict[UserRole, int] = {
    UserRole.ANALYST: 0,
    UserRole.SUPERVISOR: 1,
    UserRole.COMPLIANCE_OFFICER: 2,
    UserRole.ADMIN: 3,
}

def at_least(self, floor: UserRole) -> bool:
    return self.rank >= floor.rank
```

**বাংলা — কেন র‍্যাঙ্ক, কেন হুবহু মিল নয়:** যদি অনুমতি যাচাই হতো
"role == supervisor" দিয়ে, তাহলে একটা নতুন উঁচু পদ যোগ করলেই সবচেয়ে
ক্ষমতাবান ব্যবহারকারী চুপচাপ **তালাবদ্ধ** হয়ে যেত। র‍্যাঙ্ক দিয়ে তুলনা করায়
সেই বাগটা অসম্ভব।

**English:** Ranked comparison, not exact matching — exact matching is how
adding a senior role silently locks out your most privileged users.

## 22.2 Who can do what - কোন পদ কী পারে

**বাংলা:** এই টেবিলটাই মূল উত্তর। ✅ মানে পারবে, ❌ মানে পারবে না। মনে রাখবেন
উপরের পদ নিচের সব অনুমতি **উত্তরাধিকারসূত্রে** পায়।

| Action / কাজ | analyst | supervisor | compliance officer | admin |
|---|:---:|:---:|:---:|:---:|
| View the alert queue<br>**সতর্কবার্তার তালিকা দেখা** | ✅ | ✅ | ✅ | ✅ |
| Open a full case file<br>**একটা কেসের পুরো নথি খোলা** | ✅ | ✅ | ✅ | ✅ |
| Assign or unassign a case<br>**কেস কাউকে দেওয়া বা ফেরত নেওয়া** | ✅ | ✅ | ✅ | ✅ |
| Record a disposition<br>**সিদ্ধান্ত লিপিবদ্ধ করা** | ✅ | ✅ | ✅ | ✅ |
| Generate an AI narrative draft<br>**AI দিয়ে খসড়া লেখানো** | ✅ | ✅ | ✅ | ✅ |
| Run screening / verify determinism<br>**screening চালানো, পুনরাবৃত্তি যাচাই** | ✅ | ✅ | ✅ | ✅ |
| **Close a case** (false positive / no action)<br>**কেস বন্ধ করা** | ❌ | ✅ | ✅ | ✅ |
| **Send a draft back for rework**<br>**খসড়া ফেরত পাঠানো** | ❌ | ✅ | ✅ | ✅ |
| **Browse the audit trail**<br>**অডিট ট্রেইল দেখা** | ❌ | ✅ | ✅ | ✅ |
| **File to the regulator**<br>**নিয়ন্ত্রকের কাছে পাঠানো** | ❌ | ❌ | ✅ | ✅ |
| **Verify the audit hash chain**<br>**অডিট শিকল যাচাই করা** | ❌ | ❌ | ✅ | ✅ |
| **Manage users** (create, rename, change role)<br>**ব্যবহারকারী ব্যবস্থাপনা** | ❌ | ❌ | ❌ | ✅ |
| **Deactivate / reactivate an account**<br>**অ্যাকাউন্ট নিষ্ক্রিয় বা সক্রিয় করা** | ❌ | ❌ | ❌ | ✅ |
| **Reset a forgotten password · clear a lockout**<br>**ভুলে যাওয়া পাসওয়ার্ড রিসেট · তালা খোলা** | ❌ | ❌ | ❌ | ✅ |
| Change **their own** password<br>**নিজের পাসওয়ার্ড বদলানো** | ✅ | ✅ | ✅ | ✅ |

**বাংলা — তিনটা কথা খেয়াল করুন:**

1. **বিশ্লেষক নিজে কেস বন্ধ করতে পারেন না।** যে সন্দেহ তুলেছে, সে-ই সেটা
   মিটিয়ে দিতে পারলে নিয়ন্ত্রণ বলে কিছু থাকে না।
2. **ফাইল করা শুধু কমপ্লায়েন্স অফিসারের।** নিয়ন্ত্রকের কাছে কিছু যাওয়া মানে
   ব্যাংকের আনুষ্ঠানিক বক্তব্য — এটা সবচেয়ে সংকীর্ণ দরজা।
3. **অডিট ট্রেইল বিশ্লেষক দেখতে পান না।** যার কাজ অডিট করা হচ্ছে, সে অডিট
   পড়তে পারলে সেটা আর স্বাধীন থাকে না।

## 22.3 How it is enforced - কীভাবে কার্যকর হয়

**বাংলা:** অনুমতি যাচাই হয় **তিনটা আলাদা জায়গায়**, আর তিনটা আলাদা জিনিস
আটকায়। শুধু একটা থাকলেই যথেষ্ট হতো না।

| # | Layer / স্তর | Enforces / কী আটকায় | Where / কোথায় |
|---|---|---|---|
| 1 | **Route guard**<br>**এন্ডপয়েন্ট পাহারা** | Minimum rank to call the endpoint at all<br>**বাংলা:** এই এন্ডপয়েন্ট ছোঁয়ার ন্যূনতম পদ | [auth/dependencies.py](backend/src/auth/dependencies.py) |
| 2 | **State machine**<br>**অবস্থার সিঁড়ি** | Which *transition* this rank may perform from this state<br>**বাংলা:** এই অবস্থা থেকে কোন পরিবর্তনটা এই পদ করতে পারে | [alerts/constants.py](backend/src/alerts/constants.py) |
| 3 | **Database `CHECK`**<br>**ডেটাবেস constraint** | Approver ≠ drafter, regardless of role<br>**বাংলা:** পদ যাই হোক, নিজের খসড়া নিজে অনুমোদন করা যাবে না | [alerts/filing_models.py](backend/src/alerts/filing_models.py) |

**বাংলা — কেন তিনটা, একটা নয়:** ভূমিকা আর পরিচয় **আলাদা প্রশ্ন**। স্তর ১-২
বলে *"এই পদের মানুষ এটা করতে পারে কি না"*। কিন্তু একজন কমপ্লায়েন্স অফিসার
নিজেই খসড়া লিখে নিজেই অনুমোদন করলে স্তর ১-২ তাকে আটকাবে না — কারণ পদ তো
ঠিকই আছে! সেটা আটকায় স্তর ৩, ডেটাবেসে। **পদ যথেষ্ট নয়, দুইজন আলাদা মানুষ
লাগবে।**

**English:** Role and identity are different questions. Layers 1–2 ask "may
this *rank* do this?"; only the database `CHECK` asks "were two *different
people* involved?" A compliance officer drafting and approving the same
filing passes both guards and is still rejected by the constraint.

### The route guard, in full - এন্ডপয়েন্ট পাহারার কোড

```python
async def guard(user: CurrentUser) -> User:
    if not user.role.at_least(minimum):
        raise AuthorizationError(
            f"This action requires the {minimum.value} role or above; "
            f"your role is {user.role.value}.",
            details={"required": minimum.value, "actual": user.role.value},
        )
    return user
```

**বাংলা:** ভুল হলে উত্তরে **কী দরকার ছিল আর আপনার কী আছে** — দুটোই বলা হয়।
ইচ্ছাকৃত: *"Forbidden"* লিখে ছেড়ে দিলে ব্যবহারকারী বুঝতেই পারেন না কার কাছে
যেতে হবে। এখানে গোপন করার কিছু নেই, কারণ পদের নামগুলো গোপনীয় তথ্য নয়।

> **গুরুত্বপূর্ণ / Important:** **বাংলা:** frontend-এ যে মেনু লুকানো থাকে,
> সেটা শুধু **দেখানোর** ব্যবস্থা — নিরাপত্তা নয়। ব্রাউজার থেকে যে কেউ সরাসরি
> API-তে অনুরোধ পাঠাতে পারে। আসল পাহারা সবসময় সার্ভারে।
>
> **English:** The frontend's guards are presentation only. A hidden button
> is not a control — anyone can call the API directly. The server is the
> enforcement, always.

## 22.4 The case lifecycle, role by role - কেস কোন পথে এগোয়

**বাংলা:** নিচের ছকটা পুরো কর্মপ্রবাহ। তীরের গায়ে লেখা আছে **সেই পদক্ষেপটা
নিতে ন্যূনতম কোন পদ লাগে**। এটা কোডে **ডেটা হিসেবে** লেখা, যুক্তি হিসেবে নয় —
তাই একজন রিভিউয়ার কোনো কোড না পড়েই পুরো জীবনচক্র বুঝতে পারেন।

```
OPEN ──────────── analyst ──────────→ IN_REVIEW
  │                                      │
  │                                   analyst
  │                                      ↓
  │                                  ESCALATED
  │                                      │
  │                                   analyst
  │                                      ↓
  │                              PENDING_APPROVAL
  │                                 │         │
  │                 compliance_officer   supervisor
  │                                 ↓         ↓
  │                              FILED    ESCALATED
  │                            (terminal)  (rework)
  │
  └── supervisor ──→ CLOSED_FALSE_POSITIVE / CLOSED_NO_ACTION
                              (terminal)
```

| From / যেখান থেকে | To / যেখানে | Minimum role / ন্যূনতম পদ | Meaning / মানে |
|---|---|---|---|
| `OPEN` | `IN_REVIEW` | `analyst` | Picks the case up<br>**বাংলা:** কেসটা হাতে নিলেন |
| `OPEN` | `CLOSED_FALSE_POSITIVE` | `supervisor` | Closed without review<br>**বাংলা:** না দেখেই বন্ধ — তাই উঁচু পদ লাগে |
| `IN_REVIEW` | `ESCALATED` | `analyst` | "This looks real"<br>**বাংলা:** "এটা সত্যিই সন্দেহজনক" |
| `IN_REVIEW` | `CLOSED_*` | `supervisor` | Analyst cannot close their own finding<br>**বাংলা:** নিজের তদন্ত নিজে বন্ধ করা যাবে না |
| `ESCALATED` | `PENDING_APPROVAL` | `analyst` | Draft submitted for approval<br>**বাংলা:** খসড়া অনুমোদনের জন্য পাঠানো |
| `ESCALATED` | `IN_REVIEW` | `supervisor` | Sent back down<br>**বাংলা:** আবার তদন্তে ফেরত |
| `PENDING_APPROVAL` | **`FILED`** | **`compliance_officer`** | **Transmitted to the regulator**<br>**বাংলা:** **নিয়ন্ত্রকের কাছে পাঠানো হলো** |
| `PENDING_APPROVAL` | `ESCALATED` | `supervisor` | Returned for rework<br>**বাংলা:** সংশোধনের জন্য ফেরত |
| `FILED` / `CLOSED_*` | — | — | Terminal; reopening is a **new case**<br>**বাংলা:** শেষ অবস্থা। আবার খুলতে হলে **নতুন কেস** |

**বাংলা — একটা সূক্ষ্ম কিন্তু জরুরি নকশা:** শেষ অবস্থা থেকে কোনো তীর বের হয়নি।
ফাইল করা রিপোর্ট "আনফাইল" করা যায় না — কারণ বাস্তবে সেটা **নিয়ন্ত্রকের কাছে
পৌঁছে গেছে**, আর পাঠানো জিনিস ফেরানো যায় না। নতুন তথ্য এলে নতুন কেস হবে।

**English:** Terminal states have no outbound arrows. A filed report cannot
be un-filed, because in reality it has already reached the regulator. New
information means a new case, not an edited old one.

### The API also tells you what you may do next

**বাংলা:** `GET /api/v1/alerts/{id}` উত্তরে একটা `allowed_transitions`
ফিল্ড থাকে, যেটা **আপনার পদ অনুযায়ী** হিসাব করা। তাই frontend-কে নিয়মগুলো
আলাদা করে জানতে হয় না — দুই জায়গায় নিয়ম লিখলে একদিন দুটো আলাদা হয়ে যেত।

```python
"allowed_transitions": _allowed_transitions(alert.status, user.role)
```

**English:** The server computes the permitted next moves for the caller's
own role and returns them. The UI renders buttons from that list rather
than re-implementing the rules — duplicated rules drift apart.

## 22.5 What RBAC here does not do - যা এই RBAC করে না

**বাংলা:** সৎ স্বীকারোক্তি। যেকোনো নিরাপত্তা ব্যবস্থার **সীমা** জানা না থাকলে
সেটার উপর বেশি ভরসা করে ফেলা হয়।

| Not covered / যা নেই | Why it matters / কেন গুরুত্বপূর্ণ |
|---|---|
| **No per-record scoping** | Any analyst can open any alert. A real bank scopes by branch, region or portfolio<br>**বাংলা:** যেকোনো বিশ্লেষক যেকোনো কেস খুলতে পারেন। আসল ব্যাংকে শাখা বা অঞ্চল অনুযায়ী ভাগ থাকে |
| **No four-eyes on *closing*** | Maker-checker covers filing, not closure. A supervisor can close alone<br>**বাংলা:** অনুমোদনের দুই-চোখ নিয়ম শুধু ফাইলিং-এ, কেস বন্ধ করায় নয় |
| **Ranking cannot express "sideways" roles** | A read-only external auditor does not fit a ladder. That needs permissions, not ranks<br>**বাংলা:** সিঁড়ি দিয়ে "পাশাপাশি" পদ বোঝানো যায় না — যেমন শুধু-পড়তে-পারা বাইরের নিরীক্ষক |
| **Diligence is not enforceable** | The system proves two ids acted. It cannot prove the second person *read* anything<br>**বাংলা:** সিস্টেম প্রমাণ করে দুইজন কাজ করেছে — দ্বিতীয়জন আদৌ পড়েছে কি না, সেটা নয় |

> **Closed since this chapter was first written / এই অধ্যায় লেখার পর যেটা সমাধান হয়েছে:** `admin` had no capability of its own — `RequireAdmin` was
> defined and never used. User administration now exists; see
> [§22.6](#226-user-administration---ব্যবহারকারী-ব্যবস্থাপনা).
> **বাংলা:** আগে `admin` পদটার নিজস্ব কোনো কাজ ছিল না। এখন ব্যবহারকারী
> ব্যবস্থাপনা যুক্ত হয়েছে — §২২.৬ দেখুন।

**বাংলা:** এগুলো লুকানো হয়নি, কারণ ইন্টারভিউতে *"আপনার RBAC-এর সীমা কী?"*
প্রশ্নের উত্তরে **"জানি না"** বলার চেয়ে এই তালিকাটা দেখানো অনেক শক্তিশালী।

## 22.6 User administration - ব্যবহারকারী ব্যবস্থাপনা

**বাংলা:** এই অংশটা `admin` পদের আসল কাজ। আগে পদটা ছিল কিন্তু **নিজস্ব কোনো
কাজ ছিল না** — এখন আছে। নয়টা এন্ডপয়েন্ট, আর তার সাথে তিনটা নিরাপত্তা নিয়ম।

**English:** What `admin` is actually for. Nine endpoints, three invariants,
and one security property that drove the whole design.

### The endpoints - এন্ডপয়েন্টগুলো

| Method · Path | Role | What it does / কী করে |
|---|---|---|
| `POST /auth/change-password` | any<br>**যে কেউ** | Rotate your own password; needs the current one<br>**বাংলা:** নিজের পাসওয়ার্ড বদলানো, বর্তমানটা দিয়ে |
| `GET /admin/users` | `admin` | Paged list, filter by role, status or name<br>**বাংলা:** তালিকা — পদ, সক্রিয়তা বা নাম দিয়ে ছাঁকা যায় |
| `GET /admin/users/{id}` | `admin` | One account<br>**বাংলা:** একজনের বিস্তারিত |
| `POST /admin/users` | `admin` | Create, and return a one-time password<br>**বাংলা:** নতুন অ্যাকাউন্ট, সাথে একবার-দেখানো পাসওয়ার্ড |
| `PATCH /admin/users/{id}` | `admin` | Rename, change role, or both<br>**বাংলা:** নাম বা পদ বদলানো |
| `POST /admin/users/{id}/deactivate` | `admin` | Revoke access, never delete<br>**বাংলা:** প্রবেশাধিকার বন্ধ, মুছে ফেলা নয় |
| `POST /admin/users/{id}/reactivate` | `admin` | Restore access, password untouched<br>**বাংলা:** আবার সক্রিয়, পাসওয়ার্ড অপরিবর্তিত |
| `POST /admin/users/{id}/reset-password` | `admin` | The forgotten-password path<br>**বাংলা:** ভুলে যাওয়া পাসওয়ার্ডের সমাধান |
| `POST /admin/users/{id}/unlock` | `admin` | Clear a failed-login lockout<br>**বাংলা:** বারবার ভুল লগইনের তালা খোলা |

### The forgotten-password flow - পাসওয়ার্ড ভুলে গেলে

**বাংলা:** আপনি ঠিক এই ব্যাপারটাই চেয়েছিলেন। নিচে ধাপে ধাপে, আর **সবচেয়ে
জরুরি কথাটা ধাপ ৪-এ**।

```
1. ব্যবহারকারী পাসওয়ার্ড ভুলে গেলেন
            ↓
2. admin: POST /admin/users/{id}/reset-password
            ↓
3. API একবারের জন্য একটা নতুন পাসওয়ার্ড ফেরত দেয়
   admin সেটা বিশ্বস্ত মাধ্যমে ব্যবহারকারীকে জানান
            ↓
4. ব্যবহারকারী ওটা দিয়ে লগইন করেন — কিন্তু আর কিছুই করতে পারেন না
   must_change_password = true, তাই সব এন্ডপয়েন্ট 403 দেয়
            ↓
5. POST /auth/change-password দিয়ে নিজের পাসওয়ার্ড বসান
            ↓
6. এখন সব স্বাভাবিক। admin-এর জানা পাসওয়ার্ডটা আর কাজ করে না
```

| Step | What the server does / সার্ভার কী করে |
|---|---|
| 2 → 3 | Generates a strong random password, stores only its Argon2id hash, returns the plaintext **once**<br>**বাংলা:** শক্তিশালী র‍্যান্ডম পাসওয়ার্ড বানায়, শুধু hash রাখে, মূল লেখাটা **একবারই** দেখায় |
| 3 | Stamps `password_changed_at`, which **ends every existing session** for that user<br>**বাংলা:** `password_changed_at` বসায় — ফলে ওই ব্যবহারকারীর **চালু সব সেশন বাতিল** হয়ে যায় |
| 3 | Clears any lockout in the same write, because a reset is also the answer to "I am locked out"<br>**বাংলা:** একই সাথে তালাও খুলে দেয় |
| 4 | Sets `must_change_password`, which refuses every route except `/auth/me`, change-password and logout<br>**বাংলা:** `must_change_password` বসায় — তিনটা ছাড়া সব পথ বন্ধ |
| 5 | Verifies the temporary password, enforces the strength policy, clears the flag<br>**বাংলা:** অস্থায়ী পাসওয়ার্ড মিলিয়ে দেখে, শক্তি যাচাই করে, পতাকা নামায় |

### Why the forced change is not optional - কেন বাধ্যতামূলক

> **বাংলা — এটাই সবচেয়ে গুরুত্বপূর্ণ যুক্তি:** admin যখন কারো পাসওয়ার্ড রিসেট
> করে, তখন admin **অন্য একজনের কার্যকর পাসওয়ার্ড জেনে ফেলে**। ওই অবস্থায়
> admin চাইলে ওই ব্যবহারকারী সেজে কাজ করতে পারে — আর অডিট লগে সেটা
> **ভুল মানুষের নামে** লেখা থাকবে।
>
> এটা সাধারণ কোনো অ্যাপে অসুবিধা; **AML সিস্টেমে এটা মারাত্মক**। কারণ
> maker-checker-এর পুরো ভিত্তিটাই হলো *"দুইটা আলাদা user id মানে দুইজন আলাদা
> মানুষ"*। admin যদি অন্যের পাসওয়ার্ড জানে, এই অনুমানটা আর সত্যি থাকে না —
> একজন মানুষই দুইটা পরিচয়ে খসড়া লিখে নিজেই অনুমোদন করতে পারে।
>
> তাই জানালাটা **খোলা রাখা যাবে না**। `must_change_password` সেই জানালা, আর
> প্রথম লগইনেই সেটা বন্ধ হয়ে যায়।

**English:** When an administrator resets a password they necessarily *know*
a working credential for somebody else's audit identity. In an ordinary
application that is untidy. Here it is serious, because maker-checker rests
entirely on "two distinct user ids implies two people" — and that implication
fails the moment one person holds two credentials. The flag closes the window
at first use.

**বাংলা — লক্ষ্য করুন সেশনটা একেবারে বন্ধ করা হয়নি:** অস্থায়ী পাসওয়ার্ড দিয়ে
লগইন **করা যায়** — কারণ পাসওয়ার্ড বদলাতে হলে ঢুকতেই হবে। শুধু ঢুকে আর কিছু
করা যায় না। পুরোপুরি আটকে দিলে ব্যবহারকারী কোনোদিনই নিজের পাসওয়ার্ড বসাতে
পারতেন না।

### Three invariants - তিনটি অলঙ্ঘনীয় নিয়ম

| # | Rule / নিয়ম | Why / কেন |
|---|---|---|
| 1 | **The last active admin cannot be deactivated or demoted**<br>**শেষ সক্রিয় admin-কে নিষ্ক্রিয় বা পদাবনত করা যাবে না** | Otherwise a routine tidy-up leaves a system nobody can administer, recoverable only by hand-editing the database<br>**বাংলা:** নাহলে একদিন এমন হবে যে সিস্টেম চালানোর মতো কেউ নেই — তখন সরাসরি ডেটাবেস ঘেঁটে ঠিক করতে হবে |
| 2 | **Nobody changes their own role or deactivates themselves**<br>**কেউ নিজের পদ বদলাতে বা নিজেকে নিষ্ক্রিয় করতে পারবে না** | Self-*promotion* is impossible anyway (admin is the top). Self-*demotion* is not, and it cannot be undone by the person who did it<br>**বাংলা:** নিজেকে উপরে তোলা এমনিতেই সম্ভব নয়। কিন্তু ভুল করে নিজেকে নামিয়ে ফেললে সেটা আর নিজে ঠিক করা যায় না |
| 3 | **A password somebody else issued is temporary**<br>**অন্যের দেওয়া পাসওয়ার্ড অস্থায়ী** | The reasoning above<br>**বাংলা:** উপরের যুক্তিটাই |

### Deliberate omissions - যা ইচ্ছা করে রাখা হয়নি

| Not built / যা নেই | Reason / কারণ |
|---|---|
| **No delete, only deactivate**<br>**মুছে ফেলার সুযোগ নেই** | Historical dispositions and filings name their author. A deleted row leaves those pointing at nothing — a hole in exactly the trail an examiner follows<br>**বাংলা:** পুরনো সিদ্ধান্ত ও ফাইলিং-এ কে করেছিল তা লেখা আছে। সারি মুছলে সেগুলো শূন্যের দিকে তাকিয়ে থাকবে |
| **No password retrieval**<br>**পাসওয়ার্ড আবার দেখার উপায় নেই** | Only the Argon2id hash is stored. A retrievable password means a readable password store<br>**বাংলা:** শুধু hash রাখা হয়, মূল পাসওয়ার্ড নয়। হারালে আবার রিসেট — সেটা সস্তা |
| **No maker-checker on role changes**<br>**পদ বদলে দুই-চোখ নিয়ম নেই** | A judged trade-off, not an oversight. The audit log records actor, before and after, so the change is attributable and detectable. Filing to the regulator is a different matter and *does* carry maker-checker, in the database<br>**বাংলা:** ইচ্ছাকৃত সিদ্ধান্ত। অডিট লগে কে, আগে কী, পরে কী — সব লেখা থাকে। নিয়ন্ত্রকের কাছে ফাইল করার ক্ষেত্রে কিন্তু দুই-চোখ নিয়ম আছেই |
| **No email delivery**<br>**ইমেইল পাঠানো নেই** | There is no mail server in this stack, so an invite link could not actually be delivered. Pretending otherwise would be a feature that silently does nothing<br>**বাংলা:** এই স্ট্যাকে মেইল সার্ভার নেই। থাকার ভান করলে সেটা এমন ফিচার হতো যা চুপচাপ কিছুই করে না |

### Where the code lives - কোড কোথায়

| Concern / বিষয় | File / ফাইল |
|---|---|
| Endpoints<br>**এন্ডপয়েন্ট** | [auth/admin_router.py](backend/src/auth/admin_router.py) |
| Invariants and audit writes<br>**নিয়ম ও অডিট** | [auth/admin_service.py](backend/src/auth/admin_service.py) |
| Temporary-credential gate, password epoch<br>**অস্থায়ী পাসওয়ার্ডের পাহারা** | [auth/dependencies.py](backend/src/auth/dependencies.py) |
| Password generation<br>**পাসওয়ার্ড তৈরি** | [auth/security.py](backend/src/auth/security.py) |
| The `must_change_password` column<br>**নতুন কলাম** | [0002_user_password_rotation.py](backend/alembic/versions/0002_user_password_rotation.py) |
| Tests<br>**টেস্ট** | [test_user_admin.py](backend/tests/integration/test_user_admin.py) — 18 cases |

# 23. Honest Assessment - Gaps Defects and What Comes Next - সৎ মূল্যায়ন

**বাংলা:** এই অধ্যায়টা প্রশংসার জন্য নয়। এখানে লেখা আছে প্রজেক্টটার **দুর্বলতা
কোথায়**, বানানোর সময় **কতগুলো আসল বাগ** ধরা পড়েছে, **কোন দাবিগুলো যাচাই করা
যায়নি**, আর পরের ধাপে **কী কী করা উচিত কোন ক্রমে**। একজন ইন্টারভিউয়ার এই
অধ্যায়টাই সবচেয়ে মনোযোগ দিয়ে পড়বেন — কারণ যে ডকুমেন্টে কোনো ফাঁক নেই, সেটা
ডকুমেন্ট নয়, বিজ্ঞাপন।

**English:** Everything up to here describes what the system does. This
chapter describes where it falls short, what broke while it was being built,
what could not be verified, and what should be done next and in what order.
It is the chapter a senior reviewer reads first, because a document with no
gaps in it is marketing rather than engineering.

> **এটাই একমাত্র মূল্যায়ন নথি / This is the only assessment document**
>
> **বাংলা:** আগে এই বিশ্লেষণটা `project-analysis.md` নামে আলাদা ফাইলে ছিল।
> দুই জায়গায় একই সংখ্যা রাখতে গেলে একদিন একটা পুরনো হয়ে যায়, আর পাঠক কোনটা
> সত্যি তা বুঝতে পারেন না। তাই পুরোটা এখানে আনা হয়েছে আর ওই ফাইলটা সরিয়ে
> দেওয়া হয়েছে — **একটাই সংখ্যা, একটাই জায়গা।**
>
> **English:** This assessment previously lived in a separate
> `project-analysis.md`. Keeping the same figures in two files guarantees
> that one of them eventually goes stale with no way for a reader to tell
> which, so the whole analysis was moved here and that file was removed.
> One number, one place.

## 23.1 The verdict in one page - এক পাতায় রায়

**বাংলা:** প্রজেক্টটা চলে, মাপা যায়, আর যুক্তিটা সৎ। কিন্তু "production-ready"
নয় — এবং সেটা দাবি করাও উচিত নয়।

| Dimension<br>**দিক** | Assessment | Confidence |
|---|---|---|
| Does it run?<br>**চলে কি** | Yes — migrate, seed, screen, audit, API and UI all verified locally<br>**বাংলা:** হ্যাঁ — সবগুলোই লোকালি চালিয়ে দেখা | High — executed, not inspected |
| Is the core argument sound?<br>**মূল যুক্তি কি ঠিক** | Yes. Decisions are deterministic, the model is confined to drafting, and the separation is enforced structurally rather than by convention<br>**বাংলা:** হ্যাঁ। সিদ্ধান্ত deterministic, মডেল শুধু গদ্য লেখে, আর ভাগটা কাঠামো দিয়ে আটকানো — ভদ্রতা দিয়ে নয় | High |
| Is the code defensible line by line?<br>**প্রতিটা লাইন ব্যাখ্যা করা যায় কি** | Mostly. Every module states *why*; the rule engine and the money layer are the strongest parts<br>**বাংলা:** প্রায় পুরোটাই। rule engine আর money layer সবচেয়ে শক্ত | Medium-high |
| Are the numbers real?<br>**সংখ্যাগুলো কি আসল** | Yes, all measured on this machine and reproducible with one command<br>**বাংলা:** হ্যাঁ, সব এই মেশিনে মাপা, একটা কমান্ডে আবার পাওয়া যায় | High |
| Is it production-ready?<br>**production-ready কি** | **No**, and the README says so<br>**বাংলা:** **না**, আর README-তেই সেটা লেখা আছে | High |
| Would it survive a senior review?<br>**সিনিয়র রিভিউ টিকবে কি** | Yes on architecture and testing. Expect challenge on operational maturity<br>**বাংলা:** আর্কিটেকচার আর টেস্টিংয়ে হ্যাঁ। অপারেশনাল পরিপক্বতা নিয়ে প্রশ্ন আসবে | Medium |

**The single best thing about it / সবচেয়ে ভালো দিক:** the tests and
benchmarks found **24 real defects** during the build, several of which would
each have been a genuine production fault — one of them a control that
silently rejected **71% of correct filings**. That is more persuasive than
any feature list, and §23.8 names every one of them.

**The single weakest thing / সবচেয়ে দুর্বল দিক:** there is no observability
beyond structured logs. No metrics, no traces, no dashboards. For a system
whose selling point is auditability, that is the most visible gap.

## 23.2 What was asked and what was delivered - যা চাওয়া হয়েছিল

**বাংলা:** কোনো দাবি বাদ দেওয়া হয়নি। নিচের টেবিলটা শর্ত ধরে ধরে মিলিয়ে দেখা।

| Requirement | Status | Notes |
|---|---|---|
| Full stack: frontend, backend, database | Done | Separate `frontend/` and `backend/` trees<br>**বাংলা:** আলাদা `frontend/` আর `backend/` ফোল্ডার |
| Industry best practice | Done | Backend follows the supplied FastAPI standard; frontend follows the supplied React standard, adapted to TypeScript<br>**বাংলা:** backend মানছে দেওয়া FastAPI স্ট্যান্ডার্ড; frontend মানছে দেওয়া React স্ট্যান্ডার্ড, TypeScript-এ অভিযোজিত |
| DRY | Done | A rule registry replaced three copies of the rule list; `RuleContext` computes shared views once; one money module<br>**বাংলা:** rule-এর তালিকা তিন জায়গায় ছিল — একটা registry সেটা এক জায়গায় এনেছে; `RuleContext` সাধারণ হিসাবগুলো একবারই করে; টাকার কোড একটাই মডিউলে |
| Optimised database | Done | PostgreSQL 16, month-partitioned, partial indexes, GIN on JSONB, one-query dashboard aggregates<br>**বাংলা:** PostgreSQL 16, মাসভিত্তিক পার্টিশন, আংশিক index, JSONB-তে GIN, আর ড্যাশবোর্ডের পুরো হিসাব একটাই query-তে |
| Everything configurable in `.env` | Done | ~100 variables including every threshold, the branding and the benchmark model list<br>**বাংলা:** প্রায় ১০০টা ভ্যারিয়েবল — প্রতিটা সীমা, ব্র্যান্ডিং আর বেঞ্চমার্কের মডেল-তালিকা সহ |
| Per-service `.env` with database credentials | Done | The credential is defined once; compose feeds it to both the app and PostgreSQL<br>**বাংলা:** পাসওয়ার্ড একবারই লেখা; compose সেটা অ্যাপ আর PostgreSQL দুটোকেই দেয় |
| Financial care | Done | `Decimal` to `NUMERIC(20,2)` to integer paisa end to end; floats rejected at every boundary<br>**বাংলা:** `Decimal` → `NUMERIC(20,2)` → পূর্ণসংখ্যা পয়সা, শুরু থেকে শেষ; প্রতিটা সীমানায় float বাতিল |
| Branding instantly changeable from `.env` | Done | Name, colours, fonts, logo glyph, currency, organisation, regulator, jurisdiction<br>**বাংলা:** নাম, রং, ফন্ট, লোগো, মুদ্রা, প্রতিষ্ঠান, নিয়ন্ত্রক, এখতিয়ার |
| No AI attribution or trace | Done | No co-author trailers, no generated-by markers, one authorial voice<br>**বাংলা:** কোনো co-author ট্রেলার নেই, কোনো generated-by চিহ্ন নেই, একটাই লেখকস্বর |
| Thorough code comments | Done | Every module opens with why-not-what; roughly 30% comment density<br>**বাংলা:** প্রতিটা মডিউল শুরু হয় "কেন" দিয়ে, "কী" দিয়ে নয়; প্রায় ৩০% মন্তব্য |
| Bilingual step-by-step explanation | Done | This guide. [`docs/WALKTHROUGH.md`](docs/WALKTHROUGH.md) carries the same code tour in English only<br>**বাংলা:** এই গাইডটাই — দুই ভাষায়। `docs/WALKTHROUGH.md`-এ একই কোড-ভ্রমণ আছে, তবে শুধু ইংরেজিতে |
| `make up` works | Done | Three blocking bugs fixed and verified<br>**বাংলা:** তিনটা আটকে-দেওয়া বাগ সারানো ও যাচাই করা |
| At least 5 local models benchmarked | Done | **13 models**, `.env`-driven, results in [§19.3](#193-results---ফলাফল) |
| Benchmarking configurable from `.env` | Done | `BENCHMARK_MODELS` and five companion variables<br>**বাংলা:** `BENCHMARK_MODELS` আর তার পাঁচটা সঙ্গী ভ্যারিয়েবল |
| A written self-assessment | Done | This chapter, §23.1 to §23.12 |

Two things were **added** that nobody asked for, and they should be judged on
their own merit rather than counted as requirements met: the hash-chained
audit log and the maker-checker filing control.

**বাংলা:** দুইটা জিনিস চাওয়া হয়নি, তবু যোগ করা হয়েছে — hash-chained audit log
আর maker-checker। এগুলো নিজের যোগ্যতায় বিচার্য, শর্তপূরণ হিসেবে নয়।

## 23.3 Verification evidence - প্রতিটা সংখ্যার পেছনের কমান্ড

**বাংলা:** নিচের প্রতিটা সারি **চালিয়ে** পাওয়া — পড়ে অনুমান করা নয়। কমান্ডটা
সাথেই দেওয়া আছে, যাতে আপনি নিজে মিলিয়ে নিতে পারেন।

**English:** Every row below was executed rather than reviewed. The command
is given so a reader can reproduce it rather than trust it.

| Check | Result | Command |
|---|---|---|
| Backend tests | **395 passing**, 86.03% coverage (gate 80%) | `cd backend && pytest` |
| Frontend tests | **18 passing** | `cd frontend && npm test -- --run` |
| Backend lint | `ruff check` clean, 105 files formatted | `cd backend && ruff check .`<br>**বাংলা:** `ruff check` পরিষ্কার, ১০৫টা ফাইল ফরম্যাট করা |
| Frontend lint | `eslint --max-warnings 0` clean | `cd frontend && npm run lint`<br>**বাংলা:** একটাও সতর্কবার্তা ছাড়া পরিষ্কার |
| Frontend types | `tsc -b` clean under `strict`, `exactOptionalPropertyTypes` and `noUncheckedIndexedAccess` | `npm run typecheck`<br>**বাংলা:** তিনটা কড়া flag চালু রেখেও টাইপ-পরীক্ষা পরিষ্কার |
| Frontend build | 3.1 s, route-level code splitting | `npm run build`<br>**বাংলা:** ৩.১ সেকেন্ড, route ধরে ধরে কোড ভাগ করা |
| Migrations | up, down, up clean on real PostgreSQL 16, both revisions | `alembic upgrade head`<br>**বাংলা:** আসল PostgreSQL 16-এ উপরে-নিচে-উপরে, দুইটা revision-ই |
| Partitioning | 43 monthly partitions plus a default, bounds at UTC midnight | `make psql`<br>**বাংলা:** ৪৩টা মাসিক পার্টিশন আর একটা default, সীমানা UTC মধ্যরাতে |
| Seed idempotency | Second run reports `alerts_new=0` | `make seed` twice<br>**বাংলা:** দ্বিতীয়বার চালালে নতুন alert শূন্য — অর্থাৎ দুইবার ঢোকে না |
| Audit immutability | `UPDATE` and `DELETE` both rejected by trigger | integration tests |
| Tamper detection | An edited row is pinpointed by sequence number | `make verify-audit`<br>**বাংলা:** বদলে ফেলা সারিটা ক্রমিক নম্বর ধরে চিহ্নিত হয় |
| Maker-checker | Self-approval rejected by a database `CHECK` | integration tests |
| Rule throughput | **454,125 txn/sec** over 60,334 transactions, best of 5 | `make bench-deterministic`<br>**বাংলা:** ৬০,৩৩৪টা লেনদেনে সেকেন্ডে ৪,৫৪,১২৫ — ৫ বারের সেরা |
| Detection quality | Recall **1.000**, precision **0.966** — 18 false positives in 528 alerts | `make bench-deterministic`<br>**বাংলা:** ৫২৮টা alert-এ ১৮টা মিথ্যা সংকেত, একটাও বাদ পড়েনি |
| LLM-call reduction | **99.63%** against one call per transaction | `make bench`<br>**বাংলা:** প্রতি লেনদেনে একবার ডাকলে যা হতো, তার তুলনায় ৯৯.৬৩% কম |
| Model sweep | **13 models**, quality, latency and guardrail, 130 inferences | `make bench-models`<br>**বাংলা:** ১৩টা মডেল, ১৩০টা আসল inference |
| Guardrail | **0.00%** false reject; 94.70% and 63.26% of fakes caught, 528 cases each | `make bench-deterministic`<br>**বাংলা:** প্রতিটা ক্ষেত্রে ৫২৮টা কেস; সঠিক খসড়া একটাও ভুল করে বাতিল হয়নি |
| Determinism | 528 alert ids and evidence hashes identical across runs | `make bench-deterministic`<br>**বাংলা:** ৫২৮টা alert id আর প্রমাণের hash বারবার চালিয়েও হুবহু এক |
| Wheel build | Succeeds, which is the Docker build step | `pip wheel .`<br>**বাংলা:** সফল — Docker build এই ধাপটাই চালায় |

**What is NOT verified / যা যাচাই করা হয়নি:** `docker compose up` end to end.
See [§23.9](#239-what-could-not-be-verified---যা-যাচাই-করা-যায়নি).

## 23.4 What is genuinely strong - যেগুলো সত্যিই শক্ত

**বাংলা:** ছয়টা জায়গা আলাদা করে উল্লেখযোগ্য — প্রতিটার বিস্তারিত গাইডের ভেতরেই
আছে, লিংক দেওয়া হলো।

| Area | Why it holds up | Detail |
|---|---|---|
| **The money layer**<br>**টাকার স্তর** | `NUMERIC(20,2)` to `Decimal` to an exact decimal string to integer paisa to a branded TypeScript `Paisa`. A float is **rejected**, never converted, at every boundary — so a rounding error has nowhere to enter<br>**বাংলা:** কোথাও float গ্রহণ করা হয় না — রূপান্তর নয়, সরাসরি প্রত্যাখ্যান | [§20.4](#204-the-business-logic---all-seven-rules---সাতটি-রুল) |
| **The rule engine**<br>**রুল ইঞ্জিন** | Seven rules in a registry, `as_of` passed as an argument instead of read from the clock, per-rule scoring that cannot be inflated by repetition, and an alert id derived from the evidence hash<br>**বাংলা:** ঘড়ি নয়, argument; আর alert id প্রমাণের hash থেকেই তৈরি | [§8](#8-step-4-deterministic-rule-engine---রুল-ইঞ্জিন) |
| **Reproducibility made checkable**<br>**পুনরাবৃত্তি যাচাইযোগ্য** | Determinism is not asserted in prose — 528 alert ids and evidence hashes are compared across runs by a command anyone can run<br>**বাংলা:** কথায় নয়, কমান্ডে প্রমাণিত | [§23.3](#233-verification-evidence---প্রতিটা-সংখ্যার-পেছনের-কমান্ড) |
| **Controls that live in the database**<br>**ডেটাবেসে বসানো নিয়ন্ত্রণ** | Maker-checker is three `CHECK` constraints and the audit chain is a `BEFORE UPDATE` trigger plus a `REVOKE`. Neither can be bypassed by a new service, a script or a console<br>**বাংলা:** নতুন কোনো সার্ভিস বা স্ক্রিপ্ট এগুলো পাশ কাটাতে পারবে না | [§21.3](#213-maker-checker---the-authority-check---অনুমোদন-যাচাই) |
| **Honest measurement**<br>**সৎ পরিমাপ** | The benchmarks report the unflattering numbers too: 56% average guardrail pass, a model that failed 10 out of 10, and ten of thirteen models missing the word band<br>**বাংলা:** যে সংখ্যাগুলো খারাপ, সেগুলোও ছাপা হয়েছে | [§19.4](#194-what-the-numbers-say---সংখ্যাগুলো-কী-বলছে) |
| **Graceful degradation as a design property**<br>**ভেঙে পড়লেও কাজ চলে** | No model, a bad model, a wrong-format model or a rejected narrative — in every case the alert, its score and its evidence survive untouched and a template is filed<br>**বাংলা:** মডেল ব্যর্থ হলেও alert, স্কোর আর প্রমাণ অক্ষত থাকে | [§20.2](#202-why-rules-decide-and-the-model-only-writes---কেন-ai-সিদ্ধান্ত-নেয়-না) |

## 23.5 The gaps - তেরোটি ফাঁক

**বাংলা:** রিভিউতে কোনটা আগে উঠবে, সেই ক্রমে সাজানো। প্রতিটার পাশে **তীব্রতা**
লেখা আছে — কারণ সব ফাঁক সমান নয়, আর সবগুলোকে সমান দেখানোটাই অসততা।

**English:** Ordered by how likely each is to be raised in a review, with a
severity on each, because presenting every gap as equally serious is its own
form of dishonesty.

| # | Gap | Severity | What it means, and what is already in place |
|---|---|---|---|
| 1 | **No observability beyond logs**<br>**লগ ছাড়া কিছু নেই** | **high** | Structured logs with request correlation exist; Prometheus metrics, OpenTelemetry traces, dashboards and health alerting do not. Asked "how would you know in production that it was mis-screening?", the honest answer today is "read the logs", which is not an answer. Cheapest big win: [§23.6](#236-improvement-opportunities-ranked---উন্নতির-সুযোগ-ক্রম-অনুসারে) item 1<br>**বাংলা:** correlation সহ structured log আছে, এর বেশি কিছু নেই। এটাই সবচেয়ে দৃশ্যমান ফাঁক |
| 2 | **The LLM layer is thinly tested**<br>**LLM স্তরে টেস্ট পাতলা** | medium | Adapters, retries and JSON extraction are well covered with a mock transport. The **prompt** is not: no test asserts that the evidence block renders correctly for each rule type, and no automated check runs against a live model. The model sweep is a manual, offline run<br>**বাংলা:** adapter আর retry ভালোভাবে টেস্ট করা; **prompt** করা নয় |
| 3 | **Migration discipline is unproven**<br>**migration-এর অভিজ্ঞতা দেখানো হয়নি** | medium | There are two revisions now (`0001_initial_schema`, `0002_user_password_rotation`), but neither evolves a **partitioned** table, backfills data, or performs a zero-downtime rename. In a banking context that discipline on live data is much of the job<br>**বাংলা:** দুটো revision আছে, কিন্তু partitioned টেবিল বদলানো বা backfill — কোনোটাই দেখানো হয়নি |
| 4 | **No frontend component or flow tests**<br>**frontend-এ flow টেস্ট নেই** | medium | 18 frontend tests, all on the money utilities. No React Testing Library tests, no MSW handlers, no test that the alert queue renders or that the disposition form submits. The logic that most needs testing *is* tested, but the ratio looks thin<br>**বাংলা:** যেখানে অঙ্ক, সেখানে টেস্ট আছে — বাকি সব জায়গায় নেই |
| 5 | **The velocity rule uses an absolute limit**<br>**R005-এ ব্যক্তিগত বেসলাইন নেই** | medium | R005 fires above a configured transactions-per-day count with no per-customer baseline, so a corporate account legitimately transacting 40 times a day trips it daily. The code says this plainly and the roadmap names baselining. Deliberately accepted rather than half-built<br>**বাংলা:** ইচ্ছাকৃতভাবে অসম্পূর্ণ রাখা হয়েছে, আধাআধি বানানো হয়নি |
| 6 | **No IP-level rate limit on login**<br>**login-এ IP-ভিত্তিক সীমা নেই** | medium-low | There is an identity-keyed login throttle (Redis plus a persisted counter), but no IP-level limit on `POST /auth/login`. A distributed attacker enumerating many identities is throttled per identity, not in aggregate<br>**বাংলা:** পরিচয়-ভিত্তিক throttle আছে, মোট হিসেবে নেই |
| 7 | **The filing workflow is incomplete**<br>**filing-এর API নেই** | low-medium | `Filing` carries full schema-level maker-checker, but there is no API surface to draft, approve, reject or submit one. The constraints are tested directly against the database; the workflow has no routes. Visible as an asymmetry — the schema promises more than the API delivers<br>**বাংলা:** schema যা প্রতিশ্রুতি দেয়, API তা দেয় না |
| 8 | **The audit chain is tamper-evident, not tamper-resistant**<br>**টেম্পার ধরা পড়ে, ঠেকানো যায় না** | low | A database superuser can rewrite a row and recompute the tail. Disclosed repeatedly and the roadmap names external anchoring. Restated here because it is the claim most likely to be over-read by someone skimming<br>**বাংলা:** কম তীব্র — কারণ লুকানো হয়নি, বলা হয়েছে |
| 9 | **The narrative length band is not met**<br>**শব্দসীমা মানা হচ্ছে না** | medium-high | Ten of thirteen models missed the 120–320 word band, medians 62–130 words. This is a defect in **this system**, not in the models: the prompt says "be concise" and then, three constraints later, "write at least 120 words". Fix and evidence in [§19.4](#194-what-the-numbers-say---সংখ্যাগুলো-কী-বলছে)<br>**বাংলা:** মডেলের দোষ নয় — prompt-এর ভেতরেই দুইটা পরস্পরবিরোধী নির্দেশ |
| 10 | **`src` as the importable package name**<br>**প্যাকেজের নাম `src`** | low | The backend standard prescribes `from src.auth import ...`, so the package is literally `src`. Unusual outside that standard, and the distribution cannot be published to PyPI as-is without a rename. Chosen for compliance; noted as a cost<br>**বাংলা:** মান মেনে নেওয়া হয়েছে, আর তার দামটাও লেখা আছে |
| 11 | **The partition calendar has a silent expiry**<br>**পার্টিশনের নীরব মেয়াদ** | medium | Migration `0001` pre-creates monthly partitions for −24 to +18 months and ships a `create_transaction_partition(date)` helper that **nothing calls**. Roughly eighteen months after deployment new rows land in `transactions_default`, which is indexed only on its primary key. Nothing errors and no alert fires — queries simply stop pruning and get slower. The `DEFAULT` partition turns an outage into a silent regression, which is right for data quality and wrong to leave unmonitored<br>**বাংলা:** কিছু ভাঙবে না, কোনো alert আসবে না — শুধু query ধীরে ধীরে ধীর হতে থাকবে |
| 12 | **The PEP flag is collected, indexed and never used**<br>**PEP কলাম আছে, রুল নেই** | medium | `customers.is_pep` is modelled, populated by the generator (~2% of customers) and covered by the composite index `ix_customers_risk_pep` — an index that exists for a query no code runs. A politically exposed person transacting at volume is a standard BFIU indicator, so this is a **detection gap**, not just dead schema. Also the cheapest feature in the repository: column, index and synthetic data all exist, so the work is one rule module<br>**বাংলা:** schema দেখে মনে হয় কাজ শেষ — আসলে কোনো রুল এই কলামটা পড়েই না |
| 13 | **The `admin` role had no capability of its own — resolved**<br>**`admin` পদের কাজ ছিল না — সমাধান হয়েছে** | resolved | `RequireAdmin` existed and no endpoint declared it: a rank that guarded nothing. Now nine endpoints, three invariants and 18 integration tests, plus a password epoch and a temporary-credential gate the original note did not anticipate. Full write-up in [§22.6](#226-user-administration---ব্যবহারকারী-ব্যবস্থাপনা). **Still open:** role changes are not maker-checked — a deliberate decision, and a defensible place to push back<br>**বাংলা:** সমাধান হয়েছে, কিন্তু role বদলানোয় four-eyes নেই — এটা ইচ্ছাকৃত সিদ্ধান্ত |

## 23.6 Improvement opportunities ranked - উন্নতির সুযোগ ক্রম অনুসারে

**বাংলা:** ক্রমটা (রিভিউয়ারের চোখে মূল্য) ÷ (পরিশ্রম) দিয়ে ঠিক করা। এই ক্রমেই
করুন।

**English:** Ranked by reviewer impact divided by effort. Do them in this
order.

| # | Work | Effort | Why here |
|---|---|---|---|
| 1 | **Prometheus metrics and one Grafana dashboard**<br>**মেট্রিক ও একটা ড্যাশবোর্ড** | 1–2 days | Expose screening throughput, alerts by rule and risk level, narrative latency by model, guardrail rejection rate, queue depth by status, audit-verification result, request latency and error rate. Closes the biggest gap, is a well-trodden path, and turns the project's own measurements into something continuously visible instead of a benchmark run by hand<br>**বাংলা:** সবচেয়ে বড় ফাঁকটা বন্ধ করে, আর মাপগুলোকে একবারের বেঞ্চমার্ক থেকে চলমান দৃশ্যে বদলায় |
| 2 | **A second migration that evolves the schema**<br>**schema বদলানোর migration** | half a day | Something real: add `alerts.sla_due_at`, backfill it from `created_at` plus a configured window, index it, and make the queue sort by it. Demonstrates partitioned-table evolution, backfill and a reversible downgrade<br>**বাংলা:** partitioned টেবিল বদলানো, backfill আর ফেরানো যায় এমন downgrade — তিনটাই একসাথে দেখায় |
| 3 | **Frontend flow tests with MSW**<br>**MSW দিয়ে flow টেস্ট** | 1 day | Three tests change the ratio: the queue renders and filters; the disposition form blocks a short rationale and submits a valid one; a guardrail-rejected narrative shows its warning<br>**বাংলা:** তিনটা টেস্টেই অনুপাতটা বদলে যায় |
| 4 | **Build the filing API**<br>**filing-এর API** | 1 day | Draft, approve, reject, submit — maker-checker enforced at the service layer with the constraint behind it, each step audited. Completes the compliance story the schema already tells<br>**বাংলা:** schema-র প্রতিশ্রুতিটা API দিয়ে পূরণ করা |
| 5 | **Fix the narrative word band, then re-sweep**<br>**শব্দসীমা ঠিক করে আবার মাপা** | 2 hours plus a sweep | State the band as the first constraint, pass the rule-hit count so the model can scale, lower `NARRATIVE_MIN_WORDS` to a figure two rule hits can honestly fill, then re-run `make bench-models` and replace [§19.3](#193-results---ফলাফল). Demonstrates a benchmark closing a loop rather than just producing a table<br>**বাংলা:** বেঞ্চমার্ক শুধু টেবিল বানায় না, লুপটা বন্ধও করে — সেটা দেখানো |
| 6 | **Prompt-rendering tests**<br>**prompt রেন্ডার টেস্ট** | 2 hours | Assert the evidence block for each of the seven rule types: every figure present, no float, CTR and STR flags stated. Cheap, and it protects the guardrail's input contract<br>**বাংলা:** সস্তা, আর guardrail-এর ইনপুট চুক্তিটা রক্ষা করে |
| 7 | **OpenTelemetry traces across API, worker and database**<br>**প্রান্ত থেকে প্রান্ত trace** | 1–2 days | Shows a request crossing the async boundary into the queue. Strong signal, more setup than metrics<br>**বাংলা:** শক্তিশালী, তবে metrics-এর চেয়ে বেশি খাটুনি |
| 8 | **A disposition-driven threshold recommendation**<br>**নিষ্পত্তি থেকে থ্রেশহোল্ড সুপারিশ** | 2–3 days | The dashboard already computes per-rule precision from dispositions. The next step is a report proposing a threshold change with its expected effect on alert volume. The project's most interesting unbuilt idea: a feedback loop where humans tune the deterministic rules<br>**বাংলা:** মানুষ deterministic রুল টিউন করছে — এটাই এখানকার সবচেয়ে আকর্ষণীয় অবাস্তবায়িত ভাবনা |
| 9 | **A live demo deployment**<br>**চালু ডেমো** | half a day | A public URL does more for a recruiter than any README paragraph. Fly.io or Render free tier with `LLM_PROVIDER=gemini`, because a 4.7 GB local model will not fit a free-tier VM<br>**বাংলা:** ফ্রি VM-এ ৪.৭ GB মডেল ঢুকবে না, তাই cloud provider |
| 10 | **Implement the PEP rule R008**<br>**R008 বানানো** | 2–3 hours | Closes gap 12. The column, the composite index and the synthetic data already exist, so this is one rule module and its tests — **the best value-to-effort ratio in this list**. It sits last only because it was found after the ranking was written, and silently reordering published findings would hide that<br>**বাংলা:** আসলে এটার অনুপাত সবচেয়ে ভালো; শেষে আছে শুধু এই কারণে যে ক্রমটা লেখার পরে এটা ধরা পড়েছে |
| 11 | **Schedule the partition helper**<br>**পার্টিশন helper-কে সময়মতো চালানো** | 2 hours | Closes gap 11. A cron or arq job calling the existing `create_transaction_partition(date)`, plus one metric for "months of partition runway remaining" so the fuse is visible rather than silent<br>**বাংলা:** যন্ত্রটা আগেই বানানো — শুধু চালানোর ব্যবস্থা নেই |

Items 1 and 2 together, roughly two days of work, close most of what a senior
reviewer would push on.

**বাংলা:** ১ আর ২ — মোটামুটি দুই দিনের কাজ — একসাথে করলেই সিনিয়র রিভিউয়ারের
বেশিরভাগ আপত্তি মিটে যায়।

## 23.7 Risks for a public showcase - পাবলিক repo-র ঝুঁকি

**বাংলা:** এটা একটা পাবলিক repo — তাই ঝুঁকিগুলো কোডের নয়, প্রকাশের।

| Risk | Status |
|---|---|
| Employer-internal content leaking<br>**প্রতিষ্ঠানের ভেতরের তথ্য বেরিয়ে যাওয়া** | Handled. The two supplied standards folders are gitignored, because the frontend standard names internal module paths, file line counts and auth token names<br>**বাংলা:** দুইটা standards ফোল্ডারই gitignore করা |
| A real `.env` committed<br>**আসল `.env` commit হওয়া** | Handled. Both excluded, and a CI job fails the build if a tracked `.env` appears<br>**বাংলা:** CI-ই build ফেল করিয়ে দেবে |
| Secrets in `.env.example`<br>**উদাহরণ ফাইলে গোপন তথ্য** | Handled. Every credential key is a placeholder, and CI asserts it<br>**বাংলা:** সব জায়গায় placeholder, আর CI সেটা যাচাই করে |
| Over-claiming in the documentation<br>**ডকুমেন্টে বাড়িয়ে বলা** | Handled. "Portfolio project, not production" is stated, and every number is labelled as measured on one machine<br>**বাংলা:** প্রতিটা সংখ্যার পাশে "এই মেশিনে মাপা" লেখা |
| GitHub shows no landing page<br>**GitHub-এ landing page নেই** | Resolved. The README was renamed to `README.md`, the only name GitHub renders as a landing page, and every cross-reference was updated with it<br>**বাংলা:** GitHub শুধু `README.md` নামটাই দেখায় |
| Numbers a reader cannot reproduce<br>**পাঠক মিলিয়ে দেখতে পারবেন না** | Handled. Every figure has a command next to it — see [§23.3](#233-verification-evidence---প্রতিটা-সংখ্যার-পেছনের-কমান্ড)<br>**বাংলা:** প্রতিটা সংখ্যার পাশে কমান্ড |
| Stale benchmark figures after a code change<br>**কোড বদলালে পুরনো সংখ্যা রয়ে যাওয়া** | **Partial.** `make bench` runs in CI but is not asserted against a threshold, because CI runners vary too much for a performance gate to mean anything<br>**বাংলা:** আংশিক। CI-তে চলে, কিন্তু কোনো সীমার বিরুদ্ধে যাচাই হয় না — CI মেশিন বড্ড অস্থির |

## 23.8 The twenty four defects found during the build - যে ২৪টি বাগ ধরা পড়েছে

**বাংলা:** এই তালিকাটাই এই repo-র সবচেয়ে বিশ্বাসযোগ্য অংশ। প্রতিটা বাগ ধরা
পড়েছে **টেস্ট, বেঞ্চমার্ক, query plan বা endpoint sweep** দিয়ে — চোখ বুলিয়ে নয়।
একটা ফিচার-তালিকা যা বলতে পারে না, এই তালিকাটা সেটাই বলে: সিস্টেমটা সত্যিই
চালানো হয়েছে।

**English:** Twenty-four real defects, found by the tests, the model
benchmark, a query plan, a full endpoint sweep and a 500-case deterministic
sweep rather than by inspection. Grouped here by what found them, which is
the part worth reading.

### Found by the test suite - টেস্ট দিয়ে ধরা

| # | Defect | Would have caused |
|---|---|---|
| 1 | `float` used for money and in evidence payloads | Missed filings; platform-dependent audit hashes<br>**বাংলা:** বাদ পড়া filing; আর audit hash মেশিনভেদে আলাদা হয়ে যেত |
| 2 | The score summed *hits*, not rules | Four routine cash deposits scored CRITICAL<br>**বাংলা:** চারটা সাধারণ নগদ জমা মিলে স্কোর CRITICAL হয়ে যেত |
| 3 | `uuid4` alert ids | The "deterministic replay" claim falsifiable |
| 4 | The generator was seeded but used `datetime.now()` | Documented figures changing daily<br>**বাংলা:** ডকুমেন্টে লেখা সংখ্যাগুলো প্রতিদিন বদলে যেত |
| 5 | R004 compared a *rounded* ratio | 849,999.99 of 1,000,000 passing an 85% test it must fail |
| 6 | R004 excluded the window boundary | A debit at exactly +24h silently dropped |
| 7 | `MAX_MONEY_MAJOR` exceeded JavaScript's safe integer range | Frontend arithmetic drift at the extreme<br>**বাংলা:** চরম অঙ্কে frontend-এর হিসাব সরে যেত |
| 8 | Guardrail subset-sums included the threshold | Accepting a total matching no real activity<br>**বাংলা:** এমন একটা মোট অঙ্ক গ্রহণ করত যা আসলে কোনো লেনদেনের সাথেই মেলে না |
| 9 | `now()` is transaction-stable in PostgreSQL | Every upsert reported as new; rule hits inserted twice<br>**বাংলা:** প্রতিটা upsert নতুন হিসেবে গোনা হতো; rule hit দুইবার ঢুকত |
| 10 | The narrative cache never hit | The biggest LLM cost control silently disabled<br>**বাংলা:** LLM-এর সবচেয়ে বড় খরচ-নিয়ন্ত্রণটা নীরবে বন্ধ ছিল |
| 11 | A `BeforeValidator` on a datetime | Receiving the raw ISO string |
| 12 | Non-retryable 4xx responses retried four times | Four times the cost on a request that can never succeed<br>**বাংলা:** যে অনুরোধ কখনোই সফল হবে না, তাতে চার গুণ খরচ |
| 16 | `BACKEND_ROOT` resolved outside the project after the refactor | `.env` never loading; every setting silently falling back to its default<br>**বাংলা:** `.env` কখনো লোড হতো না; প্রতিটা সেটিং নীরবে ডিফল্টে নেমে যেত |
| 17 | `lazy="noload"` on seven relationships plus an unbounded `sqlalchemy>=2.0.30` | SQLAlchemy 2.1 removed the strategy, so a routine reinstall broke 41 tests on a machine whose own code had not changed. `noload` also answers `None` or `[]` for an unloaded relationship — a silent wrong answer about an alert's narratives, which on an audit path is worse than an exception. Now `raise_on_sql`, with an upper bound on the dependency<br>**বাংলা:** SQLAlchemy 2.1 ওই কৌশলটা তুলে দেওয়ায় নিজের কোড না বদলেও একটা সাধারণ reinstall-এ ৪১টা টেস্ট ভেঙেছিল। তার চেয়েও খারাপ: `noload` অলোড সম্পর্কের উত্তরে `None`/`[]` দেয় — অর্থাৎ **নীরবে ভুল উত্তর**, যা audit-এর পথে exception-এর চেয়েও খারাপ |

### Found by make up and the container logs - কন্টেইনার চালিয়ে ধরা

| # | Defect | Would have caused |
|---|---|---|
| 13 | `psycopg2` undeclared but used by Alembic | **`make up` failed** — the originally reported error<br>**বাংলা:** **`make up` ব্যর্থ হতো** — এটাই মূল অভিযোগ ছিল |
| 21 | The `web` healthcheck probed `http://localhost:8080/` | BusyBox `wget` resolves `localhost` to `::1` first and nginx listens only on `0.0.0.0`, so the probe was refused on every interval while the site served correctly. The container sat permanently "unhealthy"<br>**বাংলা:** BusyBox-এর `wget` আগে `::1` ধরে, আর nginx শোনে শুধু `0.0.0.0`-তে — তাই সাইট ঠিকঠাক চললেও probe প্রতিবার প্রত্যাখ্যাত হতো। কন্টেইনার চিরকাল "unhealthy" |
| 22 | The `worker` inherited the API image's `HEALTHCHECK` | The worker runs `arq` and serves no HTTP, so a probe curling `/health/ready` could never pass. Permanently "unhealthy" while processing jobs fine — and an alarm that always fires trains you to ignore it<br>**বাংলা:** worker `arq` চালায়, কোনো HTTP দেয় না — তাই `/health/ready`-তে probe কখনোই পাস করত না। কাজ ঠিকঠাক করেও চিরকাল "unhealthy" — আর যে অ্যালার্ম সবসময় বাজে, সেটা উপেক্ষা করতে শেখায় |

### Found by sweeping every endpoint in the OpenAPI schema - প্রতিটা endpoint ঘেঁটে ধরা

**বাংলা:** Draft বোতামটা কাজ করছে না — এই একটা অভিযোগ থেকে শুরু করে পুরো
OpenAPI schema-র প্রতিটা endpoint চালানো হয়েছিল। #19 ছিল অভিযোগটা; বাকিগুলো
পথে পাওয়া, আর প্রত্যেকটাই UI থেকে অদৃশ্য ছিল।

| # | Defect | Would have caused |
|---|---|---|
| 19 | The rate-limit dependency annotated its response parameter `Any` instead of `Response` | **The reported bug.** FastAPI decides what a parameter *is* from its annotation, so `Any` made it a client-supplied field: every guarded route demanded a body field named `response` and answered 422 before any handler ran. It killed both headline features — drafting a narrative and running a screen<br>**বাংলা:** **এটাই রিপোর্ট করা বাগ।** FastAPI annotation দেখেই ঠিক করে একটা প্যারামিটার **কী** — তাই `Any` লেখায় ওটা client-এর পাঠানো ফিল্ড হয়ে গেল: প্রতিটা সুরক্ষিত route শরীরে `response` নামে একটা ফিল্ড চাইত আর handler চলার আগেই 422 দিত। দুইটা মূল ফিচারই মরে গিয়েছিল |
| 20 | `get_alert` read rows with `session.scalars(Table.select())` | `scalars()` keeps only the **first column**, so each row arrived as a bare `str` and the handler's own `row._mapping` raised `AttributeError`. The case file answered 500 for every alert that had a narrative — the detail page could never load<br>**বাংলা:** `scalars()` শুধু **প্রথম কলামটা** রাখে, তাই প্রতিটা সারি এল একটা খালি `str` হয়ে আর handler-এর `row._mapping` `AttributeError` দিল। যে alert-এ narrative আছে, তার প্রতিটার জন্য 500 — detail পাতাটা কখনোই খুলত না |

### Found by the model benchmark, not by any test - বেঞ্চমার্ক দিয়ে ধরা

| # | Defect | Would have caused |
|---|---|---|
| 14 | The guardrail rejected **dates** as monetary figures | Every narrative citing a date rejected — the exact false-rejection failure that gets a control switched off<br>**বাংলা:** তারিখ লেখা আছে এমন প্রতিটা খসড়া বাতিল হতো — ঠিক এই ধরনের মিথ্যা প্রত্যাখ্যানের কারণেই নিয়ন্ত্রণ বন্ধ করে দেওয়া হয় |
| 15 | Bengali-script numerals were unverified by the guardrail | They worked, but by accident. A regression would have silently blinded the control to half of a bilingual filing<br>**বাংলা:** কাজ করছিল, কিন্তু দুর্ঘটনাক্রমে। একটা regression হলেই নিয়ন্ত্রণটা দ্বিভাষিক filing-এর অর্ধেকের প্রতি নীরবে অন্ধ হয়ে যেত |
| 24 | A syntax error broke `make bench-models` entirely | The accelerator work moved an `await` call into `_render`, which is a **sync** function, so the module stopped importing. Undetected because `evaluation/` was not in the lint gate — a gap this very analysis had flagged and not closed. Fixed, and `make lint` now covers `evaluation/` with `ruff` plus `compileall`<br>**বাংলা:** accelerator-এর কাজ করতে গিয়ে একটা `await` কল **sync** ফাংশনের ভেতরে চলে গিয়েছিল, তাই মডিউলটা import-ই হতো না। ধরা পড়েনি কারণ `evaluation/` lint-এর আওতায় ছিল না — এই ফাঁকটা এই বিশ্লেষণ নিজেই আগে চিহ্নিত করেছিল, অথচ বন্ধ করেনি |

### Found by a 500-case sweep - ৫০০ কেসের sweep দিয়ে ধরা

| # | Defect | Would have caused |
|---|---|---|
| 23 | **The guardrail read account numbers as monetary amounts** | `ACC-003149` yields `3149`, which clears the BDT 1,000 money floor, is checked against the evidence, is not found — and **rejects a perfectly accurate narrative**. Account numbers are `ACC-%06d`, so every account from `001000` up was affected. Measured on 528 alerts: a **71.4% false-rejection rate** on narratives whose every figure was genuinely correct. It passed the original 3-case benchmark purely because those alerts had low serial numbers (`ACC-000136` yields `136`, below the floor). Fixed by stripping any token containing both a letter and a digit before extraction; false rejection is now **0.00%**<br>**বাংলা:** `ACC-003149` থেকে `3149` বের হয়, যা ১,০০০ টাকার সীমা পেরোয়, প্রমাণে খোঁজা হয়, পাওয়া যায় না — আর **একটা সম্পূর্ণ সঠিক খসড়া বাতিল হয়ে যায়**। অ্যাকাউন্ট নম্বর `ACC-%06d` ছকে, তাই `001000` থেকে উপরের সব অ্যাকাউন্টই আক্রান্ত। ৫২৮টা alert-এ মাপা: **৭১.৪% মিথ্যা প্রত্যাখ্যান**। আগের ৩-কেসের বেঞ্চমার্কে ধরা পড়েনি শুধু এই কারণে যে ওই alert-গুলোর ক্রমিক নম্বর ছোট ছিল। এখন **০.০০%** |

### Found by reading the SQL the ORM emitted - ORM-এর SQL পড়ে ধরা

| # | Defect | Would have caused |
|---|---|---|
| 18 | `rule_ids.any()` could not use the GIN index built for it | The queue's rule filter compiled to `'R002' = ANY(rule_ids)`, which PostgreSQL can only answer with a sequential scan, so the `ix_alerts_rule_ids_gin` index created in migration 0001 was dead weight. Verified on 200,000 rows: `= ANY` planned a Parallel Seq Scan, `@>` a Bitmap Index Scan. Now `.contains()`, which compiles to `@>` — the operator GIN actually indexes<br>**বাংলা:** queue-র rule ছাঁকনি `'R002' = ANY(rule_ids)`-এ রূপ নিত, যার উত্তর PostgreSQL কেবল sequential scan দিয়েই দিতে পারে — তাই migration 0001-এ বানানো `ix_alerts_rule_ids_gin` index-টা অকেজো পড়ে ছিল। ২ লাখ সারিতে যাচাই: `= ANY` দিল Parallel Seq Scan, `@>` দিল Bitmap Index Scan। এখন `.contains()`, যা `@>`-তে রূপ নেয় — GIN সত্যিই যে operator-টা index করে |

**#18 is the one no test could have caught**, and it is the most instructive
of the twenty-four. The tests passed with the defect in place, because a
sequential scan returns exactly the right rows — just slowly. Correctness and
performance had to be checked separately. **An index is only real if a query
plan says so.**

**বাংলা:** #18 কোনো টেস্টেই ধরা পড়ত না — sequential scan ঠিক উত্তরই দেয়, শুধু
ধীরে। শুদ্ধতা আর গতি আলাদা করে যাচাই করতে হয়। **index আছে কি না, সেটা query
plan বলে — migration ফাইল নয়।**

One more, found while fixing the above: there was no `.dockerignore` anywhere,
so the frontend build was uploading 301 MB of `node_modules` — and a
host-built `node_modules` would have been layered under a Linux `npm ci`.

## 23.9 What could not be verified - যা যাচাই করা যায়নি

**বাংলা:** যাচাই না করা দাবিকে যাচাই করা বলে চালানোর চেয়ে ফাঁক স্বীকার করা ভালো।
তাই এই টেবিলটা।

**English:** An unverified claim presented as verified is worse than an
admitted gap, so each one is named with what was done instead.

| Item | Why not | What was done instead |
|---|---|---|
| `docker compose up` end to end | Docker was unavailable in the build environment | Fixed the three bugs that broke it and verified every piece separately — migration on real PostgreSQL with asyncpg only, the wheel build, app boot, the uvicorn target, the worker target — and reproduced the container's exact dependency state by uninstalling `psycopg2`<br>**বাংলা:** Docker ছিল না, তাই প্রতিটা অংশ আলাদাভাবে যাচাই করা হয়েছে — আসল PostgreSQL-এ migration, wheel তৈরি, অ্যাপ চালু হওয়া, uvicorn আর worker — আর `psycopg2` মুছে কন্টেইনারের হুবহু অবস্থা বানানো হয়েছে |
| The frontend against a live API | No browser, and the stack was not running | Type-checked, linted, built and unit-tested; API contracts typed against the backend's actual response shapes<br>**বাংলা:** ব্রাউজার ছিল না। টাইপ-পরীক্ষা, lint, build আর unit টেস্ট করা হয়েছে; API-র গড়ন backend-এর আসল উত্তরের সাথে মিলিয়ে টাইপ করা |
| Behaviour under real load | No load generator | Measured single-process throughput at four portfolio sizes to show the scaling is linear<br>**বাংলা:** load generator ছিল না। চারটা আকারের portfolio-তে গতি মেপে দেখানো হয়েছে যে স্কেলিং রৈখিক |
| Cloud LLM providers | No API keys | Adapters tested against a mock transport exercising each provider's real request builder and response parser<br>**বাংলা:** API key ছিল না। প্রতিটা provider-এর আসল request আর response-এর কোড mock transport দিয়ে পরীক্ষা করা |
| Multi-worker concurrency | Single process locally | The audit chain's `FOR UPDATE` serialisation is reasoned about and documented, not load-proven<br>**বাংলা:** লোকালি একটাই প্রসেস। audit শেকলের `FOR UPDATE` ক্রমায়ন যুক্তি দিয়ে ব্যাখ্যা করা, load দিয়ে প্রমাণ করা নয় |
| `mypy` type checking | `mypy` is not installed in the local virtual environment, so `make lint`'s type step has never run here | `ruff` and `ruff format` run clean over `src`, `tests`, `scripts` and `evaluation`; the frontend's `tsc -b` runs clean under three strictness flags<br>**বাংলা:** venv-এ `mypy` নেই, তাই `make lint`-এর টাইপ-ধাপটা এখানে কখনো চলেনি। বদলে `ruff` সব জায়গায় পরিষ্কার, আর frontend-এ `tsc -b` তিনটা কড়া flag নিয়ে পরিষ্কার |

**You should run `make up` yourself** and report what happens. The fix is
verified at the component level; the assembled stack is not.

**বাংলা:** **`make up` নিজে চালিয়ে দেখুন** আর কী হলো জানান। প্রতিটা অংশ আলাদাভাবে
যাচাই করা আছে; পুরোটা একসাথে জোড়া অবস্থায় যাচাই করা হয়নি।

## 23.10 Interview readiness - ইন্টারভিউয়ের প্রস্তুতি

**বাংলা:** কোন প্রশ্নগুলো নিজেই ডেকে আনবেন, আর কোনগুলোর জন্য আগে থেকে উত্তর
তৈরি রাখবেন।

**Strong ground, invite these questions / যে প্রশ্নগুলো নিজেই তুলবেন:**

- Why the LLM is excluded from decisions — ADR-001
- The money chain, end to end
- How determinism is made checkable rather than asserted
- Why precision is 0.966 and not 1.000
- The 24 defects the tests and benchmarks caught
- Why maker-checker is a database constraint and not a service check

**Prepare for these, they are the real gaps / যেগুলোর উত্তর তৈরি রাখবেন:**

| Question | Honest answer |
|---|---|
| "How would you know in production that it was mis-screening?" | Gap 1. Structured logs today; metrics are the next piece of work. Say what you would instrument, in order<br>**বাংলা:** ফাঁক ১। আজ শুধু structured log; metrics পরের কাজ। কী কী মাপবেন, সেটা ক্রম ধরে বলুন |
| "Show me a migration that changed a live partitioned table." | Gap 3. There are two revisions and neither does this. Say so<br>**বাংলা:** ফাঁক ৩। দুইটা revision আছে, কোনোটাই এটা করে না। সোজা বলে দিন |
| "What is your frontend test coverage?" | Gap 4. Money utilities only. Name the three tests you would add<br>**বাংলা:** ফাঁক ৪। শুধু টাকার ফাংশনগুলো। কোন তিনটা টেস্ট যোগ করতেন, নাম ধরে বলুন |
| "Is the audit log tamper-proof?" | **No. Tamper-evident.** A superuser can rewrite a row and recompute the tail; external anchoring is the fix. Getting this one wrong would undo the credibility the rest of the project earns<br>**বাংলা:** **না। tamper-evident।** superuser একটা সারি বদলে শেকলটা আবার হিসাব করে ফেলতে পারে; সমাধান হলো বাইরে anchor করা। এই একটা প্রশ্নে ভুল উত্তর দিলে বাকি সবটুকু দিয়ে অর্জিত বিশ্বাস নষ্ট হয়ে যায় |

**Never claim / কখনো দাবি করবেন না:** production deployment, real transaction
volumes, use by a compliance team, or any accuracy figure that is not in
`make bench` output.

## 23.11 Standards compliance - দেওয়া মান কতটা মানা হয়েছে

**বাংলা:** দুইটা ইন্ডাস্ট্রি স্ট্যান্ডার্ড অনুসরণ করা হয়েছে — একটা backend-এর
জন্য, একটা frontend-এর জন্য। যেখানে মানা হয়নি, সেখানে **কেন মানা হয়নি** সেটা
লেখা আছে; নীরবে বাদ দেওয়া হয়নি। একজন রিভিউয়ারের কাছে "মানিনি, এই কারণে" আর
"মানিনি, বলিওনি" — এই দুইটা সম্পূর্ণ আলাদা কথা।

**English:** Two supplied standards govern this code, one for the backend and
one for the frontend. Where the code departs from either, the departure is
written down with its reason rather than taken silently — the difference
between "deviated, and here is why" and "deviated" being most of what a
reviewer is actually assessing.

### The backend standard - backend-এর মান

**বাংলা:** নির্ধারিত ফোল্ডার কাঠামোয় পুরো refactor করা হয়েছে।

The prescribed tree was adopted in full: `src/main.py`, `src/api/v1/router.py`,
domain modules (`auth`, `screening`, `alerts`, `audit`), shared `src/llm/` and
`src/guardrails/`, plus `src/execution/`, `src/common/`, `src/evaluation/` and
a top-level `evaluation/`.

Three material deviations, each recorded in
[`docs/standards/DEVIATIONS.md`](docs/standards/DEVIATIONS.md):

**বাংলা:** তিনটা উল্লেখযোগ্য বিচ্যুতি, প্রতিটাই কারণসহ ওই ফাইলে লেখা:

| Deviation | Reason |
|---|---|
| One central settings class instead of per-area config<br>**এক জায়গায় সব সেটিং** | Renaming roughly 90 environment variables would break every `.env` and every documentation line quoting one. The cost of compliance exceeded its benefit<br>**বাংলা:** ৯০টা ভ্যারিয়েবলের নাম বদলালে প্রতিটা `.env` আর ডকুমেন্টের প্রতিটা লাইন ভাঙত — মান মানার খরচটা লাভের চেয়ে বেশি হতো |
| A `repository.py` per domain<br>**প্রতি ডোমেইনে আলাদা repository** | Keeps the data-access layer beside the domain it serves, which is where a reader looks for it<br>**বাংলা:** ডেটা পড়ার কোডটা যে ডোমেইনের, তার পাশেই থাকে — পাঠক ওখানেই খোঁজেন |
| `src/api/meta.py` for unversioned health endpoints<br>**health endpoint version ছাড়া** | A health probe must not be versioned; an orchestrator cannot negotiate an API version before deciding whether the container is alive<br>**বাংলা:** কন্টেইনার বেঁচে আছে কি না বোঝার আগে orchestrator কোনো API version নিয়ে দরকষাকষি করতে পারে না |

**Important, and stated plainly / গুরুত্বপূর্ণ কথা:** the standard names seven
companion documents — covering async execution, Pydantic conventions, API
conventions, guardrails, AI evaluation, API security and agent security — and
instructs that each be read before writing the corresponding code. **None of
them was provided.** Only the unified standard document was available, so its
summary sections were followed and the detailed conventions behind them could
not be. If those documents can be supplied, the security and evaluation
sections of this codebase deserve a re-check against them.

**বাংলা:** মানটিতে সাতটা সহযোগী নথির কথা বলা আছে, যেগুলো সংশ্লিষ্ট কোড লেখার
আগে পড়তে বলা হয়েছে। **সেই নথিগুলো দেওয়া হয়নি** — শুধু মূল নথিটা ছিল। তাই তার
সারাংশ অংশগুলো মানা হয়েছে, বিস্তারিত নিয়মগুলো মানা যায়নি। নথিগুলো পাওয়া গেলে
security আর evaluation অংশ দুটো আবার মিলিয়ে দেখা দরকার।

### The frontend standard - frontend-এর মান

**বাংলা:** একটাই অনুমোদিত পরিবর্তন — JavaScript + JSDoc-এর বদলে TypeScript,
আন্তর্জাতিক showcase-এর কথা ভেবে।

Followed with one approved substitution: TypeScript in place of
JavaScript with JSDoc, for an international showcase. Everything else applies
and is in place — feature modules, `@/` absolute imports, TanStack Query with
hierarchical key factories, co-located validators, every loading, error and
empty state rendered, lazy-loaded heavy routes, RBAC guards, no `localStorage`
token reads, and no floating-point money anywhere.

The standard's strangler-fig rules — the ones that freeze specific legacy
directories and route new work around them — do not apply here: this is a
greenfield repository with none of those files.

**বাংলা:** বাকি সব শর্তই মানা হয়েছে — feature module, `@/` import, TanStack
Query, loading/error/empty তিনটা অবস্থাই আঁকা, ভারী route lazy-load, RBAC
guard, `localStorage` থেকে টোকেন না পড়া, আর কোথাও floating-point টাকা নয়।
পুরনো কোড ঘিরে কাজ করার নিয়মগুলো এখানে খাটে না — এটা একদম নতুন repository।

## 23.12 Closing assessment - শেষ কথা

**বাংলা:** আর্কিটেকচার, টেস্টিং আর সততা — এই তিনটায় প্রজেক্টটা শক্ত। অপারেশনাল
পরিপক্বতায় দুর্বল, আর সেটাই সবচেয়ে বড় ফাঁক।

This is a strong portfolio project with one clear weakness.

What makes it strong is not the feature count. It is that the central
engineering claim — deterministic decisions, the model confined to drafting —
is enforced by structure and verified by tests, and that the measurements
supporting it are reproducible and deliberately unflattering wherever the
honest number is the lower one.

**বাংলা:** শক্তিটা ফিচারের সংখ্যায় নয়। শক্তিটা হলো — মূল দাবিটা (সিদ্ধান্ত
deterministic, মডেল কেবল খসড়ায় সীমাবদ্ধ) **কাঠামো দিয়ে আটকানো** আর টেস্ট দিয়ে
যাচাই করা; আর তার সমর্থনে যে মাপগুলো, সেগুলো পুনরাবৃত্তিযোগ্য এবং যেখানে সৎ
সংখ্যাটা কম, সেখানে ইচ্ছাকৃতভাবেই কম লেখা।

What holds it back is operational maturity. There is no way to observe the
running system beyond reading logs, no migration has ever evolved a
partitioned table, and the frontend is tested only where the arithmetic
lives. None of that is hidden, but all of it is visible to a senior reviewer.

**বাংলা:** আটকে রাখছে অপারেশনাল পরিপক্বতা। চলমান সিস্টেমটা লগ পড়া ছাড়া দেখার
কোনো উপায় নেই, কোনো migration এখনো partitioned টেবিল বদলায়নি, আর frontend-এ
টেস্ট আছে কেবল যেখানে অঙ্ক আছে। কোনোটাই লুকানো নয় — কিন্তু সবগুলোই একজন সিনিয়র
রিভিউয়ারের চোখে পড়বে।

Do items 1 and 2 of [§23.6](#236-improvement-opportunities-ranked---উন্নতির-সুযোগ-ক্রম-অনুসারে)
and the gap mostly closes, for roughly two days of work.

**Confidence in this assessment:** high on anything executed, medium on the
compose stack, and deliberately conservative on anything that could not be
run.

---

# Completion Checklist

আপনার repo push করার আগে এগুলো যাচাই করুন:

- [ ] `pytest` — সব test pass, coverage > 80%
- [ ] `ruff check src tests` — কোনো error নেই
- [ ] `python scripts/seed.py` — demo চলে, narrative আসে
- [ ] `python scripts/benchmark.py` — সংখ্যা পেয়েছেন, README-তে বসিয়েছেন
- [ ] `docker compose up` — stack চলে, `/health` 200 দেয়
- [ ] CI badge green
- [ ] Live demo link README-তে আছে
- [ ] README-তে কোনো দাবি নেই যা আপনি মাপেননি
- [ ] `.env` gitignore-এ আছে, কোনো API key commit হয়নি
- [ ] LICENSE file আছে (MIT)
- [ ] Repo GitHub profile-এ pinned

---

**বাংলা:** এই গাইডের মূল শিক্ষাটা একটাই — **LLM কোথায় বসে, আর কোথায় বসে না**।
সিদ্ধান্ত নেয় নিয়ম, মডেল শুধু লেখে। এই একটা সীমারেখাই পুরো সিস্টেমটাকে
নিয়ন্ত্রকের কাছে ব্যাখ্যাযোগ্য রাখে।

**English:** If this guide leaves one idea behind, let it be the boundary:
**rules decide, the model only writes.** Everything else here — the
partitioning, the hash chain, the maker-checker constraints, the thirteen-model
benchmark — exists to make that boundary verifiable rather than merely
claimed.
