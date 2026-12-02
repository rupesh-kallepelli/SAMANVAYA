"""In-process WebSocket hub. Events are pushed only to the users entitled to see them."""
import asyncio
import json
import logging

from fastapi import WebSocket

log = logging.getLogger(__name__)


class RealtimeHub:
    def __init__(self):
        self.connections: dict[int, set[WebSocket]] = {}
        self.listeners: dict[int, set[asyncio.Queue]] = {}  # in-process subscribers (e.g. live voice sessions)
        self.loop: asyncio.AbstractEventLoop | None = None

    def subscribe(self, user_id: int) -> asyncio.Queue:
        self.loop = asyncio.get_running_loop()
        q: asyncio.Queue = asyncio.Queue()
        self.listeners.setdefault(user_id, set()).add(q)
        return q

    def unsubscribe(self, user_id: int, q: asyncio.Queue) -> None:
        self.listeners.get(user_id, set()).discard(q)

    async def connect(self, user_id: int, ws: WebSocket) -> None:
        await ws.accept()
        self.loop = asyncio.get_running_loop()
        self.connections.setdefault(user_id, set()).add(ws)

    def disconnect(self, user_id: int, ws: WebSocket) -> None:
        self.connections.get(user_id, set()).discard(ws)

    async def _send(self, user_ids: set[int], message: str) -> None:
        for uid in user_ids:
            for q in list(self.listeners.get(uid, ())):
                q.put_nowait(message)
            for ws in list(self.connections.get(uid, ())):
                try:
                    await ws.send_text(message)
                except Exception:
                    self.disconnect(uid, ws)

    def publish(self, user_ids, event: str, data: dict | None = None) -> None:
        """Thread-safe fire-and-forget publish (route handlers run in a worker thread)."""
        ids = {u for u in user_ids if u in self.connections or self.listeners.get(u)}
        if not ids or not self.loop:
            return
        msg = json.dumps({"event": event, "data": data or {}})
        try:
            asyncio.run_coroutine_threadsafe(self._send(ids, msg), self.loop)
        except RuntimeError:
            log.debug("realtime loop not running")

    @property
    def online_user_ids(self) -> set[int]:
        return {u for u, s in self.connections.items() if s}


hub = RealtimeHub()
