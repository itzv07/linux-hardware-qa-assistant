"""Domain-scoped hardware inspection tool registry."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from hw_assistant.executors.base import SystemExecutor
from hw_assistant.models import ToolResult
from hw_assistant.parsers import (
    parse_battery_thermals,
    parse_cpu,
    parse_gpu,
    parse_memory,
    parse_storage,
    parse_system_overview,
)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    handler: Callable[..., ToolResult]
    parameters_schema: dict[str, Any] = field(
        default_factory=lambda: {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        }
    )

    def to_openai_schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters_schema,
            },
        }

    def to_anthropic_schema(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.parameters_schema,
        }


class HardwareToolRegistry:
    """Registry of all read-only hardware inspection tools."""

    def __init__(self, executor: SystemExecutor) -> None:
        self.executor = executor
        self._tools: dict[str, ToolSpec] = {
            "get_cpu_info": ToolSpec(
                name="get_cpu_info",
                description="Inspect CPU model, architecture, physical cores, logical threads, clock speeds, and virtualization.",
                handler=parse_cpu,
            ),
            "get_memory_info": ToolSpec(
                name="get_memory_info",
                description="Inspect installed RAM, available/used RAM, DIMM slot occupancy, max board capacity, and upgrade headroom.",
                handler=parse_memory,
            ),
            "get_storage_info": ToolSpec(
                name="get_storage_info",
                description="Inspect disks/SSDs/NVMe/HDDs, transport bus (nvme/sata/usb), rotational flag, models, sizes, and mountpoints.",
                handler=parse_storage,
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "device_name": {
                            "type": "string",
                            "pattern": "^[a-zA-Z0-9_-]{1,32}$",
                            "description": "Optional block device name (e.g. 'nvme0n1', 'sda') validated by strict regex.",
                        }
                    },
                    "additionalProperties": False,
                },
            ),
            "get_gpu_info": ToolSpec(
                name="get_gpu_info",
                description="Inspect integrated and discrete GPUs, kernel drivers in use, and VRAM (when detectable).",
                handler=parse_gpu,
            ),
            "get_battery_and_thermals": ToolSpec(
                name="get_battery_and_thermals",
                description="Inspect battery presence, charge percentage, health, and thermal sensor temperatures.",
                handler=parse_battery_thermals,
            ),
            "get_system_overview": ToolSpec(
                name="get_system_overview",
                description="Inspect OS kernel, architecture, motherboard/system vendor, model name, and BIOS version.",
                handler=parse_system_overview,
            ),
        }

    def list_tools(self) -> list[ToolSpec]:
        return list(self._tools.values())

    def openai_schemas(self) -> list[dict[str, Any]]:
        return [spec.to_openai_schema() for spec in self._tools.values()]

    def anthropic_schemas(self) -> list[dict[str, Any]]:
        return [spec.to_anthropic_schema() for spec in self._tools.values()]

    def invoke(self, tool_name: str, **kwargs: Any) -> ToolResult:
        spec = self._tools.get(tool_name)
        if spec is None:
            raise ValueError(f"Unknown or disallowed tool: {tool_name!r}")
        allowed_props = set(spec.parameters_schema.get("properties", {}).keys())
        unexpected = set(kwargs.keys()) - allowed_props
        if unexpected:
            raise ValueError(f"Unexpected parameters for {tool_name}: {sorted(unexpected)}")
        return spec.handler(self.executor, **kwargs)
