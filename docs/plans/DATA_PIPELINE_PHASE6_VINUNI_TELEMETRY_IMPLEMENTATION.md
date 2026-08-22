---
title: "P-036 Data Pipeline Phase 6: VinUni Private Data and Telemetry Replay"
description: "Private-data boundary, canonical telemetry, offline replay và runtime ingestion"
date: 2026-08-22
status: "approved"
weight: 16
---

## 1. Preconditions

Phase 5 is present and its profile-backed Product and benchmark tests pass.
The default Product path remains `legacy` / `simulation`; Phase 6 is additive.

No approved VinUni private snapshot was found in this repository. No OCPP
protocol version, endpoint, authorization mechanism, or sandbox environment
was found in source or documentation.

## 2. Implemented

- `adapters/vinuni.py`: private historical-session mapping, snapshot metadata,
  schema discovery, checksum helper, and keyed HMAC pseudonymization.
- Protocol-neutral canonical telemetry events and operational status vocabulary.
- Offline JSONL replay parser for project-authored, OCPP-like test fixtures.
- Idempotent telemetry ingestion into `InMemoryAuthoritativeNetworkState` by
  reusing `process_runtime_message()` and existing `ChargerFaulted` /
  `ChargerRecovered` transitions.
- Explicit `telemetry_replay` Product mode. It can replay a local fixture but
  does not open a socket and cannot issue a charger command.

## 3. VinUni Data Availability

**NO APPROVED VINUNI DATA AVAILABLE - TEST FIXTURE ONLY.**

No raw VinUni record, inventory export, site-cap value, or historical session
was added to Git. `data/manifests/vinuni_private_source_template.json` is a
metadata template only. `data/private/` is ignored.

## 4. VinUni Schema Mapping

The adapter takes caller-supplied field names and maps only fields needed by
the shared `CanonicalChargingSession` contract. It does not invent a VinUni
CSV, database, or telemetry schema. `discover_vinuni_schema()` reports
observed, unmapped, and missing required canonical fields before ingestion.

## 5. Data Classification and Privacy

`PUBLIC`, `INTERNAL`, `CONFIDENTIAL`, `PERSONAL`, and `UNKNOWN` are explicit
classifications. Unknown data is private by default. Unmapped source columns
do not cross the adapter boundary, so student IDs, email addresses, RFID IDs,
plates, VINs, and account identifiers are not retained by canonical sessions.

## 6. Pseudonymization

When stable identity is required, `pseudonymous_actor_id()` uses
`HMAC-SHA256(secret, source_identifier)`. The secret must come from an approved
environment or secret mechanism; it is not placed in manifests, source, Git,
or logs. Pseudonymization is not claimed to be anonymization.

## 7. Canonical Telemetry Model

`CanonicalTelemetryEvent` carries source and received timestamps, optional
source identity/sequence, station/charger identity, event type, optional
measurements and units, a mapped runtime minute, provenance, and quality flags.
Supported runtime-changing types are `FAULT_OBSERVED` and
`RECOVERY_OBSERVED`; unsupported status/meter/session events remain canonical
but are ignored by the current runtime boundary.

## 8. OCPP Version Decision

**NOT CONFIRMED - LIVE ADAPTER DEFERRED.**

There is no OCPP 1.6J or 2.0.1 decision in the repository. Consequently this
phase contains no protocol-specific OCPP implementation, WebSocket listener,
endpoint, TLS configuration, credential, or hardware write command.

## 9. Telemetry Replay

`data/demo/telemetry/ocpp_like_replay.jsonl` is a project-authored synthetic
fixture. Its canonical provenance is `PURE_SYNTHETIC`, never REAL telemetry.
Replay is deterministic and offline. Duplicate event IDs are idempotent;
unknown resources, invalid mappings, stale source timestamps, and conflicting
runtime transitions are quarantined as structured outcomes.

## 10. Live Connection Status

**NOT ATTEMPTED.** No approved endpoint or sandbox was available, and no
network connection was attempted.

## 11. Runtime Integration

`TelemetryRuntimeIngestor` is the only new application boundary. It validates
resource identity and ordering, builds a complete `RuntimeObservation`, calls
the existing runtime orchestration, and commits only an applied typed result to
the authoritative state owner. Optimizer, verifier, network offers, simulator,
and Agent do not parse raw telemetry.

