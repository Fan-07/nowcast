"""Tells every open page that something changed (Server-Sent Events). The page then reads /api/state."""

import asyncio
import json


class LiveUpdates:
    def __init__(self, max_queue: int = 20):
        self.subscribers: set[asyncio.Queue] = set()
        self.max_queue = max_queue

    @property
    def watched(self) -> bool:
        """True while at least one page is open."""
        return bool(self.subscribers)

    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(self.max_queue)
        self.subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self.subscribers.discard(queue)

    def publish(self, data: dict | None = None) -> None:
        """Call from the event loop thread only. Unnamed, so a page's `onmessage` receives it."""
        message = f"data: {json.dumps(data or {}, separators=(',', ':'))}\n\n"
        for queue in list(self.subscribers):
            if queue.full():  # a stalled page; drop its oldest message rather than block
                queue.get_nowait()
            queue.put_nowait(message)
