"""Memory parser: free -b / /proc/meminfo + dmidecode -t memory with upgrade math."""

from __future__ import annotations

import re

from hw_assistant.executors.base import SystemExecutor
from hw_assistant.models import (
    CommandStatus,
    ConfidenceLevel,
    MemoryInfo,
    MemoryModule,
    ToolResult,
)

BYTES_PER_GIB = 1024**3


def _parse_size_to_gb(raw: str) -> float | None:
    m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*(GB|GiB|MB|MiB|TB|TiB)\s*$", raw, re.IGNORECASE)
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2).upper()
    if unit in ("GB", "GIB"):
        return val
    if unit in ("MB", "MIB"):
        return round(val / 1024.0, 2)
    if unit in ("TB", "TIB"):
        return round(val * 1024.0, 2)
    return None


def _parse_free_bytes(stdout: str, info: MemoryInfo) -> bool:
    parsed = False
    for line in stdout.splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0].lower().startswith("mem:") and len(parts) >= 7:
            total = int(parts[1])
            used = int(parts[2])
            available = int(parts[6])
            info.total_bytes = total
            info.total_gb = round(total / BYTES_PER_GIB, 2)
            info.used_gb = round(used / BYTES_PER_GIB, 2)
            info.available_gb = round(available / BYTES_PER_GIB, 2)
            parsed = True
        elif parts[0].lower().startswith("swap:") and len(parts) >= 2:
            info.swap_total_gb = round(int(parts[1]) / BYTES_PER_GIB, 2)
    return parsed


def _parse_proc_meminfo(content: str, info: MemoryInfo) -> bool:
    kv: dict[str, int] = {}
    for line in content.splitlines():
        m = re.match(r"^(\w+):\s+(\d+)\s+kB", line)
        if m:
            kv[m.group(1)] = int(m.group(2)) * 1024
    if "MemTotal" not in kv:
        return False
    info.total_bytes = kv["MemTotal"]
    info.total_gb = round(kv["MemTotal"] / BYTES_PER_GIB, 2)
    if "MemAvailable" in kv:
        info.available_gb = round(kv["MemAvailable"] / BYTES_PER_GIB, 2)
        info.used_gb = round((kv["MemTotal"] - kv["MemAvailable"]) / BYTES_PER_GIB, 2)
    if "SwapTotal" in kv:
        info.swap_total_gb = round(kv["SwapTotal"] / BYTES_PER_GIB, 2)
    return True


def _parse_dmidecode_memory(stdout: str, info: MemoryInfo) -> None:
    blocks = re.split(r"\n(?=Handle\s+0x)", stdout.strip())
    modules: list[MemoryModule] = []
    declared_devices: int | None = None

    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        if "Physical Memory Array" in lines:
            for line in lines:
                if line.startswith("Maximum Capacity:"):
                    cap = _parse_size_to_gb(line.split(":", 1)[1])
                    if cap is not None:
                        info.max_board_capacity_gb = cap
                elif line.startswith("Number Of Devices:"):
                    m = re.search(r"\d+", line.split(":", 1)[1])
                    if m:
                        declared_devices = int(m.group(0))
        elif "Memory Device" in lines:
            kv: dict[str, str] = {}
            for line in lines:
                if ":" in line:
                    k, v = line.split(":", 1)
                    kv[k.strip()] = v.strip()
            locator = kv.get("Locator", f"Slot {len(modules)}")
            size_str = kv.get("Size", "")
            if not size_str or "no module" in size_str.lower():
                modules.append(MemoryModule(locator=locator, populated=False))
            else:
                size_gb = _parse_size_to_gb(size_str)
                speed = None
                if "Speed" in kv:
                    m = re.search(r"\d+", kv["Speed"])
                    speed = int(m.group(0)) if m else None
                modules.append(
                    MemoryModule(
                        locator=locator,
                        size_gb=size_gb,
                        mem_type=kv.get("Type") if kv.get("Type") != "Unknown" else None,
                        speed_mts=speed,
                        manufacturer=kv.get("Manufacturer"),
                        form_factor=kv.get("Form Factor"),
                        populated=True,
                    )
                )

    if modules or declared_devices is not None:
        info.modules = modules
        info.slots_total = declared_devices if declared_devices is not None else len(modules)
        info.slots_used = sum(1 for m in modules if m.populated)
        info.slots_free = max(0, info.slots_total - info.slots_used)

        installed_dimm_gb = sum((m.size_gb or 0.0) for m in modules if m.populated)
        if installed_dimm_gb > 0:
            # Prefer exact sum of physical DIMMs over kernel MemTotal (which reserves hardware regions)
            info.total_gb = round(installed_dimm_gb, 2)

        if info.max_board_capacity_gb is not None and info.total_gb is not None:
            headroom = max(0.0, info.max_board_capacity_gb - info.total_gb)
            info.max_addable_total_gb = round(headroom, 2)
            info.is_upgradeable = info.slots_free > 0 and headroom > 0
            if info.slots_free > 0 and info.slots_total:
                per_slot_cap = info.max_board_capacity_gb / info.slots_total
                info.max_single_stick_addable_gb = round(min(per_slot_cap, headroom), 2)
            else:
                info.max_single_stick_addable_gb = 0.0


def parse_memory(executor: SystemExecutor) -> ToolResult:
    info = MemoryInfo()
    sources: list[str] = []
    missing_permissions: list[str] = []
    warnings: list[str] = []

    free_res = executor.run_allowed("free_bytes")
    got_os_mem = False
    if free_res.status == CommandStatus.OK and _parse_free_bytes(free_res.stdout, info):
        sources.append("free -b")
        got_os_mem = True
    else:
        proc_res = executor.read_sysfs("/proc/meminfo")
        if proc_res.status == CommandStatus.OK and _parse_proc_meminfo(proc_res.content, info):
            sources.append("/proc/meminfo")
            got_os_mem = True

    dmi_res = executor.run_allowed("dmidecode_memory", try_sudo=True)
    got_dmi = False
    if dmi_res.status == CommandStatus.OK and dmi_res.stdout.strip():
        _parse_dmidecode_memory(dmi_res.stdout, info)
        sources.append("dmidecode -t memory")
        got_dmi = info.slots_total is not None
    elif dmi_res.status == CommandStatus.PERMISSION_DENIED:
        missing_permissions.append(
            "dmidecode -t memory requires root privileges (or passwordless sudo -n) to inspect DIMM slot count and maximum board capacity."
        )
    elif dmi_res.status == CommandStatus.MISSING_BINARY:
        warnings.append("dmidecode is not installed; DIMM slot count and max board capacity cannot be inspected.")

    if got_os_mem and got_dmi:
        confidence = ConfidenceLevel.COMPLETE
    elif got_os_mem or got_dmi:
        confidence = ConfidenceLevel.PARTIAL
    else:
        confidence = ConfidenceLevel.UNAVAILABLE

    return ToolResult(
        tool_name="get_memory_info",
        confidence=confidence,
        data=info.model_dump(),
        sources_used=sources,
        missing_permissions=missing_permissions,
        warnings=warnings,
    )
