#pragma once
// A small HTTP/1.1 client that streams the response body (plain or chunked) so an answer can be
// forwarded token by token without holding the whole response in RAM.
#include <Arduino.h>
#include <NetworkClient.h>
#include <NetworkClientSecure.h>

struct Url { bool tls = true; String host; uint16_t port = 443; String path = "/"; };
bool parseUrl(const String& s, Url& u);
String urlEncode(const String& s);

class HttpStream {
 public:
  int status = 0;
  String contentType, retryAfter, error;
  // method "GET"/"POST"; extraHeaders are complete "name: value\r\n" lines
  bool begin(const char* method, const String& url, const String& extraHeaders, const String& body, uint32_t timeoutMs);
  int read(uint8_t* buf, size_t n);          // body bytes, 0 at the end, -1 on a broken connection
  int readLine(String& line, size_t maxLen = 16384);   // 1 line, 0 end, -1 broken
  String readAll(size_t limit);
  void stop();
  bool ended() const { return done_; }
 private:
  NetworkClient plain_;
  NetworkClientSecure secure_;
  Client* c_ = nullptr;
  bool chunked_ = false, done_ = false;
  long left_ = -1;                // bytes left (content-length or current chunk)
  uint32_t timeout_ = 30000;
  int rawByte();
  bool rawLine(String& s);
  uint8_t lb_[512]; int lbN_ = 0, lbI_ = 0;
};
