"""Typed Pydantic domain models for hardware inspection and tool results."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class ConfidenceLevel(str, Enum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"


class CommandStatus(str, Enum):
    OK = "ok"
    MISSING_BINARY = "missing_binary"
    PERMISSION_DENIED = "permission_denied"
    TIMEOUT = "timeout"
    ERROR = "error"


class CommandOutput(BaseModel):
    command_id: str
    argv: list[str]
    status: CommandStatus
    stdout: str = ""
    stderr: str = ""
    returncode: int | None = None
    used_sudo: bool = False


class FileReadOutput(BaseModel):
    path: str
    status: CommandStatus
    content: str = ""
    error: str = ""


class CpuInfo(BaseModel):
    model_name: str | None = None
    architecture: str | None = None
    vendor: str | None = None
    physical_cores: int | None = None
    logical_threads: int | None = None
    sockets: int | None = None
    max_mhz: float | None = None
    min_mhz: float | None = None
    virtualization: str | None = None


class MemoryModule(BaseModel):
    locator: str
    size_gb: float | None = None
    mem_type: str | None = None
    speed_mts: int | None = None
    manufacturer: str | None = None
    form_factor: str | None = None
    populated: bool = True


class MemoryInfo(BaseModel):
    total_bytes: int | None = None
    total_gb: float | None = None
    available_gb: float | None = None
    used_gb: float | None = None
    swap_total_gb: float | None = None
    slots_total: int | None = None
    slots_used: int | None = None
    slots_free: int | None = None
    max_board_capacity_gb: float | None = None
    max_addable_total_gb: float | None = None
    max_single_stick_addable_gb: float | None = None
    is_upgradeable: bool | None = None
    modules: list[MemoryModule] = Field(default_factory=list)


class StorageDevice(BaseModel):
    name: str
    path: str
    model: str | None = None
    size_bytes: int | None = None
    size_gb: float | None = None
    transport: str | None = None
    is_nvme: bool | None = None
    rotational: bool | None = None
    media_type: str | None = None  # "NVMe SSD", "SATA SSD", "HDD", "eMMC", "Unknown"
    mountpoints: list[str] = Field(default_factory=list)


class StorageInfo(BaseModel):
    devices: list[StorageDevice] = Field(default_factory=list)


class GpuDevice(BaseModel):
    slot: str
    vendor: str | None = None
    model: str
    device_class: str | None = None
    kernel_driver: str | None = None
    vram_mb: int | None = None
    is_discrete: bool | None = None


class GpuInfo(BaseModel):
    gpus: list[GpuDevice] = Field(default_factory=list)


class BatteryThermalInfo(BaseModel):
    battery_present: bool | None = None
    battery_status: str | None = None
    battery_capacity_percent: int | None = None
    battery_health_percent: float | None = None
    thermal_zones: dict[str, float] = Field(default_factory=dict)


class SystemOverview(BaseModel):
    hostname: str | None = None
    os_kernel: str | None = None
    architecture: str | None = None
    board_vendor: str | None = None
    board_name: str | None = None
    bios_version: str | None = None
    serial_number: str | None = None


class ToolResult(BaseModel):
    tool_name: str
    confidence: ConfidenceLevel
    data: dict[str, Any]
    sources_used: list[str] = Field(default_factory=list)
    missing_permissions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
