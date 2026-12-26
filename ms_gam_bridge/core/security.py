"""Windows Credential Manager integration, local bridge auth token, and secret redaction."""

from __future__ import annotations

import logging
import os
import re
import secrets
import subprocess
from pathlib import Path

import keyring
from keyring.errors import KeyringError

from ms_gam_bridge.app_info import KEYRING_SERVICE, get_data_dir

logger = logging.getLogger(__name__)

SECRET_KEYS = {
    "local_bridge_token",
    "gemini_api_key",
    "openai_api_key",
}


def _restrict_windows_file_acl(path: Path) -> None:
    """Restrict a local file to the current Windows user only."""
    if os.name != "nt":
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return
    username = os.environ.get("USERNAME", "")
    if not username:
        return
    try:
        subprocess.run(
            ["icacls", str(path), "/inheritance:r", "/grant:r", f"{username}:(R,W)"],
            capture_output=True,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:
        pass


class CredentialStore:
    """Stores API keys and local bridge tokens safely in Windows Credential Manager.

    Never stores raw Google/ChatGPT passwords or browser cookies.
    """

    def __init__(self, data_dir: Path | None = None) -> None:
        self._data_dir = data_dir or get_data_dir()
        self._token_file = self._data_dir / "bridge.token"

    def get_secret(self, name: str) -> str | None:
        if name not in SECRET_KEYS:
            raise ValueError(f"Unsupported secret key: {name}")
        try:
            val = keyring.get_password(KEYRING_SERVICE, name)
            if val:
                return val.strip()
        except KeyringError as exc:
            logger.debug("Keyring lookup failed for %s: %s", name, exc)
        except Exception as exc:
            logger.debug("Unexpected keyring error for %s: %s", name, exc)

        if name == "local_bridge_token" and self._token_file.exists():
            try:
                val = self._token_file.read_text(encoding="utf-8").strip()
                if val:
                    return val
            except OSError:
                pass
        return None

    def set_secret(self, name: str, value: str) -> None:
        if name not in SECRET_KEYS:
            raise ValueError(f"Unsupported secret key: {name}")
        cleaned = value.strip()
        if not cleaned:
            self.delete_secret(name)
            return

        keyring_ok = False
        try:
            keyring.set_password(KEYRING_SERVICE, name, cleaned)
            keyring_ok = True
        except Exception as exc:
            logger.warning("Could not store %s in Windows Credential Manager: %s", name, exc)

        if name == "local_bridge_token" or not keyring_ok:
            if name == "local_bridge_token":
                self._data_dir.mkdir(parents=True, exist_ok=True)
                self._token_file.write_text(cleaned, encoding="utf-8")
                _restrict_windows_file_acl(self._token_file)

    def delete_secret(self, name: str) -> None:
        if name not in SECRET_KEYS:
            raise ValueError(f"Unsupported secret key: {name}")
        try:
            keyring.delete_password(KEYRING_SERVICE, name)
        except Exception:
            pass
        if name == "local_bridge_token" and self._token_file.exists():
            try:
                self._token_file.unlink()
            except OSError:
                pass

    def has_secret(self, name: str) -> bool:
        return bool(self.get_secret(name))

    def ensure_bridge_token(self) -> str:
        """Return existing local bridge token or generate a fresh high-entropy token."""
        existing = self.get_secret("local_bridge_token")
        if existing and len(existing) >= 24:
            if not self._token_file.exists():
                try:
                    self._data_dir.mkdir(parents=True, exist_ok=True)
                    self._token_file.write_text(existing, encoding="utf-8")
                    _restrict_windows_file_acl(self._token_file)
                except OSError:
                    pass
            return existing
        token = secrets.token_urlsafe(32)
        self.set_secret("local_bridge_token", token)
        return token

    def rotate_bridge_token(self) -> str:
        token = secrets.token_urlsafe(32)
        self.set_secret("local_bridge_token", token)
        return token


_TOKEN_PATTERNS = [
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]+", re.IGNORECASE),
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    re.compile(r"sk-[A-Za-z0-9\-_]{16,}"),
]


def redact_secrets(text: str) -> str:
    """Redact potential API keys or bearer tokens from logs and error text."""
    result = text
    for pat in _TOKEN_PATTERNS:
        result = pat.sub("[REDACTED]", result)
    return result
