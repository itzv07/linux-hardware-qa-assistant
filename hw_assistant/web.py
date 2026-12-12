"""Local web server for the Linux Hardware Q&A Assistant."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from hw_assistant.agent import HardwareAssistantAgent
from hw_assistant.config import Settings
from hw_assistant.executors import AVAILABLE_PROFILES, FixtureExecutor, LinuxExecutor
from hw_assistant.tools import HardwareToolRegistry

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(title="hw-ask", version="0.1.0")


class AskRequest(BaseModel):
    query: str


class ProfileRequest(BaseModel):
    profile: str


class ProviderRequest(BaseModel):
    provider: str


class _RuntimeState:
    def __init__(self) -> None:
        self.settings = Settings()
        mode = self.settings.resolved_execution_mode()
        if mode == "linux":
            self.executor: FixtureExecutor | LinuxExecutor = LinuxExecutor(
                timeout_seconds=self.settings.hw_command_timeout_seconds,
                max_output_bytes=self.settings.hw_max_output_bytes,
                priv_socket=self.settings.hw_priv_socket,
            )
        else:
            self.executor = FixtureExecutor(profile_name=self.settings.hw_fixture_profile)
        self.registry = HardwareToolRegistry(self.executor)
        self.agent = HardwareAssistantAgent(registry=self.registry, settings=self.settings)


state = _RuntimeState()


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    html_path = STATIC_DIR / "index.html"
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))


@app.get("/api/status")
def get_status() -> dict[str, Any]:
    profile = state.executor.profile.name if isinstance(state.executor, FixtureExecutor) else "native-linux"
    return {
        "mode": state.executor.mode_name,
        "profile": profile,
        "available_profiles": list(AVAILABLE_PROFILES.keys()),
        "provider": state.settings.hw_llm_provider,
        "available_providers": [
            "deterministic",
            "ollama",
            "local_openai",
            "gemini",
            "openai",
            "anthropic",
        ],
        "privacy_redaction": state.settings.hw_privacy_redact_identifiers,
        "tools": [
            {"name": t.name, "description": t.description}
            for t in state.registry.list_tools()
        ],
    }


@app.get("/api/snapshot")
def get_snapshot() -> dict[str, Any]:
    return {
        "cpu": state.registry.invoke("get_cpu_info").model_dump(),
        "memory": state.registry.invoke("get_memory_info").model_dump(),
        "storage": state.registry.invoke("get_storage_info").model_dump(),
        "gpu": state.registry.invoke("get_gpu_info").model_dump(),
        "battery": state.registry.invoke("get_battery_and_thermals").model_dump(),
        "system": state.registry.invoke("get_system_overview").model_dump(),
    }


@app.post("/api/ask")
def ask_question(req: AskRequest) -> dict[str, Any]:
    resp = state.agent.ask(req.query)
    return {
        "answer": resp.answer,
        "provider_used": resp.provider_used,
        "grounded": resp.grounded,
        "tools_called": [t.model_dump() for t in resp.tools_called],
    }


@app.post("/api/profile")
def switch_profile(req: ProfileRequest) -> dict[str, Any]:
    if not isinstance(state.executor, FixtureExecutor):
        raise HTTPException(status_code=400, detail="Profile switching is only available in fixture mode.")
    if req.profile not in AVAILABLE_PROFILES:
        raise HTTPException(status_code=404, detail=f"Unknown profile: {req.profile}")
    state.executor.set_profile(req.profile)
    state.agent.clear_history()
    return {"profile": req.profile}


@app.post("/api/provider")
def switch_provider(req: ProviderRequest) -> dict[str, Any]:
    allowed = {"deterministic", "ollama", "local_openai", "gemini", "openai", "anthropic"}
    if req.provider not in allowed:
        raise HTTPException(status_code=400, detail=f"Unknown provider: {req.provider}")
    state.settings.hw_llm_provider = req.provider  # type: ignore[assignment]
    return {"provider": state.settings.hw_llm_provider}


@app.post("/api/clear")
def clear_chat() -> dict[str, str]:
    state.agent.clear_history()
    return {"status": "cleared"}
