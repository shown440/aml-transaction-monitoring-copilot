"""Sweep every configured local model over the same alerts and compare.

Run with ``make bench-models``, or::

    cd backend && PYTHONPATH=. python3 ../evaluation/runners/model_benchmark.py

Why this is offline and not a test
----------------------------------
It makes real inference calls against a live model server, so it can take
tens of minutes and its results vary with the machine. That is the
opposite of what a test should be, which is why the standard keeps offline
quality evaluation in ``evaluation/`` and out of ``tests/``. Nothing in
``src/`` imports this file.

What is measured, and why each one
----------------------------------
Latency alone would not answer the question a compliance team actually
has, which is *can this model be trusted to draft a filing*. So:

``p50`` / ``p95`` latency
    Whether a model is usable interactively at all. A 14B model on CPU is
    a batch job, not a button an analyst presses.

``guardrail_pass_rate``
    How often the model stayed inside the evidence. A failure here means
    it invented a monetary figure, which is the single worst outcome this
    system has — so this column matters more than speed.

``json_first_try_rate``
    Whether it honoured the output contract without the fence-stripping
    repair path. A model that needs repair every time is fragile.

``typology_agreement``
    How often its typology label matched the deterministic one derived
    from the rule ids. Disagreement is not automatically wrong, but a low
    rate means the label cannot be trusted without the rule fallback.

``bengali_rate``
    Whether the Bengali summary is actually Bengali. Several small models
    silently answer in English, or transliterate.

``word_band_rate``
    Whether the STR draft respected the configured length band. A filing
    that is 40 words or 900 is unusable either way.

Every figure is measured on the machine that runs this. None is carried
over from a previous run, and the report records the host so two reports
are never silently compared across different hardware.
"""

from __future__ import annotations

import asyncio
import json
import platform
import statistics
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

# The runner lives outside the package, so make `src` importable the same
# way the application does.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

import httpx
from rich.console import Console
from rich.table import Table

from src.alerts.narrative import NarrativeService
from src.common.clock import utc_now
from src.config import Settings, get_settings
from src.constants import RiskLevel
from src.llm import build_http_client, build_provider
from src.screening.generator import SyntheticDataGenerator
from src.screening.rules import RuleEngine
from src.screening.schemas import AlertOut
from src.screening.typology import from_rule_hits

console = Console()

#: Bengali occupies U+0980–U+09FF. A summary with none of it is not
#: Bengali, whatever the model claimed.
_BENGALI_RANGE = range(0x0980, 0x0A00)


def _is_latin(text: str, threshold: float = 0.60) -> bool:
    """At least ``threshold`` of letters in the Latin block.

    The mirror of ``_is_bengali``, and not redundant with it. Asked for an
    English summary, a multilingual model can answer in Bengali, or — seen
    repeatedly with the Qwen family — in Chinese. Checking only that the
    Bengali field is Bengali would score such a draft as a pass, because
    nothing was ever asserted about the English field.

    The threshold is higher than the Bengali one because English prose
    here is almost entirely Latin, whereas a correct Bengali summary still
    carries Latin account numbers, rule ids and digits.
    """
    meaningful = [c for c in text if c.isalpha()]
    if not meaningful:
        return False
    latin = sum(1 for c in meaningful if ord(c) < 0x0250)
    return latin / len(meaningful) >= threshold


def _is_bengali(text: str, threshold: float = 0.15) -> bool:
    """At least ``threshold`` of non-space characters in the Bengali block.

    A proportion, not a presence check: a model that emits one Bengali
    word in an English paragraph has not produced a Bengali summary.
    """
    meaningful = [c for c in text if not c.isspace() and not c.isdigit()]
    if not meaningful:
        return False
    bengali = sum(1 for c in meaningful if ord(c) in _BENGALI_RANGE)
    return bengali / len(meaningful) >= threshold


