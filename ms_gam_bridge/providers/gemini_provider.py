"""Provider A: Google Gemini connector (Persistent Browser Profile + Official Gemini API)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from ms_gam_bridge.core.config import ConfigManager
from ms_gam_bridge.core.security import CredentialStore, redact_secrets
from ms_gam_bridge.providers.base import (
    BaseImageProvider,
    GenerationOutcome,
    ProviderModelInfo,
    ProviderStatusInfo,
    ProviderUnavailableError,
)
from ms_gam_bridge.providers.browser_manager import PersistentBrowserManager

logger = logging.getLogger(__name__)

GEMINI_LIMITATION_NOTICE = (
    "Google's consumer gemini.google.com web interface does not expose an official "
    "unattended automation API. In Account Browser Profile mode, MS GAM opens your "
    "persistent signed-in Google profile, stages your approved prompt, and automatically "
    "captures & verifies downloaded images into your target folder. For 100% unattended "
    "post-approval generation, switch Gemini Mode to Official Gemini API with an AI Studio key."
)

GEMINI_BROWSER_MODELS = [
    ProviderModelInfo(
        id="gemini-web-image",
        label="Gemini Web Image (Google Account Browser)",
        mode="browser_profile",
        supported_aspect_ratios=["1:1", "16:9", "9:16", "4:3", "3:4"],
        supported_resolutions=["auto"],
        notes="Uses your signed-in gemini.google.com browser profile with automatic download capture.",
    ),
]

GEMINI_API_MODELS = [
    ProviderModelInfo(
        id="imagen-3.0-generate-002",
        label="Imagen 3 (Official Gemini API)",
        mode="official_api",
        supported_aspect_ratios=["1:1", "3:4", "4:3", "9:16", "16:9"],
        supported_resolutions=["1K"],
        notes="Official Google Imagen 3 via google-genai SDK.",
    ),
    ProviderModelInfo(
        id="imagen-4.0-generate-001",
        label="Imagen 4 (Official Gemini API)",
        mode="official_api",
        supported_aspect_ratios=["1:1", "3:4", "4:3", "9:16", "16:9"],
        supported_resolutions=["1K", "2K"],
        notes="Official Google Imagen 4 via google-genai SDK.",
    ),
    ProviderModelInfo(
        id="gemini-2.5-flash-image",
        label="Gemini 2.5 Flash Image (Official Gemini API)",
        mode="official_api",
        supported_aspect_ratios=["1:1", "3:4", "4:3", "9:16", "16:9"],
        supported_resolutions=["auto"],
        notes="Native multimodal image generation via Gemini 2.5 Flash Image.",
    ),
    ProviderModelInfo(
        id="gemini-2.0-flash-exp-image-generation",
        label="Gemini 2.0 Flash Exp Image (Official Gemini API)",
        mode="official_api",
        supported_aspect_ratios=["1:1", "3:4", "4:3", "9:16", "16:9"],
        supported_resolutions=["auto"],
        notes="Fallback official experimental image generation model.",
    ),
]


class GeminiProvider(BaseImageProvider):
    provider_id = "gemini"
    display_name = "Google Gemini"

    def __init__(
        self,
        config_manager: ConfigManager,
        credential_store: CredentialStore,
        browser_manager: PersistentBrowserManager,
    ) -> None:
        self._config = config_manager
        self._credentials = credential_store
        self._browser = browser_manager

    def get_mode(self) -> str:
        return self._config.get().gemini_mode

    def list_models(self) -> list[ProviderModelInfo]:
        if self.get_mode() == "official_api":
            return list(GEMINI_API_MODELS) + list(GEMINI_BROWSER_MODELS)
        return list(GEMINI_BROWSER_MODELS) + list(GEMINI_API_MODELS)

    async def get_status(self) -> ProviderStatusInfo:
        cfg = self._config.get()
        mode = cfg.gemini_mode
        if mode == "official_api":
            has_key = self._credentials.has_secret("gemini_api_key")
            return ProviderStatusInfo(
                provider_id=self.provider_id,
                display_name=self.display_name,
                mode=mode,
                connected=has_key,
                authenticated_summary="Gemini API Key stored in Windows Credential Manager" if has_key else "No Gemini API Key configured",
                status_detail="Ready for automated post-approval generation via Official Gemini API." if has_key else "Add your Google AI Studio / Gemini API key in Image Providers.",
                limitation_notice=GEMINI_LIMITATION_NOTICE,
                active_model=cfg.gemini_api_model,
                available_models=self.list_models(),
            )

        signed_in, detail = self._browser.is_likely_signed_in("gemini")
        return ProviderStatusInfo(
            provider_id=self.provider_id,
            display_name=self.display_name,
            mode=mode,
            connected=signed_in,
            authenticated_summary="Google Persistent Browser Profile" if signed_in else "Browser sign-in needed",
            status_detail=detail,
            limitation_notice=GEMINI_LIMITATION_NOTICE,
            active_model=cfg.gemini_default_model,
            available_models=self.list_models(),
        )

    async def open_browser_profile(self) -> tuple[bool, str]:
        return await self._browser.open_or_focus("gemini")

    def _generate_via_official_api_sync(
        self,
        *,
        api_key: str,
        model: str,
        prompt: str,
        aspect_ratio: str,
        resolution: str | None,
    ) -> bytes:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        allowed_ratios = {"1:1", "3:4", "4:3", "9:16", "16:9"}
        ratio = aspect_ratio if aspect_ratio in allowed_ratios else "1:1"

        if model.startswith("imagen-"):
            cfg_kwargs: dict[str, Any] = {
                "number_of_images": 1,
                "aspect_ratio": ratio,
                "output_mime_type": "image/png",
            }
            if resolution and resolution.upper() in {"1K", "2K"} and "4.0" in model:
                cfg_kwargs["image_size"] = resolution.upper()
            result = client.models.generate_images(
                model=model,
                prompt=prompt,
                config=types.GenerateImagesConfig(**cfg_kwargs),
            )
            generated = getattr(result, "generated_images", None) or []
            if not generated:
                raise ProviderUnavailableError(
                    "Gemini Imagen returned no images (check safety filters or prompt)."
                )
            img_obj = generated[0].image
            img_bytes = getattr(img_obj, "image_bytes", None)
            if not img_bytes:
                raise ProviderUnavailableError("Gemini Imagen response did not contain image bytes.")
            return bytes(img_bytes)

        # Native Gemini multimodal image generation model
        prompt_with_ratio = prompt
        if aspect_ratio and aspect_ratio not in prompt:
            prompt_with_ratio = f"{prompt} (Aspect ratio: {aspect_ratio})"
        response = client.models.generate_content(
            model=model,
            contents=prompt_with_ratio,
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE", "TEXT"],
            ),
        )
        for cand in getattr(response, "candidates", []) or []:
            content = getattr(cand, "content", None)
            for part in getattr(content, "parts", []) or []:
                inline = getattr(part, "inline_data", None)
                if inline and getattr(inline, "data", None):
                    return bytes(inline.data)
        raise ProviderUnavailableError(
            "Gemini image model did not return an image part in response."
        )

    async def generate(self, request_record: dict[str, Any]) -> GenerationOutcome:
        cfg = self._config.get()
        mode = cfg.gemini_mode
        model = request_record.get("model") or (
            cfg.gemini_api_model if mode == "official_api" else cfg.gemini_default_model
        )

        # If model explicitly targets an official API model and key exists, allow API execution.
        use_api = mode == "official_api" or (
            model.startswith(("imagen-", "gemini-2.")) and self._credentials.has_secret("gemini_api_key")
        )

        if not use_api:
            try:
                raw = await self._browser.auto_generate("gemini", str(request_record["prompt"]))
                return GenerationOutcome(
                    kind="image_bytes", image_bytes=raw,
                    message="Generated automatically via gemini account browser.",
                )
            except Exception as exc:  # fall back to manual handoff
                logger.warning("Auto browser generation failed for gemini: %s", exc)
            ok, msg = await self._browser.open_or_focus("gemini")
            if not ok:
                raise ProviderUnavailableError(msg, retryable=True)
            return GenerationOutcome(
                kind="manual_browser_action_required",
                message=(
                    "Gemini Account Browser opened. Submit the approved prompt in Gemini and "
                    "click Download — MS GAM will capture and save the image automatically."
                ),
            )

        api_key = self._credentials.get_secret("gemini_api_key")
        if not api_key:
            raise ProviderUnavailableError(
                "Gemini Official API mode is active, but no Gemini API key is saved in Windows Credential Manager.",
                retryable=False,
            )

        api_model = model if model.startswith(("imagen-", "gemini-2.")) else cfg.gemini_api_model
        try:
            raw_bytes = await asyncio.to_thread(
                self._generate_via_official_api_sync,
                api_key=api_key,
                model=api_model,
                prompt=str(request_record["prompt"]),
                aspect_ratio=str(request_record.get("aspect_ratio") or "1:1"),
                resolution=request_record.get("resolution"),
            )
            return GenerationOutcome(
                kind="image_bytes",
                image_bytes=raw_bytes,
                message=f"Generated via Official Gemini API ({api_model}).",
            )
        except ProviderUnavailableError:
            raise
        except Exception as exc:
            err = redact_secrets(str(exc))
            retryable = any(k in err.lower() for k in ("429", "rate", "timeout", "unavailable", "503"))
            raise ProviderUnavailableError(f"Gemini API error: {err}", retryable=retryable) from exc
