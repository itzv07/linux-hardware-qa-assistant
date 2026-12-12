# hw-ask

Local hardware Q&A assistant for Linux machines. Answers questions about CPU, RAM slots and upgrade headroom, NVMe/SATA storage, GPUs, battery, and thermals using read-only system utilities (`lscpu`, `lsblk`, `free`, `lspci`, `dmidecode`, `/proc`, `/sys`).

## Architecture

- **Command Allow-List (`hw_assistant/safety/policy.py`)**: All subprocesses use fixed `argv` tuples with `shell=False`, a minimal `LC_ALL=C` environment, a 5s timeout, and a 256 KB output cap. `/proc` and `/sys` reads are normalized and checked with `os.path.realpath`.
- **Execution Backends (`hw_assistant/executors/`)**:
  - `LinuxExecutor`: Runs natively on Linux, probing binaries with `shutil.which`. Supports optional privileged Unix socket (`priv_helper.py`) or non-interactive `sudo -n` for `dmidecode`, and falls back to `/proc/meminfo` when unprivileged.
  - `FixtureExecutor`: Replays captured Linux hardware profiles (`thinkpad_16gb_1of2`, `desktop_nvme_rtx`, `minimal_no_root`) for local development and CI on non-Linux hosts.
- **Parsers (`hw_assistant/parsers/`)**: Converts JSON/text command outputs and sysfs nodes into Pydantic models (`hw_assistant/models.py`), tracking confidence and missing permissions.
- **LLM & Privacy (`hw_assistant/agent/`)**: Supports local models (`ollama`, `local_openai` for vLLM/llama.cpp), offline rule routing (`deterministic`), and cloud providers (`gemini`, `openai`, `anthropic`) with identifier redaction (`privacy.py`) and numeric grounding checks (`grounding.py`).
- **Interfaces**: Rich terminal CLI (`hw-ask`) and a local FastAPI web UI (`hw-ask --web`).

## Setup

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

Copy `.env.example` to `.env` and configure your provider:

```bash
cp .env.example .env
```

## Usage

```bash
# Terminal chat
hw-ask --mode linux

# Local web UI (http://127.0.0.1:8080)
hw-ask --web

# Single-shot query (fixture mode on Windows/macOS)
hw-ask --mode fixture --profile thinkpad_16gb_1of2 -q "Can I add more RAM, and how much?"
```

## Root Permissions (Optional)

`dmidecode -t memory` needs root privileges to inspect DIMM slot count and maximum board capacity. Without root, `hw-ask` falls back to `free -b` / `/proc/meminfo` and reports that slot details are unavailable.

To grant read-only access to `dmidecode` without running `hw-ask` as root, install the scoped sudoers rule in `deploy/sudoers.d/hw-assistant` or run `python -m hw_assistant.executors.priv_helper`.

## Tests

```bash
pytest -v
```
