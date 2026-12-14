"""
Ruby AI Voice - Unga sonna kural-la pesa
========================================
Free & offline voice cloning (Pocket TTS by Kyutai, 100M params, CPU-friendly).

Eppadi work aagum:
1. `Ruby_AI_Record_Voice.bat` -> 20 second unga voice record -> voice_samples/my_voice.wav
2. Ithu automatic-a model load pannum + unga voice-ah clone pannum
3. Ruby AI ellame unga kural-la pesum

Model: Thanush Thankachan-oda multilingual model (English + Tamil + code-mixing support).
"""

from __future__ import annotations

import os
import sys
import threading
import time
import wave
from pathlib import Path
from typing import Any

WORKSPACE = Path(__file__).resolve().parent
SAMPLES = WORKSPACE / "voice_samples"
REFERENCE_WAV = SAMPLES / "my_voice.wav"
EMBEDDING_FILE = SAMPLES / "my_voice.safetensors"
TEMP_WAV = WORKSPACE / "logs" / "ruby_speech.wav"

# Tamil + Tanglish code-mixing support (community model on Hugging Face)
MODEL_REPO = os.getenv("RUBY_TTS_REPO", "Thanushttk/pocket-tts-multilingual")
LOCAL_MODEL_DIR = WORKSPACE / "models" / "pocket-multilingual"
HF_HOME = WORKSPACE / "models"


_model: Any = None
_voice_state: Any = None
_load_error: str | None = None

# Kadasi speech-oda timing (ruby_assistant `[TIMING]` log-ku):
#   tts_first = speech start aaga evvalavu second (cloned voice generate + first sound)
#   tts_gen   = audio generate panna neram (CPU)
#   tts_total = playback mudiyum varai
LAST_TTS_TIMING: dict[str, float] = {}

# Pocket TTS library root logger-la INFO/WARNING spam panradhu (tokenizer, weights,
# timer, "max length reached") - console-la error maadhiri theriyudhu. Namma
# output-ah nammale clean/cap panrom, adhanaala library noise-ah quiet panrom.
import logging as _logging  # noqa: E402

for _log_name in (
    "pocket_tts",
    "pocket_tts.models.tts_model",
    "pocket_tts.models.text_chunking",
    "pocket_tts.models.flow_lm",
    "pocket_tts.models.mimi",
):
    _logging.getLogger(_log_name).setLevel(_logging.ERROR)
_logging.getLogger().setLevel(_logging.WARNING)

# Pocket TTS thread-safe illa ("separate model instances should be used for
# concurrent generation"). Warm-up thread-um speech-um onnay serndhu model-ah
# use panna output kolaru aagum (runaway audio + unwanted sound), adhanaala lock.
_model_lock = threading.RLock()


def _prepare_env() -> None:
    HF_HOME.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HOME", str(HF_HOME))
    TEMP_WAV.parent.mkdir(parents=True, exist_ok=True)


def has_reference_voice() -> bool:
    return REFERENCE_WAV.exists() and REFERENCE_WAV.stat().st_size > 20_000


def _ensure_local_model() -> Path | None:
    """
    Tamil-capable model-ah local folder-la download pannu.
    (config.yaml la 'tokenizer.model' relative path - adhanaala local folder thevai)
    """
    config_path = LOCAL_MODEL_DIR / "config.yaml"
    tokenizer_path = LOCAL_MODEL_DIR / "tokenizer.model"
    if config_path.exists() and tokenizer_path.exists():
        return config_path

    try:
        from huggingface_hub import snapshot_download  # noqa: PLC0415

        snapshot_download(repo_id=MODEL_REPO, local_dir=str(LOCAL_MODEL_DIR))
    except Exception as exc:  # noqa: BLE001
        print(f"[Ruby voice] Model download fail: {exc}")
        return None

    return config_path if config_path.exists() else None


def _prepare_reference() -> Path:
    """
    Clone-ku best reference kodu:
    1. Clean pannina sample (noise-less) irundha adhu
    2. Illa na raw sample-ah clean panni use pannu
    """
    try:
        from voice_clean import CLEAN_SAMPLE, clean_voice_sample  # noqa: PLC0415

        stale = not CLEAN_SAMPLE.exists() or (
            REFERENCE_WAV.exists()
            and CLEAN_SAMPLE.stat().st_mtime < REFERENCE_WAV.stat().st_mtime
        )
        if stale:
            clean_voice_sample(REFERENCE_WAV, CLEAN_SAMPLE)
        if CLEAN_SAMPLE.exists():
            return _normalize_wav(CLEAN_SAMPLE)
    except Exception as exc:  # noqa: BLE001
        print(f"[Ruby voice] Cleanup skip ({exc}) - raw sample use panren")

    return _normalize_wav(REFERENCE_WAV)


