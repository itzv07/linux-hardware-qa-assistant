"""Tests for root-permission degradation and privacy redaction."""

from hw_assistant.agent import HardwareAssistantAgent, redact_tool_result
from hw_assistant.config import Settings
from hw_assistant.executors import FixtureExecutor
from hw_assistant.models import ConfidenceLevel, ToolResult
from hw_assistant.tools import HardwareToolRegistry


def test_no_root_dmidecode_graceful_fallback():
    executor = FixtureExecutor("minimal_no_root")
    registry = HardwareToolRegistry(executor)
    agent = HardwareAssistantAgent(
        registry=registry,
        settings=Settings(hw_execution_mode="fixture", hw_llm_provider="deterministic"),
    )

    resp = agent.ask("Can I add more RAM, and how much?")
    mem_result = resp.tools_called[0]
    assert mem_result.confidence == ConfidenceLevel.PARTIAL
    assert mem_result.missing_permissions
    assert "16 GB" in resp.answer
    assert "I don't know" in resp.answer
    assert "dmidecode" in resp.answer


def test_privacy_redaction_strips_identifiers():
    raw = ToolResult(
        tool_name="get_system_overview",
        confidence=ConfidenceLevel.COMPLETE,
        data={
            "hostname": "my-secret-laptop",
            "serial_number": "PF4X9999",
            "notes": "MAC aa:bb:cc:dd:ee:ff UUID 123e4567-e89b-12d3-a456-426614174000",
        },
    )
    redacted = redact_tool_result(raw)
    assert redacted.data["hostname"] == "[REDACTED]"
    assert redacted.data["serial_number"] == "[REDACTED]"
    assert "[REDACTED_MAC]" in redacted.data["notes"]
    assert "[REDACTED_UUID]" in redacted.data["notes"]
    # Original remains untouched
    assert raw.data["hostname"] == "my-secret-laptop"
