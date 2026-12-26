"""Provider B: ChatGPT / OpenAI connector (Account Browser Profile + Official OpenAI API fallback)."""

from __future__ import annotations

import base64
import logging
from typing import Any

from openai import AsyncOpenAI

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

CHATGPT_LIMITATION_NOTICE = (
    "ChatGPT account sign-in (chatgpt.com) and OpenAI Platform API keys are separate services; "
    "a ChatGPT Plus/Pro subscription does not grant API billing, and chatgpt.com does not expose "
    "an official unattended automation API. In ChatGPT Account Browser mode, MS GAM opens your "
    "persistent signed-in ChatGPT profile, prepares your approved prompt, and automatically captures "
    "downloaded images. An optional Official OpenAI API connector is available as a fallback."
)

CHATGPT_BROWSER_MODELS = [
    ProviderModelInfo(
        id="chatgpt-web-image",
        label="ChatGPT Web Image (Account Browser Profile)",
        mode="browser_profile",
        supported_aspect_ratios=["1:1", "16:9", "9:16", "3:2", "2:3"],
        supported_resolutions=["auto"],
        notes="Uses your signed-in chatgpt.com browser profile with automatic download capture.",
    ),
]

OPENAI_API_MODELS = [
    ProviderModelInfo(
        id="gpt-image-1",
        label="GPT Image 1 (Official OpenAI API Fallback)",
        mode="official_api",
        supported_aspect_ratios=["1:1", "16:9", "9:16", "3:2", "2:3"],
        supported_resolutions=["low", "medium", "high", "auto"],
        notes="Official OpenAI Images API (requires OpenAI Platform API key).",
    ),
    ProviderModelInfo(
        id="dall-e-3",
        label="DALL-E 3 (Official OpenAI API Fallback)",
        mode="official_api",
        supported_aspect_ratios=["1:1", "16:9", "9:16"],
        supported_resolutions=["standard", "hd"],
        notes="Official OpenAI DALL-E 3 API (requires OpenAI Platform API key).",
    ),
    ProviderModelInfo(
        id="dall-e-2",
        label="DALL-E 2 (Official OpenAI API Fallback)",
        mode="official_api",
        supported_aspect_ratios=["1:1"],
        supported_resolutions=["256x256", "512x512", "1024x1024"],
        notes="Legacy OpenAI DALL-E 2 API.",
    ),
]


def _map_openai_size(model: str, aspect_ratio: str, resolution: str | None) -> str:
    ratio = (aspect_ratio or "1:1").strip()
    if model == "dall-e-2":
        if resolution in {"256x256", "512x512", "1024x1024"}:
            return resolution
        return "1024x1024"
    if model == "dall-e-3":
        if ratio in {"16:9", "3:2"}:
            return "1792x1024"
        if ratio in {"9:16", "2:3"}:
            return "1024x1792"
        return "1024x1024"
    # gpt-image-1
    if ratio in {"16:9", "3:2"}:
        return "1536x1024"
    if ratio in {"9:16", "2:3"}:
        return "1024x1536"
    return "1024x1024"


