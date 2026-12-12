"""Interactive Rich CLI for the Linux Hardware Q&A Assistant."""

from __future__ import annotations

import argparse
import sys

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from hw_assistant.agent import HardwareAssistantAgent
from hw_assistant.config import Settings
from hw_assistant.executors import AVAILABLE_PROFILES, FixtureExecutor, LinuxExecutor
from hw_assistant.tools import HardwareToolRegistry

console = Console()


def build_runtime(
    mode: str | None = None,
    profile: str | None = None,
    provider: str | None = None,
) -> tuple[HardwareAssistantAgent, Settings, FixtureExecutor | LinuxExecutor]:
    settings = Settings()
    if mode:
        settings.hw_execution_mode = mode  # type: ignore[assignment]
    if profile:
        settings.hw_fixture_profile = profile
    if provider:
        settings.hw_llm_provider = provider  # type: ignore[assignment]

    resolved_mode = settings.resolved_execution_mode()
    if resolved_mode == "linux":
        executor: FixtureExecutor | LinuxExecutor = LinuxExecutor(
            timeout_seconds=settings.hw_command_timeout_seconds,
            max_output_bytes=settings.hw_max_output_bytes,
            priv_socket=settings.hw_priv_socket,
        )
    else:
        executor = FixtureExecutor(profile_name=settings.hw_fixture_profile)

    registry = HardwareToolRegistry(executor)
    agent = HardwareAssistantAgent(registry=registry, settings=settings)
    return agent, settings, executor


def _print_banner(settings: Settings, executor: FixtureExecutor | LinuxExecutor) -> None:
    mode_label = f"linux (native)" if executor.mode_name == "linux" else f"fixture ({executor.profile.name})"
    privacy_label = (
        "100% local (no data leaves machine)"
        if settings.hw_llm_provider in ("deterministic", "ollama")
        else f"cloud ({settings.hw_llm_provider}, redaction={'ON' if settings.hw_privacy_redact_identifiers else 'OFF'})"
    )
    console.print(
        Panel.fit(
            f"[bold cyan]Linux Hardware Q&A Assistant[/bold cyan]\n"
            f"Backend: [green]{mode_label}[/green] | "
            f"Provider: [yellow]{settings.hw_llm_provider}[/yellow] | "
            f"Privacy: [magenta]{privacy_label}[/magenta]\n"
            f"[dim]Commands: /help, /tools, /profile <name>, /clear, /exit[/dim]",
            border_style="cyan",
        )
    )


def _print_tools(registry: HardwareToolRegistry) -> None:
    table = Table(title="Allow-Listed Read-Only Hardware Tools")
    table.add_column("Tool", style="cyan")
    table.add_column("Description", style="white")
    for spec in registry.list_tools():
        table.add_row(spec.name, spec.description)
    console.print(table)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hw-ask", description="Local Linux Hardware Q&A Assistant")
    parser.add_argument("--mode", choices=["auto", "linux", "fixture"], default=None)
    parser.add_argument("--profile", choices=list(AVAILABLE_PROFILES), default=None)
    parser.add_argument(
        "--provider",
        choices=["deterministic", "ollama", "local_openai", "gemini", "openai", "anthropic"],
        default=None,
    )
    parser.add_argument("-q", "--query", help="Run a single question non-interactively and exit")
    parser.add_argument("--web", action="store_true", help="Launch the local web UI")
    parser.add_argument("--port", type=int, default=8080, help="Port for --web (default: 8080)")
    args = parser.parse_args(argv)

    if args.web:
        import uvicorn

        uvicorn.run("hw_assistant.web:app", host="127.0.0.1", port=args.port, reload=False)
        return 0

    agent, settings, executor = build_runtime(
        mode=args.mode, profile=args.profile, provider=args.provider
    )

    if args.query:
        resp = agent.ask(args.query)
        console.print(resp.answer)
        return 0

    _print_banner(settings, executor)

    while True:
        try:
            user_input = console.input("\n[bold green]you>[/bold green] ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\n[dim]Bye.[/dim]")
            return 0

        if not user_input:
            continue

        if user_input.startswith("/"):
            cmd_parts = user_input.split(maxsplit=1)
            cmd = cmd_parts[0].lower()
            arg = cmd_parts[1].strip() if len(cmd_parts) > 1 else ""

            if cmd in ("/exit", "/quit"):
                console.print("[dim]Bye.[/dim]")
                return 0
            if cmd == "/clear":
                agent.clear_history()
                console.print("[dim]Conversation context cleared.[/dim]")
                continue
            if cmd == "/tools":
                _print_tools(agent.registry)
                continue
            if cmd == "/profile":
                if isinstance(executor, FixtureExecutor):
                    if arg in AVAILABLE_PROFILES:
                        executor.set_profile(arg)
                        agent.clear_history()
                        console.print(f"[green]Switched fixture profile to {arg}[/green]")
                    else:
                        console.print(f"[yellow]Available profiles: {', '.join(AVAILABLE_PROFILES)}[/yellow]")
                else:
                    console.print("[yellow]/profile is only available in fixture mode.[/yellow]")
                continue
            if cmd == "/help":
                console.print(
                    "Try asking:\n"
                    "  • Can I add more RAM, and how much?\n"
                    "  • Is my SSD NVMe?\n"
                    "  • and what about the GPU?\n"
                    "  • What CPU and how many cores do I have?\n"
                    "  • Give me full system specs"
                )
                continue
            console.print(f"[red]Unknown command {cmd}. Type /help.[/red]")
            continue

        resp = agent.ask(user_input)
        for tr in resp.tools_called:
            src = ", ".join(tr.sources_used) if tr.sources_used else "none"
            console.print(f"[dim][tool] {tr.tool_name} ({tr.confidence.value}) ← {src}[/dim]")
        console.print(Panel(resp.answer, title=f"assistant ({resp.provider_used})", border_style="blue"))

    return 0


if __name__ == "__main__":
    sys.exit(main())
