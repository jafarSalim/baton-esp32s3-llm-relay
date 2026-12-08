#pragma once
#include <Arduino.h>
#include <vector>
#include <functional>
#include "settings.h"

struct Msg { String role; String content; };
struct End { String status; String detail; };
// onText returns false to cancel (the browser went away)
End llmStream(const Provider& p, const String& system, const std::vector<Msg>& msgs,
              const std::function<bool(const String&)>& onText);
