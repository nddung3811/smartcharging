"""Compatibility entry point for existing scripts and tests."""

from src.api.main import app, create_application

__all__ = ["app", "create_application"]
