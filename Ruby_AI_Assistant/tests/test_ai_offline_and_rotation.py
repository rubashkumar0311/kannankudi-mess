"""
Ruby AI - zero-cost routing tests (network illa, quota selavu illa).

Run:
    python -X utf8 -m pytest tests/test_ai_offline_and_rotation.py -q
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import ruby_ai_engine as engine_mod  # noqa: E402
import ruby_assistant as ra  # noqa: E402


# --------------------------------------------------------------------------- #
# 1. Multi-key rotation
# --------------------------------------------------------------------------- #
@pytest.fixture()
def engine(tmp_path, monkeypatch):
    monkeypatch.setattr(engine_mod, "COOLDOWN_FILE", tmp_path / "cooldowns.json")
    monkeypatch.setenv("GEMINI_API_KEY", "key-one,key-two")
    eng = engine_mod.RubyAIEngine()
    eng.gemini_keys = ["key-one", "key-two"]
    eng.gemini_key = "key-one"
    eng.openrouter_key = ""
    return eng


def test_parse_comma_keys(monkeypatch, tmp_path):
    monkeypatch.setattr(engine_mod, "COOLDOWN_FILE", tmp_path / "c.json")
    monkeypatch.setenv("GEMINI_API_KEY", "a,b")
    monkeypatch.setenv("GEMINI_API_KEY_2", "c")
    eng = engine_mod.RubyAIEngine()
    assert eng.gemini_keys == ["a", "b", "c"]


def test_quota_key1_rotates_to_key2(engine, monkeypatch):
    calls = []

    def fake_call(model, prompt, system_prompt, api_key="", max_tokens=None):
        calls.append(api_key)
        if api_key == "key-one":
            raise RuntimeError(
                "429 RESOURCE_EXHAUSTED. quota exceeded. Please retry in 2h10m5s."
            )
        return "Vanakkam Rubash, ready."

    monkeypatch.setattr(engine, "_call_gemini", fake_call)
    result = engine.ask("hi")
    assert result["response"] == "Vanakkam Rubash, ready."
    assert calls == ["key-one", "key-two"]
    assert result["tries"] == "2"


def test_cooled_key_is_skipped_next_time(engine, monkeypatch):
    calls = []

    def fake_call(model, prompt, system_prompt, api_key="", max_tokens=None):
        calls.append(api_key)
        if api_key == "key-one":
            raise RuntimeError("429 RESOURCE_EXHAUSTED")
        return "ok"

    monkeypatch.setattr(engine, "_call_gemini", fake_call)
    engine.ask("hi")
    calls.clear()

    result = engine.ask("hi again")
    # key-one cooled -> straight-a key-two (tries 1)
    assert calls == ["key-two"]
    assert result["tries"] == "1"


def test_retry_time_is_parsed(engine):
    engine._set_cooldown("gemini:m@abc", RuntimeError("429 RESOURCE_EXHAUSTED retry in 6h33m14s"))
    left = engine._cooldown_left("gemini:m@abc")
    assert 23000 < left <= 23600


def test_bad_key_cools_24h(engine):
    engine._set_cooldown(
        "gemini:m@bad", RuntimeError("400 INVALID_ARGUMENT: API key not valid. Please pass a valid API key.")
    )
    left = engine._cooldown_left("gemini:m@bad")
    assert left > 23 * 3600


def test_plain_error_does_not_cool(engine):
    engine._set_cooldown("gemini:m@x", RuntimeError("connection reset by peer"))
    assert engine._cooling("gemini:m@x") is False


def test_timeout_cools_10min(engine):
    engine._set_cooldown("gemini:m@slow", RuntimeError("request timed out"))
    left = engine._cooldown_left("gemini:m@slow")
    assert 500 < left <= 600


# --------------------------------------------------------------------------- #
# 2. Offline (0 token) replies
# --------------------------------------------------------------------------- #
@pytest.fixture()
def assistant():
    return ra.RubyAssistant.__new__(ra.RubyAssistant)


@pytest.mark.parametrize(
    "text",
    [
        "time enna",
        "enna neram",
        "date",
        "thethi enna",
        "vanakkam",
        "hi",
        "nandri",
        "pc status",
        "ram",
        "battery",
        "market open ah",
        "paper bot status",
        "bot status",
    ],
)
def test_offline_reply_answers_locally(assistant, text):
    reply = assistant._offline_reply(text)
    assert reply, f"{text!r} ku local reply illa"


@pytest.mark.parametrize(
    "text",
    [
        "strategy backtest eppadi panradhu",
        "python la lambda function explain pannu",
        "nifty next week eppadi pogum",
    ],
)
def test_real_questions_go_to_ai(assistant, text):
    assert assistant._offline_reply(text) is None


def test_paper_bot_reads_local_state(assistant):
    reply = assistant._paper_bot_text()
    assert "Strategy B" in reply and "Strategy C" in reply
