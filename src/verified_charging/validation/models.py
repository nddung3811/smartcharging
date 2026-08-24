"""Validation input models that are distinct from committed domain plans."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CandidatePlan:
    """A proposed allocation to validate before an AcceptedPlan is created."""

    request_id: str
    station_id: str
    charger_id: str
    start_minute: int
    end_minute: int
    allocated_power_kw: float

    def __post_init__(self) -> None:
        for value, field_name in (
            (self.request_id, "candidate plan request_id"),
            (self.station_id, "candidate plan station_id"),
            (self.charger_id, "candidate plan charger_id"),
        ):
            if not value:
                raise ValueError(f"{field_name} must not be empty")
        if self.start_minute < 0:
            raise ValueError("candidate plan start_minute must not be negative")
        if self.end_minute <= self.start_minute:
            raise ValueError("candidate plan end_minute must be after start_minute")
        if self.allocated_power_kw <= 0:
            raise ValueError("candidate plan allocated_power_kw must be positive")
