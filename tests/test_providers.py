"""Wire formats and error classification."""
import json
from baton.providers import ProviderConfig, build_request, parse_event, classify_http


def test_classify_http():
    assert classify_http(401, "") == "auth"
    assert classify_http(402, "") == "quota"
    assert classify_http(429, '{"error":{"code":"insufficient_quota"}}') == "quota"
    assert classify_http(429, "slow down") == "rate"
    assert classify_http(400, "maximum context length is 8192 tokens") == "context"
    assert classify_http(503, "") == "error"


def test_openai_events():
    assert parse_event("openai", json.dumps({"choices": [{"delta": {"content": "Hi"}, "finish_reason": None}]})) == ("Hi", None)
    assert parse_event("openai", json.dumps({"choices": [{"delta": {}, "finish_reason": "length"}]}))[1] == "length"
    assert parse_event("openai", "[DONE]") == ("", "done")


def test_anthropic_events():
    assert parse_event("anthropic", json.dumps({"type": "content_block_delta", "delta": {"text": "x"}})) == ("x", None)
    assert parse_event("anthropic", json.dumps({"type": "message_delta", "delta": {"stop_reason": "max_tokens"}}))[1] == "length"
    assert parse_event("anthropic", json.dumps({"type": "error", "error": {"type": "rate_limit_error"}}))[1] == "rate"


def test_gemini_events():
    ev = {"candidates": [{"content": {"parts": [{"text": "a"}, {"text": "b"}]}, "finishReason": "MAX_TOKENS"}]}
    assert parse_event("gemini", json.dumps(ev)) == ("ab", "length")


def test_anthropic_prefill_strips_trailing_space():
    cfg = ProviderConfig("c", "anthropic", "https://api.anthropic.com", "m", "k")
    url, body, hdr = build_request(cfg, "sys", [{"role": "user", "content": "q"}, {"role": "assistant", "content": "partial "}])
    assert url.endswith("/v1/messages") and body["messages"][-1]["content"] == "partial" and cfg.prefill
    assert hdr["x-api-key"] == "k"


def test_gemini_request_shape():
    cfg = ProviderConfig("g", "gemini", "https://generativelanguage.googleapis.com", "gemini-2.5-flash", "k")
    url, body, _ = build_request(cfg, "sys", [{"role": "assistant", "content": "x"}])
    assert ":streamGenerateContent?alt=sse" in url and body["contents"][0]["role"] == "model"
