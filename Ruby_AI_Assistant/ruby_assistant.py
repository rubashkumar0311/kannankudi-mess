"""
Ruby AI Assistant - Hands-free Voice + Text Console
==================================================
Run panna:  Ruby_AI_Start.bat  (illa)  python ruby_assistant.py

Neenga type pannalam, illa 'voice' command kuduthu pesalam.
Dangerous action (organize/delete/transaction) appo Ruby AI YES/NO ketkum.
"""

from __future__ import annotations

import os
import json
import subprocess
import sys
import time
import webbrowser
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# Windows console-la unicode crash aagakoodadhu
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

from dotenv import load_dotenv  # noqa: E402

import logging  # noqa: E402

# Pocket TTS library verbose logs (tokenizer/weights/timer) console-ah kolaru aakkum.
for _name in ("pocket_tts", "pocket_tts.models.tts_model", "pocket_tts.models.text_chunking"):
    logging.getLogger(_name).setLevel(logging.ERROR)

from ruby_ai_engine import RubyAIEngine, SYSTEM_PROMPT  # noqa: E402
import timing  # noqa: E402
from ruby_skills import (  # noqa: E402
    finance_summary,
    format_finance_report,
    format_organize_report,
    organize_folder,
)

WORKSPACE = Path(__file__).resolve().parent
load_dotenv(WORKSPACE / ".env")

BOT_NAME = "Ruby"
SCREENSHOT_DIR = WORKSPACE / "screenshots"

# Voice mode-la AI reply 1-2 short sentence mattum (TTS CPU-la fast-a mudiyum).
VOICE_SYSTEM_PROMPT = SYSTEM_PROMPT + """
4. VOICE MODE (ippo reply voice-la kettadhu): MAXIMUM 2 short sentences, total 25 words-ku ulla.
   Bullet list, markdown, heading, code ellam VENDAAM. Normal-a pesuvadhu pola ezhuthunga.
5. Neril-a answer sollunga. "Naan unga question-ah purinjitten..." madhiri intro VENDAAM.
"""

# ---------------------------------------------------------------- voice I/O
_tts_engine = None
VOICE_MODE = os.getenv("RUBY_VOICE", "cloned").strip().lower()  # cloned | windows

# Mic select panna: .env la RUBY_MIC_INDEX=1 (illa 'mic test' command paakunga)
try:
    _raw_mic = os.getenv("RUBY_MIC_INDEX", "").strip()
    MIC_INDEX = int(_raw_mic) if _raw_mic else None
except ValueError:
    MIC_INDEX = None


def _custom_voice_ready() -> bool:
    if VOICE_MODE != "cloned":
        return False
    try:
        from ruby_voice import has_reference_voice

        return has_reference_voice()
    except Exception:  # noqa: BLE001
        return False


def speak(text: str) -> None:
    """Text-ah voice-a pesu. Unga voice sample irundha adhula, illa na Windows voice."""
    clean = " ".join(str(text).split())
    if not clean:
        return
    if os.getenv("RUBY_NO_SPEAK") == "1":
        return  # 24/7 daemon ku voice vendaam (memory save)

    if _custom_voice_ready():
        try:
            from ruby_voice import speak_custom

            if speak_custom(clean if len(clean) < 400 else clean[:400]):
                return
            print("[VOICE] Cloned voice fail -> Windows robot voice use panren", flush=True)
            _debug_log("speak_custom returned False")
        except Exception as exc:  # noqa: BLE001
            print(f"[VOICE] Cloned voice error: {type(exc).__name__}: {exc}", flush=True)
            _debug_log(f"speak_custom exception: {type(exc).__name__}: {exc}")
    else:
        print("[VOICE] Cloned voice ready illa -> Windows robot voice", flush=True)

    global _tts_engine
    try:
        import pyttsx3

        if _tts_engine is None:
            _tts_engine = pyttsx3.init()
            _tts_engine.setProperty("rate", 175)
        _tts_engine.say(clean)
        _tts_engine.runAndWait()
    except Exception:
        pass  # voice illa na silent-a vidu, text mathum kaattu


