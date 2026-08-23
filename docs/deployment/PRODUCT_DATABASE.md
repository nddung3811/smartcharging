# Product database runbook

P-036 uses PostgreSQL for deployed Product state and permits SQLite only for local development and disposable tests.

## Configuration

- `DATABASE_URL=postgresql+psycopg://...` in deployed environments.
- `DATABASE_URL=sqlite:///./data/app.db` is allowed only when `APP_ENV` is not `production`.
- Never commit a real password or connection string. Compose deliberately has no password default.

## Migration

Run migrations explicitly as a release step. In Compose, the one-shot `migrate`
service must complete before API, worker, or scheduler start:

```powershell
docker compose run --rm migrate
```

Outside Compose:

```powershell
python -m alembic upgrade head
```

Rollback the current revision only after confirming the target database and backup:

```powershell
python -m alembic downgrade -1
```

Application workers do not run migrations during boot. This avoids concurrent DDL and keeps rollback ownership explicit.

Import the versioned station snapshot after migration (the operation is idempotent for an unchanged snapshot):

```powershell
python -m scripts.import_station_catalog
```

The importer stores the source snapshot separately from any future live telemetry. A successful import does not imply that a station is online, available, or healthy.

## Local PostgreSQL

When a Docker-compatible daemon is available:

```powershell
docker compose up -d postgres
$env:DATABASE_URL = "postgresql+psycopg://p036:<url-encoded-password>@localhost:5432/p036"
python -m alembic upgrade head
```

The Compose database is not published to the host by default. Add a temporary localhost-only port override for manual host-side migration, or run Alembic from the backend container. Do not publish it on a public interface.

## Reset semantics

Page refresh and the `Làm mới` UI action are reads and never delete database rows. Demo reset is an explicit, session-scoped command. Production reset must be disabled or protected by an administrative environment guard.
