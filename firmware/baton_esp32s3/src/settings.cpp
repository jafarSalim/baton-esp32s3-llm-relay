// Settings live in NVS as one JSON blob. Keys never leave the board: /api/state only says
// whether a key is set, and an empty key field in /api/settings keeps the stored one.
#include "settings.h"
#include <Preferences.h>
#include <ArduinoJson.h>
#include <memory>

Settings settings;
static Preferences prefs;

struct Preset { const char* name; const char* format; const char* base; const char* model; };
static const Preset PRESETS[] = {
  {"Groq", "openai", "https://api.groq.com/openai/v1", "llama-3.3-70b-versatile"},
  {"Gemini", "gemini", "https://generativelanguage.googleapis.com", "gemini-2.5-flash"},
  {"OpenRouter", "openai", "https://openrouter.ai/api/v1", "meta-llama/llama-3.3-70b-instruct:free"},
  {"Claude", "anthropic", "https://api.anthropic.com", "claude-haiku-5-5"},
  {"OpenAI", "openai", "https://api.openai.com/v1", "gpt-4o-mini"},
  {"Mistral", "openai", "https://api.mistral.ai/v1", "mistral-small-latest"},
  {"DeepSeek", "openai", "https://api.deepseek.com/v1", "deepseek-chat"},
  {"Cerebras", "openai", "https://api.cerebras.ai/v1", "llama-3.3-70b"},
  {"GitHub Models", "openai", "https://models.github.ai/inference", "openai/gpt-4o-mini"},
  {"Ollama (LAN)", "openai", "http://192.168.1.10:11434/v1", "llama3.2:3b"},
};

static void fromJson(JsonDocument& d) {
  settings.providers.clear();
  for (JsonObject p : d["providers"].as<JsonArray>()) {
    Provider v;
    v.name = p["name"] | ""; v.format = p["format"] | "openai"; v.baseUrl = p["base_url"] | "";
    v.model = p["model"] | ""; v.key = p["key"] | ""; v.enabled = p["enabled"] | true;
    settings.providers.push_back(v);
  }
  settings.searchKind = d["search"]["kind"] | "google";
  settings.searchKey = d["search"]["key"] | "";
  settings.searchExtra = d["search"]["extra"] | "";
  settings.strategy = d["strategy"] | "baton";
  settings.wifiSsid = d["wifi"]["ssid"] | "";
  settings.wifiPass = d["wifi"]["pass"] | "";
}

void settingsLoad() {
  prefs.begin("baton", true);
  size_t n = prefs.getBytesLength("cfg");
  if (n) {
    std::unique_ptr<char[]> buf(new char[n + 1]);
    prefs.getBytes("cfg", buf.get(), n); buf[n] = 0;
    JsonDocument d;
    if (!deserializeJson(d, buf.get())) fromJson(d);
  }
  prefs.end();
}

void settingsSave() {
  JsonDocument d;
  JsonArray a = d["providers"].to<JsonArray>();
  for (auto& p : settings.providers) {
    JsonObject o = a.add<JsonObject>();
    o["name"] = p.name; o["format"] = p.format; o["base_url"] = p.baseUrl; o["model"] = p.model;
    o["key"] = p.key; o["enabled"] = p.enabled;
  }
  d["search"]["kind"] = settings.searchKind; d["search"]["key"] = settings.searchKey; d["search"]["extra"] = settings.searchExtra;
  d["strategy"] = settings.strategy;
  d["wifi"]["ssid"] = settings.wifiSsid; d["wifi"]["pass"] = settings.wifiPass;
  String s; serializeJson(d, s);
  prefs.begin("baton", false);
  prefs.putBytes("cfg", s.c_str(), s.length());
  prefs.end();
}

String settingsPublicJson(bool withPresets) {
  JsonDocument d;
  JsonArray a = d["providers"].to<JsonArray>();
  for (auto& p : settings.providers) {
    JsonObject o = a.add<JsonObject>();
    o["name"] = p.name; o["format"] = p.format; o["base_url"] = p.baseUrl; o["model"] = p.model;
    o["enabled"] = p.enabled; o["has_key"] = p.key.length() > 0;
  }
  d["search"]["kind"] = settings.searchKind; d["search"]["extra"] = settings.searchExtra;
  d["search"]["has_key"] = settings.searchKey.length() > 0;
  d["strategy"] = settings.strategy;
  if (withPresets) {
    JsonObject pr = d["presets"].to<JsonObject>();
    for (auto& p : PRESETS) { JsonArray v = pr[p.name].to<JsonArray>(); v.add(p.format); v.add(p.base); v.add(p.model); }
  }
  String s; serializeJson(d, s);
  return s;
}

bool settingsUpdateFromJson(const String& body) {
  JsonDocument d;
  if (deserializeJson(d, body)) return false;
  std::vector<Provider> old = settings.providers;
  if (d["providers"].is<JsonArray>()) {
    settings.providers.clear();
    for (JsonObject p : d["providers"].as<JsonArray>()) {
      Provider v;
      v.name = p["name"] | ""; v.format = p["format"] | "openai"; v.baseUrl = p["base_url"] | "";
      v.model = p["model"] | ""; v.key = p["key"] | ""; v.enabled = p["enabled"] | true;
      if (!v.key.length())
        for (auto& o : old) if (o.name == v.name && o.baseUrl == v.baseUrl) v.key = o.key;
      settings.providers.push_back(v);
    }
  }
  if (d["search"].is<JsonObject>()) {
    settings.searchKind = d["search"]["kind"] | "google";
    settings.searchExtra = d["search"]["extra"] | "";
    String k = d["search"]["key"] | "";
    if (k.length()) settings.searchKey = k;
  }
  if (d["strategy"].is<const char*>()) settings.strategy = d["strategy"].as<String>();
  if (d["wifi"].is<JsonObject>()) { settings.wifiSsid = d["wifi"]["ssid"] | ""; settings.wifiPass = d["wifi"]["pass"] | ""; }
  settingsSave();
  return true;
}
