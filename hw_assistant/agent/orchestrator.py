"""Multi-turn Hardware Q&A orchestrator with deterministic offline + local/cloud LLM support."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import httpx

from hw_assistant.agent.grounding import verify_response_grounding
from hw_assistant.agent.privacy import redact_tool_result
from hw_assistant.config import Settings
from hw_assistant.models import ConfidenceLevel, ToolResult
from hw_assistant.tools.registry import HardwareToolRegistry

SYSTEM_PROMPT = """You are a local Linux Hardware Q&A Assistant.
STRICT RULES:
1. NEVER guess or invent hardware specifications. Always call the provided read-only inspection tools first.
2. Base every number, model name, slot count, and capability strictly on the tool output.
3. If a tool reports missing_permissions (e.g., dmidecode requires root) or unavailable data, explicitly say "I don't know" for that specific fact and explain what permission or tool is missing.
4. Be concise, clear, and directly answer the user's question (including follow-ups like "and what about the GPU?")."""


@dataclass
class AgentTurnResponse:
    answer: str
    tools_called: list[ToolResult] = field(default_factory=list)
    provider_used: str = "deterministic"
    grounded: bool = True


class HardwareAssistantAgent:
    """Coordinates intent/tool selection, execution, context tracking, and grounded synthesis."""

    def __init__(self, registry: HardwareToolRegistry, settings: Settings) -> None:
        self.registry = registry
        self.settings = settings
        self.history: list[dict[str, str]] = []
        self.last_topic: str | None = None
        self.cached_results: dict[str, ToolResult] = {}

    def clear_history(self) -> None:
        self.history.clear()
        self.last_topic = None
        self.cached_results.clear()

    def ask(self, user_query: str) -> AgentTurnResponse:
        query = user_query.strip()
        if not query:
            return AgentTurnResponse(answer="Please ask a question about your Linux hardware.")

        provider = self.settings.hw_llm_provider
        if provider == "ollama":
            try:
                return self._finalize_llm_response(self._ask_ollama(query))
            except Exception as exc:
                fallback = self._ask_deterministic(query)
                fallback.answer = (
                    f"[Ollama unavailable ({exc}); using offline deterministic engine]\n\n"
                    + fallback.answer
                )
                return fallback

        if provider == "local_openai":
            try:
                return self._finalize_llm_response(
                    self._ask_openai_compatible(
                        query=query,
                        base_url=self.settings.hw_local_openai_base_url,
                        model=self.settings.hw_local_openai_model,
                        api_key=None,
                        provider_label=f"local_openai:{self.settings.hw_local_openai_model}",
                        redact=False,
                    )
                )
            except Exception as exc:
                fallback = self._ask_deterministic(query)
                fallback.answer = (
                    f"[Local OpenAI-compatible server unavailable ({exc}); using offline deterministic engine]\n\n"
                    + fallback.answer
                )
                return fallback

        if provider == "gemini" and self.settings.gemini_api_key:
            try:
                return self._finalize_llm_response(self._ask_gemini(query))
            except Exception as exc:
                fallback = self._ask_deterministic(query)
                fallback.answer = (
                    f"[Gemini unavailable ({exc}); using offline deterministic engine]\n\n"
                    + fallback.answer
                )
                return fallback

        if provider == "openai" and self.settings.openai_api_key:
            try:
                return self._finalize_llm_response(
                    self._ask_openai_compatible(
                        query=query,
                        base_url="https://api.openai.com/v1",
                        model=self.settings.hw_openai_model,
                        api_key=self.settings.openai_api_key,
                        provider_label=f"openai:{self.settings.hw_openai_model}",
                        redact=True,
                    )
                )
            except Exception as exc:
                fallback = self._ask_deterministic(query)
                fallback.answer = (
                    f"[OpenAI unavailable ({exc}); using offline deterministic engine]\n\n"
                    + fallback.answer
                )
                return fallback

        if provider == "anthropic" and self.settings.anthropic_api_key:
            try:
                return self._finalize_llm_response(self._ask_anthropic(query))
            except Exception as exc:
                fallback = self._ask_deterministic(query)
                fallback.answer = (
                    f"[Anthropic unavailable ({exc}); using offline deterministic engine]\n\n"
                    + fallback.answer
                )
                return fallback

        return self._ask_deterministic(query)

    def _finalize_llm_response(self, resp: AgentTurnResponse) -> AgentTurnResponse:
        report = verify_response_grounding(resp.answer, resp.tools_called)
        resp.grounded = report.is_grounded
        if not report.is_grounded:
            resp.answer += (
                f"\n\n[Grounding Warning: Unverified numeric claim(s) {report.unverified_numbers} "
                f"did not match tool outputs.]"
            )
        return resp

    # Offline rule-based engine
    def _route_tools_deterministic(self, query: str) -> list[str]:
        q = query.lower()
        selected: list[str] = []

        if any(k in q for k in ("ram", "memory", "dimm", "slot", "sodimm", "upgrade", "swap")):
            selected.append("get_memory_info")
        if any(k in q for k in ("ssd", "nvme", "hdd", "disk", "drive", "storage", "partition", "sata")):
            selected.append("get_storage_info")
        if any(k in q for k in ("gpu", "graphics", "video", "vram", "nvidia", "amd", "radeon", "intel iris", "display")):
            selected.append("get_gpu_info")
        if any(k in q for k in ("cpu", "processor", "core", "thread", "clock", "ghz", "mhz", "arch", "virtualization")):
            selected.append("get_cpu_info")
        if any(k in q for k in ("battery", "charge", "temp", "thermal", "heat", "hot", "health")):
            selected.append("get_battery_and_thermals")
        if any(k in q for k in ("board", "motherboard", "bios", "laptop", "model", "kernel", "os", "overview", "spec", "specs", "hardware")):
            selected.append("get_system_overview")
            if "spec" in q or "hardware" in q or "overview" in q:
                for t in ("get_cpu_info", "get_memory_info", "get_storage_info", "get_gpu_info"):
                    if t not in selected:
                        selected.append(t)

        if not selected and self.last_topic:
            if any(k in q for k in ("what about", "how about", "more", "soldered", "driver", "vram", "fast", "speed", "capacity")):
                selected.append(self.last_topic)

        return selected

    def _format_memory_answer(self, res: ToolResult, query: str) -> str:
        d = res.data
        parts: list[str] = []
        total = d.get("total_gb")
        avail = d.get("available_gb")
        slots_used = d.get("slots_used")
        slots_total = d.get("slots_total")
        max_cap = d.get("max_board_capacity_gb")
        max_single = d.get("max_single_stick_addable_gb")
        is_upg = d.get("is_upgradeable")

        if slots_used is not None and slots_total is not None and total is not None:
            line = f"You have {total:g} GB of RAM installed in {slots_used} of {slots_total} slots"
            if max_cap is not None:
                line += f". The board supports up to {max_cap:g} GB"
                if is_upg and max_single:
                    line += f", so you can add a stick of up to {max_single:g} GB"
                elif slots_used >= slots_total:
                    line += " (all slots are currently occupied; upgrading requires replacing existing stick(s))"
            parts.append(line + ".")
        elif total is not None:
            parts.append(
                f"You have {total:g} GB of RAM installed (currently ~{avail:g} GB available)."
                if avail is not None
                else f"You have {total:g} GB of RAM installed."
            )
        else:
            parts.append("I don't know how much RAM is installed because memory tools could not be read.")

        modules = [m for m in d.get("modules", []) if m.get("populated")]
        if modules:
            mod_strs = []
            for m in modules:
                desc = f"{m.get('locator')}: {m.get('size_gb'):g} GB"
                if m.get("mem_type"):
                    desc += f" {m['mem_type']}"
                if m.get("speed_mts"):
                    desc += f" @ {m['speed_mts']} MT/s"
                mod_strs.append(desc)
            parts.append("Installed modules: " + "; ".join(mod_strs) + ".")

        if res.missing_permissions:
            parts.append(
                "Note: I don't know the exact DIMM slot count or maximum board capacity because "
                + " ".join(res.missing_permissions)
            )
        return "\n".join(parts)

    def _format_storage_answer(self, res: ToolResult, query: str) -> str:
        devices = res.data.get("devices", [])
        if not devices:
            return "I don't know what storage drives are installed (no block devices could be inspected)."
        lines: list[str] = []
        for dev in devices:
            name = dev.get("path") or dev.get("name")
            model = dev.get("model") or "Unknown model"
            size = f"{dev['size_gb']} GB" if dev.get("size_gb") else "unknown size"
            media = dev.get("media_type") or "Unknown"
            tran = dev.get("transport") or "unknown"
            nvme_tag = "Yes, NVMe" if dev.get("is_nvme") else f"No ({media})"
            if "nvme" in query.lower():
                lines.append(
                    f"- {nvme_tag}: `{name}` ({model}, {size}, transport=`{tran}`, rotational={dev.get('rotational')})."
                )
            else:
                lines.append(f"- `{name}`: {model} — {size} [{media}, transport=`{tran}`]")
        return "\n".join(lines)

    def _format_gpu_answer(self, res: ToolResult) -> str:
        gpus = res.data.get("gpus", [])
        if not gpus:
            return "I don't know what GPU is installed (no graphics controllers were detected)."
        lines: list[str] = []
        for g in gpus:
            kind = "Discrete" if g.get("is_discrete") else "Integrated"
            line = f"- {kind} GPU (`{g.get('slot')}`): {g.get('model')}"
            if g.get("kernel_driver"):
                line += f" | driver: `{g['kernel_driver']}`"
            if g.get("vram_mb"):
                line += f" | VRAM: {g['vram_mb']} MB ({round(g['vram_mb'] / 1024, 1)} GB)"
            lines.append(line)
        return "\n".join(lines)

    def _format_cpu_answer(self, res: ToolResult) -> str:
        d = res.data
        if res.confidence == ConfidenceLevel.UNAVAILABLE:
            return "I don't know the CPU specifications (CPU inspection tools were unavailable)."
        model = d.get("model_name") or "Unknown CPU"
        cores = d.get("physical_cores")
        threads = d.get("logical_threads")
        arch = d.get("architecture") or "unknown arch"
        max_mhz = d.get("max_mhz")
        summary = f"CPU: {model} ({arch})"
        if cores and threads:
            summary += f", {cores} physical cores / {threads} threads"
        elif threads:
            summary += f", {threads} logical threads"
        if max_mhz:
            summary += f", boost up to {round(max_mhz / 1000, 2)} GHz"
        return summary + "."

    def _format_battery_answer(self, res: ToolResult) -> str:
        d = res.data
        parts: list[str] = []
        if d.get("battery_present"):
            cap = d.get("battery_capacity_percent")
            status = d.get("battery_status") or "Unknown"
            health = d.get("battery_health_percent")
            line = f"Battery: {cap}% ({status})" if cap is not None else f"Battery: {status}"
            if health is not None:
                line += f", health {health}% of design capacity"
            parts.append(line + ".")
        elif d.get("battery_present") is False:
            parts.append("No battery detected.")

        temps = d.get("thermal_zones") or {}
        if temps:
            temp_str = ", ".join(f"{k}: {v}°C" for k, v in temps.items())
            parts.append(f"Thermals: {temp_str}.")
        return "\n".join(parts) if parts else "I don't know battery or thermal status (sysfs nodes unavailable)."

    def _format_overview_answer(self, res: ToolResult) -> str:
        d = res.data
        parts = []
        if d.get("board_vendor") or d.get("board_name"):
            parts.append(f"System: {d.get('board_vendor', '')} {d.get('board_name', '')}".strip())
        if d.get("bios_version"):
            parts.append(f"BIOS: {d['bios_version']}")
        if d.get("os_kernel"):
            parts.append(f"Kernel: {d['os_kernel']}")
        return " | ".join(parts) if parts else "I don't know the system overview details."

    def _ask_deterministic(self, query: str) -> AgentTurnResponse:
        tool_names = self._route_tools_deterministic(query)
        if not tool_names:
            return AgentTurnResponse(
                answer=(
                    "I can answer questions about your Linux laptop's **CPU**, **RAM & upgrade slots**, "
                    "**storage/NVMe**, **GPU**, **battery/thermals**, and **system/BIOS**. "
                    "Try asking: *'Can I add more RAM, and how much?'* or *'Is my SSD NVMe?'*"
                ),
                provider_used="deterministic",
            )

        results: list[ToolResult] = []
        sections: list[str] = []
        for name in tool_names:
            res = self.registry.invoke(name)
            results.append(res)
            self.cached_results[name] = res
            self.last_topic = name

            if name == "get_memory_info":
                sections.append(self._format_memory_answer(res, query))
            elif name == "get_storage_info":
                sections.append(self._format_storage_answer(res, query))
            elif name == "get_gpu_info":
                sections.append(self._format_gpu_answer(res))
            elif name == "get_cpu_info":
                sections.append(self._format_cpu_answer(res))
            elif name == "get_battery_and_thermals":
                sections.append(self._format_battery_answer(res))
            elif name == "get_system_overview":
                sections.append(self._format_overview_answer(res))

        answer = "\n\n".join(sections)
        self.history.append({"role": "user", "content": query})
        self.history.append({"role": "assistant", "content": answer})
        return AgentTurnResponse(
            answer=answer,
            tools_called=results,
            provider_used="deterministic",
        )

    # Local Ollama tool-calling loop
    def _ask_ollama(self, query: str) -> AgentTurnResponse:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            *self.history[-8:],
            {"role": "user", "content": query},
        ]
        tools_called: list[ToolResult] = []

        with httpx.Client(timeout=60.0) as client:
            for _ in range(4):
                resp = client.post(
                    f"{self.settings.hw_ollama_base_url.rstrip('/')}/api/chat",
                    json={
                        "model": self.settings.hw_ollama_model,
                        "messages": messages,
                        "tools": self.registry.openai_schemas(),
                        "stream": False,
                        "options": {"temperature": 0.0},
                    },
                )
                resp.raise_for_status()
                msg = resp.json().get("message", {})
                tool_calls = msg.get("tool_calls") or []
                if not tool_calls:
                    answer = msg.get("content", "").strip()
                    self.history.append({"role": "user", "content": query})
                    self.history.append({"role": "assistant", "content": answer})
                    return AgentTurnResponse(
                        answer=answer,
                        tools_called=tools_called,
                        provider_used=f"ollama:{self.settings.hw_ollama_model}",
                    )

                messages.append(msg)
                for tc in tool_calls:
                    fn = tc["function"]
                    fn_name = fn["name"]
                    fn_args = fn.get("arguments") or {}
                    if isinstance(fn_args, str):
                        fn_args = json.loads(fn_args) if fn_args.strip() else {}
                    res = self.registry.invoke(fn_name, **fn_args)
                    tools_called.append(res)
                    messages.append({"role": "tool", "content": res.model_dump_json()})

        return self._ask_deterministic(query)

    # OpenAI and local OpenAI-compatible (vLLM / llama.cpp) loop
    def _prepare_result_for_cloud(self, res: ToolResult, redact: bool) -> ToolResult:
        if redact and self.settings.hw_privacy_redact_identifiers:
            return redact_tool_result(res)
        return res

    def _ask_openai_compatible(
        self,
        query: str,
        base_url: str,
        model: str,
        api_key: str | None,
        provider_label: str,
        redact: bool,
    ) -> AgentTurnResponse:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            *self.history[-8:],
            {"role": "user", "content": query},
        ]
        tools_called: list[ToolResult] = []
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

        with httpx.Client(timeout=45.0) as client:
            for _ in range(4):
                resp = client.post(
                    f"{base_url.rstrip('/')}/chat/completions",
                    headers=headers,
                    json={
                        "model": model,
                        "messages": messages,
                        "tools": self.registry.openai_schemas(),
                        "temperature": 0.0,
                    },
                )
                resp.raise_for_status()
                msg = resp.json()["choices"][0]["message"]
                tool_calls = msg.get("tool_calls") or []
                if not tool_calls:
                    answer = (msg.get("content") or "").strip()
                    self.history.append({"role": "user", "content": query})
                    self.history.append({"role": "assistant", "content": answer})
                    return AgentTurnResponse(
                        answer=answer,
                        tools_called=tools_called,
                        provider_used=provider_label,
                    )

                messages.append(msg)
                for tc in tool_calls:
                    fn = tc["function"]
                    fn_name = fn["name"]
                    fn_args = fn.get("arguments") or {}
                    if isinstance(fn_args, str):
                        fn_args = json.loads(fn_args) if fn_args.strip() else {}
                    res = self.registry.invoke(fn_name, **fn_args)
                    tools_called.append(res)
                    safe_res = self._prepare_result_for_cloud(res, redact=redact)
                    messages.append(
                        {"role": "tool", "tool_call_id": tc["id"], "content": safe_res.model_dump_json()}
                    )

        return self._ask_deterministic(query)

    # Anthropic Claude tool-calling loop
    def _ask_anthropic(self, query: str) -> AgentTurnResponse:
        messages: list[dict] = [*self.history[-8:], {"role": "user", "content": query}]
        tools_called: list[ToolResult] = []

        with httpx.Client(timeout=45.0) as client:
            for _ in range(4):
                resp = client.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={
                        "x-api-key": self.settings.anthropic_api_key,
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json",
                    },
                    json={
                        "model": self.settings.hw_anthropic_model,
                        "max_tokens": 1024,
                        "temperature": 0.0,
                        "system": SYSTEM_PROMPT,
                        "tools": self.registry.anthropic_schemas(),
                        "messages": messages,
                    },
                )
                resp.raise_for_status()
                body = resp.json()
                content_blocks = body.get("content", [])
                tool_uses = [b for b in content_blocks if b.get("type") == "tool_use"]
                if not tool_uses:
                    text_parts = [b.get("text", "") for b in content_blocks if b.get("type") == "text"]
                    answer = "\n".join(text_parts).strip()
                    self.history.append({"role": "user", "content": query})
                    self.history.append({"role": "assistant", "content": answer})
                    return AgentTurnResponse(
                        answer=answer,
                        tools_called=tools_called,
                        provider_used=f"anthropic:{self.settings.hw_anthropic_model}",
                    )

                messages.append({"role": "assistant", "content": content_blocks})
                tool_results_blocks = []
                for tu in tool_uses:
                    res = self.registry.invoke(tu["name"], **(tu.get("input") or {}))
                    tools_called.append(res)
                    safe_res = self._prepare_result_for_cloud(res, redact=True)
                    tool_results_blocks.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": tu["id"],
                            "content": safe_res.model_dump_json(),
                        }
                    )
                messages.append({"role": "user", "content": tool_results_blocks})

        return self._ask_deterministic(query)

    # Google Gemini fallback
    def _ask_gemini(self, query: str) -> AgentTurnResponse:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self.settings.gemini_api_key)
        tool_names = self._route_tools_deterministic(query)
        if not tool_names:
            tool_names = [
                "get_system_overview",
                "get_cpu_info",
                "get_memory_info",
                "get_storage_info",
                "get_gpu_info",
            ]

        tools_called = [self.registry.invoke(t) for t in tool_names]
        safe_payload = [self._prepare_result_for_cloud(r, redact=True).model_dump() for r in tools_called]

        prompt = (
            f"User question: {query}\n\n"
            f"Recent conversation: {json.dumps(self.history[-4:])}\n\n"
            f"Verified read-only hardware tool outputs:\n{json.dumps(safe_payload, indent=2)}"
        )
        response = client.models.generate_content(
            model=self.settings.hw_gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                temperature=0.0,
            ),
        )
        answer = (response.text or "").strip()
        self.history.append({"role": "user", "content": query})
        self.history.append({"role": "assistant", "content": answer})
        return AgentTurnResponse(
            answer=answer,
            tools_called=tools_called,
            provider_used=f"gemini:{self.settings.hw_gemini_model}",
        )
