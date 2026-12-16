# ═══════════════════════════════════════════════════════════════════
#  AML Transaction Monitoring Copilot — developer entrypoints
#  `make help` lists everything.
# ═══════════════════════════════════════════════════════════════════
.DEFAULT_GOAL := help
SHELL := /bin/bash
BE := backend
FE := frontend
COMPOSE := docker compose
DC_RUN := $(COMPOSE) run --no-deps --rm

# Prefer the project venv's interpreter over whatever is on PATH. Each
# recipe line runs in its own shell, so an activation cannot carry across
# lines, and `make` does not inherit an activation from the calling shell
# either. Resolving the interpreter by path means these targets work with
# or without an activated venv, instead of failing on a missing import
# and looking like a broken dependency.
PY := $(shell [ -x "$(CURDIR)/$(BE)/.venv/bin/python" ] \
         && echo "$(CURDIR)/$(BE)/.venv/bin/python" || echo python3)

.PHONY: help
help: ## Show this help
	@grep -hE '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
	 | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2}'

# ── Bootstrap ─────────────────────────────────────────────────────
.PHONY: env
env: ## Copy every .env.example → .env (never overwrites an existing file)
	@for f in . $(BE) $(FE); do \
	  if [ -f "$$f/.env" ]; then echo "kept    $$f/.env"; \
	  else cp "$$f/.env.example" "$$f/.env"; echo "created $$f/.env"; fi; \
	done
	@echo "→ set JWT_SECRET_KEY in backend/.env before running (make secret)"

.PHONY: secret
secret: ## Print a fresh 64-char JWT_SECRET_KEY to paste into backend/.env
	@python3 -c "import secrets; print('JWT_SECRET_KEY=' + secrets.token_urlsafe(48))"

.PHONY: install
install: env ## Install backend + frontend dependencies for bare-metal dev
	cd $(BE) && python3 -m venv .venv \
	  && . .venv/bin/activate && pip install -U pip && pip install -e ".[local,dev]"
	cd $(FE) && (npm ci || npm install)

# ── Run (Docker) ──────────────────────────────────────────────────
.PHONY: up
up: env ## Start the stack (postgres, redis, api, worker, web) + migrate
	$(COMPOSE) up -d --build
	@echo "API  → http://localhost:$${API_HOST_PORT:-8000}/docs"
	@echo "Web  → http://localhost:$${WEB_HOST_PORT:-5173}"

.PHONY: up-llm
up-llm: env ## Start the stack plus a local Ollama model server ($0 LLM)
	$(COMPOSE) --profile llm up -d --build

.PHONY: down
down: ## Stop the stack, keep the database volume
	$(COMPOSE) down

.PHONY: reset
reset: ## Stop the stack and DROP all volumes — destroys the database
	$(COMPOSE) down --volumes

.PHONY: logs
logs: ## Tail api + worker logs
	$(COMPOSE) logs -f api worker

.PHONY: sh
sh: ## Shell into the running api container
	$(COMPOSE) exec api bash

# ── Database ──────────────────────────────────────────────────────
.PHONY: migrate
migrate: ## Apply all Alembic migrations
	$(COMPOSE) exec api alembic upgrade head

.PHONY: revision
revision: ## Autogenerate a migration — make revision m="add dispositions"
	$(COMPOSE) exec api alembic revision --autogenerate -m "$(m)"

.PHONY: downgrade
downgrade: ## Roll back one migration
	$(COMPOSE) exec api alembic downgrade -1

.PHONY: seed
seed: ## Load the synthetic demo portfolio + demo users, then screen it
	$(COMPOSE) exec api python -m scripts.seed

.PHONY: psql
psql: ## Open a psql shell on the running database
	$(COMPOSE) exec postgres sh -lc 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'

# ── Quality gates ─────────────────────────────────────────────────
.PHONY: lint
lint: ## Lint + type-check both services
	cd $(BE) && ruff check src tests scripts ../evaluation \
	  && ruff format --check src tests scripts \
	  && python3 -m compileall -q ../evaluation \
	  && mypy src
	cd $(FE) && npm run lint && npm run typecheck

.PHONY: fmt
fmt: ## Auto-format both services
	cd $(BE) && ruff format src tests scripts && ruff check --fix src tests scripts
	cd $(FE) && npm run format

.PHONY: test
test: ## Run every test suite (backend needs no LLM and no database)
	cd $(BE) && pytest
	cd $(FE) && npm run test -- --run

.PHONY: bench
bench: ## Measure throughput, precision/recall, LLM-call reduction
	cd $(BE) && python -m scripts.benchmark

.PHONY: bench-models
bench-models: ## Benchmark every model in BENCHMARK_MODELS (backend/.env)
	cd $(BE) && PYTHONPATH=. $(PY) ../evaluation/runners/model_benchmark.py

.PHONY: bench-deterministic
bench-deterministic: ## 500+ case benchmark of the rule engine and guardrail (no model needed)
	cd $(BE) && PYTHONPATH=. $(PY) ../evaluation/runners/deterministic_benchmark.py

.PHONY: llm-info
llm-info: ## Show the requested accelerator vs the one actually in use
	cd $(BE) && PYTHONPATH=. $(PY) -m scripts.llm_info

.PHONY: verify-audit
verify-audit: ## Re-walk the audit-log hash chain and report any tampering
	$(COMPOSE) exec api python -m scripts.verify_audit

.PHONY: ci
ci: lint test ## Everything CI runs
