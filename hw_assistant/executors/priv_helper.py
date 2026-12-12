"""Optional privileged Unix-socket helper for root-only read-only commands (e.g. dmidecode).

Run as root (or via systemd socket activation):
    python -m hw_assistant.executors.priv_helper --socket /run/hw-assistant/priv.sock

The unprivileged hw-ask agent never runs as root; it requests only allow-listed
command IDs over the Unix socket.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess

from hw_assistant.safety.policy import resolve_allowed_command, sanitized_env

ALLOWED_PRIV_IDS = frozenset({"dmidecode_memory"})


def serve(socket_path: str) -> None:
    if not hasattr(socket, "AF_UNIX"):
        raise RuntimeError("Unix domain sockets are only supported on POSIX/Linux.")
    os.makedirs(os.path.dirname(socket_path), exist_ok=True)
    if os.path.exists(socket_path):
        os.unlink(socket_path)

    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as srv:
        srv.bind(socket_path)
        os.chmod(socket_path, 0o660)
        srv.listen(8)
        while True:
            conn, _ = srv.accept()
            with conn:
                raw = conn.recv(1024).decode("utf-8", errors="replace").strip()
                try:
                    req = json.loads(raw)
                    cmd_id = req.get("command_id", "")
                    if cmd_id not in ALLOWED_PRIV_IDS:
                        resp = {"ok": False, "error": f"Disallowed command_id: {cmd_id!r}"}
                    else:
                        spec = resolve_allowed_command(cmd_id)
                        proc = subprocess.run(
                            list(spec.argv),
                            shell=False,
                            capture_output=True,
                            timeout=5.0,
                            env=sanitized_env(),
                            check=False,
                        )
                        resp = {
                            "ok": proc.returncode == 0,
                            "stdout": proc.stdout[:262144].decode("utf-8", errors="replace"),
                            "stderr": proc.stderr[:4096].decode("utf-8", errors="replace"),
                            "returncode": proc.returncode,
                        }
                except Exception as exc:
                    resp = {"ok": False, "error": str(exc)}
                conn.sendall((json.dumps(resp) + "\n").encode("utf-8"))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Privileged read-only socket helper for hw-assistant")
    p.add_argument("--socket", default="/run/hw-assistant/priv.sock")
    args = p.parse_args()
    serve(args.socket)
