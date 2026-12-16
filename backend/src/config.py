"""Single source of truth for every runtime setting.

Three rules this module exists to enforce:

1. **Nothing in the codebase reads ``os.environ``.** Every value arrives
   here, gets a type, and gets validated at import time. A malformed
   threshold therefore fails the container's health check instead of
   silently producing a wrong number in a regulatory filing.

2. **Money is ``Decimal``, never ``float``.** ``0.1 + 0.2 != 0.3`` in
   binary floating point. A reporting threshold compared with a float is
   a latent off-by-a-fraction bug, and on a CTR threshold that is a
   regulatory breach, not a rounding nuisance.

3. **Every regulatory limit is configuration.** Thresholds move by
   circular. Hardcoding BDT 10,00,000 would mean a code deploy to follow
   a rule change, and would make the engine Bangladesh-only.
"""

from __future__ import annotations

import secrets
from decimal import Decimal
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import (
    AnyHttpUrl,
    Field,
    PostgresDsn,
    computed_field,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.constants import DEFAULT_ENV_FILE, MINOR_UNITS_PER_MAJOR, AppEnv, LogFormat, RiskLevel

# A positive monetary amount in major units (BDT), parsed as Decimal.
MoneyField = Annotated[Decimal, Field(gt=Decimal("0"), decimal_places=2)]
# A ratio expressed as 0.0–1.0.
RatioField = Annotated[float, Field(gt=0.0, le=1.0)]


class Settings(BaseSettings):
    """Validated application settings loaded from ``backend/.env``.

    Field names map 1:1 to upper-case environment variables, so
    ``ctr_threshold`` reads ``CTR_THRESHOLD``.
    """

    model_config = SettingsConfigDict(
        env_file=DEFAULT_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        validate_default=True,
    )

    # ──────────────────────────────────────────────────────────────
    #  1. Branding / identity — rebrandable without touching code
    # ──────────────────────────────────────────────────────────────
    app_name: str = "AML Transaction Monitoring Copilot"
    app_short_name: str = "AML Copilot"
    app_tagline: str = "Deterministic rules decide. The LLM only explains."
    org_name: str = "Demo Commercial Bank"
    org_short_name: str = "DCB"
    org_branch_default: str = "0001"

    author_name: str = "MD Shifullah"
    author_github_url: str = "https://github.com/shown440"
    author_linkedin_url: str = "https://www.linkedin.com/in/shown440/"
    support_email: str = "noreply@example.com"

    # ──────────────────────────────────────────────────────────────
    #  2. Jurisdiction / regulatory context
    # ──────────────────────────────────────────────────────────────
    jurisdiction: str = "Bangladesh"
    regulator_name: str = "BFIU"
    regulator_long_name: str = "Bangladesh Financial Intelligence Unit"
    currency_code: str = Field(default="BDT", min_length=3, max_length=3)
    currency_symbol: str = "৳"
    display_timezone: str = "Asia/Dhaka"

    # ──────────────────────────────────────────────────────────────
    #  3. Runtime
    # ──────────────────────────────────────────────────────────────
    app_env: AppEnv = AppEnv.DEVELOPMENT
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_format: LogFormat = LogFormat.CONSOLE
    api_v1_prefix: str = "/api/v1"
    cors_allow_origins: str = "http://localhost:5173"
    enable_api_docs: bool = True

    # ──────────────────────────────────────────────────────────────
    #  4. PostgreSQL
    # ──────────────────────────────────────────────────────────────
    postgres_host: str = "localhost"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_db: str = "src"
    postgres_user: str = "aml_app"
    postgres_password: str = ""
    postgres_schema: str = "aml_core"
    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_pool_timeout_seconds: int = Field(default=30, ge=1)
    db_pool_recycle_seconds: int = Field(default=1800, ge=60)
    db_echo_sql: bool = False
    db_statement_timeout_ms: int = Field(default=15_000, ge=1_000)

    # ──────────────────────────────────────────────────────────────
    #  5. Redis
    # ──────────────────────────────────────────────────────────────
    redis_host: str = "localhost"
    redis_port: int = Field(default=6379, ge=1, le=65535)
    redis_password: str = ""
    redis_db_cache: int = Field(default=0, ge=0, le=15)
    redis_db_queue: int = Field(default=1, ge=0, le=15)
    narrative_cache_ttl_seconds: int = Field(default=604_800, ge=0)
    idempotency_ttl_seconds: int = Field(default=86_400, ge=60)

    # ──────────────────────────────────────────────────────────────
    #  6. Auth
    # ──────────────────────────────────────────────────────────────
    jwt_secret_key: str = ""
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    jwt_issuer: str = "aml-copilot"
    jwt_audience: str = "aml-copilot-web"
    access_token_ttl_minutes: int = Field(default=15, ge=1, le=1440)
    refresh_token_ttl_days: int = Field(default=7, ge=1, le=90)
    argon2_time_cost: int = Field(default=3, ge=1)
    argon2_memory_cost_kib: int = Field(default=65_536, ge=8_192)
    argon2_parallelism: int = Field(default=4, ge=1)
    login_max_attempts: int = Field(default=5, ge=1)
    login_lockout_minutes: int = Field(default=15, ge=1)
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cookie_domain: str = ""
    enforce_maker_checker: bool = True

    demo_admin_email: str = "admin@example.com"
    demo_admin_password: str = ""
    demo_analyst_email: str = "analyst@example.com"
    demo_analyst_password: str = ""
    demo_supervisor_email: str = "supervisor@example.com"
    demo_supervisor_password: str = ""
    demo_officer_email: str = "officer@example.com"
    demo_officer_password: str = ""

    # ──────────────────────────────────────────────────────────────
    #  7. Rate limiting
    # ──────────────────────────────────────────────────────────────
    rate_limit_enabled: bool = True
    rate_limit_default_per_minute: int = Field(default=120, ge=1)
    rate_limit_login_per_minute: int = Field(default=10, ge=1)
    rate_limit_screen_per_minute: int = Field(default=20, ge=1)
    rate_limit_narrate_per_minute: int = Field(default=10, ge=1)

    # ──────────────────────────────────────────────────────────────
    #  8. AML thresholds
    # ──────────────────────────────────────────────────────────────
    ctr_threshold: MoneyField = Decimal("1000000.00")
    ctr_score: int = Field(default=25, ge=0, le=100)

    structuring_window_hours: int = Field(default=48, ge=1, le=720)
    structuring_min_count: int = Field(default=3, ge=2, le=100)
    structuring_band_pct: RatioField = 0.20
    structuring_score: int = Field(default=45, ge=0, le=100)

    high_risk_countries: str = "IR,KP,MM,AF,SY"
    high_risk_score: int = Field(default=40, ge=0, le=100)

    rapid_movement_min_credit: MoneyField = Decimal("500000.00")
    rapid_movement_outflow_ratio: RatioField = 0.85
    rapid_movement_window_hours: int = Field(default=24, ge=1, le=168)
    rapid_movement_score: int = Field(default=40, ge=0, le=100)

    velocity_max_txn_per_day: int = Field(default=15, ge=1, le=10_000)
    velocity_score: int = Field(default=25, ge=0, le=100)

    round_amount_min: MoneyField = Decimal("100000.00")
    round_amount_multiple: MoneyField = Decimal("100000.00")
    round_amount_min_count: int = Field(default=4, ge=2, le=100)
    round_amount_score: int = Field(default=15, ge=0, le=100)

    income_mismatch_multiplier: int = Field(default=10, ge=2, le=1_000)
    income_mismatch_score: int = Field(default=30, ge=0, le=100)

    risk_band_medium: int = Field(default=25, ge=1, le=100)
    risk_band_high: int = Field(default=50, ge=1, le=100)
    risk_band_critical: int = Field(default=80, ge=1, le=100)
    risk_score_cap: int = Field(default=100, ge=1)
    narrate_min_risk_level: RiskLevel = RiskLevel.HIGH

    # ──────────────────────────────────────────────────────────────
    #  9. LLM
    # ──────────────────────────────────────────────────────────────
    llm_enabled: bool = True
    llm_provider: Literal["ollama", "gemini", "openai", "anthropic"] = "ollama"
    llm_temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    llm_max_tokens: int = Field(default=1500, ge=128, le=32_000)
    llm_timeout_seconds: int = Field(default=120, ge=5)
    llm_max_retries: int = Field(default=2, ge=0, le=5)

    ollama_host: AnyHttpUrl = AnyHttpUrl("http://localhost:11434")
    ollama_model: str = "llama3.1:8b"

    # ── Compute / accelerator ─────────────────────────────────────
    #
    # These choose whether the GPU is used and how — not *which* GPU
    # backend exists. Metal vs CUDA is decided by the host hardware and
    # the model server's build, and no client setting can override that.
    # What is controllable from here is layer offload, device index, and
    # the CPU/memory knobs. All of it travels as per-request options, so
    # a change takes effect on the next call with no server restart.
    llm_accelerator: Literal["auto", "gpu", "cpu"] = "auto"
    #: Layers to offload to the GPU. ``None`` leaves the choice to the
    #: runtime; ``0`` forces CPU-only. Set explicitly, it overrides
    #: ``llm_accelerator`` because it is the more specific instruction.
    llm_gpu_layers: int | None = Field(default=None, ge=0, le=999)
    #: Device index on a multi-GPU host. Ignored on Apple Silicon, which
    #: presents a single unified-memory device.
    llm_main_gpu: int = Field(default=0, ge=0, le=15)
    llm_cpu_threads: int | None = Field(default=None, ge=1, le=256)
    llm_num_ctx: int | None = Field(default=None, ge=512, le=1_048_576)
    llm_low_vram: bool = False
    llm_flash_attention: bool = False
    gemini_api_key: str = ""
    gemini_model: str = "gemini-1.5-flash"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-haiku-5-5"

    narrative_guardrail_enabled: bool = True
    narrative_min_words: int = Field(default=120, ge=20)
    narrative_max_words: int = Field(default=320, ge=50)

    # ── Model benchmarking ────────────────────────────────────────
    #
    # Read by ``evaluation/runners/model_benchmark.py``. The model list
    # is configuration rather than a constant so adding a model to the
    # sweep is an ``.env`` edit, not a code change.
    benchmark_models: str = "llama3.1:8b,mistral:7b,qwen2.5:7b,qwen2.5:14b,phi4:latest,gemma3:4b"
    benchmark_alerts_per_model: int = Field(default=3, ge=1, le=50)
    benchmark_portfolio_customers: int = Field(default=120, ge=20, le=5_000)
    benchmark_portfolio_suspicious: int = Field(default=18, ge=1, le=500)
    benchmark_timeout_seconds: int = Field(default=300, ge=10)
    benchmark_report_dir: str = "../evaluation/reports"

    # ──────────────────────────────────────────────────────────────
    # 10. Worker
    # ──────────────────────────────────────────────────────────────
    worker_max_jobs: int = Field(default=4, ge=1, le=64)
    worker_job_timeout_seconds: int = Field(default=300, ge=10)
    worker_keep_result_seconds: int = Field(default=3600, ge=0)

    # ──────────────────────────────────────────────────────────────
    # 11. Synthetic data
    # ──────────────────────────────────────────────────────────────
    synthetic_seed: int = 42
    synthetic_customers: int = Field(default=200, ge=1, le=100_000)
    synthetic_txns_per_customer: int = Field(default=20, ge=1, le=1_000)
    synthetic_suspicious_accounts: int = Field(default=25, ge=0, le=10_000)

    # ──────────────────────────────────────────────────────────────
    #  Validators
    # ──────────────────────────────────────────────────────────────

    @field_validator("llm_gpu_layers", "llm_cpu_threads", "llm_num_ctx", mode="before")
    @classmethod
    def _blank_means_runtime_default(cls, value: object) -> object:
        """Treat an empty variable as "let the runtime decide".

        ``LLM_GPU_LAYERS=`` in a ``.env`` file arrives here as ``""``.
        Rejecting that would mean emptying a tuning knob breaks startup —
        the opposite of what an operator expects when they clear a value
        to go back to the default.
        """
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @field_validator("high_risk_countries", "cors_allow_origins", "benchmark_models", mode="before")
    @classmethod
    def _strip_csv(cls, value: object) -> object:
        """Tolerate trailing commas and stray whitespace in list-ish vars."""
        return value.strip().strip(",") if isinstance(value, str) else value

    @field_validator("currency_code")
    @classmethod
    def _upper_currency(cls, value: str) -> str:
        return value.upper()

    @model_validator(mode="after")
    def _check_risk_bands_are_ordered(self) -> Settings:
        """MEDIUM < HIGH < CRITICAL, or risk levels become unreachable.

        Mis-ordered bands would silently stop CRITICAL alerts ever being
        raised, which is a detection gap rather than a crash — so it is
        checked at startup rather than discovered in production.
        """
        if not self.risk_band_medium < self.risk_band_high < self.risk_band_critical:
            raise ValueError(
                "Risk bands must increase: "
                f"RISK_BAND_MEDIUM ({self.risk_band_medium}) < "
                f"RISK_BAND_HIGH ({self.risk_band_high}) < "
                f"RISK_BAND_CRITICAL ({self.risk_band_critical})"
            )
        if self.risk_band_critical > self.risk_score_cap:
            raise ValueError(
                f"RISK_BAND_CRITICAL ({self.risk_band_critical}) exceeds "
                f"RISK_SCORE_CAP ({self.risk_score_cap}); CRITICAL would be unreachable"
            )
        return self

    @model_validator(mode="after")
    def _check_narrative_word_band(self) -> Settings:
        if self.narrative_min_words >= self.narrative_max_words:
            raise ValueError("NARRATIVE_MIN_WORDS must be below NARRATIVE_MAX_WORDS")
        return self

    @model_validator(mode="after")
    def _check_production_hardening(self) -> Settings:
        """Refuse to boot a production deployment with development defaults.

        A dev-default secret or an exposed /docs page in production is the
        kind of mistake that is cheap to prevent here and expensive later.
        """
        if self.app_env is not AppEnv.PRODUCTION:
            # Development convenience: generate an ephemeral key so a fresh
            # clone runs without setup. Tokens die with the process, which is
            # correct for development and unacceptable for production.
            if not self.jwt_secret_key:
                self.jwt_secret_key = secrets.token_urlsafe(48)
            return self

        problems: list[str] = []
        if len(self.jwt_secret_key) < 32:
            problems.append("JWT_SECRET_KEY must be at least 32 characters")
        if not self.postgres_password:
            problems.append("POSTGRES_PASSWORD must be set")
        if self.enable_api_docs:
            problems.append("ENABLE_API_DOCS must be false")
        if not self.cookie_secure:
            problems.append("COOKIE_SECURE must be true behind HTTPS")
        if self.db_echo_sql:
            problems.append("DB_ECHO_SQL must be false (it logs query parameters)")
        if "*" in self.cors_allow_origins:
            problems.append("CORS_ALLOW_ORIGINS must list exact origins, not '*'")
        if problems:
            raise ValueError(
                "APP_ENV=production but the configuration is not hardened:\n  - "
                + "\n  - ".join(problems)
            )
        return self

    # ──────────────────────────────────────────────────────────────
    #  Derived values — computed once, cached with the settings object
    # ──────────────────────────────────────────────────────────────

    @computed_field  # type: ignore[prop-decorator]
    @property
    def database_url(self) -> str:
        """Async SQLAlchemy DSN (asyncpg driver)."""
        return str(
            PostgresDsn.build(
                scheme="postgresql+asyncpg",
                username=self.postgres_user,
                password=self.postgres_password or None,
                host=self.postgres_host,
                port=self.postgres_port,
                path=self.postgres_db,
            )
        )

    @property
    def redis_url_cache(self) -> str:
        return self._redis_url(self.redis_db_cache)

    @property
    def redis_url_queue(self) -> str:
        return self._redis_url(self.redis_db_queue)

    def _redis_url(self, db_index: int) -> str:
        credentials = f":{self.redis_password}@" if self.redis_password else ""
        return f"redis://{credentials}{self.redis_host}:{self.redis_port}/{db_index}"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_allow_origins.split(",") if o.strip()]

    @property
    def llm_runtime_options(self) -> dict[str, object]:
        """Per-request runtime options for the local model server.

        Only keys the operator actually set are included. An absent key
        means "runtime default", which is not the same as sending a
        guessed value: passing ``num_gpu`` when nobody asked for it would
        override the server's own hardware detection, and that detection
        is better informed than this configuration is.
        """
        options: dict[str, object] = {}

        if self.llm_gpu_layers is not None:
            # Explicit layer count wins: "offload 20 layers" is a real
            # answer on a GPU too small for the whole model, where a bare
            # "gpu" or "cpu" is not.
            options["num_gpu"] = self.llm_gpu_layers
        elif self.llm_accelerator == "cpu":
            # Zero layers on the GPU is how llama.cpp is told "CPU only".
            options["num_gpu"] = 0
        elif self.llm_accelerator == "gpu":
            # Ask for every layer. The runtime still falls back to CPU for
            # any layer that will not fit, so this is a preference, not a
            # guarantee — which is why ``make llm-info`` reports what the
            # server actually did rather than what was requested here.
            options["num_gpu"] = 999
        # "auto" deliberately sends nothing at all.

        if self.llm_main_gpu:
            options["main_gpu"] = self.llm_main_gpu
        if self.llm_cpu_threads is not None:
            options["num_thread"] = self.llm_cpu_threads
        if self.llm_num_ctx is not None:
            options["num_ctx"] = self.llm_num_ctx
        if self.llm_low_vram:
            options["low_vram"] = True
        if self.llm_flash_attention:
            options["flash_attention"] = True

        return options

    @property
    def llm_accelerator_summary(self) -> str:
        """One line describing what was *requested*, for logs and reports.

        Deliberately phrased as a request. What actually happened is known
        only to the server, and ``make llm-info`` prints both side by side
        so the two can never be quietly confused for each other.
        """
        if self.llm_gpu_layers is not None:
            if self.llm_gpu_layers == 0:
                return "cpu (num_gpu=0, explicit)"
            return f"gpu ({self.llm_gpu_layers} layers requested)"
        return {
            "auto": "auto (runtime detects Metal / CUDA / CPU)",
            "gpu": "gpu (all layers requested)",
            "cpu": "cpu (no GPU offload)",
        }[self.llm_accelerator]

    @property
    def benchmark_model_list(self) -> list[str]:
        """Models to sweep, in declaration order.

        Order is preserved rather than sorted: a benchmark table reads
        best smallest-to-largest, and that is the operator's choice to
        make in ``.env``.
        """
        return [m.strip() for m in self.benchmark_models.split(",") if m.strip()]

    @property
    def high_risk_country_set(self) -> frozenset[str]:
        """Immutable set for O(1) rule lookups.

        ``frozenset`` rather than ``set`` so a rule cannot mutate shared
        configuration mid-screening and make the run irreproducible.
        """
        return frozenset(
            c.strip().upper() for c in self.high_risk_countries.split(",") if c.strip()
        )

    @property
    def structuring_floor(self) -> Decimal:
        """Lower bound of the "just under the reporting threshold" band.

        Structuring means deliberately keeping each deposit below the
        reporting threshold, so the band of interest is
        ``[threshold * (1 - band_pct), threshold)``.
        """
        band = Decimal(str(1 - self.structuring_band_pct))
        return (self.ctr_threshold * band).quantize(Decimal("0.01"))

    @property
    def ctr_threshold_minor(self) -> int:
        """CTR threshold in minor units (paisa) for the API contract."""
        return int(self.ctr_threshold * MINOR_UNITS_PER_MAJOR)

    @property
    def is_production(self) -> bool:
        return self.app_env is AppEnv.PRODUCTION

    def branding(self) -> dict[str, str]:
        """Public branding block served to the frontend at ``/meta``.

        The UI never hardcodes an institution name; it renders whatever the
        backend reports, so a rebrand is an env change on one service.
        """
        return {
            "app_name": self.app_name,
            "app_short_name": self.app_short_name,
            "app_tagline": self.app_tagline,
            "org_name": self.org_name,
            "org_short_name": self.org_short_name,
            "jurisdiction": self.jurisdiction,
            "regulator_name": self.regulator_name,
            "regulator_long_name": self.regulator_long_name,
            "currency_code": self.currency_code,
            "currency_symbol": self.currency_symbol,
            "display_timezone": self.display_timezone,
            "author_name": self.author_name,
            "author_github_url": self.author_github_url,
            "author_linkedin_url": self.author_linkedin_url,
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide singleton. Parsed and validated exactly once."""
    return Settings()
