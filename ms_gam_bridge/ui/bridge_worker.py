"""Background QThread hosting the FastAPI bridge server, queue engine, and browser manager."""

from __future__ import annotations

import asyncio
import logging
from concurrent.futures import Future
from typing import Any, Coroutine

import uvicorn
from PySide6.QtCore import QThread, Signal

from ms_gam_bridge.bridge.http_server import create_bridge_app
from ms_gam_bridge.core.config import ConfigManager
from ms_gam_bridge.core.database import Database
from ms_gam_bridge.core.download_manager import DownloadManager
from ms_gam_bridge.core.security import CredentialStore
from ms_gam_bridge.engine.queue_engine import ImageGenerationEngine
from ms_gam_bridge.providers.browser_manager import PersistentBrowserManager
from ms_gam_bridge.providers.gemini_provider import GeminiProvider
from ms_gam_bridge.providers.openai_provider import OpenAIChatGPTProvider

logger = logging.getLogger(__name__)


class BridgeRuntimeThread(QThread):
    """Runs the asyncio loop for FastAPI + Streamable HTTP MCP + ImageGenerationEngine."""

    engine_event = Signal(str, dict)
    server_status = Signal(bool, str)
    ready = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.config_manager = ConfigManager()
        self.credentials = CredentialStore()
        self.credentials.ensure_bridge_token()
        self.db = Database()
        self.download_manager = DownloadManager()
        self.browser_manager = PersistentBrowserManager(self.config_manager)
        self.providers = {
            "gemini": GeminiProvider(self.config_manager, self.credentials, self.browser_manager),
            "chatgpt": OpenAIChatGPTProvider(self.config_manager, self.credentials, self.browser_manager),
        }
        self.engine = ImageGenerationEngine(
            config_manager=self.config_manager,
            database=self.db,
            download_manager=self.download_manager,
            browser_manager=self.browser_manager,
            providers=self.providers,
        )
        self.engine.add_listener(self._on_engine_event)

        self._loop: asyncio.AbstractEventLoop | None = None
        self._uvicorn_server: uvicorn.Server | None = None
        self._stop_event: asyncio.Event | None = None

    def _on_engine_event(self, event_type: str, payload: dict[str, Any]) -> None:
        self.engine_event.emit(event_type, payload)

    def submit_coro(self, coro: Coroutine[Any, Any, Any]) -> Future[Any] | None:
        if self._loop is None or not self._loop.is_running():
            return None
        return asyncio.run_coroutine_threadsafe(coro, self._loop)

    def restart_http_server(self) -> None:
        """Restart the FastAPI/Uvicorn server to pick up new host/port settings."""
        if self._loop and self._loop.is_running():
            self.submit_coro(self._restart_uvicorn())

    async def _restart_uvicorn(self) -> None:
        if self._uvicorn_server is not None:
            self._uvicorn_server.should_exit = True
            await asyncio.sleep(0.4)
        asyncio.create_task(self._serve_http())

    async def _serve_http(self) -> None:
        cfg = self.config_manager.get()
        if not cfg.auto_start_bridge_server:
            self.server_status.emit(False, "Local Bridge Server paused by user setting.")
            return
        app = create_bridge_app(
            engine=self.engine,
            config_manager=self.config_manager,
            credential_store=self.credentials,
            allow_tokenless_localhost_mcp=False,
        )
        uv_cfg = uvicorn.Config(
            app=app,
            host=cfg.bridge_host,
            port=cfg.bridge_port,
            log_level="warning",
            access_log=False,
        )
        server = uvicorn.Server(uv_cfg)
        self._uvicorn_server = server
        self.server_status.emit(True, f"Listening on http://{cfg.bridge_host}:{cfg.bridge_port}")
        try:
            await server.serve()
        except BaseException as exc:  # uvicorn raises SystemExit when the port is busy
            logger.exception("Local bridge HTTP server failed: %s", exc)
            self.server_status.emit(False, f"Server error: {exc}")

    def run(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        self._stop_event = asyncio.Event()

        async def _main() -> None:
            await self.engine.start()
            http_task = asyncio.create_task(self._serve_http(), name="uvicorn-bridge")
            self.ready.emit()
            assert self._stop_event is not None
            await self._stop_event.wait()
            if self._uvicorn_server is not None:
                self._uvicorn_server.should_exit = True
            try:
                await asyncio.wait_for(http_task, timeout=3.0)
            except Exception:
                http_task.cancel()
            await self.engine.stop()
            await self.browser_manager.shutdown()

        try:
            loop.run_until_complete(_main())
        except BaseException:
            logger.exception("Bridge runtime crashed")
        finally:
            pending = asyncio.all_tasks(loop)
            for t in pending:
                t.cancel()
            if pending:
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            loop.close()
            self._loop = None

    def shutdown(self) -> None:
        if self._loop and self._loop.is_running() and self._stop_event is not None:
            self._loop.call_soon_threadsafe(self._stop_event.set)
        self.wait(6000)
        self.db.close()
