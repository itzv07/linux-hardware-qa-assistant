"""Application configuration using pydantic-settings."""

from __future__ import annotations

import platform
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for the Hardware Q&A Assistant."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    hw_execution_mode: Literal["auto", "linux", "fixture"] = "auto"
    hw_fixture_profile: str = "thinkpad_16gb_1of2"

    hw_llm_provider: Literal[
        "deterministic", "ollama", "local_openai", "gemini", "openai", "anthropic"
    ] = "deterministic"

    # Local LLM engines (Ollama, vLLM, llama.cpp)
    hw_ollama_base_url: str = "http://localhost:11434"
    hw_ollama_model: str = "llama3.2:3b"
    hw_local_openai_base_url: str = "http://localhost:8000/v1"
    hw_local_openai_model: str = "default"

    # Cloud LLM keys & models
    gemini_api_key: str = ""
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    hw_gemini_model: str = "gemini-3.5-flash-lite"
    hw_openai_model: str = "gpt-4o-mini"
    hw_anthropic_model: str = "claude-3-5-haiku-latest"

    # Privacy, safety & privilege helper
    hw_privacy_redact_identifiers: bool = True
    hw_command_timeout_seconds: float = 5.0
    hw_max_output_bytes: int = 262144
    hw_priv_socket: str = ""

    def resolved_execution_mode(self) -> Literal["linux", "fixture"]:
        """Resolve 'auto' to 'linux' on Linux hosts and 'fixture' elsewhere."""
        if self.hw_execution_mode == "auto":
            return "linux" if platform.system().lower() == "linux" else "fixture"
        return self.hw_execution_mode