class OpenAIChatGPTProvider(BaseImageProvider):
    provider_id = "chatgpt"
    display_name = "ChatGPT / OpenAI"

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
        return self._config.get().chatgpt_mode

    def list_models(self) -> list[ProviderModelInfo]:
        if self.get_mode() == "official_api":
            return list(OPENAI_API_MODELS) + list(CHATGPT_BROWSER_MODELS)
        return list(CHATGPT_BROWSER_MODELS) + list(OPENAI_API_MODELS)

    async def get_status(self) -> ProviderStatusInfo:
        cfg = self._config.get()
        mode = cfg.chatgpt_mode
        if mode == "official_api":
            has_key = self._credentials.has_secret("openai_api_key")
            return ProviderStatusInfo(
                provider_id=self.provider_id,
                display_name=self.display_name,
                mode=mode,
                connected=has_key,
                authenticated_summary="OpenAI API Key stored in Windows Credential Manager" if has_key else "No OpenAI API Key configured",
                status_detail="Ready for automated fallback generation via Official OpenAI Images API." if has_key else "Add an OpenAI Platform API key or switch back to ChatGPT Browser Profile mode.",
                limitation_notice=CHATGPT_LIMITATION_NOTICE,
                active_model=cfg.chatgpt_api_model,
                available_models=self.list_models(),
            )

        signed_in, detail = self._browser.is_likely_signed_in("chatgpt")
        return ProviderStatusInfo(
            provider_id=self.provider_id,
            display_name=self.display_name,
            mode=mode,
            connected=signed_in,
            authenticated_summary="ChatGPT Persistent Browser Profile" if signed_in else "Browser sign-in needed",
            status_detail=detail,
            limitation_notice=CHATGPT_LIMITATION_NOTICE,
            active_model=cfg.chatgpt_default_model,
            available_models=self.list_models(),
        )

    async def open_browser_profile(self) -> tuple[bool, str]:
        return await self._browser.open_or_focus("chatgpt")

    async def generate(self, request_record: dict[str, Any]) -> GenerationOutcome:
        cfg = self._config.get()
        mode = cfg.chatgpt_mode
        model = request_record.get("model") or (
            cfg.chatgpt_api_model if mode == "official_api" else cfg.chatgpt_default_model
        )

        use_api = mode == "official_api" or (
            model in {"gpt-image-1", "dall-e-3", "dall-e-2"}
            and self._credentials.has_secret("openai_api_key")
        )

        if not use_api:
            try:
                raw = await self._browser.auto_generate("chatgpt", str(request_record["prompt"]))
                return GenerationOutcome(
                    kind="image_bytes", image_bytes=raw,
                    message="Generated automatically via chatgpt account browser.",
                )
            except Exception as exc:  # fall back to manual handoff
                logger.warning("Auto browser generation failed for chatgpt: %s", exc)
            ok, msg = await self._browser.open_or_focus("chatgpt")
            if not ok:
                raise ProviderUnavailableError(msg, retryable=True)
            return GenerationOutcome(
                kind="manual_browser_action_required",
                message=(
                    "ChatGPT Account Browser opened. Submit the approved prompt in ChatGPT and "
                    "click Download — MS GAM will capture and save the image automatically."
                ),
            )

        api_key = self._credentials.get_secret("openai_api_key")
        if not api_key:
            raise ProviderUnavailableError(
                "Official OpenAI API fallback is active, but no OpenAI API key is saved in Windows Credential Manager.",
                retryable=False,
            )

        api_model = model if model in {"gpt-image-1", "dall-e-3", "dall-e-2"} else cfg.chatgpt_api_model
        size = _map_openai_size(
            api_model,
            str(request_record.get("aspect_ratio") or "1:1"),
            request_record.get("resolution"),
        )
        resolution = str(request_record.get("resolution") or "").lower().strip()

        client = AsyncOpenAI(api_key=api_key)
        kwargs: dict[str, Any] = {
            "model": api_model,
            "prompt": str(request_record["prompt"]),
            "size": size,
            "n": 1,
        }
        if api_model == "gpt-image-1":
            if resolution in {"low", "medium", "high", "auto"}:
                kwargs["quality"] = resolution
            kwargs["output_format"] = "png"
        elif api_model == "dall-e-3":
            if resolution in {"standard", "hd"}:
                kwargs["quality"] = resolution
            kwargs["response_format"] = "b64_json"
        else:
            kwargs["response_format"] = "b64_json"

        try:
            response = await client.images.generate(**kwargs)
            data = getattr(response, "data", None) or []
            if not data:
                raise ProviderUnavailableError("OpenAI Images API returned no image data.")
            first = data[0]
            if getattr(first, "b64_json", None):
                return GenerationOutcome(
                    kind="image_bytes",
                    image_bytes=base64.b64decode(first.b64_json),
                    message=f"Generated via Official OpenAI API ({api_model}).",
                )
            if getattr(first, "url", None):
                return GenerationOutcome(
                    kind="image_url",
                    image_url=str(first.url),
                    message=f"Generated via Official OpenAI API ({api_model}); downloading image.",
                )
            raise ProviderUnavailableError("OpenAI Images API returned neither b64_json nor url.")
        except ProviderUnavailableError:
            raise
        except Exception as exc:
            err = redact_secrets(str(exc))
            retryable = any(k in err.lower() for k in ("429", "rate", "timeout", "503", "502"))
            raise ProviderUnavailableError(f"OpenAI API error: {err}", retryable=retryable) from exc
