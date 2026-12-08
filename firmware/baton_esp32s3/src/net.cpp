#include "net.h"
#include "roots.h"

bool parseUrl(const String& s, Url& u) {
  int p;
  String r;
  if (s.startsWith("https://")) { u.tls = true; u.port = 443; r = s.substring(8); }
  else if (s.startsWith("http://")) { u.tls = false; u.port = 80; r = s.substring(7); }
  else return false;
  p = r.indexOf('/');
  String hp = p < 0 ? r : r.substring(0, p);
  u.path = p < 0 ? "/" : r.substring(p);
  int c = hp.indexOf(':');
  if (c >= 0) { u.port = hp.substring(c + 1).toInt(); u.host = hp.substring(0, c); } else u.host = hp;
  return u.host.length() > 0;
}

String urlEncode(const String& s) {
  static const char* hex = "0123456789ABCDEF";
  String o; o.reserve(s.length() * 3);
  for (size_t i = 0; i < s.length(); i++) {
    uint8_t ch = s[i];
    if (isalnum(ch) || ch == '-' || ch == '_' || ch == '.' || ch == '~') o += (char)ch;
    else { o += '%'; o += hex[ch >> 4]; o += hex[ch & 15]; }
  }
  return o;
}

int HttpStream::rawByte() {
  uint32_t t0 = millis();
  while (true) {
    int b = c_->read();
    if (b >= 0) return b;
    if (!c_->connected() && !c_->available()) return -1;
    if (millis() - t0 > timeout_) return -1;
    delay(1);
  }
}

bool HttpStream::rawLine(String& s) {
  s = "";
  while (true) {
    int b = rawByte();
    if (b < 0) return false;
    if (b == '\n') { if (s.endsWith("\r")) s.remove(s.length() - 1); return true; }
    if (s.length() < 8192) s += (char)b;
  }
}

bool HttpStream::begin(const char* method, const String& url, const String& extraHeaders, const String& body, uint32_t timeoutMs) {
  Url u;
  timeout_ = timeoutMs;
  if (!parseUrl(url, u)) { error = "bad url"; return false; }
  if (u.tls) { secure_.setCACert(ROOT_CAS); secure_.setTimeout(timeoutMs / 1000); c_ = &secure_; }
  else { c_ = &plain_; }
  if (!c_->connect(u.host.c_str(), u.port)) { error = "connect failed: " + u.host; return false; }
  String req;
  req.reserve(300 + extraHeaders.length());
  req += method; req += ' '; req += u.path; req += " HTTP/1.1\r\nHost: "; req += u.host;
  req += "\r\nUser-Agent: Baton-ESP32S3/1.0\r\nConnection: close\r\nAccept-Encoding: identity\r\n";
  req += extraHeaders;
  if (body.length()) { req += "Content-Length: "; req += body.length(); req += "\r\n"; }
  req += "\r\n";
  c_->write((const uint8_t*)req.c_str(), req.length());
  for (size_t i = 0; i < body.length(); i += 1024) c_->write((const uint8_t*)body.c_str() + i, min((size_t)1024, body.length() - i));
  String line;
  if (!rawLine(line)) { error = "no response"; return false; }
  int sp = line.indexOf(' ');
  status = sp > 0 ? line.substring(sp + 1, sp + 4).toInt() : 0;
  while (rawLine(line) && line.length()) {
    String l = line; l.toLowerCase();
    if (l.startsWith("transfer-encoding:") && l.indexOf("chunked") > 0) chunked_ = true;
    else if (l.startsWith("content-length:")) left_ = l.substring(15).toInt();
    else if (l.startsWith("content-type:")) contentType = l.substring(13);
    else if (l.startsWith("retry-after:")) retryAfter = line.substring(12);
  }
  contentType.trim(); retryAfter.trim();
  if (chunked_) left_ = 0;
  return status > 0;
}

int HttpStream::read(uint8_t* buf, size_t n) {
  if (done_) return 0;
  if (chunked_ && left_ == 0) {
    String s;
    if (!rawLine(s)) return -1;
    if (!s.length() && !rawLine(s)) return -1;          // CRLF after the previous chunk
    left_ = strtol(s.c_str(), nullptr, 16);
    if (left_ == 0) { done_ = true; return 0; }
  }
  if (!chunked_ && left_ == 0) { done_ = true; return 0; }
  size_t want = n;
  if (left_ > 0 && (long)want > left_) want = left_;
  size_t got = 0;
  while (got < want) {
    int a = c_->available();
    if (a <= 0) {
      if (got) break;
      int b = rawByte();
      if (b < 0) { if (!chunked_ && left_ < 0) { done_ = true; return 0; } return -1; }
      buf[got++] = b;
      continue;
    }
    int r = c_->read(buf + got, min((size_t)a, want - got));
    if (r <= 0) break;
    got += r;
  }
  if (left_ > 0) left_ -= got;
  return got;
}

int HttpStream::readLine(String& line, size_t maxLen) {
  line = "";
  while (true) {
    if (lbI_ >= lbN_) {
      int r = read(lb_, sizeof(lb_));
      if (r <= 0) return r < 0 ? -1 : (line.length() ? 1 : 0);
      lbN_ = r; lbI_ = 0;
    }
    char ch = lb_[lbI_++];
    if (ch == '\n') { if (line.endsWith("\r")) line.remove(line.length() - 1); return 1; }
    if (line.length() < maxLen) line += ch;
  }
}

String HttpStream::readAll(size_t limit) {
  String s;
  uint8_t b[512];
  if (lbI_ < lbN_) { s.concat((const char*)lb_ + lbI_, lbN_ - lbI_); lbI_ = lbN_; }
  while (s.length() < limit) {
    int r = read(b, sizeof(b));
    if (r <= 0) break;
    s.concat((const char*)b, r);
  }
  return s;
}

void HttpStream::stop() { if (c_) c_->stop(); }
