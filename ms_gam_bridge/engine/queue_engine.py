"""Central async Image Generation Engine: approval gate, concurrency, retry, pause/resume, download capture."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Callable

from ms_gam_bridge.app_info import get_handoff_dir, get_staging_downloads_dir
from ms_gam_bridge.core.config import ConfigManager
from ms_gam_bridge.core.database import Database, compute_dedup_hash, utc_now_iso
from ms_gam_bridge.core.download_manager import DownloadError, DownloadManager
from ms_gam_bridge.core.file_manager import SafeFileManager
from ms_gam_bridge.core.security import redact_secrets
from ms_gam_bridge.providers.base import (
    BaseImageProvider,
    ProviderStatusInfo,
    ProviderUnavailableError,
)
from ms_gam_bridge.providers.browser_manager import PersistentBrowserManager

logger = logging.getLogger(__name__)

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
EngineEventListener = Callable[[str, dict[str, Any]], None]


def normalize_provider_name(raw: str | None) -> str:
    val = (raw or "gemini").strip().lower()
    if val in {"gemini", "google", "google_gemini", "imagen"}:
        return "gemini"
    if val in {"chatgpt", "openai", "gpt", "dall-e", "dalle"}:
        return "chatgpt"
    raise ValueError(f"Unsupported provider '{raw}'. Supported providers: 'gemini', 'chatgpt'.")


class ImageGenerationEngine:
    """Orchestrates approval-gated image generation across providers and transports."""

    def __init__(
        self,
        *,
        config_manager: ConfigManager,
        database: Database,
        download_manager: DownloadManager,
        browser_manager: PersistentBrowserManager,
        providers: dict[str, BaseImageProvider],
    ) -> None:
        self.config_manager = config_manager
        self.db = database
        self.download_manager = download_manager
        self.browser_manager = browser_manager
        self.providers = providers

        self._listeners: list[EngineEventListener] = []
        self._wakeup = asyncio.Event()
        self._paused = False
        self._running = False
        self._dispatcher_task: asyncio.Task[None] | None = None
        self._watcher_task: asyncio.Task[None] | None = None
        self._active_tasks: dict[str, asyncio.Task[None]] = {}
        self._provider_inflight: dict[str, int] = {"gemini": 0, "chatgpt": 0}
        self._active_handoff_target: dict[str, str | None] = {"gemini": None, "chatgpt": None}
        self._known_watch_files: dict[str, float] = {}
        self._startup_time = time.time()

        self.browser_manager.set_download_callback(self._on_browser_download_captured)

    def add_listener(self, listener: EngineEventListener) -> None:
        if listener not in self._listeners:
            self._listeners.append(listener)

    def remove_listener(self, listener: EngineEventListener) -> None:
        if listener in self._listeners:
            self._listeners.remove(listener)

    def _emit(self, event_type: str, payload: dict[str, Any] | None = None) -> None:
        data = payload or {}
        for listener in list(self._listeners):
            try:
                listener(event_type, data)
            except Exception as exc:
                logger.debug("Listener error (%s): %s", event_type, exc)

    def is_paused(self) -> bool:
        return self._paused

    def pause(self) -> None:
        self._paused = True
        self.db.add_audit_log("user", "pause_queue")
        self._emit("engine_state", {"paused": True})

    def resume(self) -> None:
        self._paused = False
        self.db.add_audit_log("user", "resume_queue")
        self._wakeup.set()
        self._emit("engine_state", {"paused": False})

    def get_file_manager(self) -> SafeFileManager:
        cfg = self.config_manager.get()
        return SafeFileManager(
            approved_folders=cfg.approved_folders,
            allow_only_approved_folders=cfg.allow_only_approved_folders,
        )

    def set_active_handoff_target(self, provider: str, request_id: str | None) -> None:
        self._active_handoff_target[provider] = request_id
        self._emit("handoff_target_changed", {"provider": provider, "request_id": request_id})

    def get_active_handoff_target(self, provider: str) -> str | None:
        return self._active_handoff_target.get(provider)

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._startup_time = time.time()
        self._snapshot_watch_directories()
        recovered = self.db.recover_interrupted_jobs()
        if recovered:
            self._emit("recovered_jobs", {"request_ids": recovered})
        self._dispatcher_task = asyncio.create_task(self._dispatch_loop(), name="engine-dispatch")
        self._watcher_task = asyncio.create_task(self._watch_loop(), name="engine-watcher")
        self._wakeup.set()

    async def stop(self) -> None:
        self._running = False
        self._wakeup.set()
        for task in list(self._active_tasks.values()):
            task.cancel()
        for t in (self._dispatcher_task, self._watcher_task):
            if t is not None:
                t.cancel()
                try:
                    await t
                except asyncio.CancelledError:
                    pass
        self._dispatcher_task = None
        self._watcher_task = None

    def _snapshot_watch_directories(self) -> None:
        for watch_dir in self._get_watch_directories():
            if not watch_dir.exists():
                continue
            try:
                for p in watch_dir.iterdir():
                    if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS:
                        self._known_watch_files[str(p.resolve())] = p.stat().st_mtime
            except OSError:
                pass

    def _get_watch_directories(self) -> list[Path]:
        cfg = self.config_manager.get()
        dirs = [Path(cfg.browser_download_watch_dir or get_staging_downloads_dir())]
        if cfg.watch_system_downloads:
            sys_dl = Path.home() / "Downloads"
            if sys_dl.exists() and sys_dl not in dirs:
                dirs.append(sys_dl)
        return dirs

    # --- Submission & Approval Controls ---

    def submit_request(
        self,
        *,
        prompt: str,
        provider: str | None = None,
        aspect_ratio: str = "1:1",
        resolution: str | None = None,
        model: str | None = None,
        destination: str | None = None,
        preferred_filename: str | None = None,
        requesting_agent: str = "external_agent",
        idempotency_key: str | None = None,
        enforce_folder_permissions: bool = True,
    ) -> tuple[dict[str, Any], bool]:
        """Validate and queue a new request. ALWAYS starts in awaiting_approval."""
        cleaned_prompt = (prompt or "").strip()
        if not cleaned_prompt:
            raise ValueError("Image prompt cannot be empty.")

        cfg = self.config_manager.get()
        prov_id = normalize_provider_name(provider or cfg.default_provider)
        prov_obj = self.providers.get(prov_id)
        if prov_obj is None:
            raise ValueError(f"Provider '{prov_id}' is not registered.")

        dest_raw = (destination or cfg.default_output_folder).strip()
        fm = self.get_file_manager()
        resolved_dest = fm.validate_approved_destination(
            dest_raw,
            enforce_approved_list=enforce_folder_permissions,
        )

        ratio = (aspect_ratio or "1:1").strip()
        dedup_hash = compute_dedup_hash(cleaned_prompt, prov_id, ratio, str(resolved_dest))

        existing = self.db.find_duplicate_request(
            idempotency_key=idempotency_key,
            dedup_hash=dedup_hash,
            window_seconds=cfg.duplicate_window_seconds,
        )
        if existing is not None:
            return existing, True

        chosen_model = (model or "").strip() or None
        if chosen_model is None:
            if prov_id == "gemini":
                chosen_model = cfg.gemini_api_model if cfg.gemini_mode == "official_api" else cfg.gemini_default_model
            else:
                chosen_model = cfg.chatgpt_api_model if cfg.chatgpt_mode == "official_api" else cfg.chatgpt_default_model

        record = self.db.create_request(
            requesting_agent=requesting_agent.strip() or "external_agent",
            provider=prov_id,
            provider_mode=prov_obj.get_mode(),
            model=chosen_model,
            prompt=cleaned_prompt,
            aspect_ratio=ratio,
            resolution=resolution.strip() if resolution else None,
            destination_dir=str(resolved_dest),
            preferred_filename=preferred_filename,
            max_retries=cfg.max_retries,
            idempotency_key=idempotency_key,
            dedup_hash=dedup_hash,
        )
        self._emit("request_created", record)
        if cfg.auto_approve_agent_requests:
            record = self.approve_request(record["request_id"])
        return record, False

    def approve_request(self, request_id: str) -> dict[str, Any]:
        rec = self.db.get_request(request_id)
        if not rec:
            raise KeyError(f"Request '{request_id}' not found.")
        if rec["status"] not in {"awaiting_approval", "rejected"}:
            raise ValueError(f"Request '{request_id}' cannot be approved in status '{rec['status']}'.")
        prov_obj = self.providers[rec["provider"]]
        updated = self.db.update_request(
            request_id,
            status="approved",
            provider_mode=prov_obj.get_mode(),
            approved_at=utc_now_iso(),
            status_message="Approved by user; queued for generation.",
            error_message=None,
            progress_percent=10,
        )
        assert updated is not None
        self.db.add_audit_log("user", "approve_request", request_id=request_id)
        self._wakeup.set()
        self._emit("request_updated", updated)
        return updated

    def reject_request(self, request_id: str, reason: str = "Rejected by user.") -> dict[str, Any]:
        rec = self.db.get_request(request_id)
        if not rec:
            raise KeyError(f"Request '{request_id}' not found.")
        if rec["status"] in {"completed", "cancelled"}:
            raise ValueError(f"Request '{request_id}' is already '{rec['status']}'.")
        updated = self.db.update_request(
            request_id,
            status="rejected",
            status_message=reason,
            error_message=reason,
        )
        assert updated is not None
        self.db.add_audit_log("user", "reject_request", request_id=request_id, details=reason)
        self._emit("request_updated", updated)
        return updated

    def cancel_request(self, request_id: str, actor: str = "user") -> dict[str, Any]:
        rec = self.db.get_request(request_id)
        if not rec:
            raise KeyError(f"Request '{request_id}' not found.")
        if rec["status"] in {"completed", "cancelled", "rejected"}:
            return rec
        running_task = self._active_tasks.get(request_id)
        if running_task is not None and not running_task.done():
            running_task.cancel()
        updated = self.db.update_request(
            request_id,
            status="cancelled",
            status_message=f"Cancelled by {actor}.",
        )
        assert updated is not None
        self.db.add_audit_log(actor, "cancel_request", request_id=request_id)
        self._emit("request_updated", updated)
        return updated

    def edit_prompt(self, request_id: str, new_prompt: str) -> dict[str, Any]:
        cleaned = new_prompt.strip()
        if not cleaned:
            raise ValueError("Prompt cannot be empty.")
        rec = self.db.get_request(request_id)
        if not rec:
            raise KeyError(f"Request '{request_id}' not found.")
        if rec["status"] not in {"awaiting_approval", "failed", "rejected", "manual_browser_action_required"}:
            raise ValueError(f"Cannot edit prompt while status is '{rec['status']}'.")
        dedup = compute_dedup_hash(cleaned, rec["provider"], rec["aspect_ratio"], rec["destination_dir"])
        updated = self.db.update_request(
            request_id,
            prompt=cleaned,
            dedup_hash=dedup,
        )
        assert updated is not None
        self.db.add_audit_log("user", "edit_prompt", request_id=request_id)
        self._emit("request_updated", updated)
        return updated

    def change_provider(self, request_id: str, new_provider: str, new_model: str | None = None) -> dict[str, Any]:
        prov_id = normalize_provider_name(new_provider)
        rec = self.db.get_request(request_id)
        if not rec:
            raise KeyError(f"Request '{request_id}' not found.")
        if rec["status"] not in {"awaiting_approval", "failed", "provider_unavailable", "rejected", "manual_browser_action_required"}:
            raise ValueError(f"Cannot change provider while status is '{rec['status']}'.")
        cfg = self.config_manager.get()
        prov_obj = self.providers[prov_id]
        chosen_model = new_model
        if not chosen_model:
            if prov_id == "gemini":
                chosen_model = cfg.gemini_api_model if cfg.gemini_mode == "official_api" else cfg.gemini_default_model
            else:
                chosen_model = cfg.chatgpt_api_model if cfg.chatgpt_mode == "official_api" else cfg.chatgpt_default_model
        dedup = compute_dedup_hash(rec["prompt"], prov_id, rec["aspect_ratio"], rec["destination_dir"])
        updated = self.db.update_request(
            request_id,
            provider=prov_id,
            provider_mode=prov_obj.get_mode(),
            model=chosen_model,
            dedup_hash=dedup,
        )
        assert updated is not None
        self.db.add_audit_log("user", "change_provider", request_id=request_id, details={"provider": prov_id, "model": chosen_model})
        self._emit("request_updated", updated)
        return updated

    def change_folder(self, request_id: str, new_folder: str, *, add_to_approved: bool = True) -> dict[str, Any]:
        rec = self.db.get_request(request_id)
        if not rec:
            raise KeyError(f"Request '{request_id}' not found.")
        fm = self.get_file_manager()
        # User-initiated folder change allows any safe non-system path.
        resolved = fm.validate_approved_destination(new_folder, enforce_approved_list=False)
        if add_to_approved:
            cfg = self.config_manager.get()
            norm_existing = {os.path.normcase(p) for p in cfg.approved_folders}
            if os.path.normcase(str(resolved)) not in norm_existing:
                self.config_manager.update(approved_folders=cfg.approved_folders + [str(resolved)])
        dedup = compute_dedup_hash(rec["prompt"], rec["provider"], rec["aspect_ratio"], str(resolved))
        updated = self.db.update_request(
            request_id,
            destination_dir=str(resolved),
            dedup_hash=dedup,
        )
        assert updated is not None
        self.db.add_audit_log("user", "change_folder", request_id=request_id, details={"destination": str(resolved)})
        self._emit("request_updated", updated)
        return updated

    def retry_request(self, request_id: str) -> dict[str, Any]:
        rec = self.db.get_request(request_id)
        if not rec:
            raise KeyError(f"Request '{request_id}' not found.")
        if rec["status"] not in {"failed", "provider_unavailable", "cancelled", "rejected"}:
            raise ValueError(f"Cannot retry request in status '{rec['status']}'.")
        prov_obj = self.providers[rec["provider"]]
        updated = self.db.update_request(
            request_id,
            status="approved",
            provider_mode=prov_obj.get_mode(),
            error_message=None,
            status_message="Re-queued for generation by user.",
            progress_percent=10,
            approved_at=rec.get("approved_at") or utc_now_iso(),
        )
        assert updated is not None
        self.db.add_audit_log("user", "retry_request", request_id=request_id)
        self._wakeup.set()
        self._emit("request_updated", updated)
        return updated

    # --- Execution & Download Pipeline ---

    async def _dispatch_loop(self) -> None:
        while self._running:
            self._wakeup.clear()
            if not self._paused:
                cfg = self.config_manager.get()
                limits = {
                    "gemini": cfg.gemini_concurrency,
                    "chatgpt": cfg.chatgpt_concurrency,
                }
                for rec in self.db.list_approved_fifo():
                    req_id = rec["request_id"]
                    prov = rec["provider"]
                    if req_id in self._active_tasks:
                        continue
                    if self._provider_inflight.get(prov, 0) >= limits.get(prov, 1):
                        continue
                    self._provider_inflight[prov] = self._provider_inflight.get(prov, 0) + 1
                    task = asyncio.create_task(self._execute_request(req_id, prov), name=f"job-{req_id}")
                    self._active_tasks[req_id] = task
            try:
                await asyncio.wait_for(self._wakeup.wait(), timeout=1.5)
            except asyncio.TimeoutError:
                continue

    async def _execute_request(self, request_id: str, provider_id: str) -> None:
        try:
            rec = self.db.get_request(request_id)
            if not rec or rec["status"] != "approved":
                return

            provider = self.providers[provider_id]
            updated = self.db.update_request(
                request_id,
                status="generating",
                started_at=utc_now_iso(),
                progress_percent=30,
                status_message=f"Submitting approved prompt to {provider.display_name}...",
            )
            if updated:
                self._emit("request_updated", updated)

            outcome = await provider.generate(rec)

            if outcome.kind == "manual_browser_action_required":
                updated = self.db.update_request(
                    request_id,
                    status="manual_browser_action_required",
                    progress_percent=55,
                    status_message=outcome.message,
                )
                if not self._active_handoff_target.get(provider_id):
                    self._active_handoff_target[provider_id] = request_id
                if updated:
                    self._emit("request_updated", updated)
                self.db.add_audit_log("engine", "manual_browser_handoff", request_id=request_id, details=outcome.message)
                return

            # Automated generation returned image bytes or URL -> Download & verify!
            updated = self.db.update_request(
                request_id,
                status="downloading",
                progress_percent=75,
                status_message="Verifying and saving generated image...",
            )
            if updated:
                self._emit("request_updated", updated)

            fm = self.get_file_manager()
            if outcome.kind == "image_bytes" and outcome.image_bytes:
                saved = self.download_manager.save_image_bytes(
                    raw_bytes=outcome.image_bytes,
                    file_manager=fm,
                    destination_dir=rec["destination_dir"],
                    request_id=request_id,
                    preferred_filename=rec.get("preferred_filename"),
                    enforce_approved_list=False,  # User already approved destination
                )
            elif outcome.kind == "image_url" and outcome.image_url:
                saved = await self.download_manager.download_from_url(
                    url=outcome.image_url,
                    file_manager=fm,
                    destination_dir=rec["destination_dir"],
                    request_id=request_id,
                    preferred_filename=rec.get("preferred_filename"),
                    enforce_approved_list=False,
                )
            else:
                raise DownloadError("Provider completed without returning image bytes or URL.")

            self._mark_completed(request_id, saved, outcome.message)
        except asyncio.CancelledError:
            raise
        except ProviderUnavailableError as exc:
            await self._handle_failure(request_id, str(exc), retryable=exc.retryable, unavailable=True)
        except Exception as exc:
            await self._handle_failure(request_id, str(exc), retryable=False, unavailable=False)
        finally:
            self._active_tasks.pop(request_id, None)
            self._provider_inflight[provider_id] = max(0, self._provider_inflight.get(provider_id, 1) - 1)
            self._wakeup.set()

    def _mark_completed(self, request_id: str, saved: Any, message: str) -> dict[str, Any]:
        updated = self.db.update_request(
            request_id,
            status="completed",
            progress_percent=100,
            final_image_path=str(saved.final_path),
            preview_thumbnail_path=str(saved.thumbnail_path),
            image_width=saved.width,
            image_height=saved.height,
            image_format=saved.image_format,
            file_size_bytes=saved.file_size_bytes,
            status_message=message,
            error_message=None,
            completed_at=utc_now_iso(),
        )
        assert updated is not None
        self.db.add_audit_log(
            "engine",
            "request_completed",
            request_id=request_id,
            details={"image_path": str(saved.final_path), "size": saved.file_size_bytes},
        )
        self._write_handoff_outbox(updated)
        self._emit("request_completed", updated)
        return updated

    async def _handle_failure(
        self,
        request_id: str,
        error_msg: str,
        *,
        retryable: bool,
        unavailable: bool,
    ) -> None:
        rec = self.db.get_request(request_id)
        if not rec:
            return
        safe_err = redact_secrets(error_msg)
        retries = int(rec.get("retry_count") or 0)
        max_retries = int(rec.get("max_retries") or 0)

        if retryable and retries < max_retries:
            next_retry = retries + 1
            delay = min(15, 2 ** next_retry)
            updated = self.db.update_request(
                request_id,
                retry_count=next_retry,
                status="approved",
                error_message=safe_err,
                status_message=f"Transient error ({safe_err}). Automatic retry {next_retry}/{max_retries} in {delay}s...",
            )
            if updated:
                self._emit("request_updated", updated)
            await asyncio.sleep(delay)
            self._wakeup.set()
            return

        final_status = "provider_unavailable" if unavailable else "failed"
        updated = self.db.update_request(
            request_id,
            status=final_status,
            error_message=safe_err,
            status_message=safe_err,
        )
        self.db.add_audit_log("engine", final_status, request_id=request_id, details=safe_err)
        if updated:
            self._write_handoff_outbox(updated)
            self._emit("request_updated", updated)

    # --- Browser Download Capture & Manual Import ---

    def _pick_waiting_browser_request(self, provider: str | None = None) -> dict[str, Any] | None:
        if provider:
            target_id = self._active_handoff_target.get(provider)
            if target_id:
                rec = self.db.get_request(target_id)
                if rec and rec["status"] == "manual_browser_action_required":
                    return rec

        waiting = self.db.list_requests(
            statuses=["manual_browser_action_required"],
            provider=provider,
            limit=50,
        )
        if not waiting:
            return None
        # Oldest waiting first (FIFO)
        waiting_sorted = sorted(waiting, key=lambda r: r["id"])
        return waiting_sorted[0]

    async def _on_browser_download_captured(self, provider: str, downloaded_file: Path) -> None:
        rec = self._pick_waiting_browser_request(provider)
        if rec is None:
            rec = self._pick_waiting_browser_request(None)
        if rec is None:
            logger.info("Downloaded file %s captured, but no browser-waiting request is active.", downloaded_file)
            return
        await self.complete_manual_browser_request(rec["request_id"], downloaded_file, delete_source=True)

    async def complete_manual_browser_request(
        self,
        request_id: str,
        source_file: Path,
        *,
        delete_source: bool = False,
    ) -> dict[str, Any]:
        rec = self.db.get_request(request_id)
        if not rec:
            raise KeyError(f"Request '{request_id}' not found.")
        self.db.update_request(
            request_id,
            status="downloading",
            progress_percent=85,
            status_message=f"Validating and saving '{source_file.name}'...",
        )
        fm = self.get_file_manager()
        saved = await asyncio.to_thread(
            self.download_manager.import_local_file,
            source_file=source_file,
            file_manager=fm,
            destination_dir=rec["destination_dir"],
            request_id=request_id,
            preferred_filename=rec.get("preferred_filename"),
            delete_source=delete_source,
            enforce_approved_list=False,
        )
        if self._active_handoff_target.get(rec["provider"]) == request_id:
            self._active_handoff_target[rec["provider"]] = None
        return self._mark_completed(
            request_id,
            saved,
            f"Captured from browser and saved to {saved.final_path}.",
        )

    async def _watch_loop(self) -> None:
        while self._running:
            try:
                await self._poll_watch_directories()
                await self._poll_file_handoff_inbox()
            except Exception as exc:
                logger.debug("Watcher loop error: %s", exc)
            await asyncio.sleep(1.0)

    async def _poll_watch_directories(self) -> None:
        waiting = self.db.list_requests(statuses=["manual_browser_action_required"], limit=20)
        if not waiting:
            return
        for watch_dir in self._get_watch_directories():
            if not watch_dir.exists():
                continue
            try:
                entries = list(watch_dir.iterdir())
            except OSError:
                continue
            for p in entries:
                if not p.is_file() or p.suffix.lower() not in IMAGE_EXTENSIONS:
                    continue
                if p.name.endswith((".crdownload", ".part", ".tmp")):
                    continue
                if self.browser_manager.was_recently_captured_by_playwright(p):
                    continue
                key = str(p.resolve())
                try:
                    st = p.stat()
                except OSError:
                    continue
                if key in self._known_watch_files:
                    continue
                if st.st_mtime < self._startup_time - 2.0:
                    self._known_watch_files[key] = st.st_mtime
                    continue
                # Wait briefly to ensure file write is complete
                if time.time() - st.st_mtime < 0.4:
                    continue
                self._known_watch_files[key] = st.st_mtime
                provider_hint = None
                lower_name = p.name.lower()
                if lower_name.startswith("gemini_"):
                    provider_hint = "gemini"
                elif lower_name.startswith("chatgpt_"):
                    provider_hint = "chatgpt"
                rec = self._pick_waiting_browser_request(provider_hint)
                if rec is not None:
                    try:
                        await self.complete_manual_browser_request(
                            rec["request_id"],
                            p,
                            delete_source=(watch_dir == Path(self.config_manager.get().browser_download_watch_dir)),
                        )
                    except Exception as exc:
                        logger.warning("Failed importing watched file %s: %s", p, exc)

    # --- File-Based Handoff Fallback (for Antigravity / external scripts) ---

    def _write_handoff_outbox(self, record: dict[str, Any]) -> None:
        if not self.config_manager.get().file_handoff_enabled:
            return
        outbox = get_handoff_dir() / "outbox"
        outbox.mkdir(parents=True, exist_ok=True)
        out_file = outbox / f"{record['request_id']}.json"
        payload = {
            "request_id": record["request_id"],
            "status": record["status"],
            "provider": record["provider"],
            "image_path": record.get("final_image_path"),
            "error_message": record.get("error_message"),
            "updated_at": record.get("updated_at"),
        }
        tmp = out_file.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(tmp, out_file)

    async def _poll_file_handoff_inbox(self) -> None:
        if not self.config_manager.get().file_handoff_enabled:
            return
        inbox = get_handoff_dir() / "inbox"
        processed = get_handoff_dir() / "processed"
        inbox.mkdir(parents=True, exist_ok=True)
        processed.mkdir(parents=True, exist_ok=True)
        for item in list(inbox.glob("*.json")):
            try:
                data = json.loads(item.read_text(encoding="utf-8"))
                rec, _ = self.submit_request(
                    prompt=data["prompt"],
                    provider=data.get("provider"),
                    aspect_ratio=data.get("aspect_ratio", "1:1"),
                    resolution=data.get("resolution"),
                    model=data.get("model"),
                    destination=data.get("destination"),
                    preferred_filename=data.get("filename"),
                    requesting_agent=data.get("agent", "file_handoff"),
                    idempotency_key=data.get("idempotency_key"),
                    enforce_folder_permissions=True,
                )
                self._write_handoff_outbox(rec)
                os.replace(item, processed / item.name)
            except Exception as exc:
                err_file = processed / f"{item.stem}.error.txt"
                err_file.write_text(str(exc), encoding="utf-8")
                try:
                    os.replace(item, processed / f"{item.stem}.failed.json")
                except OSError:
                    pass

    async def get_all_provider_statuses(self) -> list[ProviderStatusInfo]:
        results: list[ProviderStatusInfo] = []
        for prov in self.providers.values():
            results.append(await prov.get_status())
        return results
