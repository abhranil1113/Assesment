import asyncio
import json
import os
import sys
import uuid
from pathlib import Path

import anyio
import httpx
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import text

from app.database.session import engine, get_public_session
from app.main import mcp
from app.models.tenant import Tenant
from app.services.tenant_service import provision_tenant

_PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_mcp_stdio_client_end_to_end_and_dynamic_provisioning():
    suffix = uuid.uuid4().hex[:8]
    dyn_schema = f"test_stdio_dyn_{suffix}"
    dyn_token = f"tok_stdio_dyn_{suffix}"

    async def _run():
        env = os.environ.copy()
        env["PYTHONPATH"] = str(_PROJECT_ROOT / "src")
        env["TABLETAP_TOKEN"] = dyn_token

        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "app.main"],
            cwd=str(_PROJECT_ROOT),
            env=env,
        )

        async with stdio_client(params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()

                # 1. Verify exactly 3 tools and ctx is NOT exposed
                tools_res = await session.list_tools()
                assert [t.name for t in tools_res.tools] == [
                    "list_bookings",
                    "create_booking",
                    "cancel_booking",
                ]
                for tool in tools_res.tools:
                    props = (tool.input_schema or {}).get("properties", {})
                    assert "ctx" not in props

                # 2. Before tenant exists, token is rejected with is_error=True
                err_res = await session.call_tool("list_bookings", {"date": "2026-12-20"})
                assert err_res.is_error is True
                assert "Invalid or inactive API token" in err_res.content[0].text

                # 3. Provision tenant WITHOUT restarting the running stdio MCP server
                provision_tenant(
                    name="Live Stdio Grill",
                    schema_name=dyn_schema,
                    api_token=dyn_token,
                    initial_tables=[("T1", 4)],
                )

                # 4. All 3 tools now work immediately on the live server
                created_res = await session.call_tool(
                    "create_booking",
                    {
                        "table_id": 1,
                        "guest_name": "Stdio Guest",
                        "party_size": 2,
                        "starts_at": "2026-12-20T18:00:00Z",
                    },
                )
                assert created_res.is_error is False
                created = json.loads(created_res.content[0].text)
                assert created["status"] == "confirmed"

                listed_res = await session.call_tool("list_bookings", {"date": "2026-12-20"})
                assert listed_res.is_error is False
                listed = [json.loads(c.text) for c in listed_res.content]
                assert len(listed) == 1
                assert listed[0]["id"] == created["id"]

                cancel_res = await session.call_tool("cancel_booking", {"booking_id": created["id"]})
                assert cancel_res.is_error is False
                cancelled = json.loads(cancel_res.content[0].text)
                assert cancelled["status"] == "cancelled"

    try:
        anyio.run(_run)
    finally:
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{dyn_schema}" CASCADE'))
        with get_public_session() as session:
            session.query(Tenant).filter(Tenant.schema_name == dyn_schema).delete()


def test_mcp_streamable_http_bearer_and_x_api_token_headers(isolated_tenants):
    token_a = isolated_tenants["a"].api_token
    token_b = isolated_tenants["b"].api_token

    async def _run():
        app = mcp.streamable_http_app(json_response=True, stateless_http=True)
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)

            # Tenant A via Authorization: Bearer <token>
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://127.0.0.1:8000",
                headers={"Authorization": f"Bearer {token_a}"},
            ) as client_a:
                async with streamable_http_client(
                    "http://127.0.0.1:8000/mcp", http_client=client_a
                ) as (read_a, write_a):
                    async with ClientSession(read_a, write_a) as sess_a:
                        await sess_a.initialize()
                        res_a = await sess_a.call_tool(
                            "create_booking",
                            {
                                "table_id": 1,
                                "guest_name": "HTTP Bearer Guest",
                                "party_size": 2,
                                "starts_at": "2026-12-21T18:00:00Z",
                            },
                        )
                        assert res_a.is_error is False
                        assert json.loads(res_a.content[0].text)["guest_name"] == "HTTP Bearer Guest"

            # Tenant B via X-API-Token header sees 0 bookings on the same date
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://127.0.0.1:8000",
                headers={"X-API-Token": token_b},
            ) as client_b:
                async with streamable_http_client(
                    "http://127.0.0.1:8000/mcp", http_client=client_b
                ) as (read_b, write_b):
                    async with ClientSession(read_b, write_b) as sess_b:
                        await sess_b.initialize()
                        res_b = await sess_b.call_tool("list_bookings", {"date": "2026-12-21"})
                        assert res_b.is_error is False
                        assert res_b.content == [] or json.loads(res_b.content[0].text) == []

            # Invalid Bearer token produces ToolError (is_error=True)
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://127.0.0.1:8000",
                headers={"Authorization": "Bearer wrong_token"},
            ) as client_bad:
                async with streamable_http_client(
                    "http://127.0.0.1:8000/mcp", http_client=client_bad
                ) as (read_bad, write_bad):
                    async with ClientSession(read_bad, write_bad) as sess_bad:
                        await sess_bad.initialize()
                        err = await sess_bad.call_tool("list_bookings", {"date": "2026-12-21"})
                        assert err.is_error is True
                        assert "Invalid or inactive API token" in err.content[0].text

    asyncio.run(_run())
