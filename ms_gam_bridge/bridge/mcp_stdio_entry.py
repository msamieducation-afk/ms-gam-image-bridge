"""Standalone Stdio MCP server entrypoint for Claude Code and Google Antigravity.

Connects to the running MS GAM Image Generator Bridge desktop app over localhost
using the user's local bridge token from Windows Credential Manager so external
AI agents never need or receive authentication tokens in their config files.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer

from ms_gam_bridge.app_info import APP_NAME, APP_VERSION, get_executable_dir
from ms_gam_bridge.core.config import ConfigManager
from ms_gam_bridge.core.security import CredentialStore


class LocalBridgeClient:
    """Thin authenticated HTTP client targeting the local desktop app bridge."""

    def __init__(self) -> None:
        self.config_manager = ConfigManager()
        self.credentials = CredentialStore()

    def base_url(self) -> str:
        override = os.environ.get("MS_GAM_BRIDGE_URL", "").strip()
        if override:
            return override.rstrip("/")
        cfg = self.config_manager.get()
        return f"http://{cfg.bridge_host}:{cfg.bridge_port}"

    def _headers(self) -> dict[str, str]:
        token = self.credentials.get_secret("local_bridge_token") or ""
        if token:
            return {"Authorization": f"Bearer {token}"}
        return {}

    def _maybe_auto_launch(self) -> None:
        cfg = self.config_manager.get()
        if not cfg.auto_launch_on_mcp:
            return
        exe_dir = get_executable_dir()
        gui_exe = exe_dir / "MS_GAM_Image_Bridge.exe"
        if not gui_exe.exists():
            return
        try:
            subprocess.Popen(
                [str(gui_exe)],
                cwd=str(exe_dir),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            )
        except Exception:
            return
        deadline = time.monotonic() + 8.0
        base = self.base_url()
        while time.monotonic() < deadline:
            try:
                r = httpx.get(f"{base}/health", timeout=1.0)
                if r.status_code == 200:
                    return
            except Exception:
                time.sleep(0.4)

    def ensure_running(self) -> tuple[bool, str]:
        base = self.base_url()
        try:
            r = httpx.get(f"{base}/health", timeout=2.0)
            if r.status_code == 200:
                return True, ""
        except Exception:
            pass
        self._maybe_auto_launch()
        try:
            r = httpx.get(f"{base}/health", timeout=2.0)
            if r.status_code == 200:
                return True, ""
        except Exception:
            pass
        return (
            False,
            f"MS GAM Image Generator Bridge desktop app is not reachable at {base}. "
            "Launch MS_GAM_Image_Bridge.exe and ensure the Local Bridge server is running.",
        )

    def call(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ok, err = self.ensure_running()
        if not ok:
            return {"error": err, "status": "bridge_offline"}
        url = f"{self.base_url()}{path}"
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.request(
                    method,
                    url,
                    headers=self._headers(),
                    json=json_body,
                    params={k: v for k, v in (params or {}).items() if v is not None},
                )
            if resp.status_code >= 400:
                try:
                    data = resp.json()
                    if isinstance(data, dict) and "detail" in data:
                        detail = data["detail"]
                        return detail if isinstance(detail, dict) else {"error": str(detail)}
                    return data if isinstance(data, dict) else {"error": str(data)}
                except Exception:
                    return {"error": f"Bridge HTTP {resp.status_code}: {resp.text}"}
            return resp.json()
        except Exception as exc:
            return {"error": f"Failed communicating with MS GAM Bridge: {exc}"}


def build_stdio_mcp_server(client: LocalBridgeClient | None = None) -> MCPServer:
    bridge = client or LocalBridgeClient()
    mcp = MCPServer(
        name=APP_NAME,
        version=APP_VERSION,
        instructions=(
            "MS GAM Image Generator Bridge MCP server. PREFERRED: generate_images(prompts, folder) "
            "drives the signed-in Gemini/ChatGPT browser directly (no desktop app, no approval) and "
            "saves every image into the folder; poll get_job_status. If not signed in, call "
            "open_login_browser and ask the user to sign in once. Legacy queue: "
            "submit_image_request; every request awaits user approval in the Windows "
            "desktop app (unless auto-approve is on). "
            "submit_image_request; every request awaits user approval in the Windows "
            "desktop app before generation begins. Poll get_request_status or "
            "get_completed_image_path for the final image path."
        ),
    )

    @mcp.tool()
    def submit_image_request(
        prompt: str,
        provider: str = "gemini",
        aspect_ratio: str = "1:1",
        resolution: str | None = None,
        model: str | None = None,
        destination: str | None = None,
        filename: str | None = None,
        approval_required: bool = True,
        agent_name: str = "mcp_agent",
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        """Submit an image generation request to the desktop approval queue."""
        return bridge.call(
            "POST",
            "/api/v1/requests",
            json_body={
                "prompt": prompt,
                "provider": provider,
                "aspect_ratio": aspect_ratio,
                "resolution": resolution,
                "model": model,
                "destination": destination,
                "filename": filename,
                "approval_required": approval_required,
                "agent_name": agent_name,
                "idempotency_key": idempotency_key,
            },
        )

    @mcp.tool()
    def submit_image_batch(
        prompts: list[str],
        provider: str = "gemini",
        aspect_ratio: str = "1:1",
        destination: str | None = None,
        filename_prefix: str | None = None,
        agent_name: str = "mcp_agent",
    ) -> dict[str, Any]:
        """Submit many prompts at once. They are generated one after another and saved into `destination`.
        `prompts`: list of prompt strings. Files are named `<filename_prefix>_001`, `_002`, ... when a prefix is given."""
        results = [
            submit_image_request(
                prompt=p, provider=provider, aspect_ratio=aspect_ratio, destination=destination,
                filename=f"{filename_prefix}_{i:03d}" if filename_prefix else None, agent_name=agent_name,
            )
            for i, p in enumerate(prompts, 1)
        ]
        return {"count": len(results), "requests": results}

    @mcp.tool()
    def get_request_status(request_id: str, agent_name: str = "mcp_agent") -> dict[str, Any]:
        """Check status, progress, errors, or final saved image path for a request ID."""
        return bridge.call(
            "GET",
            f"/api/v1/requests/{request_id.strip()}",
            params={"agent_name": agent_name},
        )

    @mcp.tool()
    def get_pending_requests(agent_name: str = "mcp_agent") -> dict[str, Any]:
        """List requests awaiting approval or currently in progress."""
        return bridge.call(
            "GET",
            "/api/v1/requests/pending",
            params={"agent_name": agent_name},
        )

    @mcp.tool()
    def get_image_preview(
        request_id: str,
        include_base64: bool = False,
        agent_name: str = "mcp_agent",
    ) -> dict[str, Any]:
        """Get image preview metadata and optional PNG thumbnail base64."""
        return bridge.call(
            "GET",
            f"/api/v1/requests/{request_id.strip()}/preview",
            params={"include_base64": include_base64, "agent_name": agent_name},
        )

    @mcp.tool()
    def get_completed_image_path(request_id: str, agent_name: str = "mcp_agent") -> dict[str, Any]:
        """Get the final local Windows image path after completion."""
        return bridge.call(
            "GET",
            f"/api/v1/requests/{request_id.strip()}/image-path",
            params={"agent_name": agent_name},
        )

    @mcp.tool()
    def list_available_providers(agent_name: str = "mcp_agent") -> dict[str, Any]:
        """List available image providers and their connection state."""
        return bridge.call(
            "GET",
            "/api/v1/providers",
            params={"agent_name": agent_name},
        )

    @mcp.tool()
    def list_available_models(
        provider: str | None = None,
        agent_name: str = "mcp_agent",
    ) -> dict[str, Any]:
        """List available models for 'gemini' and/or 'chatgpt'."""
        return bridge.call(
            "GET",
            "/api/v1/models",
            params={"provider": provider, "agent_name": agent_name},
        )

    @mcp.tool()
    def get_provider_status(
        provider: str | None = None,
        agent_name: str = "mcp_agent",
    ) -> dict[str, Any]:
        """Get detailed provider status and supported workflow notices."""
        return bridge.call(
            "GET",
            "/api/v1/providers/status",
            params={"provider": provider, "agent_name": agent_name},
        )

    @mcp.tool()
    def cancel_image_request(request_id: str, agent_name: str = "mcp_agent") -> dict[str, Any]:
        """Cancel a pending or active request."""
        return bridge.call(
            "POST",
            f"/api/v1/requests/{request_id.strip()}/cancel",
            params={"agent_name": agent_name},
        )

    @mcp.tool()
    def get_generation_history(
        limit: int = 50,
        status: str | None = None,
        provider: str | None = None,
        agent_name: str = "mcp_agent",
    ) -> dict[str, Any]:
        """Get recent image generation history."""
        return bridge.call(
            "GET",
            "/api/v1/history",
            params={
                "limit": limit,
                "status": status,
                "provider": provider,
                "agent_name": agent_name,
            },
        )

    from ms_gam_bridge.bridge.direct_tools import register_direct_tools

    register_direct_tools(mcp)
    return mcp


def main() -> int:
    server = build_stdio_mcp_server()
    server.run(transport="stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
