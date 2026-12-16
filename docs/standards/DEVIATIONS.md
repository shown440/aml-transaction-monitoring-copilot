# Deviations from the backend standard

The backend follows the `production-fast-api-template` structure rules.
Where it differs, the difference is listed here with its reason — §12 of
that standard requires a deviation to be explained rather than taken
silently.

Nothing below is a shortcut. Each is a case where the template's shape
assumes a capability this project does not have, or where following it
literally would break something the project does guarantee.

---

## Contents

1. [What is followed exactly](#1-what-is-followed-exactly)
2. [Directories that do not exist](#2-directories-that-do-not-exist)
3. [One central settings class instead of per-area config](#3-one-central-settings-class-instead-of-per-area-config)
4. [A repository layer inside each domain](#4-a-repository-layer-inside-each-domain)
5. [`src/api/meta.py` for application-level endpoints](#5-srcapimetapy-for-application-level-endpoints)
6. [Naming choices inside the shared layers](#6-naming-choices-inside-the-shared-layers)
7. [Companion standards documents are absent](#7-companion-standards-documents-are-absent)
8. [Open 🟡 decisions not taken](#8-open--decisions-not-taken)

---

## 1. What is followed exactly

| Rule | Status |
|---|---|
| One application, one `src/` package | ✅ |
| One `FastAPI()` entry point (`src/main.py`) | ✅ |
| Never a second entry point | ✅ — the arq worker is `src/execution/background_worker.py`, calling the same service functions |
| One central API router (`src/api/v1/router.py`) | ✅ — no domain router mounts itself |
| Domain-oriented modules | ✅ — `auth`, `screening`, `alerts`, `audit` |
| No duplicated shared layers | ✅ — `src/llm/` and `src/guardrails/` exist once; domains consume them |
| Provider-neutral naming | ✅ — `llm/client.py`, `llm/providers.py`, not `ollama_client.py` |
| `common/` holds no business logic | ✅ — money, clock, hashing, logging, cache, schema base |
| `__init__.py` in every Python directory under `src/` | ✅ |
| `.gitkeep` in non-Python directories that must survive | ✅ — `src/llm/prompts/{system,tasks,templates}/` |
| Explicit cross-package imports (`from src.auth import ...`) | ✅ |
| Tests mirror `src/` | ✅ |
| `evaluation/` separate from `tests/` | ✅ — model benchmarking lives there |
| `src/evaluation/` holds contracts only, no framework imports | ✅ |
| Reuse existing files before adding new ones | ✅ |

---

## 2. Directories that do not exist

The template describes a FastAPI + RAG + Agentic AI backend. This service
is the first of those three. The rest are omitted rather than scaffolded
empty, because §11 is explicit that placeholders must not imply
capability that is not there, and an empty `agents/` tree in a compliance
repository invites exactly the wrong question.

| Template directory | Why absent |
|---|---|
| `src/rag/` | No retrieval. The LLM receives one alert's evidence inline; there is no corpus, no index and no citation surface |
| `src/agents/` | No agent. The model drafts prose from a decision already made — it takes no actions, calls no tools and has no plan |
| `src/cognition/` | No reasoning loop, for the same reason |
| `src/providers/` | No external service boundary yet. The LLM adapters live in `src/llm/` as rule 7 permits; a vector store, MCP connector or queue provider would create this directory |
| `src/models.py` | "Genuinely shared models only" — there are none. Every ORM model is owned by a domain |
| `src/execution/` (most of it) | Only `background_worker.py` exists. A thread-pool helper, action resolver and job scheduler would be speculative: there is one job type, and nothing CPU-heavy on the request path |

If RAG or agents are added, each gets its directory then — with the
guardrail checkpoints and evaluation coverage the standard requires.

---

## 3. One central settings class instead of per-area config

**Template:** `src/auth/config.py` (`AUTH_` prefix), `src/llm/config.py`
(`LLM_` prefix), `src/rag/config.py` (`RAG_` prefix), and so on.

**Here:** a single `src/config.py` with one `Settings` class.

**Why.** Splitting it would rename every environment variable:
`OLLAMA_MODEL` → `LLM_OLLAMA_MODEL`, `CTR_THRESHOLD` →
`SCREENING_CTR_THRESHOLD`, and so on through roughly ninety variables.

Those names are a published interface here, not an implementation
detail. `backend/.env` is how an operator follows a regulatory circular,
rebrands the product, and switches the model under benchmark — the
project's own documentation tells them to edit exactly these names. A
rename would invalidate every `.env` in existence and every line of the
guide that quotes one, in exchange for file-boundary tidiness.

**What is kept from the rule's intent.** Validation still happens once, at
startup, in one place; nothing reads `os.environ` directly; and the
settings object is grouped and commented by area so the sections the
template would split into files are still visible as sections.

**Revisit when** a second service shares this codebase and needs only part
of the configuration. At that point the prefixes earn their cost.

---

## 4. A repository layer inside each domain

**Template:** `example_domain/` lists `service.py` and `utils.py`, with no
repository.

**Here:** each domain also has `repository.py`.

**Why.** Queries are the part of this system most worth isolating. The
alert queue has filter combinations, partial-index-backed predicates and
a `GROUP BY` joining alerts to dispositions; folding those into
`service.py` would produce a file where the case-workflow rules are hard
to find among the SQL. Keeping them apart also means a query can be
optimised without touching business logic, and the service layer reads as
orchestration.

This adds a file rather than duplicating a shared layer, so it does not
breach rule 6 or rule 13.

---

## 5. `src/api/meta.py` for application-level endpoints

**Template:** `src/api/v1/` contains only `router.py`.

**Here:** `src/api/meta.py` holds `/health`, `/health/live`,
`/health/ready` and `/meta`.

**Why.** These are not a business domain — inventing `src/health/` to
satisfy the shape would be worse. They are also deliberately *unversioned*:
an orchestrator's liveness probe must not have to know the API version,
and `/meta` is read by the frontend before it knows anything else.

They mount directly on the app in `src/main.py`, at the root, alongside
the versioned router rather than inside it.

---

## 6. Naming choices inside the shared layers

| Template | Here | Reason |
|---|---|---|
| `llm/client.py` | `llm/client.py` + `llm/providers.py` | The base protocol, retries and JSON extraction are one concern; the four vendor adapters are another. Rule 7 allows vendor specifics in `src/llm/` |
| `llm/structured_output.py` | `llm/client.py::complete_json` | One method, not a module. A separate file for it would be an empty indirection |
| `llm/prompts/{system,tasks,templates}/` | `llm/prompts/narrative.py` | One prompt surface exists. The three directories are kept with `.gitkeep` for when there are more |
| `guardrails/validators/` | present, empty (`.gitkeep`) | The one check in use is numeric-figure verification, which lives in `guardrails/service.py`. A validator module per check is right once there are several |
| `alerts/filing_models.py` | — | `alerts/models.py` already holds five ORM classes; filings are a distinct lifecycle with their own constraints, so they get their own module rather than a sixth class in a long file |

---

## 7. Companion standards documents are absent

The standard instructs that `ASYNC_EXECUTION.md`,
`PYDANTIC_STANDARDS.md`, `API_CONVENTIONS.md`, `GUARDRAILS.md`,
`AI_EVALUATION.md`, `API_SECURITY.md` and `AGENT_SECURITY.md` be copied
into `docs/standards/`, and that each be read before writing the
corresponding code.

**Those files were not provided.** Only the unified skill document exists
in `fastapi-backend-skills/`. The summaries in its §5–§10 were followed;
the detailed conventions in the companion documents could not be, because
they were not available to read.

This matters most for §9 (AI evaluation) and §10 (security), where the
summaries point at rules the detail would have specified. If the companion
documents are supplied, the code should be re-checked against them —
particularly the guardrail checkpoint placement and the
`tests/security/` layout.

---

## 8. Open 🟡 decisions not taken

The standard marks some decisions as needing approval rather than a
default. These remain open:

| Decision | Current state |
|---|---|
| Rate-limiter backend | Redis fixed-window, which admits up to 2× the limit across a boundary. Documented in `src/common/cache.py`. A sliding log would be exact and costs a sorted-set entry per request |
| Local accounts vs an external identity provider | Local accounts with Argon2id, because there is no IdP to federate with in a portfolio deployment |
| `evaluation/reports/` git-ignored | Yes — generated output |
| Queue implementation | arq, for the reason in `docs/DECISIONS.md` ADR-011 |

---

Reviewed against `production-fast-api-template` v1.0.0.