def _normalize_wav(source: Path) -> Path:
    """
    Voice sample-ah 24kHz / mono / 16-bit PCM-a convert pannu.
    (Pocket TTS Python 'wave' module 16-bit mattum padikkum)
    """
    target = SAMPLES / f"{source.stem}_16bit.wav"
    if target.exists() and target.stat().st_size > 20_000:
        return target

    import numpy as np
    import soundfile as sf  # noqa: PLC0415

    data, rate = sf.read(str(source), dtype="float32", always_2d=True)
    mono = data.mean(axis=1)

    # Unga recording quiet-a irundhalum clone output nalla varum - peak normalize panren.
    peak = float(np.abs(mono).max()) if mono.size else 0.0
    if peak > 1e-6:
        mono = mono * (0.9 / peak)

    pcm = (np.clip(mono, -1.0, 1.0) * 32767).astype(np.int16)

    target.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(target), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(rate))
        wf.writeframes(pcm.tobytes())
    return target


def _load_model() -> Any:
    """Model + unga voice-ah memory-la load pannu (once mattum, thread-safe)."""
    with _model_lock:
        return _load_model_unlocked()


def _tune_threads() -> None:
    """CPU thread count set pannu.

    Measured (unga PC, 8 logical cores):
      threads 4 -> 2.4s / chunk (best), threads 8 -> 2.8-3.1s (slower).
    Adhanaala default 4. `.env` la RUBY_TTS_THREADS podalam.
    """
    try:
        import torch  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        return
    try:
        threads = int(os.getenv("RUBY_TTS_THREADS", "4"))
    except ValueError:
        threads = 4
    if threads <= 0:
        threads = min(4, os.cpu_count() or 4)
    try:
        torch.set_num_threads(threads)
    except Exception:  # noqa: BLE001
        pass


def _load_model_unlocked() -> Any:
    """Real loader. Ithu _model_lock kulla mattum call aaganum."""
    global _model, _voice_state, _load_error

    if _model is not None and _voice_state is not None:
        return _model

    _prepare_env()
    _tune_threads()
    from pocket_tts import TTSModel, export_model_state  # noqa: PLC0415

    started = time.time()
    previous_cwd = os.getcwd()

    # 1) Tamil/Tanglish model (local folder-la irundhu)
    config_path = _ensure_local_model()
    if config_path is not None:
        try:
            os.chdir(LOCAL_MODEL_DIR)  # tokenizer.model relative path-ku
            _model = TTSModel.load_model(config=config_path, temp=0.25)
        except Exception as exc:  # noqa: BLE001
            _load_error = f"Tamil model fail ({exc}) - default English model use panren"
            print(f"[Ruby voice] {_load_error}")
            _model = None
        finally:
            os.chdir(previous_cwd)

    # 2) Fallback: built-in English model (voice clone still work aagum)
    if _model is None:
        try:
            os.chdir(WORKSPACE)
            _model = TTSModel.load_model()
        finally:
            os.chdir(previous_cwd)

    # Voice embedding already save pannirundha fast-a load pannu
    if EMBEDDING_FILE.exists():
        _voice_state = _model.get_state_for_audio_prompt(str(EMBEDDING_FILE))
    else:
        reference = _prepare_reference()
        _voice_state = _model.get_state_for_audio_prompt(str(reference))
        try:
            export_model_state(_voice_state, str(EMBEDDING_FILE))
        except Exception:  # noqa: BLE001
            pass

    print(f"[Ruby voice] Model ready in {time.time() - started:.1f}s")
    return _model



