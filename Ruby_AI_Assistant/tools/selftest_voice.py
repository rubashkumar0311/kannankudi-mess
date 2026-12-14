"""
Ruby AI voice self-test
=======================
Runs: python -X utf8 "tools/selftest_voice.py"

Check pannuvadhu:
  1. Text normalizer: markdown/emoji/URL clean, short-form, numbers, Tanglish -> Tamil
  2. Chunk split: word boundary-la mattum, max length-ku ulla
  3. Speech length: rushed 2-3 second problem varalaya
  4. Cloned voice: wav generate aagutha + noise floor / speech ratio
  5. Fallback loud-a solludha (silent-a robot voice-ku poagalaya)
  6. Daemon mode (RUBY_NO_SPEAK=1): voice model load panna koodadhu
"""

from __future__ import annotations

import io
import os
import sys
import wave
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402

import ruby_voice as rv  # noqa: E402
import tamil_text as tt  # noqa: E402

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


def wav_stats(path: Path) -> tuple[float, float, float]:
    with wave.open(str(path), "rb") as w:
        rate = w.getframerate()
        frames = w.getnframes()
        data = np.frombuffer(w.readframes(frames), dtype=np.int16).astype(np.float32) / 32768.0
    if data.size == 0:
        return 0.0, 0.0, 0.0
    win = int(rate * 0.02)
    usable = data[: len(data) // win * win].reshape(-1, win)
    rms = np.sqrt((usable ** 2).mean(axis=1))
    noise = float(np.percentile(rms, 10))
    speech = float((rms > 0.02).mean())
    return frames / rate, noise, speech


print("=== 1. TEXT NORMALIZER ===")
norm = tt.normalize_for_speech(
    "**Vanakkam** Rubash! Naan Ruby AI. Rs. 10,000 profit (P&L +1,289.66) - win rate 60%. "
    "File: C:\\Users\\Rubash\\data.csv  https://example.com [link](https://x.y) 😀"
)
check("markdown/bold remove", "**" not in norm and "[" not in norm, norm[:60])
check("url -> spoken", "https://" not in norm and "example.com" not in norm)
check("file path -> spoken", "data.csv" not in norm)
check("emoji remove", "😀" not in norm)
check("AI -> Tamil", "ஏஐ" in norm)
check("Rs -> ரூபாய்", "ரூபாய்" in norm)
check("10,000 -> பத்தாயிரம்", "பத்தாயிரம்" in norm)
check("no bare digits", not any(c.isdigit() for c in norm), norm[:80])
check("vanakkam -> வணக்கம்", "வணக்கம்" in norm)
check("profit -> ப்ராஃபிட்", "ப்ராஃபிட்" in norm)
check("decimal spoken", "புள்ளி" in norm)
check("no double space", "  " not in norm)

latin_only = tt.normalize_for_speech("Vanakkam bro, innaiku market nalla irukku")
check("Tanglish fully Tamil-script", not any("a" <= c.lower() <= "z" for c in latin_only), latin_only)

print("\n=== 2. CHUNK SPLIT ===")
long_text = tt.normalize_for_speech(
    "Rubash, indha vaaram trading romba nalla irukku bro. "
    "Strategy B la 11 trades, profit 1,189 rupees. Win rate 60 percent."
)
chunks = tt.tts_chunks(long_text, max_chars=65)
check("chunks irukku", len(chunks) >= 3, f"{len(chunks)} chunks")
check("max char respect", all(len(c) <= 65 for c in chunks), max(len(c) for c in chunks))
check("mid-word cut illa", all(c == c.strip() and c for c in chunks))
joined = " ".join(chunks)
check("words tholaikka illa", len(joined.split()) == len(long_text.split()), f"{len(joined.split())}/{len(long_text.split())}")

print("\n=== 3+4. CLONED VOICE OUTPUT ===")
if not rv.has_reference_voice():
    check("voice sample irukku", False, "voice_samples/my_voice.wav illa")
else:
    sentence = "Vanakkam Rubash. Naan Ruby AI. Innaiku trading nalla irukku bro."
    ok = rv.speak_custom(sentence)
    check("speak_custom success", ok)
    if ok:
        duration, noise, speech = wav_stats(rv.TEMP_WAV)
        per_word = duration / max(len(sentence.split()), 1)
        check("rushed illa (0.30s+ per word)", per_word >= 0.30, f"{per_word:.2f}s/word")
        check("duration sane (1.5-30s)", 1.5 <= duration <= 30.0, f"{duration:.1f}s")
        check("noise floor clean", noise < 0.01, f"{noise:.6f}")
        check("speech ratio high", speech >= 0.55, f"{speech:.0%}")
        check("wav file size", rv.TEMP_WAV.stat().st_size > 40_000, f"{rv.TEMP_WAV.stat().st_size} bytes")

print("\n=== 5. FALLBACK LOUD-A SOLLUDHA ===")
import ruby_assistant as ra  # noqa: E402

original = rv.speak_custom
try:
    rv.speak_custom = lambda text: False  # simulate failure
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        ra.speak("test line")
    out = buffer.getvalue()
    check("fallback reason printed", "Cloned voice fail" in out, out.strip()[:80])
finally:
    rv.speak_custom = original

print("\n=== 6. DAEMON MODE (RUBY_NO_SPEAK) ===")
os.environ["RUBY_NO_SPEAK"] = "1"
try:
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        ra.warm_up_voice()
        ra.speak("daemon should not speak")
    check("daemon voice skip", "Model" not in buffer.getvalue(), buffer.getvalue().strip()[:80])
finally:
    os.environ.pop("RUBY_NO_SPEAK", None)

print("\n=== 7. SPEED KNOB ===")
import torch  # noqa: E402

tone = torch.zeros(1, 1000)
slowed = rv._slow_down(tone, 1.15)
check("slow_down stretch", slowed.shape[-1] == 1150, f"{slowed.shape[-1]}")
check("speed 1.0 = no change", rv._slow_down(tone, 1.0).shape[-1] == 1000)

print("\n" + "=" * 46)
print(f"RESULT: {PASS} pass / {FAIL} fail")
print("=" * 46)
sys.exit(0 if FAIL == 0 else 1)
