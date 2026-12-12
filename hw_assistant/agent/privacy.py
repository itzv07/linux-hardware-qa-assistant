"""Privacy redaction for optional cloud LLM calls."""

from __future__ import annotations

import copy
import re

from hw_assistant.models import ToolResult

MAC_RE = re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b")
UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)

SENSITIVE_KEYS = frozenset({"hostname", "serial_number", "product_serial"})


def redact_tool_result(result: ToolResult) -> ToolResult:
    """Return a copy of ToolResult with hostnames, serial numbers, MACs, and UUIDs redacted."""
    cloned = copy.deepcopy(result)

    def _scrub(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in SENSITIVE_KEYS and v:
                    obj[k] = "[REDACTED]"
                else:
                    obj[k] = _scrub(v)
            return obj
        if isinstance(obj, list):
            return [_scrub(item) for item in obj]
        if isinstance(obj, str):
            s = MAC_RE.sub("[REDACTED_MAC]", obj)
            s = UUID_RE.sub("[REDACTED_UUID]", s)
            return s
        return obj

    cloned.data = _scrub(cloned.data)
    return cloned
