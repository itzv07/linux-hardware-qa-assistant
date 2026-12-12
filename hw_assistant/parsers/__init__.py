"""Deterministic parsers normalizing raw Linux outputs into Pydantic models."""

from hw_assistant.parsers.cpu import parse_cpu
from hw_assistant.parsers.gpu import parse_gpu
from hw_assistant.parsers.memory import parse_memory
from hw_assistant.parsers.storage import parse_storage
from hw_assistant.parsers.system import parse_battery_thermals, parse_system_overview

__all__ = [
    "parse_battery_thermals",
    "parse_cpu",
    "parse_gpu",
    "parse_memory",
    "parse_storage",
    "parse_system_overview",
]
