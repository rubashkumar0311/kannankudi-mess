"""
Ruby AI - Voice Cleanup (noise-ah kalatti crystal clear aakkum)
==============================================================
Free, offline, numpy + scipy mattum (pandas/pytorch illa).

Use pannuvom:
  1. Unga voice recording -> noise reduction + rumble cut + silence trim
  2. Generated speech output -> light cleanup (hiss, rumble, clicks)

Run: python voice_clean.py --sample
"""

from __future__ import annotations

import sys
import wave
from pathlib import Path

import numpy as np
from scipy import ndimage, signal

WORKSPACE = Path(__file__).resolve().parent
SAMPLES = WORKSPACE / "voice_samples"
RAW_SAMPLE = SAMPLES / "my_voice.wav"
CLEAN_SAMPLE = SAMPLES / "my_voice_clean.wav"


# --------------------------------------------------------------------- helpers
def read_wav(path: Path) -> tuple[np.ndarray, int]:
    """Wav file-ah float32 mono array-a padithu (16/24/32-bit ellam)."""
    import soundfile as sf

    data, rate = sf.read(str(path), dtype="float32", always_2d=True)
    return data.mean(axis=1), int(rate)


def write_wav(path: Path, data: np.ndarray, rate: int) -> None:
    pcm = (np.clip(data, -1.0, 1.0) * 32767).astype(np.int16)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm.tobytes())


def _bandpass(data: np.ndarray, rate: int, low: float = 90.0, high: float = 7600.0) -> np.ndarray:
    """Fan/AC rumble (low) + hiss (high) rendையும் வெட்டு - voice band mattum."""
    nyquist = rate / 2.0
    high = min(high, nyquist * 0.95)

    if low and low < nyquist * 0.5:
        sos = signal.butter(4, low / nyquist, btype="highpass", output="sos")
        data = signal.sosfiltfilt(sos, data)

    if high and high < nyquist:
        sos = signal.butter(6, high / nyquist, btype="lowpass", output="sos")
        data = signal.sosfiltfilt(sos, data)

    return data


def _trim_silence(data: np.ndarray, rate: int, threshold_db: float = -38.0) -> np.ndarray:
    """Aarambathilum kadasila-um irukkura silence-ah vetti vidu."""
    if data.size == 0:
        return data

    frame = max(int(rate * 0.02), 64)
    hop = frame // 2
    frames = range(0, max(data.size - frame, 1), hop)
    energies = np.array([np.sqrt(np.mean(data[i : i + frame] ** 2)) for i in frames]) + 1e-10

    loud = 10 ** (threshold_db / 20.0)
    active = np.where(energies >= loud)[0]
    if active.size == 0:
        return data

    start = max(frames[active[0]] - frame, 0)
    end = min(frames[active[-1]] + 2 * frame, data.size)
    return data[start:end]


def _spectral_denoise(data: np.ndarray, rate: int, strength: float = 1.4) -> np.ndarray:
    """
    Spectral gating noise reduction:
    oru band-la ellaa frame-ум quiet-a irundhaa adhu noise nu ninaichu kalatti viduvom.
    """
    nperseg = 512
    noverlap = 448
    freqs, times, spec = signal.stft(
        data, fs=rate, nperseg=nperseg, noverlap=noverlap, window="hann"
    )
    magnitude = np.abs(spec)
    phase = np.angle(spec)

    # Ovvoru frequency band-kum 15th percentile = noise floor (steady hiss/rumble)
    noise_floor = np.percentile(magnitude, 15, axis=1, keepdims=True)

    reduced = magnitude - strength * noise_floor
    reduced = np.maximum(reduced, 0.0)

    # Musical noise (chirp chirp) thadukka gain-ah smooth pannu
    gain = reduced / (magnitude + 1e-10)
    gain = ndimage.uniform_filter1d(gain, size=3, axis=1)
    gain = ndimage.uniform_filter1d(gain, size=3, axis=0)

    cleaned = signal.istft(
        gain * magnitude * np.exp(1j * phase),
        fs=rate,
        nperseg=nperseg,
        noverlap=noverlap,
        window="hann",
    )[1]

    return cleaned[: data.size] if cleaned.size >= data.size else np.pad(
        cleaned, (0, data.size - cleaned.size)
    )


def _declick(data: np.ndarray) -> np.ndarray:
    """Thidir்னு varra click/pop sound-ah soft pannu (median filter)."""
    if data.size < 9:
        return data
    return ndimage.median_filter(data, size=3)


def _peak_normalize(data: np.ndarray, target: float = 0.92) -> np.ndarray:
    peak = float(np.abs(data).max()) if data.size else 0.0
    if peak < 1e-6:
        return data
    return data * (target / peak)


def _remove_dc(data: np.ndarray) -> np.ndarray:
    return data - float(np.mean(data))


def _frame_rms(data: np.ndarray, rate: int, frame_ms: float = 20.0):
    """Non-overlapping frame-wise RMS (voice activity detection-ku)."""
    frame = max(int(rate * frame_ms / 1000.0), 64)
    if data.size < frame:
        return np.array([float(np.sqrt(np.mean(data**2)))]), frame, frame

    count = data.size // frame
    reshaped = data[: count * frame].reshape(count, frame)
    rms = np.sqrt(np.mean(reshaped.astype(np.float64) ** 2, axis=1))
    return rms, frame, frame


