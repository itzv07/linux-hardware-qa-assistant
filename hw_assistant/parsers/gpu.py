"""GPU parser: lspci -nnk + optional nvidia-smi VRAM enrichment."""

from __future__ import annotations

import re

from hw_assistant.executors.base import SystemExecutor
from hw_assistant.models import CommandStatus, ConfidenceLevel, GpuDevice, GpuInfo, ToolResult

GPU_HEADER_RE = re.compile(
    r"^([0-9a-fA-F:.]+)\s+(VGA compatible controller|3D controller|Display controller)\s+\[[0-9a-fA-F]+\]:\s+(.+)$"
)


def _infer_vendor(model_text: str) -> str | None:
    lower = model_text.lower()
    if "nvidia" in lower:
        return "NVIDIA"
    if "intel" in lower:
        return "Intel"
    if "amd" in lower or "ati" in lower or "advanced micro devices" in lower:
        return "AMD"
    return None


def parse_gpu(executor: SystemExecutor) -> ToolResult:
    sources: list[str] = []
    warnings: list[str] = []
    gpus: list[GpuDevice] = []

    lspci_res = executor.run_allowed("lspci_nnk")
    if lspci_res.status == CommandStatus.OK and lspci_res.stdout.strip():
        sources.append("lspci -nnk")
        current: GpuDevice | None = None
        for line in lspci_res.stdout.splitlines():
            m = GPU_HEADER_RE.match(line.strip())
            if m:
                if current:
                    gpus.append(current)
                slot, dev_class, desc = m.group(1), m.group(2), m.group(3)
                vendor = _infer_vendor(desc)
                is_discrete = dev_class == "3D controller" or vendor == "NVIDIA"
                current = GpuDevice(
                    slot=slot,
                    vendor=vendor,
                    model=re.sub(r"\s+\[[0-9a-fA-F:]+\](\s+\(rev [^)]+\))?$", "", desc).strip(),
                    device_class=dev_class,
                    is_discrete=is_discrete,
                )
            elif current and "Kernel driver in use:" in line:
                current.kernel_driver = line.split(":", 1)[1].strip()
        if current:
            gpus.append(current)

    # Enrich NVIDIA VRAM if nvidia-smi is available
    nv_res = executor.run_allowed("nvidia_smi")
    if nv_res.status == CommandStatus.OK and nv_res.stdout.strip():
        sources.append("nvidia-smi")
        for line in nv_res.stdout.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 2 and parts[1].isdigit():
                vram_mb = int(parts[1])
                for gpu in gpus:
                    if gpu.vendor == "NVIDIA":
                        gpu.vram_mb = vram_mb

    if gpus:
        return ToolResult(
            tool_name="get_gpu_info",
            confidence=ConfidenceLevel.COMPLETE,
            data=GpuInfo(gpus=gpus).model_dump(),
            sources_used=sources,
            warnings=warnings,
        )

    # Fallback: /sys/class/drm/card*/device/vendor
    drm_entries = [e for e in executor.list_sysfs_dir("/sys/class/drm") if re.match(r"^card\d+$", e)]
    vendor_map = {"0x8086": "Intel", "0x10de": "NVIDIA", "0x1002": "AMD"}
    for card in drm_entries:
        v_res = executor.read_sysfs(f"/sys/class/drm/{card}/device/vendor")
        d_res = executor.read_sysfs(f"/sys/class/drm/{card}/device/device")
        if v_res.status == CommandStatus.OK and v_res.content:
            vendor_hex = v_res.content.strip().lower()
            vendor = vendor_map.get(vendor_hex, vendor_hex)
            dev_id = d_res.content.strip() if d_res.status == CommandStatus.OK else "unknown"
            gpus.append(
                GpuDevice(
                    slot=card,
                    vendor=vendor,
                    model=f"{vendor} DRM Device ({dev_id})",
                    device_class="DRM",
                    is_discrete=(vendor == "NVIDIA"),
                )
            )
            sources.append(f"/sys/class/drm/{card}")

    if gpus:
        return ToolResult(
            tool_name="get_gpu_info",
            confidence=ConfidenceLevel.PARTIAL,
            data=GpuInfo(gpus=gpus).model_dump(),
            sources_used=sources,
            warnings=warnings,
        )

    if lspci_res.status == CommandStatus.MISSING_BINARY:
        warnings.append("lspci (pciutils) is not installed.")
    return ToolResult(
        tool_name="get_gpu_info",
        confidence=ConfidenceLevel.UNAVAILABLE,
        data=GpuInfo().model_dump(),
        sources_used=sources,
        warnings=warnings or ["No GPU devices detected."],
    )
