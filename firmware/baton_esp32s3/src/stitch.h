// stitch.h - the seam stitcher, a line-by-line C++ port of baton/stitch.py.
// Joins the text a model produced before it stopped (prefix) with what the next model sends
// (cont). Header-only and standard C++ only, so the same file builds for the ESP32-S3 and on a
// PC for the equivalence test (tests/test_stitch_equivalence.py feeds both thousands of seams,
// English and Arabic, and requires identical output).
//
// Input and output are UTF-8. Inside, the text is decoded to UTF-32 so that every length, window
// and index counts characters exactly like Python's str does. Rules are ASCII-only on purpose:
// a non-ASCII character always counts as a word character, and only ASCII letters are lowered.
#pragma once
#include <string>
#include <vector>
#include <algorithm>

namespace stitch {

typedef std::u32string U;

static const size_t MAX_WIN = 800;
static const size_t MIN_OVERLAP = 12;
static const int ANCHOR_WORDS = 6;

static const char* const ACKS[] = {"no problem", "absolutely", "certainly", "of course", "alright", "got it", "sure", "okay", "ok"};
static const char* const META[] = {"continuing from where i left off", "continuing from where we left off",
  "continuing from where it stopped", "picking up where i left off", "picking up where we left off",
  "here is the continuation", "here's the continuation", "continuing the response", "continuing the answer",
  "continuing the text", "here is the rest", "here's the rest", "i'll continue", "continuing", "...", "\xe2\x80\xa6"};
static const char* const COMMON_WORDS =
  " a about above after again all also an and any are as at be because been before being below between both"
  " but by can could did do does doing down during each few for from further had has have having he her here hers him his"
  " how i if in into is it its itself just me more most my no nor not now of off on once only or other our out over own"
  " same she should so some such than that the their them then there these they this those through to too under until up"
  " very was we were what when where which while who whom why will with would you your however therefore thus using used"
  " use may must shall one two three new first per via around also ";

// ---------------------------------------------------------------- UTF-8 <-> UTF-32
inline U decode(const std::string& s) {
  U o;
  o.reserve(s.size());
  for (size_t i = 0; i < s.size();) {
    unsigned char c = (unsigned char)s[i];
    char32_t cp;
    int n;
    if (c < 0x80) { cp = c; n = 1; }
    else if ((c >> 5) == 6) { cp = c & 0x1F; n = 2; }
    else if ((c >> 4) == 14) { cp = c & 0x0F; n = 3; }
    else if ((c >> 3) == 30) { cp = c & 0x07; n = 4; }
    else { o.push_back(0xFFFD); i++; continue; }
    if (i + n > s.size()) { o.push_back(0xFFFD); break; }
    for (int k = 1; k < n; k++) cp = (cp << 6) | ((unsigned char)s[i + k] & 0x3F);
    o.push_back(cp);
    i += n;
  }
  return o;
}

inline std::string encode(const U& u) {
  std::string o;
  o.reserve(u.size());
  for (char32_t c : u) {
    if (c < 0x80) o.push_back((char)c);
    else if (c < 0x800) { o.push_back((char)(0xC0 | (c >> 6))); o.push_back((char)(0x80 | (c & 0x3F))); }
    else if (c < 0x10000) { o.push_back((char)(0xE0 | (c >> 12))); o.push_back((char)(0x80 | ((c >> 6) & 0x3F))); o.push_back((char)(0x80 | (c & 0x3F))); }
    else { o.push_back((char)(0xF0 | (c >> 18))); o.push_back((char)(0x80 | ((c >> 12) & 0x3F))); o.push_back((char)(0x80 | ((c >> 6) & 0x3F))); o.push_back((char)(0x80 | (c & 0x3F))); }
  }
  return o;
}

inline U lit(const char* s) { return decode(std::string(s)); }

// ---------------------------------------------------------------- character rules (ASCII only)
inline bool isAscii(char32_t c) { return c < 0x80; }
inline bool isSpace(char32_t c) { return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == '\v'; }
inline bool isAlpha(char32_t c) { return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z'); }
inline bool isDigit(char32_t c) { return c >= '0' && c <= '9'; }
inline bool isAlnum(char32_t c) { return isAlpha(c) || isDigit(c); }
inline bool isWord(char32_t c) { return !isAscii(c) || isAlnum(c) || c == '\'' || c == '-' || c == '_'; }
inline bool isMarkup(char32_t c) { return c == '*' || c == '_' || c == '`' || c == '#' || c == '>'; }
inline char32_t lowerA(char32_t c) { return (c >= 'A' && c <= 'Z') ? c + 32 : c; }
inline bool in(char32_t c, const char* set) { for (; *set; set++) if ((char32_t)(unsigned char)*set == c) return true; return false; }
inline U lowerU(const U& s) { U o(s); for (auto& c : o) c = lowerA(c); return o; }

inline size_t lstripWs(const U& s, size_t i) { while (i < s.size() && isSpace(s[i])) i++; return i; }

inline bool startsWithLower(const U& s, size_t j, const U& ph) {
  if (j + ph.size() > s.size()) return false;
  for (size_t k = 0; k < ph.size(); k++) if (lowerA(s[j + k]) != ph[k]) return false;
  return true;
}

// Index in c where the real continuation starts (after acknowledgements / meta phrases).
inline size_t stripPreamble(const U& c, bool insideFence) {
  static std::vector<U> meta, acks;
  if (meta.empty()) { for (auto m : META) meta.push_back(lit(m)); for (auto a : ACKS) acks.push_back(lit(a)); }
  size_t i = 0;
  for (int round = 0; round < 4; round++) {
    size_t j = lstripWs(c, i);
    int kind = 0;   // 1 meta, 2 ack
    size_t e = 0;
    for (auto& ph : meta) {
      bool alpha = isAlpha(ph[0]);
      if (!alpha && insideFence) continue;                 // "..." inside code is code
      if (startsWithLower(c, j, ph)) {
        size_t ee = j + ph.size();
        if (alpha && ee < c.size() && isWord(c[ee])) continue;
        kind = 1; e = ee; break;
      }
    }
    if (!kind) {
      for (auto& ph : acks) {
        if (startsWithLower(c, j, ph)) {
          size_t ee = j + ph.size();
          if (ee < c.size() && isWord(c[ee])) continue;
          kind = 2; e = ee; break;
        }
      }
    }
    if (!kind) break;
    if (kind == 1) {
      if (isAlpha(c[j])) {
        size_t k = e;
        while (k < c.size() && k < e + 60 && c[k] != ':' && c[k] != '\n') k++;
        if (k < c.size() && c[k] == ':') e = k + 1;
      }
    } else {
      if (!(e < c.size() && in(c[e], "!.,:\n"))) break;
    }
    while (e < c.size() && in(c[e], "!.,:")) e++;
    i = lstripWs(c, e);
  }
  return i;
}

struct Norm { U s; std::vector<size_t> idx; };

// normalised view of s[from:to] (ASCII lower case, one space per run, markup dropped) + index map
inline Norm norm(const U& s, size_t from = 0, size_t to = (size_t)-1) {
  Norm n;
  if (to > s.size()) to = s.size();
  bool prevSpace = true;
  for (size_t i = from; i < to; i++) {
    char32_t ch = s[i];
    if (isMarkup(ch)) continue;
    if (isSpace(ch)) {
      if (!prevSpace) { n.s.push_back(' '); n.idx.push_back(i - from); }
      prevSpace = true;
      continue;
    }
    n.s.push_back(lowerA(ch));
    n.idx.push_back(i - from);
    prevSpace = false;
  }
  return n;
}

// Longest prefix of b that is a suffix of a (KMP over b + NUL + a).
inline size_t longestOverlap(const U& a, const U& b) {
  if (a.empty() || b.empty()) return 0;
  U s = b;
  s.push_back(0);
  s += a;
  std::vector<size_t> pi(s.size(), 0);
  size_t k = 0;
  for (size_t i = 1; i < s.size(); i++) {
    while (k && s[i] != s[k]) k = pi[k - 1];
    if (s[i] == s[k]) k++;
    pi[i] = k;
  }
  return pi.back();
}

inline U tailAnchorU(const U& prefix, int words = ANCHOR_WORDS) {
  std::vector<U> toks;
  U cur;
  for (char32_t ch : prefix) {
    if (isSpace(ch)) { if (!cur.empty()) { toks.push_back(cur); cur.clear(); } }
    else cur.push_back(ch);
  }
  if (!cur.empty()) toks.push_back(cur);
  U out;
  size_t st = toks.size() > (size_t)words ? toks.size() - words : 0;
  for (size_t i = st; i < toks.size(); i++) { if (!out.empty()) out.push_back(' '); out += toks[i]; }
  return out;
}

inline std::string tailAnchor(const std::string& prefix, int words = ANCHOR_WORDS) { return encode(tailAnchorU(decode(prefix), words)); }

inline bool inList(const U& w, const U& list) {
  if (w.empty()) return false;
  U key; key.push_back(' '); key += w; key.push_back(' ');
  return list.find(key) != U::npos;
}

inline bool spaceNeeded(const U& before, const U& frag, const U& word) {
  static const U common = lit(COMMON_WORDS);
  size_t from = before.size() > 3000 ? before.size() - 3000 : 0;
  U seen; seen.push_back(' ');
  U cur;
  for (size_t i = from; i < before.size(); i++) {
    if (isWord(before[i])) cur.push_back(lowerA(before[i]));
    else if (!cur.empty()) { seen += cur; seen.push_back(' '); cur.clear(); }
  }
  if (!cur.empty()) { seen += cur; seen.push_back(' '); }
  U f = lowerU(frag), w = lowerU(word);
  if (inList(f + w, seen)) return false;
  if (inList(f, seen) || inList(f, common)) return true;
  if (inList(w, common) && word.size() >= 2 && frag.size() >= 3) return true;
  return !word.empty() && word[0] >= 'A' && word[0] <= 'Z';
}

inline long fenceOpenLine(const U& s, size_t i) {
  size_t j = i;
  while (j < s.size() && in(s[j], " \t\n")) j++;
  if (!(j + 3 <= s.size() && s[j] == '`' && s[j + 1] == '`' && s[j + 2] == '`')) return -1;
  j += 3;
  while (j < s.size() && (isAlnum(s[j]) || in(s[j], "+-_"))) j++;
  while (j < s.size() && in(s[j], " \t")) j++;
  return (j < s.size() && s[j] == '\n') ? (long)(j + 1) : -1;
}

inline size_t countFences(const U& s) {
  size_t n = 0;
  for (size_t i = 0; i + 2 < s.size();) {
    if (s[i] == '`' && s[i + 1] == '`' && s[i + 2] == '`') { n++; i += 3; } else i++;
  }
  return n;
}

inline bool startsWith(const U& s, size_t at, const U& p) { return s.size() >= at + p.size() && s.compare(at, p.size(), p) == 0; }

struct Result { std::string text; std::string how; size_t dropped; };   // dropped counts characters

inline Result stitchU(const U& prefix, const U& cont, const U& anchor, bool final) {
  bool insideFence = countFences(prefix) % 2 == 1;
  size_t c0 = stripPreamble(cont, insideFence);
  U c = cont.substr(c0);
  U win = prefix.substr(prefix.size() > MAX_WIN ? prefix.size() - MAX_WIN : 0);
  Norm np = norm(win);
  std::string how = "plain";
  size_t cut = 0;
  size_t limit = std::max(MAX_WIN * 2, prefix.size() + MAX_WIN);
  Norm nc = norm(c, 0, limit);

  // 1. restart: the continuation begins like the answer itself -> realign on the prefix tail
  if (np.s.size() >= 60 && nc.s.size() >= 40) {
    Norm head = norm(prefix, 0, 400);
    if (head.s.size() >= 40 && nc.s.compare(0, 40, head.s, 0, 40) == 0) {
      Norm full = norm(prefix);
      U tail = np.s.substr(np.s.size() - 60);
      size_t lim = full.s.size() + 120;                 // Python: nc.rfind(tail, 0, lim)
      size_t j = U::npos;
      size_t hay = std::min(lim, nc.s.size());
      if (hay >= tail.size()) j = nc.s.substr(0, hay).rfind(tail);
      if (j != U::npos) {
        cut = nc.idx[j + tail.size() - 1] + 1;
        how = "restart-realigned";
      } else if (!final) {
        return {"", "need-more", 0};
      } else if (nc.s.size() <= full.s.size() + 20) {
        return {"", "restart-dropped", cont.size()};
      } else {
        size_t k = full.s.size();
        while (k < nc.s.size() - 1 && !(in(nc.s[k], ".!?:") && nc.s[k + 1] == ' ')) k++;
        cut = nc.idx[std::min(k + 1, nc.idx.size() - 1)];
        how = "restart-approx";
      }
    }
  }
  bool fenceFixed = false;
  if (insideFence && how == "plain") {
    long e = fenceOpenLine(c, 0);
    if (e > 0) {                                       // an open code block, reopened
      c = c.substr((size_t)e);
      c = c.substr(stripPreamble(c, true));
      fenceFixed = true;
      nc = norm(c, 0, limit);
    }
  }
  U na = anchor.empty() ? U() : norm(anchor).s;
  // 2a. the anchor, echoed exactly
  if (how == "plain" && na.size() >= 4 && startsWith(nc.s, 0, na)) {
    cut = nc.idx[na.size() - 1] + 1;
    how = "anchor";
  }
  // 2b. only the last word(s) of the anchor echoed
  if (how == "plain" && !na.empty()) {
    for (size_t st = 1; st < na.size(); st++) {
      if (na[st - 1] != ' ') continue;
      U suf = na.substr(st);
      size_t e = suf.size();
      if (startsWith(nc.s, 0, suf) && (e >= nc.s.size() || !isWord(nc.s[e]) || !isWord(suf.back()))) {
        cut = nc.idx[e - 1] + 1;
        how = "anchor-tail";
        break;
      }
    }
  }
  // 2c. a spontaneous repeat: longest suffix(prefix) == prefix(cont)
  if (how == "plain") {
    size_t k = longestOverlap(np.s, nc.s);
    if (k) {
      size_t sp = np.s.size() - k;
      bool pB = sp == 0 || np.s[sp - 1] == ' ' || !isWord(np.s[sp]);
      bool cB = k >= nc.s.size() || nc.s[k] == ' ' || !isWord(nc.s[k]) || !isWord(nc.s[k - 1]);
      size_t alnum = 0;
      for (size_t i = 0; i < k; i++) if (isAlnum(nc.s[i]) || !isAscii(nc.s[i])) alnum++;
      bool ok = alnum >= 3 && (k >= MIN_OVERLAP || (k >= 2 && pB && cB));
      if (!ok && !prefix.empty() && isWord(prefix.back()) && pB && k >= 2 && alnum >= 2) ok = true;
      if (ok) { cut = nc.idx[k - 1] + 1; how = "overlap"; }
    }
  }
  U rest = c.substr(std::min(cut, c.size()));
  if (cut && !np.idx.empty()) {
    // markup closing the matched words (the '*' of *word*) was skipped by the normalisation
    U pTrail = win.substr(np.idx.back() + 1);
    size_t a = 0, b = pTrail.size();
    while (a < b && isSpace(pTrail[a])) a++;
    while (b > a && isSpace(pTrail[b - 1])) b--;
    pTrail = pTrail.substr(a, b - a);
    size_t r = 0;
    while (r < rest.size() && rest[r] == ' ') r++;
    if (!pTrail.empty() && startsWith(rest, r, pTrail)) rest = rest.substr(r + pTrail.size());
  }
  if (insideFence) {
    long e = fenceOpenLine(rest, 0);
    if (e > 0 && !(!rest.empty() && rest[0] == ' ')) { rest = rest.substr((size_t)e); fenceFixed = true; }
  }
  if (fenceFixed) how += "+fence";
  // 3. spacing at the seam
  if (!prefix.empty() && !rest.empty() && !(cut && how != "plain")) {
    char32_t pl = prefix.back(), cf = rest[0];
    bool add = false;
    if (isWord(pl) && isWord(cf)) {
      size_t j = prefix.size();
      while (j > 0 && isWord(prefix[j - 1])) j--;
      size_t e = 0;
      while (e < rest.size() && isWord(rest[e])) e++;
      add = spaceNeeded(prefix.substr(0, j), prefix.substr(j), rest.substr(0, e));
    } else if (in(pl, ".!?:;,") && isWord(cf) && !insideFence &&
               !(in(pl, ".,") && isDigit(cf) && prefix.size() >= 2 && isDigit(prefix[prefix.size() - 2]))) {
      add = true;
    } else if (isAlpha(pl) && in(cf, "\"*") && !insideFence) {
      add = true;
    } else if (in(pl, "\")]") && isAlpha(cf) && !insideFence) {
      size_t q = 0;
      for (char32_t ch : prefix) if (ch == '"') q++;
      add = q % 2 == 0;
    }
    if (add) { rest = U(1, ' ') + rest; how += "+space"; }
  }
  if (!prefix.empty() && (prefix.back() == ' ' || prefix.back() == '\n') && !rest.empty() && rest[0] == ' ' && !insideFence) {
    size_t r = 0;
    while (r < rest.size() && rest[r] == ' ') r++;
    rest = rest.substr(r);
  }
  return {encode(rest), how, cont.size() - rest.size()};
}

inline Result stitch(const std::string& prefix, const std::string& cont, const std::string& anchor, bool final = true) {
  return stitchU(decode(prefix), decode(cont), decode(anchor), final);
}

}  // namespace stitch
