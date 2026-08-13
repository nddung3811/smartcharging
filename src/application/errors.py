"""Application errors that intentionally have no HTTP dependency."""


class ApplicationInputError(Exception):
    """Raised when product-level input is invalid after schema parsing."""


class ApplicationInvariantError(Exception):
    """Raised when an application orchestration invariant is violated."""
