# SmartCharging Database ERD

ERD này được đối chiếu với `src/db/models/` và metadata SQLAlchemy hiện tại. PostgreSQL là nguồn dữ liệu chuẩn cho domain, verified evidence và LangGraph checkpoint.

## Quan hệ tổng thể

```mermaid
erDiagram
    CHARGING_STATIONS ||--o{ CHARGERS : contains
    CHARGER_TYPES ||--o{ CHARGERS : defines
    CHARGERS ||--|{ CHARGER_CONNECTORS : exposes

    USERS ||--o{ VEHICLES : owns
    VEHICLE_MODELS ||--o{ VEHICLES : defines
    USERS ||--o{ CHARGING_REQUESTS : creates
    VEHICLES ||--o{ CHARGING_REQUESTS : requested_for
    CHARGING_STATIONS o|--o{ CHARGING_REQUESTS : preferred_by

    CHARGING_REQUESTS ||--o{ CHARGING_SCHEDULES : versioned_as
    CHARGING_STATIONS ||--o{ CHARGING_SCHEDULES : hosts
    CHARGERS ||--o{ CHARGING_SCHEDULES : assigned_to
    CHARGER_CONNECTORS ||--o{ CHARGING_SCHEDULES : reserves
    CHARGING_SCHEDULES ||--|{ SCHEDULE_SLOTS : contains

    CHARGING_REQUESTS o|--o{ CHARGING_SESSIONS : produces
    CHARGING_SCHEDULES o|--o{ CHARGING_SESSIONS : realizes
    VEHICLES ||--o{ CHARGING_SESSIONS : participates_in
    CHARGING_STATIONS ||--o{ CHARGING_SESSIONS : hosts
    CHARGERS ||--o{ CHARGING_SESSIONS : supplies
    CHARGER_CONNECTORS ||--o{ CHARGING_SESSIONS : occupies

    USERS ||--o{ VERIFIED_OFFERS : receives
    CHARGING_REQUESTS ||--o{ VERIFIED_OFFERS : evaluated_for
    CHARGING_STATIONS ||--o{ VERIFIED_OFFERS : proposes
    CHARGERS ||--o{ VERIFIED_OFFERS : allocates
    CHARGER_CONNECTORS ||--o{ VERIFIED_OFFERS : allocates
    OPTIMIZATION_RUNS o|--o{ VERIFIED_OFFERS : produces
    USERS ||--o{ OPTIMIZATION_RUNS : owns
    CHARGING_REQUESTS ||--o{ OPTIMIZATION_RUNS : audits
    VERIFIED_OFFERS ||--o| VERIFIED_ACTION_PROPOSALS : accepted_as
    USERS ||--o{ VERIFIED_ACTION_PROPOSALS : owns
    CHARGING_REQUESTS ||--o{ VERIFIED_ACTION_PROPOSALS : commits_for

    USERS ||--o{ CONVERSATIONS : owns
    CONVERSATIONS ||--o{ MESSAGES : contains
    USERS ||--o{ NOTIFICATIONS : receives
    USERS ||--o{ APPROVAL_REQUESTS : decides
    CONVERSATIONS o|--o{ APPROVAL_REQUESTS : contextualizes
    CHARGING_SESSIONS o|--o{ APPROVAL_REQUESTS : controls
    CHARGING_STATIONS o|--o{ APPROVAL_REQUESTS : concerns

    CHARGING_STATIONS ||--o{ ELECTRICITY_TARIFFS : prices_input
    CHARGING_STATIONS o|--o{ PRICING_POLICIES : prices_resident
    CHARGING_STATIONS ||--o{ GRID_TELEMETRY : reports
    CHARGERS ||--o{ CHARGER_TELEMETRY : reports
    CHARGER_CONNECTORS o|--o{ CHARGER_TELEMETRY : measures
    CHARGING_SESSIONS o|--o{ CHARGER_TELEMETRY : samples

    DATA_IMPORT_SNAPSHOTS ||--o{ STATION_DISCOVERY_RECORDS : contains
    CHARGING_STATIONS o|--o{ STATION_DISCOVERY_RECORDS : promoted_as
```

