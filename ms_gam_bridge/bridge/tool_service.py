"""Shared service implementing all 10 required AI agent tools."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

from ms_gam_bridge.bridge.schemas import record_to_status_dict
from ms_gam_bridge.core.database import ACTIVE_QUEUE_STATUSES
from ms_gam_bridge.core.file_manager import FolderPermissionError
from ms_gam_bridge.engine.queue_engine import ImageGenerationEngine, normalize_provider_name


class AgentToolService:
    """Implements the 10 standardized agent tools with validation and telemetry."""

    def __init__(self, engine: ImageGenerationEngine) -> None:
        self.engine = engine

    def _record_call(self, agent_name: str, transport: str, tool_name: str) -> None:
        try:
            self.engine.db.record_agent_activity(
                agent_name=agent_name or "external_agent",
                transport=transport,
                tool_name=tool_name,
            )
        except Exception:
            pass

    def submit_image_request(
        self,
        *,
        prompt: str,
        provider: str = "gemini",
        aspect_ratio: str = "1:1",
        resolution: str | None = None,
        model: str | None = None,
        destination: str | None = None,
        filename: str | None = None,
        approval_required: bool = True,  # Always enforced regardless of input
        agent_name: str = "external_agent",
        idempotency_key: str | None = None,
        transport: str = "mcp",
    ) -> dict[str, Any]:
        self._record_call(agent_name, transport, "submit_image_request")
        _ = approval_required  # Mandatory approval cannot be disabled by external agents.
        try:
            rec, is_dup = self.engine.submit_request(
                prompt=prompt,
                provider=provider,
                aspect_ratio=aspect_ratio,
                resolution=resolution,
                model=model,
                destination=destination,
                preferred_filename=filename,
                requesting_agent=agent_name,
                idempotency_key=idempotency_key,
                enforce_folder_permissions=True,
            )
        except (ValueError, FolderPermissionError) as exc:
            return {
                "error": str(exc),
                "status": "rejected_validation",
                "approved_folders": self.engine.config_manager.get().approved_folders,
            }

        msg = (
            f"Duplicate request matched existing job {rec['request_id']} ({rec['status']})."
            if is_dup
            else "Request queued and awaiting mandatory user approval in MS GAM Image Generator Bridge."
        )
        return {
            "request_id": rec["request_id"],
            "status": rec["status"],
            "provider": rec["provider"],
            "model": rec.get("model"),
            "destination_dir": rec["destination_dir"],
            "approval_required": True,
            "duplicate_prevented": is_dup,
            "message": msg,
        }

    def get_request_status(
        self,
        request_id: str,
        *,
        agent_name: str = "external_agent",
        transport: str = "mcp",
    ) -> dict[str, Any]:
        self._record_call(agent_name, transport, "get_request_status")
        rec = self.engine.db.get_request(request_id.strip())
        if not rec:
            return {"error": f"Request '{request_id}' not found.", "request_id": request_id}
        return record_to_status_dict(rec)

    def get_pending_requests(
        self,
        *,
        agent_name: str = "external_agent",
        transport: str = "mcp",
    ) -> dict[str, Any]:
        self._record_call(agent_name, transport, "get_pending_requests")
        rows = self.engine.db.list_requests(
            statuses=sorted(ACTIVE_QUEUE_STATUSES),
            limit=100,
        )
        return {
            "count": len(rows),
            "requests": [record_to_status_dict(r) for r in rows],
        }

    def get_image_preview(
        self,
        request_id: str,
        include_base64: bool = False,
        *,
        agent_name: str = "external_agent",
        transport: str = "mcp",
    ) -> dict[str, Any]:
        self._record_call(agent_name, transport, "get_image_preview")
        rec = self.engine.db.get_request(request_id.strip())
        if not rec:
            return {"error": f"Request '{request_id}' not found.", "request_id": request_id}
        if rec["status"] != "completed":
            return {
                "request_id": rec["request_id"],
                "status": rec["status"],
                "preview_available": False,
                "status_message": rec.get("status_message"),
                "error_message": rec.get("error_message"),
            }
        thumb = rec.get("preview_thumbnail_path")
        payload: dict[str, Any] = {
            "request_id": rec["request_id"],
            "status": rec["status"],
            "preview_available": bool(thumb and Path(thumb).exists()),
            "preview_thumbnail_path": thumb,
            "image_path": rec.get("final_image_path"),
            "width": rec.get("image_width"),
            "height": rec.get("image_height"),
            "image_format": rec.get("image_format"),
            "file_size_bytes": rec.get("file_size_bytes"),
        }
        if include_base64 and thumb and Path(thumb).exists():
            raw = Path(thumb).read_bytes()
            payload["thumbnail_mime_type"] = "image/png"
            payload["thumbnail_base64"] = base64.b64encode(raw).decode("ascii")
        return payload

    def get_completed_image_path(
        self,
        request_id: str,
        *,
        agent_name: str = "external_agent",
        transport: str = "mcp",
    ) -> dict[str, Any]:
        self._record_call(agent_name, transport, "get_completed_image_path")
        rec = self.engine.db.get_request(request_id.strip())
        if not rec:
            return {"error": f"Request '{request_id}' not found.", "request_id": request_id}
        if rec["status"] == "completed":
            return {
                "request_id": rec["request_id"],
                "status": "completed",
                "image_path": rec.get("final_image_path"),
            }
        return {
            "request_id": rec["request_id"],
            "status": rec["status"],
            "image_path": None,
            "status_message": rec.get("status_message"),
            "error_message": rec.get("error_message"),
        }

    async def list_available_providers(
        self,
        *,
        agent_name: str = "external_agent",
        transport: str = "mcp",
    ) -> dict[str, Any]:
        self._record_call(agent_name, transport, "list_available_providers")
        statuses = await self.engine.get_all_provider_statuses()
        return {
            "providers": [
                {
                    "provider": s.provider_id,
                    "display_name": s.display_name,
                    "mode": s.mode,
                    "connected": s.connected,
                    "active_model": s.active_model,
                    "status_detail": s.status_detail,
                }
                for s in statuses
            ]
        }

    def list_available_models(
        self,
        provider: str | None = None,
        *,
        agent_name: str = "external_agent",
        transport: str = "mcp",
    ) -> dict[str, Any]:
        self._record_call(agent_name, transport, "list_available_models")
        if provider:
            try:
                prov_id = normalize_provider_name(provider)
            except ValueError as exc:
                return {"error": str(exc)}
            prov = self.engine.providers[prov_id]
            return {
                "provider": prov_id,
                "mode": prov.get_mode(),
                "models": [m.to_dict() for m in prov.list_models()],
            }
        return {
            "models_by_provider": {
                pid: [m.to_dict() for m in p.list_models()]
                for pid, p in self.engine.providers.items()
            }
        }

    async def get_provider_status(
        self,
        provider: str | None = None,
        *,
        agent_name: str = "external_agent",
        transport: str = "mcp",
    ) -> dict[str, Any]:
        self._record_call(agent_name, transport, "get_provider_status")
        if provider:
            try:
                prov_id = normalize_provider_name(provider)
            except ValueError as exc:
                return {"error": str(exc)}
            status = await self.engine.providers[prov_id].get_status()
            return status.to_dict()
        statuses = await self.engine.get_all_provider_statuses()
        return {"providers": [s.to_dict() for s in statuses]}

    def cancel_image_request(
        self,
        request_id: str,
        *,
        agent_name: str = "external_agent",
        transport: str = "mcp",
    ) -> dict[str, Any]:
        self._record_call(agent_name, transport, "cancel_image_request")
        try:
            rec = self.engine.cancel_request(request_id.strip(), actor=agent_name)
        except KeyError as exc:
            return {"error": str(exc), "request_id": request_id}
        return {
            "request_id": rec["request_id"],
            "status": rec["status"],
            "status_message": rec.get("status_message"),
        }

    def get_generation_history(
        self,
        *,
        limit: int = 50,
        status: str | None = None,
        provider: str | None = None,
        agent_name: str = "external_agent",
        transport: str = "mcp",
    ) -> dict[str, Any]:
        self._record_call(agent_name, transport, "get_generation_history")
        bounded = max(1, min(int(limit), 200))
        statuses = [status] if status else None
        prov = None
        if provider:
            try:
                prov = normalize_provider_name(provider)
            except ValueError as exc:
                return {"error": str(exc)}
        rows = self.engine.db.list_requests(statuses=statuses, provider=prov, limit=bounded)
        return {
            "count": len(rows),
            "history": [record_to_status_dict(r) for r in rows],
        }