## 12. Fault and Recovery Integration

Replay fault events use the existing `ChargerFaulted` transition; recovery uses
the existing `ChargerRecovered` transition. A real future telemetry event must
be marked `REAL`; the replay fixture is not. Existing runtime remains the owner
of blocked-session and remaining-energy semantics.

## 13. M3 and Rerouting Integration

After an applied event, `latest_network_state()` exposes the updated canonical
charger status to M3. No raw telemetry reaches M3. Existing reroute logic is
not rewritten or auto-committed; a telemetry fault only supplies the runtime
disruption input. Full live-session reroute validation remains a production
integration gap because no approved telemetry/session source exists.

## 14. Product Integration

`ProductDemoService(runtime_mode="telemetry_replay")` provides an explicit
offline replay method. Default mode is still `simulation`; `live_telemetry` is
rejected. Product read models expose only mode/source metadata, never raw
payloads, private identifiers, or secrets.

## 15. Provenance

| Data | Label |
|---|---|
| Project-authored replay payload | `PURE_SYNTHETIC` |
| Canonical replay event | `PURE_SYNTHETIC` |
| Future observed telemetry | `REAL` |
| Future approved VinUni direct field | `REAL` |
| Derived local feature | `DERIVED` |
| Existing ACN workload | `CALIBRATED_SYNTHETIC` |
| OSM/OSRM travel | `DERIVED` |

## 16. Security and Privacy Controls

- No private raw data, telemetry cache, token, or credential is committed.
- `data/private/`, raw telemetry, and processed telemetry are ignored.
- No arbitrary endpoint, disabled TLS validation, public listener, or socket
  connection is present.
- There is no remote start/stop, power profile, reservation, reset, unlock, or
  other hardware-control code.
- Quarantine retains event IDs and reason codes, not raw payloads or PII.

## 17. Tests

Focused verification completed:

```text
pytest tests/test_data_pipeline/test_phase6_vinuni_telemetry.py tests/test_product/test_product_mvp.py -q
29 passed in 98.01s
ruff check src tests: passed
python -m compileall -q src: passed
```

The focused telemetry tests cover private mapping/PII dropping, HMAC
pseudonymization, schema discovery, fault/recovery replay, idempotency, stale
event rejection, unknown-resource quarantine, M3-facing state freshness, and
explicit Product replay mode.

Full relevant regression completed after implementation:

```text
pytest tests/test_data_pipeline tests/test_domain tests/test_simulation tests/test_optimization tests/test_network_offers tests/test_runtime tests/test_product tests/test_evaluation tests/test_api -q
373 passed in 323.14s
ruff check src tests: passed
python -m compileall -q src: passed
git diff --check: passed
```

## 18. Remaining Synthetic or Calibrated Fields

No VinUni hardware, site-cap, historical session, origin, or telemetry field
is present. Station topology/site cap/origins remain profile controlled;
behavior remains ACN-calibrated; travel remains OSRM-derived; Phase 4 fault
schedules remain synthetic when replay is not used.

## 19. Known Limitations

- No approved private data was validated.
- No OCPP version is confirmed.
- Replay requires an explicit mapping from event time to P-036 runtime minute;
  live clock reconciliation is deferred.
- Meter/session telemetry is preserved canonically but has no runtime mutation
  until approved semantics and runtime contracts exist.

## 20. Production Gaps

Approval, data-processing agreement, source schema, retention policy, secret
manager, endpoint allowlist, OCPP protocol/version, authenticated sandbox,
TLS/client certificate policy, monitoring, operational runbook, and live
session reconciliation are required before live telemetry.

## 21. REUSE / MODIFY / ADD

| Component | Action |
|---|---|
| Canonical contracts | EXTEND |
| ScenarioProvider | REUSE |
| VinUni adapter | ADD |
| Telemetry contracts/replay | ADD |
| Runtime transitions | REUSE |
| M3 / Verifier / Network Offers | REUSE |
| Product | MODIFY lightly |
| Agent / Simulator | REUSE |

## 22. Recommended Next Steps

First obtain written approval and an anonymized schema/sample. Then confirm
the OCPP version and sandbox transport contract. Validate replay semantics with
that sandbox before considering any live read-only connection. Hardware control
is outside this phase.