@dataclass
class ModelResult:
    """One model's scores over the shared alert sample."""

    model: str
    status: str = "ok"
    note: str = ""
    samples: int = 0
    latencies: list[float] = field(default_factory=list)
    guardrail_passes: int = 0
    json_first_try: int = 0
    typology_agreements: int = 0
    bengali_ok: int = 0
    english_ok: int = 0
    both_languages_ok: int = 0
    word_band_ok: int = 0
    fallbacks: int = 0
    word_counts: list[int] = field(default_factory=list)

    def _rate(self, count: int) -> float | None:
        return round(count / self.samples, 3) if self.samples else None

    def summary(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "status": self.status,
            "note": self.note,
            "samples": self.samples,
            "p50_seconds": round(statistics.median(self.latencies), 1) if self.latencies else None,
            "p95_seconds": (
                round(
                    statistics.quantiles(self.latencies, n=20)[-1]
                    if len(self.latencies) >= 2
                    else self.latencies[0],
                    1,
                )
                if self.latencies
                else None
            ),
            "mean_seconds": round(statistics.mean(self.latencies), 1) if self.latencies else None,
            "guardrail_pass_rate": self._rate(self.guardrail_passes),
            "json_first_try_rate": self._rate(self.json_first_try),
            "typology_agreement": self._rate(self.typology_agreements),
            "bengali_rate": self._rate(self.bengali_ok),
            "english_rate": self._rate(self.english_ok),
            # The one that actually matters: a single draft has to serve
            # both audiences. A model can score well on each language
            # separately and still rarely get both right in the same draft.
            "both_languages_rate": self._rate(self.both_languages_ok),
            "word_band_rate": self._rate(self.word_band_ok),
            "fallback_count": self.fallbacks,
            "median_words": int(statistics.median(self.word_counts)) if self.word_counts else None,
        }


def build_alert_sample(settings: Settings) -> list[AlertOut]:
    """Alerts every model is scored on — the same ones, in the same order.

    Drawn from the generated portfolio and filtered to the alerts the
    pipeline would actually narrate (HIGH and above), because benchmarking
    a model on cases it would never see tells you nothing. Sorted by id so
    the sample is identical between runs.
    """
    portfolio = SyntheticDataGenerator(settings).build(
        customers=settings.benchmark_portfolio_customers,
        suspicious_accounts=settings.benchmark_portfolio_suspicious,
    )
    alerts = RuleEngine(settings).screen_portfolio(
        portfolio.transactions,
        income_by_customer=portfolio.income_by_customer,
        as_of=portfolio.as_of,
    )
    floor = RiskLevel(settings.narrate_min_risk_level)
    serious = sorted(
        (a for a in alerts if a.risk_level.at_least(floor)),
        key=lambda a: a.alert_id,
    )
    return serious[: settings.benchmark_alerts_per_model]


async def installed_models(settings: Settings) -> set[str]:
    """What the model server actually has, so a miss is reported not raised."""
    base = str(settings.ollama_host).rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(f"{base}/api/tags")
            response.raise_for_status()
            return {m.get("name", "") for m in response.json().get("models", [])}
    except (httpx.HTTPError, ValueError):
        return set()


async def observed_placement(settings: Settings) -> str:
    """Ask the server where the resident model actually ended up.

    A benchmark that recorded only the *configured* accelerator would be
    able to publish "GPU" for a run that silently fell back to CPU — and
    latency figures are meaningless without knowing which one produced
    them. So the report stores what the server says, not what .env asked
    for. ``size_vram`` is the share of the resident footprint held on the
    GPU; its ratio to ``size`` is the real answer.
    """
    base = str(settings.ollama_host).rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(f"{base}/api/ps")
            response.raise_for_status()
            models = response.json().get("models", [])
    except (httpx.HTTPError, ValueError):
        return "unknown (server did not report)"
    if not models:
        return "unknown (no resident model)"
    total = sum(m.get("size") or 0 for m in models)
    on_gpu = sum(m.get("size_vram") or 0 for m in models)
    if not total:
        return "unknown (zero footprint reported)"
    if on_gpu == 0:
        return "100% CPU"
    if on_gpu >= total:
        return "100% GPU"
    return f"{round(on_gpu / total * 100)}% GPU / {round((total - on_gpu) / total * 100)}% CPU"


