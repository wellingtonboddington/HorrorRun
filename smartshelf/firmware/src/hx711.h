// Minimal HX711 driver (channel A, gain 128).
// * waits for DOUT low (data ready) instead of a fixed delay;
// * clocks the 25 pulses inside a short critical section, so a Wi-Fi interrupt cannot
//   hold PD_SCK high for > 60 us, which would power the chip down and reset it [3].
#pragma once
#include <Arduino.h>

class HX711Reader {
 public:
  void begin(uint8_t dt, uint8_t sck) {
    dt_ = dt;
    sck_ = sck;
    pinMode(dt_, INPUT);
    pinMode(sck_, OUTPUT);
    digitalWrite(sck_, LOW);
  }
  bool ready() const { return digitalRead(dt_) == LOW; }
  int32_t read() {
    uint32_t v = 0;
    portENTER_CRITICAL(&mux_);
    for (int i = 0; i < 24; i++) {
      digitalWrite(sck_, HIGH);
      delayMicroseconds(1);
      v = (v << 1) | (digitalRead(dt_) ? 1u : 0u);
      digitalWrite(sck_, LOW);
      delayMicroseconds(1);
    }
    digitalWrite(sck_, HIGH);  // 25th pulse: next conversion channel A, gain 128
    delayMicroseconds(1);
    digitalWrite(sck_, LOW);
    portEXIT_CRITICAL(&mux_);
    if (v & 0x800000u) v |= 0xFF000000u;
    return (int32_t)v;
  }

 private:
  uint8_t dt_ = 0, sck_ = 0;
  portMUX_TYPE mux_ = portMUX_INITIALIZER_UNLOCKED;
};
