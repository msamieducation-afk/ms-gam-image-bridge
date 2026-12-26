"""Image download, validation, thumbnail creation, and atomic file placement."""

from __future__ import annotations

import os
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

import httpx
from PIL import Image

from ms_gam_bridge.app_info import get_data_dir
from ms_gam_bridge.core.file_manager import SafeFileManager


@dataclass
class VerifiedImageResult:
    final_path: Path
    thumbnail_path: Path
    width: int
    height: int
    image_format: str
    file_size_bytes: int


class DownloadError(RuntimeError):
    """Raised when downloading or validating a generated image fails."""


class DownloadManager:
    """Downloads/imports images, validates integrity with Pillow, and saves atomically."""

    def __init__(self, thumbnails_dir: Path | None = None) -> None:
        self.thumbnails_dir = thumbnails_dir or (get_data_dir() / "thumbnails")
        self.thumbnails_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def verify_image_bytes(raw_bytes: bytes) -> tuple[int, int, str]:
        if not raw_bytes:
            raise DownloadError("Image payload is empty.")
        try:
            with Image.open(BytesIO(raw_bytes)) as img:
                img.verify()
            with Image.open(BytesIO(raw_bytes)) as img2:
                width, height = img2.size
                fmt = (img2.format or "PNG").upper()
        except Exception as exc:
            raise DownloadError(f"Downloaded data is not a valid image: {exc}") from exc

        if width <= 0 or height <= 0:
            raise DownloadError("Downloaded image has invalid zero dimensions.")
        return width, height, fmt

    @staticmethod
    def _ext_for_format(fmt: str) -> str:
        mapping = {
            "PNG": ".png",
            "JPEG": ".jpg",
            "JPG": ".jpg",
            "WEBP": ".webp",
        }
        return mapping.get(fmt.upper(), ".png")

    def _write_thumbnail(self, raw_bytes: bytes, request_id: str) -> Path:
        thumb_path = self.thumbnails_dir / f"{request_id}.png"
        with Image.open(BytesIO(raw_bytes)) as img:
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGBA")
            img.thumbnail((320, 320), Image.Resampling.LANCZOS)
            tmp = thumb_path.with_suffix(".png.tmp")
            img.save(tmp, format="PNG")
            os.replace(tmp, thumb_path)
        return thumb_path

    def save_image_bytes(
        self,
        *,
        raw_bytes: bytes,
        file_manager: SafeFileManager,
        destination_dir: str,
        request_id: str,
        preferred_filename: str | None = None,
        enforce_approved_list: bool = True,
    ) -> VerifiedImageResult:
        width, height, fmt = self.verify_image_bytes(raw_bytes)
        ext = self._ext_for_format(fmt)
        dest_path = file_manager.validate_approved_destination(
            destination_dir, enforce_approved_list=enforce_approved_list
        )
        final_path = file_manager.allocate_unique_filepath(
            destination_dir=dest_path,
            request_id=request_id,
            preferred_filename=preferred_filename,
            extension=ext,
        )
        part_path = final_path.with_suffix(final_path.suffix + ".part")
        part_path.write_bytes(raw_bytes)
        os.replace(part_path, final_path)

        thumb_path = self._write_thumbnail(raw_bytes, request_id)
        return VerifiedImageResult(
            final_path=final_path,
            thumbnail_path=thumb_path,
            width=width,
            height=height,
            image_format=fmt,
            file_size_bytes=final_path.stat().st_size,
        )

    async def download_from_url(
        self,
        *,
        url: str,
        file_manager: SafeFileManager,
        destination_dir: str,
        request_id: str,
        preferred_filename: str | None = None,
        headers: dict[str, str] | None = None,
        enforce_approved_list: bool = True,
    ) -> VerifiedImageResult:
        async with httpx.AsyncClient(timeout=120.0, follow_redirects=True) as client:
            resp = await client.get(url, headers=headers or {})
            resp.raise_for_status()
            raw_bytes = resp.content
        return self.save_image_bytes(
            raw_bytes=raw_bytes,
            file_manager=file_manager,
            destination_dir=destination_dir,
            request_id=request_id,
            preferred_filename=preferred_filename,
            enforce_approved_list=enforce_approved_list,
        )

    def import_local_file(
        self,
        *,
        source_file: Path,
        file_manager: SafeFileManager,
        destination_dir: str,
        request_id: str,
        preferred_filename: str | None = None,
        delete_source: bool = False,
        enforce_approved_list: bool = True,
    ) -> VerifiedImageResult:
        if not source_file.exists() or not source_file.is_file():
            raise DownloadError(f"Source image file not found: '{source_file}'")
        raw_bytes = source_file.read_bytes()
        result = self.save_image_bytes(
            raw_bytes=raw_bytes,
            file_manager=file_manager,
            destination_dir=destination_dir,
            request_id=request_id,
            preferred_filename=preferred_filename,
            enforce_approved_list=enforce_approved_list,
        )
        if delete_source:
            try:
                source_file.unlink()
            except OSError:
                pass
        return result
