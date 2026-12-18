// C API used by Python (ctypes).  Not compiled into the firmware.
#include <stdlib.h>
#include <string.h>

#include "slotcore.h"

extern "C" {

void* ss_create(const SSParams* P, const SSCal* cal, const SSOther* others, int n_others, int32_t initial_count,
                const SSNvs* restore) {
  SlotCore* c = (SlotCore*)malloc(sizeof(SlotCore));
  if (!c) return 0;
  memset(c, 0, sizeof(SlotCore));
  c->init(*P, *cal, others, n_others, initial_count, restore);
  if (c->config_error) {
    free(c);
    return 0;
  }
  return c;
}

void ss_destroy(void* h) { free(h); }

// Process n samples; drains events/alerts into the caller's arrays.
// Returns 0, or -1 if an output array overflowed (results truncated).
int ss_process(void* h, const double* t, const int32_t* raw, const uint8_t* valid, int64_t n, SSEvent* evs,
               int32_t ev_cap, int32_t* n_ev, SSAlert* als, int32_t al_cap, int32_t* n_al) {
  SlotCore* c = (SlotCore*)h;
  int rc = 0;
  SSEvent e;
  SSAlert a;
  for (int64_t i = 0; i < n; i++) {
    c->process(t[i], raw[i], valid ? valid[i] != 0 : true);
    while (c->pop_event(&e)) {
      if (*n_ev < ev_cap) evs[(*n_ev)++] = e; else rc = -1;
    }
    while (c->pop_alert(&a)) {
      if (*n_al < al_cap) als[(*n_al)++] = a; else rc = -1;
    }
  }
  return rc;
}

void ss_get_nvs(void* h, SSNvs* out) { *out = ((SlotCore*)h)->nvs; }
int32_t ss_get_count(void* h) { return ((SlotCore*)h)->count; }
int32_t ss_get_uncertain(void* h) { return ((SlotCore*)h)->uncertain ? 1 : 0; }
int32_t ss_get_state(void* h) { return ((SlotCore*)h)->state; }
double ss_get_mean(void* h) { return ((SlotCore*)h)->mean; }
void ss_confirm_empty(void* h, double t) { ((SlotCore*)h)->confirm_empty(t); }
int32_t ss_set_count(void* h, double t, int32_t n) { return ((SlotCore*)h)->set_count(t, n) ? 1 : 0; }
int32_t ss_sizeof_core(void) { return (int32_t)sizeof(SlotCore); }
}
