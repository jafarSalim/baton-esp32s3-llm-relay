#pragma once
#include <Arduino.h>
#include <vector>
#include <functional>

struct Source { String title, url, text; };
// Search with the back-end chosen in Settings, read the top pages and keep the passages that
// overlap most with the question. status() reports progress to the browser.
std::vector<Source> researchGather(const String& query, const std::function<void(const String&)>& status);
String researchPrompt(const String& query, const std::vector<Source>& src);
extern const char* RESEARCH_SYSTEM;
