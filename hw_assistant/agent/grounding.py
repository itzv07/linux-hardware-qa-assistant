"""Post-LLM numeric & unit grounding verifier to catch hallucinated hardware specs."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from hw_assistant.models import ToolResult

# Matches standalone numbers or numbers attached to hardware units (e.g. "32 GB", "4800 MT/s", "5.2 GHz")
NUMBER_WITH_UNIT_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(?:GB|GiB|MB|MiB|TB|TiB|MHz|GHz|MT/s|cores?|threads?|slots?|%)\b",
    re.IGNORECASE,
)


@dataclass
class GroundingReport:
    is_grounded: bool
    unverified_numbers: list[float] = field(default_factory=list)


def _collect_numeric_values(obj, out: set[float]) -> None:
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        val = float(obj)
        out.add(round(val, 2))
        out.add(round(val, 1))
        # Common hardware unit conversions (MB <-> GB, MHz <-> GHz, bytes -> GB/GiB)
        out.add(round(val / 1024.0, 2))
        out.add(round(val / 1024.0, 1))
        out.add(round(val / 1000.0, 2))
        out.add(round(val / 1000.0, 1))
        out.add(round(val * 1024.0, 1))
        out.add(round(val * 1000.0, 1))
    elif isinstance(obj, dict):
        for v in obj.values():
            _collect_numeric_values(v, out)
    elif isinstance(obj, list):
        for item in obj:
            _collect_numeric_values(item, out)


def verify_response_grounding(answer: str, tool_results: list[ToolResult]) -> GroundingReport:
    """Verify that unit-bearing numbers in an LLM answer trace back to ToolResult data."""
    if not tool_results:
        return GroundingReport(is_grounded=True)

    known_numbers: set[float] = set()
    for tr in tool_results:
        _collect_numeric_values(tr.data, known_numbers)

    unverified: list[float] = []
    for m in NUMBER_WITH_UNIT_RE.finditer(answer):
        num = float(m.group(1))
        candidates = {round(num, 2), round(num, 1), round(num)}
        if not (candidates & known_numbers):
            # Allow close rounding (+/- 0.2) for GiB/GB display differences
            if not any(abs(num - k) <= 0.25 for k in known_numbers):
                unverified.append(num)

    return GroundingReport(is_grounded=len(unverified) == 0, unverified_numbers=unverified)
