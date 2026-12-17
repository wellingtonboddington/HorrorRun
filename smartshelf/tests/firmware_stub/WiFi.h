#pragma once
#include "Arduino.h"
#define WIFI_STA 1
#define WIFI_AP 2
#define WL_CONNECTED 3
struct IP { String toString() const { return String("0.0.0.0"); } };
struct WiFiStub {
  void mode(int) {}
  void begin(const char*, const char*) {}
  int status() { return 0; }
  void softAP(const char*, const char*) {}
  IP localIP() { return IP(); }
  IP softAPIP() { return IP(); }
};
static WiFiStub WiFi;
