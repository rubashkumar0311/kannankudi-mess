"""Quick sanity test for the local Ollama fallback model (Tier 4)."""

from __future__ import annotations

import time

import requests

URL = "http://localhost:11434/api/chat"
MODEL = "qwen2.5:1.5b"

TESTS = [
    ("math", "What is 2+2? Reply with just the number.", 30),
    ("capital", "Name the capital of India. One word answer.", 30),
    ("tanglish", "Reply in Tanglish in one line: how are you?", 60),
]


def main() -> int:
    for label, question, num_predict in TESTS:
        started = time.time()
        try:
            response = requests.post(
                URL,
                json={
                    "model": MODEL,
                    "messages": [{"role": "user", "content": question}],
                    "stream": False,
                    "options": {"temperature": 0.2, "num_predict": num_predict},
                },
                timeout=120,
            )
            elapsed = time.time() - started
            content = response.json()["message"]["content"]
            print(f"[{label}] {elapsed:.1f}s -> {content!r}")
        except Exception as exc:  # noqa: BLE001
            print(f"[{label}] FAILED: {exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
