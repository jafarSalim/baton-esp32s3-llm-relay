#pragma once
#include <Arduino.h>
#include <vector>
#include <functional>
#include "llm.h"

// emit(event, jsonData) sends one server-sent event to the browser; returns false if it left
using Emit = std::function<bool(const char* event, const String& json)>;
// Runs the hand-off loop over the enabled providers. Returns true if the answer finished.
bool relayRun(const std::vector<Msg>& conv, const String& system, const String& strategy, const Emit& emit);
String jsonString(const String& s);
