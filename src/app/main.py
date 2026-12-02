import os
from datetime import datetime

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from app.config.settings import settings
from app.services import booking_service, tenant_service

mcp = MCPServer("TableTap")


def _extract_token(ctx: Context | None) -> str:
    """Extract the caller's API token from HTTP headers or TABLETAP_TOKEN env var."""
    if ctx is not None:
        try:
            req = ctx.request_context.request
        except ValueError:
            req = None
        if req is not None and hasattr(req, "headers"):
            auth = req.headers.get("authorization") or req.headers.get("Authorization")
            if auth and auth.lower().startswith("bearer "):
                return auth[7:].strip()
            api_token = req.headers.get("x-api-token") or req.headers.get("X-API-Token")
            if api_token:
                return api_token.strip()

    return os.getenv("TABLETAP_TOKEN", "").strip()


def _parse_iso_datetime(value: str) -> datetime:
    """Parse ISO-8601 datetime strings including trailing 'Z' on Python 3.10+."""
    cleaned = value.strip()
    if cleaned.endswith(("Z", "z")):
        cleaned = f"{cleaned[:-1]}+00:00"
    return datetime.fromisoformat(cleaned)


@mcp.tool()
def list_bookings(date: str, ctx: Context | None = None) -> list[dict]:
    """List all bookings for the authenticated restaurant on YYYY-MM-DD (UTC)."""
    try:
        tenant = tenant_service.resolve_tenant(_extract_token(ctx))
        try:
            target_date = datetime.strptime(date.strip(), "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValueError(
                f"Invalid date {date!r}; expected YYYY-MM-DD format"
            ) from exc
        return booking_service.list_bookings(tenant.schema_name, target_date)
    except (PermissionError, ValueError) as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
def create_booking(
    table_id: int,
    guest_name: str,
    party_size: int,
    starts_at: str,
    ctx: Context | None = None,
) -> dict:
    """Create a 2-hour booking for the authenticated restaurant."""
    try:
        tenant = tenant_service.resolve_tenant(_extract_token(ctx))
        try:
            start_dt = _parse_iso_datetime(starts_at)
        except ValueError as exc:
            raise ValueError(
                f"Invalid starts_at {starts_at!r}; expected ISO-8601 datetime"
            ) from exc
        return booking_service.create_booking(
            schema_name=tenant.schema_name,
            table_id=table_id,
            guest_name=guest_name,
            party_size=party_size,
            starts_at=start_dt,
        )
    except (PermissionError, ValueError) as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
def cancel_booking(booking_id: int, ctx: Context | None = None) -> dict:
    """Cancel a booking belonging to the authenticated restaurant."""
    try:
        tenant = tenant_service.resolve_tenant(_extract_token(ctx))
        return booking_service.cancel_booking(tenant.schema_name, booking_id)
    except (PermissionError, ValueError) as exc:
        raise ToolError(str(exc)) from exc


def main() -> None:
    settings.validate()
    tenant_service.seed_initial_tenants()
    if settings.MCP_TRANSPORT in {"sse", "streamable-http"}:
        mcp.run(
            transport=settings.MCP_TRANSPORT,
            host=settings.HOST,
            port=settings.PORT,
        )
    else:
        mcp.run(transport=settings.MCP_TRANSPORT)


if __name__ == "__main__":
    main()
