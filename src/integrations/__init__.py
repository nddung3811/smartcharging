"""Adapters between the application platform and bounded domain engines."""

from src.integrations.state import PostgreSQLVerifiedStateAdapter, SingleSnapshotStateProvider

__all__ = ["PostgreSQLVerifiedStateAdapter", "SingleSnapshotStateProvider"]
