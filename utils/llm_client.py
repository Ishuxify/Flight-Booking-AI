"""
LLM Client — provider-agnostic wrapper with retries & timeouts.
Set LLM_PROVIDER in .env:
  gemini  → Google Gemini 2.0 Flash (FREE)
  groq    → Groq Llama 3 (FREE, auto-retries on timeout)
  openai  → OpenAI GPT-4o (paid)
"""

import os
import json
import re
import time
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from typing import Callable

PROVIDER = os.getenv("LLM_PROVIDER", "gemini").lower().strip()


# ── Retry decorator ───────────────────────────────────────────────────────────
# BUG FIX #2: Original code imported 'openai' and 'groq' inside llm_retry(),
# which runs at *decoration time* (module load), crashing if those packages
# aren't installed. Now uses only built-in exceptions — provider imports stay
# inside their own functions where they belong.
def llm_retry(max_attempts: int = 3) -> Callable:
    """Retry on timeout/connect errors only."""
    def decorator(func: Callable) -> Callable:
        return retry(
            stop=stop_after_attempt(max_attempts),
            wait=wait_exponential(multiplier=1, min=2, max=10),
            retry=retry_if_exception_type((ConnectionError, TimeoutError, OSError)),
            reraise=True
        )(func)
    return decorator


# ── Gemini (google-genai SDK) ─────────────────────────────────────────────────
def _gemini_chat(system: str, messages: list, temperature: float, max_tokens: int, json_mode: bool) -> str:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=os.getenv("GEMINI_API_KEY", ""))

    history = []
    for m in messages[:-1]:
        role = "user" if m["role"] == "user" else "model"
        history.append(types.Content(role=role, parts=[types.Part(text=m["content"])]))

    last_msg = messages[-1]["content"] if messages else ""

    config = types.GenerateContentConfig(
        system_instruction=system,
        temperature=temperature,
        max_output_tokens=max_tokens,
        response_mime_type="application/json" if json_mode else "text/plain",
    )

    response = client.models.generate_content(
        model="gemini-2.0-flash",
        contents=history + [types.Content(role="user", parts=[types.Part(text=last_msg)])],
        config=config,
    )
    return response.text.strip()


# ── Groq ──────────────────────────────────────────────────────────────────────
@llm_retry(max_attempts=3)
def _groq_chat(system: str, messages: list, temperature: float, max_tokens: int, json_mode: bool) -> str:
    from groq import Groq
    client = Groq(api_key=os.getenv("GROQ_API_KEY", ""), timeout=25.0)
    msgs   = [{"role": "system", "content": system}] + messages
    kwargs = dict(
        model="llama-3.3-70b-versatile",
        messages=msgs,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    resp = client.chat.completions.create(**kwargs)
    return resp.choices[0].message.content.strip()


# ── OpenAI ────────────────────────────────────────────────────────────────────
@llm_retry(max_attempts=3)
def _openai_chat(system: str, messages: list, temperature: float, max_tokens: int, json_mode: bool) -> str:
    from openai import OpenAI   # lazy — only imported when provider=openai
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY", ""), timeout=25.0)
    msgs   = [{"role": "system", "content": system}] + messages
    kwargs = dict(
        model="gpt-4o",
        messages=msgs,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    resp = client.chat.completions.create(**kwargs)
    return resp.choices[0].message.content.strip()


# ── Public API ────────────────────────────────────────────────────────────────
def chat(system: str, messages: list, temperature: float = 0.7,
         max_tokens: int = 500, json_mode: bool = False) -> str:
    try:
        if PROVIDER == "gemini":
            return _gemini_chat(system, messages, temperature, max_tokens, json_mode)
        elif PROVIDER == "groq":
            return _groq_chat(system, messages, temperature, max_tokens, json_mode)
        else:
            return _openai_chat(system, messages, temperature, max_tokens, json_mode)
    except Exception as exc:
        raise RuntimeError(f"[{PROVIDER.upper()}] LLM call failed after retries: {exc}") from exc


# BUG FIX #1: chat_json was imported by intent_agent.py and conversation_agent.py
# but was never defined in the original file, causing ImportError on startup.
def chat_json(system: str, messages: list, temperature: float = 0.0) -> dict:
    """Convenience wrapper — always requests JSON mode and parses the response."""
    raw   = chat(system, messages, temperature=temperature, max_tokens=1000, json_mode=True)
    clean = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
    return json.loads(clean)