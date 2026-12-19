"""A queue of model jobs, one spot at a time, the models asked one after another.

Optional: the rules engine already decides everything the page shows. The models only get jobs
while Ollama answers and has at least one of them, so a computer or server without them never
waits on them. Jobs for spots where a ShiftDetected event just fired go to the front. A job
whose analysis has been replaced by a newer one is skipped when its turn comes.
"""

import asyncio
import itertools
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import httpx

from ..config import Settings
from ..schema import Assessment, FinalAssessment
from .client import ask_all, installed, is_installed
from .ensemble import synthesize

log = logging.getLogger(__name__)
PROBE_SECONDS = 60  # how often to look again whether Ollama is there


@dataclass
class Job:
    spot_id: int
    computed_at: int
    facts: dict
    rules: Assessment
    chance_range: tuple[int, int]
    urgent: bool = False


class ModelPipeline:
    def __init__(
        self,
        settings: Settings,
        on_result: Callable[[Job, FinalAssessment], Awaitable[None]],
        is_current: Callable[[Job], bool],
        client: httpx.AsyncClient | None = None,
    ):
        self.settings = settings
        self.on_result = on_result
        self.is_current = is_current
        self.client = client
        self.queue: asyncio.PriorityQueue = asyncio.PriorityQueue()
        self.order = itertools.count()
        self.status: dict = {"enabled": self.enabled, "last_round": None, "installed": None}
        self._probed_at = float("-inf")

    @property
    def enabled(self) -> bool:
        """Some models are configured. Whether they can answer is `ready`."""
        return bool(self.settings.ollama_models)

    @property
    def models(self) -> list:
        """The configured models Ollama has. Asking for one it lacks would only fail slowly."""
        have = self.status["installed"] or []
        return [m for m in self.settings.ollama_models if is_installed(m.name, have)]

    @property
    def ready(self) -> bool:
        return bool(self.models)

    def submit(self, job: Job) -> None:
        if self.ready:
            self.queue.put_nowait((0 if job.urgent else 1, next(self.order), job))

    async def probe(self, now: float | None = None) -> None:
        """Records which models Ollama has. At most once a minute; a refused connection to a
        computer without Ollama costs nothing."""
        if not self.enabled:
            return
        now = asyncio.get_running_loop().time() if now is None else now
        if now - self._probed_at < PROBE_SECONDS:
            return
        self._probed_at = now
        client = self.client or httpx.AsyncClient()
        try:
            self.status["installed"] = await installed(client, self.settings.ollama_url)
        finally:
            if self.client is None:
                await client.aclose()

    async def process(self, job: Job) -> FinalAssessment:
        client = self.client or httpx.AsyncClient(timeout=None)
        try:
            runs = await ask_all(
                client,
                self.settings.ollama_url,
                self.models,
                job.facts,
                self.settings.ollama_timeout_seconds,
            )
        finally:
            if self.client is None:
                await client.aclose()
        final = synthesize(runs, job.rules, job.chance_range, job.computed_at)
        self.status["last_round"] = {
            "spot_id": job.spot_id,
            "method": final.method,
            "models": [
                {"model": r.model, "ok": r.ok, "error": r.error, "seconds": r.seconds} for r in runs
            ],
        }
        return final

    async def run(self) -> None:
        while True:
            _, _, job = await self.queue.get()
            try:
                if self.is_current(job):
                    final = await self.process(job)
                    if self.is_current(job):
                        await self.on_result(job, final)
            except Exception:
                log.exception("model round failed for spot %s", job.spot_id)
            finally:
                self.queue.task_done()
