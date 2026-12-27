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
| **150,104 txn/sec** | Rule-engine speed<br>**বাংলা:** নিয়ম যাচাইয়ের গতি |
| **Recall 1.000 · Precision 0.9623** | 510 planted cases: none missed, 20 false alarms<br>**বাংলা:** ৫১০টা পরিকল্পিত কেসের একটাও বাদ যায়নি, ২০টা মিথ্যা সংকেত |
| **99.68% fewer LLM calls** | Only HIGH-risk alerts reach the model<br>**বাংলা:** শুধু উচ্চ-ঝুঁকির alert মডেল পর্যন্ত যায় |
| **0.00% false rejection** | The figure-checking guardrail never blocks a correct draft<br>**বাংলা:** সঠিক খসড়া কখনো আটকায় না |
| **1,322 tests, 89.47% coverage** | 1,121 backend + 201 frontend<br>**বাংলা:** টেস্টের সংখ্যা ও আওতা |

### How to read this document - এই ডকুমেন্ট কীভাবে পড়বেন

**বাংলা:** পুরোটা পড়ার দরকার নেই। আপনি কী জানতে চান, সেই অনুযায়ী সরাসরি
যান — নিচের টেবিলটাই আপনার মানচিত্র।

| If you are… / আপনি যদি… | Read / পড়ুন |
|---|---|
| **Completely new to this**<br>**একদম নতুন** | [Glossary](#glossary---শব্দসংক্ষেপ-ও-পরিভাষা) → then [§4 The whole project in one read](#4-the-whole-project-in-one-read---এক-পড়াতেই-পুরো-প্রজেক্ট)<br>**বাংলা:** আগে শব্দার্থ, তারপর §4 — এই দুটোতেই পুরো ছবি পাবেন |
| **Completely new, and want to be walked through the code**<br>**নতুন, আর কোড ধরে হাঁটতে চান** | [§4.13 Follow one transaction end to end](#413-follow-one-transaction-end-to-end---একটা-লেনদেনের-পুরো-যাত্রা) — thirteen stops, one file each, in the order the data moves<br>**বাংলা:** তেরোটা ধাপ, প্রতিটায় একটা ফাইল, ডেটা যে ক্রমে চলে সেই ক্রমে |
| **Asking what it changes for whom**<br>**কার কী বদলায়, জানতে** | [§4.12 Who it changes things for](#412-who-it-changes-things-for---কার-কী-বদলায়---impacts) — per role, with the measured numbers and the honest "does not change" list<br>**বাংলা:** পদ ধরে ধরে, মাপা সংখ্যাসহ, আর "যা বদলায় না" তার সৎ তালিকা |
| **In a hurry (10 minutes)**<br>**তাড়াহুড়োয়** | [§4.1 Summary in sixty seconds](#41-summary-in-sixty-seconds---ষাট-সেকেন্ডে-সারসংক্ষেপ) and [§4.3 The flow](#43-the-flow---প্রবাহ) |
| **A reviewer or interviewer**<br>**রিভিউয়ার বা ইন্টারভিউয়ার** | [§2 The core insight](#2-the-core-engineering-insight---মূল-সিদ্ধান্ত) → [§5 The three controls](#5-the-three-controls-in-detail---তিনটি-নিয়ন্ত্রণ---বিস্তারিত) → [§9 The honest assessment](#9-honest-assessment---gaps-defects-and-what-comes-next---সৎ-মূল্যায়ন) |
| **Building something like it from scratch**<br>**শূন্য থেকে নিজে বানাতে চান** | [Part V, §13 Step 0](#13-step-0-project-setup---প্রজেক্ট-সেটআপ) onward, in order — but read its warning first: the appendix builds an **earlier, smaller** prototype than this repository holds<br>**বাংলা:** পরিশিষ্ট §১৩ থেকে ক্রমানুসারে — তবে আগে সতর্কবার্তাটা পড়ুন, ওটা আজকের repo নয়, **আগের ছোট সংস্করণ** বানায় |
| **Only interested in the AI part**<br>**শুধু AI অংশে আগ্রহী** | [§18 Narrative layer](#18-step-5-llm-narrative-and-typology-layer---llm-ন্যারেটিভ-লেয়ার) → [§8 Model benchmarks](#8-local-model-benchmarks---লোকাল-মডেল-বেঞ্চমার্ক) → [§5.2 The guardrail](#52-guardrail---the-figure-check---সংখ্যা-যাচাই) |
| **Asking who is allowed to do what**<br>**কার কী অনুমতি, জানতে** | [§6 Roles and permissions - RBAC](#6-roles-and-permissions---rbac---কে-কী-করতে-পারবে)<br>**বাংলা:** চারটা পদ, কে কী পারে, আর কীভাবে ঠেকানো হয় |
| **Wanting one feature explained**<br>**একটা ফিচার বুঝতে** | [§7 The features in detail](#7-the-features-in-detail---প্রতিটি-ফিচার-বিস্তারিত) — ten chapters, one per feature, each in the same shape |
| **Preparing for an interview**<br>**ইন্টারভিউর প্রস্তুতি** | [§10.2 Questions feature by feature](#102-interview-questions-feature-by-feature---প্রতিটা-ফিচারের-প্রশ্ন-ও-উত্তর) → [§10.3 The questions designed to trip you up](#103-the-questions-designed-to-trip-you-up---যে-প্রশ্নগুলো-ফাঁদ) |
| **Asking what is missing**<br>**কী নেই, জানতে** | [§10.1 The complete inventory](#101-the-complete-inventory---কী-আছে-আর-কী-নেই) → [§9.5 The gaps](#95-the-gaps---আঠারোটি-ফাঁক) |
| **Wondering if it actually works**<br>**সত্যিই কাজ করে কি না, জানতে** | [§8.3 Results](#83-results---ফলাফল) and [§5.5 Every benchmark column explained](#55-every-benchmark-column-explained---বেঞ্চমার্কের-প্রতিটা-কলাম) |

> **একটা কথা মনে রাখুন / One thing to remember:** এই ডকুমেন্টের প্রতিটা
> সংখ্যা **মাপা**, দাবি করা নয়। যেখানে সীমাবদ্ধতা আছে, সেখানে সেটাও লেখা
> আছে। Every number here was measured, and every limitation is stated
> next to it.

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

**বাংলা:** নিচের সূচিটা **পাঁচটা অংশে** ভাগ করা। নতুন পাঠক হলে Part II থেকে
শুরু করুন — ওটাই আজকের সিস্টেম। Part V হলো পরিশিষ্ট: প্রথম প্রোটোটাইপটা শূন্য
থেকে বানানোর নির্দেশনা, যা আজকের repo-র গঠনের সাথে মেলে না।

**English:** Five parts. A first-time reader should start at **Part II** —
that is the system as it stands. **Part V** is an appendix: the original
build of the first prototype, which no longer matches the repository layout.
Everything in Parts I to IV was written *after* that build and reports what
was **measured**, not what was planned.

**বাংলা:** Part I–IV-এর সবকিছু ওই প্রথম বিল্ডের **পরে** লেখা, আর সেখানে যা আছে
তা **মাপা** ফল — পরিকল্পনা নয়।

| # | Section | বাংলা |
|---|---------|-------|
| 🚀 | [Start here - how to read this](#start-here---এখান-থেকে-শুরু-করুন) | এখান থেকে শুরু করুন |
| 📖 | [Glossary - every abbreviation](#glossary---শব্দসংক্ষেপ-ও-পরিভাষা) | শব্দসংক্ষেপ ও পরিভাষা |
| | **[Part I - What this project is](#part-i---what-this-project-is---এই-প্রজেক্ট-কী)** | **এই প্রজেক্ট কী** |
| 1 | [Why This Project Wins Interviews](#1-why-this-project-wins-interviews---কেন-এই-প্রজেক্ট-কাজ-করে) | কেন এই প্রজেক্ট কাজ করে |
| 2 | [The Core Engineering Insight](#2-the-core-engineering-insight---মূল-সিদ্ধান্ত) | মূল সিদ্ধান্ত |
| 3 | [Architecture](#3-architecture---আর্কিটেকচার) | আর্কিটেকচার |
| | **[Part II - The system as it stands](#part-ii---the-system-as-it-stands---বর্তমান-সিস্টেম)** | **বর্তমান সিস্টেম** |
| 4 | [The Whole Project in One Read](#4-the-whole-project-in-one-read---এক-পড়াতেই-পুরো-প্রজেক্ট) | এক পড়াতেই পুরো প্রজেক্ট |
| 4.1 | [Summary in sixty seconds](#41-summary-in-sixty-seconds---ষাট-সেকেন্ডে-সারসংক্ষেপ) | ষাট সেকেন্ডে সারসংক্ষেপ |
| 4.2 | [Why rules decide and the model only writes](#42-why-rules-decide-and-the-model-only-writes---কেন-ai-সিদ্ধান্ত-নেয়-না) | কেন AI সিদ্ধান্ত নেয় না |
| 4.3 | [The flow](#43-the-flow---প্রবাহ) | প্রবাহ |
| 4.4 | [The business logic - all eleven rules](#44-the-business-logic---all-eleven-rules---এগারোটি-রুল) | এগারোটি রুল |
| 4.5 | [The database](#45-the-database---ডেটাবেস---erd) | ডেটাবেস - ERD |
| 4.6 | [Where every piece of code lives](#46-where-every-piece-of-code-lives---কোন-কোড-কোথায়) | কোন কোড কোথায় |
| 4.7 | [How it scales](#47-how-it-scales---স্কেল-কীভাবে-করা-হলো) | স্কেল কীভাবে করা হলো |
| 4.8 | [What a novice should take away](#48-what-a-novice-should-take-away---নতুনদের-জন্য-সারকথা) | নতুনদের জন্য সারকথা |
| 4.9 | [Run it yourself in four commands](#49-run-it-yourself-in-four-commands---চালিয়ে-দেখুন) | চালিয়ে দেখুন |
| 4.10 | [What else could be built](#410-what-else-could-be-built---আর-কী-কী-ফিচার-যোগ-করা-যেত) | আর কী কী ফিচার যোগ করা যেত |
| 4.11 | [How it scales further](#411-how-it-scales-further---আরও-স্কেল-কীভাবে-করা-যাবে) | আরও স্কেল কীভাবে করা যাবে |
| 4.12 | [Who it changes things for](#412-who-it-changes-things-for---কার-কী-বদলায়---impacts) | কার কী বদলায় - impacts |
| 4.13 | [Follow one transaction end to end](#413-follow-one-transaction-end-to-end---একটা-লেনদেনের-পুরো-যাত্রা) | একটা লেনদেনের পুরো যাত্রা |
| 5 | [The Three Controls in Detail](#5-the-three-controls-in-detail---তিনটি-নিয়ন্ত্রণ---বিস্তারিত) | তিনটি নিয়ন্ত্রণ - বিস্তারিত |
| 5.1 | [Validation - the input gate](#51-validation---the-input-gate---ইনপুট-যাচাই) | ইনপুট যাচাই |
| 5.2 | [Guardrail - the figure check](#52-guardrail---the-figure-check---সংখ্যা-যাচাই) | সংখ্যা যাচাই |
| 5.3 | [Maker-checker - the authority check](#53-maker-checker---the-authority-check---অনুমোদন-যাচাই) | অনুমোদন যাচাই |
| 5.4 | [The three together](#54-the-three-together---তিনটা-একসাথে) | তিনটা একসাথে |
| 5.5 | [Every benchmark column explained](#55-every-benchmark-column-explained---বেঞ্চমার্কের-প্রতিটা-কলাম) | বেঞ্চমার্কের প্রতিটা কলাম |
| 6 | [Roles and Permissions - RBAC](#6-roles-and-permissions---rbac---কে-কী-করতে-পারবে) | কে কী করতে পারবে |
| 6.1 | [The four roles](#61-the-four-roles---চারটি-ভূমিকা) | চারটি ভূমিকা |
| 6.2 | [Who can do what](#62-who-can-do-what---কোন-পদ-কী-পারে) | কোন পদ কী পারে |
| 6.3 | [How it is enforced](#63-how-it-is-enforced---কীভাবে-কার্যকর-হয়) | কীভাবে কার্যকর হয় |
| 6.4 | [The case lifecycle, role by role](#64-the-case-lifecycle-role-by-role---কেস-কোন-পথে-এগোয়) | কেস কোন পথে এগোয় |
| 6.5 | [What RBAC here does not do](#65-what-rbac-here-does-not-do---যা-এই-rbac-করে-না) | যা এই RBAC করে না |
| 6.6 | [Every screen, control by control](#66-every-screen-control-by-control---প্রতিটি-পর্দা-প্রতিটি-বোতাম) | প্রতিটি পর্দা, প্রতিটি বোতাম — স্ক্রিনশটসহ |
| 7 | [The Features in Detail](#7-the-features-in-detail---প্রতিটি-ফিচার-বিস্তারিত) | প্রতিটি ফিচার বিস্তারিত<br>**বাংলা:** এগারোটা ফিচার, প্রতিটা একই ছাঁচে — কী সমস্যার জন্য, কোন সিদ্ধান্ত, কী মাপা হয়েছে, আর কী করে না |
| 7.1 | [User administration](#71-user-administration---ব্যবহারকারী-ব্যবস্থাপনা) | ব্যবহারকারী ব্যবস্থাপনা |
| 7.2 | [Rule administration](#72-rule-administration---রুল-ব্যবস্থাপনা) | রুল ব্যবস্থাপনা |
| 7.3 | [Sanctions and watchlist screening](#73-sanctions-and-watchlist-screening---নিষেধাজ্ঞা-তালিকায়-নাম-মেলানো) | নিষেধাজ্ঞা তালিকায় নাম মেলানো |
| 7.4 | [Filing export](#74-filing-export---ctr-ও-str-নথি-তৈরি) | CTR ও STR নথি তৈরি |
| 7.5 | [Observability](#75-observability---মেট্রিক-ড্যাশবোর্ড-ও-alert-নিয়ম) | মেট্রিক, ড্যাশবোর্ড ও alert নিয়ম |
| 7.6 | [Counterparty network detection](#76-counterparty-network-detection---লেনদেনের-জাল-থেকে-ধরা) | লেনদেনের জাল থেকে ধরা |
| 7.7 | [Threshold tuning from analyst dispositions](#77-threshold-tuning-from-analyst-dispositions---বিশ্লেষকের-সিদ্ধান্ত-থেকে-সীমা-শেখা) | বিশ্লেষকের সিদ্ধান্ত থেকে সীমা শেখা |
| 7.8 | [Notification delivery](#78-notification-delivery---সিদ্ধান্ত-মানুষের-কাছে-পৌঁছানো) | সিদ্ধান্ত মানুষের কাছে পৌঁছানো |
| 7.9 | [The case file](#79-the-case-file---সিদ্ধান্তের-আশেপাশের-নথি) | সিদ্ধান্তের আশেপাশের নথি |
| 7.10 | [Regulator acknowledgement](#710-regulator-acknowledgement---পাঠানোর-পরে-কী-হলো) | পাঠানোর পরে কী হলো |
| 7.11 | [Audit head anchoring](#711-audit-head-anchoring---audit-শিকলের-মাথায়-সই) | audit শিকলের মাথায় সই |
| | **[Part III - The evidence](#part-iii---the-evidence---প্রমাণ-ও-মূল্যায়ন)** | **প্রমাণ ও মূল্যায়ন** |
| 8 | [Local Model Benchmarks](#8-local-model-benchmarks---লোকাল-মডেল-বেঞ্চমার্ক) | লোকাল মডেল বেঞ্চমার্ক |
| 8.1 | [How to run it yourself](#81-how-to-run-it-yourself---নিজে-কীভাবে-চালাবেন) | নিজে কীভাবে চালাবেন |
| 8.2 | [What is measured, and why](#82-what-is-measured-and-why---কী-মাপা-হয়-এবং-কেন) | কী মাপা হয় এবং কেন |
| 8.3 | [Results](#83-results---ফলাফল) | ফলাফল |
| 8.4 | [What the numbers say](#84-what-the-numbers-say---সংখ্যাগুলো-কী-বলছে) | সংখ্যাগুলো কী বলছে |
| 8.5 | [Changing the sweep from .env](#85-changing-the-sweep-from-env---env-থেকে-বদলানো) | .env থেকে বদলানো |
| 8.6 | [Choosing a model](#86-choosing-a-model---কোন-মডেল-বাছবেন) | কোন মডেল বাছবেন |
| 8.7 | [CPU vs GPU, selected from .env](#87-cpu-vs-gpu-selected-from-env---cpu-না-gpu---env-থেকে-নির্বাচন) | CPU না GPU - .env থেকে নির্বাচন |
| 9 | [Honest Assessment - Gaps Defects and What Comes Next](#9-honest-assessment---gaps-defects-and-what-comes-next---সৎ-মূল্যায়ন) | সৎ মূল্যায়ন |
| 9.1 | [The verdict in one page](#91-the-verdict-in-one-page---এক-পাতায়-রায়) | এক পাতায় রায় |
| 9.2 | [What was asked and what was delivered](#92-what-was-asked-and-what-was-delivered---যা-চাওয়া-হয়েছিল) | যা চাওয়া হয়েছিল |
| 9.3 | [Verification evidence](#93-verification-evidence---প্রতিটা-সংখ্যার-পেছনের-কমান্ড) | প্রতিটা সংখ্যার পেছনের কমান্ড |
| 9.4 | [What is genuinely strong](#94-what-is-genuinely-strong---যেগুলো-সত্যিই-শক্ত) | যেগুলো সত্যিই শক্ত |
| 9.5 | [The gaps](#95-the-gaps---আঠারোটি-ফাঁক) | আঠারোটি ফাঁক |
| 9.6 | [Improvement opportunities ranked](#96-improvement-opportunities-ranked---উন্নতির-সুযোগ-ক্রম-অনুসারে) | উন্নতির সুযোগ ক্রম অনুসারে |
| 9.7 | [Risks for a public showcase](#97-risks-for-a-public-showcase---পাবলিক-repo-র-ঝুঁকি) | পাবলিক repo-র ঝুঁকি |
| 9.8 | [The fifty two defects found during the build](#98-the-fifty-two-defects-found-during-the-build---যে-৫২টি-বাগ-ধরা-পড়েছে) | যে ৫২টি বাগ ধরা পড়েছে |
| 9.9 | [What could not be verified](#99-what-could-not-be-verified---যা-যাচাই-করা-যায়নি) | যা যাচাই করা যায়নি |
| 9.10 | [Interview readiness](#910-interview-readiness---ইন্টারভিউয়ের-প্রস্তুতি) | ইন্টারভিউয়ের প্রস্তুতি |
| 9.11 | [Standards compliance](#911-standards-compliance---দেওয়া-মান-কতটা-মানা-হয়েছে) | দেওয়া মান কতটা মানা হয়েছে |
| 9.12 | [Closing assessment](#912-closing-assessment---শেষ-কথা) | শেষ কথা |
| 9.13 | [Production readiness](#913-production-readiness---প্রোডাকশনে-নেওয়া-যাবে-কি-না) | প্রোডাকশনে নেওয়া যাবে কি না, কী আটকাচ্ছে |
| 10 | [Full Project Analysis](#10-full-project-analysis---পুরো-প্রজেক্টের-বিশ্লেষণ) | পুরো প্রজেক্টের বিশ্লেষণ<br>**বাংলা:** কী আছে, কী নেই, কোন প্রশ্ন আসবে, কোথায় স্কেল আটকাবে, আর কী বানানো উচিত নয় |
| 10.1 | [The complete inventory](#101-the-complete-inventory---কী-আছে-আর-কী-নেই) | কী আছে আর কী নেই |
| 10.2 | [Interview questions, feature by feature](#102-interview-questions-feature-by-feature---প্রতিটা-ফিচারের-প্রশ্ন-ও-উত্তর) | প্রতিটা ফিচারের প্রশ্ন ও উত্তর |
| 10.3 | [The questions designed to trip you up](#103-the-questions-designed-to-trip-you-up---যে-প্রশ্নগুলো-ফাঁদ) | যে প্রশ্নগুলো ফাঁদ |
| 10.4 | [Where it scales, component by component](#104-where-it-scales-component-by-component---কোথায়-কতদূর-তারপর-কী) | কোথায় কতদূর, তারপর কী |
| 10.5 | [What must not be built, and why](#105-what-must-not-be-built-and-why---যা-বানানো-উচিত-নয়) | যা বানানো উচিত নয় |
| 10.6 | [How to read this repository](#106-how-to-read-this-repository---কে-কীভাবে-পড়বে) | কে কীভাবে পড়বে |
| | **[Part IV - Using it](#part-iv---using-it---কাজে-লাগানো)** | **কাজে লাগানো** |
| 11 | [What to Say in Interviews](#11-what-to-say-in-interviews---ইন্টারভিউতে-কী-বলবেন) | ইন্টারভিউতে কী বলবেন |
| 12 | [Troubleshooting](#12-troubleshooting---সমস্যা-সমাধান) | সমস্যা সমাধান |
| | **[Part V - Appendix: building the first prototype](#part-v---appendix-building-the-first-prototype---পরিশিষ্ট-প্রথম-প্রোটোটাইপ)** | **পরিশিষ্ট: প্রথম প্রোটোটাইপ** |
| 13 | [Step 0: Project Setup](#13-step-0-project-setup---প্রজেক্ট-সেটআপ) | প্রজেক্ট সেটআপ |
| 14 | [Step 1: Config and LLM Provider Layer](#14-step-1-config-and-llm-provider-layer---কনফিগ-ও-llm-লেয়ার) | কনফিগ ও LLM লেয়ার |
| 15 | [Step 2: Data Models Pydantic](#15-step-2-data-models-pydantic---ডেটা-মডেল) | ডেটা মডেল |
| 16 | [Step 3: Synthetic Data Generator](#16-step-3-synthetic-data-generator---সিনথেটিক-ডেটা-জেনারেটর) | সিনথেটিক ডেটা জেনারেটর |
| 17 | [Step 4: Deterministic Rule Engine](#17-step-4-deterministic-rule-engine---রুল-ইঞ্জিন) | রুল ইঞ্জিন |
| 18 | [Step 5: LLM Narrative and Typology Layer](#18-step-5-llm-narrative-and-typology-layer---llm-ন্যারেটিভ-লেয়ার) | LLM ন্যারেটিভ লেয়ার |
| 19 | [Step 6: Orchestration Pipeline](#19-step-6-orchestration-pipeline---অর্কেস্ট্রেশন) | অর্কেস্ট্রেশন |
| 20 | [Step 7: FastAPI Service](#20-step-7-fastapi-service---api-সার্ভিস) | API সার্ভিস |
| 21 | [Step 8: Tests](#21-step-8-tests---টেস্ট) | টেস্ট |
| 22 | [Step 9: Docker and docker-compose](#22-step-9-docker-and-docker-compose---ডকার) | ডকার |
| 23 | [Step 10: GitHub Actions CI](#23-step-10-github-actions-ci---ci-পাইপলাইন) | CI পাইপলাইন |
| 24 | [Step 11: Deploy Free to Cloud](#24-step-11-deploy-free-to-cloud---ফ্রি-ক্লাউড-ডিপ্লয়) | ফ্রি ক্লাউড ডিপ্লয় |
| 25 | [Step 12: Benchmark and Measure](#25-step-12-benchmark-and-measure---বেঞ্চমার্ক) | বেঞ্চমার্ক |

**Also read**

| Document | What it is |
|---|---|
| [`README.md`](README.md) | The project's README — what actually exists |
| [`docs/WALKTHROUGH.md`](docs/WALKTHROUGH.md) | Code tour in English, file by file |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | 34 ADRs, each with the cost accepted |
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
| **CPU / GPU** | Central / Graphics Processing Unit | মডেল কোথায় চলবে (§8.7) |
| **VRAM** | Video RAM | GPU-র নিজস্ব মেমোরি |
| **CUDA** | Compute Unified Device Architecture | NVIDIA GPU কম্পিউট প্ল্যাটফর্ম |
| **Metal** | — | Apple Silicon-এর GPU API |
| **DRY** | Don't Repeat Yourself | একই কোড দুইবার নয় |
| **ADR** | Architecture Decision Record | স্থাপত্য সিদ্ধান্তের লিখিত নথি |
| **MSW** | Mock Service Worker | ফ্রন্টএন্ড টেস্টে নকল API |
| **SLA** | Service Level Agreement | সেবার সময়সীমার প্রতিশ্রুতি |
| **NDA** | Non-Disclosure Agreement | গোপনীয়তা চুক্তি |

# Part I - What this project is - এই প্রজেক্ট কী

**বাংলা:** তিনটা ছোট অধ্যায়। সমস্যাটা কী, মূল সিদ্ধান্তটা কী, আর কাঠামোটা
কেমন। পড়তে ১০ মিনিট।

**English:** Three short chapters: the problem, the one engineering decision
everything else follows from, and the shape of the system. Ten minutes.

---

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

2. SCREEN      rules.py → for each txn, run 11 rules
                          → Alert(rule_ids, risk_score, evidence)
                          → ~4% flag rate (realistic)

3. NARRATE     narrative.py → ONLY flagged alerts go to LLM
                              → STR draft (EN) + Bengali summary
                              → typology label + confidence

4. SERVE       api.py → POST /screen, POST /narrate, GET /alerts
```

---

# Part II - The system as it stands - বর্তমান সিস্টেম

**বাংলা:** **নতুন পাঠকের জন্য এই অংশটাই আসল।** এখানে যা লেখা আছে, সবই আজকের
repo-তে সত্যি — কোড, ডেটাবেস, নিয়ম, ভূমিকা, প্রতিটা ফিচার। §13 একা পড়লেই পুরো
সিস্টেম বোঝা যায়; §13.১৩-এ একটা লেনদেন ধরে কোডের ভেতর দিয়ে হেঁটে আসা যায়।

**English:** **If you read one part, read this one.** Everything here
describes the repository as it exists today: the flow, the rules, the schema,
the roles and every feature. §13 alone is enough to understand the system;
§13.13 walks one transaction through the real files, stop by stop.

---

# 4. The Whole Project in One Read - এক পড়াতেই পুরো প্রজেক্ট

> **আপনার প্রশ্ন / Your questions:** *"where are you adding code and
> calculation? full business logics, full project summary in very short,
> impact, flow diagram, ERD, how are you doing, keno eibave korlam? and
> r o ki ki feature add korte partam or r ki ki feature add korle best
> hobe? and scale kivabe kora holo? and further scale kivabe kora jabe?
> … jeno ekjon novice o just ekbar reading porle full project er sob
> kisui clearly bujhte pare."*
>
> এই অধ্যায়টা সেই উত্তর। পরিশিষ্টের §১৩–§২৫ হলো *কীভাবে বানাবেন*, আর এই
> অংশটা হলো *কী বানানো হয়েছে এবং কেন*। নতুন কেউ শুধু এই একটা অধ্যায় পড়লেই
> পুরো সিস্টেম বুঝে যাবে — আর §৪.১৩-এ কোড ধরে একবার হেঁটেও আসা যাবে।
>
> The appendix (§13–§25) is the build. This chapter is the finished system:
> what it does, where every calculation lives, and why each decision went the
> way it did. Read only this and you can navigate the whole repository; §4.13
> then walks one transaction through the real files.

## 4.1 Summary in sixty seconds - ষাট সেকেন্ডে সারসংক্ষেপ

**বাংলা:** ব্যাংকের লেনদেন থেকে সন্দেহজনক আচরণ ধরা হয় **নির্দিষ্ট নিয়ম (rules)
দিয়ে — AI দিয়ে নয়**। AI শুধু ধরা-পড়া কেসের রিপোর্ট লেখে। তাই সিদ্ধান্ত সবসময়
একই, যাচাইযোগ্য ও নিয়ন্ত্রকের কাছে ব্যাখ্যাযোগ্য।

**English:** Transactions go in. Eleven deterministic rules decide what is
suspicious. An LLM (Large Language Model) writes *only* the prose of the report. The decision is
never the model's.

| | |
|---|---|
| **Problem**<br>**সমস্যা** | An analyst reads ~200 alerts/day and writes each STR (Suspicious Transaction Report) by hand<br>**বাংলা:** একজন বিশ্লেষককে দিনে ~২০০টা alert পড়তে হয়, আর প্রতিটা STR হাতে লিখতে হয় |
| **What it does**<br>**এটা কী করে** | Screens transactions, scores alerts, drafts a bilingual STR, routes it maker-checker<br>**বাংলা:** লেনদেন যাচাই করে, alert-এ স্কোর বসায়, দুই ভাষায় STR-এর খসড়া লেখে, আর maker-checker পথে পাঠায় |
| **The one idea**<br>**মূল কথা একটাই** | **Rules decide. The model only writes.**<br>**বাংলা:** **নিয়ম সিদ্ধান্ত নেয়। মডেল শুধু লেখে।** |
| **Measured**<br>**মাপা ফলাফল** | 150k txn/sec · recall 1.000 · precision 0.9623 · 99.68% fewer LLM calls — **530-case sweep**<br>**বাংলা:** সেকেন্ডে ১.৫০ লাখ লেনদেন · recall ১.০০০ · precision ০.৯৬২৩ · LLM কল ৯৯.৬৮% কম — **৫৩০টা কেসে মাপা** |
| **Stack**<br>**প্রযুক্তি** | FastAPI · PostgreSQL 16 · Redis · React 18 · Ollama (local, $0)<br>**বাংলা:** সবটাই লোকাল, খরচ শূন্য — কোনো cloud API লাগে না |
| **Scale proof**<br>**স্কেলের প্রমাণ** | 3,490 txns, 26 alerts, 45 audit rows live right now; 733 txns screened in **2.0 ms**<br>**বাংলা:** এই মুহূর্তে ডেটাবেসে ৩,৪৯০টা লেনদেন, ২৬টা alert, ৪৫টা audit সারি; ৭৩৩টা লেনদেন যাচাই হয়েছে **২.০ মিলিসেকেন্ডে** |

## 4.2 Why rules decide and the model only writes - কেন AI সিদ্ধান্ত নেয় না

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

## 4.3 The flow - প্রবাহ

```mermaid
flowchart TD
    A["Transactions<br/>(CSV / API / generator)"] --> B{"Pydantic validation<br/>floats REJECTED"}
    B -->|invalid| B1["422 — never reaches the engine"]
    B -->|valid| W["Snapshot the active watchlist version<br/>+ settings &amp; rule-set fingerprints"]
    W --> GR["Build this run's transfer graph<br/>who paid whom, in-memory"]
    GR --> C["Rule Engine<br/>R001…R011, pure functions"]
    C --> D["Score per RULE, not per hit<br/>cap 100"]
    D --> E{"Risk band"}
    E -->|"< 25"| F["low — no alert"]
    E -->|">= 25"| G["Alert created<br/>alert_id = f(evidence_hash)"]
    G --> H["Persist: alerts + rule_hits<br/>+ append-only audit_log"]
    H --> I{"risk >= HIGH?"}
    I -->|no| J["Stop. 99.68% stop here."]
    I -->|yes| K["LLM drafts narrative<br/>EN + BN"]
    K --> L{"Guardrail:<br/>every figure in evidence?"}
    L -->|no| M["REJECT -> template fallback"]
    L -->|yes| N["Narrative stored"]
    M --> O["Analyst reviews"]
    N --> O
    O --> P{"Maker-checker<br/>approver != drafter"}
    P --> Q["Filing: CTR / STR"]
    Q --> R["Rendered from a template version<br/>XML / CSV / PDF"]
    R --> S["Submitted — ack_due_at written<br/>at this moment, never derived"]
    S --> T{"Did the regulator answer<br/>before the deadline?"}
    T -->|no| U["Daily cron raises it as overdue"]
    T -->|yes| V["acknowledged / queried / rejected"]
    H --> NO["Notification outbox: one row per<br/>subscribed channel"]
    NO --> NW["Worker drains it, retries with backoff"]
```

**The same diagram, step by step / উপরের ছবিটা ধাপে ধাপে:**

| Step<br>**ধাপ** | What happens<br>**কী হয়** | Why<br>**কেন** |
|---|---|---|
| 1<br>**১** | Transactions arrive — CSV, API or the generator<br>**বাংলা:** লেনদেন আসে (CSV / API / জেনারেটর) | One entrance, so one place to validate<br>**বাংলা:** ঢোকার একটাই দরজা |
| 2<br>**২** | Pydantic validation — **floats rejected**<br>**বাংলা:** Pydantic যাচাই — **float বাতিল** | Bad input never reaches the engine at all<br>**বাংলা:** ভুল ইনপুট ইঞ্জিন পর্যন্ত পৌঁছায়ই না |
| 2a<br>**২ক** | The run takes a snapshot: which watchlist version is active, which thresholds are in force, which rule versions<br>**বাংলা:** রান একটা ছবি তুলে রাখে — কোন watchlist সংস্করণ সক্রিয়, কোন সীমা কার্যকর, রুলের কোন সংস্করণ | Six months later the alert still explains itself, because the run says which world it was judged in<br>**বাংলা:** ছয় মাস পরেও alert নিজেকে ব্যাখ্যা করতে পারে, কারণ রান বলে দেয় কোন অবস্থায় বিচারটা হয়েছিল |
| 2b<br>**২খ** | The transfer graph for this run is built in memory — who paid whom<br>**বাংলা:** এই রানের লেনদেনের জাল স্মৃতিতে তৈরি হয় — কে কাকে পাঠিয়েছে | R010 and R011 need structure, not single transactions. Building it once per run, not per rule, keeps the engine pure<br>**বাংলা:** R010 আর R011-এর দরকার গঠন, একক লেনদেন নয়। প্রতি রুলে নয়, প্রতি রানে একবার বানালে ইঞ্জিন বিশুদ্ধ থাকে |
| 3<br>**৩** | The rule engine runs R001 to R011<br>**বাংলা:** Rule engine R001–R011 চলে | Pure functions, no side effects, no I/O<br>**বাংলা:** বিশুদ্ধ ফাংশন, কোনো পার্শ্বপ্রতিক্রিয়া নেই |
| 4<br>**৪** | Score **once per rule**, capped at 100<br>**বাংলা:** স্কোর — **প্রতি rule-এ একবার**, সর্বোচ্চ ১০০ | Counting the same rule repeatedly inflates the score<br>**বাংলা:** একই rule বারবার গুনলে স্কোর ফুলে যেত |
| 5<br>**৫** | Below 25, no alert is raised<br>**বাংলা:** ২৫-এর নিচে হলে alert হয় না | Most transactions stop right here<br>**বাংলা:** অধিকাংশ লেনদেন এখানেই থেমে যায় |
| 6<br>**৬** | Alert created, `alert_id = f(evidence_hash)`<br>**বাংলা:** Alert তৈরি, `alert_id = f(evidence_hash)` | Same evidence gives the same id, always<br>**বাংলা:** একই প্রমাণ → একই id, সবসময় |
| 7<br>**৭** | Persisted: alert, rule hits and an append-only audit row<br>**বাংলা:** সংরক্ষণ: alert + rule_hits + append-only audit_log | Nothing can be edited or deleted afterwards<br>**বাংলা:** মুছে ফেলা বা বদলানো যায় না |
| 8<br>**৮** | If the risk is below HIGH, **it ends here**<br>**বাংলা:** ঝুঁকি HIGH না হলে **এখানেই শেষ** | 99.68% stop here — the model is never called<br>**বাংলা:** ৯৯.৬৮% এখানে থামে — LLM ডাকাই হয় না |
| 9<br>**৯** | The LLM drafts the narrative in English and Bengali<br>**বাংলা:** LLM ইংরেজি + বাংলা খসড়া লেখে | Prose only, never a decision<br>**বাংলা:** শুধু গদ্য, কোনো সিদ্ধান্ত নয় |
| 10<br>**১০** | Guardrail: is every figure present in the evidence?<br>**বাংলা:** Guardrail: প্রতিটা অঙ্ক প্রমাণে আছে কি? | If not, the draft is rejected and a template is filed<br>**বাংলা:** না থাকলে খসড়া বাতিল, template বসে |
| 11<br>**১১** | An analyst reads it<br>**বাংলা:** বিশ্লেষক পড়েন | A human has the last word<br>**বাংলা:** মানুষ শেষ কথা বলে |
| 12<br>**১২** | Maker-checker: the approver is not the drafter<br>**বাংলা:** Maker-checker: অনুমোদনকারী ≠ খসড়াকারী | The database itself refuses the violation<br>**বাংলা:** ডেটাবেস নিজেই আটকায় |
| 13<br>**১৩** | Filing: CTR or STR<br>**বাংলা:** Filing: CTR / STR | The two are independent; neither depends on the other<br>**বাংলা:** দুটো স্বাধীন, একটা আরেকটার উপর নির্ভর করে না |
| 14<br>**১৪** | The filing is rendered from a **published template version** — XML, CSV or PDF<br>**বাংলা:** নথিটা একটা **প্রকাশিত template সংস্করণ** থেকে ছাপা হয় — XML / CSV / PDF | The export records which version produced it, so the file that went out can always be reproduced byte for byte<br>**বাংলা:** কোন সংস্করণ থেকে ছাপা হয়েছিল সেটা লেখা থাকে, তাই পাঠানো ফাইলটা হুবহু আবার বানানো যায় |
| 15<br>**১৫** | On submission, `ack_due_at` is **written**, not calculated later<br>**বাংলা:** জমা দেওয়ার সময়েই `ack_due_at` **লেখা হয়**, পরে হিসাব করা হয় না | If the SLA setting changes next month, old deadlines must not silently move<br>**বাংলা:** আগামী মাসে SLA বদলালে পুরনো সময়সীমা যেন চুপচাপ সরে না যায় |
| 16<br>**১৬** | A daily cron raises anything past its deadline<br>**বাংলা:** প্রতিদিনের cron সময়সীমা পেরোনো নথি তুলে ধরে | Silence is not an event. Nothing arrives to tell you the regulator stayed quiet — so something has to go looking<br>**বাংলা:** নীরবতা কোনো ঘটনা নয়। নিয়ন্ত্রক চুপ থাকলে কোনো বার্তা আসে না — তাই কাউকে খুঁজতে যেতে হয় |
| 17<br>**১৭** | The answer is recorded: acknowledged, queried or rejected<br>**বাংলা:** উত্তর লেখা হয়: গৃহীত, প্রশ্নযুক্ত, বা প্রত্যাখ্যাত | An append-only thread, with the regulator's own date kept apart from ours<br>**বাংলা:** শুধু-যোগ-হয় এমন একটা সুতো, যেখানে নিয়ন্ত্রকের তারিখ আর আমাদের তারিখ আলাদা রাখা |
| 18<br>**১৮** | Along the way, each state change writes one outbox row per subscribed channel; the worker drains them with backoff<br>**বাংলা:** পথে পথে প্রতিটা অবস্থা-বদল গ্রাহক channel-প্রতি একটা outbox সারি লেখে; worker সেগুলো backoff সহ পাঠায় | Delivery is never on the request path. A webhook that is down slows nobody and loses nothing<br>**বাংলা:** বার্তা পাঠানো কখনো অনুরোধের পথে নেই। কোনো webhook বন্ধ থাকলে কারো কাজ আটকায় না, কিছু হারায়ও না |

**বাংলা:** লক্ষ্য করুন তিনটা জায়গায় "না" বলা হয় — validation-এ, guardrail-এ,
আর maker-checker-এ। প্রতিটা আলাদা ধরনের ভুল আটকায়।

**English:** Three independent refusals, each catching a different class
of error: bad *input*, invented *figures*, unchecked *authority*. None can
cover for another, which is why all three exist.

## 4.4 The business logic - all eleven rules - এগারোটি রুল

**বাংলা:** প্রতিটা রুল একটা করে ফাইল, একটা করে বিশুদ্ধ ফাংশন। থ্রেশহোল্ডের
শুরুর মান `.env`-এ, আর চালু অবস্থায় সেগুলো কনসোল থেকেই বদলানো যায়
([§7.2](#72-rule-administration---রুল-ব্যবস্থাপনা)) — তাই নিয়ম বদলালে কোড
বদলাতে হয় না।

**English:** One rule, one file, one pure function. `.env` carries the
starting value of every threshold; the live value is administrable from the
console (§7.2), so a regulatory change is a configuration change rather
than a release.

| Rule | Name<br>**নাম** | Fires when<br>**কখন ধরা পড়ে** | Severity | Score | Code |
|---|---|---|---|---|---|
| **R001** | CTR (Cash Transaction Report) Threshold Breach<br>**নগদ লেনদেনের সীমা ছাড়ানো** | Any single cash transaction **≥ BDT (Bangladeshi Taka) 1,000,000**<br>**বাংলা:** একটি নগদ লেনদেনই **১০ লাখ টাকা বা তার বেশি** | medium | 25 | [r001_ctr_threshold.py](backend/src/screening/rules/r001_ctr_threshold.py) |
| **R002** | Structuring, also called smurfing<br>**ভাগ করে জমা দেওয়া** | **3 or more** cash transactions inside **[800,000, 1,000,000)** within any **48h** window<br>**বাংলা:** যেকোনো **৪৮ ঘণ্টায় ৩টি বা বেশি** নগদ লেনদেন, প্রতিটি ৮ লাখ থেকে ১০ লাখের মধ্যে — সীমার ঠিক নিচে থেকে বাঁচার চেষ্টা | high | 45 | [r002_structuring.py](backend/src/screening/rules/r002_structuring.py) |
| **R003** | High-risk jurisdiction<br>**উচ্চঝুঁকির দেশ** | The counterparty sits in **AF, IR, KP, MM or SY**<br>**বাংলা:** লেনদেনের অন্য প্রান্তটি উচ্চঝুঁকির তালিকাভুক্ত দেশে | high | 40 | [r003_high_risk_jurisdiction.py](backend/src/screening/rules/r003_high_risk_jurisdiction.py) |
| **R004** | Rapid movement, or pass-through<br>**টাকা ঢুকেই বেরিয়ে যাওয়া** | **85% or more** of a credit of **≥ 500,000** leaves again within **24h**<br>**বাংলা:** ৫ লাখ বা বেশি টাকা ঢোকার **২৪ ঘণ্টার মধ্যেই ৮৫%+ বেরিয়ে যায়** — অ্যাকাউন্টটা আসলে কেবল একটা সেতু | high | 40 | [r004_rapid_movement.py](backend/src/screening/rules/r004_rapid_movement.py) |
| **R005** | Velocity spike<br>**হঠাৎ লেনদেনের ঝড়** | More transactions on one UTC calendar day than **both** limits allow: the absolute floor (**15** by default) **and** the account's own learned limit — the median active-day count over the last 90 days times a multiplier (4× by default). An account with too little history falls back to the floor alone<br>**বাংলা:** এক দিনে এমন সংখ্যক লেনদেন, যা **দুটো সীমাই** পেরোয় — পরম সীমা (ধরা থাক ১৫) আর অ্যাকাউন্টের নিজের শেখা সীমা (৯০ দিনের সক্রিয় দিনের median × ৪) | medium | 25 | [r005_velocity_spike.py](backend/src/screening/rules/r005_velocity_spike.py) |
| **R006** | Round amounts<br>**ছকে বাঁধা গোল অঙ্ক** | **4 or more** transactions of ≥ 100,000 that are exact multiples of **100,000**<br>**বাংলা:** **৪টি বা বেশি** লেনদেন, প্রতিটিই ঠিক লাখের গুণিতক — স্বাভাবিক ব্যবসায় এত নিখুঁত গোল অঙ্ক বিরল | low | 15 | [r006_round_amounts.py](backend/src/screening/rules/r006_round_amounts.py) |
| **R007** | Income mismatch<br>**আয়ের সাথে অমিল** | Turnover is **10 times or more** the declared monthly income multiplied by the months observed<br>**বাংলা:** ঘোষিত মাসিক আয়ের তুলনায় লেনদেনের পরিমাণ **১০ গুণ বা বেশি** | medium | 30 | [r007_income_mismatch.py](backend/src/screening/rules/r007_income_mismatch.py) |
| **R008** | PEP (Politically Exposed Person) Material Activity<br>**প্রভাবশালী ব্যক্তির উল্লেখযোগ্য নগদ লেনদেন** | The account holder is a PEP **and** their cash activity reaches **≥ BDT 1,000,000** inside a sliding **720h** window. PEP status alone never fires it — status is the amplifier, the cash is the trigger<br>**বাংলা:** গ্রাহক প্রভাবশালী ব্যক্তি, **এবং** ৭২০ ঘণ্টার চলমান জানালায় তাঁর নগদ লেনদেন **১০ লাখ টাকা বা বেশি**। শুধু পদ থাকলেই alert ওঠে না — পদ কেবল গুরুত্ব বাড়ায়, ওঠায় টাকার অঙ্ক | high | 35 | [r008_pep_exposure.py](backend/src/screening/rules/r008_pep_exposure.py) |
| **R009** | Sanctions / Watchlist Name Match<br>**নিষেধাজ্ঞা তালিকার নামের সাথে মিল** | A name on the transaction — the account holder or a counterparty — scores **≥ 0.8800** against an entry on a list that is in force at the screening reference time<br>**বাংলা:** লেনদেনের কোনো নাম — গ্রাহক বা অন্য প্রান্ত — চালু কোনো তালিকার কোনো নামের সাথে **০.৮৮০০ বা বেশি** স্কোর তোলে | critical | 60 | [r009_watchlist_match.py](backend/src/screening/rules/r009_watchlist_match.py) |
| **R010** | Funnel account<br>**ফানেল অ্যাকাউন্ট** | **5 or more** distinct payers send **≥ BDT 500,000** in total into one account inside **72h**, and **80% or more** of it leaves again to **at most 2** destinations. Many in, few out — the shape of a collection point<br>**বাংলা:** **৭২ ঘণ্টায় ৫ বা তার বেশি আলাদা প্রেরক** একটি অ্যাকাউন্টে মোট **৫ লাখ টাকার বেশি** পাঠায়, আর তার **৮০%+ বেরিয়ে যায় সর্বোচ্চ ২টি গন্তব্যে**। অনেক দিক থেকে ঢোকে, অল্প দিকে বেরোয় — এটাই সংগ্রহকেন্দ্রের আকৃতি | high | 45 | [r010_funnel_account.py](backend/src/screening/rules/r010_funnel_account.py) |
| **R011** | Circular funds<br>**ঘুরে ফিরে একই জায়গায় টাকা** | Money leaves an account and comes back to it through **2 or 3 hops**, in time order, inside **168h**, with each leg **≥ BDT 100,000** and the returned amount within **10%** of the amount sent<br>**বাংলা:** টাকা অ্যাকাউন্ট থেকে বেরিয়ে **২ বা ৩ ধাপ** ঘুরে **১৬৮ ঘণ্টার মধ্যে** সময়ক্রম মেনে ফিরে আসে, প্রতিটা ধাপ **১ লাখ টাকার বেশি**, আর ফেরত আসা অঙ্ক পাঠানো অঙ্কের **১০%-এর মধ্যে** | critical | 55 | [r011_circular_funds.py](backend/src/screening/rules/r011_circular_funds.py) |

**Risk bands:** `< 25` low (no alert) · `≥ 25` medium · `≥ 50` high ·
`≥ 80` critical · capped at **100**. Narration starts at **high**.

**R008 and R009 read inputs the other seven do not.** R008 needs the KYC
(Know Your Customer) record, and treats a missing one as *unknown* rather
than *not a PEP*. R009 needs a watchlist that is in force at the
screening reference time, and stays silent when none is — an unconsulted
list is an unknown result, never a clean one. Both refusals are deliberate:
a negative finding about data the engine never saw would be a claim it
cannot support. See [§7.3](#73-sanctions-and-watchlist-screening---নিষেধাজ্ঞা-তালিকায়-নাম-মেলানো).

**বাংলা:** R008 আর R009 এমন ইনপুট পড়ে যা বাকি সাতটা পড়ে না। KYC রেকর্ড না
থাকলে R008 বলে **"জানা নেই"**, "PEP নয়" নয়। আর স্ক্রিনিংয়ের সময়ে কোনো তালিকা
চালু না থাকলে R009 চুপ থাকে — যে তালিকা দেখাই হয়নি, তার ফল "পরিষ্কার" নয়,
**"অজানা"**।

**R010 and R011 read a relationship, not a row.** The other nine rules look
at one account's own transactions. These two look at the *graph* of
transfers between accounts, built from counterparty account numbers — never
from names, which are neither unique nor stable. The graph is assembled
from the transfers the run can see, so a relationship outside that window
is **absent rather than ruled out**, and every hit says so in its own
evidence. See [§7.6](#76-counterparty-network-detection---লেনদেনের-জাল-থেকে-ধরা).

**বাংলা:** R010 আর R011 একটা সম্পর্ক পড়ে, একটা সারি নয়। বাকি নয়টা রুল দেখে
একটা অ্যাকাউন্টের নিজের লেনদেন; এই দুটো দেখে অ্যাকাউন্টগুলোর **মধ্যেকার
লেনদেনের জাল** — যেটা বানানো হয় অন্য প্রান্তের **অ্যাকাউন্ট নম্বর** থেকে, কখনোই
নাম থেকে নয় (নাম অনন্যও নয়, স্থিরও নয়)। জালটা বানানো হয় শুধু সেই লেনদেনগুলো
দিয়ে যেগুলো এই রানে দেখা গেছে — তাই জানালার বাইরের কোনো সম্পর্ক **"নেই" নয়,
"দেখা হয়নি"**, আর প্রতিটা hit নিজের প্রমাণেই সে কথা লিখে রাখে।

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

## 4.5 The database - ডেটাবেস - ERD

**বাংলা:** ২৮টা ডোমেইন টেবিল (+ Alembic-এর নিজের `alembic_version`)।
`transactions` মাসভিত্তিক RANGE-partitioned, `audit_log` শুধু-যোগ-হয় ও
hash-শিকলে বাঁধা। একটা বিশাল ছবিতে ২৮টা টেবিল দেখালে কেউ পড়তে পারে না — তাই
নিচে **পাঁচটা দলে ভাগ করে** দেখানো হয়েছে। প্রতিটা দল একটা করে প্রশ্নের উত্তর
দেয়।

**English:** Twenty-eight domain tables plus Alembic's own `alembic_version`.
Two carry the design: `transactions` is RANGE-partitioned by month, and
`audit_log` is append-only and hash-chained — with `audit_checkpoints` holding
the signatures that make a rewrite of that chain detectable from outside the
database.

A single diagram with twenty-eight tables is a diagram nobody reads. The
schema is shown below in **five clusters**, each answering one question.
Column counts are from the live database, not from memory.

| Cluster<br>**দল** | Tables<br>**টেবিল** | The question it answers<br>**যে প্রশ্নের উত্তর দেয়** |
|---|---|---|
| **1. Detection**<br>**শনাক্তকরণ** | `customers` (15), `transactions` (16, partitioned), `screening_runs` (17), `alerts` (17), `rule_hits` (11), `narratives` (15), `alert_dispositions` (9) | *What was flagged, on what evidence, and who decided what?*<br>**বাংলা:** কী ধরা পড়ল, কোন প্রমাণে, আর কে কী সিদ্ধান্ত নিল? |
| **2. Reporting**<br>**নথি জমা** | `filings` (20), `filing_templates` (10), `filing_template_versions` (14), `filing_exports` (10), `filing_acknowledgements` (8) | *What went to the regulator, in what shape, and what came back?*<br>**বাংলা:** নিয়ন্ত্রকের কাছে কী গেল, কোন ছাঁচে, আর উত্তরে কী এল? |
| **3. Governance**<br>**শাসন ও নিরীক্ষা** | `users` (13), `rule_definitions` (16), `rule_definition_versions` (11), `rule_change_requests` (15), `tuning_recommendations` (16), `audit_log` (14), `audit_checkpoints` (10) | *Who is allowed to change the thresholds, and what did they change?*<br>**বাংলা:** সীমা বদলানোর অধিকার কার, আর কে কী বদলাল? |
| **4. Reference data**<br>**তালিকা ও নাম মেলানো** | `watchlists` (10), `watchlist_versions` (18), `watchlist_entries` (12), `watchlist_exemptions` (13) | *Which list was in force on the day the screening ran?*<br>**বাংলা:** যেদিন স্ক্রিনিং চলেছিল, সেদিন কোন তালিকাটা কার্যকর ছিল? |
| **5. Casework and delivery**<br>**কেস ফাইল ও বার্তা** | `case_notes` (10), `case_attachments` (14), `case_attachment_blobs` (2), `notification_channels` (13), `notification_deliveries` (14) | *What else does the case file hold, and who was told?*<br>**বাংলা:** কেস ফাইলে আর কী আছে, আর কাকে জানানো হলো? |

### Cluster 1 - Detection - শনাক্তকরণ

**বাংলা:** মূল পথ। একটা লেনদেন আসে, একটা রান সেটাকে পরীক্ষা করে, alert তৈরি হয়,
alert-এর সাথে প্রমাণ (`rule_hits`) আর খসড়া (`narratives`) ঝোলে, আর মানুষ
সিদ্ধান্ত লেখে (`alert_dispositions`)।

```mermaid
erDiagram
    CUSTOMERS      ||--o{ TRANSACTIONS       : "has"
    SCREENING_RUNS ||--o{ ALERTS             : "produced"
    ALERTS         ||--o{ RULE_HITS          : "evidence for"
    ALERTS         ||--o{ NARRATIVES         : "drafts of"
    ALERTS         ||--o{ ALERT_DISPOSITIONS : "decisions on"
    USERS          ||--o{ ALERT_DISPOSITIONS : "decides"
    USERS          ||--o{ SCREENING_RUNS     : "triggered"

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
        date occurred_on "derived, trigger-maintained - indexed with account_no"
        numeric amount "NUMERIC(20,2)"
        string txn_type
        string counterparty_country
    }
    SCREENING_RUNS {
        string run_id PK
        timestamptz as_of "the window end, an argument"
        string settings_fingerprint "which thresholds were in force"
        string rule_set_fingerprint "which rule versions were in force"
        string watchlist_version_id "which list was in force"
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
```

**English — the one thing to notice:** `screening_runs` stores three
fingerprints. Without them an alert from last March cannot be explained,
because the thresholds, the rule versions and the watchlist have all moved
since. With them, the run says exactly which world it was judged in.

**বাংলা — এখানে লক্ষ্য করার মতো একটা জিনিস:** `screening_runs` টেবিলে তিনটা
fingerprint রাখা আছে। ওগুলো না থাকলে গত মার্চের একটা alert ব্যাখ্যা করা যেত না —
কারণ তারপর সীমা বদলেছে, রুলের সংস্করণ বদলেছে, তালিকাও বদলেছে। ওগুলো থাকায় রান
নিজেই বলে দেয়, কোন অবস্থার ভিত্তিতে বিচারটা হয়েছিল।

### Cluster 2 - Reporting - নথি জমা

**বাংলা:** খসড়া থেকে নিয়ন্ত্রক পর্যন্ত। `filings` হলো নথি নিজে,
`filing_template_versions` হলো কোন ছাঁচে সেটা ছাপা হয়েছিল, `filing_exports`
হলো আসল ফাইলটা, আর `filing_acknowledgements` হলো উত্তরে কী এসেছিল।

```mermaid
erDiagram
    ALERTS                 ||--o{ FILINGS                 : "reported as"
    NARRATIVES             ||--o| FILINGS                 : "text of"
    USERS                  ||--o{ FILINGS                 : "drafts / approves"
    FILINGS                ||--o{ FILING_EXPORTS          : "rendered as"
    FILINGS                ||--o{ FILING_ACKNOWLEDGEMENTS : "answered by"
    FILING_TEMPLATES       ||--o{ FILING_TEMPLATE_VERSIONS : "versioned as"
    FILING_TEMPLATE_VERSIONS ||--o{ FILING_EXPORTS        : "shape of"

    FILINGS {
        string filing_ref PK
        string alert_id FK
        string narrative_id FK
        string filing_type "CTR | STR"
        string status
        string drafted_by FK
        string approved_by FK "CHECK <> drafted_by"
        timestamptz submitted_at "CHECK requires approval"
        string ack_state "awaiting | acknowledged | queried | rejected"
        timestamptz ack_due_at "written at submission, never derived"
        timestamptz acknowledged_at
    }
    FILING_TEMPLATE_VERSIONS {
        string id PK
        int version_no
        string format "xml | csv | pdf"
        text body "the editable template"
        string published_by FK
    }
    FILING_EXPORTS {
        string id PK
        string filing_ref FK
        string template_version_id FK "RESTRICT - the shape must stay provable"
        string content_hash
        int byte_size
    }
    FILING_ACKNOWLEDGEMENTS {
        string id PK
        string filing_ref FK "RESTRICT"
        string state
        timestamptz received_at "the regulator's date"
        timestamptz recorded_at "ours"
        string reference "CHECK not blank when acknowledged"
        text detail "CHECK >= 10 chars when queried"
    }
```

**English — why `filing_exports → filing_template_versions` is RESTRICT:**
an export is a claim about what was sent. If the template version behind it
could be deleted, the claim becomes unverifiable. The database refuses the
delete instead of letting history rot.

**বাংলা — কেন ওই সম্পর্কটা RESTRICT:** একটা export আসলে একটা দাবি — "এই
জিনিসটাই পাঠানো হয়েছিল"। যে ছাঁচে ছাপা হয়েছিল সেটা মুছে ফেলা গেলে দাবিটা আর
যাচাই করা যায় না। তাই ডেটাবেস মোছাটাই আটকে দেয়।

### Cluster 3 - Governance and audit - শাসন ও নিরীক্ষা

**বাংলা:** কে কী বদলাতে পারে, আর বদলের হিসাব কোথায় থাকে। রুলের প্রতিটা
সংস্করণ আলাদা সারি; বদলের অনুরোধ আলাদা টেবিল; আর tuning সুপারিশ শুধু **সুপারিশ**
— সেটা নিজে থেকে কিছু বদলায় না, একটা change request হয়ে মানুষের অনুমোদনে যায়।

```mermaid
erDiagram
    USERS                 ||--o{ RULE_DEFINITIONS         : "owns"
    RULE_DEFINITIONS      ||--o{ RULE_DEFINITION_VERSIONS : "versioned as"
    USERS                 ||--o{ RULE_CHANGE_REQUESTS     : "raises / approves"
    RULE_CHANGE_REQUESTS  ||--o| TUNING_RECOMMENDATIONS   : "acted on by"
    USERS                 ||--o{ AUDIT_LOG                : "acts in"
    AUDIT_LOG             ||--o| AUDIT_CHECKPOINTS         : "head signed by"

    RULE_DEFINITIONS {
        string rule_id PK "R001 - R011"
        bool enabled
        int base_score
        jsonb parameters "the thresholds"
        int current_version
    }
    RULE_DEFINITION_VERSIONS {
        string id PK
        string rule_id FK
        int version_no
        jsonb parameters "frozen - what the engine read that day"
        string published_by FK
    }
    RULE_CHANGE_REQUESTS {
        string id PK
        string rule_id
        jsonb proposed_parameters
        string status "pending | approved | rejected"
        string requested_by FK
        string decided_by FK "CHECK <> requested_by"
    }
    TUNING_RECOMMENDATIONS {
        string id PK
        string rule_id
        jsonb current_parameters
        jsonb recommended_parameters
        string change_request_id FK "SET NULL - advice outlives the request"
        text reasoning
    }
    AUDIT_LOG {
        bigint sequence PK
        string row_hash "sha256(content || prev_hash)"
        string prev_hash
        string action "62 distinct actions"
    }
    AUDIT_CHECKPOINTS {
        string id PK
        bigint head_sequence "deliberately NOT a foreign key"
        string chain_head_hash "the head this signature covers"
        string signature "Ed25519, base64"
        string public_key_fingerprint "sha256 of the raw key, 16 hex"
    }
```

**English — why `tuning_recommendations → rule_change_requests` is SET NULL:**
the recommendation is a measurement of analyst behaviour. It stays true even
if the request raised from it is withdrawn, so deleting the request nulls the
link rather than deleting the evidence.

**বাংলা — কেন ওখানে SET NULL:** সুপারিশটা আসলে বিশ্লেষকদের আচরণের একটা পরিমাপ।
সেই পরিমাপ সত্যি থাকে, এমনকি তার ভিত্তিতে তোলা অনুরোধ বাতিল হলেও। তাই অনুরোধ
মুছলে শুধু যোগসূত্রটা খালি হয়, প্রমাণটা মোছে না।

### Cluster 4 - Watchlists - তালিকা ও নাম মেলানো

**বাংলা:** একটা তালিকা, তার সংস্করণ, সংস্করণের ভেতরের নাম, আর "এই নামটা আসলে
আমাদের লোক নয়" — এই চারটা। স্ক্রিনিং রান একটা **সংস্করণ** ধরে চলে, তালিকা ধরে
নয়। তাই পরে তালিকা বদলালেও পুরনো রানের ব্যাখ্যা বদলায় না।

```mermaid
erDiagram
    WATCHLISTS           ||--o{ WATCHLIST_VERSIONS  : "versioned as"
    WATCHLIST_VERSIONS   ||--o{ WATCHLIST_ENTRIES   : "contains"
    USERS                ||--o{ WATCHLIST_VERSIONS  : "uploads / activates"
    USERS                ||--o{ WATCHLIST_EXEMPTIONS : "grants"

    WATCHLISTS {
        string id PK
        string code UK "the list, e.g. DEMO-SANCTIONS"
        string source_kind "csv | xml"
        bool enabled
    }
    WATCHLIST_VERSIONS {
        string id PK
        int version_no
        string status "draft | active | retired"
        string content_hash "same file twice = same hash"
        int entry_count
        string uploaded_by FK
        string activated_by FK "CHECK <> uploaded_by"
    }
    WATCHLIST_ENTRIES {
        string id PK
        string version_id FK "CASCADE - an entry has no life of its own"
        string normalised_name "what matching actually compares"
        string entity_type
        string country
    }
    WATCHLIST_EXEMPTIONS {
        string id PK
        string account_no
        string normalised_name
        text justification
        timestamptz expires_at
    }
```

**English — why `watchlist_entries` CASCADEs but almost nothing else does:**
an entry is not a fact about the world, it is a line inside one uploaded
file. Delete the version and the line means nothing. Compare with a filing,
which remains a fact long after the alert behind it is closed.

**বাংলা — কেন এখানে CASCADE চলে, অথচ অন্য প্রায় কোথাও নয়:** একটা entry
পৃথিবী সম্পর্কে কোনো সত্য নয় — সেটা একটা আপলোড করা ফাইলের ভেতরের একটা লাইন
মাত্র। সংস্করণটা মুছে গেলে লাইনটার আর কোনো মানে থাকে না। অন্যদিকে একটা filing
সত্য হয়েই থাকে, পেছনের alert বন্ধ হয়ে যাওয়ার অনেক পরেও।

### Cluster 5 - Casework and delivery - কেস ফাইল ও বার্তা

**বাংলা:** alert-এর আশেপাশের কাগজপত্র আর বার্তা পাঠানোর খাতা। সংযুক্তির
**মেটাডেটা** আর আসল **বাইট** আলাদা টেবিলে — কারণ তালিকা দেখানোর সময় ফাইলের
ভেতরটা টানার দরকার নেই।

```mermaid
erDiagram
    ALERTS                ||--o{ CASE_NOTES             : "annotated by"
    ALERTS                ||--o{ CASE_ATTACHMENTS       : "documented by"
    CASE_ATTACHMENTS      ||--|| CASE_ATTACHMENT_BLOBS  : "bytes in"
    USERS                 ||--o{ CASE_NOTES             : "writes"
    NOTIFICATION_CHANNELS ||--o{ NOTIFICATION_DELIVERIES : "sends through"
    USERS                 ||--o{ NOTIFICATION_CHANNELS  : "configures"

    CASE_NOTES {
        string id PK
        string alert_id FK "CASCADE"
        text body
        string author_id FK "RESTRICT - a note always names its author"
        string edited_by FK
    }
    CASE_ATTACHMENTS {
        string id PK
        string alert_id FK "CASCADE"
        string filename
        string content_type "allow-list, not a free string"
        int byte_size
        string sha256
    }
    CASE_ATTACHMENT_BLOBS {
        string attachment_id PK "also the FK - CASCADE"
        bytea content "the file itself"
    }
    NOTIFICATION_CHANNELS {
        string id PK
        string kind "webhook | smtp"
        text events "which events it subscribes to"
        text secret_encrypted "Fernet, never returned by the API"
        bool enabled
    }
    NOTIFICATION_DELIVERIES {
        string id PK
        string channel_id FK "RESTRICT"
        string event
        string status "pending | delivered | failed"
        int attempt_count
        timestamptz next_attempt_at "the outbox the worker drains"
    }
```

**English — why the bytes live in their own table:** the attachment list is
read constantly and the bytes are read rarely. Splitting them means a listing
query never touches a megabyte it does not need, and the `bytea` column can
be dropped or moved to object storage later without rewriting the metadata.

**বাংলা — কেন বাইটগুলো আলাদা টেবিলে:** সংযুক্তির তালিকা বারবার পড়া হয়, কিন্তু
ভেতরের ফাইলটা খুব কম। আলাদা রাখলে তালিকার query কখনো অপ্রয়োজনীয় মেগাবাইট ছোঁয় না,
আর ভবিষ্যতে `bytea` কলামটা object storage-এ সরালেও মেটাডেটার কোড বদলাতে হয় না।

### What happens on delete, and why - মোছার নিয়ম ও তার কারণ

**বাংলা:** ৪৩টা foreign key আছে, আর তাদের `ON DELETE` নিয়ম এলোমেলো নয় — একটাই
নীতি মেনে বসানো। নীতিটা হলো: **যে সারি কেবল তার মালিকের অংশ, সেটা মালিকের সাথে
মোছে। যে সারি নিজেই একটা সত্য, সেটা মোছা আটকায়।**

**English:** There are 43 foreign keys and their delete rules follow one
principle, not convenience: *a row that is only part of its parent dies with
the parent; a row that is itself a fact refuses to die.*

| Rule<br>**নিয়ম** | Applied to<br>**কোথায়** | Reasoning<br>**কারণ** |
|---|---|---|
| **CASCADE** (10 keys) | Everything hanging off an alert — `rule_hits`, `narratives`, `alert_dispositions`, `case_notes`, `case_attachments`, `filing_exports`; plus `watchlist_entries → watchlist_versions`, `filing_template_versions → filing_templates`, `case_attachment_blobs → case_attachments` | These rows have no meaning without their parent. A rule hit is not evidence of anything once the alert is gone<br>**বাংলা:** মালিক ছাড়া এদের কোনো মানে নেই। alert না থাকলে একটা rule hit কোনো কিছুরই প্রমাণ নয় |
| **RESTRICT** (23 keys) | **Every reference to `users`** that records authorship or approval, plus `filing_acknowledgements → filings`, `filing_exports → filing_template_versions`, `notification_deliveries → notification_channels` | A decision always names a person. Deleting the user would leave "approved by nobody", which is worse than refusing the delete. Users are **deactivated**, never deleted<br>**বাংলা:** সিদ্ধান্তে সবসময় একজন মানুষের নাম থাকে। সেই ব্যবহারকারী মুছে ফেললে "কেউ-একজন অনুমোদন করেছে" লেখা থেকে যেত — মোছা আটকানোই ভালো। তাই ব্যবহারকারী **নিষ্ক্রিয়** করা হয়, মোছা হয় না |
| **SET NULL** (10 keys) | `alerts → screening_runs`, `alerts → users`, `audit_log → users`, `screening_runs → users`, `filings → narratives`, `tuning_recommendations → rule_change_requests`, `filing_exports → users`, `filing_template_versions → users` | The row survives the link. An alert is still an alert if the run record is pruned; an audit entry is still an entry if the actor record is gone — the action text keeps the name<br>**বাংলা:** যোগসূত্র গেলেও সারিটা টিকে থাকে। রানের রেকর্ড ছাঁটলেও alert alert-ই থাকে; actor মুছলেও অডিট সারি থাকে — কাজের বিবরণে নামটা লেখাই থাকে |

**বাংলা — ইন্টারভিউতে কাজে লাগবে:** কেউ যদি জিজ্ঞেস করে "ডেটা মডেল কেন এভাবে",
উপরের তিন লাইনই উত্তর। নিয়মগুলো সুবিধামতো বসানো হয়নি, একটা নীতি থেকে এসেছে।

### Three database decisions worth defending - তিনটি ডেটাবেস সিদ্ধান্ত

**বাংলা:** ডেটাবেস ডিজাইনের তিনটা সিদ্ধান্ত, যেগুলো ইন্টারভিউতে ব্যাখ্যা করতে
পারলে আলাদা করে নজরে পড়বে। প্রতিটার পেছনে কারণ আছে — শখ নয়।

| Decision / সিদ্ধান্ত | Why / কেন | Where / কোথায় |
|---|---|---|
| **`transactions` RANGE-partitioned monthly**, bounds pinned to UTC midnight<br>**`transactions` টেবিল মাসে-মাসে ভাগ করা, সীমানা UTC মধ্যরাতে বাঁধা** | A monitoring query is always "this account, this window". Partition pruning turns a full scan into one or two partitions. Bounds at UTC midnight so a DST shift cannot move a row between months<br>**বাংলা:** AML-এর প্রশ্ন সবসময় "এই অ্যাকাউন্ট, এই সময়সীমা" — তাই মাসভিত্তিক ভাগ করলে পুরো টেবিল না খুঁজে এক-দুইটা ভাগ দেখলেই চলে। সীমানা UTC মধ্যরাতে বাঁধা, যাতে ঘড়ি এগোনো-পেছানোয় কোনো সারি ভুল মাসে চলে না যায় | [0001_initial_schema.py](backend/alembic/versions/0001_initial_schema.py) |
| **`audit_log` append-only + hash-chained**, `BEFORE UPDATE/DELETE` row triggers, a `BEFORE TRUNCATE` statement trigger + `REVOKE`<br>**`audit_log` শুধু যোগ হয়, hash-শিকলে বাঁধা** | `row_hash(n) = sha256(content(n) ‖ row_hash(n-1))`. Editing row 40 invalidates 41…n, so tampering is *located*, not just detected. Honest limit: tamper-**evident**, not tamper-proof — a superuser could recompute the tail. Anchoring the head externally is in the roadmap<br>**বাংলা:** প্রতিটা সারির hash-এ আগের সারির hash মেশানো। তাই ৪০ নম্বর সারি কেউ বদলালে ৪১ থেকে শেষ পর্যন্ত সব hash ভেঙে যায় — কারচুপি শুধু **ধরা পড়ে না, কোথায় হয়েছে সেটাও বলে দেয়**। সৎ স্বীকারোক্তি: এটা কারচুপি **প্রমাণযোগ্য** করে, **অসম্ভব** করে না — superuser চাইলে পুরো শিকলটা আবার হিসাব করে নিতে পারে | [models.py](backend/src/audit/models.py) |
| **Maker-checker as `CHECK` constraints on `filings`**, not service code<br>**অনুমোদনের নিয়ম ডেটাবেসে, সার্ভিস কোডে নয়** | Three constraints, not one: `approved_by <> drafted_by` (nobody approves their own filing), `(approved_by IS NULL) = (approved_at IS NULL)` (no half-approved row), and `submitted_at IS NULL OR approved_by IS NOT NULL` (nothing reaches the regulator unapproved). Service code can be bypassed by a script, a migration, or next year's refactor. A constraint cannot<br>**বাংলা:** একটা নয়, **তিনটা** নিয়ম — (১) নিজের খসড়া নিজে অনুমোদন করা যাবে না, (২) অর্ধেক-অনুমোদিত সারি থাকতে পারবে না, (৩) অনুমোদন ছাড়া কিছু নিয়ন্ত্রকের কাছে যাবে না। সার্ভিস কোড স্ক্রিপ্ট, migration বা আগামী বছরের রিফ্যাক্টরে বাইপাস হয়ে যায় — constraint হয় না | [filing_models.py](backend/src/alerts/filing_models.py) |

**বাংলা:** শেষেরটা মনে রাখার মতো — নিয়ম সার্ভিস লেয়ারে লিখলে কেউ স্ক্রিপ্ট দিয়ে
বাইপাস করতে পারে, কিন্তু ডেটাবেস constraint কেউ পারে না।

## 4.6 Where every piece of code lives - কোন কোড কোথায়

**বাংলা:** একটা জিনিস খুঁজছেন? এই টেবিলটাই যথেষ্ট।

**English:** The navigation map. Find anything in one hop.

| You want… | Go to |
|---|---|
| **Every threshold, every setting** (~100 vars)<br>**প্রতিটা থ্রেশহোল্ড ও সেটিং** | [backend/.env.example](backend/.env.example) → [config.py](backend/src/config.py) |
| **The decision logic**<br>**সিদ্ধান্তের যুক্তি — প্রতি rule-এ একটা ফাইল** | [screening/rules/](backend/src/screening/rules/) — one file per rule |
| **Scoring & risk bands**<br>**স্কোর ও ঝুঁকির স্তর** | [scoring.py](backend/src/screening/scoring.py) |
| **Who paid whom — the transfer graph**<br>**কে কাকে পাঠিয়েছে — লেনদেনের জাল** | [network/graph.py](backend/src/network/graph.py) |
| **Determinism (hashes, ids)**<br>**hash ও id — পুনরাবৃত্তিযোগ্যতা** | [hashing.py](backend/src/common/hashing.py) |
| **Money handling**<br>**টাকার হিসাব** | [money.py](backend/src/common/money.py) · TS: [money.ts](frontend/src/shared/utils/money.ts) |
| **The pipeline that wires it together**<br>**পুরোটা জোড়া লাগানোর pipeline** | [screening/service.py](backend/src/screening/service.py) |
| **LLM prompt**<br>**LLM-কে দেওয়া নির্দেশ** | [prompts/narrative.py](backend/src/llm/prompts/narrative.py) |
| **Provider adapters** (ollama/gemini/openai/anthropic)<br>**কোন প্রোভাইডার — অদলবদলযোগ্য** | [providers.py](backend/src/llm/providers.py) |
| **CPU/GPU selection**<br>**CPU না GPU বাছাই** | [config.py](backend/src/config.py) → §8.7 · verify with `make llm-info` |
| **The guardrail that catches invented figures**<br>**বানানো অঙ্ক ধরার guardrail** | [guardrails/service.py](backend/src/guardrails/service.py) |
| **Audit chain + tamper check**<br>**অডিট চেইন ও কারচুপি যাচাই** | [audit/service.py](backend/src/audit/service.py) · `make verify-audit` |
| **Signing the chain head, and verifying a signature**<br>**শিকলের মাথায় সই ও তার যাচাই** | [audit/checkpoints.py](backend/src/audit/checkpoints.py) · [checkpoint_service.py](backend/src/audit/checkpoint_service.py) · `make audit-checkpoint-key` · §7.11 |
| **The account's own velocity baseline**<br>**অ্যাকাউন্টের নিজের স্বাভাবিক গতি** | [screening/baseline.py](backend/src/screening/baseline.py) |
| **Partition calendar and its runway**<br>**পার্টিশনের পঞ্জিকা ও কত মাস বাকি** | [screening/partitions.py](backend/src/screening/partitions.py) |
| **Who may do what — roles & tokens**<br>**কার কী অধিকার — ভূমিকা ও টোকেন** | [auth/dependencies.py](backend/src/auth/dependencies.py) · [auth/security.py](backend/src/auth/security.py) · §6 |
| **Editing a rule's thresholds, with approval**<br>**রুলের সীমা বদলানো, অনুমোদনসহ** | [rule_service.py](backend/src/screening/rule_service.py) · [rule_admin_router.py](backend/src/screening/rule_admin_router.py) · §7.2 |
| **Watchlists — upload, version, match**<br>**তালিকা — আপলোড, সংস্করণ, নাম মেলানো** | [watchlist/service.py](backend/src/watchlist/service.py) · [matching.py](backend/src/watchlist/matching.py) · [parsers.py](backend/src/watchlist/parsers.py) · §7.3 |
| **Filing templates and the XML/CSV/PDF writers**<br>**নথির ছাঁচ ও ফাইল তৈরির কোড** | [filing/template.py](backend/src/filing/template.py) · [renderers.py](backend/src/filing/renderers.py) · §7.4 |
| **What the regulator answered**<br>**নিয়ন্ত্রক কী উত্তর দিল** | [filing/acknowledgement.py](backend/src/filing/acknowledgement.py) · §7.10 |
| **Metrics, dashboards, alert rules**<br>**মেট্রিক, ড্যাশবোর্ড, alert নিয়ম** | [observability/metrics.py](backend/src/observability/metrics.py) · [infra/grafana/dashboards/](infra/grafana/dashboards/) · [infra/prometheus/alerts.yml](infra/prometheus/alerts.yml) · §7.5 |
| **Threshold recommendations from dispositions**<br>**বিশ্লেষকের সিদ্ধান্ত থেকে সীমার সুপারিশ** | [tuning/recommender.py](backend/src/tuning/recommender.py) · §7.7 |
| **Webhook / email delivery and the outbox**<br>**webhook ও ইমেইল পাঠানো, outbox** | [notifications/emitter.py](backend/src/notifications/emitter.py) · [dispatcher.py](backend/src/notifications/dispatcher.py) · §7.8 |
| **Case notes and attachments**<br>**কেস নোট ও সংযুক্তি** | [casework/service.py](backend/src/casework/service.py) · [upload.py](backend/src/casework/upload.py) · §7.9 |
| **Everything that runs on a schedule**<br>**যা নির্দিষ্ট সময়ে নিজে চলে** | [background_worker.py](backend/src/execution/background_worker.py) |
| **HTTP surface**<br>**HTTP এন্ডপয়েন্ট** | [api/v1/router.py](backend/src/api/v1/router.py) — 103 operations across 88 paths |
| **Schema & migrations**<br>**ডেটাবেস স্কিমা ও migration** | [backend/alembic/versions/](backend/alembic/versions/) |
| **The UI**<br>**ইউজার ইন্টারফেস** | [frontend/src/features/](frontend/src/features/) |
| **Tests**<br>**টেস্ট** | [backend/tests/](backend/tests/) — 1,121 backend + 201 frontend |
| **Honest self-assessment, 52 defects**<br>**সৎ আত্মসমালোচনা** | [§9 of this guide](#9-honest-assessment---gaps-defects-and-what-comes-next---সৎ-মূল্যায়ন) |

## 4.7 How it scales - স্কেল কীভাবে করা হলো

**বাংলা:** সবচেয়ে বড় খরচ ছিল LLM কল। সেটা ৯৯.৬৮% কমানো হয়েছে — মডেল দ্রুত করে
নয়, **মডেলকে কম ডেকে**।

**English:** The interesting scaling work was not making anything faster.
It was removing work that never needed doing.

| Lever<br>**কৌশল** | Effect<br>**ফল** | How<br>**কীভাবে** |
|---|---|---|
| **Narrate only at HIGH and above**<br>**শুধু HIGH থেকে খসড়া** | **99.68% fewer LLM calls**<br>**বাংলা:** LLM কল ৯৯.৬৮% কম | A low or medium alert gets a template. The expensive path runs only where a human will actually read prose<br>**বাংলা:** low বা medium alert-এ template বসে। দামি পথটা কেবল সেখানেই চলে যেখানে মানুষ সত্যিই গদ্যটা পড়বে |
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
| Rule throughput<br>**rule engine-এর গতি** | 146,594–171,087 txn/sec | In-process, Apple M4 Pro, with name screening and graph detection in the path. The low end is the 42,094-transaction sweep, the high end a 1,701-transaction one<br>**বাংলা:** একই প্রসেসে, Apple M4 Pro-তে — নাম মেলানো আর নেটওয়ার্ক যাচাইসহ। নিচের সংখ্যাটা ৪২,০৯৪ লেনদেনের sweep থেকে, উপরেরটা ১,৭০১ লেনদেনের ছোট sweep থেকে |
| Recall<br>**কতটা ধরতে পেরেছে** | **1.000** | 510 planted typologies, 0 missed. On synthetic data<br>**বাংলা:** ৫১০টা পরিকল্পিত সন্দেহজনক ধরনের একটাও বাদ যায়নি। তবে এটা **কৃত্রিম ডেটা** |
| Precision<br>**কতটা নির্ভুলভাবে ধরেছে** | **0.9623** (20 false positives of 530 alerts) | Deliberately lowered from 1.000 — see below<br>**বাংলা:** ৫৩০টার মধ্যে ২০টা মিথ্যা সংকেত। ১.০০০ থেকে **ইচ্ছা করে নামানো** — কারণ নিচে |
| LLM call reduction<br>**LLM কল কতটা কমেছে** | **99.68%** | Versus narrating every alert<br>**বাংলা:** প্রতিটা alert-এ মডেল ডাকলে যা হতো, তার তুলনায় |
| Narrative latency<br>**একটা খসড়া লিখতে সময়** | ~19 s p50 | `llama3.1:8b` on the Metal GPU. A p50 is the middle value, not the worst — see [§8.3](#83-results---ফলাফল) for the p95 tail of every model<br>**বাংলা:** `llama3.1:8b`, Metal GPU-তে। অর্ধেক ক্ষেত্রে ১৯ সেকেন্ডের কমে — তবে p50 মাঝের মান, সবচেয়ে খারাপ নয় |

**Why precision was deliberately lowered from 1.000 to 0.9623:** the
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

## 4.8 What a novice should take away - নতুনদের জন্য সারকথা

**বাংলা:** পাঁচটা কথা মনে রাখলেই যথেষ্ট।

| # | The lesson | Why it matters here |
|---|---|---|
| 1 | **Put the AI where it cannot do harm**<br>**AI-কে এমন জায়গায় বসান যেখানে সে ক্ষতি করতে পারে না** | The model writes prose; rules decide. Every regulator question has an answer.<br>**বাংলা:** মডেল গদ্য লেখে, সিদ্ধান্ত নেয় rule। তাই নিয়ন্ত্রকের যেকোনো প্রশ্নের উত্তর দেওয়া যায় |
| 2 | **Determinism is a feature you design for**<br>**একই ফলাফল বারবার — এটা ডিজাইন করে আনতে হয়** | No wall clock, no `uuid4`, canonical JSON. Replay becomes a proof.<br>**বাংলা:** ঘড়ির সময় নয়, `uuid4` নয়, canonical JSON। ফলে পুনরায় চালানোটাই একটা প্রমাণ হয়ে দাঁড়ায় |
| 3 | **Money is never a float**<br>**টাকা কখনো float নয়** | Rejected at every boundary, not cast.<br>**বাংলা:** প্রতিটা সীমানায় float **বাতিল** করা হয় — চুপচাপ রূপান্তর করা হয় না। রূপান্তর করলে ভুলটা লুকিয়ে যেত |
| 4 | **Put invariants in the database**<br>**অপরিবর্তনীয় নিয়ম ডেটাবেসে রাখুন** | A `CHECK` constraint outlives the service code that was supposed to enforce it.<br>**বাংলা:** `CHECK` constraint সার্ভিস কোডের চেয়ে বেশি দিন টেকে। কোড রিফ্যাক্টর হয়, constraint থেকে যায় |
| 5 | **Measure, then report honestly**<br>**মেপে দেখুন, তারপর সৎভাবে বলুন** | 52 defects, a 56% average guardrail pass rate, a model that failed 10 out of 10, and ten of thirteen models missing the word band are all published. A benchmark you cannot fail is marketing.<br>**বাংলা:** ৫২টা ত্রুটি, guardrail-এ গড়ে ৫৬%, একটা মডেলের ১০-এ ১০ ব্যর্থতা, আর ১৩টার মধ্যে ১০টা মডেলের শব্দসীমা মিস — সব প্রকাশ করা হয়েছে। যে বেঞ্চমার্কে ফেল করা অসম্ভব, সেটা বেঞ্চমার্ক নয়, বিজ্ঞাপন |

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

## 4.9 Run it yourself in four commands - চালিয়ে দেখুন

```bash
make env          # create .env files from the examples
make secret       # generate JWT_SECRET_KEY, paste into backend/.env
make up           # postgres + redis + api + worker + web, migrated
make llm-info     # confirm whether the model is on CPU or GPU
```

Then: <http://localhost:5173> · API docs at <http://localhost:8000/docs>

**বাংলা:** LLM ন্যারেটিভ চাইলে হোস্টে `ollama serve` চালান এবং রুট `.env`-এ
`COMPOSE_OLLAMA_HOST=http://host.docker.internal:11434` সেট করুন — Mac-এ
GPU পাওয়ার এটাই একমাত্র উপায় (§8.7)।

**English:** Without a model server the API runs rules-only and narratives
fall back to templates — a supported mode, not a failure. To get real
drafts on a Mac *with the GPU*, run `ollama serve` on the host and set
`COMPOSE_OLLAMA_HOST=http://host.docker.internal:11434` in the root
`.env`, because a container on macOS cannot reach Metal.

| Verify | Command | Proves |
|---|---|---|
| Tests<br>**টেস্ট** | `make test` | 1,121 backend + 201 frontend<br>**বাংলা:** সব টেস্ট পাশ করছে কি না |
| Audit integrity<br>**অডিট অখণ্ডতা** | `make verify-audit` | Hash chain INTACT, tampering located<br>**বাংলা:** hash চেইন অটুট কি না, আর কেউ ঘাঁটলে ঠিক কোন সারিতে — সেটা দেখায় |
| Determinism<br>**পুনরাবৃত্তিযোগ্যতা** | `POST /api/v1/screening/verify/{alert_id}` | Stored verdict reproduces exactly<br>**বাংলা:** সংরক্ষিত সিদ্ধান্ত হুবহু আবার তৈরি হয় কি না |
| Accelerator<br>**CPU না GPU** | `make llm-info` | Requested *vs* actually used<br>**বাংলা:** আপনি যা চেয়েছেন আর সার্ভার আসলে যা ব্যবহার করছে — দুটো মিলছে কি না |
| Model quality<br>**মডেলের মান** | `make bench-models` | Per-model guardrail / JSON / Bengali rates<br>**বাংলা:** প্রতি মডেলের guardrail / JSON / বাংলার হার |

## 4.10 What else could be built - আর কী কী ফিচার যোগ করা যেত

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
| **1** ✅ **built** | **PEP (Politically Exposed Person) rule (R008)**<br>**রাজনৈতিকভাবে প্রভাবশালী ব্যক্তির rule** | **Built — [§4.4](#44-the-business-logic---all-eleven-rules---এগারোটি-রুল).** `customers.is_pep` is already stored, already populated, and there is even a composite index **`ix_customers_risk_pep`** built for it — but **no rule reads it**. An index exists for a query nobody runs. A PEP moving large sums is a textbook BFIU (Bangladesh Financial Intelligence Unit) indicator. The data, the index and the schema are done; only ~60 lines of rule are missing<br>**বাংলা:** কলামটা আছে, ডেটাও ভরা আছে, এমনকি ওর জন্য একটা composite index পর্যন্ত বানানো — **কিন্তু কোনো rule ওটা পড়েই না**। যে query কেউ চালায় না, তার জন্য index বসে আছে। প্রভাবশালী ব্যক্তি বড় অঙ্ক সরালে সেটা BFIU-র পাঠ্যবইয়ের সংকেত। ডেটা, index, schema — সব তৈরি; শুধু ~৬০ লাইনের rule-টা নেই | **Hours** |
| **2** ✅ **built** | **Sanctions and watchlist name screening**<br>**নিষেধাজ্ঞা তালিকায় নাম মেলানো** | **Built as R009 — [§7.3](#73-sanctions-and-watchlist-screening---নিষেধাজ্ঞা-তালিকায়-নাম-মেলানো).** The largest *functional* gap. R003 screens the counterparty's **country**, not their **name**. No bank can operate without OFAC, UN and EU name screening, and fuzzy matching — Jaro-Winkler plus phonetic — on transliterated Bengali names is a genuinely hard and genuinely impressive problem<br>**বাংলা:** সবচেয়ে বড় **কার্যকরী** ফাঁক। R003 দেখে অন্য প্রান্তের **দেশ**, তার **নাম** নয়। নাম মিলিয়ে দেখা ছাড়া কোনো ব্যাংক চলতে পারে না — আর বাংলা নাম ইংরেজি বানানে লেখা হলে সেটা মেলানো সত্যিকারের কঠিন সমস্যা | Medium |
| **3** ✅ **built** | **Filing export, CTR and STR to a file**<br>**CTR/STR ফাইল আকারে তৈরি করা** | **Built — [§7.4](#74-filing-export---ctr-ও-str-নথি-তৈরি).** There was a `filings` table, a maker-checker constraint, and no way to produce the document. A filing you cannot submit is not a filing. XML or CSV for the regulator, PDF for the case file<br>**বাংলা:** `filings` টেবিল আছে, maker-checker শর্ত আছে — কিন্তু নথিটা বানানোর কোনো উপায় নেই। যে filing জমা দেওয়া যায় না, সেটা filing নয় | Medium |
| **4** ✅ **built** | **Prometheus metrics and one dashboard**<br>**পর্যবেক্ষণের মাপকাঠি ও ড্যাশবোর্ড** | **Built — [§7.5](#75-observability---মেট্রিক-ড্যাশবোর্ড-ও-alert-নিয়ম).** The biggest *engineering* gap, written up as [§9.6 item 1](#96-improvement-opportunities-ranked---উন্নতির-সুযোগ-ক্রম-অনুসারে). You cannot operate what you cannot see — and the thing worth seeing here is not request latency, it is whether screening has quietly stopped<br>**বাংলা:** সবচেয়ে বড় **কারিগরি** ফাঁক। যা দেখা যায় না, তা চালানোও যায় না — আর এখানে দেখার আসল জিনিস request-এর গতি নয়, বরং **screening চুপচাপ বন্ধ হয়ে গেছে কি না** | Low |

> **Shipped since this ranking was written / যা ইতিমধ্যে বানানো হয়েছে**
>
> **বাংলা:** পুরো Tier 1 বানানো হয়ে গেছে — R008 (PEP), R009 (তালিকায় নাম
> মেলানো), CTR/STR নথি তৈরি (সংস্করণসহ template, কনসোল থেকে সম্পাদনাযোগ্য) আর
> মেট্রিক-ড্যাশবোর্ড-alert নিয়ম। ক্রমটা বদলানো হয়নি: যে তালিকা
> প্রকাশের পর কাজ এগিয়েছে, সেটা চুপচাপ সাজিয়ে দিলে অগ্রগতিটাই লুকিয়ে যায়।
>
> **English:** All four Tier 1 items are built — R008, R009, CTR/STR export
> with administrable versioned templates, and the metrics endpoint with a
> provisioned dashboard and alert rules. The ranking is left in its
> published order with the items marked rather than removed: silently
> reordering a list after acting on it hides the sequence the decisions were
> actually made in.

### Tier 2 - strong, once Tier 1 is done - Tier 1 শেষ হলে এগুলো

**বাংলা:** Tier 1 শেষ না করে এগুলোতে হাত দেওয়ার মানে নেই। এর মধ্যে ৫ নম্বরটা
সবচেয়ে গুরুত্বপূর্ণ — ওটাই একমাত্র ফিচার যা **নতুন ধরনের** অপরাধ ধরতে পারে।

| # | Feature / ফিচার | What it buys you / কী লাভ |
|---|---|---|
| **5** ✅ **built** | **Counterparty network / graph analysis**<br>**কে কার সাথে লেনদেন করছে — জালের বিশ্লেষণ** | **Built as R010 and R011 — [§7.6](#76-counterparty-network-detection---লেনদেনের-জাল-থেকে-ধরা).** Catches what per-account rules structurally **cannot**: layering spread across many accounts. A ring of accounts each staying under every threshold is invisible to R001–R007 by design. This is the one feature that adds a *new class* of detection<br>**বাংলা:** অ্যাকাউন্ট-ভিত্তিক rule যা **গঠনগতভাবেই ধরতে পারে না** — অনেক অ্যাকাউন্টে ছড়িয়ে দেওয়া layering। একদল অ্যাকাউন্ট যদি প্রত্যেকে সব সীমার নিচে থাকে, R001–R007 তাদের দেখতেই পাবে না |
| **6** ✅ **built** | **Disposition feedback → threshold tuning**<br>**বিশ্লেষকের সিদ্ধান্ত থেকে সীমা শেখা** | **Built — [§7.7](#77-threshold-tuning-from-analyst-dispositions---বিশ্লেষকের-সিদ্ধান্ত-থেকে-সীমা-শেখা).** Analysts already record outcomes. Feeding "confirmed false positive" back into a recommended threshold closes the loop and makes precision improve with use ([§9.6 item 8](#96-improvement-opportunities-ranked---উন্নতির-সুযোগ-ক্রম-অনুসারে)). Shipped as a **recommendation only**: the proposal is evidence an administrator can apply through the existing maker-checker path, never a value the system puts into force by itself<br>**বাংলা:** বিশ্লেষকরা এমনিতেই ফলাফল লিখে রাখেন। "এটা মিথ্যা সংকেত ছিল" তথ্যটা ফিরিয়ে দিলে সীমা নিজে থেকেই উন্নত হয় |
| **7** ✅ **built** | **Alerting: email / webhook on CRITICAL**<br>**জরুরি alert-এ ইমেইল বা webhook** | **Built — [§7.8](#78-notification-delivery---সিদ্ধান্ত-মানুষের-কাছে-পৌঁছানো).** Every maker-checker pause and every critical alert now writes a message into a durable outbox **inside the same transaction as the change itself**, and a worker delivers it to webhook or SMTP destinations an administrator configures in the console. The payload is a pointer and a link, never customer, account or amount detail<br>**বাংলা:** আগে কিছুই নিজে থেকে জানাত না — কেউ ব্রাউজার না খোলা পর্যন্ত জরুরি alert বসে থাকত। এখন প্রতিটা পরিবর্তনের সাথে একই লেনদেনে একটা বার্তা outbox-এ জমা হয়, আর worker সেটা পাঠায় |
| **8** ✅ **built** | **Case notes, attachments, full case lifecycle**<br>**কেস নোট, সংযুক্তি, পুরো কেস জীবনচক্র** | **Built — [§7.9](#79-the-case-file---সিদ্ধান্তের-আশেপাশের-নথি).** Dated notes and stored documents against each alert, **append-only**: a note is retracted rather than edited and a document is withdrawn rather than deleted, both with a named reverser and a stated reason. Documents are `bytea` in a table of their own, every upload is checked against its own leading bytes, and a *download* writes an audit entry — the one read in the system that is recorded<br>**বাংলা:** আগে ছিল শুধু সিদ্ধান্ত, তার **আশেপাশের** নথি নয়। এখন প্রতিটা কেসের সাথে নোট আর নথি থাকে, কিছুই সম্পাদনা করা যায় না — শুধু কারণ লিখে প্রত্যাহার করা যায় |
| **9** ✅ **built** | **Regulator acknowledgement tracking**<br>**নিয়ন্ত্রক পেয়েছে কি না, তার হিসাব** | **Built — [§7.10](#710-regulator-acknowledgement---পাঠানোর-পরে-কী-হলো).** The regulator's side is tracked on an axis of its own, so a filing that was sent and ignored no longer looks like one that was sent and accepted. Each letter is a row in an append-only correspondence log with **their** date beside ours, the response deadline is written at transmission rather than derived from the current setting, and a daily job raises the ones nobody answered — because *nothing happening* is not an event a request can notice<br>**বাংলা:** আগে পাঠানোর পরে কী হলো তা কোথাও থাকত না — `regulator_ack_ref` নামে একটা কলাম ছিল, পেছনে কিছু ছিল না। এখন প্রতিটা চিঠি আলাদা সারিতে, সময়সীমা পাঠানোর সময়েই লেখা, আর উত্তর না এলে একটা দৈনিক কাজ নিজে থেকে জানায় |

> **Shipped since this ranking was written / যা ইতিমধ্যে বানানো হয়েছে**
>
> **বাংলা:** ৫ ও ৬ নম্বর বানানো হয়ে গেছে। ৫ নম্বর — R010 (ফানেল অ্যাকাউন্ট)
> আর R011 (ঘুরে ফিরে একই জায়গায় টাকা), দুটোই প্রতি রানে তৈরি হওয়া লেনদেনের
> গ্রাফ পড়ে
> ([§7.6](#76-counterparty-network-detection---লেনদেনের-জাল-থেকে-ধরা))। ৬
> নম্বর — বিশ্লেষকের নিষ্পত্তি থেকে সীমার **সুপারিশ**, যা নিজে থেকে কিছুই
> বদলায় না ([§7.7](#77-threshold-tuning-from-analyst-dispositions---বিশ্লেষকের-সিদ্ধান্ত-থেকে-সীমা-শেখা))। ৭ নম্বর — UI
> থেকে ঠিক করা গন্তব্যে webhook বা ইমেইল, কাজের সাথেই একই লেনদেনে লেখা একটা
> outbox, আর backoff দিয়ে চেষ্টা করা worker
> ([§7.8](#78-notification-delivery---সিদ্ধান্ত-মানুষের-কাছে-পৌঁছানো))। ৮
> নম্বর — প্রতিটা কেসের সাথে নোট আর নথি, কিছুই সম্পাদনা করা যায় না, আর নথির
> bytes ডেটাবেসেই থাকে
> ([§7.9](#79-the-case-file---সিদ্ধান্তের-আশেপাশের-নথি))। ৯ নম্বর — filing
> পাঠানোর পরে নিয়ন্ত্রক কী বলল সেটা আলাদা একটা অক্ষে, প্রতিটা চিঠি আলাদা
> সারিতে, আর সময়মতো উত্তর না এলে দৈনিক একটা খবর
> ([§7.10](#710-regulator-acknowledgement---পাঠানোর-পরে-কী-হলো))। অর্থাৎ Tier 2-এর নয়টাই
> বানানো হয়েছে; ক্রমটা বদলানো হয়নি, শুধু চিহ্ন দেওয়া হয়েছে।
>
> **English:** Items 5 to 8 are built — R010 and R011, both reading a
> transfer graph derived per screening run, deterministic and administrable
> like the other nine; the disposition feedback loop, which proposes a
> threshold and never applies one; notification delivery, where the message
> is written with the change it describes and carries a link rather than the
> case; the case file, which is append-only and holds its documents in the
> database beside the cases they belong to; and regulator acknowledgement,
> which tracks what came back on an axis of its own, keeps the regulator's
> date beside the date somebody typed it in, and stores the response
> deadline at the moment of transmission so that changing the setting
> cannot rewrite what was agreed
> ([§7.10](#710-regulator-acknowledgement---পাঠানোর-পরে-কী-হলো)).
> **All nine Tier 2 items are now built.** As with Tier 1, the ranking is
> left in its published order with the items marked rather than removed:
> the judgement that produced the order is part of the record, and a list
> quietly rewritten afterwards says nothing about how the work was
> prioritised.


### Tier 3 - the honest probably not - যেগুলো যোগ করা উচিত নয়

**বাংলা:** এই অংশটাই ইন্টারভিউতে সবচেয়ে কাজে দেবে — কী **বাদ** দিয়েছেন আর কেন।

| Tempting feature<br>**লোভনীয় ফিচার** | Why it is a trap here<br>**কেন এটা ফাঁদ** |
|---|---|
| **ML anomaly detection deciding alerts**<br>**ML দিয়ে alert-এর সিদ্ধান্ত নেওয়া** | It breaks the one idea the whole system rests on. "The model flagged it" is not an answer to a regulator. If added at all it must be **advisory only** — a hint on the analyst's screen that never creates, scores or closes an alert. The moment it influences a decision, every claim in §4.2 is void<br>**বাংলা:** পুরো সিস্টেমটা যে একটামাত্র ভাবনার উপর দাঁড়ানো, এটা সেটাই ভেঙে দেয়। "মডেল চিহ্নিত করেছে" — নিয়ন্ত্রকের কাছে এটা কোনো উত্তর নয়। যোগ করতেই হলে **শুধু পরামর্শ হিসেবে** — বিশ্লেষকের পর্দায় একটা ইঙ্গিত, যা কোনো alert তৈরি করে না, স্কোর দেয় না, বন্ধও করে না |
| **An LLM reading transactions to "find" suspicion**<br>**LLM দিয়ে সন্দেহ "খুঁজে বের করা"** | The same failure, worse: non-deterministic, unauditable, and unable to cite a threshold<br>**বাংলা:** একই ভুল, আরও খারাপ রূপে — প্রতিবার ভিন্ন উত্তর, নিরীক্ষার অযোগ্য, আর কোন সীমা মেনে বলল সেটা দেখাতেই পারে না |
| **Multi-tenancy**<br>**একাধিক প্রতিষ্ঠান এক সিস্টেমে** | Real cost, no portfolio value. A bank runs one instance<br>**বাংলা:** খরচ সত্যিকারের, পোর্টফোলিওতে লাভ শূন্য। একটা ব্যাংক একটাই instance চালায় |
| **Splitting into microservices**<br>**মাইক্রোসার্ভিসে ভাঙা** | The bottleneck is not the monolith ([§4.11](#411-how-it-scales-further---আরও-স্কেল-কীভাবে-করা-যাবে)). Splitting now buys network calls and distributed-tracing problems in exchange for nothing<br>**বাংলা:** আটকে যাওয়ার জায়গাটা monolith নয়। এখন ভাঙলে পাবেন নেটওয়ার্ক কল আর distributed tracing-এর ঝামেলা — বিনিময়ে কিছুই না |

**English:** The refusals are the point. A system that says *no* to an LLM
making decisions, with reasons, is more credible than one that says yes to
every feature on a slide.

**বাংলা:** **না বলাটাই আসল কথা।** যে সিস্টেম কারণসহ LLM-কে সিদ্ধান্ত নিতে
"না" বলে, সে স্লাইডের প্রতিটা ফিচারে "হ্যাঁ" বলা সিস্টেমের চেয়ে বেশি
বিশ্বাসযোগ্য।

## 4.11 How it scales further - আরও স্কেল কীভাবে করা যাবে

> **আপনার প্রশ্ন / Your question:** *"and further scale kivabe kora jabe?"*

**বাংলা:** §4.7-এ আছে **যা করা হয়েছে**। এটা হলো **এরপর কী ভাঙবে, কোন ক্রমে,
আর তখন কী করতে হবে**। অনুমান নয় — প্রতিটা দাবি কোডের সাথে মিলিয়ে দেখা।

**English:** §4.7 is what was done. This is what breaks next, in the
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
| **2** | **The partition calendar runs out — closed**<br>**পার্টিশনের পঞ্জিকা ফুরিয়ে যায় — সমাধান হয়েছে** | Rows would silently land in the unindexed `transactions_default`; queries get slow and **nothing errors**<br>**বাংলা:** সারিগুলো নীরবে index-হীন `transactions_default`-এ পড়ত; query ধীর হতো, কিন্তু **কোনো ত্রুটি দেখাত না** | Migration `0001` pre-creates **−24 to +18 months**, and a daily worker job now extends the calendar, runs at startup as well, and publishes two gauges — months of contiguous runway (alerting below three) and rows that landed outside the calendar (critical above zero). `pg_partman` remains the option at a scale where this job's `CREATE TABLE` loop is itself the problem<br>**বাংলা:** এখন প্রতিদিন নিজে থেকেই বাড়ে, আর দুটো gauge পাহারা দেয় — ফিউজটা আর নীরব নয় |
| **3** | **One Postgres serving both writes and the dashboard**<br>**লেখা আর ড্যাশবোর্ড একই ডেটাবেসে** | Queue and statistics queries compete with ingestion<br>**বাংলা:** queue আর পরিসংখ্যানের query ডেটা ঢোকানোর সাথে প্রতিযোগিতা করে | A read replica for the queue and dashboard, plus `BRIN` on `occurred_at` alongside partition pruning<br>**বাংলা:** পড়ার জন্য আলাদা replica, আর `occurred_at`-এ `BRIN` index |
| **4** | **Stateful rules need the account's history**<br>**কিছু rule-এর অ্যাকাউন্টের ইতিহাস লাগে** | R002, R004 and R005 load a window per account; memory and query cost grow with history<br>**বাংলা:** প্রতি অ্যাকাউন্টে একটা সময়-জানালা পড়তে হয়; ইতিহাস বাড়লে মেমরি আর query-র খরচও বাড়ে | Move from "load the account's transactions" to incremental state — Redis sorted sets per account, or Kafka with a streaming windower. **The rules stay pure functions**; only how their input is assembled changes<br>**বাংলা:** পুরো ইতিহাস পড়ার বদলে চলমান অবস্থা রাখা। **rule-গুলো বিশুদ্ধ ফাংশনই থাকে** — শুধু তাদের ইনপুট জোগাড়ের পদ্ধতি বদলায় |
| **5** | **LLM throughput**<br>**LLM-এর ক্ষমতা** | A narrative backlog builds up under an alert spike<br>**বাংলা:** alert-এর ঢল নামলে খসড়ার সারি জমে যায় | Already restricted to HIGH and above, a 99.68% reduction. Beyond that: more worker replicas, more Ollama replicas, or a hosted provider. The ~19 s per draft is irreducible<br>**বাংলা:** আগে থেকেই শুধু HIGH+ — ৯৯.৬৮% কম। এর পরে একটাই পথ: আরও worker, আরও Ollama, বা cloud provider। প্রতি খসড়ার ~১৯ সেকেন্ড কমানোর উপায় নেই |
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

## 4.12 Who it changes things for - কার কী বদলায় - impacts

**বাংলা:** একটা সিস্টেম কী করে, সেটা এক কথা। সেটা **কার জীবনে কী বদলায়**, সেটা
আলাদা কথা — আর ইন্টারভিউতে দ্বিতীয়টাই বেশি জিজ্ঞেস করা হয়। নিচে প্রতিটা
ব্যবহারকারীর দিক থেকে বদলটা লেখা আছে, আর যেখানে মাপা হয়েছে সেখানে সংখ্যাও
আছে। যেখানে মাপা হয়নি, সেখানে পরিষ্কার করে "মাপা হয়নি" লেখা।

**English:** What a system does is one question. *Whose work it changes, and
how* is a different one — and it is the question that gets asked. Each row
below is written from one person's side of the screen. Where a number was
measured it is given; where it was not, the row says so instead of
estimating.

| Who<br>**কে** | Before<br>**আগে** | After<br>**পরে** | Evidence<br>**প্রমাণ** |
|---|---|---|---|
| **The analyst**<br>**বিশ্লেষক** | Reads raw transactions and writes the case summary from scratch<br>**বাংলা:** কাঁচা লেনদেন পড়ে শূন্য থেকে সারসংক্ষেপ লেখেন | Opens an alert that already names the rules, shows the evidence row by row, and offers a bilingual draft to correct rather than compose<br>**বাংলা:** alert খুললেই কোন রুল ধরেছে, প্রমাণ কী, আর একটা দ্বিভাষিক খসড়া — লিখতে হয় না, শুধু ঠিক করতে হয় | Draft latency ~19 s p50 (§4.7). Time saved per case is **not measured** — there is no before-and-after study, and claiming one would be dishonest<br>**বাংলা:** কেস-প্রতি কত সময় বাঁচে সেটা **মাপা হয়নি** |
| **The supervisor / approver**<br>**তত্ত্বাবধায়ক** | Must trust that the drafter followed the rule<br>**বাংলা:** খসড়াকারী নিয়ম মেনেছেন কিনা — বিশ্বাস করতে হয় | Cannot approve their own draft even by mistake, because the database refuses the row<br>**বাংলা:** নিজের খসড়া নিজে অনুমোদন করা ভুল করেও সম্ভব নয় — ডেটাবেস সারিটাই নেয় না | Three `CHECK` constraints on `filings` (§4.5, §5.3), tested at the SQL level, not only through the API<br>**বাংলা:** SQL স্তরেই পরীক্ষিত |
| **The compliance officer**<br>**কমপ্লায়েন্স অফিসার** | Chases the regulator by memory and spreadsheet<br>**বাংলা:** নিয়ন্ত্রকের উত্তর স্মৃতি আর স্প্রেডশিটে খোঁজেন | Has one worklist of everything still unanswered, sorted by how long it has waited, with overdue items raised by a daily job<br>**বাংলা:** উত্তর না-আসা সব নথির একটাই তালিকা, কত দিন অপেক্ষা করছে সেই ক্রমে, আর সময়সীমা পেরোলে প্রতিদিনের কাজ সেটা তুলে ধরে | `GET /filings/outstanding` + the 06:05 cron (§7.10) |
| **The administrator**<br>**প্রশাসক** | A threshold change is a code change, a review, a deploy<br>**বাংলা:** সীমা বদলানো মানে কোড বদল, রিভিউ, ডিপ্লয় | Changes a threshold in the console; it takes effect only after a **second** person approves, and every past alert still explains itself against the version in force that day<br>**বাংলা:** কনসোল থেকেই সীমা বদলান; কিন্তু **দ্বিতীয়** একজনের অনুমোদনের আগে সেটা কার্যকর হয় না, আর পুরনো alert-গুলো সেদিনের সংস্করণ ধরেই ব্যাখ্যা দেয় | `rule_definition_versions` + `rule_change_requests` (§7.2); `rule_set_fingerprint` on every run |
| **The examiner**<br>**নিরীক্ষক** | "Why was this flagged?" is answered by a person's recollection<br>**বাংলা:** "এটা কেন ধরা হলো?" — উত্তর আসে মানুষের স্মৃতি থেকে | The same question is answered by replaying the alert: the same evidence yields the same `alert_id`, and the audit chain shows every hand it passed through<br>**বাংলা:** একই প্রশ্নের উত্তর আসে alert আবার চালিয়ে: একই প্রমাণে একই `alert_id`, আর অডিট-শিকলে কার হাত কখন লেগেছে সবই লেখা | `verify_alert()` in [screening/service.py](backend/src/screening/service.py) · `make verify-audit` |
| **The engineer on call**<br>**অন-কলে থাকা ইঞ্জিনিয়ার** | Finds out something broke when a user says so<br>**বাংলা:** কিছু ভাঙলে জানা যায় ব্যবহারকারীর অভিযোগে | 40 metric families, 36 dashboard panels and 22 alert rules, including ones for a stalled outbox and an unanswered filing<br>**বাংলা:** ৪০টা metric পরিবার, ৩৬টা প্যানেল, ২২টা alert নিয়ম — আটকে থাকা outbox বা উত্তরহীন নথির জন্যও | `promtool check rules` → 22 rules; Grafana API → 36 panels (§9.3) |
| **The institution**<br>**প্রতিষ্ঠান** | Every alert costs a model call<br>**বাংলা:** প্রতিটা alert-এ একটা মডেল কল | **99.68% fewer** model calls, because only HIGH and above are narrated and identical evidence is served from cache<br>**বাংলা:** মডেল কল **৯৯.৬৮% কম** — শুধু HIGH ও তার উপরে খসড়া হয়, আর একই প্রমাণ cache থেকেই আসে | Measured against narrating every alert (§4.7) |
| **The customer**<br>**গ্রাহক** | — | Precision 0.9623 means roughly **4 in 100 alerts are on an innocent account**. A human reads every one before anything is filed; that is the point of the review step, not a formality<br>**বাংলা:** precision ০.৯৬২৩ মানে প্রতি ১০০টা alert-এর মধ্যে প্রায় **৪টা নিরীহ অ্যাকাউন্টের**। নথি জমার আগে প্রতিটা মানুষ পড়ে — এই ধাপটা আনুষ্ঠানিকতা নয়, এজন্যই আছে | 20 false positives of 530 alerts, on synthetic data (§4.7) |

### What it does not change - যা বদলায় না

**বাংলা:** সমান জরুরি — কোন সমস্যাগুলো এটা **সমাধান করে না**। এগুলো না বললে
উপরের তালিকাটা বিজ্ঞাপন হয়ে যায়।

**English:** Equally important, and the reason the list above is a claim and
not an advertisement:

- It has **never run against real transaction data**. Every number here comes
  from synthetic data generated by this repository.
  **বাংলা:** এটা **কখনো আসল লেনদেনে চালানো হয়নি**। সব সংখ্যা এই repo-র নিজের
  তৈরি কৃত্রিম ডেটা থেকে।
- It does not connect to any real sanctions source. The watchlist is a
  synthetic demo list that an administrator uploads, by design.
  **বাংলা:** কোনো আসল নিষেধাজ্ঞা উৎসের সাথে যোগ নেই — তালিকা একটা কৃত্রিম
  demo তালিকা, ইচ্ছাকৃতভাবে।
- It does not submit anything to a regulator. It produces the file; a person
  sends it, and a person records what came back.
  **বাংলা:** এটা নিয়ন্ত্রকের কাছে নিজে কিছু পাঠায় না — ফাইল বানায়, পাঠান মানুষ,
  উত্তরও মানুষই লিখে রাখেন।
- It does not reduce the number of people needed. It changes what they spend
  their attention on.
  **বাংলা:** লোকবল কমায় না — মনোযোগ কোথায় যাবে, সেটা বদলায়।

## 4.13 Follow one transaction end to end - একটা লেনদেনের পুরো যাত্রা

**বাংলা:** এই অংশটা শুধু নতুনদের জন্য। একটা মাত্র লেনদেন নিয়ে শুরু থেকে শেষ
পর্যন্ত হাঁটব — প্রতিটা ধাপে **কোন ফাইল খুলবেন**, সেখানে **কী খুঁজবেন**, আর
সেই ফাইল পরের ধাপে **কী হাতে তুলে দেয়**। উপরের ২০.৬ হলো মানচিত্র; এটা হলো
মানচিত্র ধরে একবার হেঁটে আসা। ক্রম মেনে পড়লে একবারেই পুরো সিস্টেম বোঝা যাবে।

**English:** A guided walk for somebody opening this repository for the first
time. One transaction, from the wire to the regulator's answer. Each stop
says which file to open, what to look for inside it, and what it hands to the
next stop. §4.6 is the map; this is walking the map once.

**The transaction we will follow / যে লেনদেনটা অনুসরণ করব:** an account
deposits BDT 1,200,000 in four pieces of BDT 300,000 inside two days — each
piece under the CTR threshold, the total far above it. This is *structuring*,
rule R002.

**বাংলা:** একটা অ্যাকাউন্টে দুই দিনে চার দফায় ৳৩,০০,০০০ করে মোট ৳১২,০০,০০০ জমা
পড়ল — প্রতিটা আলাদা করে CTR সীমার নিচে, কিন্তু যোগ করলে অনেক উপরে। একেই বলে
*structuring*, রুল R002।

| Stop<br>**ধাপ** | Open this file<br>**যে ফাইলটা খুলবেন** | What to look for<br>**কী খুঁজবেন** | Hands on<br>**পরের ধাপে কী দেয়** |
|---|---|---|---|
| **1. The door**<br>**১. দরজা** | [screening/router.py](backend/src/screening/router.py) → `screen()` | Two routes, on purpose: `/screen/rules-only` runs the engine and returns; `/screen` ingests, persists and narrates. Note the idempotency key check **before** anything is written<br>**বাংলা:** ইচ্ছাকৃতভাবে দুটো রুট। আর লেখা শুরুর **আগেই** idempotency key দেখা হয় | A validated request |
| **2. The gate**<br>**২. যাচাইয়ের ফটক** | [screening/schemas.py](backend/src/screening/schemas.py) → `TransactionIn` | `amount` is a `Decimal` and a float is **rejected**, not coerced. This is the first of the three refusals (§5.1)<br>**বাংলা:** `amount` হলো `Decimal`; float **বাতিল** হয়, চুপচাপ বদলে নেওয়া হয় না | `Decimal("300000.00")`, exact |
| **3. The snapshot**<br>**৩. মুহূর্তের ছবি** | [screening/service.py](backend/src/screening/service.py) → `engine_for()`, `_watchlist_for()`, `_network_for()` | Three things are pinned before any rule runs: the rule versions in force, the active watchlist version, and this run's transfer graph. All three are **arguments**, never looked up again later<br>**বাংলা:** রুল চালানোর আগেই তিনটা জিনিস স্থির হয় — রুলের সংস্করণ, সক্রিয় watchlist সংস্করণ, আর এই রানের লেনদেন-জাল | A `RuleContext` |
| **4. The engine**<br>**৪. ইঞ্জিন** | [rules/engine.py](backend/src/screening/rules/engine.py) → `screen_account()` | The engine does not know what any rule means. It walks a registry, calls `evaluate(ctx)` on each, and collects hits. Adding R012 means adding one file<br>**বাংলা:** ইঞ্জিন কোনো রুলের মানে জানে না — registry ধরে প্রতিটার `evaluate(ctx)` ডাকে, ব্যস। R012 যোগ করা মানে একটা ফাইল যোগ করা | A list of `RuleHit` |
| **5. The rule itself**<br>**৫. রুলটা নিজে** | [r002_structuring.py](backend/src/screening/rules/r002_structuring.py) → `evaluate()` and `_densest_window()` | The actual calculation: a sliding window finds the densest cluster of near-threshold deposits. The evidence it attaches is the *input to the finding*, which is what makes the finding checkable later<br>**বাংলা:** আসল হিসাবটা এখানেই — সরে-সরে যাওয়া একটা জানালা সীমার কাছাকাছি জমাগুলোর সবচেয়ে ঘন গুচ্ছটা খুঁজে বের করে। সাথে যে প্রমাণ জোড়া হয়, সেটাই পরে যাচাই করা সম্ভব করে | One hit with `evidence` |
| **6. The score**<br>**৬. স্কোর** | [scoring.py](backend/src/screening/scoring.py) → `score_by_rule()`, `total_score()`, `risk_level_for()` | Scored **once per rule**, not once per hit, then capped at 100. Read `requires_ctr()` and `requires_str()` next to each other: they are deliberately independent<br>**বাংলা:** স্কোর **প্রতি রুলে একবার**, প্রতি hit-এ নয়; সর্বোচ্চ ১০০। `requires_ctr()` আর `requires_str()` পাশাপাশি পড়ুন — দুটো ইচ্ছাকৃতভাবে স্বাধীন | A risk level |
| **7. The name**<br>**৭. নাম** | [common/hashing.py](backend/src/common/hashing.py) → `derive_alert_id()`, and `RuleEngine.evidence_hash()` one file over | The alert's id is a function of its evidence, not a counter. Run the same screening twice and you get the same id — which is how re-running cannot create duplicates<br>**বাংলা:** alert-এর id কোনো গোনা সংখ্যা নয়, প্রমাণের ফাংশন। একই স্ক্রিনিং দুবার চালালে একই id — তাই আবার চালালে নকল তৈরি হয় না | `ALT…` |
| **8. Writing it down**<br>**৮. লিখে রাখা** | [screening/service.py](backend/src/screening/service.py) → `_persist()` | One transaction writes the alert, its rule hits and the audit row together. Either all of it lands or none of it does<br>**বাংলা:** একটাই ডেটাবেস লেনদেনে alert, তার rule hits আর অডিট সারি — হয় সবই বসে, নয় কিছুই না | A persisted alert |
| **9. The draft** *(HIGH and above only)*<br>**৯. খসড়া** | [llm/prompts/narrative.py](backend/src/llm/prompts/narrative.py) → then [guardrails/service.py](backend/src/guardrails/service.py) | The prompt is handed *only* the evidence. Then the guardrail checks every figure in the draft against that evidence and **rejects** the draft if one was invented — the second refusal<br>**বাংলা:** প্রম্পটে **শুধু** প্রমাণই যায়। তারপর guardrail খসড়ার প্রতিটা অঙ্ক প্রমাণের সাথে মিলিয়ে দেখে; একটাও বানানো হলে খসড়া **বাতিল** | EN + BN prose, or a template |
| **10. The screen**<br>**১০. পর্দা** | [AlertQueuePage.tsx](frontend/src/features/alerts/AlertQueuePage.tsx) → [AlertDetailPage.tsx](frontend/src/features/alerts/AlertDetailPage.tsx) → [EvidenceTable.tsx](frontend/src/features/alerts/components/EvidenceTable.tsx) | The UI never recomputes anything. Every figure on screen came from the server; `money.ts` only *formats* it. Compare with `money.py` on the backend — same rules, two languages<br>**বাংলা:** UI কিছুই আবার হিসাব করে না। পর্দার প্রতিটা অঙ্ক সার্ভার থেকে আসা; `money.ts` শুধু **সাজায়**। ব্যাকএন্ডের `money.py`-র সাথে মিলিয়ে দেখুন | An analyst's decision |
| **11. Two signatures**<br>**১১. দুটো সই** | [alerts/filing_models.py](backend/src/alerts/filing_models.py) | Read the `CHECK` constraints before the service code. The rule "an approver is not the drafter" lives in the **database**, so no script, migration or future refactor can go around it — the third refusal<br>**বাংলা:** সার্ভিস কোডের আগে `CHECK` constraint-গুলো পড়ুন। "অনুমোদনকারী ≠ খসড়াকারী" নিয়মটা **ডেটাবেসে**, তাই কোনো স্ক্রিপ্ট বা ভবিষ্যতের রিফ্যাক্টর সেটা পাশ কাটাতে পারে না | An approved filing |
| **12. The file**<br>**১২. ফাইল** | [filing/renderers.py](backend/src/filing/renderers.py) + [filing/template.py](backend/src/filing/template.py) | XML, CSV and PDF are rendered from a **published template version**, and the export row records which version. That is what makes "this is exactly what we sent" provable<br>**বাংলা:** XML, CSV আর PDF একটা **প্রকাশিত template সংস্করণ** থেকে তৈরি হয়, আর কোন সংস্করণ সেটা লেখা থাকে। এজন্যই "আমরা ঠিক এটাই পাঠিয়েছিলাম" প্রমাণ করা যায় | A file, and a deadline |
| **13. The silence**<br>**১৩. নীরবতা** | [filing/acknowledgement.py](backend/src/filing/acknowledgement.py) → `ack_due_at()`, `raise_overdue()` | The deadline is **written at submission**, never derived afterwards. Nothing arrives to announce that the regulator stayed quiet, so a daily job goes looking<br>**বাংলা:** সময়সীমা **জমা দেওয়ার মুহূর্তেই লেখা হয়**, পরে হিসাব করা হয় না। নিয়ন্ত্রক চুপ থাকলে কোনো বার্তা আসে না, তাই প্রতিদিন একটা কাজ খুঁজতে যায় | An answer, or an overdue row |

### Three places to put a breakpoint - তিনটা জায়গায় থামুন

**বাংলা:** উপরের পথটা নিজে চালিয়ে দেখতে চাইলে এই তিন জায়গায় থামলেই পুরো
সিস্টেমের চরিত্র বোঝা যায়:

**English:** If you want to run the walk rather than read it, these three
breakpoints teach the system's character faster than any document:

1. `RuleEngine.screen_account()` — watch hits accumulate, and notice that
   nothing here touches the database or the network.
   **বাংলা:** hit জমা হতে দেখুন, আর লক্ষ্য করুন এখানে ডেটাবেস বা নেটওয়ার্কে
   কিছুই ছোঁয়া হয় না।
2. `check_narrative()` in [guardrails/service.py](backend/src/guardrails/service.py) — hand it a draft with one invented figure and watch the
   rejection. This is the single most interesting test in the repository.
   **বাংলা:** খসড়ায় একটা বানানো অঙ্ক ঢুকিয়ে দিন, বাতিল হতে দেখুন। এই repo-র
   সবচেয়ে কৌতূহলোদ্দীপক পরীক্ষাটা এখানেই।
3. The `filings` `INSERT` — try to approve your own draft directly in `psql`.
   The database says no, with no application code running at all.
   **বাংলা:** `psql`-এ বসে নিজের খসড়া নিজে অনুমোদন করার চেষ্টা করুন। কোনো
   অ্যাপ্লিকেশন কোড না চলা সত্ত্বেও ডেটাবেস "না" বলবে।

**বাংলা:** এই তিনটাই একই কথা বলে — *নিয়ম সিদ্ধান্ত নেয়, মডেল শুধু লেখে, আর
গুরুত্বপূর্ণ নিয়মগুলো যত নিচে নামানো যায় তত ভালো।*

**English:** All three say the same thing in different words: *rules decide,
the model only writes, and a rule that matters belongs as far down the stack
as it can go.*

# 5. The Three Controls in Detail - তিনটি নিয়ন্ত্রণ - বিস্তারিত

> **আপনার প্রশ্ন / Your question:** *"validation, guardrail, maker-checker
> k ki kaj kortese segula o detail likhe dio"*

**বাংলা:** §4.8-এ তিনটা "না বলার জায়গা" সংক্ষেপে আছে। এই অধ্যায়ে প্রতিটার
**ঠিক কী আটকায়, কোথায় বসে, কী আটকায় না** — মাপা সংখ্যাসহ।

**English:** §4.8 named the three refusals. This chapter is what each one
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

## 5.1 Validation - the input gate - ইনপুট যাচাই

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

## 5.2 Guardrail - the figure check - সংখ্যা যাচাই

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

### Measured over 530 alerts - ৫৩০টি অ্যালার্টে মাপা

Run it yourself: `make bench-deterministic`

| What was tested<br>**কী পরীক্ষা করা হলো** | Result<br>**ফল** | Reading<br>**ব্যাখ্যা** |
|---|---|---|
| **Clean** drafts — every figure genuinely in the evidence<br>**নির্ভুল খসড়া — প্রতিটা অঙ্কই সত্যিই প্রমাণে আছে** | **0.00%** wrongly rejected<br>**ভুল করে বাতিল ০.০০%** | The control costs nothing in false alarms<br>**বাংলা:** নিয়ন্ত্রণটা মিথ্যা সংকেতের দিক থেকে সম্পূর্ণ বিনামূল্যে |
| **Plausible** fake — a figure derived from a real amount (`base × 1.37`)<br>**বিশ্বাসযোগ্য মিথ্যা — আসল অঙ্ক থেকে বানানো** | **60.94%** caught<br>**৬০.৯৪% ধরা পড়ে** | The hard case. A mis-transcription stays close to a true value, so it can coincide with a legitimate sum of other evidence<br>**বাংলা:** এটাই কঠিন ক্ষেত্র। ভুল করে লেখা অঙ্ক আসল মানের কাছাকাছিই থাকে, তাই সেটা অন্য প্রমাণের বৈধ যোগফলের সাথে মিলে যেতে পারে |
| **Arbitrary** fake — an amount unrelated to any evidence<br>**একদম অসংলগ্ন মিথ্যা** | **91.70%** caught<br>**৯১.৭০% ধরা পড়ে** | Outright hallucination is caught almost always<br>**বাংলা:** পুরোপুরি বানানো অঙ্ক প্রায় সবসময়ই ধরা পড়ে |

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

## 5.3 Maker-checker - the authority check - অনুমোদন যাচাই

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

## 5.4 The three together - তিনটা একসাথে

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

## 5.5 Every benchmark column explained - বেঞ্চমার্কের প্রতিটা কলাম

> **আপনার প্রশ্ন / Your question:** *"existing bench mark er kon column er
> name ki bujhaite kaj a lage, segula o details bujai bole dio, jeno ekjon
> novice dekhle o clear bujhte pare"*

**বাংলা:** §8.3-এর টেবিলে প্রতিটা কলাম কী মাপে, **ভালো মানে কত**, আর কম হলে
**আসলে কী সমস্যা** — সব নিচে।

### The two benchmarks, and why they are separate

**বাংলা:** দুইটা আলাদা বেঞ্চমার্ক, কারণ খরচ আকাশ-পাতাল আলাদা।

| | `make bench-deterministic` | `make bench-models` |
|---|---|---|
| **Tests**<br>**কী পরীক্ষা করে** | The rule engine and the guardrail<br>**rule engine আর guardrail** | The LLM narrative layer<br>**LLM-এর গদ্য লেখার স্তর** |
| **Needs a model?**<br>**মডেল লাগে?** | **No**<br>**না** | Yes<br>**হ্যাঁ** |
| **Cost per case**<br>**প্রতি কেসে খরচ** | ~2 microseconds<br>**~২ মাইক্রোসেকেন্ড** | ~20 **seconds**<br>**~২০ সেকেন্ড** |
| **Sample size**<br>**নমুনার আকার** | **530 cases**<br>**৫৩০টি কেস** | 10 per model<br>**প্রতি মডেলে ১০টি** |
| **Why that size**<br>**এই আকার কেন** | Free, so test exhaustively<br>**বাংলা:** খরচ নেই, তাই যতটা সম্ভব বেশি | 13 models × 10 ≈ 1 hour; 500 each would be ~50 hours<br>**বাংলা:** ১৩ মডেল × ১০ = প্রায় এক ঘণ্টা; প্রতিটায় ৫০০ করলে প্রায় ৫০ ঘণ্টা |

> **এটাই আর্কিটেকচারের মূল যুক্তি / This asymmetry is the architecture's
> whole argument:** the parts that **decide** are cheap enough to test on
> 500+ cases; the part that is expensive to test **cannot decide
> anything**. If the model made decisions, the decision layer would be the
> one you could only afford to test 10 times.

### Deterministic benchmark columns

| Column | Measures | Good | What a bad number means |
|---|---|---|---|
| **Transactions screened**<br>**কতগুলো লেনদেন যাচাই হলো** | The sample size behind the throughput figure<br>**গতির সংখ্যাটা কত লেনদেনের উপর মাপা** | 59,955 | — |
| **Alerts raised**<br>**কতগুলো alert উঠল** | Test cases produced<br>**কতগুলো পরীক্ষার কেস তৈরি হলো** | ≥ 500 | Below 500 the rates are not statistics<br>**বাংলা:** ৫০০-র কম হলে হারগুলো আর পরিসংখ্যান থাকে না |
| **Throughput**<br>**গতি** | Transactions per second, best of 5 runs<br>**সেকেন্ডে কত লেনদেন, ৫ বারের সেরা** | ~150,000/s | A low value means a rule is doing I/O it should not<br>**বাংলা:** কম হলে বুঝতে হবে কোনো rule এমন I/O করছে যা তার করার কথা নয় |
| **Recall**<br>**কতটা ধরতে পারল** | Injected suspicious accounts caught, divided by all injected<br>**বসানো সন্দেহজনক অ্যাকাউন্টের কতভাগ ধরা পড়ল** | **1.000** | Below 1 means real laundering is **missed** — the worst failure there is<br>**বাংলা:** ১-এর নিচে মানে সত্যিকারের অপরাধ **বাদ পড়েছে** — সবচেয়ে খারাপ ব্যর্থতা |
| **Precision**<br>**কতটা নির্ভুলভাবে ধরল** | Truly suspicious, divided by all flagged<br>**চিহ্নিতদের কতভাগ সত্যিই সন্দেহজনক** | **0.9623** | Low means analysts drown in false alerts and stop trusting the queue<br>**বাংলা:** কম হলে বিশ্লেষকরা মিথ্যা alert-এর স্রোতে ডুবে যান, আর সারিটাকেই অবিশ্বাস করতে শুরু করেন |
| **False positives**<br>**মিথ্যা সংকেত** | Flagged but benign<br>**চিহ্নিত, অথচ নিরীহ** | 20 | Deliberately non-zero — see below<br>**বাংলা:** ইচ্ছাকৃতভাবেই শূন্য নয় — কারণ নিচে |
| **False negatives**<br>**বাদ পড়া সন্দেহ** | Suspicious but missed<br>**সন্দেহজনক, অথচ ধরা পড়েনি** | **0** | Any value here is a regulatory failure<br>**বাংলা:** এখানে শূন্য ছাড়া যেকোনো সংখ্যাই নিয়ন্ত্রক-ব্যর্থতা |
| **False rejection rate**<br>**ভুল করে বাতিলের হার** | Correct drafts the guardrail wrongly blocked<br>**সঠিক খসড়া যেগুলো guardrail অন্যায়ভাবে আটকেছে** | **0.00%** | High means analysts switch the control off<br>**বাংলা:** বেশি হলে বিশ্লেষকরা নিয়ন্ত্রণটাই বন্ধ করে দেন |
| **Detection, plausible fake**<br>**বিশ্বাসযোগ্য মিথ্যা ধরা** | An evidence-derived wrong figure caught<br>**আসল অঙ্ক থেকে বানানো ভুল অঙ্ক ধরা পড়ল কি না** | 60.94% | The hard case; see [§5.2](#52-guardrail---the-figure-check---সংখ্যা-যাচাই)<br>**বাংলা:** এটাই কঠিন ক্ষেত্র |
| **Detection, arbitrary fake**<br>**অসংলগ্ন মিথ্যা ধরা** | An unrelated invented figure caught<br>**সম্পর্কহীন বানানো অঙ্ক ধরা পড়ল কি না** | 91.70% | Low means the control does not work at all<br>**বাংলা:** কম হলে বুঝতে হবে নিয়ন্ত্রণটা আদৌ কাজ করছে না |
| **Determinism**<br>**পুনরাবৃত্তি** | The same input screened twice<br>**একই ইনপুট দুইবার যাচাই করা** | **IDENTICAL** | Anything else voids the replay claim<br>**বাংলা:** অন্য কিছু হলে "আবার চালালে একই ফল" দাবিটাই বাতিল |

> **কেন precision ইচ্ছে করে কমানো হলো / Why precision was deliberately
> lowered:** **বাংলা:** জেনারেটর "ভদ্র" ছিল — তাই precision ১.০০০ আসত, কিন্তু
> সেটা ইঞ্জিনের দক্ষতা নয়, জেনারেটরের ভদ্রতা মাপত।
>
> **English:** `near_miss_accounts` were added — accounts built to *look*
> suspicious while breaching no rule. They push precision from 1.000 to
> 0.9623 and produce those 20 false positives. A perfect score that measures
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
- The deterministic numbers above (n=530) *can* carry a fine distinction.
  The model numbers cannot, and are labelled with their sample size for
  exactly that reason.

**বাংলা — হার পড়ার তিনটা নিয়ম:**

- **বড় পার্থক্য বিশ্বাস করুন** — guardrail-এ ০% আর ১০০% সত্যিকারের পার্থক্য।
- **ছোট পার্থক্য বিশ্বাস করবেন না** — ৯০% আর ১০০% মানে একটা মাত্র খসড়ার তফাত,
  কোনো ক্রম নয়।
- উপরের deterministic সংখ্যাগুলো (n=৫৩০) সূক্ষ্ম পার্থক্য বইতে পারে। মডেলের
  সংখ্যাগুলো পারে না — তাই প্রতিটার পাশে নমুনার আকার লেখা আছে।

# 6. Roles and Permissions - RBAC - কে কী করতে পারবে

> **আপনার প্রশ্ন / Your question:** *"ei project a RBAC thakle kon role ki ki
> kaj korte parbe and kivabe korte parbe?"*

**বাংলা:** RBAC = **R**ole **B**ased **A**ccess **C**ontrol, অর্থাৎ ভূমিকা-ভিত্তিক
অনুমতি। সহজ কথায়: **কে** কী করতে পারবে, সেটা তার **পদ** দিয়ে ঠিক হয় — ব্যক্তি
দিয়ে নয়। এখানে চারটা ভূমিকা আছে, আর সেগুলো সাজানো **সিঁড়ির মতো**।

**English:** Four roles, ranked. The split is not decorative: an AML function
where one person can raise, clear and file an alert has no control at all.

Every feature in [§7](#7-the-features-in-detail---প্রতিটি-ফিচার-বিস্তারিত) is
governed by these four roles, so this chapter is the one to read before any of
them. §7.1 to §7.10 were part of this chapter while there were only two of
them; they outgrew it and became a part of their own.

## 6.1 The four roles - চারটি ভূমিকা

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

## 6.2 Who can do what - কোন পদ কী পারে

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
| **See the anchoring status and the checkpoints**<br>**checkpoint-গুলো ও কত সারি এখনো সই হয়নি দেখা** | ❌ | ✅ | ✅ | ✅ |
| **Verify and export the signed checkpoints**<br>**সই যাচাই করা ও রপ্তানি করা** | ❌ | ❌ | ✅ | ✅ |
| **Sign the chain head on demand**<br>**এখনই শিকলের মাথায় সই করা** | ❌ | ❌ | ❌ | ✅ |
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

## 6.3 How it is enforced - কীভাবে কার্যকর হয়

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
>
> **বাংলা — তবু একটাই জায়গায়:** frontend-এ পদ যাচাই হয় কেবল
> [RoleGuard.tsx](frontend/src/shared/components/RoleGuard.tsx)-এ, ছড়ানো
> `if (role === "admin")` দিয়ে নয়। কারণ ছড়িয়ে থাকলে *"supervisor কোন কোন
> পর্দা দেখে?"* — এই প্রশ্নের উত্তর grep ছাড়া কেউ দিতে পারে না।
>
> **English:** It is still kept in one place —
> [RoleGuard.tsx](frontend/src/shared/components/RoleGuard.tsx) — rather than
> scattered role comparisons, so "which screens does a supervisor see?" has an
> answer somebody can read instead of grep for. Its allowed-role lists are
> derived from the same rank table the backend mirrors, so a ranked guard
> cannot accidentally omit a role that outranks the floor.

## 6.4 The case lifecycle, role by role - কেস কোন পথে এগোয়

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

## 6.5 What RBAC here does not do - যা এই RBAC করে না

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
> [§7.1](#71-user-administration---ব্যবহারকারী-ব্যবস্থাপনা).
> **বাংলা:** আগে `admin` পদটার নিজস্ব কোনো কাজ ছিল না। এখন ব্যবহারকারী
> ব্যবস্থাপনা যুক্ত হয়েছে — §7.১ দেখুন।

**বাংলা:** এগুলো লুকানো হয়নি, কারণ ইন্টারভিউতে *"আপনার RBAC-এর সীমা কী?"*
প্রশ্নের উত্তরে **"জানি না"** বলার চেয়ে এই তালিকাটা দেখানো অনেক শক্তিশালী।

## 6.6 Every screen, control by control - প্রতিটি পর্দা, প্রতিটি বোতাম

> **আপনার প্রশ্ন / Your question:** *"every frontend page er kon menu, submenu,
> button, sob options theke role wise k ki ki kaj korte parbe?"*

**বাংলা:** [§6.2](#62-who-can-do-what---কোন-পদ-কী-পারে) বলেছে **কোন কাজ** কে করতে
পারে। এই অংশটা দেখায় সেটা **পর্দায় কেমন দেখায়** — কোন বোতামটা কার চোখে পড়ে, কোনটা
ধূসর, আর কোন পর্দাটা কারও জন্য একেবারেই খোলে না। প্রতিটা ছবি চালু কনসোল থেকে তোলা,
প্রতিটা বোতামের গায়ে নম্বর বসানো, আর নিচের টেবিলটা সেই নম্বর ধরে ধরে বলে কে কী পায়।

**English:** §6.2 says which *actions* each role may take. This section shows what that
looks like on the glass: which control a role is offered, which is greyed, and which
screen does not open for them at all. Every picture below was taken from the running
console, with each interactive control outlined and numbered, and every table is
generated from the same capture rather than written by hand.

### How these pictures were made - ছবিগুলো কীভাবে তোলা

**বাংলা:** হাতে তোলা স্ক্রিনশট ছয় সপ্তাহ পরেই মিথ্যা হয়ে যায় — কেউ টের পায় না। তাই
এগুলো একটা স্ক্রিপ্ট দিয়ে তোলা, যেটা চারটে ভূমিকায় সত্যিকারের লগইন করে, প্রতিটা পর্দায়
যায়, প্রতিটা বোতামের চারপাশে বাক্স আঁকে, আর কোন ভূমিকা কী দেখল তার তালিকা JSON-এ
লিখে রাখে। নিচের সব টেবিল ওই JSON থেকে তৈরি।

**English:** A hand-taken screenshot is a claim nothing re-checks. These are produced by
[frontend/scripts/capture-console-screenshots.mjs](frontend/scripts/capture-console-screenshots.mjs),
which signs in through the form as each of the four demo roles, visits every screen,
outlines and numbers each interactive control, and writes what it saw to
[docs/images/console/inventory.json](docs/images/console/inventory.json).
[render-role-tables.mjs](frontend/scripts/render-role-tables.mjs) turns that file into the
tables below.

| Convention | Meaning / মানে |
|---|---|
| **Red outline and number** | The control is there and usable for that role<br>**বাংলা:** বোতামটা আছে এবং ব্যবহারযোগ্য |
| **Grey outline and number** | The control is there but disabled — present, refused<br>**বাংলা:** আছে, কিন্তু নিষ্ক্রিয় |
| **Not in the picture** | The role is not offered it at all<br>**বাংলা:** এই ভূমিকার জন্য বোতামটা আঁকাই হয়নি |
| **"same as analyst"** | The capture compared the control inventories and found no difference, so one image serves both roles<br>**বাংলা:** দুই ভূমিকার জন্য একই ছবি, কারণ পার্থক্য পাওয়া যায়নি |

**বাংলা:** ২১টা পর্দা × ৪টা ভূমিকা = ৮৪টা সম্ভাব্য ছবি। কিন্তু বেশিরভাগ পর্দা
দুই ভূমিকার চোখে হুবহু এক, তাই আলাদা ছবি তোলা হয়েছে শুধু তখনই যখন সত্যিই পার্থক্য আছে —
মোট **৪২টা ছবি**, যার মধ্যে **১৪টা পর্দায়** ভূমিকাভেদে তফাত পাওয়া গেছে।

**English:** Two screens needed demo data before they could show anything: the approvals
queue and the exemptions tab are maker-checker queues, and a seeded database that had
already settled every decision showed empty tables where the Approve and Reject controls
belong. `scripts/seed.py` now leaves one rule change and one exemption waiting for a
second person, and resolves neither — a seed that approved its own proposal would
demonstrate the opposite of the rule it illustrates.

```bash
make screenshots                  # recapture everything (needs `make up` and `make seed`)
make screenshots only=audit       # recapture one screen after a UI change
```

> **বাংলা:** ছবির প্রতিটা নাম, হিসাব আর লেনদেন **বানানো** — স্থির seed থেকে তৈরি
> সিনথেটিক ডেটা। কোনো আসল গ্রাহকের তথ্য এখানে নেই, আর প্রতিটা পর্দার উপরে সেই
> ঘোষণাটা স্থায়ীভাবে দেখানো থাকে।
> **English:** Every name, account and amount in these pictures is fabricated from a
> fixed seed, and the banner saying so is not dismissible.

### What is in this section - এই অংশে কী আছে

| # | Screen | বাংলা | Roles that see something different |
|---|---|---|---|
| 1 | [Sign in](#sign-in---সাইন-ইন) | সাইন ইন | none — one picture serves all four |
| 2 | [Dashboard](#dashboard---ড্যাশবোর্ড) | ড্যাশবোর্ড | none — one picture serves all four |
| 3 | [Alert queue](#alert-queue---অ্যালার্ট-তালিকা) | অ্যালার্ট তালিকা | none — one picture serves all four |
| 4 | [Alert detail](#alert-detail---অ্যালার্টের-বিস্তারিত) | অ্যালার্টের বিস্তারিত | analyst, supervisor, officer |
| 5 | [Rule catalogue · In force now](#rule-catalogue--in-force-now---রুল-তালিকা--এখন-বলবৎ) | রুল তালিকা · এখন বলবৎ | analyst, admin |
| 6 | [Rule catalogue · Definitions](#rule-catalogue--definitions---রুল-তালিকা--সংজ্ঞা) | রুল তালিকা · সংজ্ঞা | analyst, admin |
| 7 | [Rule catalogue · Tuning](#rule-catalogue--tuning---রুল-তালিকা--টিউনিং) | রুল তালিকা · টিউনিং | analyst, admin |
| 8 | [Rule catalogue · Approvals](#rule-catalogue--approvals---রুল-তালিকা--অনুমোদন) | রুল তালিকা · অনুমোদন | analyst, officer, admin |
| 9 | [Watchlists · Lists](#watchlists--lists---ওয়াচলিস্ট--তালিকাসমূহ) | ওয়াচলিস্ট · তালিকাসমূহ | analyst, officer, admin |
| 10 | [Watchlists · Test a name](#watchlists--test-a-name---ওয়াচলিস্ট--নাম-যাচাই) | ওয়াচলিস্ট · নাম যাচাই | none — one picture serves all four |
| 11 | [Watchlists · Exemptions](#watchlists--exemptions---ওয়াচলিস্ট--অব্যাহতি) | ওয়াচলিস্ট · অব্যাহতি | analyst, officer |
| 12 | [Filings · Register](#filings--register---ফাইলিং--নথিপত্র) | ফাইলিং · নথিপত্র | analyst, officer |
| 13 | [Filings · Outstanding](#filings--outstanding---ফাইলিং--বকেয়া) | ফাইলিং · বকেয়া | analyst, officer |
| 14 | [Filings · Export templates](#filings--export-templates---ফাইলিং--রপ্তানির-ছক) | ফাইলিং · রপ্তানির ছক | analyst, officer, admin |
| 15 | [Screen a batch](#screen-a-batch---ব্যাচ-screening) | ব্যাচ screening | none — one picture serves all four |
| 16 | [Notifications · Destinations](#notifications--destinations---নোটিফিকেশন--গন্তব্য) | নোটিফিকেশন · গন্তব্য | analyst, officer, admin |
| 17 | [Notifications · Outbox](#notifications--outbox---নোটিফিকেশন--আউটবক্স) | নোটিফিকেশন · আউটবক্স | analyst, officer |
| 18 | [Audit trail](#audit-trail---অডিট-ট্রেইল) | অডিট ট্রেইল | analyst, supervisor, officer, admin |
| 19 | [Users and roles](#users-and-roles---ব্যবহারকারী-ও-ভূমিকা) | ব্যবহারকারী ও ভূমিকা | analyst, admin |
| 20 | [Synthetic run](#synthetic-run---সিনথেটিক-রান) | সিনথেটিক রান | none — one picture serves all four |
| 21 | [Change password](#change-password---পাসওয়ার্ড-বদল) | পাসওয়ার্ড বদল | none — one picture serves all four |

### The navigation itself - মেনুতে কে কী পায়

**বাংলা:** পর্দায় ঢোকার আগে মেনু। বাঁ পাশের ছয়টা এন্ট্রি সবাই পান; বাকি তিনটে ভূমিকা
অনুযায়ী যোগ হয়। মেনু লুকানো মানে **সুবিধা**, নিরাপত্তা নয় — কেউ সরাসরি ঠিকানা লিখে
ঢুকতে চাইলে route guard আর API দুটোই আলাদা করে আটকায়।

**English:** Six entries for everybody, three added by role. Hiding one is a courtesy, not
a control: typing the address still meets the route guard, and the endpoints behind it
refuse independently. Source:
[AppShell.tsx](frontend/src/app/layout/AppShell.tsx).

| Menu entry | Path | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| Dashboard | `/` | yes | yes | yes | yes |
| Alert queue | `/alerts` | yes | yes | yes | yes |
| Rule catalogue | `/rules` | yes | yes | yes | yes |
| Watchlists | `/watchlists` | yes | yes | yes | yes |
| Filings | `/filings` | yes | yes | yes | yes |
| Screen a batch | `/screening` | yes | yes | yes | yes |
| Audit trail | `/audit` | - | yes | yes | yes |
| Notifications | `/notifications` | - | - | yes | yes |
| Users and roles | `/users` | - | - | - | yes |
| Synthetic run | `/demo` | yes | yes | yes | yes |

**বাংলা:** *Audit trail* আর *Synthetic run* দুটো feature flag-এর পিছনেও আছে
(`VITE_ENABLE_AUDIT_EXPLORER`, `VITE_ENABLE_DEMO_RUNNER`) — ভূমিকা ঠিক থাকলেও flag
বন্ধ থাকলে এন্ট্রিটা আসে না।

**English:** Two of these also sit behind feature flags, so the right role is necessary
and not sufficient. The header carries four more controls that no role changes: collapse
the sidebar, the narrative-layer indicator, the theme toggle, and the account menu, which
holds *Change password* and *Sign out*.

### Sign in - সাইন ইন

`/login`

**বাংলা:** সবার আগের পর্দা, কোনো ভূমিকা ছাড়াই।

**English:** Before any role exists. Three controls, and a failed attempt counts toward a lockout.

![Sign in, as the analyst role sees it](docs/images/console/login--analyst.png)

*Sign in — the analyst view.*

| In the picture | Control | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| analyst **1** | analyst@example.com · *field* | yes | — | — | — |
| analyst **2** | •••••••••••• · *field* | yes | — | — | — |
| analyst **3** | Sign in · *button* | yes | — | — | — |

### Dashboard - ড্যাশবোর্ড

`/`

**বাংলা:** সবাই একই ড্যাশবোর্ড দেখেন — এখানে ভূমিকা অনুযায়ী কিছু বদলায় না।

**English:** Identical for all four roles: the figures are portfolio-wide and no control on it writes anything.

![Dashboard, as the analyst role sees it](docs/images/console/dashboard--analyst.png)

*Dashboard — the analyst view.*

| In the picture | Control | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| analyst **12**, supervisor **13**, officer **14**, admin **15** | Rule catalogue · *link* | yes | yes | yes | yes |

### Alert queue - অ্যালার্ট তালিকা

`/alerts`

**বাংলা:** তালিকা, ছাঁকনি আর প্রতিটি সারির লিংক — চার ভূমিকাতেই এক।

**English:** Identical for all four roles. Every role may read every alert; §6.5 records that there is no per-branch scoping.

![Alert queue, as the analyst role sees it](docs/images/console/alert-queue--analyst.png)

*Alert queue — the analyst view.*

| In the picture | Control | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| analyst **12**, supervisor **13**, officer **14**, admin **15** | Refresh · *button* | yes | yes | yes | yes |
| analyst **13**, supervisor **14**, officer **15**, admin **16** | Status · *select* | yes | yes | yes | yes |
| analyst **14**, supervisor **15**, officer **16**, admin **17** | Risk level · *select* | yes | yes | yes | yes |
| analyst **15**, supervisor **16**, officer **17**, admin **18** | Rule · *select* | yes | yes | yes | yes |
| analyst **16**, supervisor **17**, officer **18**, admin **19** | Account number · *field* | yes | yes | yes | yes |
| analyst **43**, supervisor **44**, officer **45**, admin **46** | unnamed icon button · *button* | yes | yes | yes | yes |

### Alert detail - অ্যালার্টের বিস্তারিত

`/alerts`

**বাংলা:** কেসের পুরো নথি। এখানেই প্রথম ভূমিকা অনুযায়ী পার্থক্য দেখা যায়।

**English:** The case file, and the first screen where the roles part company. An analyst works the case; only a supervisor can pull a submitted draft back, and only a compliance officer can withdraw a filing that has already gone out.

![Alert detail, as the analyst role sees it](docs/images/console/alert-detail--analyst.png)

*Alert detail — the analyst view.*

![Alert detail, as the supervisor role sees it](docs/images/console/alert-detail--supervisor.png)

*Alert detail — the supervisor view.*

![Alert detail, as the officer role sees it](docs/images/console/alert-detail--compliance_officer.png)

*Alert detail — the officer view.*

| In the picture | Control | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| analyst **12**, supervisor **13**, officer **14**, admin **15** | Verify replay · *button* | yes | yes | yes | yes |
| analyst **13**, supervisor **14**, officer **15**, admin **16** | Take case · *button* | yes | yes | yes | yes |
| analyst **14**, supervisor **15**, officer **16**, admin **17** | Move case to… · *select* | yes | yes | yes | yes |
| analyst **15**, supervisor **16**, officer **17**, admin **18** | Record disposition · *button* | yes | yes | yes | yes |
| analyst **16**, supervisor **17**, officer **18**, admin **19** | Redraft · *button* | yes | yes | yes | yes |
| analyst **17**, supervisor **18**, officer **19**, admin **20** | Show · *button* | yes | yes | yes | yes |
| analyst **18**, supervisor **19**, officer **20**, admin **21** | Attach document · *button* | yes | yes | yes | yes |
| analyst **19**, supervisor **21**, officer **22**, admin **23** | Download · *button* | yes | yes | yes | yes |
| analyst **20**, supervisor **22**, officer **24**, admin **25** | Observation · *select* | yes | yes | yes | yes |
| analyst **21**, supervisor **23**, officer **25**, admin **26** | What was done, what was found, who was spoken to. · *field* | yes | yes | yes | yes |
| analyst **22**, supervisor **24**, officer **26**, admin **27** | Add note · *button* | yes | yes | yes | yes |
| supervisor **20**, officer **21**, admin **22** | Retract · *button* | — | yes | yes | yes |
| officer **23**, admin **24** | Withdraw · *button* | — | — | yes | yes |

### Rule catalogue · In force now - রুল তালিকা · এখন বলবৎ

`/rules`

**বাংলা:** কোন সীমা এখন বলবৎ — পড়ার পর্দা।

**English:** The thresholds in force, as the engine holds them. Read-only for everybody; the administrator gets one extra control, which only moves them to the Definitions tab.

![Rule catalogue · In force now, as the analyst role sees it](docs/images/console/rules-catalogue--analyst.png)

*Rule catalogue · In force now — the analyst view.*

![Rule catalogue · In force now, as the admin role sees it](docs/images/console/rules-catalogue--admin.png)

*Rule catalogue · In force now — the admin view.*

| In the picture | Control | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| analyst **12**, supervisor **13**, officer **14**, admin **15** | In force now · *tab* | yes | yes | yes | yes |
| analyst **13**, supervisor **14**, officer **15**, admin **16** | Definitions · *tab* | yes | yes | yes | yes |
| analyst **14**, supervisor **15**, officer **16**, admin **17** | Tuning · *tab* | yes | yes | yes | yes |
| analyst **15**, supervisor **16**, officer **17**, admin **18** | Approvals · *tab* | yes | yes | yes | yes |
| analyst **16**, supervisor **17**, officer **18**, admin **20** | Expand row (×11 rows) · *button* | yes | yes | yes | yes |
| admin **19** | Retune these rules · *button* | — | — | — | yes |

### Rule catalogue · Definitions - রুল তালিকা · সংজ্ঞা

`/rules` · tab **Definitions**

**বাংলা:** রুল তৈরি, বদল ও চালু-বন্ধ — শুধু প্রশাসক।

**English:** Authoring. Everyone may read a definition and its history; only an administrator may create one, retune it or switch it off — and switching one off is itself staged for approval.

![Rule catalogue · Definitions, as the analyst role sees it](docs/images/console/rules-definitions--analyst.png)

*Rule catalogue · Definitions — the analyst view.*

![Rule catalogue · Definitions, as the admin role sees it](docs/images/console/rules-definitions--admin.png)

*Rule catalogue · Definitions — the admin view.*

| In the picture | Control | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| analyst **12**, supervisor **13**, officer **14**, admin **15** | In force now · *tab* | yes | yes | yes | yes |
| analyst **13**, supervisor **14**, officer **15**, admin **16** | Definitions · *tab* | yes | yes | yes | yes |
| analyst **14**, supervisor **15**, officer **16**, admin **17** | Tuning · *tab* | yes | yes | yes | yes |
| analyst **15**, supervisor **16**, officer **17**, admin **18** | Approvals · *tab* | yes | yes | yes | yes |
| analyst **16**, supervisor **17**, officer **18**, admin **20** | Expand row (×13 rows) · *button* | yes | yes | yes | yes |
| admin **19** | Create a rule · *button* | — | — | — | yes |
| admin **22** | Disable rule R (×13 rows) · *switch* | — | — | — | yes |
| admin **23** | Retune (×13 rows) · *button* | — | — | — | yes |

### Rule catalogue · Tuning - রুল তালিকা · টিউনিং

`/rules` · tab **Tuning**

**বাংলা:** বিশ্লেষকের সিদ্ধান্ত থেকে সীমা শেখা।

**English:** Recommendations derived from dispositions. Everyone may read them; only an administrator may generate a new set, and applying one goes through the same approval path as any other change.

![Rule catalogue · Tuning, as the analyst role sees it](docs/images/console/rules-tuning--analyst.png)

*Rule catalogue · Tuning — the analyst view.*

![Rule catalogue · Tuning, as the admin role sees it](docs/images/console/rules-tuning--admin.png)

*Rule catalogue · Tuning — the admin view.*

| In the picture | Control | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| analyst **12**, supervisor **13**, officer **14**, admin **15** | In force now · *tab* | yes | yes | yes | yes |
| analyst **13**, supervisor **14**, officer **15**, admin **16** | Definitions · *tab* | yes | yes | yes | yes |
| analyst **14**, supervisor **15**, officer **16**, admin **17** | Tuning · *tab* | yes | yes | yes | yes |
| analyst **15**, supervisor **16**, officer **17**, admin **18** | Approvals · *tab* | yes | yes | yes | yes |
| analyst **16**, supervisor **17**, officer **18**, admin **20** | Expand row (×13 rows) · *button* | yes | yes | yes | yes |
| admin **19** | Generate recommendations · *button* | — | — | — | yes |

### Rule catalogue · Approvals - রুল তালিকা · অনুমোদন

`/rules` · tab **Approvals**

**বাংলা:** দ্বিতীয় মানুষের অপেক্ষায় থাকা পরিবর্তনগুলো — এখানেই maker-checker চোখে পড়ে।

**English:** The maker-checker queue, and the clearest picture in this chapter. The seeded proposal was made by the administrator, so the administrator's own view offers no Approve button at all — it reads *Awaiting someone else*. A compliance officer, who did not make it, gets Approve and Reject.

![Rule catalogue · Approvals, as the analyst role sees it](docs/images/console/rules-approvals--analyst.png)

*Rule catalogue · Approvals — the analyst view.*

![Rule catalogue · Approvals, as the officer role sees it](docs/images/console/rules-approvals--compliance_officer.png)

*Rule catalogue · Approvals — the officer view.*

![Rule catalogue · Approvals, as the admin role sees it](docs/images/console/rules-approvals--admin.png)

*Rule catalogue · Approvals — the admin view.*

| In the picture | Control | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| analyst **12**, supervisor **13**, officer **14**, admin **15** | In force now · *tab* | yes | yes | yes | yes |
| analyst **13**, supervisor **14**, officer **15**, admin **16** | Definitions · *tab* | yes | yes | yes | yes |
| analyst **14**, supervisor **15**, officer **16**, admin **17** | Tuning · *tab* | yes | yes | yes | yes |
| analyst **15**, supervisor **16**, officer **17**, admin **18** | Approvals · *tab* | yes | yes | yes | yes |
| analyst **16**, supervisor **17**, officer **18**, admin **19** | Expand row · *button* | yes | yes | yes | yes |
| officer **19** | Approve · *button* | — | — | yes | — |
| officer **20** | Reject · *button* | — | — | yes | — |
| admin **20** | Awaiting someone else · *button* | — | — | — | grey |

> This is the one screen where the **administrator sees less than a compliance officer**, and it is not an accident: the database `CHECK` in [§6.3](#63-how-it-is-enforced---কীভাবে-কার্যকর-হয়) refuses an approver who is the proposer, whatever their rank. The interface shows that rule rather than letting someone press a button that the database would reject.

### Watchlists · Lists - ওয়াচলিস্ট · তালিকাসমূহ

`/watchlists`

**বাংলা:** কোন তালিকা আছে, কোনটা চালু।

**English:** The lists themselves. Everybody reads them and their versions; a compliance officer may switch one on or off, and only an administrator may register a new list or upload a version to it.

![Watchlists · Lists, as the analyst role sees it](docs/images/console/watchlists-lists--analyst.png)

*Watchlists · Lists — the analyst view.*

![Watchlists · Lists, as the officer role sees it](docs/images/console/watchlists-lists--compliance_officer.png)

*Watchlists · Lists — the officer view.*

![Watchlists · Lists, as the admin role sees it](docs/images/console/watchlists-lists--admin.png)

*Watchlists · Lists — the admin view.*

| In the picture | Control | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| analyst **12**, supervisor **13**, officer **14**, admin **15** | Lists · *tab* | yes | yes | yes | yes |
| analyst **13**, supervisor **14**, officer **15**, admin **16** | Test a name · *tab* | yes | yes | yes | yes |
| analyst **14**, supervisor **15**, officer **16**, admin **17** | Exemptions · *tab* | yes | yes | yes | yes |
| analyst **16**, supervisor **17**, officer **19**, admin **21** | Versions · *button* | yes | yes | yes | yes |
| officer **18**, admin **20** | Disable the DEMO-SDN list · *switch* | — | — | yes | yes |
| admin **18** | Register a list · *button* | — | — | — | yes |
| admin **22** | Upload · *button* | — | — | — | yes |

### Watchlists · Test a name - ওয়াচলিস্ট · নাম যাচাই

`/watchlists` · tab **Test a name**

**বাংলা:** একটা নাম ঠুকে দেখা — কে মেলে, কত স্কোরে।

**English:** Score one name against the active lists. Identical for all four roles: it writes nothing, and an analyst asking "would this customer have matched?" is ordinary casework.

![Watchlists · Test a name, as the analyst role sees it](docs/images/console/watchlists-name-test--analyst.png)

*Watchlists · Test a name — the analyst view.*

| In the picture | Control | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| analyst **12**, supervisor **13**, officer **14**, admin **15** | Lists · *tab* | yes | yes | yes | yes |
| analyst **13**, supervisor **14**, officer **15**, admin **16** | Test a name · *tab* | yes | yes | yes | yes |
| analyst **14**, supervisor **15**, officer **16**, admin **17** | Exemptions · *tab* | yes | yes | yes | yes |
| analyst **16**, supervisor **17**, officer **18**, admin **19** | Screen this name · *button* | yes | yes | yes | yes |

### Watchlists · Exemptions - ওয়াচলিস্ট · অব্যাহতি

`/watchlists` · tab **Exemptions**

**বাংলা:** একজন গ্রাহককে একটা নামের সঙ্গে না-মেলানোর অনুরোধ, আর তার অনুমোদন।

**English:** Exemptions: a case worker argues that a customer is not the listed person, and somebody senior accepts or refuses the argument. The request stays inactive until then, so the match keeps alerting in the meantime.

![Watchlists · Exemptions, as the analyst role sees it](docs/images/console/watchlists-exemptions--analyst.png)

*Watchlists · Exemptions — the analyst view.*

![Watchlists · Exemptions, as the officer role sees it](docs/images/console/watchlists-exemptions--compliance_officer.png)

*Watchlists · Exemptions — the officer view.*

| In the picture | Control | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| analyst **12**, supervisor **13**, officer **14**, admin **15** | Lists · *tab* | yes | yes | yes | yes |
| analyst **13**, supervisor **14**, officer **15**, admin **16** | Test a name · *tab* | yes | yes | yes | yes |
| analyst **14**, supervisor **15**, officer **16**, admin **17** | Exemptions · *tab* | yes | yes | yes | yes |
| officer **17**, admin **18** | Approve · *button* | — | — | yes | yes |

### Filings · Register - ফাইলিং · নথিপত্র

`/filings`

**বাংলা:** সব CTR/STR নথি ও তাদের অবস্থা।

**English:** Every filing and its state. An analyst drafts; only a compliance officer gets the Review control that leads to approving, rejecting or transmitting one.

![Filings · Register, as the analyst role sees it](docs/images/console/filings-register--analyst.png)

*Filings · Register — the analyst view.*

![Filings · Register, as the officer role sees it](docs/images/console/filings-register--compliance_officer.png)

*Filings · Register — the officer view.*

| In the picture | Control | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| analyst **12**, supervisor **13**, officer **14**, admin **15** | Filings · *tab* | yes | yes | yes | yes |
| analyst **13**, supervisor **14**, officer **15**, admin **16** | Awaiting response · *tab* | yes | yes | yes | yes |
| analyst **14**, supervisor **15**, officer **16**, admin **17** | Export templates · *tab* | yes | yes | yes | yes |
| analyst **15**, supervisor **16**, officer **17**, admin **18** | Any (×2 rows) · *select* | yes | yes | yes | yes |
| analyst **18**, supervisor **19**, officer **20**, admin **21** | Draft a filing · *button* | yes | yes | yes | yes |
| analyst **21**, supervisor **22**, officer **23**, admin **24** | Open (×4 rows) · *button* | yes | yes | yes | yes |
| analyst **25**, supervisor **26**, officer **28**, admin **29** | unnamed icon button (×2 rows) · *button* | grey | grey | grey | grey |
| officer **24**, admin **25** | Review · *button* | — | — | yes | yes |

### Filings · Outstanding - ফাইলিং · বকেয়া

`/filings` · tab **Outstanding**

**বাংলা:** যে অ্যালার্টগুলোর নথি এখনো তৈরি হয়নি।

**English:** Alerts that owe a filing and have not got one. Same split as the register: drafting is open, reviewing is not.

![Filings · Outstanding, as the analyst role sees it](docs/images/console/filings-outstanding--analyst.png)

*Filings · Outstanding — the analyst view.*

![Filings · Outstanding, as the officer role sees it](docs/images/console/filings-outstanding--compliance_officer.png)

*Filings · Outstanding — the officer view.*

| In the picture | Control | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| analyst **12**, supervisor **13**, officer **14**, admin **15** | Filings · *tab* | yes | yes | yes | yes |
| analyst **13**, supervisor **14**, officer **15**, admin **16** | Awaiting response · *tab* | yes | yes | yes | yes |
| analyst **14**, supervisor **15**, officer **16**, admin **17** | Export templates · *tab* | yes | yes | yes | yes |
| analyst **15**, supervisor **16**, officer **17**, admin **18** | Any (×2 rows) · *select* | yes | yes | yes | yes |
| analyst **18**, supervisor **19**, officer **20**, admin **21** | Draft a filing · *button* | yes | yes | yes | yes |
| analyst **21**, supervisor **22**, officer **23**, admin **24** | Open (×4 rows) · *button* | yes | yes | yes | yes |
| analyst **25**, supervisor **26**, officer **28**, admin **29** | unnamed icon button (×2 rows) · *button* | grey | grey | grey | grey |
| officer **24**, admin **25** | Review · *button* | — | — | yes | yes |

### Filings · Export templates - ফাইলিং · রপ্তানির ছক

`/filings` · tab **Export templates**

**বাংলা:** কোন ঘর কোথায় বসবে — রপ্তানির ছক।

**English:** The export templates. Everyone may read a mapping and its versions; a compliance officer may put a version in force; only an administrator may register a template or edit a mapping.

![Filings · Export templates, as the analyst role sees it](docs/images/console/filings-templates--analyst.png)

*Filings · Export templates — the analyst view.*

![Filings · Export templates, as the officer role sees it](docs/images/console/filings-templates--compliance_officer.png)

*Filings · Export templates — the officer view.*

![Filings · Export templates, as the admin role sees it](docs/images/console/filings-templates--admin.png)

*Filings · Export templates — the admin view.*

| In the picture | Control | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| analyst **12**, supervisor **13**, officer **14**, admin **15** | Filings · *tab* | yes | yes | yes | yes |
| analyst **13**, supervisor **14**, officer **15**, admin **16** | Awaiting response · *tab* | yes | yes | yes | yes |
| analyst **14**, supervisor **15**, officer **16**, admin **17** | Export templates · *tab* | yes | yes | yes | yes |
| analyst **16**, supervisor **17**, officer **19**, admin **21** | Versions (×6 rows) · *button* | yes | yes | yes | yes |
| analyst **17**, supervisor **18**, officer **20** | View mapping (×6 rows) · *button* | yes | yes | yes | — |
| officer **18**, admin **20** | Disable the CTR-XML template · *switch* | — | — | yes | yes |
| officer **21**, admin **23** | Disable the CTR-CSV template · *switch* | — | — | yes | yes |
| officer **22**, admin **24** | Disable the CTR-PDF template · *switch* | — | — | yes | yes |
| officer **23**, admin **25** | Disable the STR-XML template · *switch* | — | — | yes | yes |
| officer **24**, admin **26** | Disable the STR-CSV template · *switch* | — | — | yes | yes |
| officer **25**, admin **27** | Disable the STR-PDF template · *switch* | — | — | yes | yes |
| admin **18** | Register template · *button* | — | — | — | yes |
| admin **22** | Edit mapping (×6 rows) · *button* | — | — | — | yes |

### Screen a batch - ব্যাচ screening

`/screening`

**বাংলা:** একটা ব্যাচ ঠুকে দিয়ে ইঞ্জিন চালানো।

**English:** Paste a batch and run the engine. Identical for all four roles, and the deterministic path writes nothing: it is the fastest way to show that the same input gives the same alerts.

![Screen a batch, as the analyst role sees it](docs/images/console/screening--analyst.png)

*Screen a batch — the analyst view.*

| In the picture | Control | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| analyst **12**, supervisor **13**, officer **14**, admin **15** | Cash deposits · *button* | yes | yes | yes | yes |
| analyst **13**, supervisor **14**, officer **15**, admin **16** | Circular transfers · *button* | yes | yes | yes | yes |
| analyst **14**, supervisor **15**, officer **16**, admin **17** | Transaction batch as JSON · *field* | yes | yes | yes | yes |
| analyst **15**, supervisor **16**, officer **17**, admin **18** | Run rules only · *button* | yes | yes | yes | yes |
| analyst **16**, supervisor **17**, officer **18**, admin **19** | Run full pipeline · *button* | yes | yes | yes | yes |

### Notifications · Destinations - নোটিফিকেশন · গন্তব্য

`/notifications`

**বাংলা:** কোথায় খবর যাবে। বিশ্লেষক ও তত্ত্বাবধায়ক এই পর্দাই পান না।

**English:** Where notifications go. The route itself is closed below compliance officer, so an analyst or a supervisor typing the address gets the refusal panel rather than a blank screen. An officer reads the destinations; only an administrator may add one, edit one, test one or switch it on.

> **Refused outright / একেবারে বন্ধ:** analyst, supervisor. **বাংলা:** ঠিকানা লিখে ঢুকলেও
> পর্দার বদলে *"Not permitted"* প্যানেল দেখায়, ফাঁকা পর্দা নয় — কার কাছে যেতে হবে
> সেটা বলা থাকে।

![Notifications · Destinations, as the analyst role sees it](docs/images/console/notifications-channels--analyst.png)

*Notifications · Destinations — the analyst view.*

![Notifications · Destinations, as the officer role sees it](docs/images/console/notifications-channels--compliance_officer.png)

*Notifications · Destinations — the officer view.*

![Notifications · Destinations, as the admin role sees it](docs/images/console/notifications-channels--admin.png)

*Notifications · Destinations — the admin view.*

| In the picture | Control | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| officer **14**, admin **15** | Destinations · *tab* | — | — | yes | yes |
| officer **15**, admin **16** | Outbox · *tab* | — | — | yes | yes |
| admin **17** | Add a destination · *button* | — | — | — | yes |
| admin **18** | Disable the Demo mailbox (MailHog) destination · *switch* | — | — | — | yes |
| admin **19** | Send a test · *button* | — | — | — | yes |
| admin **20** | Edit · *button* | — | — | — | yes |

### Notifications · Outbox - নোটিফিকেশন · আউটবক্স

`/notifications` · tab **Outbox**

**বাংলা:** কী পাঠানো হলো, কী আটকে গেল।

**English:** What was sent and what failed. Same closed route; the retry control appears for an administrator only once a delivery has actually failed, so the seeded demo — where both deliveries succeeded — does not show it.

> **Refused outright / একেবারে বন্ধ:** analyst, supervisor. **বাংলা:** ঠিকানা লিখে ঢুকলেও
> পর্দার বদলে *"Not permitted"* প্যানেল দেখায়, ফাঁকা পর্দা নয় — কার কাছে যেতে হবে
> সেটা বলা থাকে।

![Notifications · Outbox, as the analyst role sees it](docs/images/console/notifications-outbox--analyst.png)

*Notifications · Outbox — the analyst view.*

![Notifications · Outbox, as the officer role sees it](docs/images/console/notifications-outbox--compliance_officer.png)

*Notifications · Outbox — the officer view.*

| In the picture | Control | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| officer **14**, admin **15** | Destinations · *tab* | — | — | yes | yes |
| officer **15**, admin **16** | Outbox · *tab* | — | — | yes | yes |
| officer **16**, admin **17** | unnamed icon button (×2 rows) · *button* | — | — | grey | grey |

### Audit trail - অডিট ট্রেইল

`/audit`

**বাংলা:** কে কী করেছে, আর শিকল অক্ষত কি না। চারটি ভূমিকাই আলাদা দেখে।

**English:** The audit trail, and the only screen where all four roles see something different. An analyst is refused outright — the people being audited do not read the audit. A supervisor reads it and may verify the hash chain. A compliance officer additionally verifies and exports the signed checkpoints. Only an administrator may sign the head on demand.

> **Refused outright / একেবারে বন্ধ:** analyst. **বাংলা:** ঠিকানা লিখে ঢুকলেও
> পর্দার বদলে *"Not permitted"* প্যানেল দেখায়, ফাঁকা পর্দা নয় — কার কাছে যেতে হবে
> সেটা বলা থাকে।

![Audit trail, as the analyst role sees it](docs/images/console/audit--analyst.png)

*Audit trail — the analyst view.*

![Audit trail, as the supervisor role sees it](docs/images/console/audit--supervisor.png)

*Audit trail — the supervisor view.*

![Audit trail, as the officer role sees it](docs/images/console/audit--compliance_officer.png)

*Audit trail — the officer view.*

![Audit trail, as the admin role sees it](docs/images/console/audit--admin.png)

*Audit trail — the admin view.*

| In the picture | Control | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| supervisor **13**, officer **14**, admin **15** | Verify the chain · *button* | — | grey | yes | yes |
| supervisor **14**, officer **17**, admin **19** | Filter by action · *select* | — | yes | yes | yes |
| supervisor **15**, officer **18**, admin **20** | Filter by entity id (an alert, a filing, a user) · *field* | — | yes | yes | yes |
| supervisor **16**, officer **19**, admin **21** | Expand row (×25 rows) · *button* | — | yes | yes | yes |
| supervisor **18**, officer **21**, admin **23** | unnamed icon button · *button* | — | yes | yes | yes |
| officer **15**, admin **16** | Export · *button* | — | — | yes | yes |
| officer **16**, admin **17** | Verify checkpoints · *button* | — | — | yes | yes |
| admin **18** | Sign now · *button* | — | — | — | grey |

### Users and roles - ব্যবহারকারী ও ভূমিকা

`/users`

**বাংলা:** অ্যাকাউন্ট, ভূমিকা, পাসওয়ার্ড রিসেট — শুধু প্রশাসক।

**English:** Accounts and roles. Closed below administrator at the route, so everybody else gets the refusal panel. Every row carries edit, deactivate and password-reset controls, which is why the administrator's capture has so many more numbers than any other screen.

> **Refused outright / একেবারে বন্ধ:** analyst, supervisor, officer. **বাংলা:** ঠিকানা লিখে ঢুকলেও
> পর্দার বদলে *"Not permitted"* প্যানেল দেখায়, ফাঁকা পর্দা নয় — কার কাছে যেতে হবে
> সেটা বলা থাকে।

![Users and roles, as the analyst role sees it](docs/images/console/users--analyst.png)

*Users and roles — the analyst view.*

![Users and roles, as the admin role sees it](docs/images/console/users--admin.png)

*Users and roles — the admin view.*

| In the picture | Control | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| admin **15** | Create user · *button* | — | — | — | yes |
| admin **16** | Search users by name or email · *field* | — | — | — | yes |
| admin **18** | Any role · *select* | — | — | — | yes |
| admin **19** | Any status · *select* | — | — | — | yes |
| admin **20** | Reload the user directory · *button* | — | — | — | yes |
| admin **21** | Edit Demo Admin · *button* | — | — | — | yes |
| admin **22** | Reset the password for Demo Admin · *button* | — | — | — | yes |
| admin **23** | Deactivate Demo Admin · *button* | — | — | — | grey |
| admin **24** | Edit Demo Compliance Officer · *button* | — | — | — | yes |
| admin **25** | Reset the password for Demo Compliance Officer · *button* | — | — | — | yes |
| admin **26** | Deactivate Demo Compliance Officer · *button* | — | — | — | yes |
| admin **27** | Edit Contract Check Renamed (×3 rows) · *button* | — | — | — | yes |
| admin **28** | Reset the password for Contract Check Renamed (×3 rows) · *button* | — | — | — | yes |
| admin **29** | Reactivate Contract Check Renamed (×2 rows) · *button* | — | — | — | yes |
| admin **30** | Deactivate Contract Check Renamed · *button* | — | — | — | yes |
| admin **31** | Edit Demo Supervisor · *button* | — | — | — | yes |
| admin **32** | Reset the password for Demo Supervisor · *button* | — | — | — | yes |
| admin **33** | Deactivate Demo Supervisor · *button* | — | — | — | yes |
| admin **34** | Edit Demo Analyst · *button* | — | — | — | yes |
| admin **35** | Reset the password for Demo Analyst · *button* | — | — | — | yes |
| admin **36** | Deactivate Demo Analyst · *button* | — | — | — | yes |
| admin **37** | Edit Timing Probe · *button* | — | — | — | yes |
| admin **38** | Reset the password for Timing Probe · *button* | — | — | — | yes |
| admin **39** | Reactivate Timing Probe · *button* | — | — | — | yes |
| admin **40** | unnamed icon button (×2 rows) · *button* | — | — | — | grey |

### Synthetic run - সিনথেটিক রান

`/demo`

**বাংলা:** নতুন করে ডেটা বানিয়ে ইঞ্জিন চালানো — উপস্থাপনার জন্য।

**English:** Generate a fresh synthetic portfolio and screen it. Identical for all four roles; it is a demonstration aid, and what it writes is fabricated data that the banner above it declares.

![Synthetic run, as the analyst role sees it](docs/images/console/demo--analyst.png)

*Synthetic run — the analyst view.*

| In the picture | Control | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| analyst **12**, supervisor **13**, officer **14**, admin **15** | unnamed icon button (×2 rows) · *switch* | yes | yes | yes | yes |
| analyst **13**, supervisor **14**, officer **15**, admin **16** | Generate and screen · *button* | yes | yes | yes | yes |

### Change password - পাসওয়ার্ড বদল

`/change-password`

**বাংলা:** নিজের পাসওয়ার্ড বদল — সবাই পারেন, নিজেরটাই।

**English:** Everybody, for their own account only. Reachable while a temporary password is in force, which is the one state where no other screen is.

![Change password, as the analyst role sees it](docs/images/console/change-password--analyst.png)

*Change password — the analyst view.*

| In the picture | Control | analyst | supervisor | officer | admin |
|---|---|:-:|:-:|:-:|:-:|
| **1** | unnamed icon button (×3 rows) · *field* | yes | yes | yes | yes |
| **2** | Change password · *button* | yes | yes | yes | yes |
| **3** | Back to the dashboard · *button* | yes | yes | yes | yes |

# 7. The Features in Detail - প্রতিটি ফিচার বিস্তারিত

**বাংলা:** এই অধ্যায়ে প্রতিটি ফিচার আলাদা করে ব্যাখ্যা করা — কী সমস্যার জন্য
বানানো, কোন সিদ্ধান্তগুলো নেওয়া হয়েছে, কী মাপা হয়েছে, আর **কী করে না**। দশটা
ফিচারই একই ছাঁচে লেখা, তাই যেকোনো একটা পড়লেই বাকিগুলোর গঠন চেনা হয়ে যায়।

**English:** One chapter per feature, each in the same shape: the problem it
exists for, the decisions taken and what each one cost, what was measured,
and what it deliberately does not do. These were a continuation of
[§6](#6-roles-and-permissions---rbac---কে-কী-করতে-পারবে) while there were
only one or two of them; they are a section of their own now because eleven
feature chapters are not a footnote to a chapter about roles — somebody
looking for how filing export works would never think to look under "Roles
and Permissions".

Every one of them is governed by the roles in §6, so the two sections are
read in that order rather than independently.

| # | Feature | What it answers | বাংলা |
|---|---|---|---|
| 7.1 | [User administration](#71-user-administration---ব্যবহারকারী-ব্যবস্থাপনা) | Who may use the system at all | ব্যবহারকারী ব্যবস্থাপনা |
| 7.2 | [Rule administration](#72-rule-administration---রুল-ব্যবস্থাপনা) | Changing a threshold without a deployment | রুল ব্যবস্থাপনা |
| 7.3 | [Sanctions and watchlist screening](#73-sanctions-and-watchlist-screening---নিষেধাজ্ঞা-তালিকায়-নাম-মেলানো) | Is this name on a list? | নিষেধাজ্ঞা তালিকায় নাম মেলানো |
| 7.4 | [Filing export](#74-filing-export---ctr-ও-str-নথি-তৈরি) | Producing the document a regulator receives | CTR ও STR নথি তৈরি |
| 7.5 | [Observability](#75-observability---মেট্রিক-ড্যাশবোর্ড-ও-alert-নিয়ম) | How would you know it stopped working? | মেট্রিক, ড্যাশবোর্ড ও alert নিয়ম |
| 7.6 | [Counterparty network detection](#76-counterparty-network-detection---লেনদেনের-জাল-থেকে-ধরা) | Layering spread across accounts | লেনদেনের জাল থেকে ধরা |
| 7.7 | [Threshold tuning](#77-threshold-tuning-from-analyst-dispositions---বিশ্লেষকের-সিদ্ধান্ত-থেকে-সীমা-শেখা) | Learning from the analysts' own verdicts | বিশ্লেষকের সিদ্ধান্ত থেকে সীমা শেখা |
| 7.8 | [Notification delivery](#78-notification-delivery---সিদ্ধান্ত-মানুষের-কাছে-পৌঁছানো) | Getting a decision to the person responsible | সিদ্ধান্ত মানুষের কাছে পৌঁছানো |
| 7.9 | [The case file](#79-the-case-file---সিদ্ধান্তের-আশেপাশের-নথি) | The work around a decision | সিদ্ধান্তের আশেপাশের নথি |
| 7.10 | [Regulator acknowledgement](#710-regulator-acknowledgement---পাঠানোর-পরে-কী-হলো) | What happened after it was sent | পাঠানোর পরে কী হলো |
| 7.11 | [Audit head anchoring](#711-audit-head-anchoring---audit-শিকলের-মাথায়-সই) | Proving the audit chain was not rewritten from inside the database | audit শিকলের মাথায় সই |

## 7.1 User administration - ব্যবহারকারী ব্যবস্থাপনা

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
| The screen<br>**পর্দা** | [UserAdminPage.tsx](frontend/src/features/users/UserAdminPage.tsx) |
| Its hooks, one per endpoint<br>**প্রতি এন্ডপয়েন্টে একটা hook** | [users.queries.ts](frontend/src/features/users/api/users.queries.ts) |
| The one-time password handover<br>**একবার-দেখানো পাসওয়ার্ড** | [TemporaryPasswordModal.tsx](frontend/src/features/users/components/TemporaryPasswordModal.tsx) |
| Self-service rotation<br>**নিজের পাসওয়ার্ড বদলানো** | [ChangePasswordPage.tsx](frontend/src/features/auth/ChangePasswordPage.tsx) |
| Frontend tests<br>**frontend টেস্ট** | [UserAdminPage.test.tsx](frontend/src/features/users/UserAdminPage.test.tsx) — 4 cases, [ChangePasswordPage.test.tsx](frontend/src/features/auth/ChangePasswordPage.test.tsx) — 5 cases |

### The screens - পর্দাগুলো

**বাংলা:** নয়টা এন্ডপয়েন্টের প্রতিটাই এখন কনসোল থেকে চালানো যায় — API ছাড়া,
curl ছাড়া। একটা জিনিস ইচ্ছা করে নেই: **মুছে ফেলার বোতাম**, কারণ backend-এ
মুছে ফেলার কোনো পথই নেই।

**English:** All nine endpoints are reachable from the console; none of them
needs curl. What the screen deliberately does not have is a delete button,
because the backend has no delete.

| Screen / পর্দা | Route / পথ | Who / কারা | What it does / কী করে |
|---|---|---|---|
| Users and roles<br>**ব্যবহারকারী ও পদ** | `/users` | `admin` | List with role, status and name filters, server-paged; create; rename; change role; deactivate; reactivate; reset password; unlock<br>**বাংলা:** ছাঁকা তালিকা, নতুন অ্যাকাউন্ট, নাম ও পদ বদল, নিষ্ক্রিয়-সক্রিয়, পাসওয়ার্ড রিসেট, তালা খোলা |
| Change password<br>**পাসওয়ার্ড বদলানো** | `/change-password` | any<br>**যে কেউ** | Self-service rotation. Shown *without* the sidebar, because a forced rotation has nowhere else to go<br>**বাংলা:** নিজের পাসওয়ার্ড বসানো। sidebar ছাড়া দেখানো হয় — বাধ্যতামূলক অবস্থায় যাওয়ার আর কোনো জায়গা নেই |
| Screen a batch<br>**ব্যাচ যাচাই** | `/screening` | `analyst`+ | Paste a JSON batch and run it, rules-only or full pipeline<br>**বাংলা:** JSON ব্যাচ বসিয়ে চালানো — শুধু রুল, বা পুরো পাইপলাইন |

**বাংলা — জোর করে পাসওয়ার্ড বদলানোর পথটা:** অস্থায়ী পাসওয়ার্ড নিয়ে লগইন করলে
router আর কোথাও যেতে দেয় না — সরাসরি `/change-password`-এ পাঠায়। এটা শুধু
ভদ্রতা নয়: sidebar-এর প্রতিটা লিংক ওই অবস্থায় 403 ফেরত দিত, তাই লুকানোটাই
সৎ আচরণ। পাসওয়ার্ড বদলানো সফল হলে **সেশন শেষ** — কারণ সার্ভার ওই মুহূর্তের
আগে তৈরি সব টোকেন বাতিল করে দেয়, এই পাতার টোকেনসহ।

**English:** A session holding a temporary password is redirected to
`/change-password` and cannot leave it. That is not politeness — every
sidebar link would return a 403 in that state. On success the session ends,
because the server stops honouring every token minted before the change,
including the one this page holds. The screen says so rather than carrying
on and failing a request at a time.

## 7.2 Rule administration - রুল ব্যবস্থাপনা

> **আপনার প্রশ্ন / Your question:** *"http://localhost:5173/rules — ei rules to
> CRUD houya uchit, and only admin eta korte parar kotha."*

**বাংলা:** ডিটেকশন রুলগুলো আগে শুধু `.env`-এ বসানো সংখ্যা দিয়ে চলত — মানে
থ্রেশহোল্ড বদলাতে হলে ফাইল বদলে কন্টেইনার রিস্টার্ট। এখন রুলগুলো **কনসোল থেকেই**
তৈরি, বদল, চালু ও বন্ধ করা যায়, আর প্রতিটা বদলের পেছনে থাকে **কে, কখন, কেন,
কোন যাচাইয়ে পাস করে** — পুরো হিসাব।

**English:** All eleven rules are administrable from `/rules`: an admin
instantiates a template with its own parameters, every change is versioned,
and nothing reaches production until a generated check suite passes.

### Why templates and parameters, not rule code in the database - কেন কোড নয়, প্যারামিটার

**বাংলা:** স্বাভাবিক প্রশ্নটা ছিল — "ডেটাবেস থেকেই পুরো নতুন রুল লেখা যায় না?
নতুন রুল ঢুকলে তার টেস্টগুলোও আপনাআপনি তৈরি হবে?" উত্তর: **আংশিকভাবে যায়, আর
যতটুকু যায় ততটুকুই করা হয়েছে।** যেটা করা হয়নি তা ইচ্ছাকৃত।

ডেটাবেসে রুলের **লজিক** রাখা মানে ডেটাবেসে কোড রাখা। তখন যে জিনিসগুলো হারায়:

| Lost if logic lives in the DB / কোড DB-তে রাখলে যা হারায় | Why it matters / কেন |
|---|---|
| Code review<br>**রিভিউ** | A rule that decides whether a filing is raised never passes a second pair of eyes<br>**বাংলা:** যে রুল ঠিক করে filing উঠবে কি না, সেটা আর কেউ পড়েই দেখে না |
| Unit tests written against the logic<br>**লজিক ধরে লেখা টেস্ট** | Generated tests can only test what the generator already understands<br>**বাংলা:** জেনারেট করা টেস্ট কেবল ততটুকুই পরীক্ষা করতে পারে যতটুকু জেনারেটর নিজে বোঝে |
| A typed, bounded evaluator<br>**টাইপ করা মূল্যায়ক** | An expression language needs its own parser, sandbox and injection story<br>**বাংলা:** এক্সপ্রেশন ভাষা মানে নিজের পার্সার, স্যান্ডবক্স আর injection-এর ঝুঁকি |
| `git log` as the change record<br>**পরিবর্তনের ইতিহাস** | The real history moves into a table nobody diffs<br>**বাংলা:** আসল ইতিহাস এমন টেবিলে চলে যায় যার diff কেউ দেখে না |

**বাংলা — যে ভাগটা করা হয়েছে:** লজিক থাকে কোডে (রিভিউ করা, টেস্ট করা), আর
**প্যারামিটার** থাকে ডেটাবেসে (চালু অবস্থাতেই বদলানো যায়)। অ্যাডমিন একটা
টেমপ্লেট বেছে নিয়ে নিজের সংখ্যা বসান — সেটাই একটা নতুন রুল। আর যেটুকু আপনি
চেয়েছিলেন — "প্রতিটা নতুন রুলের জন্য সব প্রসেস আপনাআপনি তৈরি হবে" — সেটা
**যাচাই-স্যুট জেনারেট করে** দেওয়া হয়েছে: প্রতিটা নতুন রুলের জন্য তার নিজের
সীমানা-টেস্ট, নির্ধারকতা-টেস্ট আর ব্যাকটেস্ট আপনাআপনি তৈরি হয় ও চলে।

**English:** Logic in reviewed, unit-tested code; parameters in the database.
The part of "generate the whole process for each new rule" that is honestly
automatable — conformance, boundary and determinism checks plus a backtest —
is generated per rule and run before activation. The part that is not — the
logic itself — stays in Python.

### The eleven templates and what can be tuned - এগারোটি টেমপ্লেট

**বাংলা:** প্রতিটা প্যারামিটারের সাথে বাঁধা থাকে তার **ধরন**, **সীমা** আর
**দিক** — অর্থাৎ সংখ্যাটা বাড়ালে রুল কড়া হয় না আলগা হয়। ওই "দিক"-টাই পরে ঠিক
করে কোন বদলে অনুমোদন লাগবে।

| Template | Parameters / প্যারামিটার | Bounds / সীমা |
|---|---|---|
| **R001** CTR threshold | `ctr_threshold` (money), `ctr_score` | 1,000 – 1,000,000,000 · 0 – 100 |
| **R002** Structuring | `structuring_window_hours`, `structuring_min_count`, `structuring_band_pct` (ratio), `structuring_score` | 1 – 720 h · 2 – 100 · 0.01 – 0.99 · 0 – 100 |
| **R003** High-risk jurisdiction | `high_risk_countries` (ISO 3166-1 alpha-2 list), `high_risk_score` | list · 0 – 100 |
| **R004** Rapid movement | `rapid_movement_min_credit`, `rapid_movement_outflow_ratio`, `rapid_movement_window_hours`, `rapid_movement_score` | 1,000 – 1e9 · 0.10 – 1.00 · 1 – 168 h · 0 – 100 |
| **R005** Velocity spike | `velocity_max_txn_per_day`, `velocity_score`, `velocity_baseline_window_days`, `velocity_baseline_min_days`, `velocity_baseline_multiplier` | 1 – 10,000 · 0 – 100 · 7 – 365 days · 3 – 90 days · 1.0 – 50.0× |
| **R006** Round amounts | `round_amount_min`, `round_amount_multiple`, `round_amount_min_count`, `round_amount_score` | 1,000 – 1e9 · 100 – 1e9 · 2 – 100 · 0 – 100 |
| **R007** Income mismatch | `income_mismatch_multiplier`, `income_mismatch_score` | 2 – 1,000 × · 0 – 100 |
| **R008** PEP exposure | `pep_activity_floor` (money), `pep_window_hours`, `pep_score` | 1,000 – 1e9 · 1 – 8,760 h · 0 – 100 |
| **R009** Watchlist match | `watchlist_match_threshold` (similarity), `watchlist_strong_match_threshold` (similarity), `watchlist_score`, `watchlist_max_hits` | 0.50 – 1.00 · 0.50 – 1.00 · 0 – 100 · 1 – 50 |
| **R010** Funnel account | `network_window_hours`, `network_min_fan_in`, `network_max_fan_out`, `network_min_flow` (money), `network_outflow_ratio` (ratio), `network_score` | 1 – 720 h · 2 – 1,000 · 1 – 1,000 · 1,000 – 1e9 · 0.10 – 1.00 · 0 – 100 |
| **R011** Circular funds | `network_cycle_max_hops`, `network_cycle_window_hours`, `network_cycle_min_amount` (money), `network_cycle_tolerance` (ratio), `network_cycle_score` | 2 – 6 · 1 – 720 h · 1,000 – 1e9 · 0.00 – 0.50 · 0 – 100 |

**Source:** [rules/base.py](backend/src/screening/rules/base.py)

```python
@dataclass(frozen=True, slots=True)
class ParamSpec:
    name: str
    label: str
    kind: ParamKind              # money | ratio | similarity | integer | hours | country_list
    direction: ParamDirection    # higher_is_looser | lower_is_looser
    minimum: Decimal | None = None
    maximum: Decimal | None = None
```

**বাংলা — কেন `direction` আলাদা করে লেখা:** "থ্রেশহোল্ড বাড়ানো" মানে রুল
**আলগা** করা (কম লেনদেন ধরা পড়বে), কিন্তু "স্কোর বাড়ানো" মানে রুল **কড়া** করা।
দুটোই সংখ্যা বাড়ানো, অথচ ঝুঁকির দিক উল্টো। মানুষকে মনে রাখতে দিলে একদিন ভুল
হবেই — তাই দিকটা স্পেকেই বাঁধা, আর অনুমোদন লাগবে কি না সেটা কোড হিসাব করে।

**English:** Raising a threshold loosens a rule; raising a score tightens it.
Both are "a bigger number". The direction is declared in the spec so the
service computes whether a change needs approval instead of trusting a human
to classify it.

**বাংলা — জমা রাখার রূপ:** টাকার অঙ্ক আর অনুপাত JSON-এ **স্ট্রিং** হিসেবে জমা
হয়, float হিসেবে নয়। কারণ audit-এর hash তৈরি হয় canonical JSON থেকে, আর
`canonical_json` float পেলে সরাসরি `TypeError: float is not canonicalisable`
দেয় — এটা ইচ্ছাকৃত, যাতে `0.1 + 0.2` কখনো hash-এ ঢুকতে না পারে।

**English:** Money and ratios are stored as exact decimal strings, never JSON
floats, because the audit hash is taken over canonical JSON and
`canonical_json` refuses floats outright.

**বাংলা — `similarity` ধরনটা কেন আলাদা:** R009-এর মিলের সীমা দেখতে অনুপাতের
মতোই, কিন্তু `ratio` এখানে `float` — আর ওই সংখ্যাটা alert-এর প্রমাণে ঢোকে।
তাই `similarity` আলাদা ধরন: চার ঘর পর্যন্ত `Decimal`, `0.50`–`1.00`-এর মধ্যে
বাঁধা, আর float পেলে সরাসরি বাতিল। `0.8800` প্রমাণে যেমন লেখা, পর্দায়ও হুবহু
তেমনই দেখায়।

**English:** A match threshold looks like a ratio, but `ratio` is a `float`
in this codebase and this particular number is written into an alert's
evidence. `similarity` is therefore its own kind: a four-place `Decimal`
bounded to `0.50`–`1.00` that refuses a float, so `0.8800` reads the same
in the evidence, in the database and on the screen.

### The blocking pre-activation checks - সক্রিয় করার আগের বাধ্যতামূলক যাচাই

**বাংলা:** এটাই পুরো ফিচারের আসল অংশ। নতুন রুল বা বদলানো প্যারামিটার সরাসরি
প্রোডাকশনে যায় না — আগে তার নিজের জন্য **জেনারেট করা যাচাই-স্যুট** চলে, আর
একটাও ফেল করলে **বদলটা আটকে যায়**। ফল audit এন্ট্রিতে লিখে রাখা হয়, তাই পরে
প্রমাণ করা যায় কোন যাচাইয়ের ভিত্তিতে রুলটা চালু হয়েছিল।

**Source:** [screening/rule_checks.py](backend/src/screening/rule_checks.py)

| Check / যাচাই | What it proves / কী প্রমাণ করে |
|---|---|
| **Metadata**<br>**পরিচয়** | Score within the cap, a regulation reference is present, the rule can describe its own threshold<br>**বাংলা:** স্কোর সীমার ভেতরে, নিয়ন্ত্রক-রেফারেন্স আছে, রুল নিজের থ্রেশহোল্ড নিজে বলতে পারে |
| **Determinism**<br>**নির্ধারকতা** | 40 accounts evaluated twice; the evidence must be canonical-JSON serialisable and **byte-identical** both times<br>**বাংলা:** ৪০টা অ্যাকাউন্ট দুইবার চালানো হয়; দুইবারেই প্রমাণ হুবহু একই বাইট হতে হবে |
| **Boundaries**<br>**সীমানা** | Fires *at* the threshold, silent one minor unit below it<br>**বাংলা:** ঠিক থ্রেশহোল্ডে ধরা পড়বে, তার এক পয়সা নিচে চুপ থাকবে |
| **Backtest**<br>**ব্যাকটেস্ট** | Runs the candidate over a synthetic portfolio and reports the flag rate as an exact decimal<br>**বাংলা:** সিনথেটিক পোর্টফোলিওতে চালিয়ে কত শতাংশ ধরা পড়ল তা দেখায় |

**বাংলা — সীমানা যাচাইটা কীভাবে কাজ করে:** প্রথমে থ্রেশহোল্ডের **দ্বিগুণ** অঙ্ক
দিয়ে দেখা হয় রুলটা আদৌ একটা লেনদেন দিয়ে জাগে কি না। R004 বা R006-এর মতো
প্যাটার্ন-রুল একটা লেনদেনে কখনোই জাগে না — ওদের জন্য এই যাচাই "প্রযোজ্য নয়"
লিখে পাস করে, মিথ্যা ফেল দেয় না। যারা জাগে, তাদের তিন জায়গায় পরীক্ষা করা হয়:
দ্বিগুণে, ঠিক থ্রেশহোল্ডে, আর এক ক্ষুদ্রতম এককে নিচে।

```python
far_above = _probe(rule, resolved, settings, threshold * 2)
if not far_above:
    # a pattern rule: its boundary is covered by the template's own tests
    continue
at = _probe(rule, resolved, settings, threshold)
below = _probe(rule, resolved, settings, threshold - _one_minor_unit())
```

**বাংলা — এটা সত্যিই কিছু ধরে কি?** যাচাই করা হয়েছে উল্টো দিক থেকে: R001-এর
তুলনাটা `>=` থেকে `>` বানিয়ে দিলে যাচাইটা তৎক্ষণাৎ ফেল করে —
*"silent at its own threshold — the comparison excludes the boundary"*। একটা
off-by-one যা প্রতিটা ঠিক-থ্রেশহোল্ড লেনদেন মিস করত, ধরা পড়ে সক্রিয় করার আগেই।

**English:** The boundary probe was verified against a deliberately broken
rule: flipping R001's comparison from `>=` to `>` fails the check immediately.
A pattern rule that cannot fire on a single transaction passes with a stated
reason rather than a false failure.

### Maker-checker applies to disable and loosening only - কখন দুই-চোখ নিয়ম লাগে

**বাংলা:** প্রতিটা বদলে অনুমোদন চাইলে অনুমোদনটা রবার স্ট্যাম্পে পরিণত হয়।
তাই নিয়মটা **ঝুঁকির দিক** ধরে:

| Change / বদল | Effect / ফল |
|---|---|
| Create a rule<br>**নতুন রুল** | Applies once the checks pass — a new rule only adds detection<br>**বাংলা:** যাচাই পাস করলেই চালু — নতুন রুল কেবল বেশি ধরে |
| Tighten (lower a threshold, raise a score)<br>**কড়া করা** | Applies once the checks pass<br>**বাংলা:** যাচাই পাস করলেই চালু |
| Loosen (raise a threshold, drop a country, lower a score)<br>**আলগা করা** | **Staged, awaiting approval**<br>**বাংলা:** **আটকে থাকে, অনুমোদনের অপেক্ষায়** |
| Disable a rule<br>**রুল বন্ধ করা** | **Staged, awaiting approval** — the rule keeps firing meanwhile<br>**বাংলা:** **আটকে থাকে** — ততক্ষণ রুল চলতেই থাকে |
| Delete a rule<br>**রুল মুছে ফেলা** | Not possible at all<br>**বাংলা:** কোনো পথই নেই |

**বাংলা — কে অনুমোদন দিতে পারে:** লেখেন `admin`, অনুমোদন দেন
`compliance_officer` বা তার উপরে — এবং **যিনি চেয়েছেন তিনি নিজে নন**। শেষ
শর্তটা সার্ভিসে তো আছেই, কিন্তু আসল পাহারাটা ডেটাবেসে — `CHECK` constraint
হিসেবে, যেটা কোনো কোডপথই পাশ কাটাতে পারে না। একটা রুলের জন্য একসাথে একটার
বেশি মুলতুবি অনুরোধ থাকতে পারে না; দ্বিতীয়টা **409** পায়। সেটাও কোডে নয়,
`WHERE status = 'pending'` শর্তযুক্ত partial unique index দিয়ে।

**English:** `admin` authors, `compliance_officer`+ approves, and never the
requester — enforced by a database `CHECK`, not by the service alone. One
pending request per rule, enforced by a partial unique index; a second
in-flight change is refused with 409.

### Versioning and as-of replay - সংস্করণ ও as-of রিপ্লে

**বাংলা:** প্রশ্নটা অডিটের: *"১৫ই মার্চ এই অ্যালার্ট কেন উঠেছিল?"* উত্তর দিতে
হলে জানতে হবে **ওই দিন কোন রুলগুলো কোন সংখ্যা নিয়ে চালু ছিল** — আজকেরগুলো নয়।

| Mechanism / ব্যবস্থা | How / কীভাবে |
|---|---|
| Half-open intervals<br>**অর্ধ-খোলা সময়সীমা** | Each version carries `valid_from` and `valid_to`; the live one has `valid_to IS NULL`<br>**বাংলা:** প্রতিটা সংস্করণে শুরু ও শেষ; চালুটার শেষ ফাঁকা |
| Exactly one open version<br>**ঠিক একটাই খোলা** | `uq_rule_versions_one_open`, a partial unique index `WHERE valid_to IS NULL`<br>**বাংলা:** partial unique index — দুইটা খোলা সংস্করণ ঢোকানোই অসম্ভব |
| Resolution at `as_of`<br>**সময় ধরে সমাধান** | `ScreeningService.engine_for(as_of)` builds the engine from the versions in force at that instant<br>**বাংলা:** ওই মুহূর্তে যে সংস্করণগুলো চালু ছিল, সেগুলো দিয়েই ইঞ্জিন বানানো হয় |
| `rule_set_fingerprint`<br>**রুল-সেটের ছাপ** | Every screening run records a SHA-256 over the rule set it actually used<br>**বাংলা:** প্রতিটা রানে কোন রুল-সেট চলেছিল তার hash লেখা থাকে |

**বাংলা:** ফিঙ্গারপ্রিন্টটা না থাকলে রিপ্লে করে একই ফল না পেলে বোঝার উপায়
থাকত না — কোড বদলেছে, না প্যারামিটার বদলেছে, না আসলেই বাগ। এখন দুইটা রানের
ছাপ মিলিয়ে দেখলেই উত্তর পাওয়া যায়।

**English:** Without the fingerprint, a replay that disagrees with the
original gives no way to tell a changed rule set from a real regression.

### The endpoints - এন্ডপয়েন্টগুলো

**Source:** [screening/rule_admin_router.py](backend/src/screening/rule_admin_router.py)

| Method & path | Floor / ন্যূনতম পদ | What it does / কী করে |
|---|---|---|
| `GET /api/v1/rules/definitions` | `analyst` | The stored rules with their current parameter values |
| `GET /api/v1/rules/templates` | `analyst` | The seven templates and every parameter spec |
| `GET /api/v1/rules/{rule_id}/versions` | `analyst` | The version history of one rule |
| `GET /api/v1/rules/change-requests` | `analyst` | The approval queue |
| `POST /api/v1/rules/backtest` | `admin` | Preview the checks without saving anything |
| `POST /api/v1/rules` | `admin` | Create a rule from a template — 201 |
| `PATCH /api/v1/rules/{rule_id}` | `admin` | Change parameters; applied or staged |
| `POST /api/v1/rules/{rule_id}/enabled` | `admin` | Enable now, or stage a disable |
| `POST /api/v1/rules/change-requests/{id}/approve` | `compliance_officer` | Approve and apply |
| `POST /api/v1/rules/change-requests/{id}/reject` | `compliance_officer` | Reject with a reason |

**বাংলা:** `POST /backtest` আলাদা করে রাখার কারণ আছে: অ্যাডমিন সংখ্যাটা
**বসানোর আগেই** দেখতে পান কী হবে — কত শতাংশ ধরা পড়বে, সীমানা ঠিক আছে কি না।
কিছুই সেভ হয় না, কোনো অনুমোদনও লাগে না।

**English:** The backtest route is a dry run: the same checks, the same
report, nothing written.

### The screens - পর্দাগুলো

| Tab / ট্যাব | Who / কারা | What it does / কী করে |
|---|---|---|
| **In force now**<br>**এখন যা চালু** | `analyst`+ | Every rule as it is actually running, with their live thresholds<br>**বাংলা:** এখন যে সংখ্যাগুলো নিয়ে রুল চলছে |
| **Definitions**<br>**সংজ্ঞা** | `admin` | Create from a template, edit parameters, enable, disable, read the version history<br>**বাংলা:** টেমপ্লেট থেকে নতুন রুল, প্যারামিটার বদল, চালু-বন্ধ, ইতিহাস |
| **Approvals**<br>**অনুমোদন** | `compliance_officer`+ | The pending queue with a count badge; approve or reject with a reason<br>**বাংলা:** মুলতুবি অনুরোধের তালিকা, সংখ্যাসহ; কারণ লিখে অনুমোদন বা প্রত্যাখ্যান |

**বাংলা — একটা UX বাগ, সক্রিয় করার পরেই ধরা পড়ল:** antd কেবল **চালু ট্যাবটাই**
মাউন্ট করে, আর সবাই এসে পড়ে "In force now"-তে। ফলে অ্যাডমিন লগইন করে
`/rules`-এ এসে authoring-এর একটা বোতামও দেখতে পেতেন না — ফিচারটা কাজ করছিল,
শুধু **খুঁজে পাওয়া যাচ্ছিল না**। যে নিয়ন্ত্রণ কেউ খুঁজে পায় না, ব্যবহারকারীর
দিক থেকে সেটা না থাকারই সমান। এখন প্রথম ট্যাবেই অ্যাডমিনের জন্য
"Retune these rules" বোতাম থাকে, যা সরাসরি Definitions-এ নিয়ে যায়। দুইটা
টেস্ট এটা পাহারা দেয়: অ্যাডমিন পথটা পান, অ্যানালিস্ট পান না।

**English:** antd mounts only the active tab, and everyone lands on the
catalogue — so an administrator saw no authoring control at all. The feature
worked and could not be found, which from the user's side is the same as not
existing. The first tab now carries an admin-only way through to the
definitions, covered by two tests.

**বাংলা — ফর্মটা কেন নিজে কিছু হিসাব করে:** যে সংখ্যাটা বসানো হচ্ছে সেটা রুল
আলগা করবে কি না, ফর্ম সেটা **সাবমিট করার আগেই** বলে দেয় — "reduces detection,
needs approval"। তুলনাটা স্ট্রিং ধরে করা হয়, `Number()` দিয়ে নয়, কারণ টাকার
অঙ্ক JavaScript-এর float-এ ফেললে পুরো প্রজেক্টের মূল নিয়মটাই ভাঙা হয়।

**English:** The form tells the admin a change will need approval before they
submit it, comparing decimal strings rather than parsing them into
JavaScript numbers.

### Where the code lives - কোড কোথায়

| Concern / বিষয় | File / ফাইল |
|---|---|
| Parameter specs on each template<br>**প্যারামিটার স্পেক** | [rules/base.py](backend/src/screening/rules/base.py) |
| The generated checks<br>**জেনারেট করা যাচাই** | [screening/rule_checks.py](backend/src/screening/rule_checks.py) |
| Invariants, maker-checker, audit writes<br>**নিয়ম ও অডিট** | [screening/rule_service.py](backend/src/screening/rule_service.py) |
| Endpoints<br>**এন্ডপয়েন্ট** | [screening/rule_admin_router.py](backend/src/screening/rule_admin_router.py) |
| Tables, enums, constraints<br>**টেবিল ও শর্ত** | [screening/rule_models.py](backend/src/screening/rule_models.py), [screening/rule_repository.py](backend/src/screening/rule_repository.py) |
| Migration and the seed of R001-R007<br>**মাইগ্রেশন ও বীজ** (R008 in 0006, R009 in 0008, R010 and R011 in 0012) | [0003_rule_definitions.py](backend/alembic/versions/0003_rule_definitions.py) |
| `rule_set_fingerprint` on runs<br>**রানে রুল-সেটের ছাপ** | [0004_run_rule_set_fingerprint.py](backend/alembic/versions/0004_run_rule_set_fingerprint.py) |
| Resolving the rules in force at `as_of`<br>**সময় ধরে ইঞ্জিন** | [screening/service.py](backend/src/screening/service.py), [rules/engine.py](backend/src/screening/rules/engine.py) |
| Tests<br>**টেস্ট** | [test_rule_checks.py](backend/tests/unit/test_rule_checks.py) — 20 cases, [test_rule_admin.py](backend/tests/integration/test_rule_admin.py) — 38 cases, [test_rule_admin_api.py](backend/tests/integration/test_rule_admin_api.py) — 19 cases |
| The screens<br>**পর্দা** | [RulesPage.tsx](frontend/src/features/rules/RulesPage.tsx) and [features/rules/components/](frontend/src/features/rules/components/) |
| Its hooks, one per endpoint<br>**প্রতি এন্ডপয়েন্টে একটা hook** | [rules.queries.ts](frontend/src/features/rules/api/rules.queries.ts) |
| Frontend tests<br>**frontend টেস্ট** | [RulesPage.test.tsx](frontend/src/features/rules/RulesPage.test.tsx) — 10 cases, [rules.validators.test.ts](frontend/src/features/rules/validators/rules.validators.test.ts) — 17 cases |

### What rule administration does not do - যা এই ব্যবস্থা করে না

| Not built / যা নেই | Reason / কারণ |
|---|---|
| **No new rule logic from the UI**<br>**UI থেকে নতুন লজিক লেখা যায় না** | Templates can be parameterised, not invented. A new typology is a reviewed, unit-tested Python class and a pull request<br>**বাংলা:** নতুন ধরনের প্যাটার্ন মানে নতুন কোড, নতুন টেস্ট, নতুন রিভিউ |
| **No delete, only disable**<br>**মুছে ফেলার সুযোগ নেই** | Past alerts name the rule version that raised them. Deleting it leaves them pointing at nothing<br>**বাংলা:** পুরনো অ্যালার্ট কোন সংস্করণে উঠেছিল তা লেখা আছে; মুছলে সেটা শূন্যের দিকে তাকায় |
| **No scheduled activation**<br>**সময় ধরে চালু হওয়া নেই** | An approval applies immediately. A future-dated change would need a scheduler to be as trustworthy as the approval itself<br>**বাংলা:** অনুমোদন সঙ্গে সঙ্গেই কার্যকর; ভবিষ্যতের তারিখ দিতে হলে scheduler-কেও সমান বিশ্বাসযোগ্য হতে হতো |
| **The backtest portfolio is synthetic**<br>**ব্যাকটেস্ট সিনথেটিক ডেটায়** | There is no production history in this repo, so the flag rate indicates sanity, not true alert volume<br>**বাংলা:** এই repo-তে আসল ইতিহাস নেই, তাই হারটা যুক্তিসঙ্গত কি না তা বোঝায় — আসল সংখ্যা নয় |

**বাংলা — কতটা যাচাই হয়েছে:** চালু স্ট্যাকের বিরুদ্ধে **৪১টা যাচাই** চালানো
হয়েছে — পড়া, প্রতিটা পদের সীমা, float ও সীমার বাইরের মান প্রত্যাখ্যান, তৈরি,
কড়া করা, আলগা করা আটকে থাকা, নিজের অনুরোধ নিজে অনুমোদন করতে না পারা, অনুমোদনের
পর সংখ্যা সত্যিই চালু হওয়া, সংস্করণের ধারাবাহিকতা, আর **১৩২ সারির audit চেইন
অক্ষত** থাকা। ৪১টার সবগুলোই পাস।

**English:** Verified end to end against the running stack: 41 checks, all
passing, including the audit chain intact over 132 rows.

## 7.3 Sanctions and watchlist screening - নিষেধাজ্ঞা তালিকায় নাম মেলানো

**বাংলা:** আগে সিস্টেমটা অন্য প্রান্তের **দেশ** দেখত (R003), **নাম** নয়। এখন
নাম মেলানো হয় — আর পুরো ব্যবস্থাটা কনসোল থেকেই চালানো যায়: তালিকা নিবন্ধন,
ফাইল আপলোড, দ্বিতীয় ব্যক্তির অনুমোদনে সেটা চালু, নাম পরীক্ষা, আর "এটা আমার
গ্রাহক নয়" — এই সিদ্ধান্তের নথিভুক্ত ছাড়।

**English:** R003 screened a counterparty's *country*. R009 screens the
*name* — the account holder's and every counterparty's — against lists an
administrator uploads and a second person activates, with the matcher, the
threshold and the evidence shared with the engine rather than reimplemented
beside it.

### The one claim this feature must never make - যে দাবিটা কখনো করা চলবে না

**বাংলা:** "কোনো মিল পাওয়া যায়নি" আর "কোনো তালিকা দেখাই হয়নি" — এই দুটো এক
জিনিস নয়। দ্বিতীয়টাকে প্রথমটা বলে চালানোই এই ধরনের ফিচারের সবচেয়ে বড় বিপদ,
কারণ পর্দায় দুটোই দেখতে একরকম: কোনো alert নেই।

**English:** "No entry matched" and "no list was consulted" are different
results, and reporting the second as the first is the characteristic failure
of a screening deployment: both look identical on every screen — no alerts.
So three things say it out loud instead.

| Where / কোথায় | What it says / কী বলে |
|---|---|
| The rule | R009 returns **no hit at all** when no list is in force at `as_of`, rather than a hit with zero matches<br>**বাংলা:** কোনো তালিকা চালু না থাকলে R009 কিছুই ফেরত দেয় না |
| The lists screen | A banner states how many lists are actually screening, and warns when the answer is none — "an unconsulted list is unknown, not a clean result"<br>**বাংলা:** কয়টা তালিকা সত্যিই স্ক্রিন করছে, পর্দার উপরেই লেখা |
| The list table | A registered list with no activated version reads **"not screening"**, never "v0"<br>**বাংলা:** নিবন্ধিত কিন্তু কোনো সংস্করণ চালু হয়নি — এমন তালিকা লেখা হয় **"not screening"** |

### How two names are compared - দুটো নাম কীভাবে মেলানো হয়

**বাংলা:** বাংলা নাম ইংরেজি বানানে লেখা হলে একই নাম দশ রকম হয়ে যায়। তাই
তুলনাটা ধাপে ধাপে, আর প্রতিটা ধাপের নাম প্রমাণে লেখা থাকে — বিশ্লেষক জানেন
মিলটা কিসের ভিত্তিতে বলা হলো।

**English:** Four bases, decided *before* the score is reported, in order of
how much weight an analyst should put on them. The basis travels into the
evidence, so "0.95" is never shown without saying what kind of 0.95 it is.

| Basis / ভিত্তি | Meaning | Score |
|---|---|---|
| `exact` | The same name once case, accents and punctuation are normalised<br>**বাংলা:** বানান এক, শুধু যতিচিহ্ন/উচ্চারণচিহ্ন আলাদা | `1.0000` |
| `token_set` | The same name parts in a different order — a feed that sends the surname first is not a weaker match<br>**বাংলা:** একই নামের অংশগুলো অন্য ক্রমে | `1.0000` |
| `fuzzy` | Jaro-Winkler, token by token, aligned over the **longer** of the two names<br>**বাংলা:** টোকেন ধরে ধরে Jaro-Winkler, মেলানো হয় **লম্বা** নামটার উপর | aligned |
| `phonetic` | The tokens *sound* alike but the spellings are too far apart to stand on. The weakest basis, and labelled as such on screen<br>**বাংলা:** উচ্চারণ মেলে, বানান নয় — সবচেয়ে দুর্বল ভিত্তি | aligned |

The pipeline, in order:

```
"Mr. Md. Khaled Hüseyin"
  │ normalise_name     NFKD, casefold, punctuation → space
  ▼ "mr md khaled huseyin"          ← hyphen becomes a space, never nothing:
  │ comparison_tokens                 "Al-Qaeda" must stay two tokens
  ▼ ("mohammad", "khaled", "huseyin") ← titles dropped, md/mohd/muhammad folded
  │ phonetic_key (per token)
  ▼ ("mhmd", "khld", "hsn")           ← digraphs folded, vowels dropped after
  │ blocking index by phonetic key      the first character, runs collapsed
  ▼ candidate entries only
  │ token_alignment → jaro_winkler
  ▼ MatchCandidate(score=Decimal("0.9492"), basis=fuzzy, shared_tokens=("mohammad",))
```

**বাংলা — কেন Soundex নয়:** Soundex আর Double Metaphone দুটোই ইংরেজি ও
ইউরোপীয় পদবির জন্য বানানো। ওরা জানে না যে বাংলা নাম লেখার সময় `ph` আর `f`
একই শব্দ। যে ছোট, লিখিত নিয়মটা `constants.py`-তে টেবিল আকারে পড়া যায় — একজন
নিরীক্ষককে সেটা বোঝানো যায়; আমদানি করা black box বোঝানো যায় না।

**English:** The phonetic key is deliberately not Soundex. Both Soundex and
Double Metaphone are tuned for Anglo-European surnames and neither knows that
`ph` and `f` are the same sound in a Bengali transliteration. A short key
whose behaviour can be read off a table in `constants.py` is worth more to an
auditor than an imported black box.

**Why the longer name, not the shorter one:** aligning over the shorter name
would let `"Karim"` score `1.0000` against `"Karim Rahman Chowdhury"`, which
makes every single-token name a universal match. Alignment runs over the
longer name, so unmatched tokens cost score.

**বাংলা:** ছোট নামটার উপর মেলালে `"করিম"` আর `"করিম রহমান চৌধুরী"` পুরোপুরি
মিলে যেত — তখন এক-শব্দের যেকোনো নামই সবার সাথে মেলে। তাই মেলানো হয় **লম্বা**
নামটার উপর, আর না-মেলা অংশ স্কোর কমায়।

### Two thresholds, both administrable - দুটো সীমা, দুটোই বদলানো যায়

| Parameter | Default | What it decides |
|---|---|---|
| `watchlist_match_threshold` | `0.8800` | Below this, nothing is reported at all<br>**বাংলা:** এর নিচে কিছুই জানানো হয় না |
| `watchlist_strong_match_threshold` | `0.9500` | At or above this the hit is described as a strong match in the evidence<br>**বাংলা:** এর উপরে মিলটা প্রমাণে "strong" হিসেবে লেখা হয় |
| `watchlist_score` | `60` | Points contributed — enough on its own to reach **critical**<br>**বাংলা:** একাই **critical** স্তরে তোলার মতো |
| `watchlist_max_hits` | `5` | Hits kept per screened name, so one common name cannot flood an alert<br>**বাংলা:** একটা নামের জন্য সর্বোচ্চ কয়টা মিল রাখা হবে |

A config validator refuses a configuration where the strong threshold sits
below the reporting threshold, because that combination would label every
reported hit "strong" — a control that always fires teaches the analyst to
ignore it.

**বাংলা:** strong-এর সীমা যদি রিপোর্টের সীমার নিচে নামে, তাহলে প্রতিটা মিলই
"strong" হয়ে যেত। যে সতর্কবার্তা সবসময় বাজে, সেটা উপেক্ষা করতেই শেখায় — তাই
কনফিগ যাচাইকারী ওই সাজানোটা সরাসরি বাতিল করে।

### Versions, and why a list is resolved by time - সংস্করণ ও সময়ভিত্তিক নির্বাচন

**বাংলা:** একটা তালিকা স্থির জিনিস নয় — প্রতি সপ্তাহে বদলায়। গত মাসের alert
আজকের তালিকা দিয়ে যাচাই করলে উত্তর মিলবে না, অথচ দুটোই সঠিক। তাই প্রতিটা
সংস্করণের একটা **কার্যকাল** থাকে, আর স্ক্রিনিং যে সময়ের জন্য চলছে সেই সময়ে
কোন সংস্করণ চালু ছিল — সেটাই পড়া হয়।

**English:** A version carries `valid_from`/`valid_to`, and the engine reads
whichever version was in force at the run's `as_of`. Replaying last month's
alert therefore screens last month's list, which is the only way
`verify_alert` can reproduce an `evidence_hash` that names a list version.
A superseded version is never deleted: an alert has to stay able to name the
list that raised it.

```python
# One read per screening run, then the snapshot is passed down as an argument
# — the same discipline as `as_of`. A rule that fetched its own list would be
# a rule whose answer depends on when it ran.
watchlist = await self._watchlist_for(as_of)
hits = engine_for(as_of).screen_account(..., watchlist=watchlist)
```

A database read that fails degrades to `WatchlistSnapshot.empty()` and logs
at **error**, so a broken list query produces a visible silence rather than a
screening run that pretends the list was clean.

**বাংলা:** ডেটাবেস পড়তে না পারলে খালি snapshot ব্যবহার হয় আর লগে **error**
ওঠে — অর্থাৎ ফল হয় "দেখা যায় এমন নীরবতা", "তালিকা পরিষ্কার ছিল" নয়।

### Maker-checker, and where it genuinely binds - দুই-চোখ নিয়ম কোথায় সত্যিই খাটে

| Action / কাজ | Who / কে | Second signature / দ্বিতীয় স্বাক্ষর |
|---|---|---|
| Register a list, upload a version | `admin` | — |
| Activate a version | `compliance_officer`+ | **Yes** — and never the uploader |
| Reject a version | `compliance_officer`+ | **Yes** — and never the uploader |
| Request an exemption | `analyst`+ | — (it is inactive until approved) |
| Approve an exemption | `compliance_officer`+ | **Yes** — and never the requester |
| Revoke an exemption | `compliance_officer`+ | No — revoking only puts a customer back in scope |
| Switch a list out of screening | `compliance_officer`+ | No — see the limitation below |

The uploader-cannot-activate rule is enforced twice: in the service, and
again by a database constraint, because an invariant that exists only in
application code is an invariant one forgotten endpoint can bypass.

**বাংলা:** যিনি আপলোড করেছেন তিনি চালু করতে পারবেন না — এটা দুই জায়গায় বাঁধা:
সার্ভিসে, আর ডেটাবেসের constraint-এ। যে নিয়ম শুধু অ্যাপ্লিকেশন কোডে থাকে,
একটা ভুলে যাওয়া endpoint-ই সেটা পাশ কাটাতে পারে।

**The admitted limitation.** `admin` outranks `compliance_officer` in the
ranked role model, so an administrator can switch a list out of screening
alone. The compensating controls are the mandatory reason, the audit entry
and the banner that immediately reports the list count — not a second
signature. It is stated here and in the service's own docstring rather than
left for a reviewer to find.

**বাংলা — স্বীকৃত সীমাবদ্ধতা:** ভূমিকার ক্রমে `admin` উপরে, তাই একজন
প্রশাসক একাই একটা তালিকা স্ক্রিনিং থেকে সরিয়ে দিতে পারেন। পাল্টা নিয়ন্ত্রণ
হলো বাধ্যতামূলক কারণ, audit এন্ট্রি আর পর্দার উপরের ব্যানার — দ্বিতীয় স্বাক্ষর
নয়। কথাটা এখানে ও কোডের docstring-এ লেখা আছে, রিভিউয়ারের খুঁজে বের করার জন্য
ফেলে রাখা হয়নি।

### Exemptions: discounting a match without hiding it - মিল বাতিল করা, কিন্তু লুকিয়ে নয়

**বাংলা:** একই নামের মানুষ অনেক — তাই কোনো মিল সত্যিই ভুল হতে পারে। কিন্তু
"এটা আমার গ্রাহক নয়" বলাটা একজনের সিদ্ধান্ত হতে পারে না, আর সেটা চিরস্থায়ীও
হতে পারে না।

**English:** An exemption pairs one customer with one list entry, carries a
reason of at least eight characters (a `CHECK` constraint, not just a form
rule), needs a compliance officer who is not the requester, and **expires
after 365 days by default**. Until it is approved the pairing keeps alerting,
and the exemptions screen shows a badge counting the ones awaiting a
signature — an exemption nobody notices is a match that keeps firing.

Exempted matches are **counted in the evidence** rather than dropped from it.
A hit that says "three matches, one exempted" is auditable; a hit that
silently shows two is a filing that cannot explain itself.

**বাংলা:** ছাড় দেওয়া মিলগুলো প্রমাণ থেকে **মুছে ফেলা হয় না, গুনে দেখানো হয়** —
"তিনটা মিল, একটায় ছাড়" লেখা থাকলে নিরীক্ষা করা যায়; নীরবে দুটো দেখালে সেই
filing নিজের ব্যাখ্যা দিতে পারে না।

### The uploaded file is the attack surface - আপলোড করা ফাইলই ঝুঁকির মুখ

**বাংলা:** এই একটা জায়গাতেই বাইরের ফাইল সরাসরি ডেটাবেসের সারি হয়ে যায়, আর
তার পরের সবকিছু — স্ক্রিনিং, alert, filing — ওই সারিগুলোকে বিশ্বাস করে।

| Risk / ঝুঁকি | Handling / যেভাবে সামলানো হয় |
|---|---|
| XXE and the billion-laughs expansion | XML is parsed with `defusedxml`; the standard parser resolves external entities and expands nested ones, turning an upload into both an SSRF vector and a memory-exhaustion attack<br>**বাংলা:** XML পড়া হয় `defusedxml` দিয়ে |
| A record with no usable name | **Skipped with its position recorded**, never defaulted to `""` — an empty normalised name would match every transaction<br>**বাংলা:** নাম না থাকলে সারিটা বাদ, অবস্থানসহ নথিভুক্ত |
| A publisher repeating its own ids | Collapsed to the first occurrence, so a uniqueness constraint cannot reject a whole upload over the publisher's repetition<br>**বাংলা:** একই id দুইবার এলে প্রথমটা রাখা হয় |
| A truncated download | The upload reports a **diff**, and warns when a file removes more names than it adds — a bulk de-listing and a half-finished download look identical inside the file<br>**বাংলা:** যোগের চেয়ে বাদ বেশি হলে সতর্কবার্তা |
| An oversized file | Refused against a server-declared limit the UI reads from the list endpoint, so the browser and the server cannot disagree about it<br>**বাংলা:** আকারের সীমা সার্ভারই জানায় |

Nothing is written by a parser. It returns entries and a report; the service
decides whether they become a version.

### What the demo list is, and what it is not - ডেমো তালিকা প্রসঙ্গে

**বাংলা:** কোনো আসল নিষেধাজ্ঞা তালিকা এই repo-তে নেই, আর কোনো বাইরের সার্ভারে
কল করা হয় না। `DEMO-SDN` তালিকার দশটা নামই **কাল্পনিক**, প্রতিটা সারিতে
লেখা আছে যে এটা শুধু প্রদর্শনের জন্য।

**English:** `DEMO-SDN` holds ten fictional entries — two organisations, one
vessel, the rest people, each carrying a `SYNTHETIC — fictional entry for
demonstration only` remark. The repository makes **no outbound call** to
OFAC, the UN or the EU: publishing a redistributed sanctions list would be a
licensing and data-protection problem, and a build that fetched one would
fail in CI the first time a publisher changed a URL. The migration seeds the
*rule*; the seed script seeds the *demonstration* — configuration and
demonstration data do not belong in the same place.

### Where the code lives - কোড কোথায়

| Piece | File |
|---|---|
| Normalisation, phonetics, scoring, snapshot | [matching.py](backend/src/watchlist/matching.py) |
| CSV, OFAC XML and UN XML readers | [parsers.py](backend/src/watchlist/parsers.py) |
| Lists, versions, entries, exemptions | [models.py](backend/src/watchlist/models.py) · [repository.py](backend/src/watchlist/repository.py) |
| Authority, versioning, diffing, audit | [service.py](backend/src/watchlist/service.py) |
| 10 paths, 11 operations | [router.py](backend/src/watchlist/router.py) |
| The rule | [r009_watchlist_match.py](backend/src/screening/rules/r009_watchlist_match.py) |
| Tables, enums, trigram index | [0007_watchlists.py](backend/alembic/versions/0007_watchlists.py) |
| The rule's seed | [0008_seed_watchlist_rule.py](backend/alembic/versions/0008_seed_watchlist_rule.py) |
| Lists, upload, versions, name test, exemptions | [frontend/src/features/watchlists/](frontend/src/features/watchlists/) |

The name test is a `POST` although it mutates nothing: a customer's name in
a query string lands in every access log and proxy cache between the browser
and the database, and a body keeps it out of them.

**বাংলা:** নাম পরীক্ষার endpoint-টা `POST`, যদিও কিছুই বদলায় না — query
string-এ নাম দিলে সেটা প্রতিটা access log আর proxy cache-এ জমা হয়; body-তে
দিলে হয় না।

### What was measured - যা মাপা হয়েছে

| Check / যাচাই | Result / ফল |
|---|---|
| Live screen, 120 synthetic accounts, seed 42 | R009 fired on the planted account **alone**; **0** near-miss false positives; backtest flag rate **1/120 (0.83%)** |
| `run_checks` for R009 | **passed** — all nine generated outcomes, including "reports a name that is on the list" and "silent on an unrelated name" |
| Live name test through the API | `Mohammed Khalid Hussain` → `Mohammad Khaled Hossain`, **`0.9492`**, basis `fuzzy`, shared token `mohammad` |
| Unit tests | 26 matcher · 18 parser (including a refused billion-laughs file) · 14 for R009 |
| Integration tests | 19 for the endpoints, including both maker-checker refusals |
| Frontend tests | 13 for the screens, including "an upload must not report success" |

**বাংলা:** একটা সংখ্যা আলাদা করে বলার মতো — **০টি কাছাকাছি-মিলের মিথ্যা
সংকেত**। `Rahim Uddin Ahmed`-এর মতো নাম, যেগুলো তালিকার নামের কাছাকাছি কিন্তু
এক নয়, একটাও সীমা পেরোয়নি।

### What this does not do - যা এই ব্যবস্থা করে না

| Not done / যা নেই | Why / কেন |
|---|---|
| No live feed from OFAC, UN or EU<br>**বাংলা:** সরাসরি কোনো ফিড টানা হয় না | A deliberate refusal: redistribution licensing, and a build that depends on a publisher's URL is a build that breaks without a code change |
| No date-of-birth or identity-document matching<br>**বাংলা:** জন্মতারিখ বা পরিচয়পত্র মেলানো হয় না | The columns are stored and shown to the analyst, but the score is name-only. Scoring an identity document needs a KYC document store this system does not have |
| No alias-graph resolution across lists<br>**বাংলা:** তালিকার মধ্যে উপনামের জাল মেলানো হয় না | Aliases are expanded within an entry, not linked across entries. Doing it properly is the graph work in [§4.10 item 5](#410-what-else-could-be-built---আর-কী-কী-ফিচার-যোগ-করা-যেত) |
| Screening runs in batch, not at payment time<br>**বাংলা:** লেনদেনের মুহূর্তে নয়, ব্যাচে | A blocking pre-transaction check is a different latency budget and a different failure mode: this engine answers in a run, not in a payment's 50 ms |

## 7.4 Filing export - CTR ও STR নথি তৈরি

**বাংলা:** আগে `filings` টেবিল ছিল, maker-checker শর্তও ছিল — কিন্তু নথিটা
**বানানোর কোনো উপায় ছিল না**। যে filing জমা দেওয়া যায় না, সেটা filing নয়। এখন
একই filing তিন রূপে বের হয়: নিয়ন্ত্রকের জন্য XML, মেলানোর জন্য CSV, আর কেস
ফাইলের জন্য PDF — আর কোন তথ্য কোন ঘরে বসবে, সেটা প্রশাসক পর্দা থেকেই ঠিক করেন।

**English:** A filing now produces a document. Three formats from one
resolved set of values — goAML-style XML, a reconciliation CSV and a PDF
for the case file — with the field mapping held as versioned, administrable
data rather than in code.

### The lifecycle, and the two transitions that are enforced twice

```
draft ──▶ pending_approval ──▶ approved ──▶ submitted
  │              │                │
  └──────────────┴────────────────┴──▶ rejected   (the exit, before submission)
```

| Act / কাজ | Who / কে | Enforced where / কোথায় বাঁধা |
|---|---|---|
| Draft on an alert | `analyst`+ | The analyst read the case |
| Hand over for approval | the drafter | — |
| Approve / send back | `compliance_officer`+ | Service **and** a `CHECK` constraint: the approver is never the drafter |
| Record as transmitted | `compliance_officer`+ | Service **and** a `CHECK`: nothing is submitted that was not approved |
| Author a template version | `admin` | — |
| Put a version in force | `compliance_officer`+ | Service **and** a constraint: never the author |

**বাংলা:** দুইটা শর্ত কোডে আর ডেটাবেসে — দুই জায়গাতেই বসানো: **অনুমোদনকারী
কখনো খসড়াকারী নন**, আর **অনুমোদন ছাড়া কিছু জমা দেওয়া যায় না**। যে নিয়ম কেবল
অ্যাপ্লিকেশনে থাকে, একটা ভুলে যাওয়া endpoint-ই সেটা পাশ কাটাতে পারে।

### This system does not transmit anything - এই সিস্টেম কিছু পাঠায় না

**বাংলা:** নথি তৈরি হয়, কে লিখল আর কে অনুমোদন করল তা জমা থাকে — কিন্তু
নিয়ন্ত্রকের কাছে পাঠানো হয় তাঁদের নিজস্ব চ্যানেলে, আর ফেরত আসা
acknowledgement নম্বরটা এখানে টাইপ করে রাখা হয়। পর্দার উপরেই কথাটা লেখা, যাতে
কেউ ভেবে না বসেন যে "approved" মানেই পাঠানো হয়ে গেছে।

**English:** Nothing leaves the building from here, and the queue says so.
The status column is the honest version rather than the flattering one: an
`approved` filing reads **"approved, not sent"**, because a missed deadline
is a document sitting in `approved`, not one sitting in `draft`. A
`submitted` filing with no acknowledgement reference reads "none yet"
rather than looking complete.

### A produced document is immutable - একবার তৈরি হলে আর বদলায় না

**বাংলা:** কোনো ফরম্যাটের প্রথম export-এ নথিটা render হয়, bytes আর তার SHA-256
জমা হয়, আর কোন template সংস্করণ থেকে এসেছে সেটাও লেখা থাকে। এরপর ওই ফরম্যাটের
প্রতিটা অনুরোধে **ওই একই bytes** ফেরত যায়।

**English:** The first export of a format renders, stores the bytes and
their SHA-256, and records the template version that produced them. Every
later export of that format returns the stored bytes, and the screen says
the stored document "was returned unchanged" rather than reporting a fresh
render. The reason is exact: the regulator holds the first document, and
*"we re-rendered it and it looked the same"* is not the same statement as
*"this is what we sent"*.

Byte-identical rendering costs three specific disciplines, all in
[renderers.py](backend/src/filing/renderers.py):

| Discipline | Why |
|---|---|
| No wall clock in the module | Every timestamp in a document comes from the filing, the alert or a transaction<br>**বাংলা:** কোনো টাইমস্ট্যাম্প ঘড়ি থেকে পড়া হয় না |
| Timestamps truncated to the second | Microseconds would make two renders of the same filing differ<br>**বাংলা:** মাইক্রোসেকেন্ড থাকলে দুইবার render দুই রকম হতো |
| reportlab's `invariant` flag | Otherwise the PDF embeds a creation date and a random document id<br>**বাংলা:** নইলে PDF-এ তৈরির তারিখ আর এলোমেলো id বসে যায় |

The download route carries the checksum in `X-Content-SHA256`; the console
hashes the bytes it received and refuses to save a file that disagrees with
its own record.

### What a template may say - template কী বলতে পারে

**বাংলা:** template হলো **ডেটা**, কোড নয় — আর ঠিক সেই কারণেই সে কী ছুঁতে
পারবে, তার একটা নির্দিষ্ট তালিকা থাকতে হবে। কোনো expression ভাষা নেই, dotted
path নেই, filter chain নেই। একটা field কেবল ক্যাটালগের একটা **key**-র নাম
বলতে পারে, আর ক্যাটালগ হলো কোড।

**English:** A template names a **source** from the catalogue in
[fields.py](backend/src/filing/fields.py) and nothing else. There is no
expression language, no dotted traversal and no filter chain, because each
of those needs a parser, a sandbox and an injection story, and a filing
template is not worth any of the three. A source outside the catalogue is a
validation error at authoring time, long before anything renders.

| Concept | Rule |
|---|---|
| Sections | Exactly two: `header` resolves once per filing, `rows` once per transaction in the alert's scope<br>**বাংলা:** দুইটাই — `header` filing-প্রতি একবার, `rows` প্রতি লেনদেনে |
| Scope | Every source belongs to one scope. A transaction field in the header section is **refused at authoring**: "the amount" of an alert covering nine transactions is not a number<br>**বাংলা:** নয়টা লেনদেনের alert-এ "the amount" বলে কিছু নেই, তাই header-এ লেনদেনের field বসানো যায় না |
| Money | Arrives as `Decimal`, leaves as an exact decimal string. `money_grouped` exists for a human reading the PDF and is **refused for XML** — a regulator's parser reads `1,000,000.00` as malformed, not as a million<br>**বাংলা:** XML-এ কমা বসানো অঙ্ক নিয়ন্ত্রকের parser-এর কাছে ভুল, দশ লাখ নয় |
| Required fields | Checked **before** a byte is written; a missing one refuses the export and names the field. Half a document plus an exception is the one outcome worse than a clean refusal, because it is the one somebody retries until it succeeds<br>**বাংলা:** অর্ধেক নথি + একটা error — এটাই সবচেয়ে খারাপ ফল, কারণ মানুষ ওটা বারবার চেষ্টা করতে থাকে |
| Size | 120 fields a section, 256 KB a template<br>**বাংলা:** প্রতি section-এ ১২০টা field, template সর্বোচ্চ ২৫৬ KB |

Validation runs at authoring time **and** again before activation, and
`validate_body` returns *every* problem it finds rather than raising on the
first — an author fixing one error per round trip is an author who stops
reading the errors.

### Characters a PDF cannot carry - PDF যে অক্ষর বহন করতে পারে না

**বাংলা:** PDF-এর মূল ফন্টগুলো Latin-1। template যাচাইকারী বাংলা সারাংশকে PDF
template-এ ঢুকতে দেয় না, কিন্তু একজন গ্রাহকের **নাম** বাংলায় আসতেই পারে।
reportlab ওই অক্ষরগুলো নীরবে ফাঁকা করে দেয় — একটা নিয়ন্ত্রক নথিতে নীরবে ফাঁকা
ঘর যে সমস্যা, সেটাই এখানে ঠেকানো হয়েছে।

**English:** The PDF renderer substitutes and **counts**. Every replaced
character is reported in a note printed inside the document itself, pointing
the reader to the XML export, and the count travels back to the screen in
the export record's `substitutions`. A silently blank field in a regulatory
document is the failure this avoids. A Unicode font would not fix it either:
it would add 400 KB to every binary and still shape Indic conjuncts wrongly.

### Previewing against fictional data - কাল্পনিক ডেটা দিয়ে প্রিভিউ

**বাংলা:** নতুন deployment-এ কোনো filing থাকে না, অথচ প্রথম template সম্পাদনার
আগেই দেখা দরকার সেটা কী বানায়। তাই একটা **স্থির, কাল্পনিক** filing আছে — নাম
কাল্পনিক, account আর customer id-তে `SAMPLE` উপসর্গ, আর narrative নিজেই বলে
দেয় যে এটা নমুনা।

**English:** Preview runs against a real filing where one exists, and
against a fixed fictional one where none does. The values are constant
rather than generated, because a preview that changed between two renders
would make an author doubt the template rather than the preview. The
response says which it used in `X-Preview-Sample`, and the editor warns on
it — a convincing preview built from invented data is exactly the thing
somebody forwards in an email.

**Both headers are listed in the API's CORS `expose_headers`.** The console
is served from a different origin, and a header that is not exposed reads as
*absent* rather than as an error — which would have made the download screen
"verify" every file against a missing checksum and report success. That was
a real defect in this build, found by driving the live API; see
[§9.8](#98-the-fifty-two-defects-found-during-the-build---যে-৫২টি-বাগ-ধরা-পড়েছে).

### The endpoints - এন্ডপয়েন্টগুলো

| Group | Count | Routes |
|---|---|---|
| Filings | 9 | list · one · draft · hand over · approve · send back · record as sent · produce · download |
| Templates | 9 | field catalogue · list · register · in/out of use · versions · author · activate · reject · preview |

The produce and download routes share a path and differ by method, because
producing a document and reading one are different acts: the first happens
once, the second is what a supervisor asks about when a document leaves the
building. Each records its own audit entry.

### Where the code lives - কোড কোথায়

| Piece | File |
|---|---|
| Lifecycle, approval, export, template authority | [service.py](backend/src/filing/service.py) |
| The field catalogue and the transforms | [fields.py](backend/src/filing/fields.py) |
| Template shape, validation, fingerprint | [template.py](backend/src/filing/template.py) |
| XML, CSV and PDF renderers | [renderers.py](backend/src/filing/renderers.py) |
| The fictional preview filing | [sample.py](backend/src/filing/sample.py) |
| 18 operations | [router.py](backend/src/filing/router.py) |
| Four tables and their enums | [0009_filing_export.py](backend/alembic/versions/0009_filing_export.py) |
| Six seeded templates, one per (report, format) | [0010_seed_filing_templates.py](backend/alembic/versions/0010_seed_filing_templates.py) · [template_seed.py](backend/src/filing/template_seed.py) |
| Queue, detail, decisions, template editor, preview | [frontend/src/features/filings/](frontend/src/features/filings/) |

### What was measured - যা মাপা হয়েছে

| Check / যাচাই | Result / ফল |
|---|---|
| Live draft → approval → export, through the running stack | CTR drafted on `ALT86CE12F70FB5`, **self-approval refused with 403**, approved by the officer, all three formats produced: XML **12,381 B**, CSV **5,564 B**, PDF **4,405 B**, `substitutions` empty |
| Download checksum | `X-Content-SHA256` matches a SHA-256 of the received bytes exactly |
| CORS exposure, live | `Content-Disposition`, `X-Content-SHA256`, `X-Preview-Sample`, `X-Preview-Substitutions` all present in `access-control-expose-headers` |
| Templates seeded | **6** — CTR and STR × XML, CSV, PDF — each at v1 and in use |
| Field catalogue | **50** report fields, **11** transaction fields, served from the resolver code |
| Tests | 35 integration (filing API) · unit suites for the renderers and the template · **19** frontend tests for the screens, 7 of them on the templates tab |
| Every template route has a control | Registering a template was reachable through the API and through nothing else until an administrator-only **Register template** form was added to the templates tab — the code is uppercased on the way out and a duplicate is refused in the browser with the list in front of the author. Verified by matching all 103 operations against the console's call sites<br>**বাংলা:** নতুন টেমপ্লেট নিবন্ধনের পর্দা ছিল না, এখন আছে — শুধু admin-এর জন্য |

### What this does not do - যা এই ব্যবস্থা করে না

| Not done / যা নেই | Why / কেন |
|---|---|
| No transmission to the regulator<br>**বাংলা:** নিয়ন্ত্রকের কাছে পাঠানো হয় না | goAML submission is an authenticated channel per jurisdiction with credentials this project has no business holding. The document and the acknowledgement reference are the honest boundary |
| No schema validation against a published XSD<br>**বাংলা:** প্রকাশিত XSD দিয়ে যাচাই করা হয় না | The structure is goAML-*style*, not certified against a specific release. The template validator checks what it can see — element names, scopes, transforms — and says so rather than implying certification |
| No batch filing of many alerts in one report<br>**বাংলা:** একসাথে অনেক alert-এর এক নথি নয় | One filing, one alert, by constraint. A batch report needs its own maker-checker story and a way to retract one alert from a submitted batch |
| No e-signature or PDF/A<br>**বাংলা:** ডিজিটাল স্বাক্ষর বা PDF/A নেই | The signature of record here is the approval row and the audit chain, not a certificate embedded in a file |

## 7.5 Observability - মেট্রিক, ড্যাশবোর্ড ও alert নিয়ম

**বাংলা:** আগে পর্যবেক্ষণ বলতে ছিল কেবল লগ। লগ দিয়ে একটা অনুরোধের গল্প পড়া
যায়, কিন্তু **যা ঘটেনি** তা পড়া যায় না — আর এই সিস্টেমের সবচেয়ে ভয়ের ব্যর্থতা
ঠিক সেটাই: screening চুপচাপ বন্ধ হয়ে গেছে, কোনো তালিকা কার্যকর নেই, কিংবা
অনুমোদিত একটা filing কেউ পাঠায়নি। এর একটাও কোনো error log তৈরি করে না। এখন
`/metrics` আছে, Prometheus ও Grafana কন্টেইনার আছে, ড্যাশবোর্ড আর alert নিয়ম
repo-তেই আছে।

**English:** Logging tells you what happened to a request. The failures that
matter here are the ones where **nothing** happened: screening quietly
stopped, no watchlist is in force, an approved filing is sitting unsent past
its deadline. None of those write an error line. So the endpoint, the
scraper, the dashboard and the alert rules are all in the repository, and
the dashboard is provisioned from a file rather than clicked together.

### The three questions a log cannot answer - যে তিনটা প্রশ্নের উত্তর লগে নেই

| Question / প্রশ্ন | The metric / যে মাপ | The alert / যে নিয়ম |
|---|---|---|
| Is anything still being screened?<br>**এখনো কিছু screen হচ্ছে তো?** | `aml_last_screening_run_timestamp_seconds` | `ScreeningStopped` — nothing completed in 24h |
| Is any watchlist actually in force?<br>**কোনো তালিকা আদৌ কার্যকর আছে?** | `aml_watchlists_screening` | `ScreeningWithoutWatchlist` — zero for 15m |
| Is an approved filing waiting to be sent?<br>**অনুমোদিত filing পড়ে আছে কি?** | `aml_oldest_approved_unsent_filing_age_seconds` | `ApprovedFilingNotSent` — over 48h |

**বাংলা:** খেয়াল করুন, তিনটা ক্ষেত্রেই API একদম সুস্থ থাকে। "সার্ভিস up" আর
"সার্ভিস কাজ করছে" এক জিনিস নয় — R009 যে তালিকা কখনো পায়নি, তার বিরুদ্ধে নাম
মেলাতে পারে না, এবং সেটা নিয়ে অভিযোগও করে না; ফল হিসেবে শুধু "কোনো hit নেই"
ফিরিয়ে দেয়। যে উত্তরগুলো ওই সময়ে তৈরি হয়েছে, তার একটাতেও sanctions screening
হয়নি।

### The exposition, and the discipline behind the names - নামকরণের নিয়ম

40 metric families, each named `aml_<subject>_<unit>`, durations in seconds
rather than milliseconds, and `_total` left to the client library to append.

| Convention / নিয়ম | Why / কেন |
|---|---|
| Seconds, never milliseconds | Every Prometheus function and every dashboard default assumes base units. A millisecond histogram silently produces graphs that are wrong by a factor of a thousand |
| `_total` appended by the library, not written by hand | The client library appends it. A hand-written `aml_x_total` becomes `aml_x_total_total`, which is a name nobody queries and everybody mistypes. A `_base()` helper strips the suffix before registering, so the constant and the exposed name agree. A unit test asserts no family ends in `_total_total` |
| Status collapsed to `2xx` / `4xx` / `5xx` | A label per status code multiplies the series count by every code the API can return and buys nothing an operator reads |
| Route **templates**, never concrete paths | `/api/v1/alerts/{alert_id}` is one series; `/api/v1/alerts/ALT86CE…` would be one series per alert, and an alert id in a metric label is a customer identifier leaking into a system that keeps it for fifteen days |
| One `<unmatched>` sentinel for everything that matched no route | A path scanner would otherwise create a new series per probe — a cheap way to exhaust the metrics store from outside |
| Reasons and outcomes drawn from closed vocabularies | A label whose values come from user input is an unbounded label. Login failures are counted by `reason`, never by who |

### What is measured - যা মাপা হয়

| Group / দল | Families | What they answer |
|---|---|---|
| HTTP | 3 | Request rate by route template and status class, latency histogram, requests in flight |
| Screening | 5 | Runs by outcome, run duration, transactions and accounts screened, when the last run finished |
| Detection | 2 | Alerts raised by severity, hits by rule id |
| Narrative | 3 | Drafts by provider and outcome (including `cache_hit` and `fallback`), duration, guardrail verdicts |
| Filing | 4 | Lifecycle transitions, exports by format and whether bytes were re-used, filings by type and status, oldest approved-unsent age |
| Watchlists | 3 | Lists screening, entries in force, exemptions pending approval |
| Queues and admin | 6 | Alerts by status, rule changes pending, tuning recommendations open, rules enabled, audit entries, locked accounts |
| Notifications | 3 | Destinations enabled, outbox entries waiting, deliveries given up on |
| Case file | 3 | Document bytes held in the database, notes written by kind, documents added, read and withdrawn |
| Acknowledgement | 2 | Submitted filings awaiting a regulator response by state, and how long the oldest has waited |
| Storage | 2 | Months of partition runway remaining, and rows that landed outside the partition calendar |
| Self-monitoring | 4 | Build identity, gauge refresh outcome and duration, login failures by reason |

**বাংলা:** `aml_build_info`-তে version, environment আর rule-set fingerprint-এর
প্রথম ১২ অক্ষর থাকে। দুইটা deployment যদি আলাদা fingerprint দেখায়, তাহলে
version tag যাই বলুক, তারা **একই detection logic চালাচ্ছে না** — এটা
ড্যাশবোর্ডে একটা প্যানেল, কারণ প্রশ্নটা মিটিং-এ ওঠে।

### The gauges are the hard part - gauge-গুলোই আসল কঠিন অংশ

**বাংলা:** কাউন্টার বাড়ানো সস্তা — ঘটনাটা ঘটার সময়েই বাড়ে। কিন্তু "কতগুলো
filing অনুমোদনের অপেক্ষায়" জানতে হলে ডেটাবেসে প্রশ্ন করতে হয়, আর সেটা হয়
**scrape-এর সময়ে** — অর্থাৎ বাইরের একটা যন্ত্র ঠিক করে দেয় কখন আপনার ডেটাবেসে
query চলবে। চারটা সিদ্ধান্ত এই ঝুঁকিটা সামলায়।

**English:** Counters are cheap: they move when the thing happens. The twenty
queue numbers are not — they are aggregates over the database, collected
while a scrape waits, which means an external process decides when your
database is queried. Four decisions contain that:

| Decision / সিদ্ধান্ত | Why / কেন |
|---|---|
| A TTL cache, default 15s (`METRICS_GAUGE_TTL_SECONDS`) | A scraper polling every second would otherwise run twenty aggregates every second. Monitoring must not become load |
| One `asyncio.Lock` around the refresh | Two scrapers arriving together would otherwise both miss the cache and both query |
| `asyncio.timeout(METRICS_COLLECT_TIMEOUT_SECONDS)` | A scrape that hangs takes the alerting down with it, precisely when something is already wrong |
| On failure, **keep the previous values** and count the failure | Zeroing the gauges would fire every "queue is empty" alert at once and clear every real one. Instead `aml_gauge_refresh_total{outcome="failure"}` increments, the error is logged, and a dashboard panel plus the `MetricsGaugesStale` rule say the queue panels are frozen — because a frozen queue depth reads exactly like a quiet day |

One further subtlety: labelled gauges are **cleared** before each snapshot is
applied. A gauge is only overwritten for labels that appear in the new
snapshot, so without clearing, the last alert leaving `in_review` would leave
`aml_alerts{status="in_review"}` stuck at its final non-zero value forever. A
unit test empties a status and asserts the series reports zero.

**বাংলা:** একটা status খালি হয়ে গেলে পুরনো মানটা আটকে থাকত — তাই প্রতিবার
snapshot বসানোর আগে label-সহ gauge-গুলো মুছে ফেলা হয়। টেস্টে ঠিক এটাই যাচাই করা
হয়।

### What the endpoint does not carry - এন্ডপয়েন্টে যা নেই

**বাংলা:** কোনো গ্রাহকের নাম নেই, অ্যাকাউন্ট নম্বর নেই, alert id নেই, টাকার অঙ্ক
নেই, কোনো ইমেইল নেই। তবু এটা প্রকাশযোগ্য তথ্য নয় — কয়টা অ্যাকাউন্ট লক, কয়টা
অনুমোদন ঝুলে আছে, কয়টা alert খোলা: এগুলো একটা আর্থিক প্রতিষ্ঠানের পরিচালনাগত
তথ্য।

**English:** No customer name, account number, alert id, amount or email
appears anywhere in the exposition, and an integration test asserts it. What
remains is still operational intelligence about a financial institution, so:

- `METRICS_TOKEN` sets a static bearer token, compared with
  `hmac.compare_digest` rather than `==`, so a wrong token cannot be found a
  character at a time.
- `METRICS_ENABLED=false` answers **404**, not 403. A misconfigured scraper
  should report "there is nothing here", not "you are not allowed" — the
  second reads as a permissions problem and sends somebody looking for a
  credential that does not exist.
- The endpoint is `include_in_schema=False`: it is not part of the API
  contract and should not appear in the published OpenAPI document.
- `/metrics` and the health probes are excluded from the HTTP counters. A
  graph of request volume that counts its own scrapes is a graph of its own
  monitoring.

### Where the code lives - কোড কোথায়

| Piece | File |
|---|---|
| Every metric name, label and bucket set, as constants | [constants.py](backend/src/observability/constants.py) |
| The instrument set, the recording functions, gauge application | [metrics.py](backend/src/observability/metrics.py) |
| The twenty queue aggregates | [repository.py](backend/src/observability/repository.py) |
| The partition calendar the storage gauges read | [partitions.py](backend/src/screening/partitions.py) |
| TTL cache, lock, timeout, keep-previous-on-failure | [service.py](backend/src/observability/service.py) |
| `GET /metrics`, token check, 404 when disabled | [router.py](backend/src/observability/router.py) |
| `MetricsMiddleware` and the route-template label | [middleware.py](backend/src/middleware.py) |
| Scrape config and 22 alert rules | [infra/prometheus/](infra/prometheus/) |
| Datasource, dashboard provider, 36 panels in 4 rows | [infra/grafana/](infra/grafana/) |
| The two containers | [docker-compose.yml](docker-compose.yml) |

Instrumentation sits at the point the thing happens, not in a wrapper:
`record_screening_run` in the screening service, `record_narrative` and
`record_guardrail` in the narrative service, `record_filing_transition` beside
each status assignment, `record_login_failure` in the auth service's failure
path. A metric recorded anywhere else eventually disagrees with the code it
claims to describe.

### What was measured - যা মাপা হয়েছে

| Check / যাচাই | Result / ফল |
|---|---|
| Both scrape targets, live | `aml-api` **up**, `prometheus` **up** |
| Rule files, `promtool check rules` | **SUCCESS: 22 rules found** |
| Scrape config, `promtool check config` | valid |
| Gauges against the real database | `aml_alerts{status="open"}` **38**, `{status="in_review"}` **4**; `aml_filings` **1 CTR + 1 STR approved**; `aml_audit_entries` **192**; `aml_watchlists_screening` **1**; oldest approved-unsent filing **37,790 s** |
| Build identity published | `version="1.0.0"`, `environment="development"`, `rule_set_fingerprint="1f278e46e6bb"` |
| Route labels, live | `/api/v1/rules`, `/api/v1/alerts/{alert_id}`, `<unmatched>` — the id collapsed, the probes absent |
| Latency histogram, live | p95 on `/api/v1/rules` **7.7 ms** over 25 requests |
| Grafana provisioning | datasource `aml-prometheus` and dashboard `aml-copilot-overview` present after a cold start, no manual step |
| Tests | **16** (9 unit on the exposition text, 7 integration on the endpoint); backend suite **700 passed**, coverage **88.88%** |

### What this does not do - যা এই ব্যবস্থা করে না

| Not done / যা নেই | Why / কেন |
|---|---|
| No OpenTelemetry traces<br>**trace নেই** | A request crossing into the arq queue is still followed by correlation id, not by span. Named as [§9.6 item 7](#96-improvement-opportunities-ranked---উন্নতির-সুযোগ-ক্রম-অনুসারে) rather than half-built |
| No Alertmanager, so nothing pages<br>**কাউকে ডাকা হয় না** | The rules state what is worth waking somebody for; routing needs a real on-call rota, an escalation policy and a destination this repository has no business holding. Notifications on CRITICAL alerts are a separate feature, [§4.10 item 7](#410-what-else-could-be-built---আর-কী-কী-ফিচার-যোগ-করা-যেত) |
| Gauges are per-process<br>**প্রতি প্রসেসে আলাদা** | One API container here. Behind several replicas the queue gauges would be read once per replica and would need either `aggregation: max` in the query or the multiprocess collector. Stated rather than silently wrong |
| No metrics from the worker<br>**worker-এ মাপ নেই** | The worker serves no HTTP, so a pull-based scraper cannot reach it. Its narrative work is recorded by the API path that enqueues and the cache that answers; a push gateway for a single demo worker would be more moving parts than signal |
| 15 days of retention<br>**১৫ দিনের তথ্য** | A demonstration stack, not a metrics archive. Long-term storage is a remote-write decision for whoever deploys this |

## 7.6 Counterparty network detection - লেনদেনের জাল থেকে ধরা

**বাংলা:** প্রথম নয়টা রুল একটা করে অ্যাকাউন্টের **নিজের** লেনদেন দেখে। কিন্তু
টাকা পাচারের সবচেয়ে পরিচিত দুটো আকৃতি একটা অ্যাকাউন্টের ভেতরে তাকিয়ে দেখাই
যায় না — **ফানেল** (অনেক দিক থেকে ঢোকে, অল্প দিকে বেরোয়) আর **চক্র** (টাকা
বেরিয়ে ঘুরে নিজের কাছেই ফিরে আসে)। দুটোই সম্পর্কের আকৃতি, সারির বৈশিষ্ট্য নয়।
তাই এখন প্রতিটা রানে অ্যাকাউন্টগুলোর মধ্যেকার লেনদেনের একটা **দিকযুক্ত গ্রাফ**
তৈরি হয়, আর দুটো সত্যিকারের রুল — R010 ও R011 — সেই গ্রাফ পড়ে alert তোলে।

**English:** The first nine rules read one account's own transactions. Two of
the most recognisable laundering shapes are invisible from inside a single
account: the **funnel** (many payers in, one or two destinations out) and the
**cycle** (money leaves and returns to where it started). Both are properties
of a *relationship*, not of a row. So each run builds a directed graph of
transfers between accounts, and two real rules read it — not a visualisation,
not a score nobody can reproduce, but ordinary deterministic rules that raise
alerts, carry evidence and are administrable like the other nine.

### How the graph is built - গ্রাফটা কীভাবে তৈরি হয়

| Decision / সিদ্ধান্ত | Why / কেন |
|---|---|
| Edges come from **counterparty account numbers only**, never names<br>**শুধু অ্যাকাউন্ট নম্বর থেকে** | A name is neither unique nor stable. Two customers share "Md. Rahman"; one customer is spelled three ways. An edge built from a name is an edge built on a guess, and a wrong edge here invents a relationship that never existed |
| Only transaction types that **move money between accounts** become edges<br>**শুধু অ্যাকাউন্ট-থেকে-অ্যাকাউন্ট ধরনগুলো** | A cash deposit *is* a credit. A cash row that carried a stray counterparty account number would otherwise become an edge — a relationship invented out of a data-entry error. `TxnType.moves_between_accounts` is checked explicitly rather than inferred from `is_credit` / `is_debit` |
| The mirrored pair is **de-duplicated**<br>**একই লেনদেনের দুই প্রান্ত এক করা হয়** | One real transfer is usually two rows: a debit on the sender and a credit on the receiver. Counted twice, the flow doubles and every threshold is wrong. The signature `(source, target, amount, occurred_at)` collapses the pair, keeping the lowest `txn_id` so the choice is stable |
| A transfer to **itself** is dropped<br>**নিজের কাছে পাঠানো বাদ** | A self-loop is not a counterparty relationship; left in, it would satisfy a cycle of length one |
| Transfers with no counterparty account are **counted, not ignored**<br>**যেগুলোর অন্য প্রান্ত জানা নেই, গোনা হয়** | `unlinked_transfers` is reported with every run. Silence about missing linkage is how a graph quietly becomes a graph of almost nothing |

**Source:** [network/graph.py](backend/src/network/graph.py) — `Edge` and
`NetworkSnapshot` are both frozen; the snapshot is assembled once per run and
read by both rules.

### The two rules - দুটো রুল

| | **R010** Funnel account | **R011** Circular funds |
|---|---|---|
| Shape / আকৃতি | Many in, few out | Out and back again |
| Severity · Score | high · 45 | critical · 55 |
| Typology | `layering_network` | `circular_funds` |
| Fires when / শর্ত | ≥ 5 distinct payers · ≥ 500,000 in · ≥ 80% out · ≤ 2 destinations · 72h | 2 or 3 hops · in time order · each leg ≥ 100,000 · return within 10% · 168h |
| Evidence carries / প্রমাণে থাকে | payer count, destinations, inbound and outbound totals, outflow share, `basis` | `path` (`A → B → C → A`), each leg, amount sent and returned, elapsed hours, `cycles_found`, `search_truncated` |

**বাংলা — কেন চক্র খোঁজা সীমাবদ্ধ করা হয়েছে:** গ্রাফে পথ খোঁজার খরচ ধাপের
সংখ্যার সাথে বিস্ফোরকভাবে বাড়ে। তাই খোঁজাটা **সীমাবদ্ধ DFS** — সর্বোচ্চ ধাপ
(`network_cycle_max_hops`), সময়ক্রম অবশ্যই মানতে হবে, প্রতিটা ধাপে ন্যূনতম
অঙ্ক, আর পথের সংখ্যার একটা ছাদ। ছাদে ঠেকলে প্রমাণে `search_truncated: true`
লেখা হয় — অর্থাৎ "আর কিছু নেই" নয়, "আর খোঁজা হয়নি"।

**English:** Path search is combinatorial, so the search is a bounded DFS: a
hop ceiling, strict time ordering, a per-leg floor and a cap on paths
explored. When the cap is reached the hit says `search_truncated: true` —
*we stopped looking*, not *there was nothing more*. The path ceiling
(`network_cycle_max_paths`) is deliberately **not** exposed as a tunable
parameter: it is a cost guard, not a detection threshold, and letting an
administrator raise it would let a console setting stall a screening run.

**বাংলা — কোন চক্রটা রিপোর্ট করা হয়:** একাধিক চক্র পাওয়া গেলে বাছা হয় একটা
সম্পূর্ণ ক্রম দিয়ে — আগে **সবচেয়ে ছোট** চক্র, সমান হলে **আগের সময়ে শুরু** হওয়া
চক্র, তাতেও সমান হলে `txn_id`-র ক্রম। "যেকোনো একটা" বাছলে একই তথ্যে দুবার চালিয়ে
দুটো আলাদা প্রমাণ পাওয়া যেত, আর তখন `evidence_hash` আর পুনরুৎপাদনযোগ্য থাকত না।

**English:** When several cycles qualify, the reported one is chosen by a
total order — shortest first, then earliest start, then transaction id. "Any
one of them" would make the same input produce different evidence on a second
run, and the whole audit chain hangs off `evidence_hash`.

### Why the hit does not carry the graph's size - প্রমাণে গ্রাফের মাপ নেই

**বাংলা:** প্রথম বানানোতে প্রমাণে গ্রাফের নিজের মাপ (কয়টা অ্যাকাউন্ট, কয়টা
লেনদেন) লেখা হয়েছিল। ফল: পরে নতুন ডেটা এলে গ্রাফ বড় হয়, মাপ বদলায়, আর একটা
**সঠিকভাবে পুনরুৎপাদিত** alert-ও "মিলছে না" দেখাত। এখন hit-এ থাকে একটা **স্থির
বাক্য** (`SCOPE_NOTE`) — "এই রানে যতটুকু দেখা গেছে ততটুকুর জাল" — আর আসল
সংখ্যাগুলো যায় run-পর্যায়ের `ScreeningResult.network_scope`-এ, যা hash-এর বাইরে।

**English:** The first build embedded the graph's own size in hashed evidence.
As data arrived the counts moved, so replaying a correctly reproduced alert
reported it as diverged. Hashed evidence now carries a constant scope *note*;
the real counts are reported per run on `ScreeningResult.network_scope`, which
is outside the hash. Recorded as [defect 35](#98-the-fifty-two-defects-found-during-the-build---যে-৫২টি-বাগ-ধরা-পড়েছে).
A hit must depend on what the hit saw — never on what the database has grown
to since.

### Where the code lives - কোন কোড কোথায়

| Piece / অংশ | File / ফাইল |
|---|---|
| `Edge`, `NetworkSnapshot`, the builder and the scope note | [network/graph.py](backend/src/network/graph.py) |
| R010 — fan-in, flow floor, outflow share, fan-out | [r010_funnel_account.py](backend/src/screening/rules/r010_funnel_account.py) |
| R011 — bounded DFS, cycle choice, tolerance | [r011_circular_funds.py](backend/src/screening/rules/r011_circular_funds.py) |
| `RuleContext.network`, `Rule.reads_network` | [rules/base.py](backend/src/screening/rules/base.py) |
| Snapshot derived once, degraded to the batch on a database error | [screening/service.py](backend/src/screening/service.py) |
| The window query behind it | [screening/repository.py](backend/src/screening/repository.py) |
| Column, index and the seed of both rules | [0011_counterparty_network.py](backend/alembic/versions/0011_counterparty_network.py) · [0012_seed_network_rules.py](backend/alembic/versions/0012_seed_network_rules.py) |
| Path and legs rendered in the UI | [EvidenceTable.tsx](frontend/src/features/alerts/components/EvidenceTable.tsx) |

### What was measured - যা মাপা হয়েছে

| Check / যাচাই | Result / ফল |
|---|---|
| Generated pre-activation checks, all eleven rules | all **passed**; R010 backtest flag rate **0.82%**, R011 **0.82%** |
| Planted network cases, 200-customer portfolio | **4 of 4** detected — R010 on two accounts, R011 on two — with **no** near-miss false positives |
| Live screen of a three-leg ring | `high`, score **55**, `['R011']`, path `A → B → C → A`, 3 hops, elapsed **48.00 h** |
| Persisted run, then `POST /screening/verify/{id}` | `network_scope` 6 accounts / 6 transfers / 0 unlinked; **reproducible: true**, both hashes `41739dc7371934c6…` |
| Migration round trip | `0012 (head)` → `0010` → head, clean both ways |
| Tests | **41** new backend (14 graph, 27 rules) plus 4 integration; suite **746 passed**, coverage **88.97%** |

### What this does not do - যা এই ব্যবস্থা করে না

| Not done / যা নেই | Why / কেন |
|---|---|
| No graph database<br>**গ্রাফ ডেটাবেস নেই** | The graph is derived in memory from rows PostgreSQL already holds. At this scale that is a few thousand edges and microseconds; a Neo4j dependency would buy nothing a reviewer can verify |
| No community detection, no centrality<br>**community / centrality নেই** | Those produce a number nobody can explain in a regulator's room. Every hit here states the accounts, the amounts and the hops that produced it |
| The graph is only as wide as the window<br>**জানালার বাইরে কিছু দেখা হয় না** | A relationship older than the window is absent from the graph, and the evidence says so rather than implying a clean result |
| Names are never linked<br>**নাম মিলিয়ে কেউ জোড়া হয় না** | Entity resolution across spellings is a real system of its own. R009 matches names against a list under an explicit threshold; the graph does not quietly do the same thing without one |

## 7.7 Threshold tuning from analyst dispositions - বিশ্লেষকের সিদ্ধান্ত থেকে সীমা শেখা

**বাংলা:** বিশ্লেষক প্রতিটা alert বন্ধ করার সময় লিখে রাখতেন এটা সত্যি সন্দেহ
নাকি মিথ্যা সংকেত। সেই সিদ্ধান্তগুলো জমা হতো, নিরীক্ষার খাতায় উঠত — আর তারপর
কিছুই হতো না। যে সীমার কারণে মিথ্যা সংকেতটা উঠেছিল, সেটা যেখানে ছিল সেখানেই
থাকত; তাই পরের সপ্তাহে একই রুল একই কারণে একই alert তুলত। এখন সেই সিদ্ধান্তগুলো
ফিরে এসে **সুপারিশ** তৈরি করে — সুপারিশ, পরিবর্তন নয়।

**English:** Analysts were already recording, for every closed alert, whether
it was a real finding or a false positive. That verdict was stored, audited
and then read by nothing. The threshold that produced the false positive
stayed where it was, so the same rule raised the same alert for the same
reason the following week. The loop now closes — but it closes at a human.
What the system produces is a **proposal with its evidence attached**, which
an administrator applies through the same maker-checker path as any other
rule change.

### The thing that is deliberately not built - যা ইচ্ছে করেই বানানো হয়নি

**বাংলা:** কোনো অবস্থাতেই কোনো সীমা নিজে থেকে বদলায় না। কোনো "auto-apply"
সুইচ নেই, কোনো পরীক্ষামূলক মোড নেই, কোনো শতাংশ-নিশ্চয়তা পেরোলে প্রয়োগ হয় না।

**English:** There is no path — no flag, no confidence threshold, no
"shadow mode" — by which a recommendation becomes an in-force value without a
person. The whole project rests on *rules decide, the model only writes*; a
tuner that moved a threshold on its own would be a second decision-maker
nobody voted for, and the first question a regulator asks about an alert that
was **not** raised is who chose the number. The answer has to be a name.

### The observation contract - টেমপ্লেট নিজেই বলে দেয় কী মাপা যায়

**বাংলা:** একটা রুলের প্যারামিটার আর তার প্রমাণের মধ্যে সম্পর্কটা কোড থেকে
অনুমান করা যায় না — R001-এর `ctr_threshold` মেলে `amount`-এর সাথে, আর তুলনাটা
"এর সমান বা বেশি"। তাই প্রতিটা টেমপ্লেট নিজেই এই তিনটা জিনিস **ঘোষণা** করে।

**English:** The recommender needs to know three things it cannot infer:
which parameter to move, which key in the hit's evidence that parameter is
compared against, and in which direction the comparison runs. Guessing by
name would work until a rule renamed a field. So each rule declares it, next
to the parameter spec it already declares:

```python
tuning_observations = (
    TuningObservation(
        parameter="ctr_threshold",
        evidence_key="amount",
        comparison=Comparison.AT_OR_ABOVE,
        label="transaction amount",
    ),
)
```

| Rule | Parameter | Evidence key | Comparison |
|---|---|---|---|
| R001 | `ctr_threshold` | `amount` | at or above |
| R002 | `structuring_min_count` | `txn_count` | at or above |
| R004 | `rapid_movement_min_credit`, `rapid_movement_outflow_ratio` | `credit_amount`, `outflow_ratio` | at or above |
| R005 | `velocity_max_txn_per_day` | `txn_count` | **above** — strictly, and above the learned limit as well |
| R006 | `round_amount_min_count` | `count` | at or above |
| R007 | `income_mismatch_multiplier` | `ratio` | at or above |
| R008 | `pep_activity_floor` | `cash_moved` | at or above |
| R009 | `watchlist_match_threshold` | `best_score` | at or above |
| R010 | `network_min_fan_in`, `network_min_flow`, `network_outflow_ratio`, `network_max_fan_out` | `distinct_sources`, `inflow`, `outflow_ratio`, `distinct_destinations` | at or above — except `network_max_fan_out`, which is **at or below** |
| R011 | `network_cycle_min_amount` | `amount_sent` | at or above |
| R003 | — | — | **none, on purpose** |

**বাংলা:** R003-এর কোনো observation নেই, আর সেটাই ঠিক। ওটার প্যারামিটার হলো
দেশের তালিকা — তালিকা থেকে একটা দেশ বাদ দেওয়া পরিসংখ্যানের কাজ নয়, নীতির কাজ।
যে রুলের সীমা একটা সংখ্যা নয়, তার জন্য সুপারিশ করার ভান করা হয় না; UI সরাসরি
বলে দেয় **এই রুলে মাপার মতো কোনো প্যারামিটার নেই**।

**English:** R003's parameter is a country list. Removing a country because
alerts against it were dispositioned as false positives is a policy decision
wearing a statistic's clothes, so the rule declares nothing and the console
says so in as many words. A tuner that is silent about what it cannot tune
is worth more than one that produces a number for everything.

### What must be true before anything is proposed - সুপারিশের আগে যা লাগে

| Gate / শর্ত | Default | Why / কেন |
|---|---|---|
| Window (`TUNING_WINDOW_DAYS`) | 90 days | Thresholds are tuned against recent behaviour. A verdict from two years ago describes a portfolio that no longer exists |
| Dispositioned alerts (`TUNING_MIN_DISPOSITIONS`) | 10 | Below this, a precision figure is noise with a decimal point after it |
| Confirmed false positives (`TUNING_MIN_FALSE_POSITIVES`) | 3 | One analyst's single verdict is not a signal. Three is still small, and is stated as small |
| Precision floor (`TUNING_PRECISION_FLOOR`) | 0.70 | **Reporting only.** A rule at or below it is labelled noisy; it is not a trigger, because a rule may earn a low precision honestly — R009 is meant to over-collect |

**বাংলা:** একটা শর্ত না মিললে কিছু "আন্দাজ" করা হয় না — কারণটা লেখা হয়। ছয়টা
কারণের একটা ফিরে আসে: যথেষ্ট নিষ্পত্তি নেই, যথেষ্ট মিথ্যা সংকেত নেই, মাপার মতো
প্যারামিটার নেই, প্রমাণে key-টা নেই, মানটা সীমার বাইরে চলে যায়, কিংবা প্রস্তাবিত
মানটা **ইতিমধ্যেই চালু আছে**।

**English:** When a gate fails the response is a named refusal, not a weaker
recommendation: `too_few_dispositions`, `too_few_false_positives`,
`no_observable_parameter`, `evidence_key_missing`, `outside_bounds`,
`value_already_in_force`. Each one renders in the console as a sentence with
its own numbers in it — "1 recorded, 10 needed" — because a blank panel and a
panel that means "nothing to say yet" look identical.

One exclusion is worth naming: a disposition of `needs_more_info` is not a
verdict, so those hits are dropped from the arithmetic entirely rather than
counted on either side. They still count as *judged* in the per-rule totals,
which is why the displayed precision and the number of hits the proposal was
computed from can legitimately differ.

### The property that is never traded - যে একটা শর্ত কখনো ভাঙা হয় না

**বাংলা:** **একটা সুপারিশ কখনোই এমন হবে না যা একটা নিশ্চিত সত্য alert-কে বাদ
দিয়ে দেয়।** মিথ্যা সংকেত কমানোর সহজতম উপায় হলো সীমা অনেক উপরে তোলা — আর তাতে
আসল অপরাধও ধরা পড়বে না। তাই যেখানে মিথ্যা আর সত্যির মান **একে অপরের সাথে
মিশে আছে**, সেখানে কোনো সুপারিশ দেওয়াই হয় না।

**English:** A money-laundering threshold can be made to produce zero false
positives by setting it high enough to produce zero alerts. So the recommender
has exactly one inviolable property: **no proposal may exclude a hit an
analyst confirmed as a true positive.** The arithmetic is the whole of it:

```python
def _boundary(comparison, false_values, true_values, step):
    if comparison is Comparison.AT_OR_BELOW:
        candidate = min(false_values) - step
        if true_values and candidate < max(true_values):
            return None
        return candidate
    worst_false = max(false_values)
    candidate = worst_false + step if comparison is Comparison.AT_OR_ABOVE else worst_false
    if true_values:
        smallest_true = min(true_values)
        excludes_a_true_positive = (
            candidate > smallest_true
            if comparison is Comparison.AT_OR_ABOVE
            else candidate >= smallest_true
        )
        if excludes_a_true_positive:
            return None
    return candidate
```

`None` is a refusal, and overlap is the common case in real data. A tuner that
answers "no proposal, the confirmed findings sit inside the noise" is telling
the truth about the rule: its threshold is not what is wrong with it.

| Decision / সিদ্ধান্ত | Why / কেন |
|---|---|
| The step is one **minor unit of the parameter's own kind** | Money moves by 0.01, counts and hours by 1, ratios and similarity scores by 0.0001. A single step past the worst false positive is the least disruptive value that excludes it |
| Strict and non-strict operators are handled separately | R005 fires *above* its parameter, so the separating value is the worst false positive itself, not one past it. Treating the two alike would be off by one in the direction that loses a detection |
| `AT_OR_BELOW` parameters move **downward** | R010's `network_max_fan_out` is a ceiling: tightening it means lowering it, and the guard then checks against the *largest* confirmed true positive rather than the smallest |
| Proposals are quantised to the parameter's kind before they are stored | A ratio proposal of `0.90005` is not a ratio anybody enters into a form |

### The effect is history, never a forecast - প্রভাবটা অতীতের হিসাব

**বাংলা:** "এই পরিবর্তনে alert ৪০% কমবে" — এটা ভবিষ্যদ্বাণী, আর এখানে
ভবিষ্যদ্বাণী করা হয় না। বদলে বলা হয়: **যে alert-গুলোর বিচার হয়ে গেছে, তাদের
উপর এই মানটা চালালে কী হতো।**

**English:** The panel never says what will happen. It says what *would have
happened* to the alerts that have already been judged: how many hits the new
value excludes, how many alerts would lose this rule, and how many would not
exist at all — the last only where the rule was the alert's sole hit, which
the repository counts per alert rather than assuming. The sentence is written
in the past tense on purpose; a forecast implies a model, and there is none.

Alongside it sits the fact the recommendation exists to defend: **how many
confirmed true positives the proposed value still retains, and how many it
gives up.** The second number is always zero. It is printed anyway, because a
number that is structurally zero is worth showing to the person who has to
sign the change.

### The loop ends at maker-checker - সুপারিশ প্রয়োগ হয় চার চোখে

| Step | Who | What happens |
|---|---|---|
| Generate | admin | `POST /tuning/recommendations` assesses every rule, stores what it can propose, supersedes any older open recommendation for the same rule, audits `TUNING_RECOMMENDED` |
| Read | analyst | `GET /tuning/review` returns per-rule precision, the window and the floor it was judged against, and the proposal or the refusal |
| Apply | admin | `POST /tuning/recommendations/{id}/apply` hands the proposed parameters to the **existing** rule-change path. Which means it is staged for a compliance officer's approval, exactly like a threshold typed by hand |
| Dismiss | compliance officer | A reason of at least ten characters, stored on the row and audited. "No" is a decision, and a decision with no reason attached is not auditable |

**বাংলা:** প্রয়োগের সময় একটা শর্ত আলাদা করে দেখা হয়: সুপারিশটা যে সংস্করণের
রুলের উপর তৈরি হয়েছিল, সেটা যদি এর মধ্যে বদলে গিয়ে থাকে, তাহলে প্রয়োগ **বাতিল**
— সুপারিশটা `superseded` হয়ে যায় আর 409 ফেরে। কারণ যে সংখ্যার উপর হিসাবটা
দাঁড়িয়েছিল, সেটাই আর নেই।

**English:** Apply re-checks the rule's current version against the version
the recommendation was computed on. If somebody has edited the rule in the
meantime the recommendation is marked `superseded` and the call returns 409,
because the evidence was gathered against a threshold that is no longer in
force. Staleness is detected rather than overwritten — the same reasoning as
the optimistic version check on the rule editor itself.

### Where the code lives - কোড কোথায়

| Piece | File |
|---|---|
| The observation contract on the rule base, and `Comparison` | [base.py](backend/src/screening/rules/base.py) |
| The separating-value arithmetic and the true-positive guard — no database, no I/O | [recommender.py](backend/src/tuning/recommender.py) |
| Per-rule performance and the judged hits, one disposition per alert via `DISTINCT ON` | [repository.py](backend/src/tuning/repository.py) |
| Gates, generation, apply-through-maker-checker, dismissal | [service.py](backend/src/tuning/service.py) |
| The four endpoints and their role floors | [router.py](backend/src/tuning/router.py) |
| `tuning_recommendations`, its status enum and its three CHECK constraints | [models.py](backend/src/tuning/models.py) · [0013](backend/alembic/versions/0013_tuning_recommendations.py) |
| The Tuning tab, the proposal panel, the refusal sentences | [features/tuning/](frontend/src/features/tuning/) |

**বাংলা:** হিসাবের অংশটা ইচ্ছে করেই ডেটাবেস থেকে আলাদা রাখা — `recommender.py`
কোনো session চেনে না, শুধু `Judgement` নেয় আর `Assessment` ফেরত দেয়। তাই ২৫টা
ইউনিট টেস্ট কোনো ডেটাবেস ছাড়াই সীমার অঙ্কটা যাচাই করতে পারে।

**English:** The arithmetic knows nothing about the database: it takes a list
of `Judgement` values and returns an `Assessment`. That is why the property
that matters most — a proposal never excludes a confirmed true positive — is
tested 25 ways without a database anywhere near it.

### What was measured - যা মাপা হয়েছে

| Check / যাচাই | Result / ফল |
|---|---|
| Unit tests on the arithmetic | **25 passed**, including overlap refusal, the ±1-minor-unit boundary, the strict operator, the downward `AT_OR_BELOW` move and its own refusal |
| Integration tests on the four endpoints | **14 passed** against a real PostgreSQL, with 12 planted R001 alerts (8 false positives at 1,200,000.00, 4 true positives at 7,500,000.00) |
| Frontend tests | **11 passed** against mocked endpoints, covering the refusal sentence, the money-formatted effect, the role gating and the short-reason rejection |
| Live loop, end to end, through HTTP | 10 open R001 alerts dispositioned (7 false positives at or below 3,911,000.00, 3 true positives at or above 6,076,980.00) → precision **0.3000**, noisy → proposal `ctr_threshold` **1,000,000.00 → 3,911,000.01** → 7 hits excluded, 3 alerts would not exist, **3 true positives retained, 0 given up** |
| The apply path, live | Returned **staged for approval**, created change request `ed2b4290…`, and the engine's threshold was **still 1,000,000.00** until a compliance officer approved it — then version 2 at 3,911,000.01 |
| Schema, live | 16 columns, 6 constraints, 3 indexes, status labels `open / applied / dismissed / superseded` |
| Migration round trip | `0013 → 0012 → head` clean, twice |
| Metric and alert rule | `aml_tuning_recommendations_open` exposed; `promtool check rules` **SUCCESS: 12 rules found** |

### What this does not do - যা এই ব্যবস্থা করে না

| Not done / যা নেই | Why / কেন |
|---|---|
| No multi-parameter optimisation<br>**একসাথে কয়েকটা প্যারামিটার নয়** | Each observable parameter is assessed on its own. R004 has two, and moving both at once is a different problem — a joint boundary over a plane — whose answer is much harder to explain to the officer who has to approve it |
| No per-rule window<br>**প্রতি রুলে আলাদা সময়সীমা নয়** | One window for every rule, so a rule that fires rarely may never clear the minimums inside 90 days. Stated as gap 15 rather than papered over with a smaller minimum |
| Nothing is proposed for R003<br>**R003-এর জন্য কিছু নেই** | A country list is policy. See above |
| No sensitivity analysis<br>**বিকল্প মানের তুলনা নেই** | One value is proposed, not a curve of volume against threshold. A curve is a better tool and a much larger feature; this one answers the narrower question an analyst's verdicts can actually support |
| The recommendation is not re-evaluated as new verdicts arrive<br>**নতুন সিদ্ধান্তে সুপারিশ আপনাআপনি বদলায় না** | Generation is an explicit act by an administrator. An open recommendation is a snapshot of a window, and the row records which window, so a stale one is recognisable rather than quietly drifting |


## 7.8 Notification delivery - সিদ্ধান্ত মানুষের কাছে পৌঁছানো

**বাংলা:** এতদিন সিস্টেমটা সব কিছু **ঠিকঠাক** করত, কিন্তু কাউকে **বলত** না।
একটা critical alert উঠত, একটা filing অনুমোদনের অপেক্ষায় বসে থাকত, একটা rule
পরিবর্তন staged হয়ে থাকত — আর সেগুলো ততক্ষণ অদৃশ্য থাকত যতক্ষণ না কেউ নিজে
ব্রাউজার খুলে তালিকাটা দেখত। দুপুর দুটোয় সেটা সমস্যা নয়; শুক্রবার রাত এগারোটায়
সেটাই সমস্যা। এখন প্রশাসক UI থেকেই গন্তব্য (webhook বা SMTP) যোগ করেন, প্রতিটা
পরিবর্তনের সাথে **একই লেনদেনে** একটা বার্তা outbox-এ লেখা হয়, আর worker সেটা
পাঠায় — ব্যর্থ হলে backoff দিয়ে আবার চেষ্টা করে।

**English:** Every feature up to here decided things correctly and told
nobody. A critical alert, a filing waiting for approval, a staged rule change
— all of them sat in a queue that only exists for somebody who opens a
browser. That is a dashboard, not alerting. This section adds the delivery
path: destinations configured in the UI, a durable outbox written inside the
same transaction as the change it describes, and a worker that drains it with
bounded retries.

### Two decisions that shape everything else - যে দুটো সিদ্ধান্ত বাকি সব ঠিক করে দিয়েছে

| Decision / সিদ্ধান্ত | Why / কেন |
|---|---|
| **The notification row is written in the caller's transaction**<br>**বার্তাটা লেখা হয় কাজটার সাথেই, একই লেনদেনে** | If the filing is approved and the message is sent from a separate step, the two can disagree: the filing commits and the message is lost, or the message goes out for a filing that rolled back. Writing the row through the caller's own session makes "the change happened" and "somebody will be told" a single atomic fact. Nothing is sent from a request path at all — the request only records the obligation |
| **The payload is a pointer, not a disclosure**<br>**বার্তা শুধু ঠিকানা দেয়, তথ্য নয়** | A webhook goes to an endpoint the bank does not control the security of, and SMTP is plain text over somebody else's relay. So a message carries the entity type, its identifier, its status and a console link — never a customer name, account number, amount or narrative. The recipient must sign in to learn anything. A unit test asserts the serialised payload contains none of `account`, `customer`, `amount`, `name`, `narrative`, `nid` |

**বাংলা:** দ্বিতীয় সিদ্ধান্তটা সুবিধার দিক থেকে খারাপ শোনায় — ইমেলে যদি
পরিমাণটা না-ই থাকে, তবে কী লাভ? লাভ হলো: কোন filing, কোন অবস্থায়, আর সেটা
দেখার লিংক। আর্থিক তথ্য সিস্টেমের ভেতরেই থাকে, যেখানে RBAC আর audit log কাজ
করে।

### What can be subscribed to - যে ছয়টা ঘটনা জানানো যায়

| Event | Raised when / কখন | Written by |
|---|---|---|
| `alert.critical` | A screening run raises an alert at critical risk | [screening/service.py](backend/src/screening/service.py) |
| `filing.pending_approval` | A drafted filing is submitted for approval | [filing/service.py](backend/src/filing/service.py) |
| `filing.submitted` | A filing is marked submitted to the regulator | [filing/service.py](backend/src/filing/service.py) |
| `rule_change.pending` | A rule parameter loosening or a disable is staged | [screening/rule_service.py](backend/src/screening/rule_service.py) |
| `watchlist_version.pending` | An uploaded watchlist version awaits approval | [watchlist/service.py](backend/src/watchlist/service.py) |
| `exemption.pending` | A screening exemption awaits approval | [watchlist/service.py](backend/src/watchlist/service.py) |

**English:** The six are not an arbitrary selection. Five of them are the
*pending* half of a maker-checker pair — the exact moments where the system
has deliberately stopped and is waiting for a second human. The sixth is the
only detection outcome urgent enough that waiting for the next shift is a
decision rather than an accident. Everything else stays a queue.

### Exactly-once is not available, so duplicates are made harmless - একবারই যাবে, এমন প্রতিশ্রুতি দেওয়া যায় না

**বাংলা:** HTTP বা SMTP-তে "ঠিক একবার" বলে কিছু নেই — উত্তর আসার আগেই সংযোগ
কাটলে পাঠানো হয়েছে কি না জানার উপায় থাকে না। তাই প্রতিটা সারিতে একটা
`dedupe_key` থাকে আর সেটা unique; একই ঘটনা দ্বিতীয়বার enqueue করলে
`ON CONFLICT DO NOTHING` সেটা নিঃশব্দে ফেলে দেয়।

| Mechanism / কৌশল | What it buys |
|---|---|
| `dedupe_key` unique, inserted with `ON CONFLICT DO NOTHING` | A re-run of the same screening window, or a filing resubmitted at the same `updated_at`, enqueues nothing new. Alert ids are already deterministic ([§17](#17-step-4-deterministic-rule-engine---রুল-ইঞ্জিন)), so `alert.critical` deduplicates on the alert id itself |
| `SELECT … FOR UPDATE SKIP LOCKED` to claim a batch | Two worker processes can drain the same outbox without sending the same row twice and without blocking each other |
| Retries capped at `NOTIFICATION_MAX_ATTEMPTS` (6), then the row is **dead**, not deleted | A permanently broken endpoint stops consuming attempts, and the failure stays visible and retryable by hand instead of disappearing |

### Retryable or permanent - কোন ব্যর্থতা আবার চেষ্টা করার মতো

| Outcome | Webhook | SMTP |
|---|---|---|
| success | 2xx | server accepted every recipient |
| transient — retried | 5xx, 429, 408, timeout, connection error | 4xx SMTP reply, connection error |
| permanent — dead at once on classification, no attempts wasted | any other 4xx (400, 401, 403, 404, 410, 422) | 5xx SMTP reply, unusable channel configuration |

**English:** The distinction is the whole point of having a worker: a 503
means try again, and a 401 means somebody must fix the credential. Treating
both the same way either gives up on a restarting receiver or hammers a
rejecting one for six attempts. Backoff is `30s · 2^(attempts-1)` capped at
30 minutes — 30s, 1m, 2m, 4m, 8m, 16m — **without jitter**, deliberately:
with a handful of channels there is no thundering herd to spread, and a
predictable schedule is one an operator can read off the `next_attempt_at`
column.

### The secret never leaves the row in readable form - গোপন তথ্য কখনো পড়ার মতো অবস্থায় বেরোয় না

**বাংলা:** webhook-এর shared secret আর SMTP-র পাসওয়ার্ড hash করা যায় না —
পাঠানোর সময় আসল মানটাই লাগে। তাই সেগুলো Fernet দিয়ে encrypt করে রাখা হয়
(`NOTIFICATIONS_SECRET_KEY`), আর API-র কোনো response-এ কখনো ফেরত যায় না; UI
শুধু "একটা secret সংরক্ষিত আছে" দেখে।

```python
# crypto.py — one owner for decryption, shared by the API and the worker.
PREFIX = "enc:v1:"                 # versioned, so a second algorithm can coexist
```

| Rule / নিয়ম | Enforced where |
|---|---|
| Secrets are encrypted at rest, never hashed | Delivery needs the original value. Hashing would make the channel unusable |
| No secret field appears in any response | `_channel_out` builds the output field by field rather than dumping the model, so a new config key cannot leak by being added |
| Re-submitting a channel without the secret keeps the stored one | Otherwise every edit of a webhook's headers would silently clear its signature key |
| A webhook URL may not carry credentials, and must be `https` in production | A URL with a password in it ends up in logs, metrics labels and screenshots |
| The signature covers `timestamp + "." + body` | Signing the body alone lets a captured request be replayed forever. Configured headers cannot overwrite the signature or content type |

### Where the code lives - কোডটা কোথায়

| Piece | File |
|---|---|
| Events, statuses, header names | [notifications/constants.py](backend/src/notifications/constants.py) |
| Encryption at rest | [notifications/crypto.py](backend/src/notifications/crypto.py) |
| Channel and delivery tables | [notifications/models.py](backend/src/notifications/models.py) |
| Payload construction and the dedupe key | [notifications/payload.py](backend/src/notifications/payload.py) |
| Webhook and SMTP senders, outcome classification | [notifications/delivery.py](backend/src/notifications/delivery.py) |
| Writing a notification inside a caller's transaction | [notifications/emitter.py](backend/src/notifications/emitter.py) |
| Configuration, validation, test send, outbox reads | [notifications/service.py](backend/src/notifications/service.py) |
| Claiming, sending, backoff, recording the attempt | [notifications/dispatcher.py](backend/src/notifications/dispatcher.py) |
| The 10-second cron job that drains it | [execution/background_worker.py](backend/src/execution/background_worker.py) |
| Destinations and outbox in the console | [features/notifications/](frontend/src/features/notifications/) |

### What was measured - যা মাপা হয়েছে

| Check / যাচাই | Result / ফল |
|---|---|
| Unit tests on senders, signing, payload silence, backoff and encryption | **39 passed**, including the forbidden-substring assertion on the serialised payload and seal/open against a wrong key |
| Integration tests on the ten operations | **27 passed** against a real PostgreSQL and an in-process HTTP receiver |
| Frontend tests | **13 passed** against mocked endpoints |
| Full backend suite after the feature | **851 passed**, coverage **89.07%** (gate 80%) |
| Full frontend suite | **126 passed** |
| Live test send through HTTP | `{"delivered": true, "detail": "SMTP accepted for 1 recipient(s)", "retryable": false}` |
| Live end to end | Filing `STR-2026-000003` submitted for approval → outbox `{"pending": 1}` → the cron job logged `claimed 1, delivered 1, retrying 0, dead 0, skipped 0` → the message arrived in MailHog, subject `[development] Filing awaiting approval` |
| The delivered message's body | Filing id, reference, type, status, a console link, and the sentence that it carries no customer, account or amount detail by design — nothing else |
| Schema, live | `notification_channels` 13 columns / 4 constraints / 3 indexes; `notification_deliveries` 14 columns / 4 constraints / 4 indexes |
| Migration round trip | `0014 → 0013 → head` clean |
| Metrics and rules | Three gauges exposed on `/metrics`; `promtool check rules` **SUCCESS: 15 rules found** |

### What this does not do - যা এই ব্যবস্থা করে না

| Not done / যা নেই | Why / কেন |
|---|---|
| No per-user subscriptions<br>**ব্যবহারকারী-ভিত্তিক সাবস্ক্রিপশন নয়** | A channel is a team destination — a shared mailbox or an incident endpoint — not a person's inbox. Per-user routing needs a notification preference model and an unsubscribe path, which is a feature about people, not about delivery |
| No SMS, Slack or Teams<br>**SMS বা চ্যাট নেই** | Both are webhooks with a vendor-specific body. The generic webhook already reaches them through any receiver that reshapes the payload, and adding vendor adapters would spread the "pointer, not disclosure" rule across several formats to be broken in one of them |
| No digest or rate limit per channel<br>**একসাথে অনেক বার্তা আটকানোর ব্যবস্থা নেই** | A run is capped at 25 critical alerts per batch, which bounds the worst burst, but a noisy rule can still produce 25 messages. A digest needs a window and a summary format, and a summary is the one place where "pointer, not disclosure" is most tempting to break |
| Delivery is not ordered<br>**ক্রম রক্ষা করা হয় না** | `SKIP LOCKED` by design lets a later row overtake a retrying one. The payload carries its own timestamps, so order is recoverable; blocking the queue behind one failing endpoint is not worth the guarantee |
| MailHog is a development container only<br>**MailHog শুধু ডেভেলপমেন্টের জন্য** | It stores mail in memory and shows it to anybody who opens port 8025. It is in `docker-compose.yml` so a clone can watch a real SMTP delivery arrive, and it is marked in the file as something that must never be deployed |

## 7.9 The case file - সিদ্ধান্তের আশেপাশের নথি

**বাংলা:** এতদিন সিস্টেম জানত **রুল কী বলেছে** আর **বিশ্লেষক কী সিদ্ধান্ত
নিয়েছেন** — কিন্তু মাঝখানের কাজটুকু কোথাও লেখা থাকত না। ব্রাঞ্চে ফোন করা হয়েছিল
কি না, গ্রাহক কী বলেছিলেন, কোন কাগজ দেখা হয়েছিল — কিছুই না। তিন বছর পরে একজন
পরিদর্শক "আপনারা কী করেছিলেন?" জিজ্ঞেস করলে উত্তর হতো একটা drop-down থেকে বেছে
নেওয়া একটা শব্দ। এখন প্রতিটা কেসের সাথে **নোট** আর **নথি** রাখা যায় — কিছুই
সম্পাদনা করা যায় না, শুধু কারণ লিখে প্রত্যাহার করা যায়।

**English:** The engine recorded what fired and the disposition recorded
what was concluded. Everything between the two — the call to the branch,
what the customer said, which document was looked at — was nowhere. Asked
three years later what the institution did about an alert, the answer was
one word chosen from a drop-down. This section adds the record in
between: dated notes and stored documents, neither of which can be edited.

### Nothing is edited and nothing is deleted - কিছুই বদলানো বা মোছা যায় না

| Act / কাজ | What happens | Who |
|---|---|---|
| Add a note | Appended with its kind, its author and its timestamp | `analyst` |
| **Retract** a note | The text **stays and is struck through**; a reverser and a reason are added | `supervisor` |
| Attach a document | Stored as `bytea` with its size and SHA-256 | `analyst` |
| Download a document | The bytes, served opaquely, and an **audit entry naming the reader** | `analyst` |
| **Withdraw** a document | The **bytes are destroyed**; the metadata row and the reason stay | `compliance_officer` |

**English:** There is no edit endpoint and no delete endpoint, so neither
is a convention of the frontend. The asymmetry in the right-hand column is
the control: writing to a case file is the work of whoever is doing the
case, and reversing part of it is the work of somebody accountable for the
record. Both reversals need a reason of at least ten characters, enforced
in the API and again by a `CHECK` constraint, because a reversal without a
stated reason is indistinguishable from a cover-up.

**বাংলা:** খেয়াল করুন, প্রত্যাহার করলেও নোটের লেখাটা থেকেই যায়। "আমরা এটা
লিখেছিলাম, তারপর ফিরিয়ে নিয়েছি" — এটাও কেসের ব্যাপারে একটা তথ্য, লুকোনোর জিনিস
নয়।

### The bytes live in their own table - bytes আলাদা টেবিলে থাকে

```text
case_attachments        ← every fact about the document (14 columns)
case_attachment_blobs   ← attachment_id + content, and nothing else
```

**English:** One row each, one-to-one, with the blob table's primary key
*being* the foreign key. Two reasons, and the second matters more than the
first.

| Reason / কারণ | What it buys |
|---|---|
| **Reading** | A five-megabyte `bytea` is stored out of line in TOAST and is not fetched unless the column is selected — but *every* `SELECT *` selects it, and `SELECT *` is what an ORM default, a repository helper and a psql session all emit. With the column in another table, listing a case file **cannot** read twenty documents into memory, because the column is not in the table being read |
| **Erasure** | Withdrawing a document deletes one row from the blob table and leaves the metadata row untouched. `UPDATE … SET content = NULL` would have left a row that no longer distinguishes "withdrawn" from "never stored"; a `DELETE` from one combined table would have destroyed the record along with the bytes. The bytes can be destroyed; the record that they existed, who uploaded them and who destroyed them, cannot |

### Why PostgreSQL and not an object store - কেন ডেটাবেসেই, object store-এ নয়

**বাংলা:** পাঁচ মেগাবাইটের নথি ডেটাবেসে রাখা "ভুল" — এটাই প্রচলিত উত্তর, এবং
বড় পরিসরে কথাটা ঠিক। কিন্তু এখানকার হিসাব আলাদা: নথিটা যে কেসের, সেই কেসের
সাথেই একই লেনদেনে, একই ব্যাকআপে, একই RBAC আর audit-এর ভেতরে থাকে।

| Trade / সুবিধা-অসুবিধা | Here |
|---|---|
| One consistency boundary | A row pointing at an object key that may or may not exist is a second failure mode. Here the document and its record commit together |
| One backup, one restore | A case file restored to a point in time has exactly the documents it had at that point. With an object store, the database and the bucket are restored separately and can disagree |
| One access-control surface | RBAC, the audit chain and the fifteen-day narrative retention already govern this database. A bucket has its own policy, its own logging and its own way of being left public |
| **The cost** | Table size, backup size and restore time grow with the documents. Stated as a number — `aml_case_attachment_bytes_stored` — with an alert rule at 2 GiB that says, in words, that past this point the documents belong in an object store |

**English:** The honest framing is that this is the right trade at this
scale and the wrong one at every scale, so the point at which it stops
being right is a metric and an alert rather than a paragraph somebody
will not read.

### An upload is hostile input until proven otherwise - আপলোড প্রমাণিত না হওয়া পর্যন্ত বিপজ্জনক

An attachment is the only payload in the system that arrives as opaque
bytes from one browser and is handed back to another. The checks run in
this order, and nothing is written until all of them pass:

| Check / যাচাই | Why / কেন |
|---|---|
| Size, first | The cheapest rejection should not require normalising, parsing or hashing several megabytes |
| The name is reduced to a basename | `../../etc/passwd` becomes `passwd`. Nothing here builds a path from it, but a name that *looks* like a path invites a change that does. `.` and `..` are refused outright — `PurePosixPath("../../").name` is `".."`, not the empty string |
| Unicode is normalised to NFC | Two byte sequences for one visible name would otherwise be two different rows |
| Quotes and control characters are **refused, not stripped** | A stripped name silently differs from the uploader's own, and that name is echoed in a `Content-Disposition` header |
| The type is an **allowlist** of five | A denylist is a promise to have thought of every dangerous format, and that list grows without anybody updating the code |
| The extension must agree with the declared type | A `statement.pdf` arriving as `image/png` is either a mistake or an attempt |
| **The leading bytes must agree too** | The declared type comes from the browser and the extension comes from the uploader, so both are *claims*. The magic number is the file. A PDF whose first bytes are `<script` is not a PDF, however it is labelled — and storing it means serving it back to somebody's browser |
| Text has no magic number, so it must **decode as UTF-8** and contain no NUL | A NUL in "plain text" means the file is binary wearing a `.txt` extension |

And on the way out, the download route never serves the stored content
type:

```http
Content-Type: application/octet-stream
Content-Disposition: attachment; filename="statement.pdf"; filename*=UTF-8''statement.pdf
X-Content-Type-Options: nosniff
X-Content-SHA256: 9f2e…
```

**বাংলা:** কেন? কারণ ব্যবহারকারীর দেওয়া একটা ফাইল যদি কনসোলের নিজের origin-এ
ব্রাউজার রেন্ডার করতে পারে এমন content type দিয়ে ফেরত দেওয়া হয়, তাহলে সেটা
সংরক্ষিত XSS — আপলোড করা ফাইলটা কনসোলের session নিয়ে চলতে শুরু করে।

### A read is audited, which is the unusual part - পড়াটাও audit হয়

**English:** Every system records who *wrote* a document. The act with the
most exposure attached to it here is the opposite one: a customer's bank
statement leaving the application. So a download writes an audit entry
naming the reader, the document and its digest, and the digest is
re-verified against the stored bytes on every read — a corrupted document
that reaches a filing is worse than a download that fails with a reason.

The note entry records the note's **length**, not its text. The text is
already stored and readable through the case; copying it into the audit
chain would duplicate customer detail into the one table that is never
amended.

### Where the code lives - কোডটা কোথায়

| Piece | File |
|---|---|
| Note kinds, document kinds, limits | [casework/constants.py](backend/src/casework/constants.py) |
| Upload acceptance, filename sanitising, magic numbers | [casework/upload.py](backend/src/casework/upload.py) |
| The three tables | [casework/models.py](backend/src/casework/models.py) |
| Every query, including the one that destroys bytes | [casework/repository.py](backend/src/casework/repository.py) |
| Roles, reversals, the audited download | [casework/service.py](backend/src/casework/service.py) |
| The seven endpoints and the response headers | [casework/router.py](backend/src/casework/router.py) |
| The panel on the alert screen | [casework/components/CaseFilePanel.tsx](frontend/src/features/casework/components/CaseFilePanel.tsx) |
| Saving bytes and checking them, shared with filing exports | [shared/utils/download.ts](frontend/src/shared/utils/download.ts) |

### What was measured - যা মাপা হয়েছে

| Check / যাচাই | Result / ফল |
|---|---|
| Unit tests on upload acceptance | **38 passed**, including the traversal name, the NFC collapse, HTML declared as PDF, binary wearing `.txt`, and that every rejection names the `file` field |
| Integration tests on the seven operations | **23 passed** against a real PostgreSQL — the bytes round-tripping, the blob row disappearing on withdrawal while the metadata row stays, the partial unique index refusing a duplicate and permitting a re-upload, and the audit entry written by a *download* |
| Frontend tests | **14 passed**, covering the absent edit and delete buttons, the struck-through retracted note, the refused reversal without a reason, and a download whose response carried no checksum |
| Full backend suite | **912 passed**, coverage **89.29%** (gate 80%) |
| Full frontend suite | **140 passed** |
| Schema, live | `case_notes` 10 columns / 7 constraints / 3 indexes; `case_attachments` 14 / 8 / 3; `case_attachment_blobs` 2 / 2 / 1 |
| Migration round trip | `0015 → 0014 → head` clean |
| Metrics and rules | `aml_case_attachment_bytes_stored` plus two counters on `/metrics`; `promtool check rules` **SUCCESS: 17 rules found**; 31 panels provisioned |

### What this does not do - যা এই ব্যবস্থা করে না

| Not done / যা নেই | Why / কেন |
|---|---|
| No virus scanning<br>**ভাইরাস স্ক্যান নেই** | The honest gap. The type and magic-number checks stop a file being *rendered* as something it is not; they do not stop a genuinely malicious PDF being stored and later opened on somebody's desktop. That needs a scanner as a separate service, and pretending five magic numbers are an antivirus would be worse than naming the gap |
| No thumbnails and no in-browser preview<br>**ব্রাউজারে দেখার ব্যবস্থা নেই** | A preview means serving the document under a renderable type, which is the exact thing the download route refuses to do. A viewer that renders in a sandboxed worker is a feature; a `Content-Type: application/pdf` is a vulnerability |
| No full-text search inside documents<br>**নথির ভেতরে খোঁজা যায় না** | Extraction is per-format, and an index of customer documents is a second copy of them with different access control. The notes *are* searchable material and are indexed by kind and date |
| No per-case retention rule<br>**কেস-ভিত্তিক মেয়াদ নেই** | Narratives expire after fifteen days; case documents do not expire at all, because the retention period for AML evidence is set by the regulator rather than by this system, and guessing it would be worse than storing until told otherwise. Withdrawal is the only erasure path, and it is a decision, not a schedule |
| The per-case cap is 20 documents<br>**প্রতি কেসে সর্বোচ্চ ২০টি** | Bounded because the bytes are in the operational database. A case genuinely needing more is a case whose documents belong in the object store the alert rule above points at |

## 7.10 Regulator acknowledgement - পাঠানোর পরে কী হলো

**বাংলা:** আগের সব কাজ শেষ হতো "পাঠানো হয়েছে" লেখা পর্যন্ত। কিন্তু একটা filing
পাঠিয়ে **কোনো উত্তর না পাওয়া** আর পাঠিয়ে **গৃহীত হওয়া** — দুটো ডেটাবেসে ঠিক
একই রকম দেখাত: দুটোরই status `submitted`। অথচ প্রথমটা একটা অপূর্ণ বাধ্যবাধকতা,
দ্বিতীয়টা একটা সম্পন্ন কাজ। এই অংশটা সেই পার্থক্যটা রাখে — নিয়ন্ত্রকের উত্তর
আলাদা একটা অক্ষে (`ack_state`) জমা হয়, প্রতিটা চিঠি একটা করে সারিতে, আর সময়মতো
উত্তর না এলে একটা দৈনিক কাজ নিজে থেকে জানায়।

**English:** Every earlier section ends at "transmitted". The gap that
leaves is simple to state and awkward to notice: a filing that was sent
and ignored and a filing that was sent and accepted are the same row. Both
read `submitted`, and only one of them is finished. This section adds the
other half of the conversation — what came back, when it came back, and
who has still said nothing.

### The regulator's side is a different axis - এটা filing-এর status নয়

| Column / কলাম | What it means | Who moves it |
|---|---|---|
| `filings.status` | **What we did.** Drafted, approved, sent back by our own checker, transmitted | The institution |
| `filings.ack_state` | **What they said.** Awaiting, acknowledged, queried, rejected | The regulator, typed in by a compliance officer |

**English:** They are never collapsed into one column, and the clearest
reason is a word that appears in both: *rejected*. `FilingStatus.REJECTED`
means our own checker refused a draft that never left the building.
`AcknowledgementState.REJECTED` means the regulator refused a report that
**was** transmitted — a live, unmet obligation. Those are opposite facts.
Writing the second over the first would also destroy the record that the
report reached them at all, which is the one fact a regulator is most
likely to ask about.

**বাংলা:** খেয়াল করুন, নিয়ন্ত্রক filing ফিরিয়ে দিলেও `status` থাকে
`submitted` — কারণ সেটা সত্যিই পাঠানো হয়েছিল। যা বদলায় তা হলো `ack_state`।
একটা ফিরিয়ে দেওয়া রিপোর্ট নতুন করে ফাইল করতে হয়, পুরনোটা সম্পাদনা করে নয় —
তাই যা পাঠানো হয়েছিল তার রেকর্ড অবিকল থেকে যায়।

### Their date and our date are both stored - তাদের তারিখ আর আমাদের তারিখ

| Field | Whose | Why both |
|---|---|---|
| `received_at` | **Theirs** — the date the letter carries | The SLA is measured against this. A letter dated the 3rd that somebody logs on the 9th was received on the 3rd |
| `recorded_at` | **Ours** — when the console learned of it | A response logged three weeks after it arrived is a control weakness of a different kind, and the gap between the two columns is the only place it is visible |

**English:** `received_at` is typed in rather than defaulted to now, which
is the only way the deadline can be honest: measuring against the logging
date would quietly flatter every late reply, because the person logging it
is the person who was late. Two bounds are enforced in both the service
and a `CHECK` constraint — it cannot be in the future, and it cannot
predate the transmission it answers.

### The deadline is written at transmission - সময়সীমা পাঠানোর সময়েই লেখা হয়

```python
filing.ack_state  = AcknowledgementState.AWAITING
filing.ack_due_at = ack_due_at(filing.submitted_at, settings)   # stored, not derived
```

**English:** `FILING_ACK_SLA_DAYS` is read **once**, at the moment of
submission, and the resulting instant is stored on the row. Deriving the
deadline on read from the current setting would mean that changing the
setting rewrites the history of what was agreed: raise it from five days
to ten and last month's late filings become punctual; lower it and a
hundred filings become overdue overnight. A deadline is an agreement made
at a point in time, so it is recorded like one. Rows that predate this
feature are backfilled with a state and deliberately **no** deadline — a
deadline that was never agreed cannot be invented — so they appear on the
chase list as waiting and never as overdue.

### Nothing happening is not an event - কিছু না ঘটাটাও খবর

**বাংলা:** এই সিস্টেমের বাকি সব বিজ্ঞপ্তি কোনো একটা অনুরোধের সাথে তৈরি হয় —
কেউ কিছু করেছে, তাই খবর গেছে। কিন্তু "নিয়ন্ত্রক কিছুই বলেনি" — এটা কোনো
অনুরোধের ফল নয়, তাই কোনো অনুরোধ এটা খেয়ালও করতে পারে না। তাই একটা দৈনিক কাজ।

| Trigger / যেখান থেকে | Event | Notes |
|---|---|---|
| A compliance officer logs a refusal | `filing.regulator_rejected` | Written in the same transaction as the response itself |
| A daily job at 06:05 | `filing.acknowledgement_overdue` | One notification per filing **per day**, because the dedupe key carries the date — so a restart, or somebody running the job by hand, does not notify twice |

**English:** The overdue job is the only producer in the system that is
not attached to a request, and it has to be: a filing that was sent and
never answered is precisely *nothing happening*, which no request can
observe. It runs alongside the retention job in the same worker, with
`max_tries=1` — a missed day is better than a duplicate page, and the next
run picks up exactly the same filings anyway. Both payloads carry the
filing reference and a link, never the regulator's words about a
customer's case; the reason sits in the thread, behind the console's own
access control.

### The thread is append-only - চিঠিগুলো যোগ হয়, বদলায় না

**English:** A correction is a further row, because that is what a
regulator actually sends — they do not amend a letter, they send a second
one. There is no update endpoint and no delete endpoint for the
correspondence log, so "what did they tell us, and when?" is answerable
from the table rather than from a backup.

| Sequence / ক্রম | Effect |
|---|---|
| Acknowledged → queried | Both rows kept. `ack_state` becomes `queried` and `acknowledged_at` is **cleared**, because "when did they accept this?" has no answer while a question is open |
| Queried → acknowledged | Both rows kept. The filing leaves the chase list |
| Anything → rejected | Terminal. Further responses are refused with a message that says to re-file rather than to append |

The denormalised `ack_state` on the filing and the row in the log are
written **in one transaction**, so the column is an index over the thread
rather than a second opinion about it — an index that can drift from what
it indexes is worse than no index. The chase query reads the column
through a partial index (`WHERE ack_state IN ('awaiting','queried')`)
rather than aggregating the log for every row.

### What the console shows - কনসোলে যা দেখা যায়

| Surface / পর্দা | What it answers |
|---|---|
| **Awaiting response** tab, badged with the overdue count | "Who do we chase today?" — oldest first, with days waited, filterable to overdue only. The badge counts only the overdue ones: waiting is the normal state of a transmitted filing, and a badge that sits at nine forever is a badge nobody reads |
| The regulator panel on a filing | The full thread, each letter with their date, our logging time, their reference and what they said |
| **Record response** (compliance officer) | A state, their date, their reference and a note — with `awaiting` absent from the list, because it is what a submission starts in and not something anybody sends back |
| The `Regulator` column on the filing list | The state tag beside the filing's own status, so a rejected-but-submitted filing reads as both |

### Where the code lives - কোডটা কোথায়

| Piece | File |
|---|---|
| The state, its wording, and why it is separate from `FilingStatus` | [alerts/constants.py](backend/src/alerts/constants.py) |
| The three columns and the log table | [alerts/filing_models.py](backend/src/alerts/filing_models.py) |
| The deadline, the checks, the chase list, the daily raise | [filing/acknowledgement.py](backend/src/filing/acknowledgement.py) |
| Queries, including the partial-index scan | [filing/repository.py](backend/src/filing/repository.py) |
| The three endpoints, and the route-ordering comment that keeps `/outstanding` reachable | [filing/router.py](backend/src/filing/router.py) |
| The daily job | [execution/background_worker.py](backend/src/execution/background_worker.py) |
| The panel and the modal | [RegulatorAcknowledgementPanel.tsx](frontend/src/features/filings/components/RegulatorAcknowledgementPanel.tsx) |
| The chase list | [OutstandingFilingsTab.tsx](frontend/src/features/filings/components/OutstandingFilingsTab.tsx) |

### What was measured - যা মাপা হয়েছে

| Check / যাচাই | Result / ফল |
|---|---|
| Unit tests on the deadline and the refusals | **37 passed**, including that the same submission yields a five-day and a ten-day deadline under two settings, that `awaiting` is refused as a response, that the submission instant itself is an allowed received date, and that a filing with no stored deadline is never reported late |
| Integration tests on the three endpoints | **19 passed** against a real PostgreSQL — the deadline written by `POST /submitted`, an analyst reading the thread and being refused the write, the `CHECK` constraint refusing a referenceless outcome inserted by raw SQL, a rejection leaving `status = submitted` while `ack_state` becomes `rejected`, and the daily job run twice producing one notification |
| Frontend tests | **14 passed** — ten on the panel and modal (no "Record response" before transmission, no `awaiting` among the choices, the two refusals the database also enforces, both letters kept after a query follows an acceptance) and four on the chase list |
| Full backend suite | **1,121 passed**, coverage **89.47%** (gate 80%) |
| Full frontend suite | **154 passed** |
| Schema, live | `filings` 20 columns; `filing_acknowledgements` 8 columns / 6 constraints / 3 indexes |
| Migration round trip | `0016 → 0015 → head` clean on PostgreSQL 16 |
| Live HTTP probe | Transmission wrote `awaiting` and a deadline five days out; analyst write **403**; `awaiting` **422**; missing reference **422**; future date **422**; pre-submission date **422**; short query **422**; a query **201** then an acknowledgement **201**, leaving `ack_state=acknowledged`, `is_outstanding=false` and the reference promoted onto the filing |
| Metrics and rules | `aml_filings_by_acknowledgement_state` and `aml_oldest_unacknowledged_filing_age_seconds` on `/metrics`, **40 families** total; `promtool check rules` **SUCCESS: 22 rules found**; **36 panels** provisioned, three of them new |
| Audit | Two `filing_acknowledgement_recorded` entries, each carrying the state and `logged_after_days` |

### What this does not do - যা এই ব্যবস্থা করে না

| Not done / যা নেই | Why / কেন |
|---|---|
| Nothing is transmitted and nothing is received<br>**কিছু পাঠানো বা গ্রহণ করা হয় না** | There is no connection to a regulator's intake, so every response here is typed in by somebody reading a letter or an email. The console says so on the screen, because a button labelled "Record response" that looked like it fetched one would be worse than no button |
| No automatic re-filing<br>**স্বয়ংক্রিয় পুনঃফাইলিং নেই** | A rejection ends the thread and a replacement is drafted on the same alert through the ordinary maker-checker path. Copying the refused narrative into a new filing automatically would reproduce whatever the regulator refused |
| The SLA is one number for every filing type<br>**সব ধরনের জন্য একটাই সময়সীমা** | CTR and STR may well carry different windows in a real jurisdiction. The column stores an instant rather than a rule, so per-type windows are a change to one function and no change at all to the data |
| No escalation ladder<br>**ধাপে ধাপে উঁচুতে ওঠার ব্যবস্থা নেই** | An overdue filing notifies the same destinations on day six and on day sixty. Routing by age needs per-user routing, which the notification chapter already names as its own open gap |

## 7.11 Audit head anchoring - audit শিকলের মাথায় সই

**বাংলা:** audit log আগে থেকেই শুধু-যোগ-হয় আর hash-শিকলে বাঁধা। কিন্তু একটা
দুর্বলতা থেকে যেত: যার ডেটাবেসে superuser অধিকার আছে, সে একটা সারি বদলে তারপর
পরের সব সারির hash আবার হিসাব করে ফেলতে পারত — ভেতর থেকে দেখলে শিকলটা তখনো
নিখুঁত। সমাধান হলো শিকলের মাথাটা **ডেটাবেসের বাইরে রাখা একটা চাবি দিয়ে সই করা**।
ডেটাবেস ওই চাবিটা কখনো দেখে না, তাই নতুন করে hash হিসাব করলেও সইটা আর মিলবে না।

**English:** The audit log was already append-only and hash-chained, which
catches an edit — but only from inside. A database superuser could rewrite a
row and recompute every hash after it, and the chain would verify perfectly
against itself. Anchoring closes that: a scheduled job signs the chain head
with a key the database has never held, so recomputing the tail now
contradicts a signature it cannot reproduce.

### What a checkpoint says, and what it deliberately does not - একটা checkpoint কী বলে

A checkpoint is the smallest statement that is useful: **at this instant, in
this environment, the chain's head was sequence N with hash H, and somebody
holding this key said so.** It carries no entry contents, because a signature
over the head already covers every entry before it — that is what a hash chain
is for — and copying entries into it would create a second place where the
record lives.

| Signed field | Why it is in the signature |
|---|---|
| `sequence` | Without it a signature over a hash alone could be replayed against a different point in the chain |
| `chain_head_hash` | The claim itself |
| `signed_at` | A checkpoint without a time cannot bound *when* the chain was intact |
| `environment` | A checkpoint from a staging database must not verify against production. Cross-environment replay is the cheapest attack on a scheme like this, and it costs one field to close |

The payload is serialised with the same `canonical_json` the evidence hash
uses — sorted keys, no spaces, floats refused — so the bytes that were signed
can be rebuilt byte for byte years later by anybody reading the field list.

**বাংলা:** সইয়ের ভেতরে চারটা জিনিস — ক্রম, মাথার hash, সময় আর পরিবেশ। পরিবেশটা
থাকে বলেই staging-এর একটা checkpoint production-এর বিরুদ্ধে মেলে না।

### Three facts, never one boolean - তিনটা তথ্য, একটা হ্যাঁ-না নয়

Verification reports three independent answers, and collapsing them would hide
which one failed:

| Fact | What a failure means |
|---|---|
| `signature_valid` | The stored row was altered, or it was never signed by the key it names |
| `key_is_trusted` | The signature is sound but the fingerprint is not the one configuration pins — a second, unknown key has been used |
| `chain_matches` | The signature and the key are fine, **and the chain no longer agrees with the head that was signed** — this is the tamper case |

A rewritten audit row produces exactly `signature_valid = true`,
`key_is_trusted = true`, `chain_matches = false`, and an integration test
asserts that combination by disabling the append-only trigger, rewriting a
row, re-enabling it and verifying. One boolean would have said only "not
sound".

**বাংলা:** তিনটা উত্তর আলাদা রাখা হয়েছে, কারণ "মেলেনি" বললে কোনটা মেলেনি সেটা
জানা যায় না — আর তদন্তে ওই পার্থক্যটাই গুরুত্বপূর্ণ।

### The decisions behind it - কেন এইভাবে

| Decision / সিদ্ধান্ত | Why / কেন |
|---|---|
| **Ed25519**, not RSA or HMAC | A shared secret (HMAC) would let whoever can verify also forge; signing needs a key that verification does not. Ed25519 keys and signatures are small, the implementation has no parameter choices to get wrong, and the signature is a fixed 64 bytes |
| The key is a **path**, never the key itself in an environment variable | An environment variable appears in process listings, crash dumps, container inspect output and every debug page that prints the environment. A path leaks the location, which is already assumed |
| The public key is stored on the row **and** pinned in configuration | On the row, so an exported checkpoint verifies with no access to this system. In configuration, so a signature made with some *other* key is reported as untrusted rather than quietly accepted |
| `head_sequence` is deliberately **not** a foreign key | A checkpoint must keep describing a row that has been deleted. A foreign key would either block the delete or cascade the evidence away — and the whole point is that a deletion shows up as a gap |
| Checkpoints are append-only in their own right | Their own `forbid_checkpoint_mutation()` trigger, a statement-level `BEFORE TRUNCATE` guard, and `REVOKE UPDATE, DELETE, TRUNCATE`. A checkpoint table that could be edited would be a longer way of trusting the database again. The `REVOKE` alone was not enough and the project found that out by running the statement: a role cannot revoke its own privileges, and the application role owns these tables — see [defect 49](#98-the-fifty-two-defects-found-during-the-build---যে-৫২টি-বাগ-ধরা-পড়েছে) |
| **No outbound call** to a notary or a blockchain | It would make the audit trail depend on a third party being reachable, and send a hash of this deployment's activity outside it. The exportable file is the part of third-party anchoring that is actually useful: copies live elsewhere, verified by anybody, with nothing leaving on a schedule |
| Not run at worker startup | A worker restarting six times in an afternoon would write six checkpoints pinning almost the same head — a longer table, and not a shorter unanchored window |

### The window nothing covers - যে সময়টুকু ঢাকা পড়ে না

A checkpoint says the chain was intact *at that instant*. It says nothing
about the entries written since, so the status endpoint reports
`entries_since_latest` — the unanchored window — and the console shows it as a
number rather than leaving it to be inferred from two timestamps. Signing more
often shortens the window; it never removes it.

**বাংলা:** শেষ checkpoint-এর পরে যত সারি লেখা হয়েছে, সেটুকু এখনো সই করা নয়।
সংখ্যাটা কনসোলেই দেখানো হয়, যাতে কেউ অনুমান না করে।

### The endpoints - এন্ডপয়েন্টগুলো

| Method and path | Role | What it does |
|---|---|---|
| `GET /api/v1/audit/checkpoints/status` | supervisor | Whether signing is configured, the latest checkpoint, and `entries_since_latest` |
| `GET /api/v1/audit/checkpoints` | supervisor | The checkpoints, newest first |
| `POST /api/v1/audit/checkpoints` | **admin** | Sign the current head now. 500 naming `AUDIT_CHECKPOINT_KEY_PATH` when no key is configured, rather than a silent no-op |
| `POST /api/v1/audit/checkpoints/verify` | compliance officer | The three facts, per checkpoint |
| `GET /api/v1/audit/checkpoints/export` | compliance officer | A self-contained JSON download — public keys, the signed field list and the canonicalisation rule. The download is itself audited as `DATA_EXPORTED` |

### The screen - পর্দা

The audit page gained a **Head anchoring** card above the entries: the
anchored sequence, when it was signed, the unanchored window, the trusted
fingerprint, and a table whose verdict column renders the three tags
separately. An unexpected fingerprint is flagged in place. The empty state
distinguishes "signing is not configured" from "configured, nothing signed
yet" — two situations that need different actions from whoever is reading.

### Where the code lives - কোডটা কোথায়

| Piece | File |
|---|---|
| Key loading, the signed payload, sign and verify | [checkpoints.py](backend/src/audit/checkpoints.py) |
| Create, list, verify-all, export, and the three-fact verdict | [checkpoint_service.py](backend/src/audit/checkpoint_service.py) |
| The append-only table | [models.py](backend/src/audit/models.py), migration [0018](backend/alembic/versions/0018_audit_checkpoints.py) |
| The five endpoints | [router.py](backend/src/audit/router.py) |
| The daily job, 03:30, not at startup | [background_worker.py](backend/src/execution/background_worker.py) |
| Key generation, 0600, refuses to overwrite | [audit_checkpoint_key.py](backend/scripts/audit_checkpoint_key.py) — `make audit-checkpoint-key` |
| Offline verification from the chain and the checkpoints | [verify_audit.py](backend/scripts/verify_audit.py) — `make verify-audit` |
| The console card | [CheckpointPanel.tsx](frontend/src/features/audit/components/CheckpointPanel.tsx) |

### What was measured - যা মাপা হয়েছে

| Check / যাচাই | Result / ফল |
|---|---|
| Signed bytes | Asserted byte for byte against `canonical_json`, every field covered |
| Cross-environment and cross-key replay | Both rejected |
| A rewritten chain row | `signature_valid` true, `key_is_trusted` true, `chain_matches` **false** |
| An altered checkpoint row | Fails its own signature |
| Append-only | `UPDATE` and `DELETE` both refused by trigger |
| Signing with no key | Refused with the variable named, not silently skipped |
| Offline verification | An exported file verifies with no access to this system |
| Tests | **20** unit, **12** API, **8** persistence, **8** frontend |

### What this does not do - যা এই ব্যবস্থা করে না

| Not done / যা নেই | Why / কেন |
|---|---|
| Filesystem access still yields the key<br>**হোস্টে ঢুকতে পারলে চাবিও পাওয়া যায়** | Stated rather than hidden. A hardware module or a KMS is the next step, and both are deployment decisions rather than code this project can demonstrate honestly |
| Nothing is said about the interval between checkpoints<br>**দুই checkpoint-এর মাঝের সময়টুকু** | A checkpoint bounds the chain at an instant. Signing more often shortens the unanchored window; it never closes it |
| No third-party notary<br>**বাইরের notary নেই** | Deliberate — see the decisions table. The export is what makes an independent copy possible without an outbound call |

# Part III - The evidence - প্রমাণ ও মূল্যায়ন

**বাংলা:** দাবি শেষ, এবার প্রমাণ। কোন মডেল কেমন করল, কী কী ফাঁক আছে, কোন ৪৯টা
বাগ ধরা পড়েছে, আর ইন্টারভিউতে কী কী জিজ্ঞেস করা হবে।

**English:** The claims are over; this is the proof. Measured model
benchmarks, the gaps, the forty-seven defects found during the build, and the
questions this project invites — including the ones it cannot answer well.

---

# 8. Local Model Benchmarks - লোকাল মডেল বেঞ্চমার্ক

**বাংলা:** একই ১৩টা মডেল, একই ১০টা alert, একই prompt — শুধু `OLLAMA_MODEL`
বদলায়। মোট ১৩০টা আসল inference। তাই টেবিলের পার্থক্যটা মডেলের পার্থক্য,
আর কিছু নয়।

**English:** Thirteen models, the same ten alerts, the same prompt — 130 real
inferences. Only `OLLAMA_MODEL` changes between sweeps, so a difference in
the table is a difference in the model and nothing else.

Every figure below was measured on the machine named under
[Results](#83-results---ফলাফল). None is copied from a vendor benchmark.

**বাংলা:** এই অধ্যায়ের প্রশ্নটা সহজ — **কোন লোকাল মডেলকে STR-এর খসড়া লেখার
দায়িত্ব দেওয়া যায়?** উত্তরটা অনুমান নয়, মাপা। প্রতিটা মডেলকে একই alert, একই
prompt, একই সেটিংস দেওয়া হয়েছে; শুধু `OLLAMA_MODEL` বদলেছে। তাই টেবিলের
পার্থক্যটুকুই মডেলের পার্থক্য।

মনে রাখার মতো একটা কথা: এখানে **গতি সবচেয়ে বড় মাপকাঠি নয়**। যে মডেল দ্রুত
লেখে কিন্তু টাকার অঙ্ক বানায়, সে ধীর ও সঠিক মডেলের চেয়ে খারাপ — কারণ এটা
আর্থিক নথি, ব্লগ পোস্ট নয়।

## 8.1 How to run it yourself - নিজে কীভাবে চালাবেন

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

## 8.2 What is measured, and why - কী মাপা হয় এবং কেন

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

## 8.3 Results - ফলাফল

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
বোঝানো আছে [§5.5](#55-every-benchmark-column-explained---বেঞ্চমার্কের-প্রতিটা-কলাম)-এ।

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

## 8.4 What the numbers say - সংখ্যাগুলো কী বলছে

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

## 8.5 Changing the sweep from .env - .env থেকে বদলানো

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

## 8.6 Choosing a model - কোন মডেল বাছবেন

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

## 8.7 CPU vs GPU, selected from .env - CPU না GPU - .env থেকে নির্বাচন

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

# 9. Honest Assessment - Gaps Defects and What Comes Next - সৎ মূল্যায়ন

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

## 9.1 The verdict in one page - এক পাতায় রায়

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

**The single best thing about it / সবচেয়ে ভালো দিক:** the tests,
benchmarks, query plans and live API sweeps found **49 real defects** during
the build, several of which would each have been a genuine production fault —
one of them a control that silently rejected **71% of correct filings**, and
another a metric whose name contradicted the series it published. That is
more persuasive than any feature list, and
[§9.8](#98-the-fifty-two-defects-found-during-the-build---যে-৫২টি-বাগ-ধরা-পড়েছে)
names every one of them.

**The single weakest thing / সবচেয়ে দুর্বল দিক:** it has **never run against
real data**. Every transaction is synthetic, generated with labelled
typologies precisely so that detection quality can be measured at all — which
makes the recall and precision figures honest about the generator and silent
about reality. Three things would change first on real data: name matching
across transliterations, counterparty names that are inconsistent for the
same entity, and a false-positive rate no synthetic generator predicts. The
containment is that every threshold is administrable from the console rather
than compiled in, so the system is built to be corrected by somebody who
knows better.

**বাংলা:** সবচেয়ে দুর্বল দিকটা আর observability নয় — সেটা এখন আছে
([§7.৫](#75-observability---মেট্রিক-ড্যাশবোর্ড-ও-alert-নিয়ম))। এখনকার সবচেয়ে
দুর্বল দিক হলো, **আসল ডেটার উপর এটা কখনো চলেনি**।

## 9.2 What was asked and what was delivered - যা চাওয়া হয়েছিল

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
| At least 5 local models benchmarked | Done | **13 models**, `.env`-driven, results in [§8.3](#83-results---ফলাফল) |
| Benchmarking configurable from `.env` | Done | `BENCHMARK_MODELS` and five companion variables<br>**বাংলা:** `BENCHMARK_MODELS` আর তার পাঁচটা সঙ্গী ভ্যারিয়েবল |
| A written self-assessment | Done | This chapter, §9.1 to §9.13 |
| Build §4.10 Tier 1 items 1–4 and Tier 2 items 5–9, full stack, every parameter administrable from the frontend | Done | All nine built, each with backend, migration, frontend, tests, metrics, alert rules and a chapter in [§7](#7-the-features-in-detail---প্রতিটি-ফিচার-বিস্তারিত)<br>**বাংলা:** নয়টাই বানানো — প্রতিটার backend, migration, frontend, টেস্ট, metric, alert নিয়ম আর §7-এ একটা করে অধ্যায় |
| A full-project analysis: what exists, what does not, what to improve, what must not be built, and the interview questions each feature invites | Done | [§10](#10-full-project-analysis---পুরো-প্রজেক্টের-বিশ্লেষণ), and the feature chapters were moved out of the RBAC section into §7 so they can be found<br>**বাংলা:** §10; আর ফিচার-অধ্যায়গুলো RBAC-এর ভেতর থেকে সরিয়ে §7-এ আনা হয়েছে, যাতে খুঁজে পাওয়া যায় |
| An accurate ERD of the system as it stands | Done | §4.5 rewritten from the live schema: 28 domain tables in five clustered diagrams, plus the delete policy behind all 43 foreign keys<br>**বাংলা:** চলমান ডেটাবেস থেকেই নতুন করে লেখা — ২৮টা টেবিল, পাঁচটা দলে, আর ৪৩টা foreign key-এর মোছার নিয়ম |
| The impact of the system, stated per role | Done | §4.12, with the measured numbers where they exist and an explicit list of what it does **not** change<br>**বাংলা:** §4.১২ — যেখানে মাপা আছে সেখানে সংখ্যা, আর যা বদলায় **না** তার স্পষ্ট তালিকা |
| A code walk a novice can follow in one reading | Done | §4.13: one structured deposit, thirteen stops, one file per stop, in the order the data moves<br>**বাংলা:** §4.১৩ — একটা লেনদেন, তেরোটা ধাপ, প্রতি ধাপে একটা ফাইল |
| Close the gaps named in §9.5, full stack, every parameter administrable | Done | Seven of the nine open gaps closed in one pass — prompt tests (2), a migration that evolves the partitioned table (3), the three missing frontend screens (4), R005's learned baseline (5), a source-keyed login throttle (6), signed audit checkpoints (8) and the partition calendar job (11). Gap 9 is deferred with the reason stated, gap 10 is a documented cost rather than a defect<br>**বাংলা:** নয়টার মধ্যে সাতটা এক দফাতেই বন্ধ। ৯ নম্বর ইচ্ছে করে পরে, ১০ নম্বর ত্রুটি নয় — মেনে নেওয়া একটা দাম |

Two things were **added** that nobody asked for, and they should be judged on
their own merit rather than counted as requirements met: the hash-chained
audit log and the maker-checker filing control.

**বাংলা:** দুইটা জিনিস চাওয়া হয়নি, তবু যোগ করা হয়েছে — hash-chained audit log
আর maker-checker। এগুলো নিজের যোগ্যতায় বিচার্য, শর্তপূরণ হিসেবে নয়।

## 9.3 Verification evidence - প্রতিটা সংখ্যার পেছনের কমান্ড

**বাংলা:** নিচের প্রতিটা সারি **চালিয়ে** পাওয়া — পড়ে অনুমান করা নয়। কমান্ডটা
সাথেই দেওয়া আছে, যাতে আপনি নিজে মিলিয়ে নিতে পারেন।

**English:** Every row below was executed rather than reviewed. The command
is given so a reader can reproduce it rather than trust it.

| Check | Result | Command |
|---|---|---|
| Backend tests | **1,121 passing**, 89.47% coverage (gate 80%) | `cd backend && pytest` |
| Frontend tests | **193 passing** | `cd frontend && npm test -- --run` |
| Every endpoint the UI calls, against the running stack | **57 checks, all four roles** | `make up && make seed`, then each request replayed with the frontend's own method, path, parameters and body<br>**বাংলা:** স্ট্যাক চালু করে frontend-এর হুবহু অনুরোধগুলো চারটা পদ দিয়ে |
| Backend lint | `ruff check` clean, 105 files formatted | `cd backend && ruff check .`<br>**বাংলা:** `ruff check` পরিষ্কার, ১০৫টা ফাইল ফরম্যাট করা |
| Frontend lint | `eslint --max-warnings 0` clean | `cd frontend && npm run lint`<br>**বাংলা:** একটাও সতর্কবার্তা ছাড়া পরিষ্কার |
| Frontend types | `tsc -b` clean under `strict`, `exactOptionalPropertyTypes` and `noUncheckedIndexedAccess` | `npm run typecheck`<br>**বাংলা:** তিনটা কড়া flag চালু রেখেও টাইপ-পরীক্ষা পরিষ্কার |
| Frontend build | 3.1 s, route-level code splitting | `npm run build`<br>**বাংলা:** ৩.১ সেকেন্ড, route ধরে ধরে কোড ভাগ করা |
| Every endpoint has a screen | **103 operations, 99 with a call site in the console**; the four without are the three orchestrator health probes and one redundant read | `python3` over the feature endpoint maps + the live `/openapi.json`<br>**বাংলা:** ১০৩টা অপারেশনের ৯৯টারই কনসোলে কল আছে |
| Live stack sweep | **47 probes across all four roles** on the running stack — every domain's list and detail reads, the deterministic screen, the RBAC refusals | `scripts` against `docker compose up`<br>**বাংলা:** চালু স্ট্যাকে চার ভূমিকায় ৪৭টা অনুরোধ |
| Every screen photographed per role | **21 screens × 4 roles signed in through the form**; 42 captures kept, one per screen plus a variant wherever the control inventory actually differs, which it does on 14 of them | `make screenshots` → [§6.6](#66-every-screen-control-by-control---প্রতিটি-পর্দা-প্রতিটি-বোতাম)<br>**বাংলা:** ২১টা পর্দা, ৪টা ভূমিকা, ৪২টা ছবি |
| Every control named and attributed | **Every interactive control in those screens inventoried** — label, kind, disabled state, region — and the role tables in §6.6 generated from that inventory rather than written by hand | [docs/images/console/inventory.json](docs/images/console/inventory.json)<br>**বাংলা:** প্রতিটা বোতামের তালিকা যন্ত্রে তৈরি, হাতে লেখা নয় |
| The maker-checker rule, seen rather than claimed | On the approvals queue the **administrator who proposed the change has no Approve button** and a compliance officer does — the database `CHECK` made visible in the interface | [rules-approvals captures](#rule-catalogue--approvals---রুল-তালিকা--অনুমোদন)<br>**বাংলা:** যিনি প্রস্তাব করেছেন, তিনি নিজে অনুমোদন করতে পারেন না — ছবিতেই দেখা যায় |
| The model path, for real | narrative generated by `llama3.1:8b` on live alerts: guardrail passed, Bengali and English summaries written, 97 words | `POST /alerts/{id}/narrative` against the running stack<br>**বাংলা:** আসল মডেল দিয়ে ন্যারেটিভ, guardrail পাশ |
| Degrade path, for real | Ollama answered `500` three times on one alert; the client retried with backoff and the request still returned 200 from the deterministic template | api logs on the live stack<br>**বাংলা:** মডেল সার্ভার ব্যর্থ হলেও অনুরোধ ব্যর্থ হয়নি |
| Append-only, attacked | `UPDATE`, `DELETE` and `TRUNCATE` all refused by triggers on both audit tables | `psql` on the live database<br>**বাংলা:** তিনটা পথেই ডেটাবেস মানা করেছে |
| Migrations | up, down, up clean on real PostgreSQL 16, all nineteen revisions | `alembic upgrade head`<br>**বাংলা:** আসল PostgreSQL 16-এ উপরে-নিচে-উপরে, ঊনিশটা revision-ই |
| Partitioning | 43 monthly partitions plus a default, bounds at UTC midnight | `make psql`<br>**বাংলা:** ৪৩টা মাসিক পার্টিশন আর একটা default, সীমানা UTC মধ্যরাতে |
| Seed idempotency | Second run reports `alerts_new=0` | `make seed` twice<br>**বাংলা:** দ্বিতীয়বার চালালে নতুন alert শূন্য — অর্থাৎ দুইবার ঢোকে না |
| Audit immutability | `UPDATE` and `DELETE` both rejected by trigger | integration tests |
| Tamper detection | An edited row is pinpointed by sequence number | `make verify-audit`<br>**বাংলা:** বদলে ফেলা সারিটা ক্রমিক নম্বর ধরে চিহ্নিত হয় |
| Maker-checker | Self-approval rejected by a database `CHECK` | integration tests |
| Rule throughput | **150,104 txn/sec** over 59,955 transactions, best of 5 | `make bench-deterministic`<br>**বাংলা:** ৫৯,৯৫৫টা লেনদেনে সেকেন্ডে ১,৫০,১০৪ — ৫ বারের সেরা |
| Detection quality | Recall **1.000**, precision **0.9623** — 20 false positives in 530 alerts | `make bench-deterministic`<br>**বাংলা:** ৫৩০টা alert-এ ২০টা মিথ্যা সংকেত, একটাও বাদ পড়েনি |
| LLM-call reduction | **99.68%** against one call per transaction | `make bench`<br>**বাংলা:** প্রতি লেনদেনে একবার ডাকলে যা হতো, তার তুলনায় ৯৯.৬৮% কম |
| Model sweep | **13 models**, quality, latency and guardrail, 130 inferences | `make bench-models`<br>**বাংলা:** ১৩টা মডেল, ১৩০টা আসল inference |
| Guardrail | **0.00%** false reject; 91.70% and 60.94% of fakes caught, 530 cases each | `make bench-deterministic`<br>**বাংলা:** প্রতিটা ক্ষেত্রে ৫৩০টা কেস; সঠিক খসড়া একটাও ভুল করে বাতিল হয়নি |
| Determinism | 530 alert ids and evidence hashes identical across runs | `make bench-deterministic`<br>**বাংলা:** ৫৩০টা alert id আর প্রমাণের hash বারবার চালিয়েও হুবহু এক |
| Wheel build | Succeeds, which is the Docker build step | `pip wheel .`<br>**বাংলা:** সফল — Docker build এই ধাপটাই চালায় |
| Partitioned-table migration | `0017` applied on PostgreSQL **16.16**: `occurred_on` present, the `NOT VALID` → `VALIDATE` constraint in place, the trigger on the parent, and `ix_transactions_account_day` reporting `indisvalid = true` | `alembic upgrade head` on a throwaway database, then `\d aml_core.transactions`<br>**বাংলা:** চালু partitioned টেবিলে কলাম, constraint, trigger আর index — সবই আসল ডেটাবেসে প্রয়োগ করে দেখা |
| Alert rules | **SUCCESS: 22 rules found** across 6 groups | `promtool check rules infra/prometheus/alerts.yml`<br>**বাংলা:** ৬টা দলে ২২টা নিয়ম |
| Dashboard panels | **36 panels** in 4 rows, provisioned from the repository | the dashboard JSON, counted excluding row headers<br>**বাংলা:** ৪টা সারিতে ৩৬টা প্যানেল |
| Audit checkpoint signing | A rewritten chain row is caught with `signature_valid` and `key_is_trusted` true and `chain_matches` **false** — the three facts stay separate | integration tests that disable the append-only trigger, rewrite a row, re-enable it, then verify<br>**বাংলা:** সই ঠিক, চাবি বিশ্বাসযোগ্য, কিন্তু chain মেলেনি — তিনটা তথ্য আলাদা করেই বলা হয় |
| Offline checkpoint verification | An exported file verifies with no access to this system or its database | `GET /audit/checkpoints/export`, then verification from the file alone<br>**বাংলা:** রপ্তানি করা ফাইলটা সিস্টেম ছাড়াই যাচাই হয় |
| Login source throttle | A sweep of distinct identities from one address locks **no account**, the address is refused even with a correct password, and a second address still gets in | integration tests<br>**বাংলা:** এক ঠিকানা থেকে অনেক পরিচয়ে চেষ্টা — কোনো অ্যাকাউন্ট লক হয় না, ঠিকানাটাই আটকায় |
| Velocity baseline | 30 days × 40 transactions ingested, today's 40 raises **no** R005 hit; the snapshot reports `basis=baseline`, median 40 over 31 active days, read from stored history | integration tests<br>**বাংলা:** ইতিহাস থেকে শেখা সীমা — ৪০টা লেনদেনের দিন আর alert তোলে না |

**What is NOT verified / যা যাচাই করা হয়নি:** `docker compose up` end to end.
See [§9.9](#99-what-could-not-be-verified---যা-যাচাই-করা-যায়নি).

## 9.4 What is genuinely strong - যেগুলো সত্যিই শক্ত

**বাংলা:** ছয়টা জায়গা আলাদা করে উল্লেখযোগ্য — প্রতিটার বিস্তারিত গাইডের ভেতরেই
আছে, লিংক দেওয়া হলো।

| Area | Why it holds up | Detail |
|---|---|---|
| **The money layer**<br>**টাকার স্তর** | `NUMERIC(20,2)` to `Decimal` to an exact decimal string to integer paisa to a branded TypeScript `Paisa`. A float is **rejected**, never converted, at every boundary — so a rounding error has nowhere to enter<br>**বাংলা:** কোথাও float গ্রহণ করা হয় না — রূপান্তর নয়, সরাসরি প্রত্যাখ্যান | [§4.4](#44-the-business-logic---all-eleven-rules---এগারোটি-রুল) |
| **The rule engine**<br>**রুল ইঞ্জিন** | Eleven rules in a registry, `as_of` passed as an argument instead of read from the clock, per-rule scoring that cannot be inflated by repetition, and an alert id derived from the evidence hash<br>**বাংলা:** ঘড়ি নয়, argument; আর alert id প্রমাণের hash থেকেই তৈরি | [§17](#17-step-4-deterministic-rule-engine---রুল-ইঞ্জিন) |
| **Reproducibility made checkable**<br>**পুনরাবৃত্তি যাচাইযোগ্য** | Determinism is not asserted in prose — 530 alert ids and evidence hashes are compared across runs by a command anyone can run<br>**বাংলা:** কথায় নয়, কমান্ডে প্রমাণিত | [§9.3](#93-verification-evidence---প্রতিটা-সংখ্যার-পেছনের-কমান্ড) |
| **Controls that live in the database**<br>**ডেটাবেসে বসানো নিয়ন্ত্রণ** | Maker-checker is three `CHECK` constraints and the audit chain is a `BEFORE UPDATE` trigger plus a `REVOKE`. Neither can be bypassed by a new service, a script or a console<br>**বাংলা:** নতুন কোনো সার্ভিস বা স্ক্রিপ্ট এগুলো পাশ কাটাতে পারবে না | [§5.3](#53-maker-checker---the-authority-check---অনুমোদন-যাচাই) |
| **Honest measurement**<br>**সৎ পরিমাপ** | The benchmarks report the unflattering numbers too: 56% average guardrail pass, a model that failed 10 out of 10, and ten of thirteen models missing the word band<br>**বাংলা:** যে সংখ্যাগুলো খারাপ, সেগুলোও ছাপা হয়েছে | [§8.4](#84-what-the-numbers-say---সংখ্যাগুলো-কী-বলছে) |
| **Graceful degradation as a design property**<br>**ভেঙে পড়লেও কাজ চলে** | No model, a bad model, a wrong-format model or a rejected narrative — in every case the alert, its score and its evidence survive untouched and a template is filed<br>**বাংলা:** মডেল ব্যর্থ হলেও alert, স্কোর আর প্রমাণ অক্ষত থাকে | [§4.2](#42-why-rules-decide-and-the-model-only-writes---কেন-ai-সিদ্ধান্ত-নেয়-না) |

## 9.5 The gaps - আঠারোটি ফাঁক

**বাংলা:** রিভিউতে কোনটা আগে উঠবে, সেই ক্রমে সাজানো। প্রতিটার পাশে **তীব্রতা**
লেখা আছে — কারণ সব ফাঁক সমান নয়, আর সবগুলোকে সমান দেখানোটাই অসততা।

**English:** Ordered by how likely each is to be raised in a review, with a
severity on each, because presenting every gap as equally serious is its own
form of dishonesty.

| # | Gap | Severity | What it means, and what is already in place |
|---|---|---|---|
| 1 | **No observability beyond logs — resolved**<br>**লগ ছাড়া কিছু ছিল না — সমাধান হয়েছে** | resolved | Structured logs with request correlation existed; Prometheus metrics, dashboards and health alerting did not. Asked "how would you know in production that it was mis-screening?", the honest answer was "read the logs", which is not an answer.<br>**Resolved:** 40 metric families on `GET /metrics`, a provisioned Grafana dashboard of 36 panels and 22 alert rules, including the three questions a log cannot answer — has screening stopped, is any list in force, is an approved filing sitting unsent — [§7.5](#75-observability---মেট্রিক-ড্যাশবোর্ড-ও-alert-নিয়ম). **Still open:** no OpenTelemetry traces, so a request crossing into the worker queue is still followed by correlation id rather than by span<br>**বাংলা:** এখন মেট্রিক, ড্যাশবোর্ড আর alert নিয়ম আছে; trace এখনো নেই |
| 2 | **The LLM layer was thinly tested — resolved**<br>**LLM স্তরে টেস্ট পাতলা ছিল — সমাধান হয়েছে** | resolved | Adapters, retries and JSON extraction were well covered with a mock transport. The **prompt** was not: no test asserted that the evidence block renders correctly for each rule type, so a change to a rule's evidence contract could silently stop reaching the model.<br>**Resolved:** 64 prompt-layer tests in [backend/tests/unit/test_narrative_prompt.py](backend/tests/unit/test_narrative_prompt.py), built on one hand-written evidence payload per rule R001–R011 — hand-written on purpose, so a change to the contract is a deliberate edit to this file and not a silently-passing test — with a guard test asserting that the payload set equals `rule_ids()`, which fails the day a twelfth rule ships without one. They assert that every figure reaches the prompt verbatim through `canonical_json`, that no float repr leaks into it, that the system prompt keeps the "the verdict is **ALREADY** decided" framing, the figure prohibition and the non-accusatory language, that jurisdiction, regulator and currency come from configuration (re-rendered for Kenya/FRC/KES to prove it), and that all four response keys and the fixed (a)/(b)/(c) ordering survive for every rule type. **Still open:** no automated check against a live model — the sweep in [§8](#8-local-model-benchmarks---লোকাল-মডেল-বেঞ্চমার্ক) is still a manual, offline run<br>**বাংলা:** prompt-এর জন্য ৬৪টা টেস্ট যোগ হয়েছে — প্রতিটা রুলের evidence prompt-এ হুবহু পৌঁছায় কি না, এখন তা যাচাই হয়। চালু মডেলের বিরুদ্ধে স্বয়ংক্রিয় টেস্ট এখনো নেই |
| 3 | **Migration discipline was partly proven — resolved**<br>**migration-এর অভিজ্ঞতা আংশিক ছিল — সমাধান হয়েছে** | resolved | There were sixteen revisions — enums, audit labels, backfills, partial indexes — each with a clean up-down-up round trip, but **none evolved a partitioned table or backfilled data**. In a banking context that discipline on live data is much of the job.<br>**Resolved:** `0017_transaction_occurred_on` adds a derived `occurred_on DATE` to the month-partitioned `transactions` table in five steps, each chosen for what it does **not** lock: (1) a metadata-only `ADD COLUMN` with no default, which does not rewrite the table; (2) a `BEFORE INSERT OR UPDATE OF occurred_at` trigger on the **parent**, created *before* the backfill, so no row written during the backfill is missed; (3) a ctid-batched backfill of 20,000 rows per statement inside `op.get_context().autocommit_block()`, so a long backfill never holds one transaction open against vacuum; (4) `CHECK (occurred_on IS NOT NULL) NOT VALID` followed by `VALIDATE CONSTRAINT`, which takes `SHARE UPDATE EXCLUSIVE` where `SET NOT NULL` would take `ACCESS EXCLUSIVE` and block every writer; (5) `CREATE INDEX … ON ONLY` the parent, then `CREATE INDEX CONCURRENTLY` on each partition and `ALTER INDEX … ATTACH PARTITION`, which is the only way to build an index across a partitioned table without locking out writes — the parent index flips to `indisvalid` once the last partition attaches. Eighteen revisions now, and `upgrade head → downgrade base → upgrade head` is clean on PostgreSQL 16.16. **Still open:** no zero-downtime **rename**; a rename needs a view or a dual-write window, and inventing one with no caller would be a demonstration rather than a migration<br>**বাংলা:** `0017` এখন চালু partitioned টেবিলেই কলাম যোগ করে — trigger আগে, তারপর ব্যাচে backfill, তারপর `NOT VALID` CHECK আর প্রতিটা partition-এ `CONCURRENTLY` index। rename এখনো দেখানো হয়নি |
| 4 | **Frontend tests covered the risky screens, not every screen — resolved**<br>**frontend টেস্ট ছিল, তবে সব পর্দায় নয় — সমাধান হয়েছে** | resolved | 154 tests covered the money utilities, the role guard, the user-administration flows and password rotation — but the three screens an analyst spends the working day in had none: the queue's rendering, the disposition form, and the screening paste box beyond its validator.<br>**Resolved:** 201 frontend tests. [AlertQueuePage.test.tsx](frontend/src/features/alerts/AlertQueuePage.test.tsx) (11) asserts that every filter named in the URL reaches the API as a query parameter and that nothing is narrowed in the browser, that an absent filter is **absent** rather than sent as `false` ("not filtered on" and "only alerts with no STR obligation" are different questions), that `?page=not-a-number` falls back to page 1 instead of sending `offset=NaN` and rendering an empty queue that reads as "nothing is open", that any filter change returns to page 1, and that CTR and STR stay two independent badges. [AlertDetailPage.test.tsx](frontend/src/features/alerts/AlertDetailPage.test.tsx) (9) covers the disposition form: all three fields required with nothing inferred, a rationale under ten characters refused before the request leaves the browser (the database enforces the same floor), the conclusion and the status change sent as **one** request, only the server's `allowed_transitions` offered so the UI never shows an action the API would answer with a 403, and the typed rationale kept when the server refuses — retyping a hundred words of reasoning is how an analyst ends up writing ten. [ScreeningPage.test.tsx](frontend/src/features/screening/ScreeningPage.test.tsx) (7) asserts that a float amount is refused in the browser with the reason rather than by a 422, that the deterministic route is posted to with no `narrate` or `persist` key at all, that both flags default to false and the warning precedes the run, and that a failed run surfaces as an error instead of as "no alerts found"<br>**বাংলা:** ২০১টা টেস্ট — queue, disposition ফর্ম আর screening পর্দা, তিনটাই এখন ঢাকা পড়েছে |
| 5 | **The velocity rule used an absolute limit — resolved**<br>**R005-এ ব্যক্তিগত বেসলাইন ছিল না — সমাধান হয়েছে** | resolved | R005 fired above a configured transactions-per-day count with no per-customer baseline, so a corporate account legitimately transacting 40 times a day tripped it daily.<br>**Resolved:** R005 now carries **two** limits and the day must clear both — the learned one and the absolute floor. [backend/src/screening/baseline.py](backend/src/screening/baseline.py) builds a per-account snapshot of the **median** active-day transaction count over a configurable look-back window (90 days by default), and the applied limit is `max(floor, ceil(median × multiplier))`. The median rather than the mean, because one 300-transaction day in ninety lifts a mean by more than three and a handful of such days would raise the limit until the behaviour being investigated becomes "normal"; a median does not move until half the days move, which is what makes it safe to compute over a window that contains the batch. Only active days count — idle days would collapse every retail baseline to zero — and `median_low` is used so a tie rounds to the **lower**, more sensitive limit. An account with less history than `VELOCITY_BASELINE_MIN_DAYS` falls back to the absolute limit, and the evidence records which basis applied, the median, the active-day count, the window and the multiplier, so an alert can always be read back. The snapshot is read once per run and passed down as an argument, the same discipline as `as_of` and the watchlist snapshot, and a re-posted batch is excluded from its own baseline — counting it twice would raise the median and **loosen** the rule. Covered by 27 unit tests and three integration tests over stored history<br>**বাংলা:** এখন দুটো সীমা — শেখা সীমা (৯০ দিনের সক্রিয় দিনের median × গুণক) আর পরম সীমা; দিনটিকে দুটোই পেরোতে হয়। গড় নয়, median — কারণ একটা বড় দিন গড়কে টেনে তোলে |
| 6 | **No IP-level rate limit on login — resolved**<br>**login-এ IP-ভিত্তিক সীমা ছিল না — সমাধান হয়েছে** | resolved | There was an identity-keyed login throttle (Redis plus a persisted counter), but no limit on the **source**. One password tried against a thousand accounts trips no identity ceiling at all, which is exactly how password spraying is designed to work.<br>**Resolved:** a second counter, `LoginSourceThrottle`, keyed on the request's source address, sharing one `_AttemptThrottle` base with the identity throttle so the lock, expiry and degrade-on-Redis-failure behaviour exist once. The source check runs **before** the Argon2id verification, so a spray is refused cheaply and — the point of the ordering — does not lock out the accounts it sweeps. Its ceiling is deliberately higher (30 in 15 minutes by default) because an address may be a whole office behind one NAT, and a success deliberately does **not** clear it: one correct guess in a sweep is not evidence that the sweep was legitimate. The limit is stated honestly in the code and here — a distributed botnet with one attempt per address defeats per-address counting, and nothing short of device or behavioural signals changes that<br>**বাংলা:** এখন দুটো গোনা হয় — পরিচয় আর উৎস। উৎসের হিসাব Argon2id যাচাইয়ের **আগে** চলে, তাই spray সস্তায় আটকায় এবং যে অ্যাকাউন্টগুলোর উপর দিয়ে যায় সেগুলো লক হয় না |
| 7 | **The filing workflow was incomplete — resolved**<br>**filing-এর API ছিল না — সমাধান হয়েছে** | resolved | `Filing` carries full schema-level maker-checker, but there is no API surface to draft, approve, reject or submit one. The constraints are tested directly against the database; the workflow has no routes. Visible as an asymmetry — the schema promised more than the API delivered.<br>**Resolved:** 18 operations, the full `draft → pending_approval → approved → submitted` lifecycle, three rendered formats and administrable versioned templates — [§7.4](#74-filing-export---ctr-ও-str-নথি-তৈরি)<br>**বাংলা:** schema যা প্রতিশ্রুতি দিত, API তা দিত না। এখন পুরো জীবনচক্র, তিনটা ফরম্যাট আর সম্পাদনাযোগ্য template আছে |
| 8 | **The audit chain was tamper-evident within one database — hardened**<br>**টেম্পার ধরা পড়ত, কিন্তু শুধু একই ডেটাবেসের ভেতরে — শক্ত করা হয়েছে** | resolved | A database superuser could rewrite a row and recompute the tail, and nothing outside the database disagreed. Disclosed repeatedly, with external anchoring on the roadmap.<br>**Resolved:** signed, exportable checkpoints. A daily job signs the chain head — sequence, head hash, instant and environment, canonicalised through `canonical_json` — with an **Ed25519** private key held on the filesystem outside the database, and stores the signature with the public key's fingerprint. Recomputing the tail no longer suffices: an in-database rewrite now contradicts a signature the database never held the key for, and `POST /audit/checkpoints/verify` reports the three facts separately — is the signature valid, is the key the one configuration trusts, does the head still match the chain — because collapsing them into one boolean would hide which of the three failed. `GET /audit/checkpoints/export` emits a self-contained file (public keys, the signed field list and the canonicalisation rule) that verifies offline with no access to this system, and the export is itself audited. Checkpoints are append-only with their own trigger and `REVOKE UPDATE, DELETE, TRUNCATE`, and the status endpoint reports `entries_since_latest`, the window no checkpoint yet covers. **No outbound call to a notary or a blockchain:** anchoring to a third party would make an audit trail depend on a service being reachable, and the project's rule is that nothing leaves the deployment. **Still open, and stated plainly:** filesystem access to the host yields the signing key, and a checkpoint says nothing about the interval between checkpoints<br>**বাংলা:** প্রতিদিন chain-এর মাথা Ed25519 দিয়ে সই হয়, চাবি ডেটাবেসের বাইরে। শুধু tail নতুন করে হিসাব করলে আর মিলবে না। বাইরে কোনো call যায় না |
| 9 | **The narrative length band is not met**<br>**শব্দসীমা মানা হচ্ছে না** | medium-high | Ten of thirteen models missed the 120–320 word band, medians 62–130 words. This is a defect in **this system**, not in the models: the prompt says "be concise" and then, three constraints later, "write at least 120 words". Fix and evidence in [§8.4](#84-what-the-numbers-say---সংখ্যাগুলো-কী-বলছে)<br>**বাংলা:** মডেলের দোষ নয় — prompt-এর ভেতরেই দুইটা পরস্পরবিরোধী নির্দেশ |
| 10 | **`src` as the importable package name**<br>**প্যাকেজের নাম `src`** | low | The backend standard prescribes `from src.auth import ...`, so the package is literally `src`. Unusual outside that standard, and the distribution cannot be published to PyPI as-is without a rename. Chosen for compliance; noted as a cost<br>**বাংলা:** মান মেনে নেওয়া হয়েছে, আর তার দামটাও লেখা আছে |
| 11 | **The partition calendar had a silent expiry — resolved**<br>**পার্টিশনের নীরব মেয়াদ — সমাধান হয়েছে** | resolved | Migration `0001` pre-created monthly partitions for −24 to +18 months and shipped a `create_transaction_partition(date)` helper that **nothing called**. Roughly eighteen months after deployment new rows would land in `transactions_default`, indexed only on its primary key — nothing errors, no alert fires, queries simply stop pruning and get slower.<br>**Resolved:** [backend/src/screening/partitions.py](backend/src/screening/partitions.py) reads the live calendar from `pg_inherits` and extends it idempotently, and a worker cron job runs it daily at 03:15 **and at startup**, because a month boundary crossed while the worker was down must not leave the calendar short until the next slot. Runway is measured by **contiguity, not by the furthest partition**: a hole next month means zero months of runway however far the calendar reaches past it, and a maximum would report eighteen. Two gauges make the expiry impossible to miss — `aml_transaction_partition_months_ahead`, alerting below three months, and `aml_transaction_default_partition_rows`, alerting **above zero** and treated as critical, because a row in the default partition means the correct partition can no longer be attached while that row sits there. The dashboard and the job read the same calendar through the same class, so "runway" has one definition<br>**বাংলা:** এখন প্রতিদিন (এবং worker চালু হওয়ার সময়) calendar বাড়ানো হয়, আর দুটো gauge পাহারা দেয় — কত মাস বাকি, আর default partition-এ কোনো সারি ঢুকল কি না |
| 12 | **The PEP flag was collected, indexed and never used — resolved**<br>**PEP কলাম ছিল, রুল ছিল না — সমাধান হয়েছে** | resolved | `customers.is_pep` is modelled, populated by the generator (~2% of customers) and covered by the composite index `ix_customers_risk_pep` — an index that exists for a query no code runs. A politically exposed person transacting at volume is a standard BFIU indicator, so this is a **detection gap**, not just dead schema. Also the cheapest feature in the repository: column, index and synthetic data all exist, so the work is one rule module<br>**Resolved:** R008 now reads it, with the deliberate restriction that PEP status alone never fires the rule — the cash movement is the trigger and the status is the amplifier. Migration `0006_seed_pep_rule` seeds it; see [§4.4](#44-the-business-logic---all-eleven-rules---এগারোটি-রুল)<br>**বাংলা:** schema দেখে মনে হতো কাজ শেষ — আসলে কোনো রুল কলামটা পড়ত না। এখন R008 পড়ে, আর শুধু পদ থাকলেই alert ওঠে না |
| 13 | **The `admin` role had no capability of its own — resolved**<br>**`admin` পদের কাজ ছিল না — সমাধান হয়েছে** | resolved | `RequireAdmin` existed and no endpoint declared it: a rank that guarded nothing. Now nine endpoints, three invariants and 18 integration tests, plus a password epoch and a temporary-credential gate the original note did not anticipate. Full write-up in [§7.1](#71-user-administration---ব্যবহারকারী-ব্যবস্থাপনা). **Still open:** role changes are not maker-checked — a deliberate decision, and a defensible place to push back<br>**বাংলা:** সমাধান হয়েছে, কিন্তু role বদলানোয় four-eyes নেই — এটা ইচ্ছাকৃত সিদ্ধান্ত |
| 14 | **Layering spread across accounts was undetectable — resolved**<br>**অনেক অ্যাকাউন্টে ছড়ানো layering ধরা যেত না — সমাধান হয়েছে** | resolved | Every rule read one account's own transactions, so a ring of accounts each staying below every threshold was invisible **by construction**, not by oversight. No amount of threshold tuning reaches it: the evidence is the relationship, and no rule could see one.<br>**Resolved:** a directed transfer graph is derived per run from counterparty account numbers, and two deterministic, administrable rules read it — R010 funnel account and R011 circular funds — [§7.6](#76-counterparty-network-detection---লেনদেনের-জাল-থেকে-ধরা). **Still open:** the graph is only as wide as the screening window, and nothing links accounts by name<br>**বাংলা:** প্রতিটা রুল দেখত একটামাত্র অ্যাকাউন্টের লেনদেন, তাই সীমার নিচে থাকা একদল অ্যাকাউন্ট **গঠনগতভাবেই** অদৃশ্য ছিল। এখন প্রতি রানে লেনদেনের গ্রাফ তৈরি হয়, আর R010/R011 সেটা পড়ে |
| 15 | **Dispositions were recorded and never read back — resolved**<br>**নিষ্পত্তি জমা হতো, কেউ পড়ত না — সমাধান হয়েছে** | resolved | Every analyst verdict was stored, audited and then used for nothing but a precision number on a dashboard. The thresholds that produced the false positives stayed exactly where they were, so the same rule kept raising the same alert for the same reason, and the only way to change it was for somebody to notice by hand. A monitoring system that cannot learn from its own reviewers is a system whose precision is fixed on the day it ships.<br>**Resolved:** each rule template now declares which parameter its evidence can be measured against, and a recommender reads the judged hits in a window to propose the value that separates the confirmed false positives from the confirmed true ones — refusing outright when the two overlap — [§7.7](#77-threshold-tuning-from-analyst-dispositions---বিশ্লেষকের-সিদ্ধান্ত-থেকে-সীমা-শেখা). **Still open:** the window is wall-clock, not per-rule, so a rule that fires rarely needs a longer history than the default 90 days before it clears the minimums<br>**বাংলা:** বিশ্লেষকের প্রতিটা সিদ্ধান্ত জমা থাকত, কিন্তু যে সীমার কারণে মিথ্যা সংকেতটা উঠেছিল সেটা অপরিবর্তিত থাকত — তাই একই রুল একই কারণে একই alert তুলতেই থাকত। এখন প্রতিটা টেমপ্লেট বলে দেয় তার কোন প্রমাণ কোন প্যারামিটারের সাথে মেলানো যায়, আর সেটা থেকেই সুপারিশ তৈরি হয় |
| 16 | **Nothing was ever pushed — resolved**<br>**কোনো খবর কখনো নিজে থেকে যেত না — সমাধান হয়েছে** | resolved | Every outcome the system produced waited in a queue. A critical alert, a filing one approval away from being filed, a staged rule change — all of them were visible only to somebody who had already decided to look. The system could therefore be completely correct and completely silent through a weekend, and the gap was not detection or governance but the last metre between a decision and the person responsible for it.<br>**Resolved:** destinations are configured in the console, each of the six notable events writes a row into a durable outbox **inside the same transaction as the change it describes**, and a worker drains it every ten seconds with classified retries and a dead state that stays visible — [§7.8](#78-notification-delivery---সিদ্ধান্ত-মানুষের-কাছে-পৌঁছানো). **Still open:** a channel is a team destination, so there is no per-user routing and no digest; a noisy rule can still produce up to 25 messages from one run<br>**বাংলা:** সিস্টেম সব ঠিক করত, কিন্তু কাউকে বলত না — পুরো সপ্তাহান্ত নিখুঁতভাবে চুপ থাকতে পারত। এখন প্রতিটা উল্লেখযোগ্য ঘটনার সাথে একই লেনদেনে একটা বার্তা outbox-এ লেখা হয়, আর worker সেটা পাঠায় |
| 17 | **The work around a decision was nowhere — resolved**<br>**সিদ্ধান্তের আশেপাশের কাজটুকু কোথাও ছিল না — সমাধান হয়েছে** | resolved | The engine recorded what fired and the disposition recorded what was concluded, and everything in between was absent: the call to the branch, what the customer said, which document was examined. An examiner asking what the institution actually did about an alert would have received one word from a drop-down and a rationale field. Worse, the evidence an analyst had relied on — a statement, a scanned form — lived in somebody's mailbox rather than in the case.<br>**Resolved:** dated notes and stored documents against each alert, **append-only** — a note is retracted rather than edited and a document is withdrawn rather than deleted, both naming a reverser and a reason; documents are `bytea` in a table of their own, every upload is checked against its own leading bytes, and a download writes an audit entry — [§7.9](#79-the-case-file---সিদ্ধান্তের-আশেপাশের-নথি). **Still open:** no virus scanning, so the checks stop a file being *rendered* as something it is not but not a genuinely malicious document being stored; and no retention rule, because the period is the regulator's to set<br>**বাংলা:** রুল কী বলেছে আর বিশ্লেষক কী ঠিক করেছেন — দুটোই থাকত, মাঝের কাজটুকু কিছুই না। এখন প্রতিটা কেসের সাথে নোট আর নথি থাকে, কিছুই বদলানো যায় না, আর নথি পড়লেও সেটা audit-এ ওঠে |
| 18 | **The record stopped at "sent" — resolved**<br>**রেকর্ড "পাঠানো হয়েছে" বলেই থেমে যেত — সমাধান হয়েছে** | resolved | A filing that was transmitted and ignored and a filing that was transmitted and accepted were the same row: both read `submitted`, and only one of them was finished. `regulator_ack_ref` was a free-text column with no workflow, no deadline and no way to ask "what have we reported and heard nothing about?" — which is the question a regulator asks first. The failure mode was silence on both sides: nobody chased, and nothing noticed that nobody had chased.<br>**Resolved:** the regulator's side is its own axis (`ack_state`), each letter is a row in an append-only correspondence log carrying **their** date beside ours, the response deadline is written at transmission rather than derived from the current setting, and a daily job raises the ones past it — [§7.10](#710-regulator-acknowledgement---পাঠানোর-পরে-কী-হলো). **Still open:** nothing is transmitted or received automatically, so every response is typed in from a letter; the SLA is one number for every filing type; and an overdue filing notifies the same destinations on day six as on day sixty, because routing by age needs the per-user routing gap 16 already names<br>**বাংলা:** পাঠিয়ে উত্তর না পাওয়া আর পাঠিয়ে গৃহীত হওয়া — ডেটাবেসে দুটোই দেখতে এক রকম ছিল। এখন নিয়ন্ত্রকের উত্তর আলাদা অক্ষে, প্রতিটা চিঠি আলাদা সারিতে, আর সময়সীমা পাঠানোর সময়েই লেখা হয় |

## 9.6 Improvement opportunities ranked - উন্নতির সুযোগ ক্রম অনুসারে

**বাংলা:** ক্রমটা (রিভিউয়ারের চোখে মূল্য) ÷ (পরিশ্রম) দিয়ে ঠিক করা। এই ক্রমেই
করুন।

**English:** Ranked by reviewer impact divided by effort. Do them in this
order.

| # | Work | Effort | Why here |
|---|---|---|---|
| 1 | **Prometheus metrics and one Grafana dashboard — done**<br>**মেট্রিক ও একটা ড্যাশবোর্ড — হয়ে গেছে** | done | Closed gap 1. Screening throughput, alerts by rule and risk level, narrative latency and outcome, guardrail verdicts, queue depth by status, request latency and error rate — plus the metric the original note did not think to ask for: *how long since a screening run finished at all*. Ships with the Prometheus and Grafana containers, the dashboard JSON and the alert rules in the repository, so a clone starts with the dashboard rather than with instructions for building one — [§7.5](#75-observability---মেট্রিক-ড্যাশবোর্ড-ও-alert-নিয়ম)<br>**বাংলা:** সবচেয়ে বড় ফাঁকটা বন্ধ হয়েছে, আর মাপগুলো একবারের বেঞ্চমার্ক থেকে চলমান দৃশ্যে বদলেছে |
| 2 | **A migration that evolves a partitioned table — done**<br>**partitioned টেবিল বদলানোর migration — হয়ে গেছে** | done | Closed gap 3, and it turned out to be the one item on this list with a caller already waiting: R005's learned baseline needs a per-account, per-day count, and grouping on `date(occurred_at)` cannot use an index. `0017` adds `occurred_on DATE`, maintained by a trigger, backfilled in ctid batches, constrained with `CHECK … NOT VALID` then `VALIDATE`, and indexed per partition with `CONCURRENTLY` before attaching to the parent — [§9.5 gap 3](#95-the-gaps---আঠারোটি-ফাঁক)<br>**বাংলা:** কলাম যোগ, backfill, আর partition-ভিত্তিক index — তিনটাই আসল কাজে লেগেছে, শুধু দেখানোর জন্য নয় |
| 3 | **Frontend flow tests with MSW — done**<br>**MSW দিয়ে flow টেস্ট — হয়ে গেছে** | done | Closed gap 4. The queue's URL-driven filters and server-side paging, the disposition form's three refusals, and the screening screen's float-amount rejection and opt-in flags — 27 tests across the three screens an analyst actually works in, 201 frontend tests in all<br>**বাংলা:** তিনটা পর্দাতেই টেস্ট বসেছে, মোট ২০১টা |
| 4 | **Build the filing API**<br>**filing-এর API** | 1 day | Draft, approve, reject, submit — maker-checker enforced at the service layer with the constraint behind it, each step audited. Completes the compliance story the schema already tells<br>**বাংলা:** schema-র প্রতিশ্রুতিটা API দিয়ে পূরণ করা |
| 5 | **Fix the narrative word band, then re-sweep**<br>**শব্দসীমা ঠিক করে আবার মাপা** | 2 hours plus a sweep | **The one item deliberately left open.** State the band as the first constraint, pass the rule-hit count so the model can scale, lower `NARRATIVE_MIN_WORDS` to a figure two rule hits can honestly fill, then re-run `make bench-models` and replace [§8.3](#83-results---ফলাফল). Deferred rather than forgotten: changing the prompt invalidates every number in [§8](#8-local-model-benchmarks---লোকাল-মডেল-বেঞ্চমার্ক), and a thirteen-model sweep has to be re-run in the same session as the fix or the chapter becomes a mixture of two prompts. Gap 9 stays open until that sweep happens<br>**বাংলা:** ইচ্ছে করেই বাকি রাখা। prompt বদলালে §৮-এর সব সংখ্যা অচল হয়ে যায়, তাই ঠিক করা আর নতুন করে মাপা — দুটো একসাথেই করতে হবে |
| 6 | **Prompt-rendering tests — done**<br>**prompt রেন্ডার টেস্ট — হয়ে গেছে** | done | Closed gap 2. 64 tests, one evidence payload per rule R001–R011, with a guard test that fails the day a rule ships without one — so the guardrail's input contract is now held in place by something other than care<br>**বাংলা:** ৬৪টা টেস্ট, প্রতিটা রুলের জন্য একটা করে evidence |
| 7 | **OpenTelemetry traces across API, worker and database**<br>**প্রান্ত থেকে প্রান্ত trace** | 1–2 days | Shows a request crossing the async boundary into the queue. Strong signal, more setup than metrics<br>**বাংলা:** শক্তিশালী, তবে metrics-এর চেয়ে বেশি খাটুনি |
| 8 | **A disposition-driven threshold recommendation — done**<br>**নিষ্পত্তি থেকে থ্রেশহোল্ড সুপারিশ — হয়ে গেছে** | done | Closed gap 15. Per-rule precision over a window, a proposed value for the parameter the evidence can be measured against, and the effect stated as what **would have happened** to the alerts already judged — never as a forecast. The loop ends at a human: the recommendation is applied through the same maker-checker path as any other rule change, so an administrator proposes and an officer approves — [§7.7](#77-threshold-tuning-from-analyst-dispositions---বিশ্লেষকের-সিদ্ধান্ত-থেকে-সীমা-শেখা)<br>**বাংলা:** মানুষ deterministic রুল টিউন করছে — এটাই এখানকার সবচেয়ে আকর্ষণীয় ভাবনা ছিল, আর এখন এটা বানানো; সুপারিশ নিজে থেকে কিছু বদলায় না |
| 9 | **A live demo deployment**<br>**চালু ডেমো** | half a day | A public URL does more for a recruiter than any README paragraph. Fly.io or Render free tier with `LLM_PROVIDER=gemini`, because a 4.7 GB local model will not fit a free-tier VM<br>**বাংলা:** ফ্রি VM-এ ৪.৭ GB মডেল ঢুকবে না, তাই cloud provider |
| 10 | **Implement the PEP rule R008 — done**<br>**R008 বানানো — হয়ে গেছে** | done | Closed gap 12. The column, the composite index and the synthetic data already exist, so this is one rule module and its tests — **the best value-to-effort ratio in this list**. It sits last only because it was found after the ranking was written, and silently reordering published findings would hide that<br>**বাংলা:** আসলে এটার অনুপাত সবচেয়ে ভালো; শেষে আছে শুধু এই কারণে যে ক্রমটা লেখার পরে এটা ধরা পড়েছে |
| 11 | **Counterparty network detection — done**<br>**লেনদেনের জাল থেকে ধরা — হয়ে গেছে** | done | Closed gap 14, and the only item on this list that adds a *new class* of detection rather than improving an existing one. A graph derived per run, two rules reading it, bounded search with an explicit `search_truncated` flag, and evidence that names the accounts and amounts it was built from — [§7.6](#76-counterparty-network-detection---লেনদেনের-জাল-থেকে-ধরা)<br>**বাংলা:** এই তালিকার একমাত্র কাজ যা **নতুন ধরনের** শনাক্তকরণ যোগ করে, পুরোনোটা উন্নত করে না |
| 13 | **Alerting on the events that matter — done**<br>**যে ঘটনাগুলো জানানো দরকার — হয়ে গেছে** | done | Closed gap 16, and the cheapest item on the list to get subtly wrong. The interesting part is not the HTTP call, it is that the notification row is written by the caller's own session, so "the filing was approved" and "somebody will be told" commit or roll back together; and that the message carries an identifier and a link rather than the case, because a webhook endpoint and an SMTP relay are not places customer data belongs — [§7.8](#78-notification-delivery---সিদ্ধান্ত-মানুষের-কাছে-পৌঁছানো)<br>**বাংলা:** আসল কাজটা HTTP ডাকা নয় — বার্তাটা কাজের সাথেই একই লেনদেনে লেখা, আর বার্তায় কেসের তথ্য না দিয়ে শুধু লিংক দেওয়া |
| 12 | **Schedule the partition helper — done**<br>**পার্টিশন helper-কে সময়মতো চালানো — হয়ে গেছে** | done | Closed gap 11. A daily arq cron job that also runs at startup, a calendar read from `pg_inherits` and measured by contiguity rather than by the furthest partition, and two gauges — months of runway, and rows that landed outside the calendar — so the fuse is visible rather than silent<br>**বাংলা:** এখন প্রতিদিন চলে, আর দুটো gauge পাহারা দেয় |

| 14 | **The case file — done**<br>**কেসের নথি — হয়ে গেছে** | done | Closed gap 17. The interesting decisions are not the CRUD: the record is append-only with no edit or delete endpoint at all, so "a case file cannot be rewritten" is a property of the API rather than a convention of the interface; the document bytes sit in their own table so that withdrawing one destroys the bytes and keeps the record; and a *download* is audited, which is the only read this system records — [§7.9](#79-the-case-file---সিদ্ধান্তের-আশেপাশের-নথি)<br>**বাংলা:** আকর্ষণীয় অংশটা CRUD নয় — সম্পাদনার কোনো endpoint-ই নেই, নথির bytes আলাদা টেবিলে, আর নথি **পড়লেও** সেটা audit-এ ওঠে |
| 15 | **Regulator acknowledgement — done**<br>**নিয়ন্ত্রক কী বলল — হয়ে গেছে** | done | Closed gap 18, and the last Tier 2 item. Two decisions carry it. The response deadline is **stored at transmission** rather than derived on read, so changing the configured window cannot retroactively make last month's filings late or punctual — a deadline is an agreement made at a point in time. And the overdue notification comes from a daily job rather than a request, because a filing that was sent and never answered is precisely *nothing happening*, which no request can observe — [§7.10](#710-regulator-acknowledgement---পাঠানোর-পরে-কী-হলো)<br>**বাংলা:** সময়সীমা পাঠানোর সময়েই লেখা হয় — সেটিংস বদলালেও পুরনো filing-এর হিসাব বদলায় না; আর "কিছুই ঘটেনি" কোনো অনুরোধ খেয়াল করতে পারে না, তাই দৈনিক একটা কাজ সেটা জানায় |

Thirteen of the fifteen are done. What is left is item 5, the narrative word
band — held back on purpose, because the fix invalidates every number in §8 and
the sweep has to be re-run with it — and items 7 and 9, traces and a live demo,
which are additions rather than repairs.

**বাংলা:** পনেরোটার মধ্যে তেরোটা শেষ। বাকি আছে ৫ নম্বর (শব্দসীমা — ইচ্ছে করেই,
কারণ ঠিক করলেই §৮-এর সব সংখ্যা আবার মাপতে হবে), আর ৭ ও ৯ নম্বর — trace আর চালু
ডেমো, যেগুলো মেরামত নয়, বাড়তি সংযোজন।

## 9.7 Risks for a public showcase - পাবলিক repo-র ঝুঁকি

**বাংলা:** এটা একটা পাবলিক repo — তাই ঝুঁকিগুলো কোডের নয়, প্রকাশের।

| Risk | Status |
|---|---|
| Employer-internal content leaking<br>**প্রতিষ্ঠানের ভেতরের তথ্য বেরিয়ে যাওয়া** | Handled. The two supplied standards folders are gitignored, because the frontend standard names internal module paths, file line counts and auth token names<br>**বাংলা:** দুইটা standards ফোল্ডারই gitignore করা |
| A real `.env` committed<br>**আসল `.env` commit হওয়া** | Handled. Both excluded, and a CI job fails the build if a tracked `.env` appears<br>**বাংলা:** CI-ই build ফেল করিয়ে দেবে |
| Secrets in `.env.example`<br>**উদাহরণ ফাইলে গোপন তথ্য** | Handled. Every credential key is a placeholder, and CI asserts it<br>**বাংলা:** সব জায়গায় placeholder, আর CI সেটা যাচাই করে |
| Over-claiming in the documentation<br>**ডকুমেন্টে বাড়িয়ে বলা** | Handled. "Portfolio project, not production" is stated, and every number is labelled as measured on one machine<br>**বাংলা:** প্রতিটা সংখ্যার পাশে "এই মেশিনে মাপা" লেখা |
| GitHub shows no landing page<br>**GitHub-এ landing page নেই** | Resolved. The README was renamed to `README.md`, the only name GitHub renders as a landing page, and every cross-reference was updated with it<br>**বাংলা:** GitHub শুধু `README.md` নামটাই দেখায় |
| Numbers a reader cannot reproduce<br>**পাঠক মিলিয়ে দেখতে পারবেন না** | Handled. Every figure has a command next to it — see [§9.3](#93-verification-evidence---প্রতিটা-সংখ্যার-পেছনের-কমান্ড)<br>**বাংলা:** প্রতিটা সংখ্যার পাশে কমান্ড |
| Stale benchmark figures after a code change<br>**কোড বদলালে পুরনো সংখ্যা রয়ে যাওয়া** | **Partial.** `make bench` runs in CI but is not asserted against a threshold, because CI runners vary too much for a performance gate to mean anything<br>**বাংলা:** আংশিক। CI-তে চলে, কিন্তু কোনো সীমার বিরুদ্ধে যাচাই হয় না — CI মেশিন বড্ড অস্থির |

## 9.8 The fifty two defects found during the build - যে ৫২টি বাগ ধরা পড়েছে

**বাংলা:** এই তালিকাটাই এই repo-র সবচেয়ে বিশ্বাসযোগ্য অংশ। প্রতিটা বাগ ধরা
পড়েছে **টেস্ট, বেঞ্চমার্ক, query plan বা endpoint sweep** দিয়ে — চোখ বুলিয়ে নয়।
একটা ফিচার-তালিকা যা বলতে পারে না, এই তালিকাটা সেটাই বলে: সিস্টেমটা সত্যিই
চালানো হয়েছে।

**English:** Forty-five real defects, found by the tests, the model
benchmark, a query plan, a full endpoint sweep, a 500-case deterministic
sweep, a migration that would not finish, a new feature built on top of the
engine, one header a browser could not read and one metric label that was
not the label it looked like, two benchmarks that were measuring a
configuration the product never runs, a constraint that forbade a state
the system itself produces, a logging library whose reserved keyword silently
collided with a domain field, two type errors that only the production
image build could see, and a helper called with the wrong kind of argument
that the type checker accepted — rather than by inspection. Grouped here by what found them, which is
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
| 24 | **The guardrail read account numbers as monetary amounts** | `ACC-003149` yields `3149`, which clears the BDT 1,000 money floor, is checked against the evidence, is not found — and **rejects a perfectly accurate narrative**. Account numbers are `ACC-%06d`, so every account from `001000` up was affected. Measured on 530 alerts: a **71.4% false-rejection rate** on narratives whose every figure was genuinely correct. It passed the original 3-case benchmark purely because those alerts had low serial numbers (`ACC-000136` yields `136`, below the floor). Fixed by stripping any token containing both a letter and a digit before extraction; false rejection is now **0.00%**<br>**বাংলা:** `ACC-003149` থেকে `3149` বের হয়, যা ১,০০০ টাকার সীমা পেরোয়, প্রমাণে খোঁজা হয়, পাওয়া যায় না — আর **একটা সম্পূর্ণ সঠিক খসড়া বাতিল হয়ে যায়**। অ্যাকাউন্ট নম্বর `ACC-%06d` ছকে, তাই `001000` থেকে উপরের সব অ্যাকাউন্টই আক্রান্ত। ৫৩০টা alert-এ মাপা: **৭১.৪% মিথ্যা প্রত্যাখ্যান**। আগের ৩-কেসের বেঞ্চমার্কে ধরা পড়েনি শুধু এই কারণে যে ওই alert-গুলোর ক্রমিক নম্বর ছোট ছিল। এখন **০.০০%** |

### Found by driving the live API exactly as the UI does - সত্যিকারের API চালিয়ে ধরা

**বাংলা:** স্ট্যাক চালু করে, seed করে, তারপর frontend যে অনুরোধগুলো পাঠায়
হুবহু সেগুলোই চারটা পদ দিয়ে পাঠিয়ে — ৫৭টা যাচাই। টেস্ট আর typecheck দুটোই
সবুজ ছিল, তবু এই দুইটা এভাবেই ধরা পড়ল।

**English:** The stack up, seeded, then every request the frontend makes sent
with the same method, path, parameters and body, under all four roles — 57
checks. Both of these survived a green test suite and a clean typecheck,
because neither is visible from either side alone.

| # | Defect / বাগ | Why it mattered / কেন গুরুত্বপূর্ণ |
|---|---|---|
| 25 | **A token minted in the same second as a password change was refused as stale** | `iat` is whole seconds (RFC 7519) while `password_changed_at` keeps microseconds, so a login at 12:00:00.7 carried `iat` 12:00:00 and compared as *older* than a password set at 12:00:00.4. Effect: creating an account and signing into it within that second returned **200 on login and 401 `password_rotated` on every request after it** — a brand-new account that simply did not work, and the forced-rotation screen could never be reached. Fixed by carrying the password epoch in the token itself at microsecond precision and comparing it exactly; a pre-existing token without the claim falls back to a whole-second comparison so a deploy does not sign everyone out<br>**বাংলা:** `iat` থাকে গোটা সেকেন্ডে, আর `password_changed_at`-এ মাইক্রোসেকেন্ড — তাই একই সেকেন্ডে বানানো টোকেন পুরনো হিসেবে গণ্য হতো। ফল: নতুন অ্যাকাউন্টে **login 200, তারপর প্রতিটা অনুরোধে 401** — অর্থাৎ অ্যাকাউন্টটা আদৌ কাজ করত না। সমাধান: টোকেনেই মাইক্রোসেকেন্ড-নির্ভুল password epoch বসিয়ে হুবহু মেলানো |
| 26 | **The audit screen showed a verify button a supervisor could never use** | Reading the trail requires `supervisor`, but re-walking the chain requires `compliance_officer`. The page was gated at the former and the button was ungated, so every supervisor saw a primary action that answered 403 on click. Now wrapped in the shared `RoleGuard`, which renders it disabled with the reason for roles below the floor<br>**বাংলা:** ট্রেইল পড়তে লাগে `supervisor`, কিন্তু চেইন যাচাই করতে লাগে `compliance_officer`। পাতাটা প্রথমটায় আটকানো ছিল, বোতামটা কোথাও আটকানো ছিল না — তাই প্রতিটা supervisor এমন একটা বোতাম দেখত যা চাপলেই 403। এখন `RoleGuard`-এ মোড়া, কারণসহ নিষ্ক্রিয় দেখায় |

### Found by reading the SQL the ORM emitted - ORM-এর SQL পড়ে ধরা

| # | Defect | Would have caused |
|---|---|---|
| 18 | `rule_ids.any()` could not use the GIN index built for it | The queue's rule filter compiled to `'R002' = ANY(rule_ids)`, which PostgreSQL can only answer with a sequential scan, so the `ix_alerts_rule_ids_gin` index created in migration 0001 was dead weight. Verified on 200,000 rows: `= ANY` planned a Parallel Seq Scan, `@>` a Bitmap Index Scan. Now `.contains()`, which compiles to `@>` — the operator GIN actually indexes<br>**বাংলা:** queue-র rule ছাঁকনি `'R002' = ANY(rule_ids)`-এ রূপ নিত, যার উত্তর PostgreSQL কেবল sequential scan দিয়েই দিতে পারে — তাই migration 0001-এ বানানো `ix_alerts_rule_ids_gin` index-টা অকেজো পড়ে ছিল। ২ লাখ সারিতে যাচাই: `= ANY` দিল Parallel Seq Scan, `@>` দিল Bitmap Index Scan। এখন `.contains()`, যা `@>`-তে রূপ নেয় — GIN সত্যিই যে operator-টা index করে |

**#18 is the one no test could have caught**, and it is the most instructive
of the forty-three. The tests passed with the defect in place, because a
sequential scan returns exactly the right rows — just slowly. Correctness and
performance had to be checked separately. **An index is only real if a query
plan says so.**

**বাংলা:** #18 কোনো টেস্টেই ধরা পড়ত না — sequential scan ঠিক উত্তরই দেয়, শুধু
ধীরে। শুদ্ধতা আর গতি আলাদা করে যাচাই করতে হয়। **index আছে কি না, সেটা query
plan বলে — migration ফাইল নয়।**

One more, found while fixing the above: there was no `.dockerignore` anywhere,
so the frontend build was uploading 301 MB of `node_modules` — and a
host-built `node_modules` would have been layered under a Linux `npm ci`.

### Found by a migration that would not finish - আটকে যাওয়া migration দিয়ে ধরা

**বাংলা:** `alembic downgrade` চিরকাল ঝুলে রইল। `pg_stat_activity`,
`pg_locks` আর `pg_blocking_pids` ঘেঁটে দেখা গেল একটা API সেশন
**idle in transaction** অবস্থায় লক ধরে বসে আছে। কারণটা migration-এ নয়,
অ্যাপ্লিকেশনের সবচেয়ে কেন্দ্রীয় ফাংশনে।

| # | Defect / বাগ | Why it mattered / কেন গুরুত্বপূর্ণ |
|---|---|---|
| 27 | **A cancelled request leaked its transaction, and the lock with it** | `session_scope` caught only `Exception`, but `asyncio.CancelledError` is a `BaseException` — so when a client disconnected mid-request, or a timeout fired, the handler unwound without a commit *and* without a rollback. PostgreSQL kept the session **idle in transaction**, holding every lock it had taken, and the next DDL waited behind it forever. One disconnected browser tab could stall a deployment's migration. Fixed with a `BaseException` branch that rolls back and closes under `asyncio.shield`, so the cleanup itself cannot be cancelled, plus a server-side `idle_in_transaction_session_timeout` as a second line of defence<br>**বাংলা:** `session_scope` কেবল `Exception` ধরত, কিন্তু `CancelledError` হলো `BaseException` — তাই ক্লায়েন্ট সংযোগ কাটলে বা timeout হলে commit-ও হতো না, rollback-ও না। PostgreSQL সেশনটাকে **idle in transaction** রেখে দিত, সব লক ধরে — আর পরের DDL অনন্তকাল অপেক্ষা করত। একটা ব্রাউজার ট্যাব বন্ধ হলেই deploy-এর migration আটকে যেতে পারত। সমাধান: `asyncio.shield`-এর ভেতরে rollback ও close, যাতে পরিষ্কার করার কাজটাই বাতিল না হয়; সাথে সার্ভারেই `idle_in_transaction_session_timeout` |

**বাংলা — বাগটা যে সত্যিই ছিল, তার প্রমাণ:** [test_session_scope.py](backend/tests/unit/test_session_scope.py)-এ
৯টা টেস্ট — সফল পথ, domain error, cancellation, `KeyboardInterrupt`, আর
rollback নিজেই ব্যর্থ হলে। ফিক্সটা সরিয়ে দিলে এর **তিনটা ফেল করে**, আর
ব্যর্থতার বিবরণে দেখা যায় সেশনে শুধু `['close']` ঘটেছে — commit বা rollback
কিছুই নয়। লিকটা হুবহু পুনরুৎপাদন করা যায়।

**English:** Nine tests cover the scope, including cancellation and a failing
rollback. With the fix removed, three fail and record only `['close']` on the
session — the leak reproduces exactly.

### Found by driving the filing export from a browser's point of view - ব্রাউজারের দৃষ্টিতে export চালিয়ে ধরা

**বাংলা:** এই বাগটা কোনো টেস্টে ধরা পড়ত না, কারণ টেস্ট আর API একই origin-এ
চলে। ধরা পড়েছে প্রশ্নটা করে: "ব্রাউজার আসলে এই header-টা **পড়তে** পারে তো?"

**English:** This one could not have been caught by any test in the suite,
because a test client and the API share an origin. It was found by asking
whether the browser can actually *read* the header the control depends on.

| # | Defect / বাগ | Why it mattered / কেন গুরুত্বপূর্ণ |
|---|---|---|
| 32 | **The download checksum was invisible to the console, so the check passed by default** | The API sets `X-Content-SHA256` on a produced document and the console hashes the bytes to compare. But the console is served from another origin, and the header was missing from the CORS `expose_headers` — so `headers.get(...)` returned `null`, and the client's `expected === null \|\| …` treated "nothing to compare" as a pass and reported "its checksum matches the stored document". A control that silently does nothing is worse than no control, because somebody relies on it. Four document headers are now exposed, a `verified`/`checked` pair replaces the single boolean so an unverifiable download says so, and an integration test asserts the exposure list<br>**বাংলা:** header-টা ব্রাউজার পড়তেই পারত না, তাই যাচাই "পাস" দেখাত — অথচ কিছুই মেলানো হয়নি |

### Found by building the watchlist feature on top of the engine - তালিকা স্ক্রিনিং বানাতে গিয়ে ধরা

**বাংলা:** নতুন একটা ফিচার পুরনো কোডের উপর বসালে পুরনো কোডের লুকোনো ভুলগুলো
বেরিয়ে আসে। এই চারটা সেভাবেই ধরা পড়েছে — তিনটা নতুন কোডে, একটা পুরোনো
পাইপলাইনে, আর ওই পুরোনোটাই সবচেয়ে গুরুতর।

**English:** A new feature on old code is itself a test of the old code. Three
of these are in the new matcher, one is in a pipeline that had been running
since the beginning, and that one is the serious one.

| # | Defect / বাগ | Why it mattered / কেন গুরুত্বপূর্ণ |
|---|---|---|
| 28 | **A screening run was never committed before narration began** | `ScreeningService.run` persisted its alerts and then called the model inside the *same* transaction, although the module docstring claimed narration happened outside it. A dropped connection during a six-minute local-model run rolled the **entire run** back — observed for real: the watchlist seeded immediately before it came back with **0 rows**. The fix commits after the deterministic stage whenever a model will be called, and wraps the narrative write in its own `try/except SQLAlchemyError` that rolls back and logs rather than raising. Re-seeding then showed the list active **while narration was still running**, which is the proof<br>**বাংলা:** alert জমা হওয়ার পর একই লেনদেনের ভেতরেই LLM ডাকা হতো — সংযোগ ছিঁড়লে **পুরো run** মুছে যেত। সত্যিই ঘটেছে, এবং ঠিক করার পর প্রমাণও পাওয়া গেছে |
| 29 | **Alias de-duplication kept the first hit, not the best one** | `rank_candidates` collapsed candidates by `entry_id` keeping whichever was seen first, so an **exact** match on an alias could be discarded in favour of a weaker fuzzy match on the primary name of the same entry. Found by inspection, before it could be mistaken for the matcher simply "missing" a name<br>**বাংলা:** একই এন্ট্রির উপনামে হুবহু মিল থাকলেও দুর্বল মিলটাই রাখা হতো |
| 30 | **An exact match reported its score as `1`, beside a fuzzy `0.9492`** | `Decimal("1")` and `Decimal("0.9492")` are both exact, but a column mixing `1` and `0.9492` reads as two different measurements. The constants are now quantised to four places, so every score in the evidence and on screen has the same shape<br>**বাংলা:** একই কলামে `1` আর `0.9492` দেখলে মনে হয় দুটো আলাদা মাপ — এখন সব স্কোর চার ঘরে |
| 31 | **The determinism probe could verify a rule that had produced nothing** | The generated rule check replayed a fixed 40-account prefix of the portfolio. For a rule that fires on roughly 1 account in 120, that prefix routinely contained **zero** hits, and "replayed with no mismatch" over zero hits is not a determinism result. It now scans the portfolio until it has five accounts with real hits<br>**বাংলা:** যে rule ১২০টায় একবার ধরে, তার জন্য প্রথম ৪০টা অ্যাকাউন্টে প্রায়ই কিছুই থাকত না — শূন্য hit রিপ্লে করে "মিল আছে" বলাটা কোনো প্রমাণ নয় |

### Found by instrumenting the service - মাপ বসাতে গিয়ে ধরা

**বাংলা:** মাপ বসানো নিজেই একটা পরীক্ষা: কোন route-এ অনুরোধ গেল, সেটা লেবেল
করতে গিয়েই দেখা গেল framework যা দেয় তা পুরো পথ নয়।

**English:** Instrumenting something is a way of reading it. Labelling a
request by its route turned out to need more than the framework hands you.

| # | Defect / বাগ | Why it mattered / কেন গুরুত্বপূর্ণ |
|---|---|---|
| 33 | **Route labels collapsed to the router's own path, so different endpoints shared one series** | `scope["route"].path` reads as the full path on a top-level route and as the **relative** one under an included router — `/rules`, not `/api/v1/rules`. Two routers declaring the same tail would have been counted as one route, and every dashboard query would have silently aggregated them. Caught by an integration test that asserted the template rather than trusting the attribute; the label is now rebuilt by taking the leading segments of the concrete path the pattern does not account for, which holds whatever the framework names its internals<br>**বাংলা:** nested router-এর ক্ষেত্রে framework কেবল আপেক্ষিক পথ দেয়, তাই দুইটা আলাদা endpoint একই সিরিজে মিশে যেত — টেস্টে ধরা পড়েছে, attribute-টাকে বিশ্বাস না করে |

### Found by building two rules that read a graph - গ্রাফ-ভিত্তিক রুল বানাতে গিয়ে ধরা

**বাংলা:** নতুন ধরনের ইনপুট (একটা সম্পর্ক, একটা সারি নয়) যোগ করতে গিয়ে তিনটা
বাগ বেরিয়ে এল — আর তার দুটোই পুরোনো কোডে, নতুনটায় নয়।

**English:** Adding a new *kind* of input — a relationship rather than a row —
exposed three defects, two of them in code that had been passing for weeks.

| # | Defect / বাগ | Why it mattered / কেন গুরুত্বপূর্ণ |
|---|---|---|
| 34 | **The generated boundary check read the threshold off `Settings` instead of off the rule's own spec** | `network_min_fan_in` exists on `Settings` for every rule, so the generated pre-activation check happily probed R011 — a cycle rule that declares no fan-in at all — for a fan-in boundary, and reported the rule as FAILED. A check that asks a rule about a parameter it does not declare measures nothing and blocks a correct rule. The probe now asks the rule's `parameters_spec` what it actually declares<br>**বাংলা:** `Settings`-এ প্যারামিটারটা সব রুলের জন্যই থাকে, কিন্তু রুলটা সেটা ঘোষণাই করে না — তাই একটা সঠিক রুল "ব্যর্থ" দেখাত |
| 35 | **Hashed evidence carried the graph's own size, so a correctly reproduced alert replayed as diverged** | The hit embedded the run's account, transfer and transaction counts. Those grow as data arrives, so `POST /screening/verify/{id}` on a perfectly reproduced alert reported `reproducible: false` — the one claim the whole audit chain rests on, quietly broken by three harmless-looking numbers. Hashed evidence now carries a constant scope note; the counts are reported per run outside the hash. Caught by replaying a persisted network alert against the live API, then pinned by a unit test that grows the graph around an existing alert and asserts the evidence does not move<br>**বাংলা:** প্রমাণে গ্রাফের নিজের মাপ ছিল; ডেটা বাড়লেই মাপ বদলায়, তাই সঠিকভাবে পুনরুৎপাদিত alert-ও "মিলছে না" বলত |
| 36 | **Both benchmarks screened without KYC profiles or the demo watchlist, so two rules were permanently silent** | The deterministic runner passed only `income_by_customer`, and the throughput script passed profiles but no watchlist. R008 and R009 therefore never fired in either benchmark: recall read **0.8157 with 141 false negatives** against planted typologies the engine would have caught in production, and throughput was measured on a code path the product never runs. Published numbers that flatter by omission are worse than no numbers. Both runners now build their inputs through one shared helper; recall returned to **1.0000 with 0 false negatives** and every figure in this guide was re-measured<br>**বাংলা:** দুটো বেঞ্চমার্কই এমন পথে চলত যা আসল সিস্টেম কখনো চালায় না — R008 আর R009 চুপ ছিল, তাই পাতানো কেস "মিস" হিসেবে গোনা হতো |

### Found by letting the tests write a decision back into the database - সিদ্ধান্ত ডেটাবেসে লিখতে গিয়ে ধরা

**বাংলা:** নতুন টেবিলটার শর্ত কাগজে ঠিক দেখাচ্ছিল। টেস্ট চালানোর পরেই বোঝা গেল,
শর্তটা এমন একটা অবস্থাকে নিষিদ্ধ করছে যেটা সিস্টেম নিজেই তৈরি করে।

**English:** Both defects were in code that reviewed cleanly. One was a CHECK
constraint that forbade a state the service itself produces; the other only
appears when the whole suite runs in one database, which is the only way it
ever runs in CI.

| # | Defect / বাগ | Why it mattered / কেন গুরুত্বপূর্ণ |
|---|---|---|
| 37 | **A CHECK constraint forbade the one status transition nobody decides** | The table was written with `(status = 'open') = (decided_by IS NULL)` — read as "anything not open was decided by somebody", which is true of `applied` and `dismissed` and false of `superseded`. A recommendation is superseded when a newer one replaces it: the system does that, not a person, so `decided_by` stays null. Generating a second recommendation for the same rule therefore failed with an `IntegrityError`, surfacing as a generic 409 that named a constraint rather than a cause. Fixed in the model and in migration `0013` to `(status IN ('applied','dismissed')) = (decided_by IS NOT NULL)`, with the comment that nobody *decides* a supersede. The lesson is narrower than "test your constraints": a status enum with four members needs the constraint written against all four, not against the two the author had in mind<br>**বাংলা:** শর্তটা বলত "open ছাড়া সবকিছুর পেছনে একজন মানুষ আছে" — কিন্তু `superseded` অবস্থাটা সিস্টেম নিজেই বানায়, সেখানে কোনো মানুষ নেই। তাই একই রুলের জন্য দ্বিতীয় সুপারিশ তৈরি করতে গেলেই `IntegrityError`। চারটা অবস্থার enum-এর শর্ত চারটা ধরেই লিখতে হয় |
| 38 | **A committed test fixture left a second active administrator, and a different file's test failed** | The tuning integration tests create an admin and commit it, because the service under test reads it back in another session. Two tests in `test_user_admin.py` assert that the **last** active administrator cannot be deactivated or demoted — a real invariant of the user domain. Both passed in isolation and failed in the full run, where the committed admin made the guard's precondition false. No production code was wrong; the suite was lying about which invariant held, which is worse than a red test, because the order it appears in decides whether you see it. Fixed with a module-scoped fixture that deactivates every `tuning-%@example.com` account afterwards, mirroring what the rule-admin suite already did<br>**বাংলা:** টেস্টের জন্য বানানো admin-টা commit হয়ে যেত, ফলে "শেষ admin-কে নিষ্ক্রিয় করা যাবে না" শর্তটা অন্য ফাইলের টেস্টে ভেঙে যেত। আলাদা চালালে পাস, একসাথে চালালে ফেল — আর কোন ক্রমে চলছে তার উপর ফলাফল নির্ভর করাটা লাল টেস্টের চেয়েও খারাপ |

### Found by wiring a feature into five existing services - পাঁচটা সার্ভিসে জোড়া লাগাতে গিয়ে ধরা

**বাংলা:** নতুন কিছু বানানোর চেয়ে পুরোনো কোডে জোড়া লাগানোর সময়েই বেশি বাগ
বেরোয়। এই তিনটে ধরা পড়েছে একটা লগ লাইন চালাতে গিয়ে আর production image
বানাতে গিয়ে — দুটোর একটাও সাধারণ টেস্ট রান ধরেনি।

**English:** None of the three were found by reading the code, and two of them
were not found by the type checker either — only by building the image the way
CI builds it.

| # | Defect / বাগ | Why it mattered / কেন গুরুত্বপূর্ণ |
|---|---|---|
| 39 | **A structured-logging library's reserved key collided with a domain field** | The emitter logged the notification with `notification_event` spelled simply as `event`, which is exactly the key structlog uses for the log message itself. The result was `TypeError: meth() got multiple values for argument 'event'` raised **inside the request that had just written the outbox row** — so a correct notification became a failed request. Found by the integration suite, not by any unit test, because the unit tests never reached a configured logger. The field was renamed; the lesson is that a logging call is application code and a reserved word in a library's vocabulary is a name collision like any other |
| 40 | **An explicit `undefined` is not an absent key, and only the image build said so** | The channel form passed `{ url: channel?.url }` as `initialValues`. Under `exactOptionalPropertyTypes` that is `string \| undefined`, which is **not** assignable to an optional `string` — the type system draws a distinction the object literal erases. `npx tsc --noEmit` was clean; `npm run build`, which runs `tsc -b` with the project references the Dockerfile uses, failed with TS2375. Each optional key is now spread conditionally. The real finding is the process one: the type check that matters is the one the deployed image runs |
| 41 | **A test fixture had been missing a required field since the previous feature, and nothing failed** | A test object for the tuning page predated the `open_recommendation_id` field and never gained it. Vitest does not type-check, and `tsc --noEmit` on the app did not reach the test file, so the break sat latent through an entire feature and surfaced only when the next image build ran `tsc -b` across every reference. Test files are source files; a type error in one is a type error |

### Found by building the case file - কেসের নথি বানাতে গিয়ে ধরা

**বাংলা:** দুটোই এমন কোড, যা পড়তে একদম ঠিক লাগে। একটা ধরা পড়েছে টেস্টে, আর
অন্যটা ধরা পড়েছে একটা টেস্ট লিখতে গিয়ে — "`../../` দিলে কী হয়?" প্রশ্নটার
উত্তর যা ভেবেছিলাম, তা ছিল না।

**English:** One was caught by a test and the other by *writing* a test —
asking what `../../` reduces to, and getting a different answer from the
one the code assumed.

| # | Defect / বাগ | Why it mattered / কেন গুরুত্বপূর্ণ |
|---|---|---|
| 42 | **A helper was called with the wrong kind of argument, and the type checker agreed** | The shared `validatedValues(form)` takes a *form instance*; three handlers in the new panel passed the submitted **values** instead. TypeScript accepted it — structural typing matched `T` against the values object — so each handler received a `Promise` where it expected an object and sent `{}` as the request body. The API answered 422 for a note that had been typed correctly, and the only visible symptom was a validation error that made no sense. Found by the MSW tests asserting what the request body actually contained, which is the whole reason those tests assert bodies rather than call counts |
| 43 | **A path reduced to its basename can still be `..`** | `sanitise_filename` relied on `PurePosixPath(raw).name` to discard directory components, which it does — except that `PurePosixPath("../../").name` is `".."`, not the empty string. A filename of `..` would therefore have passed every check and been written into the column that is echoed in a `Content-Disposition` header. Nothing in this system builds a path from a stored filename, so the impact was latent rather than live; the fix refuses `.` and `..` outright, and the test that found it is the one that asked what a pure traversal reduces to |

### Found by shipping the acknowledgement feature - পাঠানোর পরের হিসাব বানাতে গিয়ে ধরা

**বাংলা:** দুটোই এমন ভুল, যা কোনো টেস্ট ধরেনি — একটা ধরা পড়েছে চালু সিস্টেমের
`/metrics` পড়ে, আর অন্যটা ধরা পড়েছে Docker image বানাতে গিয়ে, যেখানে টাইপ-পরীক্ষা
লোকাল কমান্ডের চেয়ে কড়া।

**English:** Neither was caught by a test. One was caught by *reading* the
running system's `/metrics`, and the other by the image build, whose type
check turned out not to be the type check being run locally.

| # | Defect / বাগ | Why it mattered / কেন গুরুত্বপূর্ণ |
|---|---|---|
| 44 | **A metric's name claimed less than the metric published** | The gauge was registered as `aml_filings_awaiting_acknowledgement` with a `state` label, and the query behind it counted filings in **all four** states — so the running system published `aml_filings_awaiting_acknowledgement{state="acknowledged"} 1`, which reads as a contradiction and would be read as one on a dashboard at three in the morning. Worse, two alert rules deliberately matched `state="rejected"` and `state="queried"` on that name, so the breakdown was both intended and wrongly described. Caught by reading the exposition on the live stack rather than by any assertion. Renamed to `aml_filings_by_acknowledgement_state`, with the help text and both alert rules updated — the whole reason the breakdown is wider than the name suggested is that "how many has the regulator refused?" has no series at all if the answered rows are filtered out<br>**বাংলা:** নামটা বলত "উত্তরের অপেক্ষায়", অথচ ভেতরে চারটা অবস্থারই হিসাব ছিল — চালু সিস্টেমে `state="acknowledged"` লেখা একটা সারি বেরিয়ে এসেছিল, যা নিজের নামের সাথেই সাংঘর্ষিক |
| 45 | **The local type check and the build's type check were not the same check** | `npx tsc --noEmit` reported a clean tree while `npm run build` — which the Docker image runs — failed with two real errors: a `valueStyle` prop passed as `undefined` under `exactOptionalPropertyTypes`, and a possibly-undefined query result dereferenced inside a branch TypeScript does not narrow. The bare command picks up the root config; the build runs `tsc -b` across the project references, which is where the strict app settings actually live. Both errors were genuine and both would have shipped as a broken image rather than a caught mistake. The lesson is about the command, not the code: `tsc -b` is now what gets run before an image build<br>**বাংলা:** লোকাল `tsc --noEmit` পরিষ্কার বলত, অথচ image build দুটো আসল টাইপ-ভুল ধরেছে — কারণ দুইটা আলাদা কনফিগ পড়ছিল। ভুল দুটোই সত্যিকারের ছিল |

### Found by the pull request's own CI run - PR-এর CI চালাতে গিয়ে ধরা

**বাংলা:** দুটোই এমন ভুল, যা লোকাল মেশিনে কখনো দেখা যেত না। একটা শুধু ধীর
মেশিনে ফেল করে, আর অন্যটা শুধু ছোট পর্দায় ভুল দেখায়। দুটোই CI-এর log-এ হাজার
লাইন নিরীহ আবর্জনার নিচে চাপা পড়েছিল — তাই আবর্জনাটাও উৎসেই সরানো হয়েছে।

**English:** Neither could be seen on a developer's machine. One fails only
on a slower one, the other renders wrongly only on a narrower screen, and
both were buried under thousands of lines of harmless noise in the CI log —
so the noise was removed at its source as part of the fix.

| # | Defect / বাগ | Why it mattered / কেন গুরুত্বপূর্ণ |
|---|---|---|
| 46 | **Every page test was one second away from failing on a slower machine** | Testing Library polls for an element for one second before giving up, and that ceiling is independent of the test's own timeout — a test allowed thirty seconds still fails after one if it is waiting on `findBy…`. Locally a filings page mounted, answered its mocked requests and painted its table inside that second; on a shared CI runner it did not, and the suite failed with `Unable to find role="button" and name /^open$/i` — a message that points at the component when the fault is the clock. The worst kind of red: correct code, correct test, failing only on the slower machine, where the tempting reaction is to weaken the assertion. The polling ceiling is now five seconds and the test timeout thirty, both set once in the test setup rather than per test<br>**বাংলা:** Testing Library একটা এলিমেন্টের জন্য মাত্র এক সেকেন্ড অপেক্ষা করে, আর সেটা টেস্টের নিজের সময়সীমার সাথে সম্পর্কহীন। লোকাল মেশিনে এক সেকেন্ডেই পাতা আঁকা হয়ে যেত, CI-এর ধীর মেশিনে হতো না — তাই সঠিক কোড আর সঠিক টেস্ট নিয়েও বিল্ড লাল হতো |
| 47 | **A full-width field rendered half width, and said so only in the console** | Three `Descriptions` blocks declared `span: 2` for fields that cannot be read in half a row — an evidence list, a change reason, a regulation reference — while their column count was a responsive object resolving to **one** column on a phone. antd clamps a span that exceeds the space left in the row and carries on, logging `Sum of column span in a line not match column`. So on a narrow screen those fields were silently cramped, and on a wide one any such field arriving after an odd number of half-width fields was cramped too. The fix resolves the column count explicitly with `Grid.useBreakpoint()` and derives every span from it, so a field asking for the whole row asks for exactly the number of columns there are; the evidence table additionally groups its wide fields so that each one starts a fresh row<br>**বাংলা:** তিনটা জায়গায় পুরো সারি জোড়া ফিল্ড অর্ধেক চওড়ায় আঁকা হচ্ছিল — ফোনে সবসময়, আর বড় পর্দায় তখন, যখন তার আগে বেজোড় সংখ্যক ছোট ফিল্ড থাকত। antd চুপচাপ ছেঁটে দিত, শুধু console-এ একটা লাইন লিখে |

#### The noise that hid them - যে আবর্জনা এগুলো ঢেকে রেখেছিল

**বাংলা:** একই CI log-এ হাজার হাজার লাইন "Error: Not implemented:
window.getComputedStyle" ছাপা হচ্ছিল। ওটা কোনো ব্যর্থতা নয় — antd scrollbar
মাপতে `::-webkit-scrollbar` pseudo-element চায়, jsdom যা বোঝে না, উপেক্ষা করে,
তবু প্রতিবার সাত লাইনের একটা stack ছাপে। **যে সতর্কবার্তা সবসময় বাজে, সেটা
মানুষকে log পড়া বন্ধ করতে শেখায়** — তাই উৎসেই থামানো হয়েছে।

**English:** The same log carried thousands of lines of
`Error: Not implemented: window.getComputedStyle(elt, pseudoElt)`. None of
them was a failure: antd measures the scrollbar by asking for the
`::-webkit-scrollbar` pseudo-element, and jsdom reports that to the console
and then ignores the argument, returning the same value either way. Dropping
the argument jsdom ignores anyway silences it without faking anything, and a
second shim records the anchor click behind a file download instead of
letting jsdom try to navigate to a `blob:` URL.

The point is not tidiness. Stderr on that job went from thousands of lines
to **one**, and that one line is worth reading. A log in which hundreds of
lines say `Error` on every green run is a log where a real failure is
invisible — which is exactly what happened here. Defects 46 and 47 were both
in that output long before anyone looked at it.

### Found by verifying the running system end to end - চালু সিস্টেম যাচাই করতে গিয়ে ধরা

**বাংলা:** এই দুটো কোনো টেস্ট ধরেনি। প্রথমটা ধরা পড়েছে আসল মডেল দিয়ে
ন্যারেটিভ বানাতে গিয়ে, দ্বিতীয়টা চালু ডেটাবেসে নিজে হাতে আক্রমণ চালিয়ে।

**English:** Neither was found by a test. The first surfaced on the first
real narrative generated against the local model; the second by running the
attack against the live database instead of trusting the claim.

| # | Defect / বাগ | Why it mattered / কেন গুরুত্বপূর্ণ |
|---|---|---|
| 48 | **The guardrail rejected a correct Bengali summary for quoting a date** | Dates are stripped before figures are read, because a year clears the money floor and would be checked as an amount. The date pattern anchors its year on a literal `19` or `20` — which `২০২৬` is not, while `\d` matches Bengali digits everywhere else. So the English draft of an alert passed and the Bengali summary of the *same* alert was rejected for mentioning the year the alert happened in, and the narrative fell back to the deterministic template. Measured live: the first alert tried produced `fallback:template(guardrail_rejected)` with the note `Figure '২০২৬' is not present in … the rule evidence`. Scanning a digit-normalised copy makes every rule script-independent; the mapping is one character for one character, so the offsets still line up and a genuinely invented figure is still reported in the script the model wrote it in. A control that fails in one script only is worse than one that fails in both — nobody goes looking for it<br>**বাংলা:** ইংরেজি খসড়া পাশ করত, একই অ্যালার্টের বাংলা সারাংশ সন-তারিখ লেখার অপরাধে বাতিল হতো |
| 49 | **`TRUNCATE` erased the append-only audit log without tripping anything** | `audit_log` and `audit_checkpoints` were defended by `BEFORE UPDATE` and `BEFORE DELETE` triggers plus a `REVOKE` of `UPDATE, DELETE, TRUNCATE`. `TRUNCATE` fires neither trigger — it is not a row-level operation, so a `FOR EACH ROW` trigger never sees it — and the privilege belongs to the table's owner, which the application role is. Revision 0001's own comment admits the `REVOKE` is allowed to fail with a notice, because a role cannot revoke its own privileges. One statement therefore emptied the entire chain with no error and nothing left in the table to record that it had happened. Verified by running it: `TRUNCATE TABLE`, 303 audit rows gone. Revision [0019](backend/alembic/versions/0019_audit_truncate_guard.py) adds statement-level `BEFORE TRUNCATE` guards on both tables; the same statement now answers `audit_log is append-only: TRUNCATE is not permitted`. The suite tested the two paths that were already guarded, which is exactly how the third one stayed open<br>**বাংলা:** append-only দাবি করা টেবিলটা একটা `TRUNCATE`-এ পুরো মুছে যেত — কোনো ত্রুটি নয়, কোনো trigger নয়, আর মুছে যাওয়ার কথা বলার মতো কোনো সারিও আর থাকত না |

### Found by photographing the console as each role - প্রতিটি ভূমিকার চোখে পর্দা দেখে ধরা

**বাংলা:** §6.6-এর ছবিগুলো তুলতে গিয়ে দুটো বাগ বেরিয়েছে। দুটোই চারটে ভূমিকায়
সত্যিকারের লগইন করে পর্দা দেখার ফল — কোনো টেস্ট, কোনো টাইপ-পরীক্ষা, কোনো lint
এগুলো ধরেনি, কারণ তিনটের কেউই *দেখে* না।

**English:** Both surfaced while capturing §6.6. Neither the test suite, the
type checker nor the linter could have found them: all three read code, and
these are facts about what reaches the glass.

| # | Defect / বাগ | Why it mattered / কেন গুরুত্বপূর্ণ |
|---|---|---|
| 50 | **An inline role guard rendered the full-page refusal panel** | `RoleGuard` has two modes, and its own header says so: with no `fallback` it renders the standard forbidden state, for a route; with `fallback={null}` it renders nothing, for an inline control. Four inline guards had been written without one. A supervisor opening the audit trail met **three stacked "Not permitted" illustrations** across the card where Export, Verify checkpoints and Sign now belong, and the export templates tab put a fourth above a table every role is allowed to read. Each one is a lock illustration announcing a control the reader was never going to use, in the middle of a screen they are entitled to. The existing tests asserted the buttons were *absent* for a lower role, which they were — absence was never the question. Fixed by passing `fallback={null}` at all four sites; the tests now also assert that no refusal panel appears<br>**বাংলা:** তত্ত্বাবধায়ক অডিট পর্দা খুললে বোতামের জায়গায় **তিনটে "Not permitted" ছবি** পাশাপাশি দেখতেন। টেস্ট শুধু দেখত বোতামটা নেই — কী আছে, সেটা দেখত না |
| 51 | **Four row-level toggles had no accessible name** | The switches that enable a watchlist, a rule, an export template and a notification destination live in table cells, where there is no label element to borrow a name from. A screen reader announced "switch, on" with nothing to say which of thirteen rules it governed — and these are the controls that turn detection off. The capture caught them because it reads each control's accessible name to build the inventory, so an unnamed one arrives in the table as the literal word *button*. Each now carries an `aria-label` naming the row and the direction of travel, for example `Disable rule R007`. WCAG 2.1 AA, 4.1.2 Name, Role, Value<br>**বাংলা:** রুল, ওয়াচলিস্ট, ছক আর গন্তব্য চালু-বন্ধ করার switch-গুলোর কোনো নাম ছিল না — screen reader শুধু "switch, on" বলত, কোন রুলের কথা বলছে তা নয় |

> **Still open / এখনো বাকি:** Ant Design's pagination arrows carry no
> accessible name either, on every paginated table. That is a library
> default rather than something written here, and overriding it means an
> `itemRender` on each table; it is recorded here rather than quietly
> fixed on one screen.
> **বাংলা:** পাতা-বদলের তীরগুলোরও নাম নেই — সেটা Ant Design-এর নিজের আচরণ,
> এখানে লেখা কিছু নয়। একটা পর্দায় চুপচাপ ঠিক করার বদলে ফাঁকটা লিখে রাখা হলো।

### Found by CI on a slower machine - ধীর মেশিনে CI যেটা ধরেছে

**বাংলা:** লোকালি পাস, CI-তে ফেল — একটাই টেস্ট, কোডের কোনো দোষ ছাড়াই। কারণটা
টেস্টের নিজের লেখায়, আর একই ভুল আরও ৯৪ জায়গায় ছিল।

**English:** A test that passes on a developer's machine and fails on a
shared runner is usually read as "CI is flaky" and retried. This one was
read instead.

| # | Defect / বাগ | Why it mattered / কেন গুরুত্বপূর্ণ |
|---|---|---|
| 52 | **A `findBy…` result held across an `await`** | `expect(await screen.findByText(/At least 10 characters/i)).toBeInTheDocument()` failed on CI with *element could not be found in the document* — not the timeout message, which is what makes it diagnostic: the query **did** find the node, and the node was gone by the time the matcher read it. Ant Design renders a form's validation message through a motion wrapper, and the node that first satisfies the query can be replaced a tick later; on an idle machine the two statements run in the same tick and on a loaded four-core runner they do not. The assertion was also redundant, because `findBy…` already fails when nothing matches — so the pattern added a failure mode while adding no coverage. Removed at all 95 sites across fifteen test files; the one assertion that is about the node rather than its presence (`toBeDisabled`) now re-queries inside `waitFor`, where the lookup and the matcher run in one synchronous callback. Recorded as a convention in CONTRIBUTING.md<br>**বাংলা:** `findBy…` যে নোডটা পায়, পরের লাইনে সেটা আর পাতায় নাও থাকতে পারে — antd অ্যানিমেশনের সময় নোড বদলে দেয়। দ্রুত মেশিনে দুটো লাইন একই মুহূর্তে চলে বলে ধরা পড়ে না। ১৫টা ফাইলের ৯৫ জায়গা থেকে অপ্রয়োজনীয় এই assertion সরানো হয়েছে |

> **Why it is listed as a defect and not as flakiness / একে বাগ বলা হচ্ছে কেন:**
> the test was wrong, not the machine. A correct test is red only when the
> code is wrong; this one could go red while the code was right, which makes
> every future red in that job slightly less believable.
> **বাংলা:** ভুলটা মেশিনের নয়, টেস্টের। যে টেস্ট ঠিক কোডেও লাল হতে পারে, সে
> পরের বার সত্যিকারের লাল দেখালেও কেউ বিশ্বাস করে না।

## 9.9 What could not be verified - যা যাচাই করা যায়নি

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
| A multipart upload's parts, in the browser tests | Neither `request.formData()` nor `request.text()` resolves for a multipart body under jsdom — the stream never completes | The frontend test asserts the request went out as `multipart/form-data` with a browser-generated boundary; that the parts themselves arrive intact is asserted against the real API in `tests/integration/test_casework_api.py`<br>**বাংলা:** jsdom-এ multipart body পড়া যায় না। তাই ব্রাউজার টেস্ট শুধু দেখে যে অনুরোধটা ঠিক ধরনের, আর অংশগুলো ঠিকঠাক পৌঁছেছে কি না সেটা আসল API-র বিরুদ্ধে integration টেস্টে যাচাই হয় |
| The daily overdue job firing on its own schedule | It runs at 06:05 and nothing was going to wait for that | The job's body was called directly, twice in a row, against the real database — which is what the test needed to prove anyway: that the dedupe key makes a second run a no-op. The `cron()` registration itself is read, not observed<br>**বাংলা:** কাজটা ভোর ৬:০৫-এ চলে, এতক্ষণ অপেক্ষা করা হয়নি। বদলে কাজটার ভেতরের অংশ পরপর দুইবার আসল ডেটাবেসে চালিয়ে দেখা হয়েছে — দুইবার চালালেও একটাই খবর যায় |
| The nightly partition and checkpoint jobs firing on their own schedule | They run at 03:15 and 03:30 and nothing was going to wait for that | Both job bodies were called directly against the real database — extending the calendar twice to prove the second run is a no-op, and signing a head whose signature is then verified from an exported file. The `cron()` registrations themselves are read, not observed<br>**বাংলা:** কাজ দুটো রাত ৩টার পরে চলে, এতক্ষণ অপেক্ষা করা হয়নি। বদলে কাজগুলোর ভেতরের অংশ আসল ডেটাবেসে চালিয়ে দেখা হয়েছে |
| Multi-worker concurrency | Single process locally | The audit chain's `FOR UPDATE` serialisation is reasoned about and documented, not load-proven<br>**বাংলা:** লোকালি একটাই প্রসেস। audit শেকলের `FOR UPDATE` ক্রমায়ন যুক্তি দিয়ে ব্যাখ্যা করা, load দিয়ে প্রমাণ করা নয় |
| `mypy` type checking | `mypy` is not installed in the local virtual environment, so `make lint`'s type step has never run here | `ruff` and `ruff format` run clean over `src`, `tests`, `scripts` and `evaluation`; the frontend's `tsc -b` runs clean under three strictness flags<br>**বাংলা:** venv-এ `mypy` নেই, তাই `make lint`-এর টাইপ-ধাপটা এখানে কখনো চলেনি। বদলে `ruff` সব জায়গায় পরিষ্কার, আর frontend-এ `tsc -b` তিনটা কড়া flag নিয়ে পরিষ্কার |

**You should run `make up` yourself** and report what happens. The fix is
verified at the component level; the assembled stack is not.

**বাংলা:** **`make up` নিজে চালিয়ে দেখুন** আর কী হলো জানান। প্রতিটা অংশ আলাদাভাবে
যাচাই করা আছে; পুরোটা একসাথে জোড়া অবস্থায় যাচাই করা হয়নি।

## 9.10 Interview readiness - ইন্টারভিউয়ের প্রস্তুতি

**বাংলা:** কোন প্রশ্নগুলো নিজেই ডেকে আনবেন, আর কোনগুলোর জন্য আগে থেকে উত্তর
তৈরি রাখবেন।

**Strong ground, invite these questions / যে প্রশ্নগুলো নিজেই তুলবেন:**

- Why the LLM is excluded from decisions — ADR-001
- The money chain, end to end
- How determinism is made checkable rather than asserted
- Why precision is 0.9623 and not 1.000
- The 52 defects the tests, benchmarks, the live API sweep, the per-role
  screenshot capture and CI caught
- Why maker-checker is a database constraint and not a service check

**Prepare for these, they are the real gaps / যেগুলোর উত্তর তৈরি রাখবেন:**

| Question | Honest answer |
|---|---|
| "How would you know in production that it was mis-screening?" | **Answerable now**, and the strongest version of the answer is the three failures a log cannot show — screening stopped, no list in force, an approved filing unsent — each with its metric and its alert rule, in all three of which the API stays perfectly healthy ([§7.5](#75-observability---মেট্রিক-ড্যাশবোর্ড-ও-alert-নিয়ম))<br>**বাংলা:** এখন উত্তরটা আছে। সবচেয়ে শক্ত উত্তর হলো সেই তিনটা ব্যর্থতা যেগুলো লগে দেখা যায় না — আর তিনটাতেই API একদম সুস্থ থাকে |
| "Show me a migration that changed a live partitioned table." | `0017_transaction_occurred_on`. Walk the five steps and say what each one avoids: a metadata-only `ADD COLUMN`; a trigger on the **parent** created *before* the backfill, so nothing written during the backfill is missed; a ctid-batched backfill inside an `autocommit_block`, so no single transaction stays open against vacuum; `CHECK … NOT VALID` then `VALIDATE CONSTRAINT`, which takes `SHARE UPDATE EXCLUSIVE` where `SET NOT NULL` would take `ACCESS EXCLUSIVE`; and `CREATE INDEX ON ONLY` the parent plus `CONCURRENTLY` per partition and `ATTACH PARTITION`. The remaining honest no is a zero-downtime **rename**, which needs a view or a dual-write window and has no caller here<br>**বাংলা:** এখন উত্তরটা আছে — `0017`। পাঁচটা ধাপ আর প্রতিটা ধাপ কোন lock এড়ায়, সেটাই বলুন। বাকি সৎ "না" হলো rename |
| "What is your frontend test coverage?" | **154 tests across 15 files**, every one of them through MSW so the request asserted is the request the UI really builds. They are concentrated where a mistake is expensive — the money utilities, the role guard, password issuance and rotation, and each admin flow where a wrong body means a 422 nobody sees. Then name what is still missing and why that order: no e2e browser tests, no visual regression<br>**বাংলা:** ১৫টা ফাইলে ১৫৪টা টেস্ট, সবগুলোই MSW দিয়ে — অর্থাৎ UI আসলে যে অনুরোধটা বানায়, সেটাই যাচাই হয়। তারপর বলুন কী নেই: e2e ব্রাউজার টেস্ট নেই |
| "Is the audit log tamper-proof?" | **No — tamper-evident, and now anchored.** Inside one database a superuser could rewrite a row and recompute the tail. The head is therefore signed daily with an Ed25519 key the database has never held, and the signatures are exportable, so a recomputed tail contradicts a signature nobody can reproduce — see [§7.11](#711-audit-head-anchoring---audit-শিকলের-মাথায়-সই). What is still true: filesystem access to the host yields the signing key, and a checkpoint says nothing about the interval between checkpoints. Claiming "immutable" is the answer that undoes the credibility the rest of the project earns<br>**বাংলা:** **না — ধরা পড়ে, আর এখন সই করাও হয়।** চাবিটা ডেটাবেসের বাইরে, তাই tail নতুন করে হিসাব করলেও সই মেলে না। তবু হোস্টে ঢুকতে পারলে চাবি পাওয়া যায় — সেটাও বলা আছে |

**Never claim / কখনো দাবি করবেন না:** production deployment, real transaction
volumes, use by a compliance team, or any accuracy figure that is not in
`make bench` output.

**The full set / পুরো তালিকা:** this is the short list. Every feature's own
question, its answer and the follow-up it invites are in
[§10.2](#102-interview-questions-feature-by-feature---প্রতিটা-ফিচারের-প্রশ্ন-ও-উত্তর),
and the questions aimed at the author rather than the system are in
[§10.3](#103-the-questions-designed-to-trip-you-up---যে-প্রশ্নগুলো-ফাঁদ).

## 9.11 Standards compliance - দেওয়া মান কতটা মানা হয়েছে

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

**Three departures were found and closed rather than argued for / তিনটা
বিচ্যুতি ধরা পড়েছিল, সেগুলো যুক্তি না দিয়ে সারানো হয়েছে:**

| Was / আগে যা ছিল | Now / এখন |
|---|---|
| The role gate was a local component inside the route module, so gating an inline control meant a raw role comparison somewhere else<br>**বাংলা:** পদ যাচাইয়ের কোডটা route ফাইলের ভিতরেই ছিল | One shared [RoleGuard.tsx](frontend/src/shared/components/RoleGuard.tsx), used by both routes and inline controls, taking `allowedRoles`<br>**বাংলা:** একটাই shared `RoleGuard`, route আর বোতাম — দুই জায়গাতেই |
| `paths` was exported from the route *component* module, which made the shell and the router import each other<br>**বাংলা:** path-গুলো route ফাইল থেকেই export হতো | [shared/config/paths.ts](frontend/src/shared/config/paths.ts), as the standard's paths-constants module<br>**বাংলা:** আলাদা config মডিউলে |
| No `constants/` or `validators/` folder in any feature<br>**কোনো feature-এ `constants/` বা `validators/` ছিল না** | Both present in the new features, with endpoints and field rules co-located<br>**বাংলা:** নতুন feature-গুলোতে দুটোই আছে |

**বাংলা:** বাকি সব শর্তই মানা হয়েছে — feature module, `@/` import, TanStack
Query, loading/error/empty তিনটা অবস্থাই আঁকা, ভারী route lazy-load, RBAC
guard, `localStorage` থেকে টোকেন না পড়া, আর কোথাও floating-point টাকা নয়।
পুরনো কোড ঘিরে কাজ করার নিয়মগুলো এখানে খাটে না — এটা একদম নতুন repository।

## 9.12 Closing assessment - শেষ কথা

**বাংলা:** আর্কিটেকচার, টেস্টিং আর সততা — এই তিনটায় প্রজেক্টটা শক্ত। সবচেয়ে বড়
ফাঁক এখন একটাই: আসল ডেটার উপর কখনো চলেনি।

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

What held it back when this chapter was first written was operational
maturity: no way to observe the running system beyond reading logs, and a
frontend tested only where the arithmetic lived. Both are now closed —
40 metric families, 36 provisioned panels, 22 alert rules, and 201 frontend
tests driven through MSW — so the honest weakness has moved.

**বাংলা:** এই অধ্যায়টা প্রথমে যা দুর্বলতা বলেছিল — observability আর frontend
টেস্ট — দুটোই এখন সমাধান হয়েছে। তাই সৎ দুর্বলতাটা জায়গা বদলেছে।

What holds it back now is narrower and harder to fix with code. It has never
run against real data, so every accuracy figure describes the generator
rather than a portfolio. The audit chain is tamper-evident and not
tamper-resistant, and making it resistant needs somewhere this database
cannot write. Nothing has been load-tested with a real generator, and the
partition calendar still expires silently about eighteen months after
deployment because nothing calls the helper that extends it. All four are
named — [§9.5](#95-the-gaps---আঠারোটি-ফাঁক),
[§9.9](#99-what-could-not-be-verified---যা-যাচাই-করা-যায়নি) — and the first
one cannot be closed by this project at all, only disclosed.

**বাংলা:** এখনকার দুর্বলতা চারটা: আসল ডেটার উপর কখনো চলেনি; audit শেকল
tamper-**evident**, tamper-resistant নয়; সত্যিকারের load টেস্ট হয়নি; আর
পার্টিশনের ক্যালেন্ডার প্রায় আঠারো মাস পরে নীরবে ফুরিয়ে যাবে। প্রথমটা এই
প্রজেক্ট দিয়ে সমাধান করাই সম্ভব নয় — শুধু স্বীকার করা সম্ভব।

The cheapest two of those are the partition scheduler (two hours) and a load
test; both are items in
[§9.6](#96-improvement-opportunities-ranked---উন্নতির-সুযোগ-ক্রম-অনুসারে).

**Confidence in this assessment:** high on anything executed, medium on the
compose stack, and deliberately conservative on anything that could not be
run.

---

## 9.13 Production readiness - প্রোডাকশনে নেওয়া যাবে কি না

**বাংলা:** এই অধ্যায়ের প্রশ্ন একটাই — এই সিস্টেম কি সত্যিকারের ব্যাংকে, সত্যিকারের
লেনদেনের উপর চালানো সম্ভব? উত্তর: **সম্ভব, এবং কঠিন অংশটা ইতিমধ্যেই করা আছে** —
determinism, audit শিকল, ডেটাবেস-স্তরের কর্তৃত্ব, migration, metrics। যা বাকি তা
মূলত অ্যাপ্লিকেশন লজিক নয়, বরং **অপারেশন আর ডেটা-গভর্ন্যান্স**। নিচে তিন স্তরে
ভাগ করা আছে: কোনটা আসল ডেটার আগে ঠিক করতেই হবে, কোনটা চালানোর জন্য লাগবে, আর
কোনটা আসলে নিয়ন্ত্রকের কাছে পাস করার শর্ত।

**English:** One question: can this run in a real bank, on real transactions?
**Yes — and the hard part is already done.** What is missing is mostly not
application logic; it is operations and data governance. Three tiers below:
what must be fixed before any real data touches it, what is needed to operate
it, and what a regulator will actually block on.

| # | Section | What it answers | বাংলা |
|---|---|---|---|
| 1 | [What is already production-shaped](#what-is-already-production-shaped---যা-ইতিমধ্যেই-প্রোডাকশন-মানের) | What a security review would already pass, with the file that proves it | যা ইতিমধ্যেই প্রোডাকশন-মানের |
| 2 | [Tier A - fix before any real data](#tier-a---fix-before-any-real-data---আসল-ডেটার-আগেই-ঠিক-করতে-হবে) | The five things to fix before real customer data touches it | আসল ডেটার আগেই ঠিক করতে হবে |
| 3 | [Tier B - needed to operate it](#tier-b---needed-to-operate-it---চালানোর-জন্য-যা-লাগবে) | What is missing to run it, rather than to demonstrate it | চালানোর জন্য যা লাগবে |
| 4 | [Tier C - what a regulator blocks on](#tier-c---what-a-regulator-blocks-on---নিয়ন্ত্রক-যেখানে-আটকাবে) | The approvals engineering effort cannot shorten | নিয়ন্ত্রক যেখানে আটকাবে |
| 5 | [What must NOT be done to get there](#what-must-not-be-done-to-get-there---যা-করা-যাবে-না) | Shortcuts that would cost more than they save | যা করা যাবে না |
| 6 | [The sequence, and what it honestly costs](#the-sequence-and-what-it-honestly-costs---কোন-কাজ-কোন-ক্রমে) | The order of the work, and the honest effort behind each phase | কোন কাজ কোন ক্রমে |
| 7 | [The decisions that change this plan](#the-decisions-that-change-this-plan---যে-সিদ্ধান্তগুলো-আগে-দরকার) | Three answers needed from the owner before any of it starts | যে সিদ্ধান্তগুলো আগে দরকার |

### What is already production-shaped - যা ইতিমধ্যেই প্রোডাকশন-মানের

**বাংলা:** এগুলো দাবি নয়, কোডে আছে এবং CI-তে যাচাই হয়।

| Property | Where it is, and why it counts |
|---|---|
| Refresh-token rotation with reuse detection | `src/auth/router.py`, `src/auth/service.py` — the refresh token is an httpOnly, path-scoped cookie, rotated on every use; a reused token burns the session. This is the shape a bank's security review asks for |
| Session revocation | `TokenDenylist` keyed by session id, checked on every request (`src/auth/dependencies.py`) |
| Throttling with a deliberate asymmetry | The rate limiter fails **open** and the login throttle fails **closed** when Redis is down, each documented in `src/common/cache.py`. Both identity and source are throttled, and the source check runs before the Argon2id verify |
| Two health endpoints, not one | `/health/live` answers without a database so a database blip cannot restart containers; `/health/ready` gates traffic (`src/api/meta.py`) |
| Connection pooling that survives a fork | `pool_pre_ping`, `pool_recycle`, and `NullPool` in the worker because a pooled connection inherited across a fork is shared by two processes (`src/database.py`) |
| Migrations that round-trip | CI runs upgrade → downgrade base → upgrade before the suite. A one-way migration fails the build |
| Authority in the database | Maker-checker as CHECK constraints, append-only audit as triggers. Service code cannot bypass them |
| A signed audit head | Ed25519 key held outside the database; verification reports chain consistency, signature validity and the unanchored window separately ([§7.11](#711-audit-head-anchoring---audit-শিকলের-মাথায়-সই)) |
| Idempotent ingest | Alert ids derive from the evidence hash; CI seeds twice and asserts zero new alerts |
| Observability that exists rather than is promised | 40 metric families, 36 panels, 22 alert rules, `promtool`-verified |
| Scheduled work does not duplicate across workers | Checked rather than assumed: arq's `cron` defaults to `unique=True`, so one worker's enqueue wins each slot even with several replicas running, and the code comment in `src/execution/background_worker.py` already says so. The one job that also runs at startup is `CREATE TABLE ... IF NOT EXISTS` partition DDL, which is idempotent, so two workers booting together cost a wasted call and nothing else |
| Non-root images, scanned for secrets | CI asserts the container user and greps for key-shaped strings and tracked `.env` files |

### Tier A - fix before any real data - আসল ডেটার আগেই ঠিক করতে হবে

**বাংলা:** এই পাঁচটার যেকোনো একটা না সারলে আসল গ্রাহকের ডেটা ঢোকানো উচিত নয়।
এগুলোর কোনোটাই অ্যাপ্লিকেশন লজিকের ভুল নয় — প্রতিটাই "গ্রাহকের ডেটা কোথায় থাকতে
পারবে" সংক্রান্ত সিদ্ধান্ত বা অপারেশনের ঘাটতি।

**English:** None of the five is a logic error. Each is either a decision about
where customer data is allowed to exist, or an operational capability that was
never built because a portfolio project never needed it.

| | Problem | What actually happens | Fix | Effort |
|---|---|---|---|---|
| **A1** | **No TLS anywhere.** No reverse proxy, no certificates, no HSTS in the compose stack | The refresh cookie is `Secure` and `SameSite`, but nothing carries it over HTTPS. Tokens and customer data cross the wire in clear text | A terminating proxy (nginx/Traefik/ALB), HSTS, and a production config that refuses to boot without `Secure` cookies | 1–2 days |
| **A2** | **Case-file attachments are unencrypted `bytea`.** Notification credentials are Fernet-encrypted (`src/notifications/crypto.py`); customer documents are not | A database dump, a replica or a stolen backup exposes every uploaded KYC document and bank statement | Either envelope-encrypt the `content` column with the pattern already written for credentials, or move attachments to object storage with server-side encryption and signed URLs. The digest and size columns already exist, so the integrity story survives either choice | 3–5 days |
| **A3** | **Customer identifiers are sent to the model.** `render_evidence_block` includes `ACCOUNT` and `CUSTOMER` (`src/llm/prompts/narrative.py`) | With the bundled local model nothing leaves the host, which is why the Ollama profile exists. With a hosted provider this is a cross-border disclosure of customer data — the single most likely reason a compliance function refuses the whole system | A decision before it is a code change: on-premise inference only, **or** pseudonymised evidence where the account and customer are opaque tokens resolved server-side after the narrative returns. The guardrail checks figures, not identifiers, so pseudonymisation does not weaken it | 1 day of code; the decision is the long pole |
| **A4** | **No backup, no point-in-time recovery, no restore drill.** One PostgreSQL container with a volume | AML records carry a five-year statutory retention. A lost volume is a reportable regulatory failure, not an outage | Managed PostgreSQL with PITR, or WAL archiving plus a scheduled restore test that is actually run and timed | 2–3 days, then recurring |
| **A5** | **No retention or purge path.** The schema calls retention "metadata" (`src/screening/models.py`) and nothing enforces it; the only erasure path is the case-file one, which keeps the metadata and drops the bytes | After five years the data must be disposed of under policy; before then a subject-access or erasure request has no answer. Append-only audit and a right to erasure are in genuine tension and must be reconciled on paper first | Write the records-management policy, then a purge job driven by partition drops (the partitioning was chosen for exactly this) and a documented erasure stance for audit rows | 1 week, mostly policy |

### Tier B - needed to operate it - চালানোর জন্য যা লাগবে

**বাংলা:** এগুলো ডেটা-ঝুঁকি নয়, কিন্তু এগুলো ছাড়া সিস্টেমটা চালানো যায় না —
শুধু ডেমো করা যায়।

| | Gap | Consequence | Fix |
|---|---|---|---|
| **B1** | No deployment manifests. `docker-compose.yml` is a development stack: one database, one Redis, one worker, no resource limits, no rolling update | There is no zero-downtime deploy and no way to run two API replicas. The two health endpoints exist precisely for an orchestrator that is not there yet | Kubernetes or a managed platform: probes wired to the existing endpoints, a migration job that completes before the new image serves traffic, resource requests and limits, a pod disruption budget |
| **B2** | No high availability on any stateful component | PostgreSQL and Redis are each a single point of failure. Because the rate limiter fails open and the login throttle fails closed, a Redis outage loosens one control and locks logins at the same time — survivable for minutes, not for an afternoon | Replica with automated failover for PostgreSQL; Redis with persistence and a replica. Revisit the two fail-open/fail-closed choices once an outage lasts longer than a blip |
| **B3** | `mypy` runs with `continue-on-error: true` | A type error has already passed the local check and failed the image build, where the project-reference settings are stricter. An advisory gate is a gate nobody notices | Finish the annotations and make it blocking. It is deliberately visible rather than removed, which is the right interim state — but not a production one |
| **B4** | No alert routing | 22 Prometheus rules fire into a server with nobody on the other end. An unanswered filing or a stalled outbox alerts into the void | Alertmanager with an on-call destination and a documented severity-to-channel mapping |
| **B5** | No distributed tracing | structlog with a correlation id answers "what happened in this request"; it does not answer "where did the 4 seconds go" across API, worker and database | OpenTelemetry spans across the three, exported to whatever the bank already runs |
| **B6** | Never load-tested | The throughput figures come from a single-machine benchmark over synthetic data, not a soak test with concurrent analysts and a month of transactions | A load profile built from the real portfolio size, run against a production-shaped deployment, with the partition count that implies |
| **B7** | No SSO, no LDAP, no MFA | Local password authentication as the only factor for `compliance_officer` and `admin` will not pass a bank identity review, whatever the password policy is | OIDC against the institution's identity provider, with the four ranked roles mapped to groups. The RBAC model does not need to change — only where identity comes from |

### Tier C - what a regulator blocks on - নিয়ন্ত্রক যেখানে আটকাবে

**বাংলা:** টেকনিক্যাল কাজ শেষ হলেও এই চারটা বাকি থাকলে অনুমোদন আসবে না। এগুলো
কোড দিয়ে সারা যায় না।

| | Item | Honest status |
|---|---|---|
| **C1** | **Model and rule validation against real data** | The system has never seen a real transaction. Every figure in [§8](#8-local-model-benchmarks---লোকাল-মডেল-বেঞ্চমার্ক) comes from data this repository generated. Regulatory sign-off needs a parallel run against the incumbent system, a false-negative review over known cases, and a documented validation report. None of that has begun — and no amount of synthetic testing substitutes for it |
| **C2** | **Threshold calibration** | Thresholds are the published regulator defaults. Real calibration comes from dispositions on real alerts; the tuning recommender is built and waiting for that input, and it deliberately only recommends |
| **C3** | **The institutional paperwork** | No penetration test, no disaster-recovery drill, no user acceptance testing with real analysts, no signed segregation-of-duties matrix, no records-management policy, no vendor assessment for whichever model is chosen |
| **C4** | **Single tenant, single currency, single regulator vocabulary** | One institution, BDT, BFIU forms. A second currency or a second regulator is a schema and template change, not a configuration change |

### What must NOT be done to get there - যা করা যাবে না

**বাংলা:** প্রোডাকশনের নামে এই জিনিসগুলো করলে সিস্টেমের মূল দাবিটাই নষ্ট হবে।

| Tempting shortcut | Why it is refused |
|---|---|
| Let the model triage, score or pre-close alerts to cut analyst load | The whole defence of this system in front of a regulator is that a model never decides. Breaking that saves hours and costs the licence to operate it ([§4.2](#42-why-rules-decide-and-the-model-only-writes---কেন-ai-সিদ্ধান্ত-নেয়-না)) |
| Relax the audit triggers so a mistyped entry can be corrected | An append-only log with an exception is not append-only. Corrections are compensating entries |
| Make the login throttle fail open so a Redis outage is quieter | That converts an availability problem into an authentication bypass. The asymmetry is the design |
| Add live calls to OFAC/UN/EU lists because screening "should be current" | Without a vendor contract, a caching policy and a pinned-version story, a list that changes mid-run makes two identical screenings disagree — and an alert that cannot be reproduced cannot be defended ([§7.3](#73-sanctions-and-watchlist-screening---নিষেধাজ্ঞা-তালিকায়-নাম-মেলানো)) |
| Raise the 1,800 KB bundle ceiling to clear a red build | The ceiling is a measurement with a recorded breakdown, not a preference |
| Put the account number or customer id in a log line or a metric label | Logs outlive incidents and metric labels are stored forever at low cardinality cost to the attacker, not to you |
| Rename the `src` package "while we are in there" | Every import, test path and coverage path moves for a cosmetic gain, during the one change where a diff must stay readable |
| Cache narratives across rule-set versions to save model calls | A narrative describes the thresholds in force the day it was written |

### The sequence, and what it honestly costs - কোন কাজ কোন ক্রমে

**বাংলা:** নিচের ক্রমটা ইচ্ছামতো সাজানো নয় — আগেরটা না হলে পরেরটার কোনো মানে নেই।

| Phase | Work | Why in this position | Rough effort |
|---|---|---|---|
| 0 | A1 TLS termination, B3 blocking mypy | Cheapest, and both are exposure or correctness problems rather than features. Nothing above them depends on a decision | ~1 week |
| 1 | A3 model-egress decision, A2 attachment encryption | Both are about where customer data is allowed to exist. Doing them before the platform work means the platform is built around the right answer | 1–2 weeks after the egress decision |
| 2 | A4 backups with a tested restore, A5 retention policy and purge | The first thing an auditor asks for, and the thing nobody builds until they need it | 2 weeks |
| 3 | B1 deployment manifests, B2 HA, B4 alert routing | Now the thing can be operated, and the controls above are already in it | 3–4 weeks |
| 4 | B7 SSO/MFA, B5 tracing, B6 load testing | Integration with what the institution already runs | 3–4 weeks |
| 5 | C1–C3 validation, parallel run, pen test, UAT, paperwork | The longest phase, and the only one that cannot be compressed by engineering effort | A quarter at least |

**বাংলা:** মোটের উপর — ইঞ্জিনিয়ারিং কাজ **৮–১৪ সপ্তাহ** একজন নির্দিষ্ট মালিক
ধরে, আর তার পরে validation ও অনুমোদনের জন্য অন্তত এক কোয়ার্টার। কোনো rewrite
লাগছে না, এটাই আসল খবর।

**English:** Roughly **8–14 weeks of engineering** with a named owner, then at
least a quarter of validation and approval that engineering cannot shorten.
Nothing here is a rewrite — the architecture holds, which is the finding that
matters. What stands between this and production is operational maturity and
institutional evidence, not application code.

### The decisions that change this plan - যে সিদ্ধান্তগুলো আগে দরকার

**বাংলা:** এই তিনটার উত্তর না জানলে উপরের ক্রম বদলে যেতে পারে।

| Decision | Why it changes the plan |
|---|---|
| Hosted model or on-premise inference? | Decides whether A3 is one day of pseudonymisation work or a hard "local only" constraint on the whole deployment, and whether a vendor assessment joins Tier C |
| Kubernetes, or a managed platform? | Decides whether B1 is manifests and a migration job, or a platform migration with its own constraints |
| One institution, or a product for several? | Multi-tenancy is a schema decision. Taken late it is a rewrite of every query's `WHERE`; taken now it is a column and a dependency |

---

# 10. Full Project Analysis - পুরো প্রজেক্টের বিশ্লেষণ

**বাংলা:** আগের অধ্যায়টা (§9) **রায়** দেয় — কী ভালো, কী ফাঁক, কী বাগ ধরা
পড়েছে। এই অধ্যায়টা **জিজ্ঞাসাবাদের প্রস্তুতি**: কী আছে আর কী নেই তার পুরো
তালিকা, প্রতিটা ফিচারের বিরুদ্ধে কী প্রশ্ন আসবে ও তার সৎ উত্তর, কোথায় স্কেল
আটকাবে, আর কোন জিনিসগুলো **ইচ্ছে করে বানানো হয়নি**।

**English:** §9 is the verdict — what holds, where the gaps are, which
defects were found. This section is the preparation: a complete inventory of
what exists and what does not, the question each feature invites and the
honest answer, the point at which each component stops scaling, and the
things deliberately left unbuilt.

Nothing here is repeated from elsewhere. Where a fact already has a home it
is linked rather than restated — the numbers in
[§9.3](#93-verification-evidence---প্রতিটা-সংখ্যার-পেছনের-কমান্ড), the gaps
in [§9.5](#95-the-gaps---আঠারোটি-ফাঁক), the ranked work in
[§9.6](#96-improvement-opportunities-ranked---উন্নতির-সুযোগ-ক্রম-অনুসারে).

---

## 10.1 The complete inventory - কী আছে আর কী নেই

**বাংলা:** একটা কথা পরিষ্কার করে বলা দরকার: এটা একটা **পোর্টফোলিও সিস্টেম**,
কোনো ব্যাংকে চালু থাকা সফটওয়্যার নয়। নিচের ডান কলামটা তাই সমান গুরুত্বপূর্ণ —
যা নেই, সেটা লুকোলে প্রথম গুরুতর প্রশ্নেই ধরা পড়বে।

**English:** Read the right-hand column as carefully as the left. The claim
this project makes is not "production-ready"; it is "every control it claims
is real, tested, and its limits are stated".

| Domain / ক্ষেত্র | What exists / যা আছে | What does not / যা নেই |
|---|---|---|
| **Detection**<br>**শনাক্তকরণ** | 11 deterministic rules (R001–R011) in a registry, each versioned and administrable; per-rule scoring that cannot be inflated by repetition; a transfer graph derived per run for R010/R011; `as_of` passed as an argument so the clock is never read inside a rule | R005 learns a per-account median from its own history, but there is no peer-group comparison and no ML scoring of any kind — [§9.5 gap](#95-the-gaps---আঠারোটি-ফাঁক) and the refusal in [§4.10](#410-what-else-could-be-built---আর-কী-কী-ফিচার-যোগ-করা-যেত) |
| **The model's role**<br>**মডেলের কাজ** | Narrative drafting only, behind a guardrail that re-checks every figure against the evidence; 13 local models benchmarked; cache, fallback template, timeout and a provider abstraction | The model never scores, never classifies an alert, never closes one. There is no RAG over policy documents and no agentic tool use — both would make the output non-reproducible |
| **Data**<br>**ডেটা** | PostgreSQL 16, 43 monthly partitions on `transactions`, `NUMERIC(20,2)` end to end, a synthetic generator with labelled typologies, Alembic through `0019` | No real customer data of any kind, and no ingestion from a core banking system — the generator is the only source |
| **API**<br>**API** | FastAPI: **103 operations across 88 paths** in twelve tagged groups, counted from the served OpenAPI document rather than estimated; Pydantic v2 in and out, structured errors carrying a request id | No GraphQL, no API versioning beyond the `/api/v1` prefix, no per-tenant isolation, no rate limiting per user (only per IP at the edge in the compose file) |
| **Frontend**<br>**ফ্রন্টএন্ড** | React 18 + TypeScript strict (`exactOptionalPropertyTypes`, `noUncheckedIndexedAccess`), 13 feature areas, TanStack Query, Zod at the boundary, branded `Paisa`, 154 tests with MSW | No e2e browser tests (Playwright/Cypress), no visual regression, no i18n framework — the console is English only, deliberately, because a half-translated compliance UI is worse than one language |
| **Governance**<br>**শাসন** | 4 ranked roles, maker-checker as three database `CHECK` constraints, a hash-chained audit log with a `BEFORE UPDATE` trigger and a `REVOKE`, 62 audit actions, append-only case file and correspondence log, and daily Ed25519-signed, exportable checkpoints over the chain head | The signing key lives on the host filesystem rather than in an HSM or a KMS, and nothing is anchored with a third party — deliberately, since that would make the audit trail depend on an outbound call — [§7.11](#711-audit-head-anchoring---audit-শিকলের-মাথায়-সই) |
| **Operations**<br>**পরিচালনা** | Docker Compose with nine services — postgres, redis, a one-shot `migrate`, api, worker, web, prometheus, grafana, mailhog — 40 metric families, a provisioned Grafana dashboard of 36 panels, 22 alert rules, an arq worker with four cron jobs, MailHog for mail | No Kubernetes manifests, no Terraform, no real alertmanager routing, no SLO definitions, no on-call runbook beyond the troubleshooting chapter |
| **Security**<br>**নিরাপত্তা** | Argon2id, JWT with a password epoch, forced rotation of any credential an admin has seen, upload magic-number checks, Fernet for channel secrets, a `METRICS_TOKEN` compared with `hmac.compare_digest` | No MFA, no SSO/OIDC, no secrets manager (the compose stack reads `.env`), no virus scanning on uploads, no WAF |
| **Testing**<br>**টেস্ট** | 1,121 backend tests at 89.47% coverage, 201 frontend tests, benchmarks for throughput, detection quality, guardrail and determinism, plus a 57-request endpoint sweep across all four roles | No load test with a real generator, no chaos testing, no multi-worker concurrency proof — [§9.9](#99-what-could-not-be-verified---যা-যাচাই-করা-যায়নি) |
| **Documentation**<br>**ডকুমেন্ট** | This guide, a README, 34 ADRs each with the cost accepted, a file-by-file walkthrough, a standards-deviation log | No API client SDK, no architecture decision *records for the frontend*, no diagrams beyond ASCII |

---

## 10.2 Interview questions, feature by feature - প্রতিটা ফিচারের প্রশ্ন ও উত্তর

**বাংলা:** প্রতিটা ফিচারের বিরুদ্ধে কী প্রশ্ন আসবে, উত্তরটা কী, আর তার **পরের**
প্রশ্নটা কী — এই তিনটাই দেওয়া আছে। পরের প্রশ্নটাই আসল: প্রথম উত্তরে সবাই পাস
করে, দ্বিতীয়টাতেই আলাদা হয়।

**English:** For each feature: the question it invites, the answer, and the
follow-up. The follow-up is the one that matters — the first answer is
rehearsed, the second one is not.

### The core idea - মূল ভাবনা

| Question | Answer | They will then ask / এরপর যা জিজ্ঞেস করবে |
|---|---|---|
| *"Where does the AI make the decision?"* | **Nowhere.** Eleven deterministic rules decide; the model writes the narrative a human then approves. The alert id is derived from the evidence hash, so the same input produces the same id in a different process on a different day — [§4.2](#42-why-rules-decide-and-the-model-only-writes---কেন-ai-সিদ্ধান্ত-নেয়-না) | *"Then why use a model at all?"* — because a narrative is 300 words a human writes 40 times a day and a model writes in two seconds, and it is the one artefact in the chain that nobody has to trust: the guardrail re-checks every figure in it against the evidence, and a failed check falls back to a template |
| *"How do you know it is deterministic?"* | It is measured, not asserted: 530 alert ids and evidence hashes compared across runs and across input orderings by `make bench-deterministic` | *"What would break it?"* — reading the clock inside a rule, iterating a set, or putting a float in the evidence. All three are prevented: `as_of` is an argument, evidence is ordered explicitly, and a float is rejected rather than converted at every boundary |
| *"What happens when the model is down?"* | The alert, its score and its evidence are unaffected, and a template narrative is filed with `narrative_from_model=false` on the record. Graceful degradation is a design property, not a `try`/`except` | *"Who can tell afterwards?"* — the filing record says which narrative was filed and the guardrail verdict is stored, so an approver knows whether they are reading the model's words or the fallback |

### Money and arithmetic - টাকার হিসাব

| Question | Answer | Follow-up |
|---|---|---|
| *"Why not store amounts as floats?"* | Because `0.1 + 0.2 != 0.3`, and in an AML threshold that is the difference between a report filed and a report not filed. `NUMERIC(20,2)` → `Decimal` → exact decimal string → integer paisa → a branded TypeScript `Paisa`. A float is **rejected**, never converted | *"Where exactly is it rejected?"* — at the Pydantic boundary, in the money helpers, and by the TypeScript brand, so there is no path where a float becomes an amount silently |
| *"Show me a bug this prevented."* | `round(849_999.99 / 1_000_000, 4) == 0.85` passes an "85% of threshold" test it must fail. The fix was to never produce a ratio: the comparison cross-multiplies exactly — [§5](#5-the-three-controls-in-detail---তিনটি-নিয়ন্ত্রণ---বিস্তারিত) | *"Is that tested?"* — yes, as a boundary case with the exact value, which is why it is quotable |

### Rule administration (§7.2) - রুল ব্যবস্থাপনা

| Question | Answer | Follow-up |
|---|---|---|
| *"Can a threshold be changed without a deployment?"* | Yes — every rule parameter is editable from the console. The change is a **request** first: it is staged, checked, and only takes effect once a second person approves it | *"What stops somebody disabling every rule at once?"* — blocking pre-activation checks, maker-checker on each change, and a metric plus alert rule for how many rules are enabled, so "detection quietly turned off" is a visible number rather than a discovery |
| *"How does a running engine know a rule changed?"* | `engine_for(as_of)` builds the engine from the rule set in force at that instant, and the rule-set fingerprint is part of the run record. Two deployments with different fingerprints are **not running the same detection logic**, whatever their version tags say | *"So an old alert can be re-explained?"* — yes. That is the point of storing the fingerprint rather than the version |

### Watchlist screening (§7.3) - তালিকায় নাম মেলানো

| Question | Answer | Follow-up |
|---|---|---|
| *"Do you call OFAC or the UN list live?"* | No, and deliberately: a portfolio project making outbound calls to a sanctions authority is a liability, and a demo that fails when a third party rate-limits it is a bad demo. An administrator uploads CSV or the real OFAC/UN XML, it is versioned, and it is activated through maker-checker | *"How do you match names?"* — normalised comparison with a configurable threshold, exemptions recorded for discounted matches, and every match decision audited. The honest limit is that transliteration of Bengali and Arabic names is where a real system spends most of its effort, and this one does not solve it |
| *"What if no list is active?"* | `aml_watchlists_screening` goes to zero and `ScreeningWithoutWatchlist` fires after 15 minutes. Without that metric the rule returns "no hits" and looks healthy — which is the failure mode that matters, because the API stays perfectly well | — |

### Filing export (§7.4) - নথি তৈরি

| Question | Answer | Follow-up |
|---|---|---|
| *"Who can file a report?"* | Nobody alone. A filing is drafted by one person, approved by a different one — enforced by a database `CHECK`, not by the service layer — and only then can a document be produced | *"What if the same person holds both roles?"* — the constraint compares user **ids**, so one account cannot satisfy both sides whatever its role. A person with two accounts defeats it, which is a joiner-mover-leaver control this system does not own |
| *"Why is a produced document immutable?"* | Because the regulator holds the first copy. Re-rendering would make the copy on file and the copy in their hands differ, so a second request for the same format returns the bytes stored the first time, and the UI says so rather than pretending it re-rendered | *"How do you know the bytes are intact?"* — the SHA-256 is stored with the export, returned as a header, re-hashed in the browser, and a mismatch refuses the save instead of writing a file that does not match its own record |

### Observability (§7.5) - পর্যবেক্ষণ

| Question | Answer | Follow-up |
|---|---|---|
| *"How would you know in production that it was mis-screening?"* | Three questions a log cannot answer, each with a metric and a rule: has screening stopped (`aml_last_screening_run_timestamp_seconds`), is any list in force (`aml_watchlists_screening`), is an approved filing sitting unsent (`aml_oldest_approved_unsent_filing_age_seconds`). In all three the API is perfectly healthy | *"What does your scrape do to the database?"* — twenty aggregates behind a 15-second TTL cache, one lock around the refresh, a timeout, and on failure the previous values are **kept** rather than zeroed, because zeroing would fire every "queue empty" alert at once and clear every real one |
| *"Why no customer data in the metrics?"* | An alert id in a label is a customer identifier in a system that keeps it for fifteen days, and a path scanner would create a series per probe. Route **templates** only, one `<unmatched>` sentinel, and an integration test asserts no name, account, amount or email appears | — |

### Network detection (§7.6) - লেনদেনের জাল

| Question | Answer | Follow-up |
|---|---|---|
| *"Your rules each read one account. How do you catch a ring?"* | That was a real gap, named as such: a ring of accounts each staying below every threshold was invisible **by construction**. A directed transfer graph is now derived per screening run from counterparty account numbers, and two deterministic rules read it — R010 funnel account, R011 circular funds | *"Is the graph search bounded?"* — yes, by depth and by node count, because an unbounded cycle search on a real portfolio is how a screening run becomes an outage. The honest limit is that the graph is only as wide as the screening window |
| *"Why account numbers and not names?"* | Names are not identifiers. Two "Md. Rahim" are not one person and one person spells their own name three ways. The graph is built from account numbers, which the bank controls | — |

### Threshold tuning (§7.7) - সীমা শেখা

| Question | Answer | Follow-up |
|---|---|---|
| *"Does the system learn from analyst feedback?"* | It **recommends** and never applies. Each rule template declares which parameter its evidence can be measured against; the recommender reads the judged hits in a window and proposes the value that separates confirmed false positives from confirmed true ones, refusing outright when the two overlap | *"Why not apply it automatically?"* — because a detection threshold that moves without a human signature is a detection threshold nobody owns, and the first question an examiner asks about a missed report is who set the number. The recommendation goes through the same maker-checker as any other rule change |
| *"What does it say when it cannot tell?"* | It refuses and says the distributions overlap, rather than proposing a midpoint. A recommender that always has an answer is a recommender nobody should trust | — |

### Notification delivery (§7.8) - খবর পৌঁছানো

| Question | Answer | Follow-up |
|---|---|---|
| *"How do you guarantee the notification is sent?"* | You cannot guarantee delivery, so the guarantee is narrower and real: the outbox row is written **by the caller's own session, in the same transaction as the change it describes**. "The filing was approved" and "somebody will be told" commit or roll back together. A worker then drains it with classified retries and a dead state that stays visible on a dashboard | *"Why not call the webhook inline?"* — because then an HTTP timeout rolls back an approval, and a compliance decision must not depend on somebody else's endpoint being up |
| *"What is in the payload?"* | An identifier, an event name and a link. Never the customer, the account or the amount — a webhook endpoint and an SMTP relay are not places customer data belongs. The recipient clicks through to the console and is authenticated there | *"Is that not less useful?"* — yes, measurably. It is the trade, and it is written down as [ADR-024](docs/DECISIONS.md) rather than discovered later |

### The case file (§7.9) - কেসের নথি

| Question | Answer | Follow-up |
|---|---|---|
| *"Can an analyst edit a note?"* | There is no edit endpoint and no delete endpoint at all, so "a case file cannot be rewritten" is a property of the API rather than a convention of the interface. A note is **retracted** — the text stays, struck through, with a named reverser and a reason — and a document is **withdrawn**, which destroys the bytes and keeps the record | *"Why keep the retracted text?"* — "we wrote this and then withdrew it" is itself a fact about the case, and a reversal with no stated reason is indistinguishable from a cover-up. Both reversals need a reason of at least ten characters, in the API and in a `CHECK` |
| *"Documents in PostgreSQL? Really?"* | At this scale, yes, and the reasoning is written down with the cost: one consistency boundary, one backup, one access-control surface. The point at which it stops being right is a metric (`aml_case_attachment_bytes_stored`) and an alert at 2 GiB, not a paragraph nobody reads | *"What stops a malicious upload?"* — size first, then a sanitised basename, NFC normalisation, an allowlist of five types, the extension agreeing with the declared type, and **the leading bytes agreeing too**. On the way out it is always `application/octet-stream` with `nosniff`. What it does **not** stop is a genuinely malicious PDF — there is no virus scanner, and that gap is named |
| *"Which reads do you audit?"* | A document download, which is the unusual one. Every system records who *wrote* a document; the act with the most exposure here is a customer's bank statement leaving the application | — |

### Regulator acknowledgement (§7.10) - পাঠানোর পরের হিসাব

| Question | Answer | Follow-up |
|---|---|---|
| *"Why is the regulator's response not just another filing status?"* | Because the word *rejected* means two opposite things. `FilingStatus.REJECTED` is our own checker refusing a draft that never left the building; `AcknowledgementState.REJECTED` is the regulator refusing a report that **was** transmitted — a live, unmet obligation. One column would force one fact to overwrite the other, destroying the record that it reached them at all | *"So what does a rejected filing read as?"* — `status = submitted`, `ack_state = rejected`. Both are true and the console shows both side by side |
| *"Where does the deadline come from?"* | It is computed once from the configured SLA **at the moment of submission** and stored on the row. Deriving it on read would let a settings change rewrite history: raise the window and last month's late filings become punctual | *"What about rows from before the feature?"* — backfilled with a state and deliberately no deadline, because a deadline nobody agreed cannot be invented. They appear as waiting and never as overdue |
| *"Who notices that nobody answered?"* | A daily job, because *nothing happening* is not an event a request can observe. It is the only producer in the system not attached to a request, and its dedupe key carries the date, so running it twice in a day is a no-op | — |

### RBAC and the audit chain (§6) - অনুমতি ও audit

| Question | Answer | Follow-up |
|---|---|---|
| *"Where is permission actually enforced?"* | In three places on purpose: a FastAPI dependency per route, the state machine in the service, and the database. The frontend guard is a courtesy that stops a user pressing a button that was always going to 403; it is not what stops them | *"Which one would you remove?"* — none, but if forced, the frontend one. The database constraint is the only one a new script, a migration or a future service cannot bypass |
| *"Your audit log is hash-chained. Is it immutable?"* | It is tamper-**evident**, and the head is anchored. `UPDATE` and `DELETE` are refused by a trigger and a `REVOKE`, and `make verify-audit` pinpoints an edited row by sequence number. Because a superuser could rewrite a row and recompute the tail, a daily job signs the head — sequence, hash, instant, environment — with an Ed25519 key held outside the database, and verification reports three separate facts so a tampered chain is distinguishable from an untrusted key | *"What is still open?"* — filesystem access to the host yields the signing key, and nothing bounds the interval between checkpoints. *"Why not a blockchain?"* — it would make an audit trail depend on a third party being reachable and send a hash of this deployment's activity outside it; the exportable file gives the useful half, which is an independent copy anybody can verify |

---

## 10.3 The questions designed to trip you up - যে প্রশ্নগুলো ফাঁদ

**বাংলা:** উপরের প্রশ্নগুলো ফিচার নিয়ে। নিচেরগুলো আপনাকে নিয়ে — উদ্দেশ্য হলো
দেখা, আপনি নিজের কাজের দুর্বল জায়গাগুলো জানেন কি না। **প্রতিটার সৎ উত্তরই
সবচেয়ে শক্তিশালী উত্তর।**

**English:** The questions above are about the system. These are about you:
whether you know where your own work is weak. In every case the honest
answer is the strong answer, and a defensive one loses the room.

| The question / প্রশ্ন | The honest answer / সৎ উত্তর |
|---|---|
| *"Has this ever run against real data?"* | **No.** Every transaction is synthetic, generated with labelled typologies so detection quality can be measured at all. Real data would change three things I would expect to get wrong first: name matching across transliterations, counterparty names that are inconsistent for the same entity, and a false-positive rate that no synthetic generator predicts honestly |
| *"How many of these rules did a compliance officer review?"* | **None.** The thresholds come from published BFIU guidance and the rule shapes from standard typologies, but no practitioner has reviewed them. That is why every parameter is administrable from the console rather than compiled in — the system is built to be corrected by somebody who knows better, which is a different claim from being correct |
| *"What is the worst code in this repository?"* | The build tutorial in §13–§25 describes a smaller, earlier version of this system than §4–§7 document. It was kept because the progression is useful to read, but a reader who follows it literally builds something simpler than what is in the repository today, and the guide should say so more loudly than it does |
| *"What would you do differently if you started again?"* | Put the rule registry and the fingerprint in from day one instead of adding them in `0004`. Everything determinism-related — stored evidence hashes, `engine_for(as_of)`, rule-set fingerprints — was retrofitted, and retrofitting reproducibility is much harder than starting with it |
| *"Where is the performance claim weakest?"* | 150,104 txn/sec is **single-process, rules-only, in-memory**, best of five runs. It excludes the database write, the narrative, and any concurrency. It is an honest measure of the rule engine and a dishonest measure of the system, which is why the benchmark names what it excludes |
| *"Your coverage is 89%. What is in the other 11%?"* | Mostly error branches that need a failing database or a failing provider to reach, plus the `pragma: no cover` paths that are guarded by a query. The gate is 80% and the number is reported, not targeted — coverage is a floor against untested code, not a goal |
| *"Could somebody deploy this to a bank tomorrow?"* | No, and the list of reasons is in the inventory above: no SSO, no MFA, no secrets manager, no real data ingestion, no virus scanning, no external audit anchoring, no load proof. What they *could* do tomorrow is read the controls and the ADRs and argue with the trade-offs, which is what it was built for |
| *"Which of your own decisions do you least believe in?"* | Storing documents as `bytea`. It is right at this scale and wrong at every scale, and I have seen the argument go badly in a review. I kept it because the alternative loses a consistency boundary that a compliance record genuinely needs, and I made the exit visible as a metric and an alert rather than as a promise |
| *"You generated a lot of this with tooling. What did you actually decide?"* | The arguable parts, which are the parts written down: eleven ADRs' worth of trade-offs, the refusal to let a model decide anything, maker-checker in the database rather than the service, the payload-is-a-pointer rule, and the eighteen gaps and forty-five defects in §9. Code is cheap to produce and judgement is not, so the judgement is what the documents argue for |

---

## 10.4 Where it scales, component by component - কোথায় কতদূর, তারপর কী

**বাংলা:** "স্কেল করে কি না" প্রশ্নের সৎ উত্তর কখনো হ্যাঁ/না নয় — উত্তরটা হলো
**কোথায় প্রথমে আটকাবে, আর তখন কী বদলাতে হবে**। এই টেবিলটাই সেই উত্তর।

**English:** "Does it scale?" has no yes/no answer. The useful answer is
where each component stops first and what the next change is. Nothing in the
right-hand column is built; the point is that each one is a known change
rather than a rewrite. The architecture-level version of this argument is in
[§4.11](#411-how-it-scales-further---আরও-স্কেল-কীভাবে-করা-যাবে); this
table is per component.

| Component / অংশ | Today / এখন | Where it stops first / প্রথম সীমা | The next change / পরের পদক্ষেপ |
|---|---|---|---|
| **Rule engine** | 150,104 txn/sec single-process, rules-only | CPU on one core; the graph rules are the expensive ones | Shard by account number across processes — the rules are pure functions of one account's transactions plus a graph snapshot, so there is nothing to coordinate |
| **Screening run** | One run reads a window of transactions into memory | Memory, at a window wide enough to matter for R010/R011 | Stream the window and build the graph incrementally; the graph is already derived per run rather than stored, so only the builder changes |
| **PostgreSQL writes** | Single primary, 43 monthly partitions on `transactions` | Write throughput on one primary, and the partition calendar expiring ~18 months after deployment — a **named gap**, because nothing calls the helper that extends it | Schedule the existing `create_transaction_partition(date)` helper (two hours of work, [§9.6](#96-improvement-opportunities-ranked---উন্নতির-সুযোগ-ক্রম-অনুসারে)), then read replicas for the console's queries |
| **PostgreSQL reads** | Every console query hits the primary | The metrics scrape's twenty aggregates, which is why they sit behind a TTL cache | Move the aggregates to a materialised view refreshed by the worker, or point the scrape at a replica |
| **Case documents** | `bytea`, 5 MB per document, 20 per case | Backup and restore time, stated as `aml_case_attachment_bytes_stored` with an alert at 2 GiB | Move the blob table to an object store behind the same service interface; the metadata table, the audit entry and the digest check do not change |
| **Narrative generation** | One local model, cached, with a fallback template | Model latency under concurrent alerts — the 99.68% call reduction is what makes it viable at all | A queue in front of the provider with a concurrency limit, and a cloud provider for burst; the provider abstraction already exists |
| **Notification outbox** | One worker, 10-second drain, `FOR UPDATE SKIP LOCKED` | Not throughput — `SKIP LOCKED` already allows many workers — but a noisy rule producing up to 25 messages from one run | Digest and per-user routing, which is the open half of [§9.5 gap 16](#95-the-gaps---আঠারোটি-ফাঁক) |
| **API** | Uvicorn workers behind one container | Connection pool before CPU | Raise the pool, then scale the container horizontally — the API is stateless, and every piece of state that matters is in PostgreSQL or Redis |
| **Frontend** | Route-level code splitting, 3.1 s build | Nothing yet at this size; the alert queue is server-paginated | Virtualised tables if a page ever needs thousands of rows, which no screen does today |
| **Audit chain** | `FOR UPDATE` serialises the chain head | Writes per second on one row, which is the deliberate cost of a chain | Chain per entity type, or batch entries under one head — both weaken "one sequence proves no deletion", so this is a trade, not a fix |

---

## 10.5 What must not be built, and why - যা বানানো উচিত নয়

**বাংলা:** [§4.10](#410-what-else-could-be-built---আর-কী-কী-ফিচার-যোগ-করা-যেত)-এ
Tier 3 তালিকা আছে — এখানে তার চেয়ে কড়া কথাটা: কোন জিনিসগুলো যোগ করলে এই
প্রজেক্টের **মূল দাবিটাই** মিথ্যা হয়ে যাবে।

**English:** Tier 3 in §4.10 lists what is not worth building. This is the
shorter and harder list: what would make the project's central claim false.

| Never / কখনো নয় | Why it breaks the claim / কেন দাবিটাই ভেঙে যায় |
|---|---|
| **A model that scores, classifies or closes an alert** | "The model flagged it" is not an answer to a regulator, and every determinism claim in this repository becomes void the moment a non-reproducible component touches a decision. If it is added at all it must be advisory only, visibly separate, and unable to create, score or close anything |
| **A model reading policy documents to decide what is suspicious** | Worse than the above: unauditable, non-reproducible, and unable to cite the threshold it applied. Retrieval over *policy* to help a human draft is a different and defensible feature; retrieval to *decide* is not |
| **Auto-applying a tuned threshold** | A detection threshold nobody signed is a threshold nobody owns. The recommender exists precisely because recommending and applying are different acts with different accountability |
| **Deleting anything in the audit, case or correspondence record** | An "admin delete" on any of the three turns every append-only guarantee into a convention. Retraction and withdrawal exist so that a mistake has a legitimate path that preserves the record |
| **Sending case detail in a notification** | A webhook endpoint and an SMTP relay are outside the access-control boundary. The moment a payload carries a customer name, every reviewer's first question becomes "where else does this data go?" |
| **Relaxing maker-checker for "urgent" filings** | The urgent case is exactly the one somebody will later ask about. An emergency path that bypasses the second signature is the control not existing |
| **Making the demo seed look like real data** | Synthetic data labelled as synthetic is a strength; plausible-looking fake customer records in a public repository are a liability, and `is_synthetic` exists on every generated row for that reason |

---

## 10.6 How to read this repository - কে কীভাবে পড়বে

**বাংলা:** একেকজন পাঠকের দরকার একেক রকম। তিনটা পথ দেওয়া হলো।

**English:** Three reading paths, because a recruiter, an engineer and a
compliance reviewer are looking for different things.

| Reader / পাঠক | Read this, in this order | Why |
|---|---|---|
| **Recruiter / hiring manager**<br>**নিয়োগকারী** | [README](README.md) capability table → [§9.1](#91-the-verdict-in-one-page---এক-পাতায়-রায়) → [§9.8](#98-the-fifty-two-defects-found-during-the-build---যে-৫২টি-বাগ-ধরা-পড়েছে) | Fifteen minutes to the claim, the verdict and the evidence that the system was actually run rather than merely written |
| **Engineer**<br>**ইঞ্জিনিয়ার** | [§4](#4-the-whole-project-in-one-read---এক-পড়াতেই-পুরো-প্রজেক্ট) → [§5](#5-the-three-controls-in-detail---তিনটি-নিয়ন্ত্রণ---বিস্তারিত) → [§7](#7-the-features-in-detail---প্রতিটি-ফিচার-বিস্তারিত) for the feature they care about → [`docs/DECISIONS.md`](docs/DECISIONS.md) | The design, then the controls, then one feature in depth, then the trade-offs with their costs stated |
| **Compliance reviewer**<br>**কমপ্লায়েন্স** | [§4.4](#44-the-business-logic---all-eleven-rules---এগারোটি-রুল) → [§6](#6-roles-and-permissions---rbac---কে-কী-করতে-পারবে) → [§7.4](#74-filing-export---ctr-ও-str-নথি-তৈরি) and [§7.10](#710-regulator-acknowledgement---পাঠানোর-পরে-কী-হলো) → [§9.5](#95-the-gaps---আঠারোটি-ফাঁক) | The rules and what they cite, who may do what, the reporting chain end to end, and then the limits — stated by the system rather than discovered by the reviewer |

---

# Part IV - Using it - কাজে লাগানো

**বাংলা:** ইন্টারভিউতে কীভাবে বলবেন, আর কিছু ভাঙলে কী করবেন।

**English:** How to talk about it, and what to do when something breaks.

---

# 11. What to Say in Interviews - ইন্টারভিউতে কী বলবেন

### The 30-second pitch - ৩০ সেকেন্ডের উত্তর

**বাংলা:** ইন্টারভিউতে "প্রজেক্টটা বলুন" জিজ্ঞেস করলে এই কথাগুলোই বলবেন —
মূল কথা একটাই: **LLM-কে সিদ্ধান্তের পথ থেকে সরিয়ে রাখা হয়েছে**। কমপ্লায়েন্সে
একই লেনদেনে দুইবার দুই উত্তর মানেই নিয়ন্ত্রকের কাছে জবাবদিহির সংকট। পাশাপাশি
এই সিদ্ধান্তেই LLM কল **৯৯%-এর বেশি কমেছে**, কারণ শুধু HIGH মাত্রার alert
মডেল পর্যন্ত পৌঁছায়।

> "I built an AML (Anti-Money Laundering) transaction monitoring copilot. The interesting decision was keeping the LLM (Large Language Model) out of the decision path entirely — a deterministic rule engine makes every call, and the LLM only drafts the STR (Suspicious Transaction Report) narrative. In compliance, a non-deterministic classifier is a regulatory liability: you can't explain to a regulator why the same transaction scored differently on Tuesday. Keeping the decision deterministic also cut LLM calls by over 99% versus the naive approach, because only HIGH-severity alerts ever reach the model."

### Likely follow-ups and strong answers - সম্ভাব্য প্রশ্ন ও শক্ত উত্তর

> **বাংলা:** নিচের প্রশ্নগুলো পুরো প্রজেক্ট নিয়ে। **প্রতিটা ফিচারের আলাদা
> প্রশ্ন-উত্তর** আছে [§10.২](#102-interview-questions-feature-by-feature---প্রতিটা-ফিচারের-প্রশ্ন-ও-উত্তর)-এ,
> আর যে প্রশ্নগুলো আপনাকে ফাঁদে ফেলার জন্য করা হয় সেগুলো
> [§10.৩](#103-the-questions-designed-to-trip-you-up---যে-প্রশ্নগুলো-ফাঁদ)-এ।
>
> **English:** The questions below are about the project as a whole. The
> per-feature questions — one set for each of the ten features — are in
> [§10.2](#102-interview-questions-feature-by-feature---প্রতিটা-ফিচারের-প্রশ্ন-ও-উত্তর),
> and the ones aimed at you rather than the system are in
> [§10.3](#103-the-questions-designed-to-trip-you-up---যে-প্রশ্নগুলো-ফাঁদ).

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

# 12. Troubleshooting - সমস্যা সমাধান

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

# Part V - Appendix: building the first prototype - পরিশিষ্ট: প্রথম প্রোটোটাইপ

> ## ⚠️ এই অংশটা আজকের repo বর্ণনা করে না / This part does not describe today's repo
>
> **বাংলা:** §১৩ থেকে §২৫ হলো একদম প্রথম প্রোটোটাইপটা শূন্য থেকে বানানোর
> ধাপে-ধাপে নির্দেশনা — রুল ইঞ্জিন, ন্যারেটিভ লেয়ার, একটা ছোট API, টেস্ট আর
> Docker। অর্থাৎ একটা ছোট, একক-প্যাকেজ সংস্করণ (`src/aml_copilot/…`), যার কোনো
> ডেটাবেস ছিল না, auth ছিল না, frontend ছিল না। আজকের repo-র গঠন
> সম্পূর্ণ আলাদা (`backend/src/screening/rules/…`, `frontend/src/features/…`)।
>
> **তাহলে এটা রাখা হলো কেন?** কারণ যুক্তিগুলো এখনো ঠিক, আর কেউ যদি নিজে
> শূন্য থেকে এরকম একটা জিনিস বানাতে চান, এটাই সবচেয়ে কাজের অংশ। কিন্তু
> **সিস্টেমটা বুঝতে চাইলে Part II পড়ুন, এটা নয়।**
>
> **English:** §13 to §25 are the original step-by-step build of the *first*
> prototype — the rule engine, the narrative layer, a small API, tests and
> Docker. Followed literally they produce a small single-package version
> (`src/aml_copilot/…`) with no database, no authentication and no frontend. The repository today is
> organised completely differently (`backend/src/screening/rules/…`,
> `frontend/src/features/…`).
>
> It is kept because the progression is worth reading and because each step
> states the reasoning that finished code can only imply. Everything the appendix lacks — PostgreSQL, RBAC, the audit
> chain, filing, watchlists, observability and the ten feature chapters —
> is documented in
> [§4](#4-the-whole-project-in-one-read---এক-পড়াতেই-পুরো-প্রজেক্ট) through
> [§10](#10-full-project-analysis---পুরো-প্রজেক্টের-বিশ্লেষণ).
>
> **আজকের সিস্টেমটা বুঝতে চাইলে §৪ থেকে পড়ুন; কীভাবে গড়ে উঠল জানতে চাইলে
> এখান থেকে। To understand the system as it stands, start at §4. To
> understand how it got there, start here.**

---

> ## ⚠️ What this appendix leaves out - এই পরিশিষ্টে যা নেই
>
> The project described **in this appendix** has been built and extended
> far past it. Read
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
> | Persistence | none (roadmap item) | PostgreSQL 16, month-partitioned, 28 domain tables |
> | Audit | none | append-only, SHA-256 hash-chained, trigger-enforced |
> | Auth | none | JWT (JSON Web Token) + Argon2id, 4 roles, refresh rotation with reuse detection |
> | User administration | none | 9 admin endpoints; forced rotation of any password an admin has seen |
> | Workflow | none | declared state machine, maker-checker as a DB `CHECK` |
> | Frontend | none | React 18 + TypeScript strict + Ant Design 5 |
> | Guardrail | roadmap item | implemented — rejects figures absent from evidence |
> | Rule structure | one method per rule in one class | one file per rule + a registry |
> | `/rules` | hand-written list | generated from the live rules and settings |
> | Money | `float` | `Decimal` / `NUMERIC(20,2)` / integer paisa end to end |
> | Tests | ~40 | 1,322, with a real PostgreSQL integration suite |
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

# 13. Step 0: Project Setup - প্রজেক্ট সেটআপ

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

# 14. Step 1: Config and LLM Provider Layer - কনফিগ ও LLM লেয়ার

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

# 15. Step 2: Data Models Pydantic - ডেটা মডেল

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

# 16. Step 3: Synthetic Data Generator - সিনথেটিক ডেটা জেনারেটর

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

# 17. Step 4: Deterministic Rule Engine - রুল ইঞ্জিন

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

# 18. Step 5: LLM Narrative and Typology Layer - LLM ন্যারেটিভ লেয়ার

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

# 19. Step 6: Orchestration Pipeline - অর্কেস্ট্রেশন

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

# 20. Step 7: FastAPI Service - API সার্ভিস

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

# 21. Step 8: Tests - টেস্ট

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

# 22. Step 9: Docker and docker-compose - ডকার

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

# 23. Step 10: GitHub Actions CI - CI পাইপলাইন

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

# 24. Step 11: Deploy Free to Cloud - ফ্রি ক্লাউড ডিপ্লয়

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

# 25. Step 12: Benchmark and Measure - বেঞ্চমার্ক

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
