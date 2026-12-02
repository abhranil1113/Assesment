# TableTap — Schema-per-Tenant MCP Server

A restaurant table-booking MCP server built with **Python**, **MCP SDK 2.x (`MCPServer`)**, **SQLAlchemy 2.0**, **PostgreSQL**, and **Alembic**.

## Prerequisites
- Python 3.10+
- PostgreSQL 14+ (with `btree_gist` extension support)

## Setup
1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Configure environment variables:
   ```bash
   cp .env.example .env
   # Set DATABASE_URL=postgresql://postgres:<password>@127.0.0.1:5432/assesment
   ```
3. Run Alembic migrations:
   ```bash
   alembic upgrade head
   ```

## How Tenants Are Stored & Resolved
- `public.tenants` stores each restaurant's `name`, `schema_name`, `api_token`, and `is_active` flag.
- Each restaurant has its own PostgreSQL schema (e.g. `bistro_alpha`, `trattoria_beta`) containing `tables` and `bookings`.
- On every MCP tool call, `_extract_token(ctx)` reads the caller's token from `Authorization: Bearer <token>` / `X-API-Token` headers (or `TABLETAP_TOKEN` for stdio), resolves the tenant in `public.tenants`, and opens a transaction with `SET LOCAL search_path TO "<schema_name>"`.

## Running the MCP Server
```bash
python -m app.main
```
*(Set `PYTHONPATH=src` if running without `pip install -e .`.)*
On startup, `seed_initial_tenants()` idempotently provisions two restaurants:
- **Bistro Alpha** (`bistro_alpha`, token: `tok_bistro_alpha_001`)
- **Trattoria Beta** (`trattoria_beta`, token: `tok_trattoria_beta_002`)

## Adding a New Restaurant Without Restarting
Call `app.services.tenant_service.provision_tenant(name, schema_name, api_token, initial_tables)` (e.g., from an admin script). It inserts the tenant into `public.tenants`, creates the schema, and creates `tables` and `bookings` immediately—live requests with the new token work without restarting the server.

## Running Tests
```bash
pytest -v
```
