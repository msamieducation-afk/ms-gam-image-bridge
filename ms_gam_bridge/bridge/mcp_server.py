"""Official MCP server exposing all 10 MS GAM Image Generator Bridge tools."""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

from ms_gam_bridge.app_info import APP_NAME, APP_VERSION
from ms_gam_bridge.bridge.tool_service import AgentToolService


def create_mcp_server(tool_service: AgentToolService, *, transport_label: str = "mcp_http") -> MCPServer:
    """Create and configure an official MCPServer with the 10 image bridge tools."""
    mcp = MCPServer(
        name=APP_NAME,
        version=APP_VERSION,
        instructions=(
            "MS GAM Image Generator Bridge provides approval-controlled image generation "
            "using the user's connected Google Gemini or ChatGPT/OpenAI providers. "
            "Every request created via submit_image_request enters 'awaiting_approval' until "
            "the user approves it in the desktop application. Poll get_request_status or "
            "get_completed_image_path to retrieve the saved local image path."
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
        return tool_service.submit_image_request(
            prompt=prompt,
            provider=provider,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
            model=model,
            destination=destination,
            filename=filename,
            approval_required=approval_required,
            agent_name=agent_name,
            idempotency_key=idempotency_key,
            transport=transport_label,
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
            tool_service.submit_image_request(
                prompt=p, provider=provider, aspect_ratio=aspect_ratio, destination=destination,
                filename=f"{filename_prefix}_{i:03d}" if filename_prefix else None,
                agent_name=agent_name, transport=transport_label,
            )
            for i, p in enumerate(prompts, 1)
        ]
        return {"count": len(results), "requests": results}

    @mcp.tool()
    def get_request_status(request_id: str, agent_name: str = "mcp_agent") -> dict[str, Any]:
        """Check current status, progress, error details, or final image path for a request ID."""
        return tool_service.get_request_status(
            request_id,
            agent_name=agent_name,
            transport=transport_label,
        )

    @mcp.tool()
    def get_pending_requests(agent_name: str = "mcp_agent") -> dict[str, Any]:
        """List requests awaiting user approval, actively generating, downloading, or waiting on browser handoff."""
        return tool_service.get_pending_requests(
            agent_name=agent_name,
            transport=transport_label,
        )

    @mcp.tool()
    def get_image_preview(
        request_id: str,
        include_base64: bool = False,
        agent_name: str = "mcp_agent",
    ) -> dict[str, Any]:
        """Get image metadata, thumbnail path, and optional PNG thumbnail base64 for a completed request."""
        return tool_service.get_image_preview(
            request_id,
            include_base64=include_base64,
            agent_name=agent_name,
            transport=transport_label,
        )

    @mcp.tool()
    def get_completed_image_path(request_id: str, agent_name: str = "mcp_agent") -> dict[str, Any]:
        """Return the final saved Windows image path once the request has completed."""
        return tool_service.get_completed_image_path(
            request_id,
            agent_name=agent_name,
            transport=transport_label,
        )

    @mcp.tool()
    async def list_available_providers(agent_name: str = "mcp_agent") -> dict[str, Any]:
        """List configured image generation providers ('gemini', 'chatgpt') and connection status."""
        return await tool_service.list_available_providers(
            agent_name=agent_name,
            transport=transport_label,
        )

    @mcp.tool()
    def list_available_models(
        provider: str | None = None,
        agent_name: str = "mcp_agent",
    ) -> dict[str, Any]:
        """List supported image models, aspect ratios, and resolution presets."""
        return tool_service.list_available_models(
            provider=provider,
            agent_name=agent_name,
            transport=transport_label,
        )

    @mcp.tool()
    async def get_provider_status(
        provider: str | None = None,
        agent_name: str = "mcp_agent",
    ) -> dict[str, Any]:
        """Return detailed connection status and supported workflow notices for providers."""
        return await tool_service.get_provider_status(
            provider=provider,
            agent_name=agent_name,
            transport=transport_label,
        )

    @mcp.tool()
    def cancel_image_request(request_id: str, agent_name: str = "mcp_agent") -> dict[str, Any]:
        """Cancel a pending or active image generation request."""
        return tool_service.cancel_image_request(
            request_id,
            agent_name=agent_name,
            transport=transport_label,
        )

    @mcp.tool()
    def get_generation_history(
        limit: int = 50,
        status: str | None = None,
        provider: str | None = None,
        agent_name: str = "mcp_agent",
    ) -> dict[str, Any]:
        """Retrieve recent image generation history with optional status or provider filters."""
        return tool_service.get_generation_history(
            limit=limit,
            status=status,
            provider=provider,
            agent_name=agent_name,
            transport=transport_label,
        )

    return mcp
