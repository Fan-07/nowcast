"""Pushes alerts and "something changed" notices to every open page (Server-Sent Events)."""

import asyncio
import json


class Hub:
    def __init__(self, max_queue: int = 100):
        self.subscribers: set[asyncio.Queue] = set()
        self.max_queue = max_queue

    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(self.max_queue)
        self.subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self.subscribers.discard(queue)

    def publish(self, event: str, data: dict) -> None:
        """Call from the event loop thread only."""
        message = f"event: {event}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"
        for queue in list(self.subscribers):
            if queue.full():  # a stalled page; drop its oldest message rather than block
                queue.get_nowait()
            queue.put_nowait(message)
