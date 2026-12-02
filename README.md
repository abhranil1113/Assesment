# TableTap — Schema-per-Tenant MCP Server

A restaurant booking MCP server built with **Python**, **MCP SDK 2.x (`MCPServer`)**, **SQLAlchemy 2.0**, **PostgreSQL**, and **Alembic**, isolating each restaurant's data in its own PostgreSQL schema.

## Prerequisites & Setup
- **Prerequisites**: Python 3.10+, PostgreSQL 14+ (with `btree_gist` support).
- **Install dependencies**:
  ```bash
  pip install -r requirements.txt
  ```
- **Environment configuration**:
  ```bash
  cp .env.example .env
  # Edit .env with DATABASE_URL=postgresql://postgres:<password>@127.0.0.1:5432/assesment
  ```
- **PostgreSQL & Alembic migrations**:
  Ensure the database exists (`CREATE DATABASE assesment;`), then run:
  ```bash
  alembic upgrade head
  ```

## How Tenants Are Stored & Resolved
- `public.tenants` maps each restaurant's `api_token` to its `schema_name` and `is_active` flag.
- Each restaurant has an isolated schema (e.g., `bistro_alpha`, `trattoria_beta`) containing its own `tables` and `bookings` tables, including a PostgreSQL GiST `EXCLUDE` constraint preventing overlapping 2-hour confirmed bookings on the same table.
- On every MCP tool call, `_extract_token(ctx)` reads the token from `Authorization: Bearer <token>` / `X-API-Token` HTTP headers (or `TABLETAP_TOKEN` for `stdio`), resolves the active tenant in `public.tenants`, validates `schema_name`, and executes `SET LOCAL search_path TO "<schema_name>"` inside the transaction (excluding `public`).

## Running the MCP Server & Tools
```bash
# PowerShell: $env:PYTHONPATH="src"; python -m app.main
PYTHONPATH=src python -m app.main
```
Startup seeds two initial restaurants (`bistro_alpha` / `tok_bistro_alpha_001` and `trattoria_beta` / `tok_trattoria_beta_002`) and exposes three tools:
- `list_bookings(date)` — lists bookings on `YYYY-MM-DD` (UTC).
- `create_booking(table_id, guest_name, party_size, starts_at)` — creates a 2-hour booking.
- `cancel_booking(booking_id)` — cancels an existing booking.

## Adding a Restaurant Dynamically & Running Tests
- **Add a tenant without restarting**: call `app.services.tenant_service.provision_tenant(name, schema_name, api_token, initial_tables)`—it atomically creates the `public.tenants` row, PostgreSQL schema, and tables inside one transaction.
- **Run tests**:
  ```bash
  pytest -v
  ```