def warm_up_voice() -> None:
    """Voice model-ah load pannu (first reply delay aagakoodadhu)."""
    if os.getenv("RUBY_NO_SPEAK") == "1":
        return  # background daemon model load panna vendaam (RAM save)
    if not _custom_voice_ready():
        print("(Cloned voice ready illa - Windows voice use aagum)", flush=True)
        return

    # Pocket TTS-oda verbose [INFO] logs console-ah kolaru aakkum - quiet pannu.
    try:
        import logging

        for _name in ("pocket_tts", "pocket_tts.models.tts_model", "pocket_tts.models.text_chunking"):
            logging.getLogger(_name).setLevel(logging.ERROR)
    except Exception:  # noqa: BLE001
        pass

    print("(Voice model load aagudhu... first time 10-60 second. Konjam wait pannunga)", flush=True)
    try:
        from ruby_voice import _load_model

        _load_model()
        print("(Voice READY)", flush=True)
        _beep()
    except Exception as exc:  # noqa: BLE001
        print(f"(Voice load fail: {type(exc).__name__}) - Windows voice use aagum", flush=True)



def listen_once(timeout: int = 6, phrase_limit: int = 12) -> str:
    """Mic-la pesuvadhu kelunga (free Google speech-to-text)."""
    return listen_detailed(timeout=timeout, phrase_limit=phrase_limit)[0]


def _debug_log(line: str) -> None:
    """Mic/voice problem-ah file-la podu (console-la theriyala-na ivvalavu paakalam)."""
    try:
        path = WORKSPACE / "logs" / "ruby_voice_debug.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {line}\n")
    except Exception:  # noqa: BLE001
        pass


def _beep() -> None:
    """Listen start-ku munnadi chinna beep - eppo pesanum nu ungalukku theriyum."""
    try:
        import winsound  # noqa: PLC0415

        winsound.Beep(880, 90)
    except Exception:  # noqa: BLE001
        pass


_MIC_CACHE: dict = {"candidates": None}


def _probe_level(sr, device, seconds: float = 0.4) -> float:
    """Oru mic-la konjam neram kelvi pattu level-ah thirumba kodu (-1 = fail)."""
    try:
        import numpy as np  # noqa: PLC0415

        kwargs = {} if device is None else {"device_index": device}
        with sr.Microphone(**kwargs) as source:
            frames = max(int(source.SAMPLE_RATE / source.CHUNK * seconds), 1)
            raw = source.stream.read(source.CHUNK * frames)
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        return float(np.sqrt((samples ** 2).mean())) if samples.size else 0.0
    except Exception:  # noqa: BLE001
        return -1.0


def _candidate_mic_devices(sr) -> list:
    """Try panna vendiya mic devices - kelvi padum level adhigam-a irukkiradhu mudhalla."""
    if MIC_INDEX is not None:
        return [MIC_INDEX]
    if _MIC_CACHE["candidates"]:
        return _MIC_CACHE["candidates"]

    devices: list = [None]  # None = Windows default
    try:
        names = sr.Microphone.list_microphone_names()
    except Exception:  # noqa: BLE001
        _MIC_CACHE["candidates"] = devices
        return devices

    probe: list[tuple[float, int]] = []
    for i, name in enumerate(names):
        low = name.lower()
        if "microphone" not in low or "sound mapper" in low or "primary" in low:
            continue
        if i in devices:
            continue
        level = _probe_level(sr, i)
        if level > 0:
            probe.append((level, i))

    # Level 0.02 mela irukkiradhu mattum (mute/dead device-a thavirkka) - top 1 mattum
    loud = [i for level, i in sorted(probe, reverse=True) if level >= 0.02][:1]
    devices.extend(loud)
    _MIC_CACHE["candidates"] = devices
    _debug_log(
        "mic candidates: "
        + ", ".join("default" if d is None else f"{d}" for d in devices)
        + (f" (probe: {[(i, round(l, 3)) for l, i in sorted(probe, reverse=True)[:4]]})" if probe else "")
    )
    return devices


def mic_device_list() -> str:
    """Ellaa mic device-um list pannu (RUBY_MIC_INDEX select panna)."""
    try:
        import speech_recognition as sr  # noqa: PLC0415

        names = sr.Microphone.list_microphone_names()
    except Exception as exc:  # noqa: BLE001
        return f"Mic list edukka mudiyala: {type(exc).__name__}: {exc}"
    if not names:
        return "Mic device eh illa. Windows Settings > Sound > Input check pannunga."

    lines = ["Mic devices (RUBY_MIC_INDEX=.env la podunga):"]
    for index, name in enumerate(names):
        lines.append(f"  {index}: {name}")
    active = "default (Windows)" if MIC_INDEX is None else f"mic {MIC_INDEX}"
    lines.append(f"Ippo use aaguvadhu: {active}")
    return "\n".join(lines)


