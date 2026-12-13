"""A queue of model jobs, one spot at a time, with every model asked in parallel per job.

Jobs for spots where a ShiftDetected event just fired go to the front. A job whose analysis has
been replaced by a newer one is skipped when its turn comes.
"""

import asyncio
import itertools
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import httpx

from ..config import Settings
from ..schema import Assessment, FinalAssessment
from .client import ask_all, installed
from .ensemble import synthesize

log = logging.getLogger(__name__)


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

    @property
    def enabled(self) -> bool:
        return bool(self.settings.ollama_models)

    def submit(self, job: Job) -> None:
        if self.enabled:
            self.queue.put_nowait((0 if job.urgent else 1, next(self.order), job))

    async def probe(self) -> None:
        """Records which models Ollama has, so the page can show each as online or offline."""
        if not self.enabled:
            return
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
                self.settings.ollama_models,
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