async def benchmark_model(
    model: str, alerts: list[AlertOut], settings: Settings
) -> ModelResult:
    """Draft a narrative for each alert with one model and score the output."""
    result = ModelResult(model=model)

    # Only OLLAMA_MODEL changes between sweeps. Everything else — the
    # prompt, the guardrail, the alerts, the temperature — is held
    # constant, so a difference in the table is a difference in the model.
    scoped = settings.model_copy(
        update={"ollama_model": model, "llm_timeout_seconds": settings.benchmark_timeout_seconds}
    )

    client = build_http_client(scoped)
    try:
        provider = build_provider(scoped, client)
        # cache=None: a cache hit would measure Redis, not the model.
        service = NarrativeService(settings=scoped, provider=provider, cache=None)

        for index, alert in enumerate(alerts, start=1):
            console.print(f"    [dim]alert {index}/{len(alerts)} · {alert.alert_id}[/dim]")
            started = time.perf_counter()
            narrative = await service.generate(alert, use_cache=False)
            elapsed = time.perf_counter() - started

            result.samples += 1
            result.latencies.append(elapsed)

            if narrative.status.value == "fallback":
                # The model failed outright. Counted, but its latency says
                # nothing about generation quality.
                result.fallbacks += 1
                continue

            if narrative.status.value == "generated":
                result.guardrail_passes += 1
                result.json_first_try += 1
            # A guardrail rejection still produced parseable JSON; it was
            # the figures that were wrong.
            elif narrative.status.value == "guardrail_rejected":
                result.json_first_try += 1

            if narrative.typology is from_rule_hits(alert.rule_hits):
                result.typology_agreements += 1
            bengali_ok = _is_bengali(narrative.summary_bn)
            english_ok = _is_latin(narrative.summary_en)
            if bengali_ok:
                result.bengali_ok += 1
            if english_ok:
                result.english_ok += 1
            if bengali_ok and english_ok:
                result.both_languages_ok += 1

            words = len(narrative.str_draft_en.split())
            result.word_counts.append(words)
            if scoped.narrative_min_words <= words <= scoped.narrative_max_words:
                result.word_band_ok += 1

    except Exception as exc:
        result.status = "error"
        result.note = f"{type(exc).__name__}: {exc}"[:200]
    finally:
        await client.aclose()

    return result


async def run() -> int:
    settings = get_settings()

    console.rule(f"[bold cyan]{settings.app_short_name} — narrative model benchmark")
    console.print(
        f"[dim]{platform.python_implementation()} {platform.python_version()} on "
        f"{platform.system()} {platform.machine()} · provider={settings.llm_provider} "
        f"· host={settings.ollama_host}\n"
        f"accelerator requested: {settings.llm_accelerator_summary} "
        f"· verify what is actually used with: make llm-info[/dim]"
    )

    if settings.llm_provider != "ollama":
        console.print(
            "[yellow]This sweep varies OLLAMA_MODEL, so it needs LLM_PROVIDER=ollama. "
            f"Current provider is {settings.llm_provider}.[/yellow]"
        )
        return 1

    requested = settings.benchmark_model_list
    available = await installed_models(settings)
    if not available:
        console.print(
            f"[red]No model server reachable at {settings.ollama_host}.[/red] "
            "Start it with `ollama serve`, or `make up-llm` for the containerised one."
        )
        return 1

    alerts = build_alert_sample(settings)
    if not alerts:
        console.print("[red]The generated portfolio produced no narratable alerts.[/red]")
        return 1

    console.print(
        f"\n[bold]{len(requested)}[/bold] model(s) x [bold]{len(alerts)}[/bold] alert(s) "
        f"= {len(requested) * len(alerts)} inferences\n"
        f"[dim]alerts: {', '.join(a.alert_id for a in alerts)}[/dim]\n"
    )

    results: list[ModelResult] = []
    for position, model in enumerate(requested, start=1):
        console.print(f"[bold]{position}/{len(requested)}[/bold] {model}")
        if model not in available:
            console.print(f"    [yellow]not installed — skipped (ollama pull {model})[/yellow]")
            results.append(
                ModelResult(model=model, status="skipped", note="not installed")
            )
            continue
        started = time.perf_counter()
        results.append(await benchmark_model(model, alerts, settings))
        console.print(f"    [dim]done in {time.perf_counter() - started:.0f}s[/dim]")

    # Read placement before rendering, while a model is still resident.
    # It is measured here, in the async caller, and passed down: the
    # renderer is presentation and must not perform I/O.
    placement = await observed_placement(settings)
    _render(results, settings, alerts, placement)
    return 0 if any(r.status == "ok" and r.samples for r in results) else 1


