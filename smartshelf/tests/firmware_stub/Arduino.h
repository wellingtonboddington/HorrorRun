// Host stubs: just enough of the Arduino-ESP32 API to compile the firmware with g++.
#pragma once
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <math.h>
#include <string>
#define PROGMEM
#define HIGH 1
#define LOW 0
#define INPUT 0
#define OUTPUT 1
typedef int portMUX_TYPE;
#define portMUX_INITIALIZER_UNLOCKED 0
inline void portENTER_CRITICAL(portMUX_TYPE*) {}
inline void portEXIT_CRITICAL(portMUX_TYPE*) {}
inline void pinMode(int, int) {}
inline void digitalWrite(int, int) {}
inline int digitalRead(int) { return 0; }
inline void delayMicroseconds(int) {}
inline void delay(int) {}
inline uint32_t millis() { return 0; }
class String {
 public:
  std::string s;
  String() {}
  String(const char* c) : s(c) {}
  String(const std::string& c) : s(c) {}
  String(int v) : s(std::to_string(v)) {}
  String(double v, int d) { char b[32]; snprintf(b, sizeof b, "%.*f", d, v); s = b; }
  String operator+(const String& o) const { return String(s + o.s); }
  String operator+(const char* o) const { return String(s + o); }
  String operator+(int o) const { return String(s + std::to_string(o)); }
  friend String operator+(const char* a, const String& b) { return String(std::string(a) + b.s); }
  String& operator+=(const String& o) { s += o.s; return *this; }
  String& operator+=(const char* o) { s += o; return *this; }
  String& operator+=(char c) { s += c; return *this; }
  bool operator==(const char* o) const { return s == o; }
  size_t length() const { return s.size(); }
  const char* c_str() const { return s.c_str(); }
  void trim() {}
  bool endsWith(const char* e) const { size_t n = strlen(e); return s.size() >= n && s.compare(s.size() - n, n, e) == 0; }
  bool startsWith(const char* e) const { return s.rfind(e, 0) == 0; }
  String substring(size_t a) const { return String(s.substr(a)); }
  int indexOf(const char* x) const { auto p = s.find(x); return p == std::string::npos ? -1 : (int)p; }
  int indexOf(char x, int from) const { auto p = s.find(x, from); return p == std::string::npos ? -1 : (int)p; }
  long toInt() const { return atol(s.c_str()); }
  float toFloat() const { return atof(s.c_str()); }
  String toString() const { return *this; }
};
struct SerialStub {
  void begin(int) {}
  int available() { return 0; }
  char read() { return 0; }
  void println(const char*) {}
  template <class... A> void printf(const char*, A...) {}
};
static SerialStub Serial;
