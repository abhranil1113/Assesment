# Decision Notes — TableTap Schema-per-Tenant MCP Server

## 1. Two Key Decisions & Rejected Alternatives

### Decision 1: PostgreSQL `EXCLUDE USING gist` Constraint for Concurrency
- **Choice:** Enforce no-double-booking at the database level using a PostgreSQL `EXCLUDE USING gist (table_id WITH =, tstzrange(starts_at, ends_at, '[)') WITH &&) WHERE (status = 'confirmed')` constraint.
- **Rejected Alternative:** Application-level `SELECT ... FOR UPDATE` or checking for overlaps in Python before `INSERT`. Application-level checks alone are vulnerable to race conditions when two requests arrive simultaneously, whereas `EXCLUDE USING gist` guarantees mutual exclusion atomically inside PostgreSQL.

### Decision 2: `SET LOCAL search_path` per Transaction for Tenant Isolation
- **Choice:** Resolve the caller's token to `schema_name` in `public.tenants`, then execute `SET LOCAL search_path TO "<schema_name>"` at the start of each database transaction.
- **Rejected Alternative:** Passing `schema_name` as a parameter to every SQL query or maintaining separate SQLAlchemy engines per tenant. `SET LOCAL` scopes the schema strictly to the current transaction (preventing connection-pool leakage) and keeps all queries simple and uniform.

## 2. Least Certain Part
- **Dynamic schema migrations at scale:** `provision_tenant()` creates new tenant schemas using `Base.metadata.create_all(...)`, while Alembic tracks `public.tenants`. If we later alter `bookings` or `tables`, we would need a loop in Alembic's `upgrade()` to apply `ALTER TABLE` across all existing tenant schemas.

## 3. Assumptions About Open Details
- **Offboarding a restaurant:** Soft-delete via `tenants.is_active = false` so existing booking history is preserved for audit/compliance, while immediately blocking all API access.
- **Timezone:** All timestamps (`starts_at`, `ends_at`) are normalized to UTC.
- **Booking duration & boundaries:** Every booking lasts exactly 2 hours, using half-open intervals `[starts_at, ends_at)` so back-to-back bookings (e.g., `18:00–20:00` and `20:00–22:00`) are allowed.
