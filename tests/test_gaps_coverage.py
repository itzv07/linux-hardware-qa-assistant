"""Tests for scalar parameter validation, distro fallbacks, grounding checks, and schemas."""

import pytest

from hw_assistant.agent.grounding import verify_response_grounding
from hw_assistant.executors import FixtureExecutor
from hw_assistant.models import CommandOutput, CommandStatus, ConfidenceLevel, ToolResult
from hw_assistant.parsers import parse_cpu, parse_gpu
from hw_assistant.safety import SecurityViolationError
from hw_assistant.tools import HardwareToolRegistry


def test_scalar_device_name_validation():
    registry = HardwareToolRegistry(FixtureExecutor("desktop_nvme_rtx"))
    res = registry.invoke("get_storage_info", device_name="nvme0n1")
    assert len(res.data["devices"]) == 1
    assert res.data["devices"][0]["name"] == "nvme0n1"

    for bad in ["nvme0n1;id", "../etc", "sda && rm", "a" * 40]:
        with pytest.raises(SecurityViolationError):
            registry.invoke("get_storage_info", device_name=bad)

    with pytest.raises(ValueError):
        registry.invoke("get_storage_info", unexpected_arg="foo")


def test_lscpu_plain_text_fallback():
    ex = FixtureExecutor("thinkpad_16gb_1of2")
    ex.profile.commands["lscpu_json"] = CommandOutput(
        command_id="lscpu_json",
        argv=["lscpu", "-J"],
        status=CommandStatus.ERROR,
        stderr="lscpu: invalid option -- 'J'",
        returncode=1,
    )
    ex.profile.commands["lscpu_text"] = CommandOutput(
        command_id="lscpu_text",
        argv=["lscpu"],
        status=CommandStatus.OK,
        stdout=(
            "Architecture:                    x86_64\n"
            "CPU(s):                          8\n"
            "Core(s) per socket:              4\n"
            "Socket(s):                       1\n"
            "Vendor ID:                       GenuineIntel\n"
            "Model name:                      Intel(R) Core(TM) i5-1135G7\n"
        ),
        returncode=0,
    )
    res = parse_cpu(ex)
    assert res.confidence == ConfidenceLevel.COMPLETE
    assert res.sources_used == ["lscpu"]
    assert res.data["model_name"] == "Intel(R) Core(TM) i5-1135G7"
    assert res.data["physical_cores"] == 4


def test_gpu_sys_class_drm_fallback():
    ex = FixtureExecutor("minimal_no_root")
    ex.profile.commands["lspci_nnk"] = CommandOutput(
        command_id="lspci_nnk",
        argv=["lspci", "-nnk"],
        status=CommandStatus.MISSING_BINARY,
        stderr="lspci not found",
    )
    ex.profile.files["/sys/class/drm/card0/device/vendor"] = "0x8086"
    ex.profile.files["/sys/class/drm/card0/device/device"] = "0xa7a0"

    res = parse_gpu(ex)
    assert res.confidence == ConfidenceLevel.PARTIAL
    assert "/sys/class/drm/card0" in res.sources_used
    assert res.data["gpus"][0]["vendor"] == "Intel"


def test_post_llm_numeric_grounding_verifier():
    tr = ToolResult(
        tool_name="get_memory_info",
        confidence=ConfidenceLevel.COMPLETE,
        data={"total_gb": 16.0, "slots_used": 1, "slots_total": 2, "max_board_capacity_gb": 64.0},
    )
    ok_report = verify_response_grounding("You have 16 GB in 1 of 2 slots (max 64 GB).", [tr])
    assert ok_report.is_grounded is True

    bad_report = verify_response_grounding("You have 128 GB of RAM in 4 slots.", [tr])
    assert bad_report.is_grounded is False
    assert 128.0 in bad_report.unverified_numbers


def test_anthropic_schemas_exported():
    registry = HardwareToolRegistry(FixtureExecutor("thinkpad_16gb_1of2"))
    schemas = registry.anthropic_schemas()
    assert len(schemas) == 6
    assert any(s["name"] == "get_storage_info" and "device_name" in s["input_schema"]["properties"] for s in schemas)
