"""Safety tests: allow-list enforcement, shell injection rejection, path traversal protection."""

import pytest

from hw_assistant.executors import FixtureExecutor
from hw_assistant.safety import (
    SecurityViolationError,
    resolve_allowed_command,
    validate_sysfs_path,
)
from hw_assistant.tools import HardwareToolRegistry


def test_rejects_arbitrary_and_injected_commands():
    for bad in [
        "rm -rf /",
        "bash",
        "lscpu_json; cat /etc/shadow",
        "free_bytes && id",
        "$(whoami)",
        "dmidecode -t memory",  # must use command_id, not raw shell string
    ]:
        with pytest.raises(SecurityViolationError):
            resolve_allowed_command(bad)


def test_accepts_allow_listed_command():
    spec = resolve_allowed_command("lscpu_json")
    assert spec.argv == ("lscpu", "-J")


def test_rejects_sysfs_path_traversal_and_non_sysfs():
    for bad_path in [
        "/etc/passwd",
        "/sys/block/../../etc/shadow",
        "/proc/meminfo\x00.txt",
        "relative/path",
        "/home/user/.ssh/id_rsa",
        "/sys/class/drm/;id",
    ]:
        with pytest.raises(SecurityViolationError):
            validate_sysfs_path(bad_path)


def test_accepts_valid_sysfs_paths():
    assert validate_sysfs_path("/proc/meminfo") == "/proc/meminfo"
    assert validate_sysfs_path("/sys/block/nvme0n1/queue/rotational") == "/sys/block/nvme0n1/queue/rotational"


def test_registry_rejects_unknown_tool():
    registry = HardwareToolRegistry(FixtureExecutor("thinkpad_16gb_1of2"))
    with pytest.raises(ValueError):
        registry.invoke("run_arbitrary_shell")
