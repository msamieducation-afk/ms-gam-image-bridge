"""Pydantic schemas for local bridge API and MCP agent tool contracts."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class SubmitImageRequestInput(BaseModel):
    prompt: str = Field(..., min_length=1, description="Detailed image generation prompt.")
    provider: str = Field(
        default="gemini",
        description="Target image provider: 'gemini' or 'chatgpt'.",
    )
    aspect_ratio: str = Field(
        default="1:1",
        description="Requested aspect ratio, e.g. '1:1', '16:9', '9:16', '4:3', '3:4'.",
    )
    resolution: str | None = Field(
        default=None,
        description="Optional resolution or quality preset where supported by the provider.",
    )
    model: str | None = Field(
        default=None,
        description="Optional provider-specific model ID.",
    )
    destination: str | None = Field(
        default=None,
        description="Destination folder path on Windows PC within approved folders.",
    )
    filename: str | None = Field(
        default=None,
        description="Optional preferred base filename without extension (e.g. 'SCENE_001').",
    )
    approval_required: bool = Field(
        default=True,
        description="Mandatory user approval gate (always enforced regardless of value).",
    )
    agent_name: str = Field(
        default="external_agent",
        description="Requesting agent identifier (e.g. 'claude_code' or 'antigravity').",
    )
    idempotency_key: str | None = Field(
        default=None,
        description="Optional idempotency key to prevent duplicate generation.",
    )


class SubmitImageRequestResponse(BaseModel):
    request_id: str
    status: str
    provider: str
    model: str | None = None
    destination_dir: str
    approval_required: bool = True
    duplicate_prevented: bool = False
    message: str


class RequestStatusResponse(BaseModel):
    request_id: str
    status: str
    requesting_agent: str
    provider: str
    provider_mode: str
    model: str | None = None
    prompt: str
    aspect_ratio: str
    resolution: str | None = None
    destination_dir: str
    image_path: str | None = None
    preview_thumbnail_path: str | None = None
    image_width: int | None = None
    image_height: int | None = None
    image_format: str | None = None
    file_size_bytes: int | None = None
    progress_percent: int = 0
    status_message: str | None = None
    error_message: str | None = None
    created_at: str
    updated_at: str
    approved_at: str | None = None
    completed_at: str | None = None


class CompletedImagePathResponse(BaseModel):
    request_id: str
    status: str
    image_path: str | None = None
    error_message: str | None = None
    status_message: str | None = None


class EditPromptInput(BaseModel):
    prompt: str = Field(..., min_length=1)


class ChangeProviderInput(BaseModel):
    provider: str
    model: str | None = None


class ChangeFolderInput(BaseModel):
    destination: str = Field(..., min_length=1)
    add_to_approved: bool = True


class RejectInput(BaseModel):
    reason: str = "Rejected by user."


def record_to_status_dict(rec: dict[str, Any]) -> dict[str, Any]:
    return {
        "request_id": rec["request_id"],
        "status": rec["status"],
        "requesting_agent": rec["requesting_agent"],
        "provider": rec["provider"],
        "provider_mode": rec["provider_mode"],
        "model": rec.get("model"),
        "prompt": rec["prompt"],
        "aspect_ratio": rec["aspect_ratio"],
        "resolution": rec.get("resolution"),
        "destination_dir": rec["destination_dir"],
        "image_path": rec.get("final_image_path"),
        "preview_thumbnail_path": rec.get("preview_thumbnail_path"),
        "image_width": rec.get("image_width"),
        "image_height": rec.get("image_height"),
        "image_format": rec.get("image_format"),
        "file_size_bytes": rec.get("file_size_bytes"),
        "progress_percent": int(rec.get("progress_percent") or 0),
        "status_message": rec.get("status_message"),
        "error_message": rec.get("error_message"),
        "created_at": rec["created_at"],
        "updated_at": rec["updated_at"],
        "approved_at": rec.get("approved_at"),
        "completed_at": rec.get("completed_at"),
    }
