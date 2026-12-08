// The hand-off loop: same rules as baton/relay.py.
//   - a model that can continue an assistant turn natively (Anthropic prefill) gets the partial answer
//   - any other model is asked to repeat the last six words and go on; its first characters are held
//     back until the stitcher has aligned them, so repeats, "Sure, continuing:" and restarts never
//     reach the screen
#include "relay.h"
#include "stitch.h"
#include "config.h"
#include "settings.h"

static const char* CONTINUE_PROMPT_A =
  "Your previous message was cut off before it was finished. Continue it from exactly where it "
  "stops. Begin your reply by repeating, verbatim, these last words of it: \xc2\xab";
static const char* CONTINUE_PROMPT_B =
  "\xc2\xbb and then carry straight on with the rest. Do not start over, do not summarise, do not add any "
  "introduction or comment, and keep the same language, tone and formatting.";

String jsonString(const String& s) {
  String o; o.reserve(s.length() + 8);
  o += '"';
  for (size_t i = 0; i < s.length(); i++) {
    char c = s[i];
    switch (c) {
      case '"': o += "\\\""; break;
      case '\\': o += "\\\\"; break;
      case '\n': o += "\\n"; break;
      case '\r': o += "\\r"; break;
      case '\t': o += "\\t"; break;
      default:
        if ((uint8_t)c < 0x20) { char b[8]; snprintf(b, sizeof b, "\\u%04x", c); o += b; }
        else o += c;
    }
  }
  o += '"';
  return o;
}

static String S(const std::string& s) { return String(s.c_str()); }

bool relayRun(const std::vector<Msg>& conv, const String& system, const String& strategy, const Emit& emit) {
  std::vector<const Provider*> pool;
  for (auto& p : settings.providers) if (p.enabled) pool.push_back(&p);
  std::string out;
  out.reserve(8192);
  String segments = "[", seams = "[";
  for (size_t i = 0; i < pool.size(); i++) {
    const Provider& p = *pool[i];
    std::vector<Msg> msgs(conv);
    std::string anchor;
    if (strategy == "restart" && !out.empty()) { out.clear(); emit("reset", "{}"); }
    bool native = strategy == "baton" && !out.empty() && p.prefill();
    bool holding = strategy == "baton" && !out.empty() && !native;
    if (!out.empty() && strategy != "restart") {
      if (strategy == "naive") {
        msgs.push_back({"assistant", S(out)});
        msgs.push_back({"user", "Continue."});
      } else if (native) {
        msgs.push_back({"assistant", S(out)});            // llm.cpp strips the trailing whitespace
      } else {
        anchor = stitch::tailAnchor(out);
        msgs.push_back({"assistant", S(out)});
        msgs.push_back({"user", String(CONTINUE_PROMPT_A) + anchor.c_str() + CONTINUE_PROMPT_B});
      }
    }
    bool trailingSpace = native && (out.back() == ' ');
    std::string buf;
    size_t got = 0;
    bool first = true, alive = true;
    End end = llmStream(p, system, msgs, [&](const String& chunk) -> bool {
      std::string ev(chunk.c_str(), chunk.length());
      got += ev.size();
      if (native && first) {
        if (trailingSpace) { size_t k = 0; while (k < ev.size() && ev[k] == ' ') k++; ev = ev.substr(k); }
        first = false;
      }
      if (holding) {
        buf += ev;
        if (buf.size() >= anchor.size() + BATON_HOLD_EXTRA) {
          stitch::Result s = stitch::stitch(out, buf, anchor, false);
          if (s.how == "need-more") return true;
          seams += String(seams.length() > 1 ? "," : "") + "{\"to\":" + jsonString(p.name) + ",\"how\":\"" + s.how.c_str() +
                   "\",\"dropped\":" + String((unsigned)s.dropped) + "}";
          out += s.text;
          holding = false; buf.clear();
          if (!s.text.empty()) alive = emit("token", "{\"t\":" + jsonString(S(s.text)) + "}");
        }
        return alive;
      }
      if (out.size() + ev.size() > BATON_MAX_ANSWER) return false;
      out += ev;
      alive = emit("token", "{\"t\":" + jsonString(S(ev)) + "}");
      return alive;
    });
    if (!alive || end.status == "cancel") return false;
    if (holding && !buf.empty()) {
      stitch::Result s = stitch::stitch(out, buf, anchor, true);
      seams += String(seams.length() > 1 ? "," : "") + "{\"to\":" + jsonString(p.name) + ",\"how\":\"" + s.how.c_str() +
               "\",\"dropped\":" + String((unsigned)s.dropped) + "}";
      out += s.text;
      if (!s.text.empty()) emit("token", "{\"t\":" + jsonString(S(s.text)) + "}");
    } else if (native && got) {
      seams += String(seams.length() > 1 ? "," : "") + "{\"to\":" + jsonString(p.name) + ",\"how\":\"prefill\",\"dropped\":0}";
    }
    segments += String(segments.length() > 1 ? "," : "") + "{\"provider\":" + jsonString(p.name) + ",\"chars\":" +
                String((unsigned)got) + ",\"status\":\"" + end.status + "\",\"detail\":" + jsonString(end.detail) + "}";
    if (end.status == "done") {
      emit("done", "{\"segments\":" + segments + "],\"seams\":" + seams + "],\"complete\":true}");
      return true;
    }
    String nxt = i + 1 < pool.size() ? jsonString(pool[i + 1]->name) : String("null");
    emit("handoff", "{\"from\":" + jsonString(p.name) + ",\"to\":" + nxt + ",\"reason\":\"" + end.status +
                    "\",\"detail\":" + jsonString(end.detail) + ",\"at_char\":" + String((unsigned)out.size()) + "}");
  }
  emit("done", "{\"segments\":" + segments + "],\"seams\":" + seams + "],\"complete\":false}");
  emit("error", "{\"message\":\"Every model in the list ran out before the answer was finished.\"}");
  return false;
}
