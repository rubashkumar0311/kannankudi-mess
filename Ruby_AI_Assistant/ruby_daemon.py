"""
Ruby AI 24/7 Daemon - NEVER stops working
=========================================
Ithu background-la odum. Neenga vena vena command podalam:

  1. `inbox/` folder-la oru `.txt` file create pannunga (command ulla ezhuthunga)
  2. Ruby AI automatic-a execute panni `outbox/` la result file podum
  3. Command file `inbox/done/` ku move aagum

Features:
  - Crash aana Watchdog (.bat) automatic-a restart pannum
  - `heartbeat.json` la last alive time update aagum
  - Logs `logs/` folder-la save aagum
  - Indha daemon AI ketkum pothu 4-tier fallback use pannum (Gemini -> Lite -> OpenRouter -> Ollama)
"""

from __future__ import annotations

import io
import json
import re
import sys
import time
import traceback
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

WORKSPACE = Path(__file__).resolve().parent
INBOX = WORKSPACE / "inbox"
OUTBOX = WORKSPACE / "outbox"
DONE = INBOX / "done"
LOGS = WORKSPACE / "logs"
HEARTBEAT = WORKSPACE / "heartbeat.json"

POLL_SECONDS = 3
SAFE_NAME = re.compile(r"[^a-zA-Z0-9_.-]+")

_LOCK_SOCKET = None

# Windows console cp1252-la crash aagakoodadhu - always UTF-8
for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass


def log(message: str) -> None:
    LOGS.mkdir(exist_ok=True)
    stamp = datetime.now()
    line = f"{stamp:%Y-%m-%d %H:%M:%S} | {message}"
    try:
        print(line, flush=True)
    except Exception:  # noqa: BLE001 - console encoding issue never kills daemon
        pass
    try:
        with open(LOGS / f"ruby_{stamp:%Y%m%d}.log", "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass



def heartbeat(status: str = "alive", extra: dict | None = None) -> None:
    payload = {
        "status": status,
        "time": datetime.now().isoformat(timespec="seconds"),
        "pid": __import__("os").getpid(),
        "queue": len(list(INBOX.glob("*.txt"))),
    }
    if extra:
        payload.update(extra)
    try:
        HEARTBEAT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    except OSError:
        pass


def ensure_folders() -> None:
    for folder in (INBOX, OUTBOX, DONE, LOGS):
        folder.mkdir(parents=True, exist_ok=True)


def process_file(assistant, path: Path) -> None:
    command = path.read_text(encoding="utf-8-sig", errors="replace").strip().lstrip("\ufeff")
    if not command:
        path.rename(DONE / path.name)
        return

    log(f"Command received: {command}")
    buffer = io.StringIO()
    try:
        with redirect_stdout(buffer):
            assistant.pending = None
            assistant.handle(command)
        output = buffer.getvalue()
    except Exception:  # noqa: BLE001 - daemon must never die
        output = "Ruby AI error:\n" + traceback.format_exc()
        log(f"Command failed: {path.name}")

    result_path = OUTBOX / f"{datetime.now():%Y%m%d_%H%M%S}_{SAFE_NAME.sub('_', path.stem)}.md"
    result_path.write_text(
        f"# Ruby AI Result\n\n**Command:** {command}\n"
        f"**Time:** {datetime.now():%d-%b-%Y %H:%M:%S}\n\n```\n{output.strip()}\n```\n",
        encoding="utf-8",
    )
    log(f"Result saved: {result_path.name}")
    path.rename(DONE / path.name)


def acquire_single_instance_lock() -> bool:
    """Rendu daemon onna odakoodadhu - localhost port lock vaikkiren."""
    import socket

    global _LOCK_SOCKET
    try:
        _LOCK_SOCKET = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        _LOCK_SOCKET.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
        _LOCK_SOCKET.bind(("127.0.0.1", 8765))
        _LOCK_SOCKET.listen(1)
        return True
    except OSError:
        return False


def main() -> int:
    ensure_folders()
    if not acquire_single_instance_lock():
        log("Ruby AI daemon already running (port 8765 busy). Ithu duplicate, so stop panren.")
        return 0
    from ruby_assistant import RubyAssistant  # import here so log() is ready

    log("=" * 50)
    log("Ruby AI 24/7 daemon START. Inbox watch panren...")
    heartbeat("starting")

    assistant = RubyAssistant()
    idle_ticks = 0

    while True:
        try:
            files = sorted(INBOX.glob("*.txt"))
            for path in files:
                process_file(assistant, path)
                idle_ticks = 0

            idle_ticks += 1
            heartbeat("alive" if files else "idle")
            time.sleep(POLL_SECONDS)
        except KeyboardInterrupt:
            log("Daemon stopped by user (Ctrl+C).")
            heartbeat("stopped")
            return 0
        except Exception:  # noqa: BLE001 - keep running no matter what
            log("Loop error (continue panren):\n" + traceback.format_exc())
            heartbeat("error")
            time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    raise SystemExit(main())
