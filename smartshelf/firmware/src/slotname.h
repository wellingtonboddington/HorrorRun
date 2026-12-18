// Product names that staff type in for each slot (serial "name s <text>" or the dashboard's
// Rename button).  Names go into JSON without escaping, so they are cleaned first:
// control characters are dropped, " and \ become ', spaces are trimmed, and the text is cut to
// fit without splitting a UTF-8 character (so names like "Ibuprofeno Niño" survive).
// Plain C++, no Arduino calls: tests/test_firmware.py compiles and runs it on the host.
#pragma once
#include <stddef.h>
#include <string.h>

// Cleans `in` into `out` (capacity `cap`, including the terminating 0).  Returns the length;
// 0 means nothing usable was typed.
static inline size_t clean_slot_name(const char* in, char* out, size_t cap) {
  if (cap == 0) return 0;
  size_t n = 0;
  for (const unsigned char* p = (const unsigned char*)in; *p && n + 1 < cap; p++) {
    unsigned char c = *p;
    if (c < 0x20 || c == 0x7F) continue;
    if (n == 0 && c == ' ') continue;            // leading spaces
    if (c == '"' || c == '\\') c = '\'';
    out[n++] = (char)c;
  }
  // drop a UTF-8 character that the length limit cut in half
  if (n > 0) {
    size_t i = n - 1;
    while (i > 0 && (((unsigned char)out[i]) & 0xC0) == 0x80) i--;
    unsigned char lead = (unsigned char)out[i];
    size_t want = lead < 0x80 ? 1 : (lead & 0xE0) == 0xC0 ? 2 : (lead & 0xF0) == 0xE0 ? 3 : (lead & 0xF8) == 0xF0 ? 4 : 1;
    if (n - i < want) n = i;
  }
  while (n > 0 && out[n - 1] == ' ') n--;
  out[n] = 0;
  return n;
}

// Reads the string value of "key" from a small JSON object such as {"name": "Biogesic 500"}.
// Handles the escapes a browser's JSON.stringify writes (\" \\ \/ and \n etc.); a \uXXXX escape
// becomes '?'.  Returns false if the key or a string value is missing.
static inline bool json_string_field(const char* body, const char* key, char* out, size_t cap) {
  if (cap == 0) return false;
  char pat[40];
  size_t kl = strlen(key);
  if (kl + 3 > sizeof(pat)) return false;
  pat[0] = '"';
  memcpy(pat + 1, key, kl);
  pat[kl + 1] = '"';
  pat[kl + 2] = 0;
  const char* p = strstr(body, pat);
  if (!p) return false;
  p += kl + 2;
  while (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r') p++;
  if (*p != ':') return false;
  p++;
  while (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r') p++;
  if (*p != '"') return false;
  p++;
  size_t n = 0;
  while (*p && *p != '"') {
    char c = *p++;
    if (c == '\\') {
      char e = *p;
      if (!e) break;
      p++;
      if (e == '"' || e == '\\' || e == '/') c = e;
      else if (e == 'u') {               // \uXXXX: ASCII as itself (control codes are then dropped by
        unsigned v = 0;                  // clean_slot_name); anything else as '?'
        int k = 0;
        for (; k < 4 && *p; k++, p++) {
          char h = *p;
          v = v * 16 + (unsigned)(h >= '0' && h <= '9' ? h - '0' : h >= 'a' && h <= 'f' ? h - 'a' + 10
                                   : h >= 'A' && h <= 'F' ? h - 'A' + 10 : 0);
        }
        c = v < 0x80 ? (char)v : '?';
      } else c = e == 'n' ? '\n' : e == 't' ? '\t' : e == 'r' ? '\r' : e == 'b' ? '\b' : e == 'f' ? '\f' : ' ';
    }
    if (n + 1 < cap) out[n++] = c;
  }
  if (*p != '"') return false;
  out[n] = 0;
  return true;
}
