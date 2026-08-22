"""Empirical joint charging-session templates."""

from __future__ import annotations

from dataclasses import dataclass
from random import Random

from src.data_pipeline.contracts import CanonicalChargingSession, ProvenanceType


@dataclass(frozen=True, slots=True)
class EmpiricalSessionObservation:
    source_session_id: str
    arrival_minute: int
    physical_dwell_minutes: float
    requested_available_minutes: float
    required_energy_kwh: float


@dataclass(frozen=True, slots=True)
class EmpiricalSessionTemplate:
    template_id: str
    dataset_snapshot_id: str
    source_name: str
    observations: tuple[EmpiricalSessionObservation, ...]
    provenance_type: ProvenanceType = ProvenanceType.REAL

    def __post_init__(self) -> None:
        if not self.template_id or not self.dataset_snapshot_id or not self.source_name:
            raise ValueError("template identity fields must not be empty")
        if not self.observations:
            raise ValueError("empirical template must contain observations")
        if self.provenance_type is not ProvenanceType.REAL:
            raise ValueError("template observations must retain REAL source provenance")

    def sample(self, rng: Random) -> EmpiricalSessionObservation:
        return rng.choice(self.observations)


def build_empirical_session_template(
    sessions: tuple[CanonicalChargingSession, ...],
    *,
    template_id: str,
    dataset_snapshot_id: str,
    source_name: str,
) -> EmpiricalSessionTemplate:
    observations: list[EmpiricalSessionObservation] = []
    for session in sessions:
        if not _usable_for_joint_template(session):
            continue
        deadline_minutes = (
            (session.requested_departure - session.connection_time).total_seconds() / 60.0
            if session.requested_departure is not None
            else session.minutes_available
        )
        dwell = session.physical_dwell_minutes
        if dwell is None or deadline_minutes is None or session.kwh_requested is None:
            continue
        observations.append(
            EmpiricalSessionObservation(
                source_session_id=session.session_id,
                arrival_minute=session.connection_time.hour * 60 + session.connection_time.minute,
                physical_dwell_minutes=dwell,
                requested_available_minutes=deadline_minutes,
                required_energy_kwh=session.kwh_requested,
            )
        )
    if not observations:
        raise ValueError("no sessions are usable for a joint empirical template")
    return EmpiricalSessionTemplate(
        template_id,
        dataset_snapshot_id,
        source_name,
        tuple(observations),
    )


def _usable_for_joint_template(session: CanonicalChargingSession) -> bool:
    return (
        session.disconnect_time is not None
        and session.has_valid_time_order
        and session.kwh_requested is not None
        and session.kwh_requested > 0
        and (session.requested_departure is not None or session.minutes_available is not None)
    )
