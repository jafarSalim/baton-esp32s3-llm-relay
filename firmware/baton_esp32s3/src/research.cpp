// Research mode on the board (same steps as baton/research.py, sized for 512 KB SRAM + PSRAM).
#include "research.h"
#include "net.h"
#include "settings.h"
#include <ArduinoJson.h>
#include <algorithm>
#include "relay.h"

const char* RESEARCH_SYSTEM =
  "You are a careful research assistant. Write a well-structured report that answers the user's "
  "request using the numbered sources provided. Support factual statements with citations in "
  "square brackets, like [1] or [2][4], pointing to those sources. If the sources disagree, say "
  "so. If they do not cover something, say that plainly instead of guessing. Use short sections "
  "with headings. Do not add a list of sources at the end; the interface shows them.";

static String getBody(const String& url, const String& headers, const String& postBody, size_t limit, String* ctype = nullptr) {
  HttpStream h;
  if (!h.begin(postBody.length() ? "POST" : "GET", url, headers, postBody, 8000) || h.status != 200) { h.stop(); return ""; }
  if (ctype) *ctype = h.contentType;
  String s = h.readAll(limit);
  h.stop();
  return s;
}

static std::vector<Source> search(const String& q, int n) {
  std::vector<Source> out;
  String k = settings.searchKind, body;
  const char* arr = "items"; const char* link = "link"; const char* snip = "snippet";
  if (k == "serper") {
    body = getBody("https://google.serper.dev/search", "x-api-key: " + settings.searchKey + "\r\nContent-Type: application/json\r\n",
                   "{\"q\":" + jsonString(q) + ",\"num\":" + String(n) + "}", 60000);
    arr = "organic";
  } else if (k == "brave") {
    body = getBody("https://api.search.brave.com/res/v1/web/search?count=" + String(n) + "&q=" + urlEncode(q),
                   "x-subscription-token: " + settings.searchKey + "\r\nAccept: application/json\r\n", "", 80000);
    link = "url"; snip = "description";
  } else if (k == "searxng") {
    String base = settings.searchExtra; while (base.endsWith("/")) base.remove(base.length() - 1);
    body = getBody(base + "/search?format=json&q=" + urlEncode(q), "", "", 80000);
    arr = "results"; link = "url"; snip = "content";
  } else {
    body = getBody("https://www.googleapis.com/customsearch/v1?num=" + String(n) + "&key=" + settings.searchKey + "&cx=" +
                   urlEncode(settings.searchExtra) + "&q=" + urlEncode(q), "", "", 60000);
  }
  JsonDocument d;
  if (deserializeJson(d, body)) return out;
  JsonArray a = (k == "brave") ? d["web"]["results"].as<JsonArray>() : d[arr].as<JsonArray>();
  for (JsonObject i : a) {
    if ((int)out.size() >= n) break;
    Source s;
    s.title = i["title"] | ""; s.url = i[link] | ""; s.text = i[snip] | "";
    s.text.replace("<strong>", ""); s.text.replace("</strong>", "");
    if (s.url.length()) out.push_back(s);
  }
  return out;
}

// HTML -> paragraphs of readable text, without building a DOM: skip script/style/nav/...,
// break at block tags, decode the common entities, keep paragraphs longer than 60 characters.
static std::vector<String> readable(const String& html) {
  static const char* SKIP[] = {"script", "style", "noscript", "nav", "footer", "header", "aside", "form", "svg", "button", "select"};
  static const char* BLOCK[] = {"p", "div", "li", "h1", "h2", "h3", "h4", "tr", "br", "section", "article", "pre", "blockquote", "td"};
  std::vector<String> paras;
  String cur;
  int skip = 0;
  auto flush = [&]() { cur.trim(); if (cur.length() > 60) paras.push_back(cur); cur = ""; };
  for (size_t i = 0; i < html.length(); i++) {
    char c = html[i];
    if (c == '<') {
      size_t e = html.indexOf('>', i);
      if (e == (size_t)-1) break;
      String tag = html.substring(i + 1, e);
      bool close = tag.startsWith("/");
      if (close) tag = tag.substring(1);
      int sp = 0; while (sp < (int)tag.length() && isalnum((unsigned char)tag[sp])) sp++;
      tag = tag.substring(0, sp); tag.toLowerCase();
      for (auto s : SKIP) if (tag == s) { if (close) { if (skip) skip--; } else if (!html.substring(e - 1, e).equals("/")) skip++; }
      for (auto b : BLOCK) if (tag == b) flush();
      i = e;
      continue;
    }
    if (skip) continue;
    if (c == '&') {
      size_t e = html.indexOf(';', i);
      if (e != (size_t)-1 && e - i < 8) {
        String ent = html.substring(i + 1, e);
        const char* r = ent == "amp" ? "&" : ent == "lt" ? "<" : ent == "gt" ? ">" : ent == "quot" ? "\"" :
                        ent == "#39" || ent == "apos" ? "'" : ent == "nbsp" ? " " : nullptr;
        if (r) { cur += r; i = e; continue; }
      }
    }
    if (c == '\n' || c == '\r' || c == '\t') c = ' ';
    if (c == ' ' && cur.endsWith(" ")) continue;
    cur += c;
  }
  flush();
  return paras;
}

static String bestPassages(const std::vector<String>& paras, const String& query, size_t budget = 1400) {
  std::vector<String> words;
  String w, ql = query; ql.toLowerCase();
  for (size_t i = 0; i <= ql.length(); i++) {
    char c = i < ql.length() ? ql[i] : ' ';
    if (isalnum((unsigned char)c) || (uint8_t)c >= 0x80) w += c;
    else { if (w.length() >= 3) words.push_back(w); w = ""; }
  }
  std::vector<std::pair<float, int>> sc;
  for (size_t i = 0; i < paras.size(); i++) {
    String pl = paras[i]; pl.toLowerCase();
    int hit = 0; for (auto& x : words) if (pl.indexOf(x) >= 0) hit++;
    sc.push_back({hit / (1.0f + pl.length() / 600.0f), (int)i});
  }
  std::sort(sc.begin(), sc.end(), [](auto& a, auto& b) { return a.first > b.first; });
  std::vector<int> keep; size_t n = 0;
  for (auto& s : sc) { if (n >= budget) break; keep.push_back(s.second); n += paras[s.second].length(); }
  std::sort(keep.begin(), keep.end());
  String out;
  for (int k : keep) { if (out.length()) out += " \xe2\x80\xa6 "; out += paras[k]; }
  return out.substring(0, budget);
}

std::vector<Source> researchGather(const String& query, const std::function<void(const String&)>& status) {
  status("Searching the web\xe2\x80\xa6");
  std::vector<Source> src = search(query, 6);
  for (size_t i = 0; i < src.size() && i < 4; i++) {
    Url u; parseUrl(src[i].url, u);
    status("Reading " + u.host + "\xe2\x80\xa6");
    String ct;
    String page = getBody(src[i].url, "Accept: text/html\r\n", "", 120000, &ct);
    if (page.length() && ct.indexOf("html") >= 0) {
      String b = bestPassages(readable(page), query);
      if (b.length()) src[i].text = b;
    }
  }
  return src;
}

String researchPrompt(const String& query, const std::vector<Source>& src) {
  String s = "Sources:\n\n";
  for (size_t i = 0; i < src.size(); i++)
    s += "[" + String(i + 1) + "] " + src[i].title + " \xe2\x80\x94 " + src[i].url + "\n" + src[i].text + "\n\n";
  s += "Request: " + query;
  return s;
}
