"""Shared validation vocabulary for small immutable reference datasets."""

from enum import StrEnum


class ReferenceProvenance(StrEnum):
    PUBLIC_SOURCE = "PUBLIC_SOURCE"
    P036_SIMULATED = "P036_SIMULATED"
    UNKNOWN = "UNKNOWN"
    ENTERPRISE_SOURCE = "ENTERPRISE_SOURCE"
