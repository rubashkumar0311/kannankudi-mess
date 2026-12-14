"""
Ruby AI full voice-loop self-test (no real microphone needed)
============================================================
Runs: python -X utf8 "tools/selftest_voice_loop.py"

Mic input-ah simulate pannrom (scripted phrases), aana **real** code path
(`_get_input` -> `listen_detailed` -> `handle` -> `say`) odum. So crashes,
hangs, voice-mode switch, safety YES/NO, 'exit' handling ellame test aagum.
"""

from __future__ import annotations

import io
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import os  # noqa: E402

os.environ["RUBY_NO_SPEAK"] = "1"  # real audio vendaam - speak() calls record pannuvom

import ruby_assistant as ra  # noqa: E402

PASS = 0
FAIL = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  [PASS] {name}" + (f" ({detail})" if detail else ""))
    else:
        FAIL += 1
        print(f"  [FAIL] {name}" + (f" -> {detail}" if detail else ""))


# ---------------------------------------------------------------- test bench
spoken: list[str] = []
typed: list[str] = []
heard_script: list[tuple[str, str]] = []
listen_calls: list[str] = []


def fake_speak(text: str) -> None:
    spoken.append(str(text))


def fake_listen(timeout: int = 10, phrase_limit: int = 15, devices=None):
    listen_calls.append(f"{timeout}/{phrase_limit}")
    if heard_script:
        return heard_script.pop(0)
    return "", "script mudinjadhu"


def fake_input(prompt: str = "") -> str:
    if typed:
        return typed.pop(0)
    raise EOFError("no typed input left")


ra.speak = fake_speak
ra.listen_detailed = fake_listen
ra.input = fake_input  # `from builtins` illa - module global-a maathi vitom

buffer = io.StringIO()
started = time.time()

print("=== 1. VOICE MODE SWITCH ===")
assistant = ra.RubyAssistant()
with redirect_stdout(buffer):
    keep_going = assistant.handle("voice on")
check("'voice on' accepted", keep_going is True and assistant.voice_mode is True)
check("switch confirmation spoken", any("Voice mode ON" in s for s in spoken))

print("\n=== 2. MIC INPUT -> RESPONSE (voice mode) ===")
heard_script.append(("status", ""))
spoken.clear()
with redirect_stdout(buffer):
    answer = assistant._get_input("You > ")
check("mic text accepted", answer == "status", answer)
check("listen called", len(listen_calls) == 1)
heard_script.append(("help", ""))
with redirect_stdout(buffer):
    assistant.handle(answer)
    assistant.handle(assistant._get_input("You > "))
out = buffer.getvalue()
check("status output printed", "Ollama" in out or "Gemini" in out or "API" in out, out.strip().splitlines()[0][:60] if out.strip() else "empty")

print("\n=== 3. MIC FAIL -> TYPING FALLBACK ===")
heard_script.append(("", "peechu puriyala (level 0.010)"))
typed.append("help")
buffer2 = io.StringIO()
with redirect_stdout(buffer2):
    typed_answer = assistant._get_input("You > ")
    assistant.handle(typed_answer)
fallback_out = buffer2.getvalue()
check("typed fallback worked", typed_answer == "help")
check("mic reason shown", "(Mic:" in fallback_out, fallback_out.strip()[-60:])
check("voice mode ON-a irukku", assistant.voice_mode is True)

print("\n=== 4. SAFETY YES/NO (voice mode) ===")
assistant.pending = {"kind": "test", "path": "demo.txt"}
spoken.clear()
heard_script.append(("no", ""))
with redirect_stdout(buffer):
    assistant.handle(assistant._get_input("YES / NO > "))
check("'no' = cancel", assistant.pending is None)
check("cancel message spoken", any("cancel pannitten" in s for s in spoken), spoken[0][:50] if spoken else "none")

print("\n=== 5. VOICE OFF + EXIT ===")
with redirect_stdout(buffer):
    assistant.handle("voice off")
check("'voice off' accepted", assistant.voice_mode is False)
spoken.clear()
with redirect_stdout(buffer):
    keep = assistant.handle("exit")
check("'exit' stops loop", keep is False)
check("bye message spoken", any("Bye" in s for s in spoken), spoken[-1][:60] if spoken else "none")

elapsed = time.time() - started
print(f"\nLoop time: {elapsed:.1f}s (voice model load thavira)")
check("hang illa (60s-kku ulla)", elapsed < 60.0, f"{elapsed:.1f}s")
check("replies voice-a anuppiduchu", all(isinstance(s, str) and s for s in spoken) if spoken else False)
check("listen timeout sane", all(part.startswith("8/") for part in listen_calls), str(listen_calls))

print("\n" + "=" * 46)
print(f"RESULT: {PASS} pass / {FAIL} fail")
print("=" * 46)
sys.exit(0 if FAIL == 0 else 1)
