#pragma once
#include <functional>
#include "Arduino.h"
#define HTTP_GET 1
#define HTTP_POST 2
#define CONTENT_LENGTH_UNKNOWN ((size_t)-1)
class WebServer {
 public:
  WebServer(int) {}
  void on(const char*, int, std::function<void()>) {}
  void onNotFound(std::function<void()>) {}
  void begin() {}
  void handleClient() {}
  void send(int, const char*, const String&) {}
  void send(int, const char*, const char*) {}
  void send_P(int, const char*, const char*) {}
  void setContentLength(size_t) {}
  void sendContent(const char*) {}
  bool hasArg(const char*) { return false; }
  String arg(const char*) { return String(); }
  String uri() { return String(); }
  int method() { return HTTP_GET; }
};
