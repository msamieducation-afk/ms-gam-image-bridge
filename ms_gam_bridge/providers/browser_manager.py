"""Persistent user-controlled Playwright browser profile manager.

Security guarantees:
- Uses dedicated user-data-dir profiles under %LOCALAPPDATA%/MS_GAM_Image_Bridge/profiles.
- Never collects raw passwords or extracts browser cookies.
- Never attempts to solve or bypass CAPTCHAs, Cloudflare Turnstile, or login gates.
- Uses Playwright's official download listener so user-initiated downloads in the
  provider UI are captured into the staging folder automatically.
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import time
from pathlib import Path
from typing import Awaitable, Callable

from playwright.async_api import BrowserContext, Download, Page, Playwright, async_playwright

from ms_gam_bridge.app_info import get_profiles_dir, get_staging_downloads_dir
from ms_gam_bridge.core.config import ConfigManager

logger = logging.getLogger(__name__)

PROVIDER_URLS = {
    "gemini": "https://gemini.google.com/app",
    "chatgpt": "https://chatgpt.com/",
}

PROVIDER_AUTH_INDICATORS = {
    "gemini": ("accounts.google.com", "servicelogin"),
    "chatgpt": ("auth.openai.com", "login.openai.com"),
}

DownloadCapturedCallback = Callable[[str, Path], Awaitable[None]]


class PersistentBrowserManager:
    """Manages persistent browser contexts and automatic download capture per provider."""

    def __init__(self, config_manager: ConfigManager) -> None:
        self._config_manager = config_manager
        self._playwright: Playwright | None = None
        self._contexts: dict[str, BrowserContext] = {}
        self._pages: dict[str, Page] = {}
        self._locks: dict[str, asyncio.Lock] = {
            "gemini": asyncio.Lock(),
            "chatgpt": asyncio.Lock(),
        }
        self._download_callback: DownloadCapturedCallback | None = None
        self._recent_captures: dict[str, float] = {}

    def set_download_callback(self, callback: DownloadCapturedCallback) -> None:
        self._download_callback = callback

    @staticmethod
    def profile_dir(provider: str) -> Path:
        p = get_profiles_dir() / provider
        p.mkdir(parents=True, exist_ok=True)
        return p

    def has_initialized_profile(self, provider: str) -> bool:
        pdir = self.profile_dir(provider)
        return (pdir / "Default" / "Preferences").exists() or (pdir / "Local State").exists()

    def is_browser_open(self, provider: str) -> bool:
        ctx = self._contexts.get(provider)
        if ctx is None:
            return False
        try:
            return len(ctx.pages) >= 0
        except Exception:
            self._contexts.pop(provider, None)
            self._pages.pop(provider, None)
            return False

    def current_url(self, provider: str) -> str | None:
        page = self._pages.get(provider)
        if page is None:
            return None
        try:
            if not page.is_closed():
                return page.url
        except Exception:
            pass
        return None

    def is_likely_signed_in(self, provider: str) -> tuple[bool, str]:
        url = self.current_url(provider)
        if url:
            lowered = url.lower()
            auth_markers = PROVIDER_AUTH_INDICATORS.get(provider, ())
            if any(m in lowered for m in auth_markers):
                return False, f"Browser open at sign-in screen ({url.split('?')[0]}). Please complete sign-in."
            if provider == "gemini" and "gemini.google.com" in lowered:
                return True, "Gemini browser profile active at gemini.google.com"
            if provider == "chatgpt" and ("chatgpt.com" in lowered or "chat.openai.com" in lowered):
                return True, "ChatGPT browser profile active at chatgpt.com"
            return True, f"Browser profile active ({url.split('?')[0]})"

        if self.has_initialized_profile(provider):
            return True, "Persistent browser profile initialized (click Open Browser to verify or sign in)"
        return False, "Browser profile not yet initialized. Click 'Open Sign-In Browser' to connect your account."

    def _resolve_browser_launch_options(self) -> dict[str, object]:
        cfg = self._config_manager.get()
        choice = cfg.browser_channel
        candidates: list[str | None]
        if choice == "chrome":
            candidates = ["chrome", "msedge", None]
        elif choice == "msedge":
            candidates = ["msedge", "chrome", None]
        elif choice == "chromium":
            candidates = [None]
        else:
            candidates = ["chrome", "msedge", None]

        edge_exe = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
        chrome_exe = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")

        for ch in candidates:
            if ch == "chrome" and (chrome_exe.exists() or shutil.which("chrome")):
                return {"channel": "chrome"}
            if ch == "msedge" and (edge_exe.exists() or shutil.which("msedge")):
                return {"channel": "msedge"}
            if ch is None:
                return {}
        return {}

    async def _ensure_playwright(self) -> Playwright:
        if self._playwright is None:
            self._playwright = await async_playwright().start()
        return self._playwright

    async def _handle_download(self, provider: str, download: Download) -> None:
        staging_dir = Path(self._config_manager.get().browser_download_watch_dir or get_staging_downloads_dir())
        staging_dir.mkdir(parents=True, exist_ok=True)
        suggested = download.suggested_filename or f"{provider}_{int(time.time())}.png"
        safe_name = f"{provider}_{int(time.time() * 1000)}_{Path(suggested).name}"
        target = staging_dir / safe_name
        try:
            await download.save_as(str(target))
            logger.info("Captured browser download for %s: %s", provider, target)
            self._recent_captures[str(target.resolve())] = time.monotonic()
            if self._download_callback is not None:
                await self._download_callback(provider, target)
        except Exception as exc:
            logger.warning("Failed to capture browser download for %s: %s", provider, exc)

    def was_recently_captured_by_playwright(self, file_path: Path, max_age_sec: float = 15.0) -> bool:
        key = str(file_path.resolve(strict=False))
        ts = self._recent_captures.get(key)
        if ts is None:
            return False
        if (time.monotonic() - ts) <= max_age_sec:
            return True
        self._recent_captures.pop(key, None)
        return False

    def _attach_page_listeners(self, provider: str, page: Page) -> None:
        def _on_download(dl: Download) -> None:
            asyncio.create_task(self._handle_download(provider, dl))

        page.on("download", _on_download)

    async def open_or_focus(self, provider: str, url: str | None = None) -> tuple[bool, str]:
        if provider not in PROVIDER_URLS:
            return False, f"Unknown browser provider: {provider}"

        target_url = url or PROVIDER_URLS[provider]
        lock = self._locks.setdefault(provider, asyncio.Lock())
        async with lock:
            try:
                pw = await self._ensure_playwright()
                ctx = self._contexts.get(provider)
                if ctx is not None:
                    try:
                        # Check if context is still alive
                        _ = ctx.pages
                    except Exception:
                        ctx = None
                        self._contexts.pop(provider, None)
                        self._pages.pop(provider, None)

                if ctx is None:
                    staging_dir = Path(
                        self._config_manager.get().browser_download_watch_dir
                        or get_staging_downloads_dir()
                    )
                    staging_dir.mkdir(parents=True, exist_ok=True)
                    launch_opts = self._resolve_browser_launch_options()
                    ctx = await pw.chromium.launch_persistent_context(
                        user_data_dir=str(self.profile_dir(provider)),
                        headless=False,
                        accept_downloads=True,
                        downloads_path=str(staging_dir),
                        args=[
                            "--no-first-run",
                            "--no-default-browser-check",
                        ],
                        **launch_opts,
                    )
                    self._contexts[provider] = ctx
                    ctx.on("close", lambda *_: (self._contexts.pop(provider, None), self._pages.pop(provider, None)))
                    ctx.on(
                        "page",
                        lambda p: self._attach_page_listeners(provider, p),
                    )
                    for existing_page in ctx.pages:
                        self._attach_page_listeners(provider, existing_page)

                page = self._pages.get(provider)
                if page is None or page.is_closed():
                    page = ctx.pages[0] if ctx.pages else await ctx.new_page()
                    self._pages[provider] = page

                current = page.url or ""
                if not current.startswith(target_url) and current in ("", "about:blank"):
                    await page.goto(target_url, wait_until="domcontentloaded", timeout=30000)
                await page.bring_to_front()
                return True, f"Opened {provider} persistent browser profile at {target_url}."
            except Exception as exc:
                logger.warning("Could not open browser profile for %s: %s", provider, exc)
                return False, (
                    f"Could not launch Playwright browser for {provider}: {exc}. "
                    "Ensure Chrome/Edge is installed or run 'playwright install chromium'."
                )

    async def reset_profile(self, provider: str) -> tuple[bool, str]:
        await self.close_provider(provider)
        pdir = self.profile_dir(provider)
        try:
            if pdir.exists():
                shutil.rmtree(pdir, ignore_errors=True)
            pdir.mkdir(parents=True, exist_ok=True)
            return True, f"Cleared persistent browser profile for {provider}."
        except OSError as exc:
            return False, f"Failed to reset {provider} profile: {exc}"

    async def close_provider(self, provider: str) -> None:
        ctx = self._contexts.pop(provider, None)
        self._pages.pop(provider, None)
        if ctx is not None:
            try:
                await ctx.close()
            except Exception:
                pass

    async def shutdown(self) -> None:
        for provider in list(self._contexts.keys()):
            await self.close_provider(provider)
        if self._playwright is not None:
            try:
                await self._playwright.stop()
            except Exception:
                pass
            self._playwright = None

    # ---- Automatic prompt submission + image capture (browser mode, no API) ----
    _INPUT_SELECTORS = {
        "gemini": ["rich-textarea div[contenteditable='true']", "div.ql-editor[contenteditable='true']"],
        "chatgpt": ["#prompt-textarea", "div[contenteditable='true']"],
    }
    _NEW_CHAT_URLS = {"gemini": "https://gemini.google.com/app", "chatgpt": "https://chatgpt.com/"}

    _BIG_IMAGES_JS = """() => Array.from(document.querySelectorAll('main img, img'))
        .filter(i => i.complete && i.naturalWidth >= 400 && i.naturalHeight >= 400)
        .map(i => i.currentSrc || i.src)"""

    async def auto_generate(self, provider: str, prompt: str, timeout_sec: float = 300.0) -> bytes:
        """Type the prompt into the signed-in web UI, wait for the image, return its bytes.
        Serialized per provider so batch prompts go one after another in the same tab."""
        gen_locks = self.__dict__.setdefault("_gen_locks", {})
        async with gen_locks.setdefault(provider, asyncio.Lock()):
            return await self._auto_generate_impl(provider, prompt, timeout_sec)

    async def _auto_generate_impl(self, provider: str, prompt: str, timeout_sec: float) -> bytes:
        import base64

        ok, msg = await self.open_or_focus(provider)
        if not ok:
            raise RuntimeError(msg)
        page = self._pages[provider]
        await page.goto(self._NEW_CHAT_URLS[provider], wait_until="domcontentloaded", timeout=60000)
        signed_in, reason = self.is_likely_signed_in(provider)
        if not signed_in:
            raise RuntimeError(f"Not signed in to {provider}: {reason}")

        box = None
        for sel in self._INPUT_SELECTORS[provider]:
            try:
                box = await page.wait_for_selector(sel, state="visible", timeout=20000)
                break
            except Exception:
                continue
        if box is None:
            raise RuntimeError(f"Could not find the {provider} prompt box (sign in first?).")

        before = set(await page.evaluate(self._BIG_IMAGES_JS))
        text = prompt.strip()
        await box.click()
        await page.keyboard.insert_text(text)
        await asyncio.sleep(0.5)
        await page.keyboard.press("Enter")

        deadline = time.monotonic() + timeout_sec
        last, stable_since = None, 0.0
        err_js = ("() => { const t = (document.body.innerText || '').toLowerCase();"
                  " const k = ['encountering an error', 'something went wrong', 'try again later',"
                  " 'can\\'t create', 'cannot create', 'unable to create', 'too many requests', 'reached your limit', 'usage limit'];"
                  " const last = t.slice(-600); return k.find(x => last.includes(x)) || ''; }")
        while time.monotonic() < deadline:
            await asyncio.sleep(2)
            new = [s for s in await page.evaluate(self._BIG_IMAGES_JS) if s not in before]
            if not new:
                if time.monotonic() - (deadline - timeout_sec) > 8:
                    hit = await page.evaluate(err_js)
                    if hit:
                        raise RuntimeError(f"{provider} replied with an error ({hit}); retrying in a new chat.")
                continue
            src = new[-1]
            if src != last:
                last, stable_since = src, time.monotonic()
            elif time.monotonic() - stable_since >= 6:  # finished rendering
                break
        else:
            raise RuntimeError(f"Timed out waiting for {provider} to produce an image.")

        # 0a) Gemini (2026 UI): Download sits in the image's "More options" menu
        try:
            img = page.locator(f'img[src="{last}"]').first
            await img.hover()
            await asyncio.sleep(0.8)
            more = page.locator("button[aria-label='More options']")
            if await more.count():
                await more.last.click()
                await asyncio.sleep(1.0)
                item = page.locator("[role=menuitem]:has-text('Download'), .cdk-overlay-pane button:has-text('Download')").first
                if await item.count():
                    async with page.expect_download(timeout=90000) as dl_info:
                        await item.click()
                    dl = await dl_info.value
                    p = await dl.path()
                    if p:
                        data = Path(p).read_bytes()
                        if len(data) > 10000:
                            return data
                else:
                    await page.keyboard.press("Escape")
        except Exception as exc:
            logger.info("Menu download failed for %s: %s", provider, exc)

        # 0) click the site's own Download button -> full-resolution original file
        try:
            img = page.locator(f'img[src="{last}"]').first
            await img.hover()
            await asyncio.sleep(0.8)
            btn = page.locator(
                "button[aria-label*='ownload' i], button[data-test-id*='download' i], "
                "button:has(mat-icon[fonticon='download']), a[download]"
            )
            n = await btn.count()
            for i in range(n - 1, -1, -1):
                b = btn.nth(i)
                if not await b.is_visible():
                    continue
                async with page.expect_download(timeout=60000) as dl_info:
                    await b.click()
                dl = await dl_info.value
                p = await dl.path()
                if p:
                    data = Path(p).read_bytes()
                    if len(data) > 10000:
                        return data
                break
        except Exception as exc:
            logger.info("Download-button capture failed for %s: %s", provider, exc)

        # 1) in-page fetch (works for blob:/same-origin), 2) context request with cookies, 3) screenshot
        try:
            b64 = await page.evaluate(
                """async (s) => { const r = await fetch(s); const b = await r.blob();
                   return await new Promise(res => { const f = new FileReader();
                   f.onload = () => res(f.result.split(',')[1]); f.readAsDataURL(b); }); }""",
                last,
            )
            data = base64.b64decode(b64)
            if len(data) > 10000:
                return data
        except Exception:
            pass
        if last.startswith("http"):
            try:
                resp = await page.context.request.get(last)
                if resp.ok:
                    data = await resp.body()
                    if len(data) > 10000:
                        return data
            except Exception:
                pass
        el = page.locator(f'img[src="{last}"]').first
        return await el.screenshot(type="png")