def _write_wav(audio, sample_rate: int, path: Path, clean: bool = True) -> None:
    """Torch tensor-ah wav file-a save pannu."""
    import numpy as np

    data = audio.detach().cpu().numpy() if hasattr(audio, "detach") else np.asarray(audio)
    data = np.asarray(data, dtype=np.float32).reshape(-1)

    # Rumble/hiss/click cleanup + loudness boost (Pocket TTS output peak ~0.07)
    if clean:
        try:
            from voice_clean import polish_output  # noqa: PLC0415

            data = polish_output(data, sample_rate)
        except Exception:  # noqa: BLE001
            peak = float(np.abs(data).max()) if data.size else 0.0
            if peak > 1e-6:
                data = data * (0.95 / peak)

    data = np.clip(data, -1.0, 1.0)
    pcm = (data * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())


def _play(path: Path) -> None:
    """Windows-la wav file-ah play pannu (mudiyum varai block aagum)."""
    import winsound  # noqa: PLC0415

    winsound.PlaySound(str(path), winsound.SND_FILENAME)


def _play_async(path: Path) -> None:
    """Background-la play pannu - appo adhutha sentence-ah generate pannalam.

    First-audio latency kammi aaga ithu mukkiyam: sentence 1 play aagum
    nerathula sentence 2 CPU-la generate aagum.
    """
    import winsound  # noqa: PLC0415

    try:
        winsound.PlaySound(
            str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
        )
    except Exception:  # noqa: BLE001 - async fail aana blocking-a play pannu
        winsound.PlaySound(str(path), winsound.SND_FILENAME)


def sanitize_text(text: str) -> str:
    """
    TTS-ku text-ah clean pannu.
    Mukkanai ('!') model-ah kuzhappi neraiya 'dead air' kudukkum - adhanaala
    punctuation-ah simple-a normalize panrom. Emoji/special symbols-um remove.

    Note: ippo `tamil_text.normalize_for_speech()` (short forms + Tamil numbers +
    Tanglish -> Tamil script) kooda serndhu use aagudhu.
    """
    from tamil_text import normalize_for_speech  # noqa: PLC0415

    return normalize_for_speech(text)


def _split_text(text: str, max_chars: int = 65) -> list[str]:
    """
    Long text-ah chinna chunk-a split pannu - **word boundary-la mattum**.

    Pocket TTS oru chunk-ku ~50 token dhaan. Word-a naduvula vettina
    letter-by-letter / broken sound varum, adhanaala tamil_text.tts_chunks use panrom.
    """
    from tamil_text import tts_chunks  # noqa: PLC0415

    return tts_chunks(text, max_chars=max_chars)


def _fade_edges(audio, sample_rate: int, ms: float = 12.0):
    """Chunk-oda aarambam/kadasi-la soft fade - join-la 'click' sound varaadhu."""
    import torch  # noqa: PLC0415

    if not hasattr(audio, "shape") or audio.shape[-1] < 8:
        return audio

    n = max(int(sample_rate * ms / 1000.0), 1)
    if audio.shape[-1] <= 2 * n:
        return audio

    ramp = torch.linspace(0.0, 1.0, n, dtype=audio.dtype, device=audio.device)
    audio = audio.clone()
    audio[..., :n] = audio[..., :n] * ramp
    audio[..., -n:] = audio[..., -n:] * ramp.flip(0)
    return audio


def _cap_length(audio, sample_rate: int, words: int):
    """
    Runaway generation safety net.
    EOS signal miss aana model thodarnthu 'kolaru' sound generate pannum -
    adhanaala text length-ku thagundha maximum duration-la vetti viduvom.
    """
    limit = int(sample_rate * max(2.5, 0.75 * max(words, 1) + 1.5))
    if audio.shape[-1] <= limit:
        return audio

    print(
        f"[Ruby voice] Extra sound trimmed "
        f"({audio.shape[-1] / sample_rate:.1f}s -> {limit / sample_rate:.1f}s)"
    )
    return audio[..., :limit]


def _generate_chunk(model, chunk: str, attempts: int = 3):
    """Oru chunk audio generate pannu.

    Pocket TTS sila samayam EOS-ah early-a solli vaarthai-ah vetti vidum
    (same sentence: 10.6s, 3.2s, 4.6s...). Adhanaala 'romba short' audio
    vandha thirumba generate panni, best (longest) result-ah eduthukkrom.
    """
    words = max(len(chunk.split()), 1)
    min_seconds = 0.28 * words   # ithu kammi-na = text truncate aachu
    best = None
    best_seconds = 0.0
    last_error = None

    for attempt in range(attempts):
        try:
            piece = model.generate_audio(_voice_state, chunk, frames_after_eos=2)
        except Exception as exc:  # noqa: BLE001 - retry pannalam
            last_error = exc
            continue
        seconds = piece.shape[-1] / model.sample_rate
        if seconds > best_seconds:
            best, best_seconds = piece, seconds
        if seconds >= min_seconds:
            return piece
        print(
            f"[Ruby voice] Chunk short ({seconds:.1f}s < {min_seconds:.1f}s) "
            f"- retry {attempt + 1}/{attempts}",
            flush=True,
        )

    if best is None:
        raise RuntimeError(f"generation fail: {type(last_error).__name__}: {last_error}")
    return best


