# Decision Notes — TableTap Schema-per-Tenant MCP Server

## 1. Two Key Decisions and Rejected Alternatives

### Decision 1: PostgreSQL GiST Exclusion Constraint for Concurrency

**Decision:** Enforce booking conflict prevention at the database level using a PostgreSQL `EXCLUDE USING gist` constraint on `table_id` and overlapping `tstzrange(starts_at, ends_at, '[)')` ranges, applying only to confirmed bookings.

**Rejected alternative:** Application-only overlap checks using `SELECT` before `INSERT`. Two simultaneous requests can both pass the check before either inserts its booking. Database-level enforcement provides a reliable concurrency guarantee.

### Decision 2: Transaction-scoped Tenant Schema Selection

**Decision:** Resolve the caller's token through the central tenant registry, validate the tenant schema name, and execute `SET LOCAL search_path` within the tenant transaction.

**Rejected alternative:** Separate SQLAlchemy engines and connection pools for every tenant, or manually specifying the schema in every query. Separate pools increase connection-management overhead, while manually specifying schemas throughout the application increases the risk of incorrect tenant selection. Transaction-scoped `SET LOCAL` ensures the setting does not persist after the transaction ends.

## 2. Least Certain Part

**Cross-schema database migrations over time:** Alembic tracks the central registry, while tenant-specific tables are created in individual schemas. As the number of tenants grows, future changes to tenant tables must be applied across all existing tenant schemas. A failure partway through this process could leave tenants on different schema versions. A more robust migration orchestration strategy would be necessary at larger scale.

## 3. Assumptions About Open Details

- **Tenant offboarding:** Tenants are soft-disabled by setting `is_active = false`. This immediately prevents further API access while retaining their schemas and booking history.
- **Transport authentication:** HTTP requests authenticate using `Authorization: Bearer` or `X-API-Token`. STDIO requests use `TABLETAP_TOKEN` from the process environment because HTTP headers are unavailable.
- **Timezone handling:** Incoming timestamps are normalized to UTC. `list_bookings(date)` interprets the supplied date as a UTC calendar date.
- **Booking duration and intervals:** Every booking lasts exactly two hours. Time ranges use the half-open interval `[starts_at, ends_at)`, allowing back-to-back bookings without overlap.
- **Cancellation:** Cancelling a confirmed booking changes its status to `cancelled`, immediately releasing the time slot for another booking.