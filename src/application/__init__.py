"""Application-layer contracts shared by HTTP adapters and product services."""

from src.application.errors import ApplicationInputError, ApplicationInvariantError

__all__ = ["ApplicationInputError", "ApplicationInvariantError"]
