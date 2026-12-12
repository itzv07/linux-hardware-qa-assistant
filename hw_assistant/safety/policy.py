"""Read-only command allow-list and /proc /sys path validation."""

from __future__ import annotations

import os
import posixpath
import re
from dataclasses import dataclass


class SecurityViolationError(ValueError):
    """Raised when a caller attempts to run an unapproved command or read a disallowed path."""


@dataclass(frozen=True)
class AllowedCommandSpec:
    command_id: str
    argv: tuple[str, ...]
    may_need_root: bool = False
    description: str = ""


ALLOWED_COMMANDS: dict[str, AllowedCommandSpec] = {
    "lscpu_json": AllowedCommandSpec(
        command_id="lscpu_json",
        argv=("lscpu", "-J"),
        description="CPU architecture and core/thread topology in JSON",
    ),
    "lscpu_text": AllowedCommandSpec(
        command_id="lscpu_text",
        argv=("lscpu",),
        description="CPU architecture and core/thread topology in plain text",
    ),
    "lsblk_json": AllowedCommandSpec(
        command_id="lsblk_json",
        argv=("lsblk", "-J", "-b", "-o", "NAME,TYPE,SIZE,TRAN,ROTA,MODEL,MOUNTPOINT"),
        description="Block devices with transport (nvme/sata/usb) and rotational flags",
    ),
    "free_bytes": AllowedCommandSpec(
        command_id="free_bytes",
        argv=("free", "-b"),
        description="Installed and available RAM/swap in bytes",
    ),
    "lspci_nnk": AllowedCommandSpec(
        command_id="lspci_nnk",
        argv=("lspci", "-nnk"),
        description="PCI devices with numeric IDs and kernel drivers",
    ),
    "dmidecode_memory": AllowedCommandSpec(
        command_id="dmidecode_memory",
        argv=("dmidecode", "-t", "memory"),
        may_need_root=True,
        description="Physical memory array max capacity and DIMM slot details",
    ),
    "nvidia_smi": AllowedCommandSpec(
        command_id="nvidia_smi",
        argv=(
            "nvidia-smi",
            "--query-gpu=name,memory.total,driver_version",
            "--format=csv,noheader,nounits",
        ),
        description="NVIDIA GPU model, VRAM, and driver version",
    ),
    "uname_all": AllowedCommandSpec(
        command_id="uname_all",
        argv=("uname", "-a"),
        description="Kernel and machine architecture",
    ),
}

ALLOWED_SYSFS_PREFIXES: tuple[str, ...] = (
    "/proc/cpuinfo",
    "/proc/meminfo",
    "/sys/block/",
    "/sys/class/drm/",
    "/sys/class/power_supply/",
    "/sys/class/thermal/",
    "/sys/devices/virtual/dmi/id/",
)

SHELL_METACHARACTERS = frozenset({";", "|", "&", "$", "`", ">", "<", "\n", "\r", "(", ")"})
SCALAR_DEVICE_RE = re.compile(r"^[a-zA-Z0-9_-]{1,32}$")


def validate_scalar_device_name(device_name: str) -> str:
    """Validate a scalar block/device identifier via strict regex before any filtering."""
    if not isinstance(device_name, str) or not SCALAR_DEVICE_RE.match(device_name):
        raise SecurityViolationError(
            f"Invalid scalar device_name {device_name!r}; must match ^[a-zA-Z0-9_-]{{1,32}}$."
        )
    return device_name


def resolve_allowed_command(command_id: str) -> AllowedCommandSpec:
    """Resolve an allow-listed command ID, rejecting any unknown or injected string."""
    if not isinstance(command_id, str) or any(ch in command_id for ch in SHELL_METACHARACTERS):
        raise SecurityViolationError(f"Rejected unsafe command identifier: {command_id!r}")
    spec = ALLOWED_COMMANDS.get(command_id)
    if spec is None:
        raise SecurityViolationError(
            f"Command {command_id!r} is not in the read-only allow-list."
        )
    return spec


def validate_sysfs_path(path: str) -> str:
    """Normalize and validate that a path is strictly within allow-listed /proc or /sys paths."""
    if not isinstance(path, str) or not path.startswith("/"):
        raise SecurityViolationError(f"Path must be an absolute Linux path: {path!r}")
    if "\x00" in path or any(ch in path for ch in SHELL_METACHARACTERS):
        raise SecurityViolationError(f"Unsafe characters in path: {path!r}")

    normalized = posixpath.normpath(path)
    # Prevent traversal like /sys/block/../../etc/shadow
    for prefix in ALLOWED_SYSFS_PREFIXES:
        if prefix.endswith("/"):
            if normalized == prefix.rstrip("/") or normalized.startswith(prefix):
                return normalized
        elif normalized == prefix:
            return normalized

    raise SecurityViolationError(
        f"Path {path!r} (normalized: {normalized!r}) is outside allow-listed /proc and /sys paths."
    )


def sanitized_env() -> dict[str, str]:
    """Minimal environment for subprocesses to ensure predictable, locale-independent output."""
    return {
        "PATH": os.environ.get("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"),
        "LC_ALL": "C",
        "LANG": "C",
    }