## Identity, catalog và hạ tầng

```mermaid
erDiagram
    USERS {
        UUID id PK
        VARCHAR email UK
        VARCHAR password_hash
        VARCHAR full_name "nullable"
        user_role role
        BOOLEAN is_active
        UUID preferred_station_id FK "nullable"
        NUMERIC max_search_radius_km
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    VEHICLE_MODELS {
        UUID id PK
        VARCHAR code "UK with specification_version"
        VARCHAR manufacturer
        VARCHAR display_name
        VARCHAR variant "nullable"
        NUMERIC battery_capacity_kwh
        NUMERIC max_ac_power_kw "nullable"
        NUMERIC max_dc_power_kw "nullable"
        JSONB connector_types
        NUMERIC charging_efficiency
        NUMERIC energy_consumption_kwh_per_100_km
        VARCHAR source
        INTEGER specification_version
        catalog_status status
        JSONB metadata_json "nullable"
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    VEHICLES {
        UUID id PK
        UUID user_id FK
        UUID vehicle_model_id FK
        VARCHAR license_plate "nullable; UK with user_id"
        NUMERIC battery_capacity_kwh
        NUMERIC max_charging_power_kw
        connector_type connector_type
        NUMERIC current_soc "nullable"
        NUMERIC charging_efficiency
        NUMERIC energy_consumption_kwh_per_100_km
        BOOLEAN is_active
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    CHARGER_TYPES {
        UUID id PK
        VARCHAR code "UK with specification_version"
        VARCHAR display_name
        charging_mode charging_mode
        NUMERIC rated_power_kw
        INTEGER connector_count
        VARCHAR connector_type
        NUMERIC connector_max_power_kw
        JSONB power_sharing_policy
        VARCHAR source
        INTEGER specification_version
        catalog_status status
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    CHARGING_STATIONS {
        UUID id PK
        VARCHAR code UK
        VARCHAR provisioning_key "nullable; UK"
        VARCHAR name
        VARCHAR address "nullable"
        NUMERIC latitude
        NUMERIC longitude
        VARCHAR timezone
        station_status status
        NUMERIC grid_power_limit_kw
        NUMERIC reserved_power_kw
        JSONB operating_hours "nullable"
        JSONB metadata_json "nullable"
        TIMESTAMPTZ deleted_at "nullable"
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    CHARGERS {
        UUID id PK
        UUID station_id FK
        UUID charger_type_id FK
        VARCHAR code UK
        VARCHAR name "nullable"
        charger_status status
        connector_type connector_type
        NUMERIC max_power_kw
        NUMERIC current_power_kw
        VARCHAR location "nullable"
        BOOLEAN is_enabled
        TIMESTAMPTZ last_seen_at "nullable"
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    CHARGER_CONNECTORS {
        UUID id PK
        UUID charger_id FK
        INTEGER connector_number "UK with charger_id"
        connector_type connector_type
        NUMERIC max_power_kw
        NUMERIC current_power_kw
        connector_status status
        TIMESTAMPTZ last_seen_at "nullable"
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    CHARGING_STATIONS ||--o{ CHARGERS : contains
    CHARGER_TYPES ||--o{ CHARGERS : defines
    CHARGERS ||--|{ CHARGER_CONNECTORS : exposes
    USERS ||--o{ VEHICLES : owns
    VEHICLE_MODELS ||--o{ VEHICLES : defines
    CHARGING_STATIONS o|--o{ USERS : preferred_by
```

## Discovery và provenance

