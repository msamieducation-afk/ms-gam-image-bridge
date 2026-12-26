"""Direct-control MCP tools (Blender-MCP style).

The agent drives the signed-in Gemini / ChatGPT browser itself: no desktop app,
no approval click, no API key. Prompts run one after another in the background and
every image is saved straight into the folder the agent chooses.
"""

from __future__ import annotations

import asyncio
import re
import time
import uuid
from pathlib import Path
from typing import Any

from ms_gam_bridge.app_info import get_default_output_dir
from ms_gam_bridge.core.config import ConfigManager
from ms_gam_bridge.providers.browser_manager import PersistentBrowserManager

_browser: PersistentBrowserManager | None = None
_jobs: dict[str, dict[str, Any]] = {}
_tasks: set[asyncio.Task] = set()


def _get_browser() -> PersistentBrowserManager:
    global _browser
    if _browser is None:
        _browser = PersistentBrowserManager(ConfigManager())
    return _browser


def _ext(data: bytes) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return ".png"


def _safe(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .") or "image"


async def _run_job(job: dict[str, Any]) -> None:
    browser = _get_browser()
    folder = Path(job["folder"])
    folder.mkdir(parents=True, exist_ok=True)
    for item in job["items"]:
        if job["cancelled"]:
            item["status"] = "cancelled"
            continue
        item["status"] = "generating"
        t0 = time.monotonic()
        try:
            data = await browser.auto_generate(job["provider"], item["prompt"])
            path = folder / f"{item['name']}{_ext(data)}"
            path.write_bytes(data)
            item.update(status="done", path=str(path), seconds=round(time.monotonic() - t0, 1))
        except Exception as exc:  # keep going with the next prompt
            item.update(status="failed", error=str(exc)[:300])
    job["status"] = "cancelled" if job["cancelled"] else "finished"


def _summary(job: dict[str, Any]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for it in job["items"]:
        counts[it["status"]] = counts.get(it["status"], 0) + 1
    return {
        "job_id": job["id"],
        "status": job["status"],
        "provider": job["provider"],
        "folder": job["folder"],
        "counts": counts,
        "items": job["items"],
    }


def register_direct_tools(mcp: Any) -> None:
    @mcp.tool()
    async def generate_images(
        prompts: list[str],
        folder: str | None = None,
        provider: str = "gemini",
        filename_prefix: str = "image",
    ) -> dict[str, Any]:
        """DIRECT MODE (recommended). Generate images from a list of prompts in the signed-in
        Gemini or ChatGPT browser, one after another, and save each into `folder`
        (created if missing) as <filename_prefix>_001.png, _002 ... No approval, no API key.
        Runs in the background: returns a job_id immediately; poll get_job_status(job_id)."""
        provider = provider.lower().strip()
        if provider not in ("gemini", "chatgpt"):
            return {"error": "provider must be 'gemini' or 'chatgpt'"}
        prompts = [p.strip() for p in prompts if p and p.strip()]
        if not prompts:
            return {"error": "prompts list is empty"}
        job = {
            "id": uuid.uuid4().hex[:10],
            "status": "running",
            "provider": provider,
            "folder": str(Path(folder or get_default_output_dir()).expanduser().resolve()),
            "cancelled": False,
            "items": [
                {"n": i, "name": f"{_safe(filename_prefix)}_{i:03d}", "prompt": p, "status": "queued"}
                for i, p in enumerate(prompts, 1)
            ],
        }
        _jobs[job["id"]] = job
        task = asyncio.create_task(_run_job(job))
        _tasks.add(task)
        task.add_done_callback(_tasks.discard)
        return {"job_id": job["id"], "queued": len(prompts), "folder": job["folder"],
                "message": "Started. Poll get_job_status(job_id) for progress and saved paths."}

    @mcp.tool()
    async def get_job_status(job_id: str) -> dict[str, Any]:
        """Progress of a generate_images job: per-prompt status and saved file paths."""
        job = _jobs.get(job_id)
        return _summary(job) if job else {"error": f"Unknown job_id {job_id}"}

    @mcp.tool()
    async def cancel_job(job_id: str) -> dict[str, Any]:
        """Stop a generate_images job after the image currently being generated."""
        job = _jobs.get(job_id)
        if not job:
            return {"error": f"Unknown job_id {job_id}"}
        job["cancelled"] = True
        return {"job_id": job_id, "status": "cancelling"}

    @mcp.tool()
    async def open_login_browser(provider: str = "gemini") -> dict[str, Any]:
        """Open the provider's persistent browser so the user can sign in once.
        The login is remembered for all later generate_images calls."""
        ok, msg = await _get_browser().open_or_focus(provider.lower().strip())
        signed_in, reason = _get_browser().is_likely_signed_in(provider.lower().strip())
        return {"ok": ok, "message": msg, "signed_in": signed_in, "detail": reason}
