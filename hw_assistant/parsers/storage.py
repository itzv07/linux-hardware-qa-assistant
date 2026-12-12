"""Storage parser: lsblk -J -> /sys/block fallback."""

from __future__ import annotations

import json

from hw_assistant.executors.base import SystemExecutor
from hw_assistant.models import (
    CommandStatus,
    ConfidenceLevel,
    StorageDevice,
    StorageInfo,
    ToolResult,
)
from hw_assistant.safety.policy import validate_scalar_device_name


def _collect_mountpoints(node: dict) -> list[str]:
    mounts: list[str] = []
    if node.get("mountpoint"):
        mounts.append(str(node["mountpoint"]))
    for child in node.get("children", []) or []:
        mounts.extend(_collect_mountpoints(child))
    return mounts


def _classify_media(name: str, tran: str | None, rota: bool | None) -> tuple[bool, str]:
    tran_l = (tran or "").lower()
    is_nvme = tran_l == "nvme" or name.startswith("nvme")
    if is_nvme:
        return True, "NVMe SSD"
    if name.startswith("mmcblk"):
        return False, "eMMC / SD"
    if rota is False:
        return False, f"{tran.upper()} SSD" if tran else "SSD"
    if rota is True:
        return False, f"{tran.upper()} HDD" if tran else "HDD"
    return False, "Unknown"


def parse_storage(executor: SystemExecutor, device_name: str | None = None) -> ToolResult:
    if device_name is not None:
        device_name = validate_scalar_device_name(device_name)
    sources: list[str] = []
    warnings: list[str] = []
    devices: list[StorageDevice] = []

    lsblk_res = executor.run_allowed("lsblk_json")
    if lsblk_res.status == CommandStatus.OK and lsblk_res.stdout.strip():
        try:
            payload = json.loads(lsblk_res.stdout)
            sources.append("lsblk -J")
            for dev in payload.get("blockdevices", []):
                if dev.get("type") != "disk":
                    continue
                name = str(dev.get("name", ""))
                if device_name is not None and name != device_name:
                    continue
                tran = dev.get("tran")
                rota_raw = dev.get("rota")
                rota = bool(rota_raw) if rota_raw is not None else None
                size_bytes = int(dev["size"]) if dev.get("size") is not None else None
                size_gb = round(size_bytes / (1000**3), 1) if size_bytes else None
                is_nvme, media_type = _classify_media(name, tran, rota)
                devices.append(
                    StorageDevice(
                        name=name,
                        path=f"/dev/{name}",
                        model=(dev.get("model") or "").strip() or None,
                        size_bytes=size_bytes,
                        size_gb=size_gb,
                        transport=tran,
                        is_nvme=is_nvme,
                        rotational=rota,
                        media_type=media_type,
                        mountpoints=_collect_mountpoints(dev),
                    )
                )
            return ToolResult(
                tool_name="get_storage_info",
                confidence=ConfidenceLevel.COMPLETE,
                data=StorageInfo(devices=devices).model_dump(),
                sources_used=sources,
                warnings=warnings,
            )
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            warnings.append(f"Failed to parse lsblk -J ({exc}).")

    # Fallback to /sys/block
    block_names = [b for b in executor.list_sysfs_dir("/sys/block") if not b.startswith(("loop", "ram", "dm-"))]
    if device_name is not None:
        block_names = [b for b in block_names if b == device_name]
    if block_names:
        sources.append("/sys/block/*")
        for name in block_names:
            rota_read = executor.read_sysfs(f"/sys/block/{name}/queue/rotational")
            rota = rota_read.content == "1" if rota_read.status == CommandStatus.OK else None
            is_nvme, media_type = _classify_media(name, None, rota)
            devices.append(
                StorageDevice(
                    name=name,
                    path=f"/dev/{name}",
                    is_nvme=is_nvme,
                    rotational=rota,
                    media_type=media_type,
                )
            )
        return ToolResult(
            tool_name="get_storage_info",
            confidence=ConfidenceLevel.PARTIAL,
            data=StorageInfo(devices=devices).model_dump(),
            sources_used=sources,
            warnings=warnings,
        )

    return ToolResult(
        tool_name="get_storage_info",
        confidence=ConfidenceLevel.UNAVAILABLE,
        data=StorageInfo().model_dump(),
        sources_used=sources,
        warnings=warnings or ["Unable to inspect storage devices."],
    )
