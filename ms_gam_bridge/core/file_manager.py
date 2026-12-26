"""Safe Windows filesystem manager with configurable approved directories."""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from typing import Iterable


class FolderPermissionError(PermissionError):
    """Raised when a path violates configured approved-folder rules."""


_INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED_WINDOWS_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
}


def _norm(path: Path) -> str:
    return os.path.normcase(str(path.resolve(strict=False)))


def _is_within(child: Path, parent: Path) -> bool:
    try:
        c = Path(_norm(child))
        p = Path(_norm(parent))
        return c == p or c.is_relative_to(p)
    except Exception:
        return False


def _blocked_system_roots() -> list[Path]:
    roots: list[Path] = []
    if os.name == "nt":
        sys_drive = os.environ.get("SystemDrive", "C:") + "\\"
        win_dir = os.environ.get("SystemRoot", os.path.join(sys_drive, "Windows"))
        pf = os.environ.get("ProgramFiles", os.path.join(sys_drive, "Program Files"))
        pf86 = os.environ.get("ProgramFiles(x86)", os.path.join(sys_drive, "Program Files (x86)"))
        pdata = os.environ.get("ProgramData", os.path.join(sys_drive, "ProgramData"))
        appdata = os.environ.get("APPDATA", "")
        localappdata = os.environ.get("LOCALAPPDATA", "")
        for candidate in (win_dir, pf, pf86, pdata):
            if candidate:
                roots.append(Path(candidate))
        if appdata:
            roots.append(Path(appdata))
        if localappdata:
            roots.append(Path(localappdata) / "Microsoft")
            roots.append(Path(localappdata) / "Programs")
    else:
        for candidate in ("/etc", "/usr", "/bin", "/sbin", "/System", "/Windows"):
            roots.append(Path(candidate))
    return roots


class SafeFileManager:
    """Enforces folder permissions, blocks system/traversal paths, and names output files safely."""

    def __init__(
        self,
        approved_folders: Iterable[str],
        allow_only_approved_folders: bool = True,
    ) -> None:
        self.allow_only_approved_folders = allow_only_approved_folders
        self.approved_folders: list[Path] = []
        for folder in approved_folders:
            cleaned = str(folder).strip()
            if cleaned:
                self.approved_folders.append(Path(cleaned).expanduser().resolve(strict=False))

    @staticmethod
    def validate_safe_path_syntax(raw_path: str) -> Path:
        text = str(raw_path or "").strip()
        if not text:
            raise FolderPermissionError("Destination path cannot be empty.")
        if text.startswith("\\\\") or text.startswith("//"):
            raise FolderPermissionError("Network/UNC or device paths are not permitted.")
        if "\x00" in text:
            raise FolderPermissionError("Invalid null byte in destination path.")

        # Reject explicit parent traversal segments before resolution.
        parts = re.split(r"[\\/]+", text)
        if ".." in parts:
            raise FolderPermissionError("Path traversal ('..') is not permitted.")

        p = Path(text).expanduser()
        if not p.is_absolute():
            raise FolderPermissionError(
                f"Destination must be an absolute path: '{raw_path}'"
            )

        resolved = p.resolve(strict=False)

        # Disallow bare drive root such as C:\ or D:\
        if resolved == Path(resolved.anchor):
            raise FolderPermissionError(
                f"Writing directly to drive root '{resolved}' is not permitted."
            )

        # Block sensitive OS/system directories
        for blocked in _blocked_system_roots():
            if _is_within(resolved, blocked):
                raise FolderPermissionError(
                    f"Destination '{resolved}' is inside a protected system directory."
                )

        # Reject symlinked components pointing outside
        cur = resolved
        while cur != cur.parent:
            if cur.exists() and cur.is_symlink():
                raise FolderPermissionError(
                    f"Symbolic link path component '{cur}' is not permitted."
                )
            cur = cur.parent

        return resolved

    def validate_approved_destination(self, raw_path: str, *, enforce_approved_list: bool = True) -> Path:
        resolved = self.validate_safe_path_syntax(raw_path)
        if enforce_approved_list and self.allow_only_approved_folders:
            if not self.approved_folders:
                raise FolderPermissionError(
                    "No approved destination folders are configured. Add one in Settings."
                )
            if not any(_is_within(resolved, root) for root in self.approved_folders):
                approved_str = ", ".join(str(r) for r in self.approved_folders)
                raise FolderPermissionError(
                    f"Destination '{resolved}' is outside approved folders. "
                    f"Approved roots: [{approved_str}]. Add the folder in Settings or use CHANGE FOLDER."
                )
        return resolved

    def can_approve_root(self, raw_path: str) -> Path:
        """Validate a folder that the user wants to add to the approved-folders list."""
        return self.validate_safe_path_syntax(raw_path)

    @staticmethod
    def sanitize_filename(name: str, fallback: str = "image") -> str:
        stem = _INVALID_FILENAME_CHARS.sub("_", name.strip()).strip(" .")
        if not stem:
            stem = fallback
        if stem.upper() in _RESERVED_WINDOWS_NAMES:
            stem = f"{stem}_file"
        return stem[:120]

    def ensure_directory(self, directory: Path) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        # Ensure at least 20 MB free space
        usage = shutil.disk_usage(directory)
        if usage.free < 20 * 1024 * 1024:
            raise OSError(f"Insufficient free disk space in '{directory}'.")
        return directory

    def allocate_unique_filepath(
        self,
        destination_dir: Path,
        request_id: str,
        preferred_filename: str | None = None,
        extension: str = ".png",
    ) -> Path:
        self.ensure_directory(destination_dir)
        ext = extension if extension.startswith(".") else f".{extension}"
        ext = ext.lower()
        if ext not in {".png", ".jpg", ".jpeg", ".webp"}:
            ext = ".png"

        if preferred_filename:
            raw_stem = Path(preferred_filename).stem
            base_name = self.sanitize_filename(raw_stem, fallback=request_id)
        else:
            base_name = self.sanitize_filename(request_id, fallback="IMG")

        candidate = destination_dir / f"{base_name}{ext}"
        if not candidate.exists():
            return candidate

        for idx in range(1, 10000):
            numbered = destination_dir / f"{base_name}_{idx:03d}{ext}"
            if not numbered.exists():
                return numbered
        raise OSError(f"Could not allocate unique filename in '{destination_dir}'.")
