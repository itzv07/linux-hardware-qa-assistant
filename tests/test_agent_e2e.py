"""End-to-end conversation and CLI tests."""

from hw_assistant.agent import HardwareAssistantAgent
from hw_assistant.cli import main as cli_main
from hw_assistant.config import Settings
from hw_assistant.executors import FixtureExecutor
from hw_assistant.tools import HardwareToolRegistry


def test_e2e_pdf_reference_scenarios():
    executor = FixtureExecutor("thinkpad_16gb_1of2")
    registry = HardwareToolRegistry(executor)
    agent = HardwareAssistantAgent(
        registry=registry,
        settings=Settings(hw_execution_mode="fixture", hw_llm_provider="deterministic"),
    )

    # 1. RAM upgrade question (PDF Example)
    r1 = agent.ask("Can I add more RAM, and how much?")
    assert "16 GB" in r1.answer
    assert "1 of 2 slots" in r1.answer
    assert "64 GB" in r1.answer
    assert "32 GB" in r1.answer

    # 2. Storage NVMe question (PDF Core Flow)
    r2 = agent.ask("Is my SSD NVMe?")
    assert "NVMe" in r2.answer
    assert "Samsung SSD 980 PRO" in r2.answer

    # 3. Follow-up question (PDF Requirement: "and what about the GPU?")
    r3 = agent.ask("and what about the GPU?")
    assert "Iris Xe Graphics" in r3.answer
    assert "RTX 2050" in r3.answer
    assert "4096 MB" in r3.answer


def test_cli_single_shot_query(capsys):
    exit_code = cli_main(
        ["--mode", "fixture", "--profile", "thinkpad_16gb_1of2", "-q", "Is my SSD NVMe?"]
    )
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "NVMe" in captured.out
