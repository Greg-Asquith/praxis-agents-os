# apps/api/services/artifacts/widgets/utils.py

"""Helpers for the data a widget shows."""

import json
import math
from typing import Any


def clean_widget_data(value: Any) -> Any:
    """Drops what a JSONB column refuses: NUL, half a surrogate pair, and NaN."""
    if isinstance(value, str):
        return value.replace("\x00", "").encode("utf-8", "replace").decode()
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {clean_widget_data(str(key)): clean_widget_data(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [clean_widget_data(item) for item in value]
    return value


def widget_data_bytes(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False).encode())
