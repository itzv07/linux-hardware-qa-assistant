"""Abstract protocol for read-only system inspection backends."""

from __future__ import annotations

from typing import Protocol

from hw_assistant.models import CommandOutput, FileReadOutput


class SystemExecutor(Protocol):
    """Interface implemented by both LinuxExecutor and FixtureExecutor."""

    mode_name: str

    def run_allowed(self, command_id: str, try_sudo: bool = False) -> CommandOutput:
        """Execute an allow-listed read-only command by ID."""
        ...

    def read_sysfs(self, path: str) -> FileReadOutput:
        """Read an allow-listed /proc or /sys file."""
        ...

    def list_sysfs_dir(self, path: str) -> list[str]:
        """List entries in an allow-listed /sys directory (returns [] if unavailable)."""
        ...
