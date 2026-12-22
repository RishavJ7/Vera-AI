"""Step 3: Provider-agnostic LLM client with temperature=0 and input-hash cache."""

from __future__ import annotations

import hashlib
import json
import threading
import urllib.error
import urllib.request
from typing import Any

import config

_CACHE_LOCK = threading.RLock()
_RESPONSE_CACHE: dict[str, str] = {}


def cache_key_for(
    provider: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
) -> str:
    raw = json.dumps(
        {
            "provider": provider,
            "model": model,
            "system": system_prompt,
            "user": user_prompt,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def clear_cache() -> None:
    with _CACHE_LOCK:
        _RESPONSE_CACHE.clear()


def _http_post_json(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout: float,
) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _call_provider(
    provider: str,
    model: str,
    api_key: str,
    system_prompt: str,
    user_prompt: str,
    timeout: float,
) -> str:
    if provider == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        gen_cfg: dict[str, Any] = {
            "temperature": 0,
            "maxOutputTokens": 600,
            "responseMimeType": "application/json",
            "responseSchema": {
                "type": "OBJECT",
                "properties": {
                    "body": {"type": "STRING"},
                    "cta": {"type": "STRING"},
                    "rationale": {"type": "STRING"},
                },
                "required": ["body", "cta", "rationale"],
            },
        }
        if any(tag in model.lower() for tag in ("gemini-4-", "gemini-2.5-")):
            gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}
        body: dict[str, Any] = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"parts": [{"text": user_prompt}]}],
            "generationConfig": gen_cfg,
        }
        data = _http_post_json(url, body, {"Content-Type": "application/json"}, timeout)
        candidates = data.get("candidates") or []
        parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
        # Skip thinking parts if any; join text parts.
        texts = [p.get("text", "") for p in parts if not p.get("thought") and p.get("text")]
        if not texts and parts:
            texts = [p.get("text", "") for p in parts if p.get("text")]
        return "\n".join(texts).strip()

    if provider in ("openai", "deepseek", "groq", "openrouter"):
        endpoints = {
            "openai": "https://api.openai.com/v1/chat/completions",
            "deepseek": "https://api.deepseek.com/v1/chat/completions",
            "groq": "https://api.groq.com/openai/v1/chat/completions",
            "openrouter": "https://openrouter.ai/api/v1/chat/completions",
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        if provider == "openrouter":
            headers["HTTP-Referer"] = "https://magicpin.com"
        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0,
            "max_tokens": 700,
        }
        data = _http_post_json(endpoints[provider], body, headers, timeout)
        return (data["choices"][0]["message"]["content"] or "").strip()

    if provider == "anthropic":
        body = {
            "model": model,
            "max_tokens": 700,
            "temperature": 0,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        data = _http_post_json(
            "https://api.anthropic.com/v1/messages",
            body,
            {
                "x-api-key": api_key,
                "Content-Type": "application/json",
                "anthropic-version": "2023-06-01",
            },
            timeout,
        )
        return (data["content"][0]["text"] or "").strip()

    if provider == "ollama":
        body = {
            "model": model,
            "prompt": f"{system_prompt}\n\n{user_prompt}",
            "stream": False,
            "options": {"temperature": 0},
        }
        data = _http_post_json(
            f"{config.OLLAMA_URL.rstrip('/')}/api/generate",
            body,
            {"Content-Type": "application/json"},
            timeout,
        )
        return (data.get("response") or "").strip()

    raise ValueError(f"Unsupported LLM_PROVIDER: {provider!r}")


def complete_cached(
    system_prompt: str,
    user_prompt: str,
    *,
    timeout: float | None = None,
    use_cache: bool = True,
) -> str | None:
    """Call configured LLM at temperature=0 with hash caching. Returns None if disabled/unavailable."""
    if not config.LLM_ENABLED:
        return None
    provider = config.LLM_PROVIDER
    model = config.LLM_MODEL
    api_key = config.LLM_API_KEY
    if provider != "ollama" and not api_key:
        return None
    if not model:
        return None

    key = cache_key_for(provider, model, system_prompt, user_prompt)
    if use_cache:
        with _CACHE_LOCK:
            cached = _RESPONSE_CACHE.get(key)
            if cached is not None:
                return cached

    raw = _call_provider(
        provider=provider,
        model=model,
        api_key=api_key,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        timeout=timeout if timeout is not None else config.LLM_TIMEOUT_SECONDS,
    )
    if raw and use_cache:
        with _CACHE_LOCK:
            _RESPONSE_CACHE[key] = raw
    return raw