```mermaid
erDiagram
    DATA_IMPORT_SNAPSHOTS {
        UUID id PK
        VARCHAR dataset_name "UK with version/profile; UK with checksum/profile"
        VARCHAR dataset_version
        VARCHAR checksum_sha256
        JSONB source_identity
        VARCHAR capability_profile_version
        VARCHAR status
        INTEGER source_row_count
        INTEGER valid_row_count
        INTEGER rejected_row_count
        JSONB report_json "nullable"
        TIMESTAMPTZ started_at
        TIMESTAMPTZ completed_at "nullable"
    }

    STATION_DISCOVERY_RECORDS {
        UUID id PK
        UUID snapshot_id FK "UK with source_record_id"
        VARCHAR source_record_id
        VARCHAR station_code
        VARCHAR name
        VARCHAR operator "nullable"
        VARCHAR province_code "nullable"
        NUMERIC latitude
        NUMERIC longitude
        VARCHAR h3_r8 "nullable"
        VARCHAR raw_current_type "nullable"
        NUMERIC raw_max_power_kw "nullable"
        INTEGER raw_connector_count
        JSONB raw_connector_types
        VARCHAR vehicle_class "nullable"
        VARCHAR source_status
        JSONB raw_payload
        VARCHAR capability_profile_version
        VARCHAR capability_profile_kind
        JSONB capability_connector_types
        NUMERIC demo_site_power_kw
        JSONB demo_equipment
        JSONB capability_provenance
        VARCHAR promotion_status
        UUID operational_station_id FK "nullable"
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    DATA_IMPORT_SNAPSHOTS ||--o{ STATION_DISCOVERY_RECORDS : contains
    CHARGING_STATIONS o|--o{ STATION_DISCOVERY_RECORDS : promoted_as
```

Discovery là projection có provenance phục vụ tìm kiếm và demo promotion; chỉ
`charging_stations` cùng topology operational mới là nguồn cho verified solve.

## Request, verified decision và schedule