def _slow_down(audio, factor: float):
    """Speech-ah konjam slow pannu (resample) - 'rushed 2-3 second' problem-ku.

    factor 1.15 = 15% slow. Pitch konjam kammi aagum (natural-a, male voice-ku okay).
    RUBY_TTS_SPEED env-la maathalam (1.0 = off).
    """
    if factor <= 1.01:
        return audio
    import torch  # noqa: PLC0415

    if not hasattr(audio, "shape") or audio.shape[-1] < 2:
        return audio

    n = audio.shape[-1]
    new_n = int(n * factor)
    pos = torch.linspace(0.0, float(n - 1), new_n)
    i0 = pos.floor().to(torch.long).clamp(0, n - 1)
    i1 = (i0 + 1).clamp(max=n - 1)
    frac = (pos - i0.to(pos.dtype)).unsqueeze(0)
    return audio[..., i0] * (1 - frac) + audio[..., i1] * frac


def speak_custom(text: str) -> bool:
    """
    Unga voice-la pesu. Success aana True, fail aana False (appo Windows voice use aagum).
    """
    if not has_reference_voice():
        return False

    started = time.perf_counter()
    LAST_TTS_TIMING.clear()

    try:
        # Generation-um model load-um same lock-la - warm-up thread-oda collide aagaadhu
        with _model_lock:
            model = _load_model()

            # Pocket TTS oru chunk-ku max 50 token mattum - adhanaala long text-ah
            # sentence-a split panni piece-piece-a generate pannu.
            import torch  # noqa: PLC0415

            try:
                speed = float(os.getenv("RUBY_TTS_SPEED", "1.15"))
            except ValueError:
                speed = 1.15

            chunks = _split_text(sanitize_text(text))
            parts: list[Path] = []
            all_pieces = []
            gen_seconds = 0.0
            first_audio_seconds = 0.0
            playback_until = started  # eppo current audio mudiyum

            for index, chunk in enumerate(chunks):
                gen_started = time.perf_counter()
                piece = _fade_edges(_generate_chunk(model, chunk), model.sample_rate)
                piece = _cap_length(piece, model.sample_rate, len(chunk.split()))
                piece = _slow_down(piece, speed)
                gen_seconds += time.perf_counter() - gen_started

                part_path = TEMP_WAV.with_name(f"ruby_speech_part{index}.wav")
                _write_wav(piece, model.sample_rate, part_path)
                parts.append(part_path)
                all_pieces.append(piece)

                # Natural pacing: sentence-ku 220ms, comma-ku 120ms
                pause = 0.0
                if index < len(chunks) - 1:
                    pause = 0.22 if chunk.rstrip().endswith((".", "?", "!")) else 0.12

                duration = piece.shape[-1] / model.sample_rate
                if index > 0:
                    # Munnadi audio innum odikondirundhal adhu mudiyum varai wait pannu
                    remaining = playback_until - time.perf_counter()
                    if remaining > 0:
                        time.sleep(remaining)

                _play_async(part_path)
                if index == 0:
                    first_audio_seconds = time.perf_counter() - started
                playback_until = time.perf_counter() + duration + pause

            # Kadasi audio mudiyum varai (illaa na wav file-a delete panna mudiyaadhu)
            remaining = playback_until - time.perf_counter()
            if remaining > 0:
                time.sleep(remaining)

            for path in parts:
                try:
                    path.unlink(missing_ok=True)
                except Exception:  # noqa: BLE001
                    pass

            # Debug-ku full audio (test/README ithu paakkum) - mela-level normalize pannu
            if all_pieces:
                flat = [p.reshape(-1) for p in all_pieces]
                full = torch.cat(flat) if len(flat) > 1 else flat[0]
                _write_wav(full, model.sample_rate, TEMP_WAV, clean=True)

        LAST_TTS_TIMING.update(
            {
                "tts_first": first_audio_seconds,
                "tts_gen": gen_seconds,
                "tts_total": time.perf_counter() - started,
                "chunks": float(len(chunks)),
            }
        )
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"[Ruby voice] Custom voice fail: {type(exc).__name__}: {exc}", flush=True)
        return False


