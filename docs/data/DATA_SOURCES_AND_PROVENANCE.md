# P-036 data sources and provenance

This manifest audits data consumed or displayed by the current Driver, Operator, Product/API, optimizer, runtime, and benchmark surfaces. `SOURCE_DERIVED` means retained from a named source snapshot; `DERIVED` means computed from authoritative inputs; `P036_SIMULATED` means deterministic project-authored demo data; `UNKNOWN` is used where the upstream record does not establish the field; `FUTURE_ENTERPRISE` identifies a replacement boundary, not current truth.

| Data family | Current source | Current classification | Runtime authority | Provenance | Future enterprise replacement |
|---|---|---|---|---|---|
| Station identity, name, address, coordinates, operator/province/commune | Existing processed station registry assembled from VGreen/canonical supply inputs; nullable fields remain null | SOURCE_DERIVED or UNKNOWN per registry record | Station registry for discovery; request-scoped Product snapshot after composition | Registry `provenance`/`config_src` | Enterprise station inventory DB/API |
| Station max-power and site power | Existing canonical/processed registry fields | SOURCE_DERIVED where supplied; UNKNOWN records are excluded by registry validation | Product-composed `Station` and runtime snapshot | Registry source/config metadata | Enterprise asset/EMS inventory |
| Charger count | Existing canonical/processed registry | SOURCE_DERIVED where supplied | Product-composed station snapshot | Registry provenance | Enterprise asset inventory/OCPP device model |
| Connector configuration | Explicit source plug standard where available; deterministic CCS2 enrichment only for source rows marked ambiguous DC | SOURCE_DERIVED or P036_SIMULATED | Product-composed charger compatibility | `connector_provenance`, including `P036_SIMULATED` | Enterprise connector/device inventory |
| Road distance and travel time | One batched OSRM Table response over bounded Haversine preselection | DERIVED | Request-scoped road matrix; OSRM evidence is authoritative for displayed travel | `routing_source=OSRM_TABLE`; Haversine is internal preselection only | Enterprise routing provider or managed OSRM |
| Request required energy | Direct canonical input, or battery usable capacity × SOC delta / 100 | DERIVED | Canonical Product/`EVRequest` request | Vehicle field provenance + catalog dataset version | Fleet/vehicle API plus user request |
| Request max charge power and connector | Direct canonical input, or selected vehicle DC specification | DERIVED | Canonical Product/`EVRequest` request | Vehicle field provenance + catalog dataset version | Enterprise fleet repository |
| Vehicle identity/specification | `data/reference/vehicle_catalog.json`; public values retained from the existing P-036 curation, uncertain variant fields explicitly filled for demo | SOURCE_DERIVED and P036_SIMULATED by field | Immutable `VehicleCatalog` record | `PUBLIC_SOURCE`/`P036_SIMULATED` field metadata, `p036-demo-v1` | Enterprise vehicle/fleet repository |
| SOC/request derivation | User-supplied current/target SOC plus catalog usable capacity | DERIVED | Product input derivation only; SOC is **not** runtime physical truth | Catalog field provenance and deterministic formula | Vehicle telemetry/fleet adapter may supply input SOC |
| Operator electricity procurement tariff | `data/reference/operator_tariff_profiles.json` deterministic Vietnam-demo TOU profiles | P036_SIMULATED | `TariffProvider` profile resolved at the request/station composition boundary | `P036_SIMULATED`, `p036-demo-v1`, VND, `Asia/Ho_Chi_Minh` | Enterprise EMS/procurement/billing tariff API |
| Station-to-tariff association | Default plus sparse overrides in `station_tariff_assignments.json` | P036_SIMULATED | `TariffProvider`: station override, otherwise default | `P036_SIMULATED`, `p036-demo-v1` | Station contract mapping from enterprise EMS/billing |
| Economics | M5 evaluation of exact verified charging slices against resolved procurement tariff windows | DERIVED | M5 read-only economic evidence; never feasibility authority | Carries profile/dataset IDs, reference provenance and M5 input provenance | Enterprise tariff inputs through the same provider boundary |
| Operational charger status | P-036 runtime simulation or recorded telemetry replay in configured demo mode | P036_SIMULATED | Runtime state and committed runtime transitions | Runtime/telemetry replay source markers | Live OCPP/telemetry adapter |
| Runtime charging sessions | P-036 runtime lifecycle seeded from an accepted verified plan | P036_SIMULATED | Runtime session state | Runtime event/source evidence | Live OCPP/session service |
| Remaining energy | Runtime observations and validated transition state | P036_SIMULATED in demo/replay | `remaining_energy_kwh` is the sole charging-progress authority | Runtime observation/event provenance | Vehicle/OCPP meter telemetry |
| Fault and recovery events | Demo control or offline telemetry replay | P036_SIMULATED | Runtime transition authority; workflow consumes resulting committed state | `RUNTIME`, `SIMULATION`, or `TELEMETRY_REPLAY` event source | Live OCPP/operations event stream |
| Acceptance, freshness and revalidation | Current offer evidence plus latest authoritative state | DERIVED | Workflow is authority; `ActionProposal` remains non-binding | Source version/evidence reference | Enterprise transaction/workflow adapter |
| Benchmark and policy comparison | Seeded P-036 scenarios, documented source snapshots, and calculated metrics | P036_SIMULATED and DERIVED | Offline evaluation pipeline only; not live Product truth | Benchmark manifest/run provenance | Enterprise historical evaluation dataset |

## Boundaries and limitations

- Live OCPP, live occupancy, enterprise billing, customer retail price, revenue and profit are not present. Those are `FUTURE_ENTERPRISE`, never silently inferred.
- M5 already splits exact charging slices at tariff-window boundaries. Product composition therefore supplies recurring TOU windows covering each evaluated schedule; it does not charge a crossing schedule solely at its start price.
- Reference data is parsed and schema/provenance validated once per repository/provider instance, then served through immutable tuples and mapping indexes. No vehicle/tariff internet call occurs on a user request.
- The generated/processed station registry remains under the repository's ignored-data policy and is not duplicated into tracked reference JSON.
- Runtime state remains authoritative for physical transitions, verifier evidence remains authoritative for feasibility, and workflow remains authoritative for acceptance/freshness/revalidation. Economics cannot make an infeasible plan feasible.

## Final MVP gap decision

The audit found and closed two small reference/config gaps: the Product hard-coded test-currency station prices, and location-composed stations lacked a configured tariff. These now resolve through versioned VND profiles with truthful provenance. **NO ADDITIONAL MVP REFERENCE-DATA GAP IDENTIFIED.**
