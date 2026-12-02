# Decision Notes — TableTap Schema-per-Tenant MCP Server

## 1. Two Key Decisions & Rejected Alternatives

### Decision 1: PostgreSQL `EXCLUDE USING gist` Constraint for Concurrency
- **Decision**: Enforce no-double-booking inside PostgreSQL using `EXCLUDE USING gist (table_id WITH =, tstzrange(starts_at, ends_at, '[)') WITH &&) WHERE (status = 'confirmed')`.
- **Rejected Alternative**: Application-level overlap queries (`SELECT` before `INSERT` or `SELECT ... FOR UPDATE`). Python-only checks race under simultaneous requests, and row locks on non-existent future rows don't prevent concurrent inserts into the same empty slot without coarser table locks.

### Decision 2: `SET LOCAL search_path TO "<schema>"` per Transaction
- **Decision**: Validate `schema_name` against a strict regex (`^[a-z][a-z0-9_]{1,62}$`) and run `SET LOCAL search_path TO "<schema>"` (without `public`) at the start of every tenant transaction.
- **Rejected Alternative**: Maintaining separate SQLAlchemy engines per tenant or passing `schema_name` into every query. Per-tenant connection pools do not scale as restaurants grow, and `SET LOCAL` automatically resets on transaction end so pooled connections cannot leak tenant context.

## 2. Least Certain Part
- **Cross-schema DDL migrations as tenants grow**: Alembic tracks `public.tenants`, while `provision_tenant()` creates each tenant's `tables` and `bookings` via `Base.metadata.create_all` with `schema_translate_map`. Adding a new column to `bookings` later would require iterating over all active `schema_name` values in `public.tenants` inside an Alembic migration, which introduces partial-failure and lock-duration considerations at larger tenant counts.

## 3. Assumptions About Open Details
- **Offboarding a restaurant**: Soft-disable via `tenants.is_active = false` so API access stops immediately while preserving booking history for audit/compliance.
- **Timezones**: All `starts_at` and `ends_at` values are stored and queried in UTC (`date` in `list_bookings` is interpreted as a UTC calendar day).
- **Booking boundaries**: Every booking lasts exactly 2 hours using a half-open range `[starts_at, ends_at)` so back-to-back reservations (e.g., `18:00–20:00` and `20:00–22:00`) are allowed, and cancelled bookings (`status = 'cancelled'`) immediately free their slot.
