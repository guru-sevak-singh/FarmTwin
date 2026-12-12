"""Live feed (spec live-feed, design D10).

An in-process hub of authenticated WebSocket clients. Messages are published only
after the upload transaction has committed. Flag changes made by the admin tool
arrive through PostgreSQL LISTEN/NOTIFY and are forwarded the same way.
"""

import asyncio
import contextlib
import json
import logging
import threading
from collections.abc import Callable
from typing import Any

import psycopg
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from farmtwin.services.ingest import UploadResult
from farmtwin.services.quality import NOTIFY_CHANNEL, FlagChange

log = logging.getLogger(__name__)

CLOSE_UNAUTHORIZED = 4401


class LiveHub:
    def __init__(
        self,
        check_token: Callable[[str], bool],
        auth_timeout_s: float = 5.0,
        ping_interval_s: float = 30.0,
    ) -> None:
        self.check_token = check_token
        self.auth_timeout_s = auth_timeout_s
        self.ping_interval_s = ping_interval_s
        self.loop: asyncio.AbstractEventLoop | None = None
        self._clients: set[WebSocket] = set()

    # -- publishing (any thread) ---------------------------------------------------

    def publish_upload_from_thread(self, result: UploadResult) -> None:
        """Called by the synchronous upload handler after commit."""
        if result.new_points:
            self._schedule({"type": "points", "points": result.new_points})
        if result.flag_changes:
            self.publish_flag_changes_from_thread(result.flag_changes)

    def publish_flag_changes_from_thread(self, changes: list[FlagChange]) -> None:
        self._schedule(
            {
                "type": "flags_changed",
                "points": [{"id": str(c.id), "flags": list(c.flags)} for c in changes],
            }
        )

    def _schedule(self, message: dict[str, Any]) -> None:
        if self.loop is None or self.loop.is_closed() or not self._clients:
            return
        asyncio.run_coroutine_threadsafe(self.broadcast(message), self.loop)

    async def broadcast(self, message: dict[str, Any]) -> None:
        text = json.dumps(message)
        for ws in list(self._clients):
            try:
                await asyncio.wait_for(ws.send_text(text), timeout=10)
            except Exception:  # slow or gone: drop it; it will reconnect and catch up
                self._clients.discard(ws)
                with contextlib.suppress(Exception):
                    await ws.close()

    # -- connections ---------------------------------------------------------------

    async def serve(self, ws: WebSocket) -> None:
        await ws.accept()
        try:
            msg = await asyncio.wait_for(ws.receive_json(), timeout=self.auth_timeout_s)
            ok = (
                isinstance(msg, dict)
                and msg.get("type") == "auth"
                and isinstance(msg.get("token"), str)
                and self.check_token(msg["token"])
            )
        except TimeoutError, ValueError, WebSocketDisconnect:
            ok = False
        if not ok:
            with contextlib.suppress(Exception):
                await ws.close(code=CLOSE_UNAUTHORIZED)
            return

        self._clients.add(ws)
        await ws.send_json({"type": "ready"})
        pinger = asyncio.create_task(self._ping(ws))
        try:
            while True:  # clients may send anything (e.g. pong); we only watch for close
                await ws.receive_text()
        except WebSocketDisconnect, RuntimeError:
            pass
        finally:
            pinger.cancel()
            self._clients.discard(ws)

    async def _ping(self, ws: WebSocket) -> None:
        while True:
            await asyncio.sleep(self.ping_interval_s)
            try:
                await ws.send_json({"type": "ping"})
            except Exception:
                self._clients.discard(ws)
                return

    @property
    def client_count(self) -> int:
        return len(self._clients)


class NotifyListener:
    """Background thread: LISTEN for flag changes made outside this process."""

    def __init__(self, url: str, hub: LiveHub) -> None:
        self.url = url
        self.hub = hub
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="farmtwin-notify", daemon=True)
        self.ready = threading.Event()

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def _run(self) -> None:
        backoff = 1.0
        while not self._stop.is_set():
            try:
                with psycopg.connect(self.url, autocommit=True, connect_timeout=20) as conn:
                    conn.execute(f"LISTEN {NOTIFY_CHANNEL}")
                    self.ready.set()
                    backoff = 1.0
                    while not self._stop.is_set():
                        for n in conn.notifies(timeout=1.0):
                            self._handle(n.payload)
            except Exception as e:  # network hiccup or Neon restart: reconnect
                if self._stop.is_set():
                    return
                log.warning("Live notify listener: %s; reconnecting in %.0f s", e, backoff)
                self._stop.wait(backoff)
                backoff = min(backoff * 2, 60.0)

    def _handle(self, payload: str) -> None:
        import uuid

        try:
            points = json.loads(payload)["points"]
            changes = [FlagChange(uuid.UUID(p["id"]), list(p["flags"])) for p in points]
        except ValueError, KeyError, TypeError:
            log.warning("Ignoring malformed %s notification", NOTIFY_CHANNEL)
            return
        self.hub.publish_flag_changes_from_thread(changes)


router = APIRouter()


@router.websocket("/api/live")
async def live(ws: WebSocket) -> None:
    await ws.app.state.live.serve(ws)
