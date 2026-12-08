// Baton firmware entry point: Wi-Fi, mDNS, the web app and the HTTP API.
// The API is the same as the Python server (baton/server.py), so the web app runs unchanged on both.
#include <Arduino.h>
#include <WiFi.h>
#include <ESPmDNS.h>
#include <WebServer.h>
#include <ArduinoJson.h>
#include "config.h"
#include "settings.h"
#include "relay.h"
#include "research.h"
#include "web_index.h"

static WebServer server(80);
static bool apMode = false;

static const char* SYSTEM_PROMPT =
  "You are Baton, a helpful assistant. Answer clearly and accurately. Use Markdown for structure "
  "(headings, lists, tables, fenced code) when it helps; keep simple answers short.";

static const char WIFI_PAGE[] PROGMEM = R"HTML(<!doctype html><meta name=viewport content="width=device-width">
<title>Baton Wi-Fi</title><style>body{font:16px system-ui;max-width:380px;margin:40px auto;padding:0 16px}
input,button{width:100%;padding:10px;margin:6px 0;font:inherit;box-sizing:border-box}</style>
<h2>Connect Baton to your Wi-Fi</h2><form method=post action=/wifi>
<input name=ssid placeholder="Network name"><input name=pass type=password placeholder="Password">
<button>Save and restart</button></form><p>Afterwards open <b>http://baton.local/</b> on the same network.</p>)HTML";

static void sendIndex() {
  server.sendHeader("Content-Encoding", "gzip");
  server.sendHeader("Cache-Control", "no-cache");
  server.send_P(200, "text/html; charset=utf-8", (const char*)INDEX_GZ, INDEX_GZ_LEN);
}

static void sendState() {
  String s = settingsPublicJson(true);
  s.remove(s.length() - 1);                  // reopen the object to add "device"
  JsonDocument d;
  d["name"] = BATON_HOSTNAME ".local";
  d["chip"] = ESP.getChipModel();
  d["ip"] = apMode ? WiFi.softAPIP().toString() : WiFi.localIP().toString();
  if (!apMode) d["rssi"] = WiFi.RSSI();
  d["heap"] = ESP.getFreeHeap();
  d["psram"] = ESP.getFreePsram();
  d["uptime_s"] = millis() / 1000;
  d["ap_mode"] = apMode;
  String dev; serializeJson(d, dev);
  s += ",\"device\":" + dev + "}";
  server.send(200, "application/json", s);
}

static void handleSettings() {
  bool ok = settingsUpdateFromJson(server.arg("plain"));
  server.send(ok ? 200 : 400, "application/json", ok ? "{\"ok\":true}" : "{\"error\":\"bad json\"}");
}

static void handleChat() {
  JsonDocument req;
  if (deserializeJson(req, server.arg("plain"))) { server.send(400, "application/json", "{\"error\":\"bad json\"}"); return; }
  std::vector<Msg> conv;
  for (JsonObject m : req["messages"].as<JsonArray>()) {
    String c = m["content"] | "";
    if (c.length()) conv.push_back({String(m["role"] | "user"), c});
  }
  String mode = req["mode"] | "chat";
  req.clear();
  server.arg("plain");
  server.setContentLength(CONTENT_LENGTH_UNKNOWN);
  server.sendHeader("Cache-Control", "no-cache");
  server.send(200, "text/event-stream", "");
  NetworkClient client = server.client();
  uint32_t t0 = millis();
  Emit emit = [&](const char* ev, const String& data) -> bool {
    if (!client.connected()) return false;
    String m = String("event: ") + ev + "\ndata: " + data + "\n\n";
    if (strcmp(ev, "done") == 0) { m = String("event: done\ndata: ") + data; m.remove(m.length() - 1);
                                   m += ",\"ms\":" + String(millis() - t0) + "}\n\n"; }
    server.sendContent(m);
    return client.connected();
  };
  bool any = false;
  for (auto& p : settings.providers) any |= p.enabled;
  if (!any || conv.empty()) {
    emit("error", "{\"message\":\"No model is set up yet. Open Settings and add one.\"}");
  } else {
    String system = SYSTEM_PROMPT;
    if (mode == "research") {
      String q = conv.back().content;
      auto src = researchGather(q, [&](const String& s) { emit("status", "{\"text\":" + jsonString(s) + "}"); });
      String list = "[";
      for (auto& s : src) list += String(list.length() > 1 ? "," : "") + "{\"title\":" + jsonString(s.title) + ",\"url\":" + jsonString(s.url) + "}";
      emit("sources", list + "]");
      emit("status", "{\"text\":\"Writing the report\xe2\x80\xa6\"}");
      conv.back().content = researchPrompt(q, src);
      system = RESEARCH_SYSTEM;
    }
    relayRun(conv, system, settings.strategy, emit);
  }
  server.sendContent("");                    // end of the chunked response
  client.stop();
}

static void handleWifiSave() {
  settings.wifiSsid = server.arg("ssid");
  settings.wifiPass = server.arg("pass");
  settingsSave();
  server.send(200, "text/html", "<meta name=viewport content='width=device-width'><p style='font:16px system-ui;margin:40px'>Saved. Restarting\xe2\x80\xa6</p>");
  delay(800);
  ESP.restart();
}

static bool joinWifi(const String& ssid, const String& pass) {
  if (!ssid.length()) return false;
  WiFi.mode(WIFI_STA);
  WiFi.setHostname(BATON_HOSTNAME);
  WiFi.begin(ssid.c_str(), pass.c_str());
  for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) delay(250);
  return WiFi.status() == WL_CONNECTED;
}

void setup() {
  Serial.begin(115200);
  delay(300);
  settingsLoad();
  String ssid = settings.wifiSsid.length() ? settings.wifiSsid : String(BATON_WIFI_SSID);
  String pass = settings.wifiSsid.length() ? settings.wifiPass : String(BATON_WIFI_PASS);
  if (joinWifi(ssid, pass)) {
    Serial.printf("Baton: http://%s.local/  (%s)\n", BATON_HOSTNAME, WiFi.localIP().toString().c_str());
  } else {
    apMode = true;
    WiFi.mode(WIFI_AP);
    WiFi.softAP(BATON_AP_NAME, BATON_AP_PASS);
    Serial.printf("Baton: no Wi-Fi, join \"%s\" and open http://%s/wifi\n", BATON_AP_NAME, WiFi.softAPIP().toString().c_str());
  }
  if (MDNS.begin(BATON_HOSTNAME)) MDNS.addService("http", "tcp", 80);
  server.on("/", HTTP_GET, sendIndex);
  server.on("/index.html", HTTP_GET, sendIndex);
  server.on("/api/state", HTTP_GET, sendState);
  server.on("/api/settings", HTTP_POST, handleSettings);
  server.on("/api/chat", HTTP_POST, handleChat);
  server.on("/wifi", HTTP_GET, [] { server.send_P(200, "text/html", WIFI_PAGE); });
  server.on("/wifi", HTTP_POST, handleWifiSave);
  server.onNotFound([] {
    if (apMode) { server.sendHeader("Location", "/wifi"); server.send(302); }
    else server.send(404, "application/json", "{\"error\":\"not found\"}");
  });
  server.begin();
}

void loop() {
  server.handleClient();
  if (!apMode && WiFi.status() != WL_CONNECTED) { WiFi.reconnect(); delay(500); }
  delay(2);
}
