# Decision Notes — TableTap Schema-per-Tenant MCP Server

## 1. Two Key Decisions & Rejected Alternatives

### Decision 1: PostgreSQL `EXCLUDE USING gist` Constraint for Concurrency
- **Decision**: Enforce no-double-booking in PostgreSQL with `EXCLUDE USING gist (table_id WITH =, tstzrange(starts_at, ends_at, '[)') WITH &&) WHERE (status = 'confirmed')`.
- **Rejected Alternative**: Python-only overlap queries (`SELECT` before `INSERT` or `SELECT ... FOR UPDATE`). Application checks race under simultaneous requests, and row locks on empty slots do not prevent concurrent inserts without coarse table locks.

### Decision 2: `SET LOCAL search_path TO "<schema>"` per Transaction
- **Decision**: Validate `schema_name` against `^[a-z][a-z0-9_]{1,62}$` (rejecting `public`, `information_schema`, `pg_*`), then run `SET LOCAL search_path TO "<schema>"` (omitting `public`) at the start of each tenant transaction.
- **Rejected Alternative**: Separate SQLAlchemy engines per tenant or passing `schema_name` into every query. Per-tenant pools exhaust database connections as tenants grow, whereas `SET LOCAL` automatically resets on `COMMIT`/`ROLLBACK` so pooled connections cannot leak tenant state.

## 2. Least Certain Part
- **Cross-schema DDL evolution over time**: Alembic tracks `public.tenants`, while `provision_tenant()` creates per-tenant `tables` and `bookings` via `Base.metadata.create_all` with `schema_translate_map`. Future column changes to `bookings` would require iterating over all `schema_name` entries in `public.tenants` inside an Alembic migration, raising lock-time and partial-failure concerns at high tenant counts.

## 3. Assumptions About Open Details
- **Tenant offboarding**: Soft-disable via `tenants.is_active = false` so API access stops immediately while preserving booking history.
- **Transport authentication**: `streamable-http` / `sse` authenticate per-request via `Authorization: Bearer` or `X-API-Token` headers; `stdio` has no HTTP headers, so it reads `TABLETAP_TOKEN` from the process environment.
- **Timezones & intervals**: All timestamps normalize to UTC (`list_bookings` filters by UTC calendar day). Bookings last 2 hours over half-open `[starts_at, ends_at)` ranges, allowing back-to-back bookings (`18:00–20:00`, `20:00–22:00`), and `cancelled` bookings immediately release their slot.