def mic_probe() -> str:
    """Ovvoru mic-layum 1.2 second level measure pannu - edhu best nu kandupidikka."""
    try:
        import numpy as np  # noqa: PLC0415
        import speech_recognition as sr  # noqa: PLC0415
    except ImportError as exc:  # noqa: BLE001
        return f"Module illa: {exc}"

    names = sr.Microphone.list_microphone_names()
    candidates: list[int] = []
    for index, name in enumerate(names):
        low = name.lower()
        if "microphone" in low or "headset" in low or ("audio" in low and "output" not in low):
            candidates.append(index)
    candidates = candidates[:8]

    if not candidates:
        return "Probe panna mic device kidaikkala."

    print("\n=== MIC PROBE (1.2s per device) ===")
    print("Beep kettadhu, ovvoru device-ku pesunga (illa silent-a irundhalum level kaattum)...")
    results: list[tuple[int, float, str]] = []
    for index in candidates:
        try:
            with sr.Microphone(device_index=index) as source:
                frames = int(source.SAMPLE_RATE / source.CHUNK * 1.2)
                raw = source.stream.read(source.CHUNK * frames)
            samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            level = float(np.sqrt((samples ** 2).mean())) if samples.size else 0.0
        except Exception as exc:  # noqa: BLE001
            level = -1.0
            print(f"  {index}: fail ({type(exc).__name__})")
        results.append((index, level, names[index]))
        if level >= 0:
            print(f"  {index}: level {level:.3f}  {names[index][:60]}")

    usable = [r for r in results if r[1] > 0]
    if not usable:
        return "Edhuvum work aagala. Windows Settings > Sound > Input check pannunga."
    best = max(usable, key=lambda r: r[1])
    return (
        f"\nBest mic: index {best[0]} (level {best[1]:.3f}) -> {best[2]}\n"
        f"Ithu use panna: .env la RUBY_MIC_INDEX={best[0]} podunga.\n"
        f"(0.05+ = nalla level. Ellame 0.02-ku keezha irundha mic mute-a irukkum.)"
    )


def _capture(sr, device, timeout: int, phrase_limit: int) -> tuple[str, str, float]:
    """Oru mic-la try pannu. Return (text, reason, audio_level)."""
    level = 0.0
    recognizer = sr.Recognizer()
    recognizer.energy_threshold = 250
    recognizer.dynamic_energy_threshold = True
    recognizer.pause_threshold = 0.8
    recognizer.non_speaking_duration = 0.5

    label = "default mic" if device is None else f"mic {device}"
    try:
        kwargs = {} if device is None else {"device_index": device}
        with sr.Microphone(**kwargs) as source:
            recognizer.adjust_for_ambient_noise(source, duration=0.7)
            ambient = recognizer.energy_threshold
            time.sleep(0.35)  # greeting mudinja udane beep - appo pesunga
            _beep()
            print(
                f"  (beep keluchcha? Ippo {timeout} second-la pesunga - {label})",
                flush=True,
            )
            try:
                audio = recognizer.listen(
                    source, timeout=timeout, phrase_time_limit=phrase_limit
                )
            except sr.WaitTimeoutError:
                return "", f"neenga pesave illa ({timeout}s wait pannen)", level
            print("  (kettuchu, text-a maathuren...)", flush=True)
    except Exception as exc:  # noqa: BLE001
        return "", f"mic open aagala ({type(exc).__name__}: {exc})", level

    _debug_log(f"{label} ambient energy {ambient:.0f}")

    try:
        import numpy as np  # noqa: PLC0415

        raw = audio.get_raw_data(convert_rate=16000, convert_width=2)
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        if samples.size:
            level = float(np.sqrt((samples ** 2).mean()))
    except Exception:  # noqa: BLE001
        level = 0.0

    if level < 0.004:
        return "", "mic level romba kammi (mic mute-a irukkumo?)", level

    # Tanglish/Tamil-English accent-ku en-IN best. Puriyala-na Tamil (ta-IN) try.
    for lang in ("en-IN", "ta-IN"):
        try:
            text = recognizer.recognize_google(audio, language=lang).strip()
            if text:
                return text, "", level
        except sr.UnknownValueError:
            continue
        except sr.RequestError as exc:
            return "", f"internet/Google STT reach aagala ({exc})", level
        except Exception as exc:  # noqa: BLE001
            return "", f"STT error ({type(exc).__name__}: {exc})", level

    return "", "peechu puriyala (konjam loud-a, clear-a pesunga)", level


