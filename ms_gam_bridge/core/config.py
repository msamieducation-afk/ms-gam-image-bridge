"""Thread-safe application configuration with atomic persistence."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from ms_gam_bridge.app_info import (
    DEFAULT_BRIDGE_HOST,
    DEFAULT_BRIDGE_PORT,
    get_data_dir,
    get_default_output_dir,
    get_staging_downloads_dir,
)


class AppConfig(BaseModel):
    bridge_host: str = DEFAULT_BRIDGE_HOST
    bridge_port: int = Field(default=DEFAULT_BRIDGE_PORT, ge=1024, le=65535)
    require_local_token: bool = True

    allow_only_approved_folders: bool = True
    approved_folders: list[str] = Field(
        default_factory=lambda: [str(get_default_output_dir())]
    )
    default_output_folder: str = Field(
        default_factory=lambda: str(get_default_output_dir())
    )

    default_provider: Literal["gemini", "chatgpt"] = "gemini"

    gemini_mode: Literal["browser_profile", "official_api"] = "browser_profile"
    gemini_default_model: str = "gemini-web-image"
    gemini_api_model: str = "imagen-3.0-generate-002"
    gemini_concurrency: int = Field(default=1, ge=1, le=3)

    chatgpt_mode: Literal["browser_profile", "official_api"] = "browser_profile"
    chatgpt_default_model: str = "chatgpt-web-image"
    chatgpt_api_model: str = "gpt-image-1"
    chatgpt_concurrency: int = Field(default=1, ge=1, le=3)

    auto_approve_agent_requests: bool = False

    max_retries: int = Field(default=2, ge=0, le=5)
    duplicate_window_seconds: int = Field(default=300, ge=0, le=86400)

    browser_channel: Literal["auto", "msedge", "chrome", "chromium"] = "auto"
    browser_download_watch_dir: str = Field(
        default_factory=lambda: str(get_staging_downloads_dir())
    )
    watch_system_downloads: bool = False

    minimize_to_tray: bool = True
    start_minimized: bool = False
    auto_start_bridge_server: bool = True
    file_handoff_enabled: bool = True
    auto_launch_on_mcp: bool = True


class ConfigManager:
    """Loads, validates, and atomically saves AppConfig."""

    def __init__(self, config_path: Path | None = None) -> None:
        self._lock = threading.RLock()
        self.config_path = config_path or (get_data_dir() / "config.json")
        self._config = self._load_or_create()

    def _load_or_create(self) -> AppConfig:
        if self.config_path.exists():
            try:
                raw = json.loads(self.config_path.read_text(encoding="utf-8"))
                cfg = AppConfig.model_validate(raw)
                self._ensure_defaults(cfg)
                return cfg
            except Exception:
                # Preserve corrupt file as backup and regenerate clean defaults.
                backup = self.config_path.with_suffix(".json.bak")
                try:
                    os.replace(self.config_path, backup)
                except OSError:
                    pass
        cfg = AppConfig()
        self._ensure_defaults(cfg)
        self._write_atomic(cfg)
        return cfg

    @staticmethod
    def _ensure_defaults(cfg: AppConfig) -> None:
        default_out = str(get_default_output_dir())
        if not cfg.approved_folders:
            cfg.approved_folders = [default_out]
        if not cfg.default_output_folder:
            cfg.default_output_folder = cfg.approved_folders[0]
        Path(cfg.default_output_folder).mkdir(parents=True, exist_ok=True)
        Path(cfg.browser_download_watch_dir).mkdir(parents=True, exist_ok=True)

    def _write_atomic(self, cfg: AppConfig) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.config_path.with_suffix(".json.tmp")
        tmp.write_text(cfg.model_dump_json(indent=2), encoding="utf-8")
        os.replace(tmp, self.config_path)

    def get(self) -> AppConfig:
        with self._lock:
            return self._config.model_copy(deep=True)

    def update(self, **kwargs: object) -> AppConfig:
        with self._lock:
            merged = self._config.model_dump()
            merged.update(kwargs)
            cfg = AppConfig.model_validate(merged)
            self._ensure_defaults(cfg)
            self._config = cfg
            self._write_atomic(cfg)
            return cfg.model_copy(deep=True)

    def replace(self, cfg: AppConfig) -> AppConfig:
        with self._lock:
            self._ensure_defaults(cfg)
            self._config = cfg.model_copy(deep=True)
            self._write_atomic(self._config)
            return self._config.model_copy(deep=True)
