#pragma once
#include <Arduino.h>
#include <vector>

struct Provider {
  String name, format, baseUrl, model, key;
  bool enabled = true;
  bool prefill() const { return format == "anthropic"; }
};

struct Settings {
  std::vector<Provider> providers;
  String searchKind = "google", searchKey, searchExtra;
  String strategy = "baton";
  String wifiSsid, wifiPass;
};

extern Settings settings;
void settingsLoad();
void settingsSave();
String settingsPublicJson(bool withPresets);
bool settingsUpdateFromJson(const String& body);
