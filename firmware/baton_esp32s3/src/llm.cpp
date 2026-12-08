// Streaming adapters for the three wire formats (same behaviour as baton/providers.py).
#include "llm.h"
#include "net.h"
#include "config.h"
#include <ArduinoJson.h>

static bool has(const String& lowerBody, const char* w) { return lowerBody.indexOf(w) >= 0; }

static bool looksQuota(String s) {
  s.toLowerCase();
  return has(s, "insufficient_quota") || has(s, "quota") || has(s, "resource_exhausted") || has(s, "credit") ||
         has(s, "billing") || has(s, "exceeded your") || has(s, "out of tokens");
}

static String classifyHttp(int code, String body) {
  body.toLowerCase();
  if (code == 401 || code == 403) return "auth";
  if (code == 402 || (code == 429 && looksQuota(body))) return "quota";
  if (code == 429) return "rate";
  if (code == 413) return "context";
  if (code == 400 && (has(body, "context") || has(body, "too long") || has(body, "too many tokens") || has(body, "maximum context")))
    return "context";
  return "error";
}

static String trimRight(const String& s) { int e = s.length(); while (e > 0 && isspace((unsigned char)s[e - 1])) e--; return s.substring(0, e); }

static void buildRequest(const Provider& p, const String& system, const std::vector<Msg>& msgs,
                         String& url, String& headers, String& body) {
  JsonDocument d;
  String base = p.baseUrl;
  while (base.endsWith("/")) base.remove(base.length() - 1);
  if (p.format == "anthropic") {
    url = base + "/v1/messages";
    d["model"] = p.model; d["max_tokens"] = 2048; d["stream"] = true;
    if (system.length()) d["system"] = system;
    JsonArray a = d["messages"].to<JsonArray>();
    for (size_t i = 0; i < msgs.size(); i++) {
      JsonObject o = a.add<JsonObject>();
      o["role"] = msgs[i].role;
      bool last = i + 1 == msgs.size();
      o["content"] = (last && msgs[i].role == "assistant") ? trimRight(msgs[i].content) : msgs[i].content;
    }
    headers = "x-api-key: " + p.key + "\r\nanthropic-version: 2023-06-01\r\n";
  } else if (p.format == "gemini") {
    url = base + "/v1beta/models/" + p.model + ":streamGenerateContent?alt=sse";
    JsonArray a = d["contents"].to<JsonArray>();
    for (auto& m : msgs) {
      JsonObject o = a.add<JsonObject>();
      o["role"] = m.role == "assistant" ? "model" : "user";
      o["parts"][0]["text"] = m.content;
    }
    d["generationConfig"]["maxOutputTokens"] = 2048;
    if (system.length()) d["systemInstruction"]["parts"][0]["text"] = system;
    headers = "x-goog-api-key: " + p.key + "\r\n";
  } else {
    url = base + "/chat/completions";
    d["model"] = p.model; d["stream"] = true; d["max_tokens"] = 2048;
    JsonArray a = d["messages"].to<JsonArray>();
    if (system.length()) { JsonObject o = a.add<JsonObject>(); o["role"] = "system"; o["content"] = system; }
    for (auto& m : msgs) { JsonObject o = a.add<JsonObject>(); o["role"] = m.role; o["content"] = m.content; }
    headers = p.key.length() ? "Authorization: Bearer " + p.key + "\r\n" : "";
  }
  headers += "Content-Type: application/json\r\nAccept: text/event-stream\r\n";
  serializeJson(d, body);
}

// one SSE data payload -> text (appended to `txt`) and a finish status ("" if none yet)
static String parseEvent(const String& fmt, const String& data, String& txt) {
  if (data == "[DONE]") return "done";
  JsonDocument j;
  if (deserializeJson(j, data)) return "";
  if (!j["error"].isNull() && fmt != "anthropic") {
    String e; serializeJson(j["error"], e);
    String el = e; el.toLowerCase();
    return looksQuota(e) ? "quota" : (el.indexOf("rate") >= 0 ? "rate" : "error");
  }
  if (fmt == "openai") {
    JsonObject ch = j["choices"][0];
    const char* t = ch["delta"]["content"] | "";
    txt += t;
    const char* fr = ch["finish_reason"] | (const char*)nullptr;
    if (!fr) return "";
    return strcmp(fr, "length") == 0 ? "length" : "done";
  }
  if (fmt == "anthropic") {
    String t = j["type"] | "";
    if (t == "content_block_delta") { txt += (const char*)(j["delta"]["text"] | ""); return ""; }
    if (t == "message_delta") {
      String sr = j["delta"]["stop_reason"] | "";
      if (sr == "end_turn" || sr == "stop_sequence") return "done";
      if (sr == "max_tokens") return "length";
      return "";
    }
    if (t == "message_stop") return "done";
    if (t == "error") {
      String e; serializeJson(j["error"], e);
      return e.indexOf("rate_limit") >= 0 ? "rate" : (looksQuota(e) ? "quota" : "error");
    }
    return "";
  }
  // gemini
  JsonObject c = j["candidates"][0];
  for (JsonObject part : c["content"]["parts"].as<JsonArray>()) txt += (const char*)(part["text"] | "");
  const char* fr = c["finishReason"] | (const char*)nullptr;
  if (!fr) return "";
  if (!strcmp(fr, "STOP")) return "done";
  if (!strcmp(fr, "MAX_TOKENS")) return "length";
  return "error";
}

End llmStream(const Provider& p, const String& system, const std::vector<Msg>& msgs,
              const std::function<bool(const String&)>& onText) {
  String url, headers, body;
  buildRequest(p, system, msgs, url, headers, body);
  HttpStream h;
  if (!h.begin("POST", url, headers, body, BATON_HTTP_TIMEOUT_MS)) { h.stop(); return {"cut", "connect: " + h.error}; }
  body = String();
  if (h.status != 200) {
    String err = h.readAll(600);
    h.stop();
    return {classifyHttp(h.status, err), "HTTP " + String(h.status) + " " + err.substring(0, 160)};
  }
  String line, fin;
  while (true) {
    int r = h.readLine(line);
    if (r < 0) { h.stop(); return {"cut", "stream broke"}; }
    if (r == 0) break;
    if (!line.startsWith("data:")) continue;
    String data = line.substring(5);
    data.trim();
    String txt;
    String f = parseEvent(p.format, data, txt);
    if (txt.length() && !onText(txt)) { h.stop(); return {"cancel", "client left"}; }
    if (f.length()) {
      fin = f;
      if (f != "done" || p.format != "anthropic") break;
    }
  }
  h.stop();
  if (!fin.length()) return {"cut", "stream ended without a finish reason"};
  return {fin, ""};
}
