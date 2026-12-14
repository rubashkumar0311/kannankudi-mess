"""
Ruby AI Engine - Zero-Downtime Auto-Fallback AI Router
======================================================
100% Free Tier Architecture:
Priority 1: Google Gemini Flash (Fast & Free Tier)
Priority 2: Google Gemini Flash Lite (separate free quota - auto switch)
Priority 2b: Backup Gemini aliases (Google name change aana case-ku)
Priority 3: OpenRouter Free Models (Zero-cost cloud fallback)
Priority 4: Local Ollama (100% Offline, unlimited free PC AI)

Auto-switch rules (2026-12 update):
  * Quota / 429 error vandha andha model-ah "cooldown"-la vaithuvom.
    Google sonna "retry in 6h33m"-ah parse panni adhuvaraikkum skip panrom
    (munnadi fixed 15 min mattum - adhanaala 15 min-ku oru vaati again
    waste-a try pannitu irundhom).
  * Cooldown logs/ai_cooldowns.json-la save aagum -> Ruby AI restart aanaalum
    quota mudinjha model-ah thirumba try panna maatom (10 second waste illa).
  * GEMINI_API_KEY-la comma pottu pala keys podalam (illa GEMINI_API_KEY_2,
    _3...). Oru key quota mudinja adhutha key automatic-a use aagum.
  * SDK internal retry OFF (attempts=1) - 429 error 0.5 second-la varum,
    munnadi 10 second-a kathirundhom.
  * Ellaa cloud-um fail aana local Ollama automatic-a start aagum.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time
import hashlib
import logging
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional
from dotenv import load_dotenv

# Windows console-la unicode (emoji/Tamil) crash aagakoodadhu
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass


# Setup logging
# Root level WARNING - Pocket TTS library root logger-la INFO spam panradhu
# (tokenizer/weights/timer) console-ah error maadhiri kaatudhu, adhanaala quiet.
logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s [%(levelname)s] Ruby AI: %(message)s",
    datefmt="%H:%M:%S"
)
logger = logging.getLogger("RubyAIEngine")

# Load environment variables
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), ".env"))

WORKSPACE = Path(__file__).resolve().parent
COOLDOWN_FILE = WORKSPACE / "logs" / "ai_cooldowns.json"

SYSTEM_PROMPT = """You are "Ruby AI", a super smart, helpful, 24/7 personal and financial computer automation assistant for Rubash.
Strict Rules:
1. ALWAYS communicate in casual Tanglish (Tamil written in English alphabet, e.g., 'Vanakkam Rubash! Enna help venum sollunga?').
2. Keep explanations crystal clear and simple. Never use confusing technical jargon.
3. For any dangerous actions (money transactions, deleting files, sending messages), ALWAYS insist on explicit 'YES/NO' approval from Rubash first.
"""

# Google error-la irundhu "retry in 6h33m14s" / "'retryDelay': '23594s'" edukkanum
_RETRY_IN_RE = re.compile(r"retry in\s+(?:(\d+)\s*h)?\s*(?:(\d+)\s*m)?\s*(?:([\d.]+)\s*s)?", re.I)
_RETRY_DELAY_RE = re.compile(r"retryDelay'?\s*:\s*'?(\d+(?:\.\d+)?)s", re.I)
_DAY_WORDS = ("per day", "perday", "daily", "per-day")


class RubyAIEngine:
    # Priority order (Google changed model names in 2026 - latest aliases safest)
    GEMINI_FLASH = os.getenv("GEMINI_MODEL", "gemini-flash-latest")
    GEMINI_LITE = os.getenv("GEMINI_MODEL_LITE", "gemini-flash-lite-latest")
    # Backup names, if Google renames again
    GEMINI_EXTRA = ["gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.6-flash"]

    def __init__(self):
        self.gemini_keys = self._parse_gemini_keys()
        self.gemini_key = self.gemini_keys[0] if self.gemini_keys else ""
        self.openrouter_key = os.getenv("OPENROUTER_API_KEY", "").strip()
        self.ollama_host = os.getenv("OLLAMA_HOST", "http://localhost:11434").strip()
        self.ollama_model = os.getenv("OLLAMA_MODEL", "llama3.2").strip()
        # Quota mudinja model-ah skip panna cooldown (disk-la persist aagum)
        self._cooldown: Dict[str, float] = {}
        self._cooldown_seconds = 15 * 60
        self._load_cooldowns()
        self._ollama_started = False

    # ------------------------------------------------------------ keys
    @staticmethod
    def _parse_gemini_keys() -> List[str]:
        """GEMINI_API_KEY (comma-separated) + GEMINI_API_KEY_2..5 ellam edukkanum."""
        keys: List[str] = []
        names = ["GEMINI_API_KEY"] + [f"GEMINI_API_KEY_{i}" for i in range(2, 6)]
        for name in names:
            raw = (os.getenv(name) or "").strip()
            if not raw:
                continue
            for part in raw.split(","):
                key = part.strip().strip('"').strip("'")
                if key and key not in keys:
                    keys.append(key)
        return keys

    # ------------------------------------------------------- cooldown disk
    @staticmethod
    def _key_tag(key: str) -> str:
        """Key-oda short fingerprint - cooldown key order maathinalum correct-a irukkum."""
        return hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]

    def _load_cooldowns(self) -> None:
        try:
            if not COOLDOWN_FILE.exists():
                return
            data = json.loads(COOLDOWN_FILE.read_text(encoding="utf-8"))
            now = time.time()
            for label, until in (data.get("until") or {}).items():
                try:
                    until_f = float(until)
                except (TypeError, ValueError):
                    continue
                if until_f <= now:
                    continue
                # Old format "gemini:model@0" (key index) -> new key-fingerprint format
                match = re.fullmatch(r"(.+)@(\d+)", label)
                if match:
                    index = int(match.group(2))
                    if index < len(self.gemini_keys):
                        label = f"{match.group(1)}@{self._key_tag(self.gemini_keys[index])}"
                self._cooldown[label] = until_f
        except (OSError, json.JSONDecodeError):
            pass

    def _save_cooldowns(self) -> None:
        try:
            COOLDOWN_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = COOLDOWN_FILE.with_suffix(".tmp")
            tmp.write_text(
                json.dumps({"until": self._cooldown}, indent=1),
                encoding="utf-8",
            )
            os.replace(tmp, COOLDOWN_FILE)
        except OSError:
            pass

    def _cooldown_left(self, label: str) -> float:
        until = self._cooldown.get(label)
        if until is None:
            return 0.0
        left = until - time.time()
        if left <= 0:
            self._cooldown.pop(label, None)
            return 0.0
        return left

    def _cooling(self, label: str) -> bool:
        return self._cooldown_left(label) > 0

    def _parse_retry_seconds(self, text: str) -> Optional[float]:
        """Google error-la sonna exact retry time-ah seconds-a maathu."""
        match = _RETRY_DELAY_RE.search(text)
        if match:
            return float(match.group(1))
        match = _RETRY_IN_RE.search(text)
        if match and any(match.groups()):
            hours = float(match.group(1) or 0)
            minutes = float(match.group(2) or 0)
            seconds = float(match.group(3) or 0)
            total = hours * 3600 + minutes * 60 + seconds
            if total > 0:
                return total
        return None

    def _set_cooldown(self, label: str, error: Exception) -> None:
        """Quota/rate-limit/invalid-model error-a cooldown-a maathu (disk-la save)."""
        text = str(error)
        lowered = text.lower()
        is_quota = (
            "429" in text
            or "resource_exhausted" in lowered
            or "quota" in lowered
            or "rate limit" in lowered
        )
        is_bad_model = (
            "404" in text
            or "not_found" in lowered
            or "not found" in lowered
            or "invalid model" in lowered
            or "unsupported model" in lowered
        )
        is_bad_key = (
            "api key not valid" in lowered
            or "api_key_invalid" in lowered
            or "invalid api key" in lowered
            or "unauthenticated" in lowered
            or "permission_denied" in lowered
            or "401" in text
            or "403" in text
        )
        is_timeout = (
            "timeout" in lowered
            or "timed out" in lowered
            or "deadline" in lowered
            or "read timed out" in lowered
        )
        if not (is_quota or is_bad_model or is_bad_key or is_timeout):
            return

        seconds = None if (is_bad_model or is_bad_key or is_timeout) else self._parse_retry_seconds(text)
        if seconds is None:
            if is_timeout:
                seconds = 10 * 60       # slow/hang - 10 min vera model use pannu
            elif is_bad_key:
                seconds = 24 * 3600      # wrong/expired key - oru naal skip (rotate pannum)
            elif is_bad_model:
                seconds = 6 * 3600       # wrong model name - 6h kalichu mattum try
            elif any(word in lowered for word in _DAY_WORDS):
                seconds = 6 * 3600       # daily quota - 6h (reset varaikkum)
            else:
                seconds = self._cooldown_seconds

        # Kammi-ya 60s, adhigam-a 24h (clock bug irundhalum safe)
        seconds = max(60.0, min(float(seconds), 24 * 3600.0))
        self._cooldown[label] = time.time() + seconds
        self._save_cooldowns()
        logger.warning(
            f"{label} -> {int(seconds // 60)} nimisham cooldown "
            f"(adhu varaikkum automatic-a skip)"
        )

    # ------------------------------------------------------------ ollama
    def is_ollama_running(self) -> bool:
        """Check if local Ollama server is active"""
        try:
            req = urllib.request.Request(f"{self.ollama_host}/api/tags", headers={"User-Agent": "RubyAI"})
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                return resp.status == 200
        except Exception:
            return False

    def _ollama_exe(self) -> Optional[Path]:
        found = shutil.which("ollama")
        if found:
            return Path(found)
        candidate = Path(os.getenv("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
        return candidate if candidate.exists() else None

    def ensure_ollama(self) -> bool:
        """Ollama run aagalaina automatic-a start pannu (offline backup ready-a irukkanum)."""
        if self.is_ollama_running():
            return True
        if os.getenv("RUBY_AUTO_OLLAMA", "1").strip() == "0":
            return False
        if self._ollama_started:
            return False

        exe = self._ollama_exe()
        if exe is None:
            logger.warning("Ollama install illa - offline backup skip")
            return False

        try:
            flags = 0
            if os.name == "nt":
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
                    subprocess, "CREATE_NEW_PROCESS_GROUP", 0
                )
            subprocess.Popen(
                [str(exe), "serve"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
                close_fds=True,
            )
            self._ollama_started = True
            logger.warning("Ollama server automatic-a start panren (offline backup)...")
        except OSError as exc:
            logger.warning(f"Ollama start panna mudiyala: {exc}")
            return False

        for _ in range(20):           # max 10 second wait
            time.sleep(0.5)
            if self.is_ollama_running():
                return True
        logger.warning("Ollama 10s-la ready aagala")
        return False

    # ------------------------------------------------------------ gemini
    def _gemini_models(self) -> List[str]:
        """Order: Flash LITE first (unga PC-la 0.6-1.4s), appuram Flash (49-90s slow-a irukku)."""
        models = [self.GEMINI_LITE, self.GEMINI_FLASH]
        for model in self.GEMINI_EXTRA:
            if model not in models:
                models.append(model)
        return models

    @staticmethod
    def _thinking_level() -> str:
        """Gemini 3.x default-a 'thinking' panradhu (slow + token waste). 'low' = fast."""
        level = (os.getenv("RUBY_GEMINI_THINKING", "low") or "").strip().lower()
        return "" if level in ("", "off", "0", "none", "false") else level

    def _call_gemini(self, model_name: str, prompt: str, system_prompt: str = SYSTEM_PROMPT,
                     api_key: str = "", max_tokens: Optional[int] = None) -> str:
        """Call Google Gemini API using google-genai SDK"""
        key = (api_key or self.gemini_key).strip()
        if not key:
            raise ValueError("GEMINI_API_KEY set pannala! .env file-la add pannunga.")

        from google import genai
        from google.genai import types

        # v1beta thevai - 'latest' alias models adhula mattum irukku.
        # retry attempts=1: quota error 10 second kathirukkaama udane fallback-ku pogum.
        # timeout: Flash 50-90s slow aagum -> 25s-la niruthi adutha model-ku povom.
        try:
            timeout_ms = int(float(os.getenv("RUBY_GEMINI_TIMEOUT_S", "25")) * 1000)
        except ValueError:
            timeout_ms = 25000
        http_options = types.HttpOptions(api_version="v1beta", timeout=timeout_ms)
        try:
            http_options = types.HttpOptions(
                api_version="v1beta",
                timeout=timeout_ms,
                retry_options=types.HttpRetryOptions(attempts=1),
            )
        except Exception:  # noqa: BLE001 - old SDK-la retry_options illa
            pass

        client = genai.Client(api_key=key, http_options=http_options)

        def make_config(use_thinking: bool):
            kwargs = {
                "system_instruction": system_prompt,
                "temperature": 0.7,
            }
            if max_tokens:
                kwargs["max_output_tokens"] = int(max_tokens)
            level = self._thinking_level()
            if use_thinking and level:
                try:
                    kwargs["thinking_config"] = types.ThinkingConfig(thinking_level=level)
                except Exception:  # noqa: BLE001 - old SDK
                    pass
            return types.GenerateContentConfig(**kwargs)

        level = self._thinking_level()
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=make_config(use_thinking=bool(level)),
            )
        except Exception as exc:  # noqa: BLE001
            # Sila model 'thinking_level' support pannaadhu (400 INVALID_ARGUMENT)
            text = str(exc).lower()
            if level and ("invalid_argument" in text or "400" in text):
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=make_config(use_thinking=False),
                )
            else:
                raise

        if response and response.text:
            return response.text.strip()
        raise RuntimeError("Gemini empty response kuduthuduchu.")

    def _call_openrouter(self, prompt: str, system_prompt: str = SYSTEM_PROMPT,
                         max_tokens: Optional[int] = None) -> str:
        """Call OpenRouter Free tier models using OpenAI SDK"""
        if not self.openrouter_key:
            raise ValueError("OPENROUTER_API_KEY set pannala! .env file-la add pannunga.")

        from openai import OpenAI
        client = OpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=self.openrouter_key,
        )

        # Free models on OpenRouter
        free_models = [
            "google/gemini-2.0-flash-exp:free",
            "meta-llama/llama-3.3-70b-instruct:free",
            "mistralai/mistral-7b-instruct:free",
            "qwen/qwen-2.5-coder-32b-instruct:free"
        ]

        last_error = None
        for model in free_models:
            try:
                logger.info(f"OpenRouter free model try panren: {model}")
                completion = client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": prompt}
                    ],
                    timeout=30.0,
                    **({"max_tokens": int(max_tokens)} if max_tokens else {}),
                )
                if completion.choices and completion.choices[0].message.content:
                    return completion.choices[0].message.content.strip()
            except Exception as e:
                last_error = e
                logger.warning(f"OpenRouter {model} error: {e}. Adutha model try panren...")
                continue

        raise RuntimeError(f"OpenRouter all free models failed: {last_error}")

    def _call_ollama(self, prompt: str, system_prompt: str = SYSTEM_PROMPT,
                     max_tokens: Optional[int] = None) -> str:
        """Call Local Ollama API (100% Free & Unlimited Offline)"""
        if not self.is_ollama_running():
            raise RuntimeError("Ollama local PC-la run aagala!")

        import requests

        logger.warning(f"Offline Local Ollama-la generate panren using {self.ollama_model}...")
        # Native /api/chat use panren: Ollama-oda OpenAI-compatible (/v1) shim
        # sila chinna models-ku empty response kudukkudhu.
        payload = {
            "model": self.ollama_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
            "stream": False,
            "options": {"temperature": 0.4, "num_predict": int(max_tokens or 400)},
        }
        response = requests.post(f"{self.ollama_host}/api/chat", json=payload, timeout=120)
        response.raise_for_status()
        content = (response.json().get("message") or {}).get("content", "").strip()
        if content:
            return content
        raise RuntimeError("Ollama empty response kuduthuduchu.")

    # -------------------------------------------------------------- ask
    def ask(self, prompt: str, system_prompt: str = SYSTEM_PROMPT,
            max_tokens: Optional[int] = None) -> Dict[str, str]:
        """
        Auto-Fallback Multi-Tier AI Query
        Ensures Ruby AI NEVER stops working.
        """
        started = time.perf_counter()
        tries = 0
        skipped: List[str] = []

        # ---- Tier 1 + 2: Google Gemini (model x key rotation) -------------
        keys = self.gemini_keys
        for model in self._gemini_models():
            for key_index, key in enumerate(keys):
                tag = self._key_tag(key)
                label = f"gemini:{model}@{tag}"
                if self._cooling(label):
                    left = self._cooldown_left(label)
                    skipped.append(f"{label} ({int(left // 60)}m)")
                    continue

                try:
                    tries += 1
                    logger.info(f"Gemini try: {model} (key {key_index + 1}/{len(keys)})")
                    response = self._call_gemini(model, prompt, system_prompt, key, max_tokens)
                    return {
                        "provider": f"Google Gemini ({model})",
                        "response": response,
                        "time": f"{time.perf_counter() - started:.2f}s",
                        "tries": str(tries),
                    }
                except Exception as exc:  # noqa: BLE001
                    self._set_cooldown(label, exc)
                    logger.warning(f"{model} key#{key_index + 1} fail: {str(exc)[:160]}")

        if skipped:
            logger.warning(f"Cooldown-la irukkum models skip: {', '.join(skipped[:6])}")

        # ---- Tier 3: OpenRouter Free Cloud Models -------------------------
        if self.openrouter_key:
            try:
                tries += 1
                logger.warning("Tier 3: OpenRouter Free Models call panren...")
                response = self._call_openrouter(prompt, system_prompt, max_tokens)
                return {
                    "provider": "OpenRouter Free Tier",
                    "response": response,
                    "time": f"{time.perf_counter() - started:.2f}s",
                    "tries": str(tries),
                }
            except Exception as e3:
                logger.warning(f"Tier 3 OpenRouter fail aayiduchu: {e3}")
        else:
            skipped.append("OpenRouter (key illa)")

        # ---- Tier 4: Local Ollama (Unlimited PC AI Backup) ----------------
        try:
            tries += 1
            if self.ensure_ollama():
                logger.warning("Tier 4: PC Local Ollama call panren...")
                response = self._call_ollama(prompt, system_prompt, max_tokens)
                return {
                    "provider": f"Local Ollama ({self.ollama_model})",
                    "response": response,
                    "time": f"{time.perf_counter() - started:.2f}s",
                    "tries": str(tries),
                }
            raise RuntimeError("Ollama server ready illa (install/model check pannunga)")
        except Exception as e4:
            logger.error(f"Tier 4 Ollama fail aayiduchu: {e4}")

        # If all fail (e.g. no internet and no Ollama installed)
        fallback_msg = (
            "Vanakkam Rubash! Ella AI providers-um limit aayiduchu.\n"
            "Automatic-a try pannadhu: Gemini Flash/Lite + backup models + OpenRouter + Ollama.\n"
            "Quick fix:\n"
            "1. `.env`-la innoru free GEMINI_API_KEY podunga (https://aistudio.google.com/app/apikey).\n"
            "   `GEMINI_API_KEY=key1,key2` nu comma pottu pala keys podalam - automatic-a rotate aagum.\n"
            "2. Ollama (`ollama run qwen2.5:1.5b`) ready-a irundha ithu ellame offline-la work aagum."
        )
        return {
            "provider": "Ruby System Emergency Fallback",
            "response": fallback_msg,
            "time": f"{time.perf_counter() - started:.2f}s",
            "tries": str(tries),
        }

    # ----------------------------------------------------------- status
    def status(self) -> str:
        """Ippo endha provider ready, endha provider cooldown-la nu kaattum."""
        lines: List[str] = []
        keys = self.gemini_keys
        lines.append(f"Gemini keys : {len(keys)}")
        for model in self._gemini_models():
            states = []
            for key_index, key in enumerate(keys):
                left = self._cooldown_left(f"gemini:{model}@{self._key_tag(key)}")
                if left <= 0:
                    states.append(f"key#{key_index + 1} READY")
                else:
                    hours, rem = divmod(int(left), 3600)
                    states.append(f"key#{key_index + 1} cool {hours}h{rem // 60:02d}m")
            lines.append(f"  {model:<26} : {', '.join(states) if states else 'KEY ILLA'}")
        lines.append(f"OpenRouter  : {'READY' if self.openrouter_key else 'KEY ILLA'}")
        ollama_state = "RUNNING" if self.is_ollama_running() else "STOPPED (auto start aagum)"
        lines.append(f"Ollama      : {ollama_state} ({self.ollama_model})")
        return "\n".join(lines)


if __name__ == "__main__":
    print("Testing Ruby AI Auto-Fallback Engine...")
    engine = RubyAIEngine()
    print(engine.status())
    result = engine.ask("Vanakkam Ruby! Nee ready-ah irukiya?")
    print(f"\n[Source: {result['provider']}]  ({result.get('time', '?')}, tries={result.get('tries', '?')})")
    print(result["response"])
