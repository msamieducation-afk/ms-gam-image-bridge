"""Abstract provider definitions, capability descriptors, and outcome structures."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ProviderModelInfo:
    id: str
    label: str
    mode: str  # "browser_profile" or "official_api"
    supported_aspect_ratios: list[str] = field(
        default_factory=lambda: ["1:1", "16:9", "9:16", "4:3", "3:4"]
    )
    supported_resolutions: list[str] = field(
        default_factory=lambda: ["auto", "1K", "2K"]
    )
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "mode": self.mode,
            "supported_aspect_ratios": self.supported_aspect_ratios,
            "supported_resolutions": self.supported_resolutions,
            "notes": self.notes,
        }


@dataclass
class ProviderStatusInfo:
    provider_id: str
    display_name: str
    mode: str
    connected: bool
    authenticated_summary: str
    status_detail: str
    limitation_notice: str
    active_model: str
    available_models: list[ProviderModelInfo] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider_id,
            "display_name": self.display_name,
            "mode": self.mode,
            "connected": self.connected,
            "authenticated_summary": self.authenticated_summary,
            "status_detail": self.status_detail,
            "limitation_notice": self.limitation_notice,
            "active_model": self.active_model,
            "available_models": [m.to_dict() for m in self.available_models],
        }


@dataclass
class GenerationOutcome:
    kind: str  # "image_bytes", "image_url", "manual_browser_action_required"
    message: str
    image_bytes: bytes | None = None
    image_url: str | None = None
    provider_job_ref: str | None = None
    retryable: bool = False


class ProviderUnavailableError(RuntimeError):
    """Raised when a provider is unconfigured, disconnected, or rate-limited."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


class BaseImageProvider(ABC):
    provider_id: str
    display_name: str

    @abstractmethod
    def get_mode(self) -> str:
        """Return active provider mode ('browser_profile' or 'official_api')."""

    @abstractmethod
    def list_models(self) -> list[ProviderModelInfo]:
        """Return models available for the active mode (and fallback mode)."""

    @abstractmethod
    async def get_status(self) -> ProviderStatusInfo:
        """Return current connection/authentication status without leaking secrets."""

    @abstractmethod
    async def open_browser_profile(self) -> tuple[bool, str]:
        """Launch or focus the user-controlled persistent browser profile for login."""

    @abstractmethod
    async def generate(self, request_record: dict[str, Any]) -> GenerationOutcome:
        """Execute or initiate an already-approved image generation request."""
