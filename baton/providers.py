"""Streaming adapters for three wire formats, which between them cover practically every LLM API:

  openai     POST {base}/chat/completions, SSE `data: {choices:[{delta:{content}}]}` — OpenAI, Groq,
             OpenRouter, Together, Fireworks, DeepSeek, Mistral, xAI, Cerebras, Perplexity, GitHub
             Models, Ollama, LM Studio, llama.cpp server, vLLM ... (any OpenAI-compatible endpoint)
  anthropic  POST {base}/v1/messages, SSE `content_block_delta` events — Claude
  gemini     POST {base}/v1beta/models/{model}:streamGenerateContent?alt=sse — Gemini

So the number of usable models is open-ended: a provider is just (format, base URL, model, key).

Every stream ends with an End(status, detail). The relay only cares about the status:
  done     the model finished its answer
  length   the model hit its output-token cap            -> continue elsewhere
  quota    out of credits / free-tier quota (402, 429 insufficient_quota, RESOURCE_EXHAUSTED)
  rate     rate limited (429)                             -> continue elsewhere, retry later
  cut      the connection broke in the middle of the stream
  error    5xx / overloaded / malformed stream
  auth     401 / 403: wrong key                           -> skip this provider for good
  context  the request is too long for this model         -> skip this provider for this request
"""
import json
import re
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field


@dataclass
class End:
    status: str
    detail: str = ""
    retry_after: float = 0.0


@dataclass
class ProviderConfig:
    name: str
    format: str                      # openai | anthropic | gemini
    base_url: str
    model: str
    key: str = ""
    max_tokens: int = 2048
    prefill: bool = None             # can continue a partial assistant turn natively
    extra_headers: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.prefill is None:
            self.prefill = self.format == "anthropic"


PRESETS = {
    # name: (format, base_url, default model) — models change; the user picks in settings
    "Groq": ("openai", "https://api.groq.com/openai/v1", "llama-3.3-70b-versatile"),
    "Gemini": ("gemini", "https://generativelanguage.googleapis.com", "gemini-2.5-flash"),
    "OpenRouter": ("openai", "https://openrouter.ai/api/v1", "meta-llama/llama-3.3-70b-instruct:free"),
    "Claude": ("anthropic", "https://api.anthropic.com", "claude-haiku-5-5"),
    "OpenAI": ("openai", "https://api.openai.com/v1", "gpt-4o-mini"),
    "Mistral": ("openai", "https://api.mistral.ai/v1", "mistral-small-latest"),
    "DeepSeek": ("openai", "https://api.deepseek.com/v1", "deepseek-chat"),
    "Cerebras": ("openai", "https://api.cerebras.ai/v1", "llama-3.3-70b"),
    "GitHub Models": ("openai", "https://models.github.ai/inference", "openai/gpt-4o-mini"),
    "Ollama (LAN)": ("openai", "http://192.168.1.10:11434/v1", "llama3.2:3b"),
}

_QUOTA = re.compile(r"insufficient_quota|quota|resource_exhausted|credit|billing|exceeded your|out of tokens", re.I)
_CONTEXT = re.compile(r"context.{0,20}(length|window)|too (long|many tokens)|maximum context", re.I)


def classify_http(code, body):
    if code in (401, 403):
        return "auth"
    if code == 402 or (code == 429 and _QUOTA.search(body or "")):
        return "quota"
    if code == 429:
        return "rate"
    if code == 400 and _CONTEXT.search(body or ""):
        return "context"
    if code == 413:
        return "context"
    if code >= 500:
        return "error"
    return "error"


