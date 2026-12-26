"""Top-level Stdio MCP entrypoint for PyInstaller bundling (ms-gam-mcp-stdio.exe)."""

from __future__ import annotations

import sys

from ms_gam_bridge.bridge.mcp_stdio_entry import main

if __name__ == "__main__":
    sys.exit(main())
