"""Vendor-specific adapters that sit strictly above the provider-agnostic M4 core.

Nothing in this package may be imported by `src/agents/m4/contracts.py`,
`policy.py`, `workflow.py`, `notifications.py` or the M4.2 workflow modules, and this
module deliberately imports no adapter so that importing the package never touches a
vendor SDK, an API key or the network.
"""

from __future__ import annotations

__all__: tuple[str, ...] = ()
