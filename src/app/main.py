import os
from datetime import date, datetime

from mcp.server.mcpserver import Context, MCPServer

from app.services import booking_service, tenant_service

mcp = MCPServer("TableTap")


def _extract_token(ctx: Context | None) -> str:
    """Extract the caller's API token from HTTP headers or TABLETAP_TOKEN env var."""
    if ctx is not None:
        req = getattr(ctx.request_context, "request", None)
        if req is not None and hasattr(req, "headers"):
            auth = req.headers.get("authorization") or req.headers.get("Authorization")
            if auth and auth.lower().startswith("bearer "):
                return auth[7:].strip()
            api_token = req.headers.get("x-api-token") or req.headers.get("X-API-Token")
            if api_token:
                return api_token.strip()

    return os.getenv("TABLETAP_TOKEN", "").strip()


@mcp.tool()
def list_bookings(date: str, ctx: Context | None = None) -> list[dict]:
    """List all bookings for the authenticated restaurant on YYYY-MM-DD."""
    tenant = tenant_service.resolve_tenant(_extract_token(ctx))
    target_date = datetime.strptime(date, "%Y-%m-%d").date()
    return booking_service.list_bookings(tenant.schema_name, target_date)


@mcp.tool()
def create_booking(
    table_id: int,
    guest_name: str,
    party_size: int,
    starts_at: str,
    ctx: Context | None = None,
) -> dict:
    """Create a 2-hour booking for the authenticated restaurant."""
    tenant = tenant_service.resolve_tenant(_extract_token(ctx))
    start_dt = datetime.fromisoformat(starts_at)
    return booking_service.create_booking(
        schema_name=tenant.schema_name,
        table_id=table_id,
        guest_name=guest_name,
        party_size=party_size,
        starts_at=start_dt,
    )


@mcp.tool()
def cancel_booking(booking_id: int, ctx: Context | None = None) -> dict:
    """Cancel a booking belonging to the authenticated restaurant."""
    tenant = tenant_service.resolve_tenant(_extract_token(ctx))
    return booking_service.cancel_booking(tenant.schema_name, booking_id)


def main() -> None:
    tenant_service.seed_initial_tenants()
    mcp.run()


if __name__ == "__main__":
    main()
