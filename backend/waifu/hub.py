"""WebSocket client registry with JSON and binary audio broadcast."""
from __future__ import annotations

import asyncio
import json
import logging
import struct

from fastapi import WebSocket

log = logging.getLogger("waifu.hub")

AUDIO_MAGIC = b"AUD0"


class Hub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    @property
    def connected(self) -> bool:
        return bool(self.clients)

    async def add(self, ws: WebSocket) -> None:
        async with self._lock:
            self.clients.add(ws)

    async def remove(self, ws: WebSocket) -> None:
        async with self._lock:
            self.clients.discard(ws)

    async def send(self, obj: dict) -> None:
        if not self.clients:
            return
        text = json.dumps(obj, ensure_ascii=False)
        await self._broadcast(lambda ws: ws.send_text(text))

    async def send_audio(self, header: dict, pcm: bytes) -> None:
        if not self.clients:
            return
        h = json.dumps(header, ensure_ascii=False).encode("utf-8")
        payload = AUDIO_MAGIC + struct.pack("<I", len(h)) + h + pcm
        await self._broadcast(lambda ws: ws.send_bytes(payload))

    async def _broadcast(self, fn) -> None:
        dead = []
        for ws in list(self.clients):
            try:
                await fn(ws)
            except Exception as exc:
                log.debug("client send failed: %s", exc)
                dead.append(ws)
        for ws in dead:
            await self.remove(ws)