def listen_detailed(
    timeout: int = 10, phrase_limit: int = 15, devices: list | None = None
) -> tuple[str, str]:
    """Mic-la pesuvadhu kelunga. Return (text, reason).

    Default mic fail aana physical mic-um automatic-a try aagum.
    `devices` kudutha adhu mattum try aagum (retry-ku useful).
    """
    try:
        import speech_recognition as sr  # noqa: PLC0415
    except ImportError:
        return "", "SpeechRecognition module install aagala"

    reasons = []
    for device in devices if devices is not None else _candidate_mic_devices(sr):
        text, reason, level = _capture(sr, device, timeout, phrase_limit)
        label = "default" if device is None else f"mic {device}"
        if text:
            return text, ""
        line = f"{label}: {reason} (level {level:.3f})"
        reasons.append(line)
        _debug_log("listen fail -> " + line)
    return "", " | ".join(reasons)


def listen_with_retry(attempts: int = 2) -> tuple[str, str]:
    """Mic kelunga. Mudhal attempt-la ellaa candidate-um, appuram best mic mattum.

    Worst case kammi-a irukka (neram waste aagaama): oru attempt ~9 second.
    """
    try:
        import speech_recognition as sr  # noqa: PLC0415
    except ImportError:
        return "", "SpeechRecognition module install aagala"

    candidates = _candidate_mic_devices(sr)
    plan = [candidates] + [candidates[-1:]] * max(0, attempts - 1)

    reason = ""
    for index, group in enumerate(plan):
        text, why = listen_detailed(timeout=8, devices=group)
        if text:
            return text, ""
        reason = why
        if index < len(plan) - 1:
            print("  (kekkala - innum oru chance, ippo pesunga)", flush=True)
    _debug_log(f"listen failed: {reason}")
    return "", reason


# ------------------------------------------------------------------ helpers
def screenshot() -> str:
    """Full screen screenshot eduthu save pannu."""
    import pyautogui

    SCREENSHOT_DIR.mkdir(exist_ok=True)
    path = SCREENSHOT_DIR / f"screen_{datetime.now():%Y%m%d_%H%M%S}.png"
    pyautogui.screenshot(str(path))
    return str(path)


def open_app(name: str) -> str:
    """Common apps-ah open pannu (browser, notepad, calculator, explorer)."""
    key = name.lower().strip()
    try:
        if key in ("browser", "chrome", "google"):
            webbrowser.open("https://www.google.com")
            return "Chrome browser open pannitten."
        if key in ("notepad", "note"):
            subprocess.Popen(["notepad.exe"])
            return "Notepad open pannitten."
        if key in ("calculator", "calc"):
            subprocess.Popen(["calc.exe"])
            return "Calculator open pannitten."
        if key in ("explorer", "files", "folder"):
            subprocess.Popen(["explorer.exe", str(Path.home())])
            return "File Explorer open pannitten."
        if key in ("downloads",):
            subprocess.Popen(["explorer.exe", str(Path.home() / "Downloads")])
            return "Downloads folder open pannitten."
    except Exception as exc:  # noqa: BLE001
        return f"Open panna mudiyala: {exc}"
    return ""


def find_csv_files(limit: int = 10) -> list[Path]:
    """Workspace + Downloads-la irukkura csv/xlsx files-ah kandupidi."""
    found: list[Path] = []
    for folder in (WORKSPACE / "samples", Path.home() / "Downloads", WORKSPACE):
        if not folder.exists():
            continue
        for path in sorted(folder.glob("*")):
            if path.suffix.lower() in (".csv", ".xlsx", ".xls", ".tsv") and path.is_file():
                found.append(path)
                if len(found) >= limit:
                    return found
    return found


def keys_status() -> str:
    gemini = "OK" if os.getenv("GEMINI_API_KEY", "").strip() else "MISSING"
    openrouter = "OK" if os.getenv("OPENROUTER_API_KEY", "").strip() else "MISSING"
    provider_detail = ""
    try:
        engine = RubyAIEngine()
        ollama = "RUNNING" if engine.is_ollama_running() else "NOT RUNNING"
        provider_detail = "\n\n" + engine.status()
    except Exception:
        ollama = "UNKNOWN"
    return (
        f"GEMINI_API_KEY     : {gemini}\n"
        f"OPENROUTER_API_KEY : {openrouter}\n"
        f"Ollama local server: {ollama}\n"
        f"Config file        : {WORKSPACE / '.env'}"
        f"{provider_detail}"
    )


