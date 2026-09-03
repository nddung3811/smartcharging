# P-036 MVP reference data

These small, tracked JSON datasets are immutable import inputs. PostgreSQL `vehicle_models`, seeded by the migration chain and governed by immutable specification versions, is the sole runtime vehicle-catalog authority.

| File | Purpose |
|---|---|
| `vehicle_catalog.json` | Approved reference manifest mapped onto the canonical model codes already used by `final`; its `vehicle_id` values are import aliases, not runtime identities. |
| `operator_tariff_profiles.json` | Time-of-use **operator electricity procurement costs** in VND. These are not driver prices, revenue, profit, or enterprise contracts. |
| `station_tariff_assignments.json` | One default tariff profile plus sparse station-specific contract overrides. |

Every file has `schema_version`, deterministic `dataset_version` (`p036-demo-v1`), `effective_from`, market, and provenance. Vehicle records carry field provenance: values retained from the existing P-036 official-spec curation are `PUBLIC_SOURCE`; deterministic fill values are `P036_SIMULATED`. No external retrieval timestamp is claimed. Tariff values and assignments are explicitly `P036_SIMULATED`.

Run `python scripts/import_reference_data.py --dry-run` to validate connectors and kW/kWh values and review the versioned import report. A record with the same canonical technical specification is a no-op. A sufficiently authoritative technical change creates a new published version and retires the previous one; it never edits the published technical version in place. Simulated or unclear conflicts are reported and not published. Re-running a successful import does not create another semantic version.

The importer does not create charger templates or derive them from station-discovery power. Tariff profiles are imported separately from vehicle technical authority; normalized station-code lookup resolves an explicit override before the default profile. An enterprise integration can replace these explicit import inputs with governed fleet and EMS/billing sources without changing canonical domain inputs, the verified engine, or workflow state.
