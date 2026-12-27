import asyncio
from typing import Any

from fastapi import WebSocket

DEFAULT_STATE: dict[str, Any] = {
    "mode": "slide",
    "eyebrow": "Culto",
    "title": "Bem-vindos",
    "subtitle": "Plataforma Multimídia para Igreja",
    "body": "",
    "footer": "",
    "current_line": "",
    "next_line": "",
    "reference": "",
    "attribution": "",
    "background": "estrelas",
    "veil": 45,
    "logo_url": "",
    "align": "center",
    "font_scale": 1,
    "blackout": False,
    "bg_speed": 0.8,
    "bg_intensity": 1,
}


class ProjectionHub:
    """Estado ao vivo + broadcast. A persistência fica na camada de API."""

    def __init__(self) -> None:
        self.state: dict[str, Any] = dict(DEFAULT_STATE)
        self._connections: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    def restore(self, saved: dict[str, Any] | None) -> None:
        if isinstance(saved, dict):
            self.state = {**DEFAULT_STATE, **saved}

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections.add(websocket)
        await websocket.send_json({"type": "projection.state", "state": self.state})

    def disconnect(self, websocket: WebSocket) -> None:
        self._connections.discard(websocket)

    async def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        async with self._lock:
            self.state = {**self.state, **patch}
            state = dict(self.state)
        await self._broadcast(state)
        return state

    async def _broadcast(self, state: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for websocket in list(self._connections):
            try:
                await websocket.send_json({"type": "projection.state", "state": state})
            except Exception:
                dead.append(websocket)
        for websocket in dead:
            self.disconnect(websocket)


hub = ProjectionHub()