```mermaid
erDiagram
    CHARGING_REQUESTS {
        UUID id PK
        UUID user_id FK
        UUID vehicle_id FK
        NUMERIC current_soc
        NUMERIC target_soc
        NUMERIC required_energy_kwh "nullable"
        JSONB connector_capabilities
        TIMESTAMPTZ earliest_start_time
        TIMESTAMPTZ departure_time
        INTEGER priority
        charging_request_status status
        charging_request_source source
        VARCHAR idempotency_key "UK with user_id"
        TEXT note "nullable"
        NUMERIC origin_latitude "nullable"
        NUMERIC origin_longitude "nullable"
        NUMERIC location_accuracy_m "nullable"
        TIMESTAMPTZ location_observed_at "nullable"
        UUID preferred_station_id FK "nullable"
        NUMERIC max_search_radius_km
        BOOLEAN charge_immediately
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    VERIFIED_OFFERS {
        UUID id PK
        UUID user_id FK
        UUID request_id FK
        UUID optimization_run_id FK "nullable"
        UUID station_id FK
        VARCHAR station_name
        VARCHAR station_address "nullable"
        UUID charger_id FK
        UUID connector_id FK
        VARCHAR charger_code
        INTEGER connector_number
        VARCHAR offer_identity "UK with request_id and source_version"
        TEXT source_version
        VARCHAR status
        VARCHAR routing_source
        NUMERIC route_distance_km
        INTEGER travel_minutes
        TIMESTAMPTZ arrival_at
        TIMESTAMPTZ charging_start_at
        TIMESTAMPTZ completion_at
        JSONB solver_payload
        JSONB evidence_payload
        TIMESTAMPTZ expires_at
        TIMESTAMPTZ accepted_at "nullable"
        TIMESTAMPTZ created_at
    }

    VERIFIED_ACTION_PROPOSALS {
        UUID id PK
        UUID user_id FK
        UUID request_id FK
        UUID offer_id FK "UK"
        TEXT source_version
        VARCHAR status
        BOOLEAN non_binding
        JSONB proposal_payload
        TIMESTAMPTZ created_at
        TIMESTAMPTZ approved_at "nullable"
        TIMESTAMPTZ committed_at "nullable"
    }

    OPTIMIZATION_RUNS {
        UUID id PK
        UUID user_id FK
        UUID request_id FK
        VARCHAR trigger_reason
        JSONB input_snapshot
        VARCHAR input_hash
        TEXT network_snapshot_version "nullable"
        VARCHAR objective_version
        VARCHAR status
        INTEGER duration_ms "nullable"
        VARCHAR error_code "nullable"
        JSONB solver_metadata
        JSONB result_summary
        TIMESTAMPTZ created_at
        TIMESTAMPTZ completed_at "nullable"
    }

    CHARGING_SCHEDULES {
        UUID id PK
        UUID request_id FK "UK with version; UK with idempotency_key"
        UUID charger_id FK
        UUID station_id FK
        UUID connector_id FK
        NUMERIC route_distance_km "nullable"
        NUMERIC route_duration_minutes "nullable"
        VARCHAR route_source "nullable"
        INTEGER version
        TIMESTAMPTZ planned_start_time
        TIMESTAMPTZ planned_end_time
        TIMESTAMPTZ arrival_due_at
        TIMESTAMPTZ hold_until
        TIMESTAMPTZ released_at "nullable"
        VARCHAR release_reason "nullable"
        NUMERIC expected_energy_kwh
        NUMERIC expected_final_soc
        NUMERIC expected_cost "nullable"
        charging_schedule_status status
        VARCHAR optimization_method
        JSONB optimization_reason "nullable"
        VARCHAR idempotency_key "nullable"
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    SCHEDULE_SLOTS {
        BIGINT id PK
        UUID schedule_id FK "UK with sequence_number; UK with start_time"
        TIMESTAMPTZ start_time
        TIMESTAMPTZ end_time
        NUMERIC planned_power_kw
        NUMERIC planned_energy_kwh
        NUMERIC electricity_price "nullable"
        NUMERIC estimated_cost "nullable"
        INTEGER sequence_number
        TIMESTAMPTZ created_at
    }

    USERS ||--o{ CHARGING_REQUESTS : creates
    VEHICLES ||--o{ CHARGING_REQUESTS : requested_for
    CHARGING_STATIONS o|--o{ CHARGING_REQUESTS : preferred_by
    CHARGING_REQUESTS ||--o{ VERIFIED_OFFERS : evaluated_for
    USERS ||--o{ VERIFIED_OFFERS : receives
    CHARGING_STATIONS ||--o{ VERIFIED_OFFERS : proposes
    CHARGERS ||--o{ VERIFIED_OFFERS : allocates
    CHARGER_CONNECTORS ||--o{ VERIFIED_OFFERS : allocates
    USERS ||--o{ OPTIMIZATION_RUNS : owns
    CHARGING_REQUESTS ||--o{ OPTIMIZATION_RUNS : audits
    OPTIMIZATION_RUNS o|--o{ VERIFIED_OFFERS : produces
    VERIFIED_OFFERS ||--o| VERIFIED_ACTION_PROPOSALS : accepted_as
    CHARGING_REQUESTS ||--o{ VERIFIED_ACTION_PROPOSALS : commits_for
    CHARGING_REQUESTS ||--o{ CHARGING_SCHEDULES : versioned_as
    CHARGING_SCHEDULES ||--|{ SCHEDULE_SLOTS : contains
```

`requested_energy_kwh`, `verified_energy_kwh`, `requested_target_soc`, `expected_final_soc`, cờ partial fulfillment và economic ranking của offer hiện nằm trong `verified_offers.solver_payload`; chúng là property ở ORM chứ không phải cột vật lý riêng.

## Session, billing và telemetry

