// Board and shelf configuration.  Pins verified for ESP32-WROOM-32 (spec section 5):
// none are strapping (0,2,5,12,15) or flash (6-11) pins.  On WROVER boards GPIO16/17
// are used by PSRAM: move slot 1 to 21/22 or 4/13.
#pragma once
#include <stdint.h>

#define N_SLOTS 4
static const uint8_t PIN_DT[N_SLOTS] = {16, 18, 25, 32};
static const uint8_t PIN_SCK[N_SLOTS] = {17, 19, 26, 33};

// HX711 RATE pin: 10 SPS (low) or 80 SPS (high).  Must match the module wiring.
#define SAMPLE_RATE_SPS 10.0

// Wi-Fi: station credentials; if they fail the board opens its own access point.
#define WIFI_SSID ""
#define WIFI_PASS ""
#define AP_SSID "SmartShelf"
#define AP_PASS "shelf1234"

#ifdef WOKWI
#undef WIFI_SSID
#define WIFI_SSID "Wokwi-GUEST"
#endif

// Frozen core thresholds - copy from config/params.yaml (core section) after tuning.
#include "core_params.h"
