"""Claude Code and Google Antigravity integration helpers & safe config registration."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from ms_gam_bridge.app_info import APP_SLUG, get_executable_dir, get_handoff_dir
from ms_gam_bridge.core.config import AppConfig


def get_stdio_command_and_args() -> tuple[str, list[str]]:
    """Return the exact executable and arguments for local Stdio MCP."""
    exe_dir = get_executable_dir()
    bundled_stdio = exe_dir / "ms-gam-mcp-stdio.exe"
    if bundled_stdio.exists():
        return str(bundled_stdio), []
    if getattr(sys, "frozen", False):
        return str(exe_dir / "ms-gam-mcp-stdio.exe"), []
    # Development mode inside venv
    return sys.executable, ["-m", "ms_gam_bridge.bridge.mcp_stdio_entry"]


def get_antigravity_mcp_config_path() -> Path:
    return Path.home() / ".gemini" / "config" / "mcp_config.json"


def get_claude_json_path() -> Path:
    return Path.home() / ".claude.json"


def build_antigravity_stdio_snippet() -> dict[str, Any]:
    cmd, args = get_stdio_command_and_args()
    return {
        "mcpServers": {
            APP_SLUG: {
                "command": cmd,
                "args": args,
            }
        }
    }


def build_antigravity_http_snippet(cfg: AppConfig) -> dict[str, Any]:
    return {
        "mcpServers": {
            APP_SLUG: {
                "serverUrl": f"http://{cfg.bridge_host}:{cfg.bridge_port}/mcp",
                "url": f"http://{cfg.bridge_host}:{cfg.bridge_port}/mcp",
            }
        }
    }


def build_claude_stdio_command() -> str:
    cmd, args = get_stdio_command_and_args()
    parts = ["claude", "mcp", "add", "--scope", "user", APP_SLUG, "--", f'"{cmd}"']
    parts.extend(args)
    return " ".join(parts)


def build_claude_http_command(cfg: AppConfig) -> str:
    return (
        f"claude mcp add --scope user --transport http {APP_SLUG} "
        f"http://{cfg.bridge_host}:{cfg.bridge_port}/mcp "
        '--header "Authorization: Bearer <LOCAL_BRIDGE_TOKEN>"'
    )


def _backup_and_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        backup = path.with_suffix(path.suffix + ".bak")
        shutil.copy2(path, backup)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def install_antigravity_mcp(use_http: bool = False, cfg: AppConfig | None = None) -> tuple[bool, str]:
    """Safely back up and register MS GAM Bridge in ~/.gemini/config/mcp_config.json."""
    config_path = get_antigravity_mcp_config_path()
    try:
        if config_path.exists():
            existing = json.loads(config_path.read_text(encoding="utf-8"))
            if not isinstance(existing, dict):
                existing = {}
        else:
            existing = {}
        servers = existing.setdefault("mcpServers", {})
        if not isinstance(servers, dict):
            servers = {}
            existing["mcpServers"] = servers

        if use_http and cfg is not None:
            servers[APP_SLUG] = build_antigravity_http_snippet(cfg)["mcpServers"][APP_SLUG]
        else:
            servers[APP_SLUG] = build_antigravity_stdio_snippet()["mcpServers"][APP_SLUG]

        _backup_and_write_json(config_path, existing)
        return True, f"Registered '{APP_SLUG}' in {config_path} (backup saved as .bak)."
    except Exception as exc:
        return False, f"Failed updating Antigravity MCP config: {exc}"


def uninstall_antigravity_mcp() -> tuple[bool, str]:
    config_path = get_antigravity_mcp_config_path()
    if not config_path.exists():
        return True, "Antigravity mcp_config.json does not exist."
    try:
        existing = json.loads(config_path.read_text(encoding="utf-8"))
        servers = existing.get("mcpServers", {})
        if APP_SLUG in servers:
            del servers[APP_SLUG]
            _backup_and_write_json(config_path, existing)
            return True, f"Removed '{APP_SLUG}' from {config_path}."
        return True, f"'{APP_SLUG}' was not registered in Antigravity."
    except Exception as exc:
        return False, f"Failed removing from Antigravity MCP config: {exc}"


def install_claude_code_mcp() -> tuple[bool, str]:
    """Register MS GAM Bridge as a user-scoped Stdio MCP server in Claude Code."""
    cmd, args = get_stdio_command_and_args()
    claude_exe = shutil.which("claude")
    if claude_exe:
        try:
            # Remove stale entry if present so add is idempotent
            subprocess.run(
                [claude_exe, "mcp", "remove", "--scope", "user", APP_SLUG],
                capture_output=True,
                text=True,
                timeout=10,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            res = subprocess.run(
                [claude_exe, "mcp", "add", "--scope", "user", APP_SLUG, "--", cmd, *args],
                capture_output=True,
                text=True,
                timeout=15,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if res.returncode == 0:
                return True, f"Registered '{APP_SLUG}' in Claude Code (user scope via claude CLI)."
        except Exception as exc:
            pass

    # Fallback: safe direct update to ~/.claude.json
    claude_json = get_claude_json_path()
    try:
        if claude_json.exists():
            data = json.loads(claude_json.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
        else:
            data = {}
        servers = data.setdefault("mcpServers", {})
        servers[APP_SLUG] = {"type": "stdio", "command": cmd, "args": args}
        _backup_and_write_json(claude_json, data)
        return True, f"Registered '{APP_SLUG}' in {claude_json} (backup saved as .bak)."
    except Exception as exc:
        return False, f"Failed configuring Claude Code MCP: {exc}"


def uninstall_claude_code_mcp() -> tuple[bool, str]:
    claude_exe = shutil.which("claude")
    if claude_exe:
        try:
            subprocess.run(
                [claude_exe, "mcp", "remove", "--scope", "user", APP_SLUG],
                capture_output=True,
                text=True,
                timeout=10,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception:
            pass
    claude_json = get_claude_json_path()
    if claude_json.exists():
        try:
            data = json.loads(claude_json.read_text(encoding="utf-8"))
            servers = data.get("mcpServers", {})
            if isinstance(servers, dict) and APP_SLUG in servers:
                del servers[APP_SLUG]
                _backup_and_write_json(claude_json, data)
        except Exception as exc:
            return False, f"Failed updating {claude_json}: {exc}"
    return True, f"Removed '{APP_SLUG}' from Claude Code MCP configuration."


def get_integration_status(agent_activity: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Inspect current Claude Code and Google Antigravity registration and live activity."""
    agy_path = get_antigravity_mcp_config_path()
    agy_registered = False
    if agy_path.exists():
        try:
            data = json.loads(agy_path.read_text(encoding="utf-8"))
            agy_registered = APP_SLUG in (data.get("mcpServers") or {})
        except Exception:
            pass

    claude_cli = shutil.which("claude")
    claude_json = get_claude_json_path()
    claude_registered = False
    if claude_json.exists():
        try:
            data = json.loads(claude_json.read_text(encoding="utf-8"))
            claude_registered = APP_SLUG in (data.get("mcpServers") or {})
        except Exception:
            pass

    activity_map = {a["agent_name"]: a for a in (agent_activity or [])}
    return {
        "claude_code": {
            "cli_detected": bool(claude_cli),
            "cli_path": claude_cli or "Not found on PATH",
            "mcp_registered": claude_registered,
            "config_path": str(claude_json),
            "last_activity": activity_map.get("claude_code"),
        },
        "antigravity": {
            "config_exists": agy_path.exists(),
            "mcp_registered": agy_registered,
            "config_path": str(agy_path),
            "handoff_dir": str(get_handoff_dir()),
            "last_activity": activity_map.get("antigravity"),
        },
    }
