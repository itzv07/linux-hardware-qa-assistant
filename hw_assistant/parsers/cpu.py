"""CPU parser: lscpu -J -> lscpu text -> /proc/cpuinfo fallback."""

from __future__ import annotations

import json
import re

from hw_assistant.executors.base import SystemExecutor
from hw_assistant.models import CommandStatus, ConfidenceLevel, CpuInfo, ToolResult


def _to_int(val: str | None) -> int | None:
    if not val:
        return None
    m = re.search(r"\d+", val)
    return int(m.group(0)) if m else None


def _to_float(val: str | None) -> float | None:
    if not val:
        return None
    m = re.search(r"\d+(?:\.\d+)?", val)
    return float(m.group(0)) if m else None


def parse_cpu(executor: SystemExecutor) -> ToolResult:
    sources: list[str] = []
    warnings: list[str] = []

    lscpu_res = executor.run_allowed("lscpu_json")
    if lscpu_res.status == CommandStatus.OK and lscpu_res.stdout.strip():
        try:
            payload = json.loads(lscpu_res.stdout)
            fields = {
                item["field"].rstrip(":").strip().lower(): str(item["data"]).strip()
                for item in payload.get("lscpu", [])
                if "field" in item and "data" in item
            }
            sockets = _to_int(fields.get("socket(s)")) or 1
            cores_per_socket = _to_int(fields.get("core(s) per socket"))
            logical = _to_int(fields.get("cpu(s)"))
            physical = cores_per_socket * sockets if cores_per_socket else None

            info = CpuInfo(
                model_name=fields.get("model name"),
                architecture=fields.get("architecture"),
                vendor=fields.get("vendor id"),
                physical_cores=physical,
                logical_threads=logical,
                sockets=sockets,
                max_mhz=_to_float(fields.get("cpu max mhz")),
                min_mhz=_to_float(fields.get("cpu min mhz")),
                virtualization=fields.get("virtualization"),
            )
            sources.append("lscpu -J")
            return ToolResult(
                tool_name="get_cpu_info",
                confidence=ConfidenceLevel.COMPLETE,
                data=info.model_dump(),
                sources_used=sources,
                warnings=warnings,
            )
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            warnings.append(f"Failed to parse lscpu -J JSON ({exc}); falling back.")

    # Fallback 1: plain-text `lscpu` (older util-linux without -J)
    text_res = executor.run_allowed("lscpu_text")
    if text_res.status == CommandStatus.OK and text_res.stdout.strip():
        fields_t: dict[str, str] = {}
        for line in text_res.stdout.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                fields_t[k.strip().lower()] = v.strip()
        if fields_t:
            sockets = _to_int(fields_t.get("socket(s)")) or 1
            cores_per_socket = _to_int(fields_t.get("core(s) per socket"))
            logical = _to_int(fields_t.get("cpu(s)"))
            physical = cores_per_socket * sockets if cores_per_socket else None
            info = CpuInfo(
                model_name=fields_t.get("model name"),
                architecture=fields_t.get("architecture"),
                vendor=fields_t.get("vendor id"),
                physical_cores=physical,
                logical_threads=logical,
                sockets=sockets,
                max_mhz=_to_float(fields_t.get("cpu max mhz")),
                min_mhz=_to_float(fields_t.get("cpu min mhz")),
                virtualization=fields_t.get("virtualization"),
            )
            sources.append("lscpu")
            return ToolResult(
                tool_name="get_cpu_info",
                confidence=ConfidenceLevel.COMPLETE,
                data=info.model_dump(),
                sources_used=sources,
                warnings=warnings,
            )

    # Fallback 2: /proc/cpuinfo
    proc_res = executor.read_sysfs("/proc/cpuinfo")
    if proc_res.status == CommandStatus.OK and proc_res.content:
        sources.append("/proc/cpuinfo")
        model_name = None
        vendor = None
        logical_count = 0
        for line in proc_res.content.splitlines():
            if line.startswith("processor"):
                logical_count += 1
            elif line.startswith("model name") and model_name is None:
                model_name = line.split(":", 1)[1].strip()
            elif line.startswith("vendor_id") and vendor is None:
                vendor = line.split(":", 1)[1].strip()
        info = CpuInfo(
            model_name=model_name,
            vendor=vendor,
            logical_threads=logical_count or None,
        )
        return ToolResult(
            tool_name="get_cpu_info",
            confidence=ConfidenceLevel.PARTIAL,
            data=info.model_dump(),
            sources_used=sources,
            warnings=warnings,
        )

    return ToolResult(
        tool_name="get_cpu_info",
        confidence=ConfidenceLevel.UNAVAILABLE,
        data=CpuInfo().model_dump(),
        sources_used=sources,
        warnings=warnings or ["Unable to read CPU information from lscpu or /proc/cpuinfo."],
    )
