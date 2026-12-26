"""Unit tests for SafeFileManager folder permissions and filename safety."""

from __future__ import annotations

from pathlib import Path

import pytest

from ms_gam_bridge.core.file_manager import FolderPermissionError, SafeFileManager


def test_approved_folder_enforcement(tmp_path: Path) -> None:
    approved = tmp_path / "ApprovedRoot"
    approved.mkdir()
    outside = tmp_path / "OutsideRoot"
    outside.mkdir()

    fm = SafeFileManager([str(approved)], allow_only_approved_folders=True)

    valid = fm.validate_approved_destination(str(approved / "PROJECT_01" / "SCENE_001"))
    assert str(valid).startswith(str(approved.resolve()))

    with pytest.raises(FolderPermissionError):
        fm.validate_approved_destination(str(outside / "hack"))


def test_blocks_system_traversal_and_unc_paths(tmp_path: Path) -> None:
    fm = SafeFileManager([str(tmp_path)], allow_only_approved_folders=False)

    for bad in (
        "",
        r"\\server\share\folder",
        r"C:\Windows\System32\test",
        r"C:\Program Files\Test",
        r"C:\\",
        str(tmp_path / ".." / "escape"),
        "relative/path",
    ):
        with pytest.raises(FolderPermissionError):
            fm.validate_approved_destination(bad)


def test_unique_filename_allocation(tmp_path: Path) -> None:
    fm = SafeFileManager([str(tmp_path)], allow_only_approved_folders=True)
    dest = tmp_path / "SCENE_001"
    p1 = fm.allocate_unique_filepath(dest, "IMG-0001", preferred_filename="SCENE:001", extension=".png")
    assert p1.name == "SCENE_001.png"
    p1.write_bytes(b"fake")

    p2 = fm.allocate_unique_filepath(dest, "IMG-0002", preferred_filename="SCENE:001", extension=".png")
    assert p2.name == "SCENE_001_001.png"
