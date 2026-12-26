"""End-to-end acceptance tests: dual-agent submission, approval gate, auto generation, browser capture, and GUI smoke test."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest
from PIL import Image

from ms_gam_bridge.bridge.tool_service import AgentToolService
from ms_gam_bridge.core.database import Database
from tests.test_database_and_engine import _build_test_engine, _make_png_bytes


@pytest.mark.asyncio
async def test_end_to_end_acceptance_automated_and_browser_capture(tmp_path: Path) -> None:
    # Part A: Automated API workflow (Claude Code + Antigravity both submit, user approves one & rejects one)
    engine, db, cfg_mgr = _build_test_engine(tmp_path, mode="official_api")
    await engine.start()
    try:
        svc = AgentToolService(engine)
        proj_dir = Path(cfg_mgr.get().default_output_folder) / "PROJECT_01"

        claude_sub = svc.submit_image_request(
            prompt="Ultra realistic ancient Egypt Karnak temple at sunrise",
            provider="gemini",
            aspect_ratio="16:9",
            destination=str(proj_dir),
            filename="SCENE_001",
            agent_name="claude_code",
            transport="mcp_stdio",
        )
        assert claude_sub["request_id"] == "IMG-0001"
        assert claude_sub["status"] == "awaiting_approval"

        agy_sub = svc.submit_image_request(
            prompt="Rejected test prompt",
            provider="chatgpt",
            aspect_ratio="1:1",
            destination=str(proj_dir),
            filename="SCENE_002",
            agent_name="antigravity",
            transport="mcp_http",
        )
        assert agy_sub["request_id"] == "IMG-0002"
        assert agy_sub["status"] == "awaiting_approval"

        # Reject IMG-0002, approve IMG-0001
        engine.reject_request("IMG-0002", "Not needed")
        engine.approve_request("IMG-0001")

        # Wait for engine to generate, verify, and save IMG-0001
        for _ in range(40):
            st = svc.get_completed_image_path("IMG-0001", agent_name="claude_code")
            if st["status"] == "completed":
                break
            await asyncio.sleep(0.1)

        completed = svc.get_completed_image_path("IMG-0001", agent_name="claude_code")
        assert completed["status"] == "completed"
        saved_path = Path(completed["image_path"])
        assert saved_path.exists()
        assert saved_path.parent == proj_dir.resolve()
        assert saved_path.name == "SCENE_001.png"

        with Image.open(saved_path) as im:
            assert im.size == (64, 64)

        preview = svc.get_image_preview("IMG-0001", include_base64=True)
        assert preview["preview_available"] is True
        assert preview["thumbnail_base64"]
    finally:
        await engine.stop()
        db.close()

    # Verify persistence across DB reopen
    db_reopened = Database(tmp_path / "bridge.db")
    assert db_reopened.get_request("IMG-0001")["status"] == "completed"
    assert db_reopened.get_request("IMG-0002")["status"] == "rejected"
    db_reopened.close()


@pytest.mark.asyncio
async def test_end_to_end_browser_profile_download_capture(tmp_path: Path) -> None:
    # Part B: Browser Profile mode — approved request enters manual_browser_action_required,
    # then staging download file appears and is automatically verified and moved to exact destination!
    engine, db, cfg_mgr = _build_test_engine(tmp_path, mode="browser_profile")
    await engine.start()
    try:
        svc = AgentToolService(engine)
        dest_dir = Path(cfg_mgr.get().default_output_folder) / "BROWSER_SCENE"
        sub = svc.submit_image_request(
            prompt="Browser-assisted photorealistic scene",
            provider="chatgpt",
            aspect_ratio="16:9",
            destination=str(dest_dir),
            filename="SCENE_003",
            agent_name="antigravity",
        )
        req_id = sub["request_id"]
        engine.approve_request(req_id)

        for _ in range(30):
            if db.get_request(req_id)["status"] == "manual_browser_action_required":
                break
            await asyncio.sleep(0.1)
        assert db.get_request(req_id)["status"] == "manual_browser_action_required"

        # Simulate browser saving an image into staging download directory
        staging = Path(cfg_mgr.get().browser_download_watch_dir)
        dl_file = staging / "chatgpt_generated_image.png"
        dl_file.write_bytes(_make_png_bytes((200, 120, 40)))

        # Wait for watcher loop to detect, verify, move, and complete!
        for _ in range(40):
            if db.get_request(req_id)["status"] == "completed":
                break
            await asyncio.sleep(0.15)

        final_rec = svc.get_completed_image_path(req_id, agent_name="antigravity")
        assert final_rec["status"] == "completed"
        saved = Path(final_rec["image_path"])
        assert saved.exists()
        assert saved.name == "SCENE_003.png"
        assert not dl_file.exists()  # Cleaned from staging after verified move
    finally:
        await engine.stop()
        db.close()


def test_pyside6_gui_offscreen_smoke(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("MS_GAM_BRIDGE_DATA_DIR", str(tmp_path / "appdata"))

    from PySide6.QtWidgets import QApplication
    from ms_gam_bridge.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    # Switch across all 9 navigation pages to verify zero construction/refresh errors
    for idx in range(9):
        win.switch_page(idx)
    win.quit_completely()
    app.processEvents()
