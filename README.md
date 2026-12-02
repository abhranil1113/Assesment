# TableTap — Schema-per-Tenant MCP Server

A restaurant table-booking MCP server built with **Python 3.10+, MCP SDK, SQLAlchemy 2.0, PostgreSQL, and Alembic**. Each restaurant operates in its own PostgreSQL schema, providing tenant-level data isolation.

## 1. Setup and Database Migration

**Prerequisites:** Python 3.10+, PostgreSQL 14+, and `btree_gist` extension support.

Install dependencies:

```bash
pip install -r requirements.txt
```

Configure environment variables:

```bash
cp .env.example .env
```

Set `DATABASE_URL` in `.env`:

```env
DATABASE_URL=postgresql://postgres:<password>@127.0.0.1:5432/assesment
```

Create the PostgreSQL database:

```sql
CREATE DATABASE assesment;
```

Apply migrations:

```bash
alembic upgrade head
```

## 2. Tenant Storage and Isolation

The central registry, `public.tenants`, stores each restaurant's ID, name, schema name, API token, and active status.

Each restaurant has a dedicated schema containing its own `tables` and `bookings` tables.

Two restaurants are seeded by default:

- Bistro Alpha — `bistro_alpha`
- Trattoria Beta — `trattoria_beta`

Each restaurant has a fixed API token.

For every MCP request, the server:

1. Extracts the caller's token.
2. Resolves the active tenant through `public.tenants`.
3. Validates the tenant's schema name.
4. Sets the transaction-scoped PostgreSQL `search_path` to the tenant schema using `SET LOCAL`.
5. Executes the operation within that tenant's database context.

The tenant schema is excluded from the public schema fallback to prevent accidental cross-tenant data access.

## 3. Running the MCP Server

PowerShell:

```powershell
$env:PYTHONPATH="src"
python -m app.main
```

Configure `MCP_TRANSPORT` in `.env` to select `stdio` (default) or `streamable-http`.

The server exposes three tools:

| Tool | Description |
|---|---|
| `list_bookings(date)` | Lists bookings for a specified UTC calendar date. |
| `create_booking(table_id, guest_name, party_size, starts_at)` | Creates a booking with a fixed two-hour duration. |
| `cancel_booking(booking_id)` | Cancels an existing booking and releases its time slot. |

HTTP requests authenticate using `Authorization: Bearer <token>` or `X-API-Token`. STDIO uses `TABLETAP_TOKEN`.

## 4. Dynamic Provisioning and Concurrency

New restaurants can be registered without restarting the server through:

```python
app.services.tenant_service.provision_tenant(
    name,
    schema_name,
    api_token,
    initial_tables
)
```

Provisioning creates the tenant registry entry, schema, and initial tables transactionally.

Double booking is prevented at the PostgreSQL level using a GiST exclusion constraint on table ID and overlapping confirmed booking time ranges.

## 5. Tests

Run the complete test suite:

```bash
python -m pytest -v
```

The tests cover tenant isolation, concurrent booking protection, dynamic tenant provisioning, booking operations, and MCP client interactions.