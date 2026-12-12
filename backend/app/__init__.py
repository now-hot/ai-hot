"""AI HOT backend package initialization."""

from __future__ import annotations

import platform as _platform
import sys as _sys

# Guard against a known CPython 3.12 Windows WMI stall when SQLAlchemy calls platform.machine().
# Raising OSError inside _wmi_query lets stdlib platform.py cleanly use its built-in fallback.
if _sys.platform == "win32" and hasattr(_platform, "_wmi_query"):
    def _fast_wmi_fallback(*_args, **_kwargs):
        raise OSError("Bypass potentially stalled Windows WMI query")

    _platform._wmi_query = _fast_wmi_fallback  # type: ignore[attr-defined]