def _gate_noise(data: np.ndarray, rate: int, floor_ratio: float = 0.05) -> np.ndarray:
    """
    Soft noise gate: speech illaadha idathula irukkura hiss/rumble-ah zero pannu.
    Hard cut panna 'click' varum - adhanaala gain-ah smooth panren.
    """
    rms, frame, _ = _frame_rms(data, rate)
    if rms.size < 3:
        return data

    speech_level = float(np.percentile(rms, 92))
    threshold = max(speech_level * floor_ratio, 2e-3)

    gains = (rms >= threshold).astype(np.float32)
    smooth = max(int(0.05 * rate / frame), 1)  # ~50ms ramp
    gains = ndimage.uniform_filter1d(gains, size=smooth, mode="nearest")

    out = data.copy()
    for index, gain in enumerate(gains):
        start = index * frame
        out[start : start + frame] *= float(gain)
    return out


def _compress_silences(
    data: np.ndarray,
    rate: int,
    max_gap: float = 0.35,
    keep_gap: float = 0.18,
) -> np.ndarray:
    """
    Model sila samayam 2-7 second 'dead air' kudukkum (EOS miss aana).
    adha chinna natural pause-a (0.18s) shrink pannu - speech mattum thodarnthu varum.
    """
    rms, frame, _ = _frame_rms(data, rate)
    if rms.size < 3:
        return data

    speech_level = float(np.percentile(rms, 92))
    threshold = max(speech_level * 0.06, 2e-3)
    voiced = rms >= threshold

    if voiced.all():
        return data

    keep_samples = int(rate * keep_gap)
    max_samples = int(rate * max_gap)

    pieces: list[np.ndarray] = []
    silent_samples = 0

    def flush_silence() -> None:
        nonlocal silent_samples
        if silent_samples <= 0:
            return
        # Natural pause (max_gap varai) apdiye vachikalam, adhukku mela vetti vidu
        keep = silent_samples if silent_samples <= max_samples else keep_samples
        pieces.append(np.zeros(keep, dtype=np.float32))
        silent_samples = 0

    for index, is_voiced in enumerate(voiced):
        segment = data[index * frame : (index + 1) * frame]
        if is_voiced:
            flush_silence()
            pieces.append(segment)
        else:
            silent_samples += segment.size

    if silent_samples > 0:
        pieces.append(np.zeros(keep_samples, dtype=np.float32))

    return np.concatenate(pieces) if pieces else data


def _trim_edges(data: np.ndarray, rate: int, keep: float = 0.08) -> np.ndarray:
    """Aarambam/kadasila irukkura silence-ah keep seconds-ku trim pannu."""
    rms, frame, _ = _frame_rms(data, rate)
    if rms.size < 3:
        return data

    threshold = max(float(np.percentile(rms, 92)) * 0.06, 2e-3)
    active = np.where(rms >= threshold)[0]
    if active.size == 0:
        return data

    keep_frames = max(int(rate * keep / frame), 1)
    start = max((int(active[0]) - keep_frames) * frame, 0)
    end = min((int(active[-1]) + 1 + keep_frames) * frame, data.size)
    return data[start:end]




# ----------------------------------------------------------------- public API
def clean_voice_sample(source: Path = RAW_SAMPLE, target: Path = CLEAN_SAMPLE) -> Path | None:
    """Unga recording-ah clean panni save pannu (clone quality-ku ithu mukkiyam)."""
    if not source.exists():
        print(f"[clean] Sample illa: {source}")
        return None

    data, rate = read_wav(source)
    if data.size == 0:
        print("[clean] Audio empty.")
        return None

    original_rms = float(np.sqrt(np.mean(data**2)))

    data = _remove_dc(data)
    data = _bandpass(data, rate)
    data = _trim_silence(data, rate)
    data = _spectral_denoise(data, rate)
    data = _declick(data)
    data = _peak_normalize(data)

    write_wav(target, data, rate)

    # Noise floor (quiet 10% frames) before vs after
    def noise_floor(sig: np.ndarray) -> float:
        frame = max(int(rate * 0.02), 64)
        hop = frame // 2
        rms = np.array(
            [
                np.sqrt(np.mean(sig[i : i + frame] ** 2))
                for i in range(0, max(sig.size - frame, 1), hop)
            ]
        )
        return float(np.percentile(rms, 10)) if rms.size else 0.0

    raw, _ = read_wav(source)
    print(f"[clean] Saved: {target}")
    print(f"[clean] Duration : {data.size / rate:.2f}s ({rate} Hz)")
    print(f"[clean] Noise floor: {noise_floor(raw):.5f} -> {noise_floor(data):.5f}")
    print(f"[clean] RMS       : {original_rms:.4f} -> {float(np.sqrt(np.mean(data**2))):.4f}")
    return target


def polish_output(data: np.ndarray, rate: int) -> np.ndarray:
    """
    Generated speech cleanup:
    rumble/hiss cut -> click removal -> noise gate -> dead-air shrink -> normalize.
    """
    if data.size == 0:
        return data
    data = _remove_dc(np.asarray(data, dtype=np.float32).reshape(-1))
    data = _bandpass(data, rate, low=80.0, high=7800.0)
    data = _declick(data)
    data = _gate_noise(data, rate)
    data = _compress_silences(data, rate)
    data = _trim_edges(data, rate)
    return _peak_normalize(data, 0.95)


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--sample":
        result = clean_voice_sample()
        return 0 if result else 1

    print("Usage: python voice_clean.py --sample")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
