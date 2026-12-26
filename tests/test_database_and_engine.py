"""Tests for SQLite persistence, mandatory approval gate, duplicate prevention, and crash recovery."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from PIL import Image

from ms_gam_bridge.core.config import AppConfig, ConfigManager
from ms_gam_bridge.core.database import Database
from ms_gam_bridge.core.download_manager import DownloadManager
from ms_gam_bridge.engine.queue_engine import ImageGenerationEngine
from ms_gam_bridge.providers.base import BaseImageProvider, GenerationOutcome, ProviderModelInfo, ProviderStatusInfo
from ms_gam_bridge.providers.browser_manager import PersistentBrowserManager


def _make_png_bytes(color=(30, 144, 255)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (64, 64), color).save(buf, format="PNG")
    return buf.getvalue()


class DummyProvider(BaseImageProvider):
    def __init__(self, provider_id: str, mode: str = "official_api") -> None:
        self.provider_id = provider_id
        self.display_name = provider_id.title()
        self._mode = mode

    def get_mode(self) -> str:
        return self._mode

    def list_models(self) -> list[ProviderModelInfo]:
        return [ProviderModelInfo(id=f"{self.provider_id}-test", label="Test Model", mode=self._mode)]

    async def get_status(self) -> ProviderStatusInfo:
        return ProviderStatusInfo(
            provider_id=self.provider_id,
            display_name=self.display_name,
            mode=self._mode,
            connected=True,
            authenticated_summary="Test Connected",
            status_detail="OK",
            limitation_notice="",
            active_model=f"{self.provider_id}-test",
            available_models=self.list_models(),
        )

    async def open_browser_profile(self) -> tuple[bool, str]:
        return True, "OK"

    async def generate(self, request_record: dict) -> GenerationOutcome:
        if self._mode == "browser_profile":
            return GenerationOutcome(kind="manual_browser_action_required", message="Waiting for browser download")
        return GenerationOutcome(kind="image_bytes", image_bytes=_make_png_bytes(), message="Generated OK")


def _build_test_engine(tmp_path: Path, mode: str = "official_api") -> tuple[ImageGenerationEngine, Database, ConfigManager]:
    out_dir = tmp_path / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    watch_dir = tmp_path / "staging"
    watch_dir.mkdir(parents=True, exist_ok=True)

    cfg_mgr = ConfigManager(tmp_path / "config.json")
    cfg_mgr.replace(
        AppConfig(
            approved_folders=[str(out_dir)],
            default_output_folder=str(out_dir),
            browser_download_watch_dir=str(watch_dir),
            file_handoff_enabled=False,
        )
    )
    db = Database(tmp_path / "bridge.db")
    dl = DownloadManager(tmp_path / "thumbs")
    bm = PersistentBrowserManager(cfg_mgr)
    providers = {
        "gemini": DummyProvider("gemini", mode=mode),
        "chatgpt": DummyProvider("chatgpt", mode=mode),
    }
    engine = ImageGenerationEngine(
        config_manager=cfg_mgr,
        database=db,
        download_manager=dl,
        browser_manager=bm,
        providers=providers,
    )
    return engine, db, cfg_mgr


def test_mandatory_approval_and_controls(tmp_path: Path) -> None:
    engine, db, cfg_mgr = _build_test_engine(tmp_path)
    out = cfg_mgr.get().default_output_folder

    rec, dup = engine.submit_request(
        prompt="Ancient Egypt temple at sunrise",
        provider="gemini",
        aspect_ratio="16:9",
        destination=out,
        requesting_agent="claude_code",
    )
    assert dup is False
    assert rec["request_id"] == "IMG-0001"
    assert rec["status"] == "awaiting_approval"

    # Duplicate prevention within window
    rec_dup, is_dup = engine.submit_request(
        prompt="Ancient Egypt temple at sunrise",
        provider="gemini",
        aspect_ratio="16:9",
        destination=out,
        requesting_agent="claude_code",
    )
    assert is_dup is True
    assert rec_dup["request_id"] == "IMG-0001"

    # Edit prompt, change provider, change folder
    alt_dir = tmp_path / "alt_output"
    alt_dir.mkdir()
    edited = engine.edit_prompt("IMG-0001", "Ancient Egypt temple with golden sunbeams")
    assert "golden sunbeams" in edited["prompt"]
    switched = engine.change_provider("IMG-0001", "chatgpt")
    assert switched["provider"] == "chatgpt"
    moved = engine.change_folder("IMG-0001", str(alt_dir))
    assert moved["destination_dir"] == str(alt_dir.resolve())

    # Reject then retry
    rej = engine.reject_request("IMG-0001", "Needs tweak")
    assert rej["status"] == "rejected"
    retried = engine.retry_request("IMG-0001")
    assert retried["status"] == "approved"
    db.close()


def test_crash_recovery_preserves_state_without_duplicate_billing(tmp_path: Path) -> None:
    engine, db, cfg_mgr = _build_test_engine(tmp_path)
    out = cfg_mgr.get().default_output_folder

    r1, _ = engine.submit_request(prompt="P1", destination=out, requesting_agent="antigravity")
    r2, _ = engine.submit_request(prompt="P2", destination=out, requesting_agent="claude_code")
    db.update_request(r1["request_id"], status="generating", provider_mode="official_api")
    db.update_request(r2["request_id"], status="generating", provider_mode="browser_profile")

    recovered = db.recover_interrupted_jobs()
    assert set(recovered) == {r1["request_id"], r2["request_id"]}
    assert db.get_request(r1["request_id"])["status"] == "failed"
    assert db.get_request(r2["request_id"])["status"] == "manual_browser_action_required"
    db.close()
