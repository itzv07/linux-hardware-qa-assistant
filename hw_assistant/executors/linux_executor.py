"""Native Linux read-only system executor with strict allow-listing and timeouts."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess

from hw_assistant.models import CommandOutput, CommandStatus, FileReadOutput
from hw_assistant.safety.policy import (
    resolve_allowed_command,
    sanitized_env,
    validate_sysfs_path,
)


class LinuxExecutor:
    """Executes allow-listed read-only commands and /proc /sys reads on Linux."""

    mode_name = "linux"

    def __init__(
        self,
        timeout_seconds: float = 5.0,
        max_output_bytes: int = 262144,
        priv_socket: str = "",
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_output_bytes = max_output_bytes
        self.priv_socket = priv_socket

    def run_allowed(self, command_id: str, try_sudo: bool = False) -> CommandOutput:
        spec = resolve_allowed_command(command_id)
        binary = spec.argv[0]
        if shutil.which(binary) is None:
            return CommandOutput(
                command_id=command_id,
                argv=list(spec.argv),
                status=CommandStatus.MISSING_BINARY,
                stderr=f"Binary {binary!r} not found in PATH.",
            )

        result = self._exec_argv(list(spec.argv), command_id, used_sudo=False)
        # If permission denied, try privileged Unix socket helper first, then sudo -n
        if result.status == CommandStatus.PERMISSION_DENIED and try_sudo and spec.may_need_root:
            if self.priv_socket and hasattr(socket, "AF_UNIX") and os.path.exists(self.priv_socket):
                sock_res = self._exec_priv_socket(command_id, list(spec.argv))
                if sock_res.status == CommandStatus.OK:
                    return sock_res
            if os.geteuid() != 0 and shutil.which("sudo") is not None:
                sudo_argv = ["sudo", "-n", *spec.argv]
                sudo_result = self._exec_argv(sudo_argv, command_id, used_sudo=True)
                if sudo_result.status == CommandStatus.OK:
                    return sudo_result
        return result

    def _exec_priv_socket(self, command_id: str, argv: list[str]) -> CommandOutput:
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(self.timeout_seconds)
                sock.connect(self.priv_socket)
                sock.sendall((json.dumps({"command_id": command_id}) + "\n").encode("utf-8"))
                chunks: list[bytes] = []
                while True:
                    data = sock.recv(4096)
                    if not data:
                        break
                    chunks.append(data)
                payload = json.loads(b"".join(chunks).decode("utf-8", errors="replace"))
                if payload.get("ok"):
                    return CommandOutput(
                        command_id=command_id,
                        argv=argv,
                        status=CommandStatus.OK,
                        stdout=payload.get("stdout", ""),
                        stderr=payload.get("stderr", ""),
                        returncode=payload.get("returncode", 0),
                        used_sudo=True,
                    )
        except OSError:
            pass
        return CommandOutput(
            command_id=command_id,
            argv=argv,
            status=CommandStatus.PERMISSION_DENIED,
        )

    def _exec_argv(self, argv: list[str], command_id: str, used_sudo: bool) -> CommandOutput:
        try:
            proc = subprocess.run(
                argv,
                shell=False,
                capture_output=True,
                timeout=self.timeout_seconds,
                env=sanitized_env(),
                check=False,
            )
        except subprocess.TimeoutExpired:
            return CommandOutput(
                command_id=command_id,
                argv=argv,
                status=CommandStatus.TIMEOUT,
                stderr=f"Command timed out after {self.timeout_seconds}s.",
                used_sudo=used_sudo,
            )
        except OSError as exc:
            return CommandOutput(
                command_id=command_id,
                argv=argv,
                status=CommandStatus.ERROR,
                stderr=str(exc),
                used_sudo=used_sudo,
            )

        stdout = proc.stdout[: self.max_output_bytes].decode("utf-8", errors="replace")
        stderr = proc.stderr[:4096].decode("utf-8", errors="replace")

        if proc.returncode == 0:
            return CommandOutput(
                command_id=command_id,
                argv=argv,
                status=CommandStatus.OK,
                stdout=stdout,
                stderr=stderr,
                returncode=proc.returncode,
                used_sudo=used_sudo,
            )

        lower_err = stderr.lower()
        if (
            proc.returncode in (1, 126)
            and any(
                marker in lower_err
                for marker in ("permission denied", "operation not permitted", "must be root", "sudo:")
            )
        ):
            status = CommandStatus.PERMISSION_DENIED
        else:
            status = CommandStatus.ERROR

        return CommandOutput(
            command_id=command_id,
            argv=argv,
            status=status,
            stdout=stdout,
            stderr=stderr,
            returncode=proc.returncode,
            used_sudo=used_sudo,
        )

    def read_sysfs(self, path: str) -> FileReadOutput:
        normalized = validate_sysfs_path(path)
        real = os.path.realpath(normalized)
        # Re-validate after symlink resolution so symlinks cannot escape /proc or /sys
        if not (real.startswith("/proc/") or real.startswith("/sys/")):
            return FileReadOutput(
                path=normalized,
                status=CommandStatus.PERMISSION_DENIED,
                error=f"Symlink target {real!r} escapes /proc or /sys.",
            )
        try:
            with open(real, "rb") as f:
                raw = f.read(self.max_output_bytes)
            return FileReadOutput(
                path=normalized,
                status=CommandStatus.OK,
                content=raw.decode("utf-8", errors="replace").strip(),
            )
        except PermissionError as exc:
            return FileReadOutput(
                path=normalized,
                status=CommandStatus.PERMISSION_DENIED,
                error=str(exc),
            )
        except FileNotFoundError as exc:
            return FileReadOutput(
                path=normalized,
                status=CommandStatus.ERROR,
                error=str(exc),
            )
        except OSError as exc:
            return FileReadOutput(
                path=normalized,
                status=CommandStatus.ERROR,
                error=str(exc),
            )

    def list_sysfs_dir(self, path: str) -> list[str]:
        normalized = validate_sysfs_path(path.rstrip("/") + "/")
        try:
            return sorted(os.listdir(normalized))
        except OSError:
            return []
