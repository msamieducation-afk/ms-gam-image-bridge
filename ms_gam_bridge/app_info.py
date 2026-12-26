"""Application metadata, constants, and Windows-friendly path resolution."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "MS GAM Image Generator Bridge"
APP_SHORT_NAME = "MS GAM Bridge"
APP_SLUG = "ms-gam-image-bridge"
APP_VERSION = "1.0.0"
APP_PUBLISHER = "MS GAM"
KEYRING_SERVICE = "MS_GAM_Image_Generator_Bridge"
DEFAULT_BRIDGE_HOST = "127.0.0.1"
DEFAULT_BRIDGE_PORT = 8765


def get_bundle_root() -> Path:
    """Return the root directory for bundled assets (works in dev and PyInstaller)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent


def get_executable_dir() -> Path:
    """Return the directory containing the running executable or entry script."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_data_dir() -> Path:
    """Return the persistent per-user application data directory."""
    override = os.environ.get("MS_GAM_BRIDGE_DATA_DIR", "").strip()
    if override:
        base = Path(override).expanduser()
    elif os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            base = Path(local_app_data) / "MS_GAM_Image_Bridge"
        else:
            base = Path.home() / "AppData" / "Local" / "MS_GAM_Image_Bridge"
    else:
        base = Path.home() / ".local" / "share" / "ms_gam_image_bridge"
    base.mkdir(parents=True, exist_ok=True)
    return base


def get_default_output_dir() -> Path:
    """Return the default approved image destination directory."""
    pictures = Path.home() / "Pictures" / "MS_GAM_Output"
    pictures.mkdir(parents=True, exist_ok=True)
    return pictures


def get_profiles_dir() -> Path:
    path = get_data_dir() / "profiles"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_staging_downloads_dir() -> Path:
    path = get_data_dir() / "downloads_staging"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_handoff_dir() -> Path:
    path = get_data_dir() / "handoff"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_logs_dir() -> Path:
    path = get_data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path
