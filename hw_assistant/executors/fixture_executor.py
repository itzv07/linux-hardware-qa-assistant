"""Deterministic Linux hardware fixture executor for cross-platform dev, CI, and demos."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field

from hw_assistant.models import CommandOutput, CommandStatus, FileReadOutput
from hw_assistant.safety.policy import resolve_allowed_command, validate_sysfs_path


@dataclass
class FixtureProfile:
    name: str
    description: str
    commands: dict[str, CommandOutput] = field(default_factory=dict)
    files: dict[str, str] = field(default_factory=dict)


def _build_thinkpad_profile() -> FixtureProfile:
    """Matches the PDF Problem 2 example: 16 GB in 1 of 2 slots, max 64 GB, NVMe SSD, hybrid GPU."""
    lscpu_data = {
        "lscpu": [
            {"field": "Architecture:", "data": "x86_64"},
            {"field": "CPU(s):", "data": "16"},
            {"field": "Thread(s) per core:", "data": "2"},
            {"field": "Core(s) per socket:", "data": "8"},
            {"field": "Socket(s):", "data": "1"},
            {"field": "Vendor ID:", "data": "GenuineIntel"},
            {"field": "Model name:", "data": "13th Gen Intel(R) Core(TM) i7-1370P"},
            {"field": "CPU max MHz:", "data": "5200.0000"},
            {"field": "CPU min MHz:", "data": "400.0000"},
            {"field": "Virtualization:", "data": "VT-x"},
        ]
    }
    lsblk_data = {
        "blockdevices": [
            {
                "name": "nvme0n1",
                "type": "disk",
                "size": 1024209543168,
                "tran": "nvme",
                "rota": False,
                "model": "Samsung SSD 980 PRO 1TB",
                "mountpoint": None,
                "children": [
                    {
                        "name": "nvme0n1p1",
                        "type": "part",
                        "size": 536870912,
                        "tran": "nvme",
                        "rota": False,
                        "model": None,
                        "mountpoint": "/boot/efi",
                    },
                    {
                        "name": "nvme0n1p2",
                        "type": "part",
                        "size": 1023671615488,
                        "tran": "nvme",
                        "rota": False,
                        "model": None,
                        "mountpoint": "/",
                    },
                ],
            }
        ]
    }
    free_out = (
        "               total        used        free      shared  buff/cache   available\n"
        "Mem:     17179869184  5368709120  6442450944   314572800  5368709120 11274289152\n"
        "Swap:     8589934592           0  8589934592\n"
    )
    dmidecode_out = (
        "# dmidecode 3.5\n"
        "Handle 0x001A, DMI type 16, 23 bytes\n"
        "Physical Memory Array\n"
        "\tLocation: System Board Or Motherboard\n"
        "\tUse: System Memory\n"
        "\tMaximum Capacity: 64 GB\n"
        "\tNumber Of Devices: 2\n\n"
        "Handle 0x001B, DMI type 17, 92 bytes\n"
        "Memory Device\n"
        "\tSize: 16 GB\n"
        "\tForm Factor: SODIMM\n"
        "\tLocator: DIMM 0\n"
        "\tType: DDR5\n"
        "\tSpeed: 4800 MT/s\n"
        "\tManufacturer: Micron\n\n"
        "Handle 0x001C, DMI type 17, 92 bytes\n"
        "Memory Device\n"
        "\tSize: No Module Installed\n"
        "\tForm Factor: Unknown\n"
        "\tLocator: DIMM 1\n"
        "\tType: Unknown\n"
    )
    lspci_out = (
        "00:02.0 VGA compatible controller [0300]: Intel Corporation Raptor Lake-P [Iris Xe Graphics] [8086:a7a0] (rev 04)\n"
        "\tSubsystem: Lenovo Device [17aa:22f8]\n"
        "\tKernel driver in use: i915\n"
        "01:00.0 3D controller [0302]: NVIDIA Corporation GA107M [GeForce RTX 2050] [10de:25ad] (rev a1)\n"
        "\tSubsystem: Lenovo Device [17aa:22f9]\n"
        "\tKernel driver in use: nvidia\n"
    )
    nvidia_out = "NVIDIA GeForce RTX 2050, 4096, 550.54.14\n"

    return FixtureProfile(
        name="thinkpad_16gb_1of2",
        description="Linux laptop (ThinkPad): i7-1370P, 16 GB RAM (1/2 slots, 64 GB max), 1 TB NVMe, Intel Iris Xe + RTX 2050",
        commands={
            "lscpu_json": CommandOutput(
                command_id="lscpu_json",
                argv=["lscpu", "-J"],
                status=CommandStatus.OK,
                stdout=json.dumps(lscpu_data),
                returncode=0,
            ),
            "lsblk_json": CommandOutput(
                command_id="lsblk_json",
                argv=list(resolve_allowed_command("lsblk_json").argv),
                status=CommandStatus.OK,
                stdout=json.dumps(lsblk_data),
                returncode=0,
            ),
            "free_bytes": CommandOutput(
                command_id="free_bytes",
                argv=["free", "-b"],
                status=CommandStatus.OK,
                stdout=free_out,
                returncode=0,
            ),
            "dmidecode_memory": CommandOutput(
                command_id="dmidecode_memory",
                argv=["sudo", "-n", "dmidecode", "-t", "memory"],
                status=CommandStatus.OK,
                stdout=dmidecode_out,
                returncode=0,
                used_sudo=True,
            ),
            "lspci_nnk": CommandOutput(
                command_id="lspci_nnk",
                argv=["lspci", "-nnk"],
                status=CommandStatus.OK,
                stdout=lspci_out,
                returncode=0,
            ),
            "nvidia_smi": CommandOutput(
                command_id="nvidia_smi",
                argv=list(resolve_allowed_command("nvidia_smi").argv),
                status=CommandStatus.OK,
                stdout=nvidia_out,
                returncode=0,
            ),
            "uname_all": CommandOutput(
                command_id="uname_all",
                argv=["uname", "-a"],
                status=CommandStatus.OK,
                stdout="Linux thinkpad-t14 6.8.0-45-generic #45-Ubuntu SMP PREEMPT_DYNAMIC x86_64 GNU/Linux",
                returncode=0,
            ),
        },
        files={
            "/proc/meminfo": "MemTotal:       16777216 kB\nMemAvailable:   11010048 kB\nSwapTotal:       8388608 kB\n",
            "/sys/devices/virtual/dmi/id/sys_vendor": "LENOVO",
            "/sys/devices/virtual/dmi/id/product_name": "21HDCTO1WW",
            "/sys/devices/virtual/dmi/id/bios_version": "N3QET44W (1.44 )",
            "/sys/devices/virtual/dmi/id/product_serial": "PF4X9999",
            "/sys/class/power_supply/BAT0/status": "Discharging",
            "/sys/class/power_supply/BAT0/capacity": "78",
            "/sys/class/power_supply/BAT0/energy_full": "52400000",
            "/sys/class/power_supply/BAT0/energy_full_design": "57000000",
            "/sys/class/thermal/thermal_zone0/type": "x86_pkg_temp",
            "/sys/class/thermal/thermal_zone0/temp": "48000",
        },
    )


def _build_desktop_nvme_rtx_profile() -> FixtureProfile:
    """Workstation profile: AMD Ryzen 9, 32 GB in 2 of 4 slots (128 GB max), NVMe + SATA HDD, RTX 4070."""
    lscpu_data = {
        "lscpu": [
            {"field": "Architecture:", "data": "x86_64"},
            {"field": "CPU(s):", "data": "24"},
            {"field": "Thread(s) per core:", "data": "2"},
            {"field": "Core(s) per socket:", "data": "12"},
            {"field": "Socket(s):", "data": "1"},
            {"field": "Vendor ID:", "data": "AuthenticAMD"},
            {"field": "Model name:", "data": "AMD Ryzen 9 7900X 12-Core Processor"},
            {"field": "CPU max MHz:", "data": "5700.0000"},
            {"field": "CPU min MHz:", "data": "3000.0000"},
            {"field": "Virtualization:", "data": "AMD-V"},
        ]
    }
    lsblk_data = {
        "blockdevices": [
            {
                "name": "nvme0n1",
                "type": "disk",
                "size": 2000398934016,
                "tran": "nvme",
                "rota": False,
                "model": "WD_BLACK SN850X 2000GB",
                "mountpoint": "/",
            },
            {
                "name": "sda",
                "type": "disk",
                "size": 4000787030016,
                "tran": "sata",
                "rota": True,
                "model": "ST4000DM004-2CV104",
                "mountpoint": "/mnt/archive",
            },
        ]
    }
    free_out = (
        "               total        used        free      shared  buff/cache   available\n"
        "Mem:     34359738368 10737418240 15032385536   209715200  8589934592 23622320128\n"
        "Swap:              0           0           0\n"
    )
    dmidecode_out = (
        "Handle 0x0020, DMI type 16, 23 bytes\n"
        "Physical Memory Array\n"
        "\tMaximum Capacity: 128 GB\n"
        "\tNumber Of Devices: 4\n\n"
        "Handle 0x0021, DMI type 17, 92 bytes\n"
        "Memory Device\n"
        "\tSize: 16 GB\n"
        "\tLocator: DIMM_A1\n"
        "\tType: DDR5\n"
        "\tSpeed: 6000 MT/s\n\n"
        "Handle 0x0022, DMI type 17, 92 bytes\n"
        "Memory Device\n"
        "\tSize: No Module Installed\n"
        "\tLocator: DIMM_A2\n\n"
        "Handle 0x0023, DMI type 17, 92 bytes\n"
        "Memory Device\n"
        "\tSize: 16 GB\n"
        "\tLocator: DIMM_B1\n"
        "\tType: DDR5\n"
        "\tSpeed: 6000 MT/s\n\n"
        "Handle 0x0024, DMI type 17, 92 bytes\n"
        "Memory Device\n"
        "\tSize: No Module Installed\n"
        "\tLocator: DIMM_B2\n"
    )
    lspci_out = (
        "01:00.0 VGA compatible controller [0300]: NVIDIA Corporation AD104 [GeForce RTX 4070] [10de:2786] (rev a1)\n"
        "\tKernel driver in use: nvidia\n"
    )
    return FixtureProfile(
        name="desktop_nvme_rtx",
        description="Linux workstation: Ryzen 9 7900X, 32 GB (2/4 slots, 128 GB max), NVMe + SATA HDD, RTX 4070",
        commands={
            "lscpu_json": CommandOutput(
                command_id="lscpu_json",
                argv=["lscpu", "-J"],
                status=CommandStatus.OK,
                stdout=json.dumps(lscpu_data),
                returncode=0,
            ),
            "lsblk_json": CommandOutput(
                command_id="lsblk_json",
                argv=list(resolve_allowed_command("lsblk_json").argv),
                status=CommandStatus.OK,
                stdout=json.dumps(lsblk_data),
                returncode=0,
            ),
            "free_bytes": CommandOutput(
                command_id="free_bytes",
                argv=["free", "-b"],
                status=CommandStatus.OK,
                stdout=free_out,
                returncode=0,
            ),
            "dmidecode_memory": CommandOutput(
                command_id="dmidecode_memory",
                argv=["sudo", "-n", "dmidecode", "-t", "memory"],
                status=CommandStatus.OK,
                stdout=dmidecode_out,
                returncode=0,
                used_sudo=True,
            ),
            "lspci_nnk": CommandOutput(
                command_id="lspci_nnk",
                argv=["lspci", "-nnk"],
                status=CommandStatus.OK,
                stdout=lspci_out,
                returncode=0,
            ),
            "nvidia_smi": CommandOutput(
                command_id="nvidia_smi",
                argv=list(resolve_allowed_command("nvidia_smi").argv),
                status=CommandStatus.OK,
                stdout="NVIDIA GeForce RTX 4070, 12282, 550.54.14\n",
                returncode=0,
            ),
            "uname_all": CommandOutput(
                command_id="uname_all",
                argv=["uname", "-a"],
                status=CommandStatus.OK,
                stdout="Linux workstation-arch 6.11.2-arch1-1 #1 SMP PREEMPT_DYNAMIC x86_64 GNU/Linux",
                returncode=0,
            ),
        },
        files={
            "/sys/devices/virtual/dmi/id/sys_vendor": "ASUS",
            "/sys/devices/virtual/dmi/id/product_name": "ROG STRIX B650E-F",
            "/sys/devices/virtual/dmi/id/bios_version": "2613",
            "/sys/class/thermal/thermal_zone0/type": "k10temp",
            "/sys/class/thermal/thermal_zone0/temp": "54000",
        },
    )


def _build_minimal_no_root_profile() -> FixtureProfile:
    """Simulates a locked-down laptop without root (dmidecode denied, nvidia-smi missing)."""
    base = _build_thinkpad_profile()
    base.name = "minimal_no_root"
    base.description = "Unprivileged laptop: dmidecode permission denied, nvidia-smi missing"
    base.commands["dmidecode_memory"] = CommandOutput(
        command_id="dmidecode_memory",
        argv=["dmidecode", "-t", "memory"],
        status=CommandStatus.PERMISSION_DENIED,
        stderr="/dev/mem: Permission denied",
        returncode=1,
    )
    base.commands["nvidia_smi"] = CommandOutput(
        command_id="nvidia_smi",
        argv=list(resolve_allowed_command("nvidia_smi").argv),
        status=CommandStatus.MISSING_BINARY,
        stderr="Binary 'nvidia-smi' not found in PATH.",
    )
    return base


AVAILABLE_PROFILES: dict[str, FixtureProfile] = {
    "thinkpad_16gb_1of2": _build_thinkpad_profile(),
    "desktop_nvme_rtx": _build_desktop_nvme_rtx_profile(),
    "minimal_no_root": _build_minimal_no_root_profile(),
}


class FixtureExecutor:
    """Replays realistic Linux hardware snapshots while enforcing the exact same safety checks."""

    mode_name = "fixture"

    def __init__(self, profile_name: str = "thinkpad_16gb_1of2") -> None:
        if profile_name not in AVAILABLE_PROFILES:
            raise ValueError(
                f"Unknown fixture profile {profile_name!r}. Available: {list(AVAILABLE_PROFILES)}"
            )
        self.profile = copy.deepcopy(AVAILABLE_PROFILES[profile_name])

    def set_profile(self, profile_name: str) -> None:
        if profile_name not in AVAILABLE_PROFILES:
            raise ValueError(
                f"Unknown fixture profile {profile_name!r}. Available: {list(AVAILABLE_PROFILES)}"
            )
        self.profile = copy.deepcopy(AVAILABLE_PROFILES[profile_name])

    def run_allowed(self, command_id: str, try_sudo: bool = False) -> CommandOutput:
        spec = resolve_allowed_command(command_id)
        out = self.profile.commands.get(command_id)
        if out is None:
            return CommandOutput(
                command_id=command_id,
                argv=list(spec.argv),
                status=CommandStatus.MISSING_BINARY,
                stderr=f"Simulated missing binary for {command_id}",
            )
        return out

    def read_sysfs(self, path: str) -> FileReadOutput:
        normalized = validate_sysfs_path(path)
        content = self.profile.files.get(normalized)
        if content is None:
            return FileReadOutput(
                path=normalized,
                status=CommandStatus.ERROR,
                error=f"File not found in fixture: {normalized}",
            )
        return FileReadOutput(path=normalized, status=CommandStatus.OK, content=content)

    def list_sysfs_dir(self, path: str) -> list[str]:
        normalized = validate_sysfs_path(path).rstrip("/") + "/"
        entries: set[str] = set()
        for file_path in self.profile.files:
            if file_path.startswith(normalized):
                remainder = file_path[len(normalized) :]
                if remainder:
                    entries.add(remainder.split("/")[0])
        return sorted(entries)
