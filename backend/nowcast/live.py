"""Tells every open page that something changed (Server-Sent Events). The page then reads /api/state."""

import asyncio
import json
import threading


class LiveUpdates:
    def __init__(self, max_queue: int = 20):
        self.subscribers: set[asyncio.Queue] = set()
        self.max_queue = max_queue
        self._loop: asyncio.AbstractEventLoop | None = None
        self._loop_thread: int | None = None

    @property
    def watched(self) -> bool:
        """True while at least one page is open."""
        return bool(self.subscribers)

    def subscribe(self) -> asyncio.Queue:
        self._loop, self._loop_thread = asyncio.get_running_loop(), threading.get_ident()
        queue: asyncio.Queue = asyncio.Queue(self.max_queue)
        self.subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self.subscribers.discard(queue)

    def publish(self, data: dict | None = None) -> None:
        """Safe from any thread. Plain routes run in worker threads, and an asyncio queue only
        wakes its reader when fed from the event loop's own thread, so hand it over there."""
        message = f"data: {json.dumps(data or {}, separators=(',', ':'))}\n\n"
        loop = self._loop
        if loop and threading.get_ident() != self._loop_thread and not loop.is_closed():
            loop.call_soon_threadsafe(self._deliver, message)
        else:
            self._deliver(message)

    def _deliver(self, message: str) -> None:
        for queue in list(self.subscribers):
            if queue.full():  # a stalled page; drop its oldest message rather than block
                queue.get_nowait()
            queue.put_nowait(message)