def _daemon_pids() -> list[int]:
    """Ruby AI daemon (ruby_daemon.py) run aagikondirukkura PID ellam."""
    import subprocess  # noqa: PLC0415

    script = (
        "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
        "Where-Object { $_.CommandLine -like '*ruby_daemon.py*' } | "
        "Select-Object -ExpandProperty ProcessId"
    )
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            capture_output=True,
            text=True,
            timeout=30,
        )
        return [int(line) for line in result.stdout.split() if line.strip().isdigit()]
    except Exception:  # noqa: BLE001
        return []


def _stop_daemon() -> bool:
    """Rebuild-kku munnadi daemon-ah niruthu (file lock viduvom)."""
    import subprocess  # noqa: PLC0415
    import time as _time  # noqa: PLC0415

    pids = _daemon_pids()
    if not pids:
        return False

    for pid in pids:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, timeout=30)
    _time.sleep(2)
    return True


def _start_daemon() -> bool:
    """Daemon-ah background-la thirumba start pannu."""
    import subprocess  # noqa: PLC0415

    script = WORKSPACE / "ruby_daemon.py"
    if not script.exists():
        return False

    flags = 0
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP

    subprocess.Popen(
        [sys.executable, str(script)],
        cwd=str(WORKSPACE),
        creationflags=flags,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
    )
    return True


def rebuild_voice() -> int:
    """Clean pannina sample-la irundhu voice embedding-ah thirumba build pannu."""
    if not has_reference_voice():
        print(f"Voice sample illa: {REFERENCE_WAV}")
        print("First 'Ruby_AI_Record_Voice.bat' run pannunga.")
        return 1

    print("[rebuild] 1/3 Sample clean panren...")
    from voice_clean import CLEAN_SAMPLE, clean_voice_sample  # noqa: PLC0415

    clean_voice_sample(REFERENCE_WAV, CLEAN_SAMPLE)

    print("[rebuild] 2/3 Old voice cache remove panren...")
    daemon_was_running = False
    if EMBEDDING_FILE.exists():
        try:
            EMBEDDING_FILE.unlink()
        except OSError:
            # Daemon file-ah lock pannirukkum - adhanaala automatic-a stop panren
            print("          Ruby AI daemon lock-a irukku. Auto-stop panren...")
            daemon_was_running = _stop_daemon()
            try:
                EMBEDDING_FILE.unlink()
            except OSError as exc:
                print(f"[rebuild] FAIL: cache delete aagala ({exc})")
                print("          'Task Manager' la python-ah close panni, appuram try pannunga.")
                if daemon_was_running:
                    _start_daemon()
                return 1

    print("[rebuild] 3/3 Embedding build panren...")
    _load_model()

    if daemon_was_running:
        if _start_daemon():
            print("[rebuild] Ruby AI daemon thirumba start pannitten.")
        else:
            print("[rebuild] Daemon start aagala - 'Ruby_AI_Start.bat' run pannunga.")

    print("[rebuild] Done! Ippo unga voice crystal clear-a irukkum.")
    return 0


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--rebuild":
        return rebuild_voice()

    if len(sys.argv) > 1 and sys.argv[1] == "--test":
        sample = "Vanakkam Rubash. Naan Ruby AI. Ithu unga kural-la pesuren."
        if not has_reference_voice():
            print(f"Voice sample illa: {REFERENCE_WAV}")
            print("First 'Ruby_AI_Record_Voice.bat' run pannunga.")
            return 1
        ok = speak_custom(sample)
        print("Test success!" if ok else "Test fail aachu.")
        return 0 if ok else 1

    print("Usage: python ruby_voice.py --test     (unga voice-la test pesu)")
    print("       python ruby_voice.py --rebuild  (sample clean panni voice rebuild)")
    print(f"Reference voice: {REFERENCE_WAV} ({'ready' if has_reference_voice() else 'missing'})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