def _render(
    results: list[ModelResult],
    settings: Settings,
    alerts: list[AlertOut],
    placement: str,
) -> None:
    table = Table(title="Narrative layer — per-model results")
    for column in (
        "Model",
        "p50 s",
        "p95 s",
        "Guardrail",
        "JSON 1st",
        "Typology",
        "Bengali",
        "English",
        "Both",
        "Words",
        "Fallback",
    ):
        table.add_column(column, justify="left" if column == "Model" else "right")

    def pct(value: float | None) -> str:
        return "—" if value is None else f"{value * 100:.0f}%"

    for result in results:
        s = result.summary()
        if result.status != "ok":
            table.add_row(result.model, f"[yellow]{result.status}[/yellow]", *["—"] * 9)
            continue
        table.add_row(
            result.model,
            str(s["p50_seconds"]),
            str(s["p95_seconds"]),
            pct(s["guardrail_pass_rate"]),
            pct(s["json_first_try_rate"]),
            pct(s["typology_agreement"]),
            pct(s["bengali_rate"]),
            pct(s["english_rate"]),
            pct(s["both_languages_rate"]),
            str(s["median_words"] or "—"),
            str(s["fallback_count"]),
        )
    console.print(table)

    console.print(
        "\n[dim]Guardrail = share of drafts whose every monetary figure was present in "
        "the rule evidence. Typology = agreement with the deterministic label. "
        "Fallback = the model failed and a template was filed instead — the alert "
        "and its evidence are unaffected either way.[/dim]"
    )

    report_dir = (
        Path(__file__).resolve().parents[2] / "backend" / settings.benchmark_report_dir
    ).resolve()
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"model-benchmark-{utc_now():%Y%m%dT%H%M%SZ}.json"
    report_path.write_text(
        json.dumps(
            {
                "generated_at": utc_now().isoformat(),
                "host": {
                    "python": platform.python_version(),
                    "system": platform.system(),
                    "machine": platform.machine(),
                    "processor": platform.processor(),
                    # Requested vs observed are stored separately and on
                    # purpose. They disagree whenever the host cannot
                    # honour the request, and in that case the latency
                    # figures above belong to the observed one.
                    "accelerator_requested": settings.llm_accelerator_summary,
                    "accelerator_observed": placement,
                },
                "configuration": {
                    "llm_runtime_options": settings.llm_runtime_options,
                    "alerts_per_model": settings.benchmark_alerts_per_model,
                    "portfolio_customers": settings.benchmark_portfolio_customers,
                    "portfolio_suspicious": settings.benchmark_portfolio_suspicious,
                    "temperature": settings.llm_temperature,
                    "guardrail_enabled": settings.narrative_guardrail_enabled,
                    "narrate_from_level": settings.narrate_min_risk_level.value,
                    "word_band": [settings.narrative_min_words, settings.narrative_max_words],
                },
                "alert_sample": [a.alert_id for a in alerts],
                "results": [r.summary() for r in results],
                "raw": [asdict(r) for r in results],
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    console.print(f"\n[dim]report → {report_path}[/dim]")
    console.print(
        "[yellow]Paste your own numbers into ENGINEERING-GUIDE.md. Never quote a figure "
        "measured on someone else's hardware.[/yellow]"
    )


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
