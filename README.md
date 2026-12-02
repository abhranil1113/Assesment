# TableTap — Schema-per-Tenant MCP Server

Restaurant table-booking MCP server built with **Python 3.10+**, **MCP SDK 2.x (`MCPServer`)**, **SQLAlchemy 2.0**, **PostgreSQL**, and **Alembic**. Each restaurant's tables and bookings live in an isolated PostgreSQL schema.

## Setup & Migrations
- **Prerequisites**: Python 3.10+, PostgreSQL 14+ (with `btree_gist` extension support).
- **Install**:
  ```bash
  pip install -r requirements.txt
  ```
- **Configure `.env`**:
  ```bash
  cp .env.example .env
  # Set DATABASE_URL=postgresql://postgres:<password>@127.0.0.1:5432/assesment
  ```
- **Initialize Database & Migrate**:
  Create the database (`CREATE DATABASE assesment;`), then apply Alembic migrations (`alembic upgrade head` manages `public.tenants` and installs `btree_gist`; `alembic downgrade -1` reverses the public cleanup migration):
  ```bash
  alembic upgrade head
  ```

## How Tenants Are Stored & Selected
- `public.tenants` stores `id`, `name`, `schema_name`, `api_token`, and `is_active`.
- Each restaurant owns a dedicated schema (seeded defaults: `bistro_alpha` with `tok_bistro_alpha_001` and `trattoria_beta` with `tok_trattoria_beta_002`) containing `tables` and `bookings` with a GiST `EXCLUDE` constraint preventing overlapping 2-hour confirmed reservations.
- Every MCP tool call extracts the caller's token from `Authorization: Bearer <token>` / `X-API-Token` HTTP headers (or `TABLETAP_TOKEN` for `stdio`), resolves the active tenant in `public.tenants`, validates `schema_name`, and executes `SET LOCAL search_path TO "<schema_name>"` (excluding `public`) inside the transaction.

## Running the Server & Tools
```powershell
$env:PYTHONPATH="src"; python -m app.main
```
Set `MCP_TRANSPORT=streamable-http` (or `stdio`, default) in `.env`. Exposed tools:
1. `list_bookings(date)` — lists bookings on `YYYY-MM-DD` (UTC).
2. `create_booking(table_id, guest_name, party_size, starts_at)` — creates a 2-hour booking (`ISO-8601`).
3. `cancel_booking(booking_id)` — cancels an existing booking and frees its slot.

## Dynamic Provisioning & Tests
- **Add a restaurant without restarting**: call `app.services.tenant_service.provision_tenant(name, schema_name, api_token, initial_tables)`—atomically inserts `public.tenants`, creates the schema/tables, and seeds tables in one transaction.
- **Run all tests**:
  ```bash
  pytest -v
  ```
