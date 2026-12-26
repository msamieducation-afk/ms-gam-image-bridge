"""Tests for FastAPI REST bridge, Bearer token security, and Streamable HTTP MCP 10 tools."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from httpx import ASGITransport

from ms_gam_bridge.bridge.http_server import create_bridge_app
from ms_gam_bridge.bridge.mcp_server import create_mcp_server
from ms_gam_bridge.bridge.tool_service import AgentToolService
from ms_gam_bridge.core.security import CredentialStore
from tests.test_database_and_engine import _build_test_engine


@pytest.mark.asyncio
async def test_rest_api_auth_and_all_tools(tmp_path: Path) -> None:
    engine, db, cfg_mgr = _build_test_engine(tmp_path)
    creds = CredentialStore(tmp_path)
    token = creds.ensure_bridge_token()
    app = create_bridge_app(engine=engine, config_manager=cfg_mgr, credential_store=creds)

    dest = str(Path(cfg_mgr.get().default_output_folder) / "SCENE_001")

    async with httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://127.0.0.1:8765",
    ) as client:
        # /health is open
        h = await client.get("/health")
        assert h.status_code == 200
        assert h.json()["ok"] is True

        # Protected endpoints reject missing token
        unauth = await client.get("/api/v1/providers")
        assert unauth.status_code == 401

        headers = {"Authorization": f"Bearer {token}"}
        provs = await client.get("/api/v1/providers", headers=headers)
        assert provs.status_code == 200
        assert len(provs.json()["providers"]) == 2

        # Submit request (even with approval_required=False, approval MUST still be enforced)
        sub = await client.post(
            "/api/v1/requests",
            headers=headers,
            json={
                "prompt": "Ultra realistic reconstruction of ancient Alexandria harbor",
                "provider": "gemini",
                "aspect_ratio": "16:9",
                "destination": dest,
                "approval_required": False,
                "agent_name": "claude_code",
            },
        )
        assert sub.status_code == 200
        body = sub.json()
        assert body["request_id"] == "IMG-0001"
        assert body["status"] == "awaiting_approval"
        assert body["approval_required"] is True

        # Check pending & status
        pend = await client.get("/api/v1/requests/pending", headers=headers)
        assert pend.status_code == 200
        assert pend.json()["count"] == 1

        st = await client.get("/api/v1/requests/IMG-0001", headers=headers)
        assert st.status_code == 200
        assert st.json()["status"] == "awaiting_approval"

        # Cancel
        can = await client.post("/api/v1/requests/IMG-0001/cancel", headers=headers)
        assert can.status_code == 200
        assert can.json()["status"] == "cancelled"

        # History
        hist = await client.get("/api/v1/history", headers=headers)
        assert hist.status_code == 200
        assert hist.json()["count"] == 1

    db.close()


@pytest.mark.asyncio
async def test_mcp_server_exposes_all_10_tools(tmp_path: Path) -> None:
    engine, db, cfg_mgr = _build_test_engine(tmp_path)
    svc = AgentToolService(engine)
    mcp = create_mcp_server(svc)

    tools = await mcp.list_tools()
    tool_names = {t.name for t in tools}
    expected = {
        "submit_image_request",
        "submit_image_batch",
        "get_request_status",
        "get_pending_requests",
        "get_image_preview",
        "get_completed_image_path",
        "list_available_providers",
        "list_available_models",
        "get_provider_status",
        "cancel_image_request",
        "get_generation_history",
    }
    assert expected == tool_names

    # Invoke via MCP call_tool directly
    dest = str(Path(cfg_mgr.get().default_output_folder) / "ANTIGRAVITY_01")
    res = await mcp.call_tool(
        "submit_image_request",
        {
            "prompt": "Roman aqueduct at golden hour, 16:9",
            "provider": "chatgpt",
            "aspect_ratio": "16:9",
            "destination": dest,
            "agent_name": "antigravity",
        },
    )
    assert res is not None
    assert db.get_request("IMG-0001")["requesting_agent"] == "antigravity"
    db.close()
