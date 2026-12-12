"""Parser unit tests across CPU, RAM, Storage, GPU, and Battery/Thermals."""

from hw_assistant.executors import FixtureExecutor
from hw_assistant.models import ConfidenceLevel
from hw_assistant.parsers import (
    parse_battery_thermals,
    parse_cpu,
    parse_gpu,
    parse_memory,
    parse_storage,
    parse_system_overview,
)


def test_parse_memory_thinkpad_ram_upgrade_math():
    executor = FixtureExecutor("thinkpad_16gb_1of2")
    res = parse_memory(executor)
    assert res.confidence == ConfidenceLevel.COMPLETE
    assert res.data["total_gb"] == 16.0
    assert res.data["slots_used"] == 1
    assert res.data["slots_total"] == 2
    assert res.data["slots_free"] == 1
    assert res.data["max_board_capacity_gb"] == 64.0
    assert res.data["max_single_stick_addable_gb"] == 32.0
    assert res.data["is_upgradeable"] is True


def test_parse_memory_desktop_4_slots():
    executor = FixtureExecutor("desktop_nvme_rtx")
    res = parse_memory(executor)
    assert res.confidence == ConfidenceLevel.COMPLETE
    assert res.data["total_gb"] == 32.0
    assert res.data["slots_used"] == 2
    assert res.data["slots_total"] == 4
    assert res.data["max_board_capacity_gb"] == 128.0
    assert res.data["max_single_stick_addable_gb"] == 32.0


def test_parse_storage_nvme_and_hdd():
    executor = FixtureExecutor("desktop_nvme_rtx")
    res = parse_storage(executor)
    assert res.confidence == ConfidenceLevel.COMPLETE
    devices = res.data["devices"]
    assert len(devices) == 2
    assert devices[0]["is_nvme"] is True
    assert devices[0]["media_type"] == "NVMe SSD"
    assert devices[1]["is_nvme"] is False
    assert devices[1]["rotational"] is True
    assert devices[1]["media_type"] == "SATA HDD"


def test_parse_gpu_hybrid_laptop():
    executor = FixtureExecutor("thinkpad_16gb_1of2")
    res = parse_gpu(executor)
    assert res.confidence == ConfidenceLevel.COMPLETE
    gpus = res.data["gpus"]
    assert len(gpus) == 2
    assert gpus[0]["vendor"] == "Intel"
    assert gpus[0]["kernel_driver"] == "i915"
    assert gpus[1]["vendor"] == "NVIDIA"
    assert gpus[1]["vram_mb"] == 4096
    assert gpus[1]["is_discrete"] is True


def test_parse_cpu_and_battery_and_overview():
    executor = FixtureExecutor("thinkpad_16gb_1of2")
    cpu = parse_cpu(executor)
    assert cpu.confidence == ConfidenceLevel.COMPLETE
    assert "i7-1370P" in cpu.data["model_name"]
    assert cpu.data["physical_cores"] == 8
    assert cpu.data["logical_threads"] == 16

    bat = parse_battery_thermals(executor)
    assert bat.data["battery_present"] is True
    assert bat.data["battery_capacity_percent"] == 78
    assert bat.data["thermal_zones"]["x86_pkg_temp"] == 48.0

    ov = parse_system_overview(executor)
    assert ov.data["board_vendor"] == "LENOVO"
