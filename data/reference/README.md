# P-036 MVP reference data

These small, tracked JSON datasets are immutable inputs loaded and validated once when the Product service is composed.

| File | Purpose |
|---|---|
| `vehicle_catalog.json` | Vietnam-demo EV variants and the battery/power/connector fields used to derive canonical request inputs. |
| `operator_tariff_profiles.json` | Time-of-use **operator electricity procurement costs** in VND. These are not driver prices, revenue, profit, or enterprise contracts. |
| `station_tariff_assignments.json` | One default tariff profile plus sparse station-specific contract overrides. |

Every file has `schema_version`, deterministic `dataset_version` (`p036-demo-v1`), `effective_from`, market, and provenance. Vehicle records carry field provenance: values retained from the existing P-036 official-spec curation are `PUBLIC_SOURCE`; deterministic fill values are `P036_SIMULATED`. No external retrieval timestamp is claimed. Tariff values and assignments are explicitly `P036_SIMULATED`.

The Product layer uses `VehicleCatalog` for deterministic listing/O(1) lookup and SOC-to-request derivation. `TariffProvider` indexes profiles and station assignments, resolves override then default, and expands recurring minute-of-day periods into the absolute windows already supported by M5 economics.

An enterprise integration replaces these repository/provider implementations with a fleet repository and EMS/billing tariff API. Canonical Product/domain inputs, optimizer, verifier, workflow, and Driver business flow do not change.
