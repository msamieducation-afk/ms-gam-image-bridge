# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec building MS_GAM_Image_Bridge.exe + ms-gam-mcp-stdio.exe in one folder."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

ROOT = Path(SPECPATH)

playwright_datas, playwright_binaries, playwright_hidden = collect_all("playwright")
mcp_datas = collect_data_files("mcp")
mcp_binaries = []
mcp_hidden = collect_submodules("mcp", filter=lambda name: not name.startswith("mcp.cli"))
keyring_hidden = collect_submodules("keyring.backends")
uvicorn_hidden = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
]
win32_hidden = ["win32timezone", "win32cred", "pywintypes"]

EXCLUDES = [
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtMultimedia",
    "PySide6.QtCharts",
    "tkinter",
    "pytest",
]

common_datas = [
    (str(ROOT / "assets" / "icon.png"), "assets"),
    (str(ROOT / "assets" / "icon.ico"), "assets"),
] + playwright_datas + mcp_datas

common_binaries = playwright_binaries + mcp_binaries

common_hidden = (
    playwright_hidden
    + mcp_hidden
    + keyring_hidden
    + uvicorn_hidden
    + win32_hidden
    + [
        "google.genai",
        "openai",
        "fastapi",
        "sse_starlette",
        "PIL.Image",
    ]
)

a_gui = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=common_binaries,
    datas=common_datas,
    hiddenimports=common_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
)

a_stdio = Analysis(
    [str(ROOT / "mcp_stdio_main.py")],
    pathex=[str(ROOT)],
    binaries=playwright_binaries,
    datas=playwright_datas,
    hiddenimports=mcp_hidden + keyring_hidden + win32_hidden + playwright_hidden + ["httpx"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES + ["PySide6"],
    noarchive=False,
)

MERGE(
    (a_gui, "MS_GAM_Image_Bridge", "MS_GAM_Image_Bridge"),
    (a_stdio, "ms-gam-mcp-stdio", "ms-gam-mcp-stdio"),
)

pyz_gui = PYZ(a_gui.pure)
pyz_stdio = PYZ(a_stdio.pure)

exe_gui = EXE(
    pyz_gui,
    a_gui.scripts,
    [],
    exclude_binaries=True,
    name="MS_GAM_Image_Bridge",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ROOT / "assets" / "icon.ico"),
)

exe_stdio = EXE(
    pyz_stdio,
    a_stdio.scripts,
    [],
    exclude_binaries=True,
    name="ms-gam-mcp-stdio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    icon=str(ROOT / "assets" / "icon.ico"),
)

coll = COLLECT(
    exe_gui,
    a_gui.binaries,
    a_gui.datas,
    exe_stdio,
    a_stdio.binaries,
    a_stdio.datas,
    strip=False,
    upx=False,
    name="MS_GAM_Image_Bridge",
)