def build_request(cfg, system, messages):
    """messages: [{role: user|assistant, content}], where the last one may be a partial assistant
    turn that a prefill-capable API continues natively."""
    f = cfg.format
    if f == "openai":
        msgs = ([{"role": "system", "content": system}] if system else []) + messages
        body = {"model": cfg.model, "messages": msgs, "stream": True, "max_tokens": cfg.max_tokens}
        hdr = {"authorization": f"Bearer {cfg.key}"} if cfg.key else {}
        return f"{cfg.base_url.rstrip('/')}/chat/completions", body, hdr
    if f == "anthropic":
        msgs = [dict(m) for m in messages]
        if msgs and msgs[-1]["role"] == "assistant":
            msgs[-1]["content"] = msgs[-1]["content"].rstrip()        # the API rejects trailing whitespace
        body = {"model": cfg.model, "max_tokens": cfg.max_tokens, "stream": True, "messages": msgs}
        if system:
            body["system"] = system
        hdr = {"x-api-key": cfg.key, "anthropic-version": "2023-06-01"}
        return f"{cfg.base_url.rstrip('/')}/v1/messages", body, hdr
    if f == "gemini":
        contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]} for m in messages]
        body = {"contents": contents, "generationConfig": {"maxOutputTokens": cfg.max_tokens}}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        url = f"{cfg.base_url.rstrip('/')}/v1beta/models/{cfg.model}:streamGenerateContent?alt=sse"
        return url, body, {"x-goog-api-key": cfg.key}
    raise ValueError(f"unknown format {f}")


def parse_event(fmt, data):
    """One SSE data payload -> (text, finish) where finish is None or a status string."""
    if data.strip() == "[DONE]":
        return "", "done"
    try:
        j = json.loads(data)
    except json.JSONDecodeError:
        return "", None
    if "error" in j and fmt != "anthropic":
        msg = json.dumps(j["error"])
        return "", "quota" if _QUOTA.search(msg) else ("rate" if "rate" in msg.lower() else "error")
    if fmt == "openai":
        ch = (j.get("choices") or [{}])[0]
        txt = (ch.get("delta") or {}).get("content") or ""
        fr = ch.get("finish_reason")
        return txt, {"stop": "done", "length": "length", None: None}.get(fr, "done" if fr else None)
    if fmt == "anthropic":
        t = j.get("type")
        if t == "content_block_delta":
            return (j.get("delta") or {}).get("text", ""), None
        if t == "message_delta":
            sr = (j.get("delta") or {}).get("stop_reason")
            return "", {"end_turn": "done", "stop_sequence": "done", "max_tokens": "length"}.get(sr, None)
        if t == "message_stop":
            return "", "done"
        if t == "error":
            e = json.dumps(j.get("error"))
            return "", "rate" if "rate_limit" in e else ("quota" if _QUOTA.search(e) else "error")
        return "", None
    if fmt == "gemini":
        c = (j.get("candidates") or [{}])[0]
        txt = "".join(p.get("text", "") for p in (c.get("content") or {}).get("parts", []))
        fr = c.get("finishReason")
        return txt, {"STOP": "done", "MAX_TOKENS": "length", None: None}.get(fr, "error" if fr else None)
    return "", None


class HTTPProvider:
    """Real network provider (used by the PC server; the ESP32 does the same in C++)."""

    def __init__(self, cfg, timeout=30.0):
        self.cfg, self.timeout = cfg, timeout
        self.name = cfg.name
        self.prefill = cfg.prefill

    def stream(self, system, messages):
        url, body, hdr = build_request(self.cfg, system, messages)
        req = urllib.request.Request(url, json.dumps(body).encode(), method="POST",
                                     headers={"content-type": "application/json", "accept": "text/event-stream",
                                              **hdr, **self.cfg.extra_headers})
        try:
            r = urllib.request.urlopen(req, timeout=self.timeout)
        except urllib.error.HTTPError as e:
            txt = e.read().decode(errors="replace")[:500]
            ra = float(e.headers.get("retry-after") or 0) if e.headers else 0
            yield End(classify_http(e.code, txt), f"HTTP {e.code} {txt[:160]}", ra)
            return
        except (urllib.error.URLError, socket.timeout, OSError) as e:
            yield End("cut", f"connect: {e}")
            return
        fin = None
        try:
            for raw in r:
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if not line.startswith("data:"):
                    continue
                txt, f = parse_event(self.cfg.format, line[5:].strip())
                if txt:
                    yield txt
                if f:
                    fin = f
                    if f != "done" or self.cfg.format != "anthropic":
                        break
        except (socket.timeout, OSError, ValueError) as e:
            yield End("cut", f"stream: {e}")
            return
        finally:
            try:
                r.close()
            except Exception:
                pass
        yield End(fin or "cut", "" if fin else "stream ended without a finish reason")