```mermaid
erDiagram
    CHARGING_SESSIONS {
        UUID id PK
        UUID request_id FK "nullable"
        UUID schedule_id FK "nullable"
        UUID charger_id FK
        UUID connector_id FK
        UUID station_id FK
        UUID vehicle_id FK
        charging_session_status status
        TIMESTAMPTZ started_at "nullable"
        TIMESTAMPTZ plugged_at "nullable"
        TIMESTAMPTZ ended_at "nullable"
        NUMERIC start_soc "nullable"
        NUMERIC end_soc "nullable"
        NUMERIC current_soc "nullable"
        NUMERIC target_soc
        NUMERIC current_power_kw
        NUMERIC delivered_energy_kwh
        NUMERIC actual_cost "nullable"
        TIMESTAMPTZ target_reached_at "nullable"
        TIMESTAMPTZ charging_completed_at "nullable"
        TIMESTAMPTZ unplugged_at "nullable"
        NUMERIC last_meter_value_kwh "nullable"
        TIMESTAMPTZ last_meter_at "nullable"
        VARCHAR soc_source
        NUMERIC energy_fee
        NUMERIC idle_fee
        NUMERIC total_amount "nullable"
        VARCHAR currency
        JSONB pricing_snapshot
        VARCHAR plug_in_event_id UK
        VARCHAR unplug_event_id "nullable; UK"
        VARCHAR session_source
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    PRICING_POLICIES {
        UUID id PK
        UUID station_id FK "nullable"
        VARCHAR name
        INTEGER version
        VARCHAR currency
        NUMERIC energy_rate_vnd_per_kwh
        JSONB idle_fee_tiers
        TIMESTAMPTZ effective_from
        TIMESTAMPTZ effective_to "nullable"
        BOOLEAN is_active
        TIMESTAMPTZ created_at
    }

    ELECTRICITY_TARIFFS {
        UUID id PK
        UUID station_id FK
        VARCHAR name
        INTEGER day_of_week
        TIME start_time
        TIME end_time
        NUMERIC price_per_kwh
        VARCHAR tariff_type
        TIMESTAMPTZ effective_from
        TIMESTAMPTZ effective_to "nullable"
        BOOLEAN is_active
        TIMESTAMPTZ created_at
    }

    GRID_TELEMETRY {
        BIGINT id PK
        UUID station_id FK
        TIMESTAMPTZ measured_at
        NUMERIC base_load_kw
        NUMERIC ev_load_kw
        NUMERIC total_load_kw
        NUMERIC power_limit_kw
        VARCHAR source
        JSONB raw_payload "nullable"
    }

    CHARGER_TELEMETRY {
        BIGINT id PK
        UUID charger_id FK
        UUID connector_id FK "nullable"
        UUID charging_session_id FK "nullable"
        TIMESTAMPTZ occurred_at
        TIMESTAMPTZ received_at
        VARCHAR source "UK with source_event_id"
        VARCHAR source_event_id
        VARCHAR processing_status
        VARCHAR processing_reason "nullable"
        VARCHAR status "nullable"
        NUMERIC power_kw "nullable"
        NUMERIC voltage "nullable"
        NUMERIC current_amp "nullable"
        NUMERIC energy_kwh "nullable"
        NUMERIC soc "nullable"
        NUMERIC connector_temperature "nullable"
        JSONB raw_payload
    }

    CHARGING_REQUESTS o|--o{ CHARGING_SESSIONS : produces
    CHARGING_SCHEDULES o|--o{ CHARGING_SESSIONS : realizes
    VEHICLES ||--o{ CHARGING_SESSIONS : participates_in
    CHARGING_STATIONS ||--o{ CHARGING_SESSIONS : hosts
    CHARGERS ||--o{ CHARGING_SESSIONS : supplies
    CHARGER_CONNECTORS ||--o{ CHARGING_SESSIONS : occupies
    CHARGING_STATIONS o|--o{ PRICING_POLICIES : prices_resident
    CHARGING_STATIONS ||--o{ ELECTRICITY_TARIFFS : prices_input
    CHARGING_STATIONS ||--o{ GRID_TELEMETRY : reports
    CHARGERS ||--o{ CHARGER_TELEMETRY : reports
    CHARGER_CONNECTORS o|--o{ CHARGER_TELEMETRY : measures
    CHARGING_SESSIONS o|--o{ CHARGER_TELEMETRY : samples
```

## Conversation, approval và audit

