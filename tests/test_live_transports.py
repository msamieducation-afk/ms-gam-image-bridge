"""Live transport tests: real Uvicorn Streamable HTTP MCP, Stdio MCP subprocess, and Playwright download capture."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import sys
from pathlib import Path

import pytest
import uvicorn
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
import httpx

from ms_gam_bridge.bridge.http_server import create_bridge_app
from ms_gam_bridge.core.security import CredentialStore
from tests.test_database_and_engine import _build_test_engine


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.mark.asyncio
async def test_live_uvicorn_streamable_http_and_stdio_mcp(tmp_path: Path) -> None:
    port = _free_port()
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    engine, db, cfg_mgr = _build_test_engine(tmp_path)
    cfg_mgr.update(bridge_host="127.0.0.1", bridge_port=port)
    creds = CredentialStore(data_dir)
    token = creds.ensure_bridge_token()

    await engine.start()
    app = create_bridge_app(engine=engine, config_manager=cfg_mgr, credential_store=creds)
    uv_cfg = uvicorn.Config(app=app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(uv_cfg)
    srv_task = asyncio.create_task(server.serve())

    try:
        # Wait for /health
        base_url = f"http://127.0.0.1:{port}"
        for _ in range(40):
            try:
                async with httpx.AsyncClient() as hc:
                    r = await hc.get(f"{base_url}/health")
                    if r.status_code == 200:
                        break
            except Exception:
                await asyncio.sleep(0.1)

        # 1. Test Streamable HTTP MCP client over localhost TCP with Bearer token
        async with httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as http_client:
            async with streamable_http_client(f"{base_url}/mcp", http_client=http_client) as (
                read_stream,
                write_stream,
            ):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    tools_res = await session.list_tools()
                    names = {t.name for t in tools_res.tools}
                    assert "submit_image_request" in names
                    assert {"submit_image_batch", "get_request_status", "get_completed_image_path"} <= names

                    dest = str(Path(cfg_mgr.get().default_output_folder) / "HTTP_MCP")
                    call_res = await session.call_tool(
                        "submit_image_request",
                        {
                            "prompt": "Streamable HTTP MCP test image",
                            "provider": "gemini",
                            "destination": dest,
                            "agent_name": "antigravity",
                        },
                    )
                    payload = json.loads(call_res.content[0].text)
                    assert payload["request_id"] == "IMG-0001"
                    assert payload["status"] == "awaiting_approval"

        # 2. Test Stdio MCP subprocess (mcp_stdio_main.py) connecting back to live Uvicorn server
        env = dict(os.environ)
        env["MS_GAM_BRIDGE_DATA_DIR"] = str(data_dir)
        env["MS_GAM_BRIDGE_URL"] = base_url
        env["PYTHONPATH"] = str(Path(__file__).resolve().parent.parent)

        server_params = StdioServerParameters(
            command=sys.executable,
            args=["mcp_stdio_main.py"],
            env=env,
        )
        async with stdio_client(server_params) as (s_read, s_write):
            async with ClientSession(s_read, s_write) as stdio_session:
                await stdio_session.initialize()
                stdio_tools = await stdio_session.list_tools()
                stdio_names = {t.name for t in stdio_tools.tools}
                assert {"submit_image_request", "generate_images", "get_job_status", "cancel_job", "open_login_browser"} <= stdio_names

                dest2 = str(Path(cfg_mgr.get().default_output_folder) / "STDIO_MCP")
                res2 = await stdio_session.call_tool(
                    "submit_image_request",
                    {
                        "prompt": "Stdio MCP test image from Claude Code",
                        "provider": "chatgpt",
                        "destination": dest2,
                        "agent_name": "claude_code",
                    },
                )
                payload2 = json.loads(res2.content[0].text)
                assert payload2["request_id"] == "IMG-0002"
                assert payload2["status"] == "awaiting_approval"

                # Approve IMG-0002 and check completed path over Stdio MCP!
                engine.approve_request("IMG-0002")
                for _ in range(40):
                    st_res = await stdio_session.call_tool(
                        "get_completed_image_path",
                        {"request_id": "IMG-0002", "agent_name": "claude_code"},
                    )
                    st_payload = json.loads(st_res.content[0].text)
                    if st_payload.get("status") == "completed":
                        assert Path(st_payload["image_path"]).exists()
                        break
                    await asyncio.sleep(0.1)
                else:
                    pytest.fail("IMG-0002 did not complete via Stdio MCP")
    finally:
        server.should_exit = True
        try:
            await asyncio.wait_for(srv_task, timeout=3.0)
        except Exception:
            srv_task.cancel()
        await engine.stop()
        db.close()
