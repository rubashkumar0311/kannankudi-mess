"""
Ruby AI - Unga Voice-ah Record Panna Script
==========================================
Run:  Ruby_AI_Record_Voice.bat   (illa)   python record_my_voice.py

Ithu unga kural-ah ~20 second record pannum. Adhu mudinja Ruby AI
unga voice-la dha pesum (offline, free, 100% local).
"""

from __future__ import annotations

import sys
import wave
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parent
SAMPLES = WORKSPACE / "voice_samples"
TARGET = SAMPLES / "my_voice.wav"

SAMPLE_RATE = 24_000
CHANNELS = 1
CHUNK = 1024
RECORD_SECONDS = 20

SCRIPT_LINES = [
    "Vanakkam, naan Rubash. Ruby AI en kural-la pesa poraen.",
    "Enoda personal work, financial work, ellame ithu handle pannum.",
    "Naan Windows 11 use panren, Chennai la irukken.",
    "Indha voice sample unga assistant-ku dhaan use aagum, vera enga-um pogadhu.",
    "Nandri, indha 20 second recording pathum.",
]


def print_script() -> None:
    print("\nIdhu dhaan neenga padikka vendiya lines (20 second):")
    print("-" * 58)
    for i, line in enumerate(SCRIPT_LINES, 1):
        print(f"{i}. {line}")
    print("-" * 58)


def record(seconds: int = RECORD_SECONDS) -> Path:
    import pyaudio

    SAMPLES.mkdir(parents=True, exist_ok=True)
    audio = pyaudio.PyAudio()

    device_index = None
    try:
        device_index = audio.get_default_input_device_info()["index"]
        print(f"Mic: {audio.get_device_info_by_index(device_index)['name']}")
    except Exception:
        print("Default mic kandupidikkala, system default use panren.")

    stream = audio.open(
        format=pyaudio.paInt16,
        channels=CHANNELS,
        rate=SAMPLE_RATE,
        input=True,
        input_device_index=device_index,
        frames_per_buffer=CHUNK,
    )

    print(f"\n{seconds} second pesunga... (silent-a irundhalum parava illa, noise clean pannuven)")
    print("Recording...")

    frames = []
    for _ in range(int(SAMPLE_RATE / CHUNK * seconds)):
        frames.append(stream.read(CHUNK, exception_on_overflow=False))

    stream.stop_stream()
    stream.close()
    audio.terminate()

    with wave.open(str(TARGET), "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(b"".join(frames))

    return TARGET


def main() -> int:
    print("=" * 60)
    print("  RUBY AI - UNGA VOICE RECORDING (one time mattum)")
    print("=" * 60)

    if TARGET.exists():
        print(f"\nMunnaadi record pannadhu irukku: {TARGET}")
        answer = input("Pudhusa record pannalama? (yes/no) > ").strip().lower()
        if not answer.startswith("y"):
            print("Sari, pazhaya voice sample-ah use panren.")
            return 0

    print_script()
    input("\nReady-a irundha Enter adinga (then immediately pesunga)...")

    path = record()
    size_kb = path.stat().st_size / 1024
    print(f"\nSave pannitten: {path}  ({size_kb:.0f} KB)")

    print("\nNoise clean panren (background sound kalatturen)...")
    try:
        from voice_clean import clean_voice_sample

        clean_voice_sample(path)
        print("Audio quality: cleaned")
    except Exception as exc:  # noqa: BLE001
        print(f"Cleanup skip ({exc}) - raw sample use aagum")

    # Embedding cache (old voice) remove - next run-la pudhu sample-la build aagum
    old_embedding = SAMPLES / "my_voice.safetensors"
    if old_embedding.exists():
        restarted = False
        try:
            old_embedding.unlink()
            print("Old voice cache removed.")
        except OSError:
            print("Ruby AI daemon lock-a irukku. Auto-stop panren...")
            try:
                from ruby_voice import _start_daemon, _stop_daemon

                restarted = _stop_daemon()
                old_embedding.unlink()
                print("Old voice cache removed.")
            except Exception as exc:  # noqa: BLE001
                print(f"Warning: old cache delete aagala ({exc}).")
                print("         Ruby AI-ah close panni, appuram 'Ruby_AI_Rebuild_Voice.bat' run pannunga.")
        if restarted:
            try:
                from ruby_voice import _start_daemon

                if _start_daemon():
                    print("Ruby AI daemon thirumba start pannitten.")
            except Exception:  # noqa: BLE001
                pass

    print("\nIppo 'Ruby_AI_Start.bat' run pannunga - Ruby AI unga voice-la pesum!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
