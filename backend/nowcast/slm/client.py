"""Asks the configured Ollama models, one after another, for a strict JSON assessment."""

import asyncio
import json
import re
import time

import httpx

from ..config import OllamaModel
from ..schema import Assessment, ModelRun

SCHEMA = {
    "type": "object",
    "properties": {
        "risk_level": {"type": "string", "enum": ["clear", "watch", "warning", "severe"]},
        "shift_eta_minutes": {"type": ["integer", "null"], "minimum": 0},
        "rain_probability_adjusted": {"type": "integer", "minimum": 0, "maximum": 100},
        "source_discrepancy_note": {"type": "string"},
        "actionable_summary": {"type": "string"},
    },
    "required": [
        "risk_level",
        "shift_eta_minutes",
        "rain_probability_adjusted",
        "source_discrepancy_note",
        "actionable_summary",
    ],
}

SYSTEM = """You are a weather nowcasting assistant for one spot over the next few hours.
You receive facts that a deterministic engine has already computed: each source's hourly values,
the largest 1 h and 2 h changes, any ShiftDetected events, a 0-100 consensus score with the
conflicts between sources, and the engine's own risk level. Do not recalculate any number; reason
over the ones given. Reply with JSON only, matching the schema:
- risk_level: clear, watch, warning or severe. When sources disagree about rain or storms, lean
  towards the more cautious level.
- shift_eta_minutes: minutes until the weather changes noticeably, or null if it stays clear.
- rain_probability_adjusted: 0-100, your judgement of the chance of rain in the window, weighing
  every source and how much they agree.
- source_discrepancy_note: one sentence on why the sources agree or disagree.
- actionable_summary: one or two short plain-English sentences telling a person what to do."""

KEEP_ALIVE = "1m"
THINK = re.compile(r"<think>.*?</think>", re.DOTALL)
FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


def parse_answer(text: str) -> Assessment:
    """Validates a model's reply. Raises ValueError for anything that does not fit the schema."""
    text = FENCE.sub("", THINK.sub("", text).strip())
    data = json.loads(text)
    if not isinstance(data, dict):
        raise TypeError("reply is not a JSON object")
    answer = Assessment.model_validate(data, strict=False)
    if answer.risk_level == "clear":
        answer = answer.model_copy(update={"shift_eta_minutes": None})
    return answer


async def ask_one(
    client: httpx.AsyncClient, url: str, model: OllamaModel, facts: dict, timeout: float
) -> ModelRun:
    start = time.monotonic()
    body = {
        "model": model.name,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": json.dumps(facts, separators=(",", ":"))},
        ],
        "format": SCHEMA,
        "stream": False,
        "think": False,
        # Free the memory soon after a round; the next round is a poll interval away.
        "keep_alive": KEEP_ALIVE,
        "options": {"temperature": 0},
    }

    def run(ok: bool, error: str | None = None, answer: Assessment | None = None) -> ModelRun:
        return ModelRun(
            model=model.name,
            weight=model.weight,
            ok=ok,
            error=error,
            answer=answer,
            seconds=round(time.monotonic() - start, 2),
        )

    try:
        r = await asyncio.wait_for(client.post(f"{url}/api/chat", json=body), timeout)
        r.raise_for_status()
        return run(True, answer=parse_answer(r.json()["message"]["content"]))
    except TimeoutError:
        return run(False, f"timed out after {timeout:g} s")
    except httpx.ConnectError:
        return run(False, "Ollama is not running")
    except httpx.HTTPStatusError as e:
        detail = e.response.text[:120].strip()
        return run(False, f"HTTP {e.response.status_code}" + (f": {detail}" if detail else ""))
    except (ValueError, KeyError, TypeError) as e:
        return run(False, f"invalid answer: {str(e).splitlines()[0][:120]}")
    except httpx.HTTPError as e:
        return run(False, type(e).__name__)


async def installed(client: httpx.AsyncClient, url: str) -> list[str] | None:
    """Names of the models Ollama has pulled, or None when Ollama cannot be reached."""
    try:
        r = await client.get(f"{url}/api/tags", timeout=3)
        r.raise_for_status()
        return [m["name"] for m in r.json().get("models", [])]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return None


def is_installed(name: str, available: list[str]) -> bool:
    """Ollama lists untagged pulls as name:latest."""
    return name in available or f"{name}:latest" in available


async def ask_all(
    client: httpx.AsyncClient, url: str, models: list[OllamaModel], facts: dict, timeout: float
) -> list[ModelRun]:
    """In turn, not at once: a laptop GPU holds one small model, and loading several side by
    side only swaps them in and out of memory and times them all out."""
    return [await ask_one(client, url, m, facts, timeout) for m in models]
