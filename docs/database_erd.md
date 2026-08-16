```mermaid
erDiagram
    USERS {
        UUID id PK
        VARCHAR email UK
        VARCHAR password_hash
        VARCHAR full_name "nullable"
        user_role role
        BOOLEAN is_active
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    VEHICLES {
        UUID id PK
        UUID user_id FK
        VARCHAR name "nullable"
        VARCHAR license_plate "nullable; UK with user_id"
        NUMERIC battery_capacity_kwh
        NUMERIC max_charging_power_kw
        connector_type connector_type
        NUMERIC default_target_soc
        NUMERIC charging_efficiency
        BOOLEAN is_active
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    CHARGERS {
        UUID id PK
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

    CHARGING_REQUESTS {
        UUID id PK
        UUID user_id FK
        UUID vehicle_id FK
        NUMERIC current_soc
        NUMERIC target_soc
        NUMERIC required_energy_kwh "nullable"
        TIMESTAMPTZ earliest_start_time
        TIMESTAMPTZ departure_time
        INTEGER priority
        charging_request_status status
        charging_request_source source
        TEXT note "nullable"
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    CHARGING_SCHEDULES {
        UUID id PK
        UUID request_id FK "UK with version; UK with idempotency_key"
        UUID charger_id FK
        INTEGER version
        TIMESTAMPTZ planned_start_time
        TIMESTAMPTZ planned_end_time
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

    CHARGING_SESSIONS {
        UUID id PK
        UUID request_id FK
        UUID schedule_id FK "nullable"
        UUID charger_id FK
        UUID vehicle_id FK
        charging_session_status status
        TIMESTAMPTZ started_at "nullable"
        TIMESTAMPTZ ended_at "nullable"
        NUMERIC start_soc "nullable"
        NUMERIC end_soc "nullable"
        NUMERIC current_power_kw
        NUMERIC delivered_energy_kwh
        NUMERIC actual_cost "nullable"
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    APPROVAL_REQUESTS {
        UUID id PK
        UUID user_id FK
        UUID charging_session_id FK "nullable"
        approval_action_type action_type
        approval_status status
        TEXT reason
        JSONB old_value "nullable"
        JSONB proposed_value
        TEXT response_note "nullable"
        VARCHAR requested_by
        TIMESTAMPTZ expires_at "nullable"
        TIMESTAMPTZ responded_at "nullable"
        TIMESTAMPTZ executed_at "nullable"
        TIMESTAMPTZ created_at
    }

    CHARGER_TELEMETRY {
        BIGINT id PK
        UUID charger_id FK
        UUID charging_session_id FK "nullable"
        TIMESTAMPTZ measured_at
        VARCHAR status "nullable"
        NUMERIC power_kw "nullable"
        NUMERIC voltage "nullable"
        NUMERIC current_amp "nullable"
        NUMERIC energy_kwh "nullable"
        NUMERIC soc "nullable"
        NUMERIC connector_temperature "nullable"
        JSONB raw_payload "nullable"
    }

    GRID_CONFIGS {
        UUID id PK
        VARCHAR name UK
        NUMERIC site_power_limit_kw
        NUMERIC reserved_power_kw
        BOOLEAN is_active
        JSONB configuration "nullable"
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    GRID_TELEMETRY {
        BIGINT id PK
        TIMESTAMPTZ measured_at
        NUMERIC base_load_kw
        NUMERIC ev_load_kw
        NUMERIC total_load_kw
        NUMERIC power_limit_kw
        VARCHAR source
        JSONB raw_payload "nullable"
    }

    ELECTRICITY_TARIFFS {
        UUID id PK
        VARCHAR name
        INTEGER day_of_week "UK with name, times, effective_from"
        TIME start_time
        TIME end_time
        NUMERIC price_per_kwh
        VARCHAR tariff_type
        TIMESTAMPTZ effective_from
        TIMESTAMPTZ effective_to "nullable"
        BOOLEAN is_active
        TIMESTAMPTZ created_at
    }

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

    NOTIFICATIONS {
        UUID id PK
        UUID user_id FK
        notification_type notification_type
        VARCHAR title
        TEXT content
        JSONB payload "nullable"
        BOOLEAN is_read
        TIMESTAMPTZ read_at "nullable"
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

    USERS ||--o{ VEHICLES : owns
    USERS ||--o{ CHARGING_REQUESTS : creates
    USERS ||--o{ APPROVAL_REQUESTS : receives
    USERS ||--o{ CONVERSATIONS : has
    USERS ||--o{ NOTIFICATIONS : receives

    VEHICLES ||--o{ CHARGING_REQUESTS : requested_for
    VEHICLES ||--o{ CHARGING_SESSIONS : participates_in

    CHARGING_REQUESTS ||--o{ CHARGING_SCHEDULES : versioned_as
    CHARGING_REQUESTS ||--o{ CHARGING_SESSIONS : produces

    CHARGERS ||--o{ CHARGING_SCHEDULES : assigned_to
    CHARGERS ||--o{ CHARGING_SESSIONS : hosts
    CHARGERS ||--o{ CHARGER_TELEMETRY : reports

    CHARGING_SCHEDULES ||--|{ SCHEDULE_SLOTS : contains
    CHARGING_SCHEDULES o|--o{ CHARGING_SESSIONS : used_by

    CHARGING_SESSIONS o|--o{ APPROVAL_REQUESTS : may_require
    CHARGING_SESSIONS o|--o{ CHARGER_TELEMETRY : may_produce

    CONVERSATIONS ||--o{ MESSAGES : contains
```