"""LLM access: an OpenAI-compatible client (vLLM, Ollama, LlamaFactory, hosted APIs) with a content-addressed cache, and a deterministic mock.

The cache key is the exact request (model, messages, temperature, max_tokens, purpose); `track_key` is NOT part of it by default, so identical
prompts (e.g. the same context shown in two conditions) are answered once and identically.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path


class ChatClient:
    model_id = "base"

    def chat(self, messages, *, purpose: str = "answer", track_key: str = "") -> str:
        raise NotImplementedError


class OpenAICompat(ChatClient):
    def __init__(self, base_url: str, model: str, cache_dir: str, api_key: str = "EMPTY", temperature: float = 0.0, max_tokens: int = 64,
                 timeout: int = 180, retries: int = 3, key_includes_track: bool = False):
        self.base, self.model_id, self.key, self.t, self.mt = base_url.rstrip("/"), model, api_key, temperature, max_tokens
        self.timeout, self.retries, self.track = timeout, retries, key_includes_track
        self.cache = Path(cache_dir); self.cache.mkdir(parents=True, exist_ok=True)

    def _path(self, payload, purpose, track_key):
        d = dict(payload, purpose=purpose, **({"track_key": track_key} if self.track else {}))
        h = hashlib.sha256(json.dumps(d, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        return self.cache / purpose / h[:2] / f"{h}.json"

    def chat(self, messages, *, purpose="answer", track_key=""):
        import requests
        payload = {"model": self.model_id, "messages": messages, "temperature": self.t, "max_tokens": self.mt}
        p = self._path(payload, purpose, track_key)
        if p.exists():
            return json.load(open(p, encoding="utf-8"))["text"]
        err = None
        for k in range(self.retries):
            try:
                r = requests.post(f"{self.base}/chat/completions", headers={"Authorization": f"Bearer {self.key}"}, json=payload, timeout=self.timeout)
                r.raise_for_status()
                text = r.json()["choices"][0]["message"]["content"].strip()
                p.parent.mkdir(parents=True, exist_ok=True)
                json.dump({"text": text, "model": self.model_id, "created_at": time.time()}, open(p, "w", encoding="utf-8"))
                return text
            except Exception as e:
                err = e; time.sleep(2 ** k)
        raise RuntimeError(f"LLM call failed after {self.retries} attempts: {err}")


class MockLLM(ChatClient):
    """Deterministic stand-in for tests and dry runs: answers with the object of the best INFERRED fact of the context, else UNKNOWN."""
    model_id = "mock"

    def __init__(self):
        self.calls = 0

    def chat(self, messages, *, purpose="answer", track_key=""):
        self.calls += 1
        text = messages[-1]["content"]
        for line in text.split("CONTEXT:")[-1].splitlines():
            parts = [p.strip() for p in line.split(" | ")]
            if len(parts) >= 4 and parts[0].startswith("INFERRED"):
                return parts[-1] if parts[-1] and not parts[-1].startswith(("CONSTRAINT_STATUS", "OWA")) else parts[3]
        return "UNKNOWN"
