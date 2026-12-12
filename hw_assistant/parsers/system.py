"""System overview, DMI board info, battery, and thermal zone parsers."""

from __future__ import annotations

from hw_assistant.executors.base import SystemExecutor
from hw_assistant.models import (
    BatteryThermalInfo,
    CommandStatus,
    ConfidenceLevel,
    SystemOverview,
    ToolResult,
)


def parse_system_overview(executor: SystemExecutor) -> ToolResult:
    sources: list[str] = []
    overview = SystemOverview()

    uname_res = executor.run_allowed("uname_all")
    if uname_res.status == CommandStatus.OK and uname_res.stdout.strip():
        sources.append("uname -a")
        parts = uname_res.stdout.strip().split()
        overview.os_kernel = uname_res.stdout.strip()
        if len(parts) >= 2:
            overview.hostname = parts[1]
        if len(parts) >= 3:
            overview.architecture = parts[-2] if parts[-1] == "GNU/Linux" else None

    dmi_map = {
        "board_vendor": "/sys/devices/virtual/dmi/id/sys_vendor",
        "board_name": "/sys/devices/virtual/dmi/id/product_name",
        "bios_version": "/sys/devices/virtual/dmi/id/bios_version",
        "serial_number": "/sys/devices/virtual/dmi/id/product_serial",
    }
    for attr, path in dmi_map.items():
        res = executor.read_sysfs(path)
        if res.status == CommandStatus.OK and res.content:
            setattr(overview, attr, res.content)
            sources.append(path)

    confidence = ConfidenceLevel.COMPLETE if sources else ConfidenceLevel.UNAVAILABLE
    return ToolResult(
        tool_name="get_system_overview",
        confidence=confidence,
        data=overview.model_dump(),
        sources_used=sources,
    )


def parse_battery_thermals(executor: SystemExecutor) -> ToolResult:
    sources: list[str] = []
    info = BatteryThermalInfo()

    supplies = executor.list_sysfs_dir("/sys/class/power_supply")
    bats = [s for s in supplies if s.upper().startswith("BAT")]
    if bats:
        bat = bats[0]
        info.battery_present = True
        status_r = executor.read_sysfs(f"/sys/class/power_supply/{bat}/status")
        cap_r = executor.read_sysfs(f"/sys/class/power_supply/{bat}/capacity")
        full_r = executor.read_sysfs(f"/sys/class/power_supply/{bat}/energy_full")
        design_r = executor.read_sysfs(f"/sys/class/power_supply/{bat}/energy_full_design")
        if status_r.status == CommandStatus.OK:
            info.battery_status = status_r.content
            sources.append(status_r.path)
        if cap_r.status == CommandStatus.OK and cap_r.content.isdigit():
            info.battery_capacity_percent = int(cap_r.content)
            sources.append(cap_r.path)
        if (
            full_r.status == CommandStatus.OK
            and design_r.status == CommandStatus.OK
            and full_r.content.isdigit()
            and design_r.content.isdigit()
            and int(design_r.content) > 0
        ):
            info.battery_health_percent = round(
                (int(full_r.content) / int(design_r.content)) * 100.0, 1
            )
    else:
        info.battery_present = False

    zones = executor.list_sysfs_dir("/sys/class/thermal")
    for z in zones:
        if not z.startswith("thermal_zone"):
            continue
        type_r = executor.read_sysfs(f"/sys/class/thermal/{z}/type")
        temp_r = executor.read_sysfs(f"/sys/class/thermal/{z}/temp")
        if temp_r.status == CommandStatus.OK and temp_r.content.lstrip("-").isdigit():
            label = type_r.content if type_r.status == CommandStatus.OK else z
            info.thermal_zones[label] = round(int(temp_r.content) / 1000.0, 1)
            sources.append(temp_r.path)

    confidence = ConfidenceLevel.COMPLETE if sources else ConfidenceLevel.PARTIAL
    return ToolResult(
        tool_name="get_battery_and_thermals",
        confidence=confidence,
        data=info.model_dump(),
        sources_used=sources,
    )
