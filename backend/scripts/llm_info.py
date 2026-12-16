"""Report what the model server was *asked* for and what it actually did.

Run with ``make llm-info`` or ``python -m scripts.llm_info``.

Why this exists as a separate command: the accelerator settings in
``.env`` are a *request*. Whether a GPU is used, and which one, is decided
by the host hardware and the model server's build — a CUDA-less machine
ignores ``LLM_ACCELERATOR=gpu``, and a container on macOS cannot reach
Metal at all no matter what is configured. Printing only the configured
values would therefore be able to state something false with complete
confidence, which is the worst property a diagnostic can have.

So this prints two columns. The left is configuration. The right is the
server's own report of the running model, read back from ``/api/ps``
after a real one-token generation. When they disagree, the right column
is the truth and the left one is a wish.

Exits non-zero when the server is unreachable, so it is usable as a
pre-flight check before a benchmark sweep.
"""

from __future__ import annotations

import asyncio
import platform
import sys
from typing import Any

import httpx
from rich.console import Console
from rich.table import Table

from src.config import Settings, get_settings

console = Console()

#: One token is enough to force the model to be loaded and placed. Asking
#: for more would only make the check slower without telling us anything
#: extra, since placement is decided at load time, not per token.
_WARMUP_TOKENS = 1


async def _warm_up(client: httpx.AsyncClient, settings: Settings) -> str | None:
    """Load the model with the configured options. Returns an error string.

    The warm-up has to send the *same* options the application sends,
    otherwise it would measure a differently-placed model than the one
    that will actually draft narratives.
    """
    options: dict[str, Any] = dict(settings.llm_runtime_options)
    options["num_predict"] = _WARMUP_TOKENS
    try:
        response = await client.post(
            f"{str(settings.ollama_host).rstrip('/')}/api/chat",
            json={
                "model": settings.ollama_model,
                "messages": [{"role": "user", "content": "ok"}],
                "stream": False,
                "options": options,
            },
            timeout=settings.llm_timeout_seconds,
        )
    except httpx.HTTPError as exc:
        return f"{type(exc).__name__}: {exc}"
    if response.status_code != httpx.codes.OK:
        return f"HTTP {response.status_code}: {response.text[:200]}"
    return None


async def _running_models(client: httpx.AsyncClient, settings: Settings) -> list[dict[str, Any]]:
    """Ask the server which models are resident and where they are placed."""
    response = await client.get(f"{str(settings.ollama_host).rstrip('/')}/api/ps", timeout=30)
    response.raise_for_status()
    models = response.json().get("models", [])
    return models if isinstance(models, list) else []


def _placement(model: dict[str, Any]) -> str:
    """Derive the GPU/CPU split the way the server's own CLI does.

    ``size`` is the total resident footprint and ``size_vram`` the part on
    the GPU. Their ratio is the real answer to "is this on the GPU?" — it
    is computed rather than reported, so the arithmetic is reproduced here
    instead of being parsed out of human-readable CLI output.
    """
    total = model.get("size") or 0
    on_gpu = model.get("size_vram") or 0
    if not total:
        return "unknown"
    if on_gpu == 0:
        return "100% CPU"
    if on_gpu >= total:
        return "100% GPU"
    return f"{round(on_gpu / total * 100)}% GPU / {round((total - on_gpu) / total * 100)}% CPU"


async def main() -> int:
    settings = get_settings()

    host = Table.grid(padding=(0, 2))
    host.add_column(style="bold")
    host.add_column()
    host.add_row(
        "Host", f"{platform.system()} {platform.machine()} ({platform.processor() or 'n/a'})"
    )
    host.add_row("Server", str(settings.ollama_host))
    host.add_row("Model", settings.ollama_model)
    console.print(host)
    console.print()

    requested = Table(title="Requested (from .env)", title_justify="left")
    requested.add_column("Setting")
    requested.add_column("Value")
    requested.add_row("LLM_ACCELERATOR", settings.llm_accelerator)
    requested.add_row("LLM_GPU_LAYERS", str(settings.llm_gpu_layers or "(runtime decides)"))
    requested.add_row("LLM_MAIN_GPU", str(settings.llm_main_gpu))
    requested.add_row("LLM_CPU_THREADS", str(settings.llm_cpu_threads or "(runtime decides)"))
    requested.add_row("LLM_NUM_CTX", str(settings.llm_num_ctx or "(model default)"))
    requested.add_row("LLM_LOW_VRAM", str(settings.llm_low_vram))
    requested.add_row("LLM_FLASH_ATTENTION", str(settings.llm_flash_attention))
    requested.add_row("", "")
    requested.add_row("[bold]Effective request[/bold]", settings.llm_accelerator_summary)
    requested.add_row("[bold]Options sent[/bold]", str(settings.llm_runtime_options or "{} (none)"))
    console.print(requested)
    console.print()

    async with httpx.AsyncClient() as client:
        console.print("[dim]Loading the model with these options…[/dim]")
        error = await _warm_up(client, settings)
        if error is not None:
            console.print(f"[red]Model server unreachable or refused the request:[/red] {error}")
            console.print(
                "[yellow]Start it with[/yellow] ollama serve  "
                "[yellow]and pull the model with[/yellow] "
                f"ollama pull {settings.ollama_model}"
            )
            return 1

        models = await _running_models(client, settings)

    if not models:
        console.print("[yellow]The server reports no resident model — nothing to measure.[/yellow]")
        return 1

    actual = Table(title="Actual (reported by the server)", title_justify="left")
    actual.add_column("Model")
    actual.add_column("Resident")
    actual.add_column("On GPU")
    actual.add_column("Placement", style="bold")
    actual.add_column("Context")
    for model in models:
        total = model.get("size") or 0
        on_gpu = model.get("size_vram") or 0
        actual.add_row(
            str(model.get("name", "?")),
            f"{total / 1e9:.1f} GB",
            f"{on_gpu / 1e9:.1f} GB",
            _placement(model),
            str(model.get("context_length", "?")),
        )
    console.print(actual)
    console.print()
    console.print(
        "[dim]The right-hand table is the truth. Metal vs CUDA is a property of the\n"
        "host and the server build, not of this configuration — on a CUDA-less\n"
        "machine LLM_ACCELERATOR=gpu is silently ignored, and a container on macOS\n"
        "cannot reach Metal at all.[/dim]"
    )
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
