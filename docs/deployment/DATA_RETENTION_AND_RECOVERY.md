# Data retention, backup, and recovery

## Retention policy

- Product requests, selections, optimization runs, offers, and business events: 90 days by default.
- Driver/operator conversation turns: 30 days by default; do not place secrets or unnecessary personal data in chat.
- HTTP application logs: 14 days; logs exclude bodies, query strings, passwords, and bearer tokens.
- PostgreSQL backups: daily, encrypted by the deployment platform, 14 daily copies plus 3 monthly copies.

Retention deletion is not automatic in this release. A deployment owner must approve
the scheduled cleanup after legal/privacy requirements are confirmed. Browser refresh
never deletes data. The Driver demo reset remains session-scoped, and legacy global
demo controls are rejected in production.

## Backup

Run from an environment containing compatible PostgreSQL client tools:

```powershell
python -m scripts.manage_product_backup backup D:\backups\p036-20260824.dump
python -m scripts.manage_product_backup verify D:\backups\p036-20260824.dump
```

The script passes the password through `PGPASSWORD`, not command arguments, and refuses
to overwrite an existing backup unless `--overwrite` is explicit.

## Restore rehearsal

Restore only into a newly created empty rehearsal database, never over the active database:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://p036:<encoded-password>@postgres:5432/p036_restore_rehearsal"
python -m scripts.manage_product_backup restore D:\backups\p036-20260824.dump --confirm-empty-target
python -m alembic current
```

Then compare counts for `product_requests`, `product_events`, `optimization_runs`, and
`station_catalog`, exercise `/ready`, and delete the rehearsal database through the
deployment database administration process. Record backup checksum, source revision,
restore duration, row counts, and operator in the release evidence.

The current Windows test host has neither a Docker daemon nor PostgreSQL client tools,
so a real PostgreSQL backup/restore rehearsal cannot be claimed from this host. The
release remains blocked on that operational evidence until run in staging.