```mermaid
erDiagram
    CONVERSATIONS {
        UUID id PK
        UUID user_id FK
        VARCHAR title "nullable"
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    MESSAGES {
        BIGINT id PK
        UUID conversation_id FK
        message_role role
        TEXT content
        JSONB message_metadata "nullable"
        TIMESTAMPTZ created_at
    }

    APPROVAL_REQUESTS {
        UUID id PK
        UUID user_id FK
        UUID charging_session_id FK "nullable"
        UUID station_id FK "nullable"
        UUID conversation_id FK "nullable"
        approval_action_type action_type
        approval_status status
        TEXT reason
        JSONB old_value "nullable"
        JSONB proposed_value
        TEXT response_note "nullable"
        VARCHAR requested_by
        VARCHAR trigger_source
        VARCHAR trigger_reason "nullable"
        JSONB trigger_context "nullable"
        TIMESTAMPTZ expires_at "nullable"
        TIMESTAMPTZ responded_at "nullable"
        TIMESTAMPTZ executed_at "nullable"
        TIMESTAMPTZ created_at
    }

    NOTIFICATIONS {
        UUID id PK
        UUID user_id FK
        notification_type notification_type
        VARCHAR title
        TEXT content
        JSONB payload "nullable"
        BOOLEAN is_read
        TIMESTAMPTZ read_at "nullable"
        TIMESTAMPTZ popup_shown_at "nullable"
        TIMESTAMPTZ created_at
    }

    AUDIT_LOGS {
        BIGINT id PK
        VARCHAR event_type
        VARCHAR entity_type
        VARCHAR entity_id
        VARCHAR actor_type
        UUID actor_id "nullable; logical reference"
        VARCHAR request_id "nullable; correlation id"
        TEXT description "nullable"
        JSONB old_value "nullable"
        JSONB new_value "nullable"
        JSONB event_metadata "nullable"
        TIMESTAMPTZ created_at
    }

    USERS ||--o{ CONVERSATIONS : owns
    CONVERSATIONS ||--o{ MESSAGES : contains
    USERS ||--o{ APPROVAL_REQUESTS : decides
    CONVERSATIONS o|--o{ APPROVAL_REQUESTS : contextualizes
    CHARGING_SESSIONS o|--o{ APPROVAL_REQUESTS : controls
    CHARGING_STATIONS o|--o{ APPROVAL_REQUESTS : concerns
    USERS ||--o{ NOTIFICATIONS : receives
```

`audit_logs.actor_id` là logical reference, không có foreign key vật lý.

## Ràng buộc dữ liệu quan trọng

- User và charging request giới hạn `max_search_radius_km` trong khoảng `(0, 10]`.
- Vehicle lưu snapshot thông số từ vehicle model; battery/power phải dương, efficiency trong `(0, 1]`.
- Request yêu cầu `target_soc > current_soc`, deadline sau earliest start và energy dương nếu đã tính.
- Request snapshot `connector_capabilities` và uniqueness idempotency theo user.
- Charger/connector không cho current power âm hoặc vượt max power.
- Schedule có version dương, cửa sổ thời gian hợp lệ và uniqueness theo `(request_id, version)` cùng idempotency key.
- Schedule bắt buộc `hold_until > arrival_due_at`; `released_at` và `release_reason` phải cùng có hoặc cùng vắng.
- Slot không overlap theo uniqueness của schedule/start và có power/energy dương.
- Session giữ event id cắm/rút duy nhất để hỗ trợ idempotency; meter, energy và cost không âm.
- Verified offer duy nhất theo `(request_id, offer_identity, source_version)`; status bị giới hạn ở `verified_feasible/stale/accepted/rejected`.
- Mỗi verified offer có nhiều nhất một verified action proposal.
- Telemetry grid enforce `total_load_kw = base_load_kw + ev_load_kw`.
- Telemetry charger duy nhất theo `(source, source_event_id)` và tách thời điểm sự kiện khỏi thời điểm nhận.
- Optimization run lưu immutable input hash/snapshot và trạng thái trong `running/succeeded/failed/infeasible/unresolved`.
- Import snapshot duy nhất theo dataset version/checksum cùng capability profile; discovery record duy nhất trong snapshot.

## LangGraph checkpoint tables

`AsyncPostgresSaver.setup()` tạo và quản lý các bảng checkpoint riêng của LangGraph khi FastAPI khởi động. Các bảng này không được khai báo trong `src/db/models/` và không do Alembic migration của ứng dụng sở hữu, nên không được trộn vào ERD domain ở trên.

## Source of truth

- ORM: `src/db/models/*.py`
- ORM registration: `src/db/models/__init__.py`
- Naming convention: `src/db/base.py`
- Migrations: `migrations/versions/`
- Checkpointer: `src/agents/checkpointer.py`
