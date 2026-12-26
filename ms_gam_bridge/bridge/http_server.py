"""FastAPI local bridge server with Bearer token auth and mounted Streamable HTTP MCP."""

from __future__ import annotations

import secrets
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse

from ms_gam_bridge.app_info import APP_NAME, APP_VERSION
from ms_gam_bridge.bridge.mcp_server import create_mcp_server
from ms_gam_bridge.bridge.schemas import SubmitImageRequestInput
from ms_gam_bridge.bridge.tool_service import AgentToolService
from ms_gam_bridge.core.config import ConfigManager
from ms_gam_bridge.core.security import CredentialStore
from ms_gam_bridge.engine.queue_engine import ImageGenerationEngine


def create_bridge_app(
    *,
    engine: ImageGenerationEngine,
    config_manager: ConfigManager,
    credential_store: CredentialStore,
    allow_tokenless_localhost_mcp: bool = False,
) -> FastAPI:
    """Create the FastAPI application serving REST endpoints and Streamable HTTP MCP."""
    tool_service = AgentToolService(engine)
    mcp_server = create_mcp_server(tool_service, transport_label="mcp_http")
    mcp_asgi = mcp_server.streamable_http_app(
        streamable_http_path="/mcp",
        json_response=True,
        stateless_http=True,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        async with mcp_server.session_manager.run():
            yield

    app = FastAPI(
        title=APP_NAME,
        version=APP_VERSION,
        docs_url="/docs",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    def _extract_token(
        authorization: str | None,
        x_bridge_token: str | None,
    ) -> str:
        if x_bridge_token:
            return x_bridge_token.strip()
        if authorization and authorization.lower().startswith("bearer "):
            return authorization[7:].strip()
        return ""

    def _verify_token(
        authorization: str | None = Header(default=None),
        x_bridge_token: str | None = Header(default=None),
    ) -> None:
        cfg = config_manager.get()
        if not cfg.require_local_token:
            return
        expected = credential_store.ensure_bridge_token()
        provided = _extract_token(authorization, x_bridge_token)
        if not provided or not secrets.compare_digest(provided, expected):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing local bridge authentication token.",
            )

    @app.middleware("http")
    async def _protect_mcp_endpoint(request: Request, call_next):
        if request.url.path.rstrip("/") == "/mcp":
            cfg = config_manager.get()
            if cfg.require_local_token:
                client_host = request.client.host if request.client else ""
                is_local = client_host in {"127.0.0.1", "::1", "localhost"}
                if not (allow_tokenless_localhost_mcp and is_local):
                    expected = credential_store.ensure_bridge_token()
                    provided = _extract_token(
                        request.headers.get("authorization"),
                        request.headers.get("x-bridge-token"),
                    )
                    if not provided or not secrets.compare_digest(provided, expected):
                        return JSONResponse(
                            status_code=401,
                            content={"detail": "Missing or invalid Bearer token for /mcp endpoint."},
                        )
        return await call_next(request)

    @app.get("/health")
    async def health() -> dict[str, Any]:
        counts = engine.db.get_dashboard_counts()
        return {
            "ok": True,
            "app": APP_NAME,
            "version": APP_VERSION,
            "paused": engine.is_paused(),
            "pending_approvals": counts.get("awaiting_approval", 0),
            "active_jobs": counts.get("active_jobs", 0),
        }

    @app.post("/api/v1/requests", dependencies=[Depends(_verify_token)])
    async def submit_request(payload: SubmitImageRequestInput) -> dict[str, Any]:
        result = tool_service.submit_image_request(
            prompt=payload.prompt,
            provider=payload.provider,
            aspect_ratio=payload.aspect_ratio,
            resolution=payload.resolution,
            model=payload.model,
            destination=payload.destination,
            filename=payload.filename,
            approval_required=payload.approval_required,
            agent_name=payload.agent_name,
            idempotency_key=payload.idempotency_key,
            transport="rest_api",
        )
        if "error" in result:
            raise HTTPException(status_code=400, detail=result)
        return result

    @app.get("/api/v1/requests/pending", dependencies=[Depends(_verify_token)])
    async def get_pending_requests(agent_name: str = Query(default="rest_api")) -> dict[str, Any]:
        return tool_service.get_pending_requests(agent_name=agent_name, transport="rest_api")

    @app.get("/api/v1/requests/{request_id}", dependencies=[Depends(_verify_token)])
    async def get_request_status(
        request_id: str,
        agent_name: str = Query(default="rest_api"),
    ) -> dict[str, Any]:
        res = tool_service.get_request_status(request_id, agent_name=agent_name, transport="rest_api")
        if "error" in res:
            raise HTTPException(status_code=404, detail=res["error"])
        return res

    @app.get("/api/v1/requests/{request_id}/preview", dependencies=[Depends(_verify_token)])
    async def get_image_preview(
        request_id: str,
        include_base64: bool = Query(default=False),
        agent_name: str = Query(default="rest_api"),
    ) -> dict[str, Any]:
        res = tool_service.get_image_preview(
            request_id,
            include_base64=include_base64,
            agent_name=agent_name,
            transport="rest_api",
        )
        if "error" in res:
            raise HTTPException(status_code=404, detail=res["error"])
        return res

    @app.get("/api/v1/requests/{request_id}/image-path", dependencies=[Depends(_verify_token)])
    async def get_completed_image_path(
        request_id: str,
        agent_name: str = Query(default="rest_api"),
    ) -> dict[str, Any]:
        res = tool_service.get_completed_image_path(
            request_id,
            agent_name=agent_name,
            transport="rest_api",
        )
        if "error" in res:
            raise HTTPException(status_code=404, detail=res["error"])
        return res

    @app.post("/api/v1/requests/{request_id}/cancel", dependencies=[Depends(_verify_token)])
    async def cancel_request(
        request_id: str,
        agent_name: str = Query(default="rest_api"),
    ) -> dict[str, Any]:
        res = tool_service.cancel_image_request(
            request_id,
            agent_name=agent_name,
            transport="rest_api",
        )
        if "error" in res:
            raise HTTPException(status_code=404, detail=res["error"])
        return res

    @app.get("/api/v1/providers", dependencies=[Depends(_verify_token)])
    async def list_providers(agent_name: str = Query(default="rest_api")) -> dict[str, Any]:
        return await tool_service.list_available_providers(agent_name=agent_name, transport="rest_api")

    @app.get("/api/v1/providers/status", dependencies=[Depends(_verify_token)])
    async def get_provider_status(
        provider: str | None = Query(default=None),
        agent_name: str = Query(default="rest_api"),
    ) -> dict[str, Any]:
        res = await tool_service.get_provider_status(
            provider=provider,
            agent_name=agent_name,
            transport="rest_api",
        )
        if "error" in res:
            raise HTTPException(status_code=400, detail=res["error"])
        return res

    @app.get("/api/v1/models", dependencies=[Depends(_verify_token)])
    async def list_models(
        provider: str | None = Query(default=None),
        agent_name: str = Query(default="rest_api"),
    ) -> dict[str, Any]:
        res = tool_service.list_available_models(
            provider=provider,
            agent_name=agent_name,
            transport="rest_api",
        )
        if "error" in res:
            raise HTTPException(status_code=400, detail=res["error"])
        return res

    @app.get("/api/v1/history", dependencies=[Depends(_verify_token)])
    async def get_history(
        limit: int = Query(default=50, ge=1, le=200),
        status_filter: str | None = Query(default=None, alias="status"),
        provider: str | None = Query(default=None),
        agent_name: str = Query(default="rest_api"),
    ) -> dict[str, Any]:
        res = tool_service.get_generation_history(
            limit=limit,
            status=status_filter,
            provider=provider,
            agent_name=agent_name,
            transport="rest_api",
        )
        if "error" in res:
            raise HTTPException(status_code=400, detail=res["error"])
        return res

    # Mount Streamable HTTP MCP server at root so '/mcp' resolves directly without redirect.
    app.mount("/", mcp_asgi)
    return app