HELP_TEXT = """
Ruby AI - Commands (type pannunga, illa 'voice' sonna pesalam):
  help                     - indha list kaattum
  status                   - API keys + Ollama status
  organize [folder]        - files-ah category-wise sort plan kaattum (real move-ku YES kekkum)
  finance [file]           - CSV/Excel expense or trading summary
  screenshot               - full screen screenshot edukum
  open browser/notepad/calculator/downloads - app open pannum
  mic test                 - mic + speaker check (enna problem nu sollum)
  mic devices              - ellaa mic device-um list
  mic auto                 - ovvoru mic-layum level check panni best-ah sollum
  voice on / voice off     - mic mode on/off
  exit                     - Ruby AI-ah close pannum
  (veru edhuvum type panna) - Ruby AI AI-brain use panni bathil sollum
"""


# ------------------------------------------------------------------- brain
class RubyAssistant:
    def __init__(self) -> None:
        self.engine = RubyAIEngine()
        self.voice_mode = False
        self.pending: dict | None = None
        self.last_finance_file: Path | None = None
        warm_up_voice()


    # ---------------------------------------------------------- confirmation
    def _confirm(self, question: str) -> bool:
        """Rubash kitta YES/NO kelunga (voice illa typing)."""
        print(f"\n{question}")
        speak(question)
        answer = self._get_input("YES / NO > ").lower().strip()
        return answer.startswith("y") or answer in ("yes", "aama", "aamaa", "ok", "sari")

    # ------------------------------------------------------------- input
    def _get_input(self, prompt: str = "You > ") -> str:
        if self.voice_mode:
            print("(Kelkiren... beep sound-ku appuram pesunga)", flush=True)
            heard, why = listen_with_retry()
            if heard:
                print(f"{prompt}{heard}")
                return heard
            print(f"(Mic: {why})")
            print("(Type pannalum workout - voice mode ON-a irukkum. 'mic test' panna full check aagum)")
            return input(prompt).strip()
        return input(prompt).strip()

    # ------------------------------------------------------------- output
    def say(self, text: str, speak_it: bool = True) -> None:
        print(f"\n{BOT_NAME} > {text}")
        if speak_it:
            short = text if len(text) < 500 else text[:500] + "..."
            speak(short)

    # ------------------------------------------------------------- handlers
    def handle(self, raw: str) -> bool:
        """Oru command-ah handle pannu. Return False = exit."""
        text = raw.strip()
        if not text:
            return True
        low = text.lower()

        # pending YES/NO
        if self.pending is not None:
            if low.startswith(("y", "aama", "ok", "sari")):
                action = self.pending
                self.pending = None
                self._run_confirmed(action)
                return True
            if low.startswith(("n", "illa", "venda", "no")):
                self.pending = None
                self.say("Sari, cancel pannitten. Edhuvum delete/move pannala. Safe!")
                return True
            self.pending = None
            self.say("Puriyala, so cancel pannitten (safety first). Adhutha command sollunga.")

        if low in ("exit", "quit", "bye", "close", "podhum"):
            self.say("Sari Rubash, Ruby AI rest edhukku poguthu. Naan 24/7 ready-a iruppen. Bye!")
            return False

        if low in ("help", "commands", "enna panna mudiyum", "help pannu"):
            self.say(HELP_TEXT, speak_it=False)
            return True

        if low in ("status", "keys", "api status", "health"):
            self.say(keys_status(), speak_it=False)
            return True

        if low.startswith(("mic auto", "mic probe", "mic find")):
            self.say(mic_probe(), speak_it=False)
            return True

        if low.startswith(("mic list", "mic devices", "mic device")):
            self.say(mic_device_list(), speak_it=False)
            return True

        if low.startswith(("mic test", "mic check", "sound test", "voice test", "mic")):
            self._mic_test()
            return True

        if low.startswith("voice"):
            if "clone" in low or "record" in low or "en kural" in low or "my voice" in low:
                try:
                    from ruby_voice import has_reference_voice

                    if has_reference_voice():
                        self.say("Unga voice sample ready-a irukku. Ippo naan unga kural-la dhaan pesuven.")
                    else:
                        self.say("Voice sample innum illa. 'Ruby_AI_Record_Voice.bat' double click panni "
                                 "20 second record pannunga, appuram naan unga voice-la pesuven.")
                except Exception as exc:  # noqa: BLE001
                    self.say(f"Voice clone setup-la problem: {exc}")
                return True

            turn_on = "off" not in low and "venda" not in low
            self.voice_mode = turn_on
            if turn_on:
                self.say("Voice mode ON. Ippo mic-la pesunga, naan keluven.")
            else:
                self.say("Voice mode OFF. Type pannunga.")
            return True


        if low.startswith("organize") or "sort pannu" in low or "arrange" in low:
            target = text.split(maxsplit=1)[1].strip() if len(text.split()) > 1 else ""
            if target.lower().startswith("the "):
                target = target[4:]
            folder = Path(target.strip('"').strip("'")).expanduser() if target else Path.home() / "Downloads"
            try:
                plan = organize_folder(folder, dry_run=True)
            except Exception as exc:  # noqa: BLE001
                self.say(f"Problem: {exc}")
                return True
            report = format_organize_report(plan)
            self.say(report, speak_it=False)
            if plan["total_files"] == 0:
                return True
            if self._confirm(f"Rubash, idhu {plan['total_files']} files-ah {folder} la move panna porom. "
                             f"Permission thareengala? (YES / NO)"):
                result = organize_folder(folder, dry_run=False)
                self.say(format_organize_report(result))
            else:
                self.say("Sari, cancel. Files ellame appadiye irukku.")
            return True

        if low.startswith(("finance", "expense", "trading", "summary", "p&l", "pnl")):
            self._handle_finance(text)
            return True

        if low.startswith("screenshot") or "screen eduthu" in low:
            try:
                path = screenshot()
                self.say(f"Screenshot eduthu save pannitten: {path}")
            except Exception as exc:  # noqa: BLE001
                self.say(f"Screenshot fail aayiduchu: {exc}")
            return True

        if low.startswith("open "):
            result = open_app(text[5:])
            self.say(result or "Andha app enakku theriyala bro. 'open browser' / 'open notepad' try pannunga.")
            return True

        offline = self._offline_reply(text)
        if offline:
            self.say(offline)
            return True

        self._ask_brain(text)
        return True

    # -------------------------------------------------------------- mic test
    def _mic_test(self) -> None:
        """Mic + speech-to-text + voice output ellame check pannu."""
        print("\n=== RUBY AI - MIC TEST ===")
        try:
            import speech_recognition as sr  # noqa: PLC0415

            names = sr.Microphone.list_microphone_names()
            print(f"Mic devices ({len(names)}):")
            for i, name in enumerate(names[:12]):
                print(f"  {i}. {name}")
            if MIC_INDEX is not None:
                print(f"Selected mic index: {MIC_INDEX}")
            else:
                print("Selected mic: Windows default")
        except Exception as exc:  # noqa: BLE001
            print(f"Mic list fail: {exc}")

        # 1) Voice output check (cloned voice-a illa robot voice-a nu kettukalam)
        print("\n[1/2] Voice output test - ippo oru line pesuven...")
        used_clone = False
        try:
            from ruby_voice import has_reference_voice, speak_custom

            if has_reference_voice():
                used_clone = speak_custom("Vanakkam Rubash. Indha voice unga sondha kural-a?")
            else:
                print("  Cloned voice sample illa (voice_samples/my_voice.wav).")
        except Exception as exc:  # noqa: BLE001
            print(f"  Cloned voice error: {type(exc).__name__}: {exc}")
        print(f"  Result: {'CLONED voice (correct)' if used_clone else 'ROBOT voice (fallback)'}")
        if not used_clone:
            print("  Detail: logs\\ruby_voice_debug.log")

        # 2) Mic input check
        print("\n[2/2] Mic test - beep kettadhu pesunga (8 second)...")
        text, why = listen_detailed(timeout=12, phrase_limit=8)
        if text:
            print(f'\nMIC OK - naan kekkaren: "{text}"')
            self.say("Mic perfect-a work aagudhu Rubash.")
        else:
            print(f"\nMIC PROBLEM: {why}")
            print("Level meaning: 0.000 = mic mute/silent, 0.01-0.05 = soft,")
            print("               0.05+ = good speech level.")
            print("Fix steps:")
            print("  1. Mic mute-a illa-nu check pannunga (keyboard-la mic button).")
            print("  2. Windows Settings > System > Sound > Input - correct mic select pannunga.")
            print("  3. Vera mic venum na: .env la RUBY_MIC_INDEX=1 (illa 2, 3) podunga.")
            print(f"  4. Detail log: {WORKSPACE / 'logs' / 'ruby_voice_debug.log'}")
        print("=== MIC TEST OVER ===\n")

    # -------------------------------------------------------------- finance
    def _handle_finance(self, text: str) -> None:
        parts = text.split(maxsplit=1)
        raw_path = parts[1].strip().strip('"').strip("'") if len(parts) > 1 else ""

        if raw_path:
            path = Path(raw_path).expanduser()
            if not path.is_absolute():
                path = WORKSPACE / path
            if not path.exists():
                candidates = find_csv_files()
                self.say(f"File kidaikkala: {raw_path}\n\nIthu ellam irukku, onnu select pannunga:\n"
                         + "\n".join(f"  {i + 1}. {c}" for i, c in enumerate(candidates)),
                         speak_it=False)
                return
        else:
            if self.last_finance_file and self.last_finance_file.exists():
                path = self.last_finance_file
            else:
                path = WORKSPACE / "samples" / "expenses_sample.csv"

        try:
            summary = finance_summary(path)
        except Exception as exc:  # noqa: BLE001
            self.say(f"Summary panna mudiyala: {exc}")
            return

        self.last_finance_file = path
        self.say(format_finance_report(summary), speak_it=False)

    # ------------------------------------------- free replies (0 token, AI illa)
    def _paper_bot_text(self) -> str:
        """Paper bot state-ah local file-la irundhu padichu sollu (API illa)."""
        root = WORKSPACE.parent / "zerodha_algo_bot"
        pos_file = root / "paper_positions.json"
        trades_file = root / "paper_trades_log.csv"
        if not pos_file.exists():
            return "Paper bot folder kidaikkala bro."

        try:
            state = json.loads(pos_file.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            return f"paper_positions.json padikka mudiyala: {exc}"

        lines = ["Paper Bot status (local file-la irundhu, 0 token):"]
        total_open = 0
        for name in ("Strategy B", "Strategy C"):
            bucket = state.get(name) or {}
            positions = bucket.get("positions") or []
            capital = float(bucket.get("capital") or 0.0)
            total_open += len(positions)
            lines.append(f"{name}: capital Rs.{capital:,.0f}, open {len(positions)}")
            for pos in positions[:4]:
                entry = float(pos.get("entry") or 0.0)
                stop = float(pos.get("trailing_stop") or pos.get("initial_stop") or 0.0)
                lines.append(
                    f"  - {pos.get('symbol')} entry {entry:.2f}, stop {stop:.2f}, qty {pos.get('shares')}"
                )

        trades = 0
        if trades_file.exists():
            try:
                with trades_file.open("r", encoding="utf-8") as fh:
                    trades = max(sum(1 for _ in fh) - 1, 0)
            except OSError:
                trades = 0

        lines.append(f"Open positions total: {total_open}")
        lines.append(f"Completed paper trades: {trades}")
        return "\n".join(lines)

    def _offline_reply(self, text: str) -> str | None:
        """Common-a kekkura vishayangal - AI illame bathil. Quota waste aagaadhu."""
        low = " ".join(text.lower().split())
        if len(low) > 70:
            return None

        now = datetime.now()

        # --- time / date ---
        if low in ("time", "time enna", "enna neram", "ippo enna neram", "neram enna",
                   "what time", "what is the time", "time sollu"):
            return f"Ippo {now.strftime('%I:%M %p')} - {now.strftime('%d %B %Y')}, {now.strftime('%A')}."

        if low in ("date", "date enna", "enna date", "thethi enna", "innaiku enna thethi",
                   "today date", "date sollu", "enna thethi", "indha thethi"):
            return f"Innaiku {now.strftime('%d %B %Y')}, {now.strftime('%A')}."

        # --- greeting (AI thevai illa) ---
        if low in ("hi", "hello", "hey", "hai", "vanakkam", "vanakkam ruby", "good morning",
                   "gm", "good evening"):
            if now.hour < 12:
                part = "Good morning"
            elif now.hour < 17:
                part = "Good afternoon"
            else:
                part = "Good evening"
            return f"Vanakkam Rubash! {part}. Enna help venum sollunga."

        if low in ("thanks", "thank you", "nandri", "romba nandri", "super", "ok thanks", "thx"):
            return "Sari Rubash! Vera edhuvum venum na sollunga."

        # --- pc battery / cpu / ram / disk ---
        if "battery" in low or "charge" in low:
            try:
                import psutil  # noqa: PLC0415

                battery = psutil.sensors_battery()
                if battery is not None:
                    state = "charging" if battery.power_plugged else "battery-la"
                    return f"Battery {battery.percent:.0f}%, {state}."
            except Exception:  # noqa: BLE001
                pass
            return "Battery info kidaikkala bro."

        if low in ("ram", "memory", "ram enna", "cpu", "cpu usage", "pc status",
                   "system status", "disk", "disk space", "laptop status"):
            try:
                import shutil  # noqa: PLC0415
                import psutil  # noqa: PLC0415

                mem = psutil.virtual_memory()
                cpu = psutil.cpu_percent(interval=0.3)
                disk_root = "F:\\" if Path("F:\\").exists() else "C:\\"
                disk = shutil.disk_usage(disk_root)  # psutil disk_usage bug workaround
                return (
                    f"CPU {cpu:.0f}%, RAM {mem.percent:.0f}% use aagudhu "
                    f"({mem.used / 2**30:.1f}GB / {mem.total / 2**30:.1f}GB), "
                    f"{disk_root} free {disk.free / 2**30:.0f}GB."
                )
            except Exception:  # noqa: BLE001
                return "System info padikka mudiyala bro."

        # --- market open/close (local clock, API illa) ---
        if "market" in low and any(word in low for word in ("open", "close", "status", "eppo", "ready")):
            weekday = now.weekday() < 5
            in_hours = weekday and (9, 15) <= (now.hour, now.minute) <= (15, 30)
            return f"NSE market ippo {'OPEN' if in_hours else 'CLOSED'}. (Mon-Fri 9:15-15:30 IST)"

        # --- paper bot status (local json) ---
        if any(word in low for word in ("paper bot", "bot status", "bot eppadi", "position",
                                        "trade enna", "trades enna", "open position")):
            return self._paper_bot_text()

        return None

    # --------------------------------------------------------------- brain
    def _ask_brain(self, prompt: str) -> None:
        print("\n(Ruby AI yosikkirathu... oru second)")
        started = time.perf_counter()
        if self.voice_mode:
            # Voice mode: 2 short sentence mattum -> TTS CPU-la fast-a mudiyum
            result = self.engine.ask(prompt, VOICE_SYSTEM_PROMPT, max_tokens=160)
        else:
            result = self.engine.ask(prompt)
        brain_secs = time.perf_counter() - started
        self.say(result["response"])
        print(
            f"\n[Brain used: {result['provider']}]"
            f"  ({brain_secs:.1f}s, tries={result.get('tries', '?')})"
        )

    # ------------------------------------------------------------ confirmed
    def _run_confirmed(self, action: dict) -> None:
        kind = action.get("kind")
        if kind == "organize":
            try:
                result = organize_folder(action["folder"], dry_run=False)
                self.say(format_organize_report(result))
            except Exception as exc:  # noqa: BLE001
                self.say(f"Problem aayiduchu: {exc}")
        else:
            self.say("Andha action enakku theriyala, cancel pannitten.")


def banner() -> None:
    print("=" * 62)
    print("   RUBY AI  -  24/7 Personal & Financial Assistant")
    print("   Zero cost | Auto-fallback | Tanglish mode")
    print("=" * 62)
    print(HELP_TEXT)


def main() -> int:
    global MIC_INDEX

    # --mic N : specific microphone use panna (0,1,2... 'mic test' la list paakalam)
    if "--mic" in sys.argv:
        idx = sys.argv.index("--mic")
        if idx + 1 < len(sys.argv):
            try:
                MIC_INDEX = int(sys.argv[idx + 1])
                print(f"[Mic index {MIC_INDEX} use pannren]")
            except ValueError:
                pass

    banner()
    assistant = RubyAssistant()

    if len(sys.argv) > 1 and sys.argv[1] == "--once":
        command = " ".join(sys.argv[2:]).strip()
        if not command:
            print("Usage: python ruby_assistant.py --once \"command\"")
            return 1
        assistant.handle(command)
        return 0

    # --voice / --talk: mic mode already ON-a start aagum (type panna vendaam)
    if any(arg in ("--voice", "--talk", "voice") for arg in sys.argv[1:]):
        assistant.voice_mode = True
        print("\n[Voice mode ON] Ippo mic-la pesunga. Text-la type pannalum workout.")

    assistant.say("Vanakkam Rubash! Naan Ruby AI. Enna help venum sollunga. "
                  "'help' type panna ella command-um kaattuven.")
    while True:
        try:
            raw = assistant._get_input("You > ")
        except (KeyboardInterrupt, EOFError):
            print()
            assistant.say("Bye Rubash! Naan ready-a iruppen.")
            break
        if not assistant.handle(raw):
            break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
