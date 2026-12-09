/* Diagram native Text flow: checked UTF-8 scalar execution. */
#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <inttypes.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <pthread.h>
#define ARG_WIDTH 12
#define OUT_WIDTH 1
static const char *diagram_digest = "71f5758e4f67d484a384a25bcc6ad8e93ec5a15df9b48bce2bc14d6a43d02894";
#define DIAGRAM_STACK_BYTES ((size_t)512 << 20)
static uintptr_t diagram_stack_base;
static size_t diagram_stack_budget;
static inline int diagram_stack_exhausted(void) {
  char marker;
  uintptr_t here = (uintptr_t)&marker;
  if (!diagram_stack_base) return 0;
  return (here < diagram_stack_base ? diagram_stack_base - here : here - diagram_stack_base) > diagram_stack_budget;
}

typedef struct { int64_t n; const unsigned char *s; size_t len; } Value;
#define DIAGRAM_MAYBE_UNUSED __attribute__((unused))

static inline DIAGRAM_MAYBE_UNUSED int text_alloc(size_t len, size_t *memory, unsigned char **out) {
  if (len == SIZE_MAX || len + 1 > *memory) return 6;
  unsigned char *p = malloc(len + 1);
  if (!p) return 6;
  *memory -= len + 1;
  p[len] = 0;
  *out = p;
  return 0;
}

static inline DIAGRAM_MAYBE_UNUSED int utf8_step(const unsigned char *s, size_t len, size_t *at, uint32_t *cp) {
  size_t i = *at;
  if (i >= len) return 0;
  unsigned b0 = s[i];
  unsigned width;
  uint32_t value;
  if (b0 < 0x80) { width = 1; value = b0; }
  else if (b0 >= 0xC2 && b0 <= 0xDF) { width = 2; value = b0 & 0x1F; }
  else if (b0 >= 0xE0 && b0 <= 0xEF) { width = 3; value = b0 & 0x0F; }
  else if (b0 >= 0xF0 && b0 <= 0xF4) { width = 4; value = b0 & 0x07; }
  else return 0;
  if (width > len - i) return 0;
  for (unsigned j = 1; j < width; ++j) {
    unsigned b = s[i + j];
    if ((b & 0xC0) != 0x80) return 0;
    value = (value << 6) | (b & 0x3F);
  }
  if ((width == 3 && value < 0x800) || (width == 4 && value < 0x10000) ||
      (value >= 0xD800 && value <= 0xDFFF) || value > 0x10FFFF) return 0;
  *at = i + width;
  *cp = value;
  return 1;
}

static inline DIAGRAM_MAYBE_UNUSED int valid_utf8(const unsigned char *s, size_t len) {
  size_t at = 0;
  uint32_t cp;
  while (at < len) if (!utf8_step(s, len, &at, &cp)) return 0;
  return 1;
}

static inline DIAGRAM_MAYBE_UNUSED int text_concat(Value a, Value b, Value *out, size_t *memory) {
  if (b.len > SIZE_MAX - a.len) return 6;
  size_t len = a.len + b.len;
  unsigned char *p;
  if (text_alloc(len, memory, &p)) return 6;
  memcpy(p, a.s, a.len);
  memcpy(p + a.len, b.s, b.len);
  out->s = p;
  out->len = len;
  return 0;
}

static inline DIAGRAM_MAYBE_UNUSED int text_reverse(Value input, Value *out, size_t *memory) {
  unsigned char *p;
  if (text_alloc(input.len, memory, &p)) return 6;
  size_t end = input.len, at = 0;
  while (end) {
    size_t start = end - 1;
    while (start && (input.s[start] & 0xC0) == 0x80) --start;
    size_t width = end - start;
    memcpy(p + at, input.s + start, width);
    at += width;
    end = start;
  }
  out->s = p;
  out->len = input.len;
  return 0;
}

static inline DIAGRAM_MAYBE_UNUSED int text_length(Value input, Value *out) {
  int64_t count = 0;
  for (size_t i = 0; i < input.len; ++i)
    if ((input.s[i] & 0xC0) != 0x80) {
      if (count == INT64_MAX) return 1;
      ++count;
    }
  out->n = count;
  return 0;
}

static inline DIAGRAM_MAYBE_UNUSED int text_from_int(Value input, Value *out, size_t *memory) {
  char buffer[32];
  int written = snprintf(buffer, sizeof buffer, "%" PRId64, input.n);
  if (written < 0 || (size_t)written >= sizeof buffer) return 6;
  unsigned char *p;
  if (text_alloc((size_t)written, memory, &p)) return 6;
  memcpy(p, buffer, (size_t)written);
  out->s = p;
  out->len = (size_t)written;
  return 0;
}

static inline DIAGRAM_MAYBE_UNUSED void json_text(Value value) {
  static const char hex[] = "0123456789abcdef";
  fputc('"', stdout);
  for (size_t i = 0; i < value.len; ++i) {
    unsigned c = value.s[i];
    if (c == '"' || c == '\\') { fputc('\\', stdout); fputc((int)c, stdout); }
    else if (c < 0x20) {
      fputs("\\u00", stdout);
      fputc(hex[(c >> 4) & 15], stdout);
      fputc(hex[c & 15], stdout);
    } else fputc((int)c, stdout);
  }
  fputc('"', stdout);
}
static int run_block(int block, const Value *initial, Value *out, uint64_t *fuel, unsigned depth, size_t *memory) {
  (void)depth; (void)memory;
  Value args[ARG_WIDTH] = {0};
  for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = initial[i];
  for (;;) {
    switch (block) {
      case 0: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.s=(const unsigned char*)"", .len=0};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        next[3] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 11;
        continue;
      }
      case 1: {
        Value r0 = args[0];
        if (!*fuel) return 3;
        --*fuel;
        Value r1 = {.n=INT64_C(65)};
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=r0.n >= r1.n};
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r0;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 12;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r0;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 13;
          continue;
        }
      }
      case 2: {
        Value r0 = args[0];
        if (!*fuel) return 3;
        --*fuel;
        Value r1 = {.n=INT64_C(48)};
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=r0.n >= r1.n};
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r0;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 23;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r0;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 24;
          continue;
        }
      }
      case 3: {
        Value r0 = args[0];
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca1[ARG_WIDTH] = {0};
        ca1[0] = r0;
        Value cr1[1] = {0};
        int status1 = run_block(1, ca1, cr1, fuel, depth + 1, memory);
        if (status1) return status1;
        Value r1 = cr1[0];
        if (!*fuel) return 3;
        --*fuel;
        if (r1.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r0;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 25;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r0;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 26;
          continue;
        }
      }
      case 4: {
        Value r0 = args[0];
        if (!*fuel) return 3;
        --*fuel;
        Value r1 = {.n=INT64_C(9)};
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=r0.n >= r1.n};
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r0;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 27;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r0;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 28;
          continue;
        }
      }
      case 5: {
        Value r0 = args[0];
        if (!*fuel) return 3;
        --*fuel;
        Value r1 = {.n=INT64_C(40)};
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=r0.n == r1.n};
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r0;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 65;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r0;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 66;
          continue;
        }
      }
      case 6: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.s=(const unsigned char*)"\072", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r0.len == r2.len && (!r0.len || !memcmp(r0.s, r2.s, r0.len))};
        if (!*fuel) return 3;
        --*fuel;
        if (r3.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r0;
          next[3] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 118;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r0;
          next[3] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 119;
          continue;
        }
      }
      case 7: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=-1};
        if (r1.n >= 0) {
          size_t char_pos3 = 0;
          int64_t char_index3 = 0;
          uint32_t char_cp3;
          while (char_pos3 < r0.len && char_index3 < r1.n) {
            if (!utf8_step(r0.s, r0.len, &char_pos3, &char_cp3)) return 6;
            ++char_index3;
          }
          if (char_pos3 < r0.len) {
            if (!utf8_step(r0.s, r0.len, &char_pos3, &char_cp3)) return 6;
            r3.n = (int64_t)char_cp3;
          }
        }
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=r3.n < r4.n};
        if (!*fuel) return 3;
        --*fuel;
        if (r5.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r0;
          next[4] = r1;
          next[5] = r2;
          next[6] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 167;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r0;
          next[4] = r1;
          next[5] = r2;
          next[6] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 168;
          continue;
        }
      }
      case 8: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.s=(const unsigned char*)"", .len=0};
        if (r1.n >= 0) {
          size_t char_pos2 = 0;
          int64_t char_index2 = 0;
          uint32_t char_cp2;
          while (char_pos2 < r0.len && char_index2 < r1.n) {
            if (!utf8_step(r0.s, r0.len, &char_pos2, &char_cp2)) return 6;
            ++char_index2;
          }
          if (char_pos2 < r0.len) {
            size_t char_start2 = char_pos2;
            if (!utf8_step(r0.s, r0.len, &char_pos2, &char_cp2)) return 6;
            r2.s = r0.s + char_start2;
            r2.len = char_pos2 - char_start2;
          }
        }
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.s=(const unsigned char*)"", .len=0};
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=r2.len == r3.len && (!r2.len || !memcmp(r2.s, r3.s, r2.len))};
        if (!*fuel) return 3;
        --*fuel;
        if (r4.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r0;
          next[3] = r1;
          next[4] = r2;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 184;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r0;
          next[3] = r1;
          next[4] = r2;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 185;
          continue;
        }
      }
      case 9: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.s=(const unsigned char*)"", .len=0};
        if (r1.n >= 0) {
          size_t char_pos2 = 0;
          int64_t char_index2 = 0;
          uint32_t char_cp2;
          while (char_pos2 < r0.len && char_index2 < r1.n) {
            if (!utf8_step(r0.s, r0.len, &char_pos2, &char_cp2)) return 6;
            ++char_index2;
          }
          if (char_pos2 < r0.len) {
            size_t char_start2 = char_pos2;
            if (!utf8_step(r0.s, r0.len, &char_pos2, &char_cp2)) return 6;
            r2.s = r0.s + char_start2;
            r2.len = char_pos2 - char_start2;
          }
        }
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.s=(const unsigned char*)"", .len=0};
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=r2.len == r3.len && (!r2.len || !memcmp(r2.s, r3.s, r2.len))};
        if (!*fuel) return 3;
        --*fuel;
        if (r4.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r0;
          next[3] = r1;
          next[4] = r2;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 189;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r0;
          next[3] = r1;
          next[4] = r2;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 190;
          continue;
        }
      }
      case 10: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {0};
        int text_status2 = text_from_int(r0, &r2, memory);
        if (text_status2) return text_status2;
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.s=(const unsigned char*)"\072", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {0};
        int text_status4 = text_concat(r2, r3, &r4, memory);
        if (text_status4) return text_status4;
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {0};
        if (__builtin_sub_overflow(r1.n, r0.n, &r5.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {0};
        int text_status6 = text_from_int(r5, &r6, memory);
        if (text_status6) return text_status6;
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {0};
        int text_status7 = text_concat(r4, r6, &r7, memory);
        if (text_status7) return text_status7;
        if (!*fuel) return 3;
        --*fuel;
        Value r8 = {.s=(const unsigned char*)"\073", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r9 = {0};
        int text_status9 = text_concat(r7, r8, &r9, memory);
        if (text_status9) return text_status9;
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r9;
        return 0;
      }
      case 11: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {0};
        int text_status4 = text_length(r0, &r4);
        if (text_status4) return text_status4;
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=r1.n == r4.n};
        if (!*fuel) return 3;
        --*fuel;
        if (r5.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r0;
          next[5] = r1;
          next[6] = r2;
          next[7] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 203;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r0;
          next[5] = r1;
          next[6] = r2;
          next[7] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 204;
          continue;
        }
      }
      case 12: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(90)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n <= r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 14;
        continue;
      }
      case 13: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 14;
        continue;
      }
      case 14: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 15;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 16;
          continue;
        }
      }
      case 15: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 17;
        continue;
      }
      case 16: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(97)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n >= r2.n};
        if (!*fuel) return 3;
        --*fuel;
        if (r3.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 18;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 19;
          continue;
        }
      }
      case 17: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 21;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 22;
          continue;
        }
      }
      case 18: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(122)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n <= r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 20;
        continue;
      }
      case 19: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 20;
        continue;
      }
      case 20: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 17;
        continue;
      }
      case 21: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r2;
        return 0;
      }
      case 22: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(95)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r3;
        return 0;
      }
      case 23: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(57)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n <= r2.n};
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r3;
        return 0;
      }
      case 24: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r2;
        return 0;
      }
      case 25: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r2;
        return 0;
      }
      case 26: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r1;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 2;
        continue;
      }
      case 27: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(13)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n <= r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 29;
        continue;
      }
      case 28: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 29;
        continue;
      }
      case 29: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 30;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 31;
          continue;
        }
      }
      case 30: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 32;
        continue;
      }
      case 31: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(28)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n >= r2.n};
        if (!*fuel) return 3;
        --*fuel;
        if (r3.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 33;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 34;
          continue;
        }
      }
      case 32: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 36;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 37;
          continue;
        }
      }
      case 33: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(32)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n <= r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 35;
        continue;
      }
      case 34: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 35;
        continue;
      }
      case 35: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 32;
        continue;
      }
      case 36: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 38;
        continue;
      }
      case 37: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(133)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 38;
        continue;
      }
      case 38: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 39;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 40;
          continue;
        }
      }
      case 39: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 41;
        continue;
      }
      case 40: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(160)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 41;
        continue;
      }
      case 41: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 42;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 43;
          continue;
        }
      }
      case 42: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 44;
        continue;
      }
      case 43: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(5760)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 44;
        continue;
      }
      case 44: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 45;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 46;
          continue;
        }
      }
      case 45: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 47;
        continue;
      }
      case 46: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(8192)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n >= r2.n};
        if (!*fuel) return 3;
        --*fuel;
        if (r3.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 48;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 49;
          continue;
        }
      }
      case 47: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 51;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 52;
          continue;
        }
      }
      case 48: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(8202)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n <= r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 50;
        continue;
      }
      case 49: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 50;
        continue;
      }
      case 50: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 47;
        continue;
      }
      case 51: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 53;
        continue;
      }
      case 52: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(8232)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 53;
        continue;
      }
      case 53: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 54;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 55;
          continue;
        }
      }
      case 54: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 56;
        continue;
      }
      case 55: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(8233)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 56;
        continue;
      }
      case 56: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 57;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 58;
          continue;
        }
      }
      case 57: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 59;
        continue;
      }
      case 58: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(8239)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 59;
        continue;
      }
      case 59: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 60;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 61;
          continue;
        }
      }
      case 60: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 62;
        continue;
      }
      case 61: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(8287)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 62;
        continue;
      }
      case 62: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 63;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 64;
          continue;
        }
      }
      case 63: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r2;
        return 0;
      }
      case 64: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(12288)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r3;
        return 0;
      }
      case 65: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 67;
        continue;
      }
      case 66: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(41)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 67;
        continue;
      }
      case 67: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 68;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 69;
          continue;
        }
      }
      case 68: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 70;
        continue;
      }
      case 69: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(123)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 70;
        continue;
      }
      case 70: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 71;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 72;
          continue;
        }
      }
      case 71: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 73;
        continue;
      }
      case 72: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(125)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 73;
        continue;
      }
      case 73: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 74;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 75;
          continue;
        }
      }
      case 74: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 76;
        continue;
      }
      case 75: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(91)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 76;
        continue;
      }
      case 76: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 77;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 78;
          continue;
        }
      }
      case 77: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 79;
        continue;
      }
      case 78: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(93)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 79;
        continue;
      }
      case 79: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 80;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 81;
          continue;
        }
      }
      case 80: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 82;
        continue;
      }
      case 81: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(60)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 82;
        continue;
      }
      case 82: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 83;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 84;
          continue;
        }
      }
      case 83: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 85;
        continue;
      }
      case 84: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(62)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 85;
        continue;
      }
      case 85: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 86;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 87;
          continue;
        }
      }
      case 86: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 88;
        continue;
      }
      case 87: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(58)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 88;
        continue;
      }
      case 88: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 89;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 90;
          continue;
        }
      }
      case 89: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 91;
        continue;
      }
      case 90: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(46)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 91;
        continue;
      }
      case 91: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 92;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 93;
          continue;
        }
      }
      case 92: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 94;
        continue;
      }
      case 93: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(44)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 94;
        continue;
      }
      case 94: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 95;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 96;
          continue;
        }
      }
      case 95: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 97;
        continue;
      }
      case 96: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(59)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 97;
        continue;
      }
      case 97: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 98;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 99;
          continue;
        }
      }
      case 98: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 100;
        continue;
      }
      case 99: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(61)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 100;
        continue;
      }
      case 100: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 101;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 102;
          continue;
        }
      }
      case 101: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 103;
        continue;
      }
      case 102: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(124)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 103;
        continue;
      }
      case 103: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 104;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 105;
          continue;
        }
      }
      case 104: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 106;
        continue;
      }
      case 105: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(43)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 106;
        continue;
      }
      case 106: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 107;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 108;
          continue;
        }
      }
      case 107: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 109;
        continue;
      }
      case 108: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(42)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 109;
        continue;
      }
      case 109: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 110;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 111;
          continue;
        }
      }
      case 110: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 112;
        continue;
      }
      case 111: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(47)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 112;
        continue;
      }
      case 112: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 113;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 114;
          continue;
        }
      }
      case 113: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 115;
        continue;
      }
      case 114: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(37)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r3;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 115;
        continue;
      }
      case 115: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        if (r2.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 116;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 117;
          continue;
        }
      }
      case 116: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r2;
        return 0;
      }
      case 117: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(45)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r1.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r3;
        return 0;
      }
      case 118: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.s=(const unsigned char*)"\072", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=r3.len == r4.len && (!r3.len || !memcmp(r3.s, r4.s, r3.len))};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r5;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 120;
        continue;
      }
      case 119: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 120;
        continue;
      }
      case 120: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        if (r4.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 121;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 122;
          continue;
        }
      }
      case 121: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 123;
        continue;
      }
      case 122: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.s=(const unsigned char*)"\055", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=r2.len == r4.len && (!r2.len || !memcmp(r2.s, r4.s, r2.len))};
        if (!*fuel) return 3;
        --*fuel;
        if (r5.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 124;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 125;
          continue;
        }
      }
      case 123: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        if (r4.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 127;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 128;
          continue;
        }
      }
      case 124: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.s=(const unsigned char*)"\076", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=r3.len == r4.len && (!r3.len || !memcmp(r3.s, r4.s, r3.len))};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r5;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 126;
        continue;
      }
      case 125: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 126;
        continue;
      }
      case 126: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 123;
        continue;
      }
      case 127: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 129;
        continue;
      }
      case 128: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.s=(const unsigned char*)"\075", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=r2.len == r4.len && (!r2.len || !memcmp(r2.s, r4.s, r2.len))};
        if (!*fuel) return 3;
        --*fuel;
        if (r5.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 130;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 131;
          continue;
        }
      }
      case 129: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        if (r4.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 133;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 134;
          continue;
        }
      }
      case 130: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.s=(const unsigned char*)"\075", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=r3.len == r4.len && (!r3.len || !memcmp(r3.s, r4.s, r3.len))};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r5;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 132;
        continue;
      }
      case 131: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 132;
        continue;
      }
      case 132: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 129;
        continue;
      }
      case 133: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 135;
        continue;
      }
      case 134: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.s=(const unsigned char*)"\041", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=r2.len == r4.len && (!r2.len || !memcmp(r2.s, r4.s, r2.len))};
        if (!*fuel) return 3;
        --*fuel;
        if (r5.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 136;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 137;
          continue;
        }
      }
      case 135: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        if (r4.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 139;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 140;
          continue;
        }
      }
      case 136: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.s=(const unsigned char*)"\075", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=r3.len == r4.len && (!r3.len || !memcmp(r3.s, r4.s, r3.len))};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r5;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 138;
        continue;
      }
      case 137: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 138;
        continue;
      }
      case 138: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 135;
        continue;
      }
      case 139: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 141;
        continue;
      }
      case 140: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.s=(const unsigned char*)"\074", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=r2.len == r4.len && (!r2.len || !memcmp(r2.s, r4.s, r2.len))};
        if (!*fuel) return 3;
        --*fuel;
        if (r5.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 142;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 143;
          continue;
        }
      }
      case 141: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        if (r4.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 145;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 146;
          continue;
        }
      }
      case 142: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.s=(const unsigned char*)"\075", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=r3.len == r4.len && (!r3.len || !memcmp(r3.s, r4.s, r3.len))};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r5;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 144;
        continue;
      }
      case 143: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 144;
        continue;
      }
      case 144: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 141;
        continue;
      }
      case 145: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 147;
        continue;
      }
      case 146: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.s=(const unsigned char*)"\076", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=r2.len == r4.len && (!r2.len || !memcmp(r2.s, r4.s, r2.len))};
        if (!*fuel) return 3;
        --*fuel;
        if (r5.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 148;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 149;
          continue;
        }
      }
      case 147: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        if (r4.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 151;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 152;
          continue;
        }
      }
      case 148: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.s=(const unsigned char*)"\075", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=r3.len == r4.len && (!r3.len || !memcmp(r3.s, r4.s, r3.len))};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r5;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 150;
        continue;
      }
      case 149: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 150;
        continue;
      }
      case 150: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 147;
        continue;
      }
      case 151: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 153;
        continue;
      }
      case 152: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.s=(const unsigned char*)"\046", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=r2.len == r4.len && (!r2.len || !memcmp(r2.s, r4.s, r2.len))};
        if (!*fuel) return 3;
        --*fuel;
        if (r5.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 154;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 155;
          continue;
        }
      }
      case 153: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        if (r4.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 157;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 158;
          continue;
        }
      }
      case 154: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.s=(const unsigned char*)"\046", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=r3.len == r4.len && (!r3.len || !memcmp(r3.s, r4.s, r3.len))};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r5;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 156;
        continue;
      }
      case 155: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 156;
        continue;
      }
      case 156: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 153;
        continue;
      }
      case 157: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 159;
        continue;
      }
      case 158: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.s=(const unsigned char*)"\174", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=r2.len == r4.len && (!r2.len || !memcmp(r2.s, r4.s, r2.len))};
        if (!*fuel) return 3;
        --*fuel;
        if (r5.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 160;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 161;
          continue;
        }
      }
      case 159: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        if (r4.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 163;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 164;
          continue;
        }
      }
      case 160: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.s=(const unsigned char*)"\174", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=r3.len == r4.len && (!r3.len || !memcmp(r3.s, r4.s, r3.len))};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r5;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 162;
        continue;
      }
      case 161: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 162;
        continue;
      }
      case 162: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 159;
        continue;
      }
      case 163: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r4;
        return 0;
      }
      case 164: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.s=(const unsigned char*)"\053", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=r2.len == r4.len && (!r2.len || !memcmp(r2.s, r4.s, r2.len))};
        if (!*fuel) return 3;
        --*fuel;
        if (r5.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 165;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 166;
          continue;
        }
      }
      case 165: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.s=(const unsigned char*)"\053", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=r3.len == r4.len && (!r3.len || !memcmp(r3.s, r4.s, r3.len))};
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r5;
        return 0;
      }
      case 166: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r4;
        return 0;
      }
      case 167: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r4;
        return 0;
      }
      case 168: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value r8 = {.n=r5.n == r7.n};
        if (!*fuel) return 3;
        --*fuel;
        if (r8.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 169;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 170;
          continue;
        }
      }
      case 169: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca7[ARG_WIDTH] = {0};
        ca7[0] = r6;
        Value cr7[1] = {0};
        int status7 = run_block(4, ca7, cr7, fuel, depth + 1, memory);
        if (status7) return status7;
        Value r7 = cr7[0];
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        next[5] = r5;
        next[6] = r6;
        next[7] = r7;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 171;
        continue;
      }
      case 170: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        next[5] = r5;
        next[6] = r6;
        next[7] = r7;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 171;
        continue;
      }
      case 171: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        if (!*fuel) return 3;
        --*fuel;
        if (r7.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 172;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 173;
          continue;
        }
      }
      case 172: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r8 = {0};
        if (__builtin_add_overflow(r4.n, r7.n, &r8.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r3;
        next[1] = r8;
        next[2] = r5;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 7;
        continue;
      }
      case 173: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r8 = {.n=r5.n == r7.n};
        if (!*fuel) return 3;
        --*fuel;
        if (r8.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 174;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 175;
          continue;
        }
      }
      case 174: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca7[ARG_WIDTH] = {0};
        ca7[0] = r6;
        Value cr7[1] = {0};
        int status7 = run_block(2, ca7, cr7, fuel, depth + 1, memory);
        if (status7) return status7;
        Value r7 = cr7[0];
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        next[5] = r5;
        next[6] = r6;
        next[7] = r7;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 176;
        continue;
      }
      case 175: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        next[5] = r5;
        next[6] = r6;
        next[7] = r7;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 176;
        continue;
      }
      case 176: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        if (!*fuel) return 3;
        --*fuel;
        if (r7.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 177;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 178;
          continue;
        }
      }
      case 177: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r8 = {0};
        if (__builtin_add_overflow(r4.n, r7.n, &r8.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r3;
        next[1] = r8;
        next[2] = r5;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 7;
        continue;
      }
      case 178: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {.n=INT64_C(2)};
        if (!*fuel) return 3;
        --*fuel;
        Value r8 = {.n=r5.n == r7.n};
        if (!*fuel) return 3;
        --*fuel;
        if (r8.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 179;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 180;
          continue;
        }
      }
      case 179: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca7[ARG_WIDTH] = {0};
        ca7[0] = r6;
        Value cr7[1] = {0};
        int status7 = run_block(3, ca7, cr7, fuel, depth + 1, memory);
        if (status7) return status7;
        Value r7 = cr7[0];
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        next[5] = r5;
        next[6] = r6;
        next[7] = r7;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 181;
        continue;
      }
      case 180: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        next[5] = r5;
        next[6] = r6;
        next[7] = r7;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 181;
        continue;
      }
      case 181: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        if (!*fuel) return 3;
        --*fuel;
        if (r7.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 182;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 183;
          continue;
        }
      }
      case 182: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r8 = {0};
        if (__builtin_add_overflow(r4.n, r7.n, &r8.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r3;
        next[1] = r8;
        next[2] = r5;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 7;
        continue;
      }
      case 183: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r4;
        return 0;
      }
      case 184: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        next[5] = r5;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 186;
        continue;
      }
      case 185: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.s=(const unsigned char*)"\012", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {.n=r4.len == r5.len && (!r4.len || !memcmp(r4.s, r5.s, r4.len))};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        next[5] = r6;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 186;
        continue;
      }
      case 186: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        if (!*fuel) return 3;
        --*fuel;
        if (r5.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 187;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 188;
          continue;
        }
      }
      case 187: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r3;
        return 0;
      }
      case 188: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {0};
        if (__builtin_add_overflow(r3.n, r5.n, &r6.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r2;
        next[1] = r6;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 8;
        continue;
      }
      case 189: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        next[5] = r5;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 191;
        continue;
      }
      case 190: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.s=(const unsigned char*)"\012", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {.n=r4.len == r5.len && (!r4.len || !memcmp(r4.s, r5.s, r4.len))};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        next[5] = r6;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 191;
        continue;
      }
      case 191: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        if (!*fuel) return 3;
        --*fuel;
        if (r5.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 192;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 193;
          continue;
        }
      }
      case 192: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {0};
        if (__builtin_sub_overflow(INT64_C(0), r5.n, &r6.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r6;
        return 0;
      }
      case 193: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.s=(const unsigned char*)"\042", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {.n=r4.len == r5.len && (!r4.len || !memcmp(r4.s, r5.s, r4.len))};
        if (!*fuel) return 3;
        --*fuel;
        if (r6.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 194;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 195;
          continue;
        }
      }
      case 194: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {0};
        if (__builtin_add_overflow(r3.n, r5.n, &r6.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r6;
        return 0;
      }
      case 195: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.s=(const unsigned char*)"\134", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {.n=r4.len == r5.len && (!r4.len || !memcmp(r4.s, r5.s, r4.len))};
        if (!*fuel) return 3;
        --*fuel;
        if (r6.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 196;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 197;
          continue;
        }
      }
      case 196: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {0};
        if (__builtin_add_overflow(r3.n, r5.n, &r6.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {.s=(const unsigned char*)"", .len=0};
        if (r6.n >= 0) {
          size_t char_pos7 = 0;
          int64_t char_index7 = 0;
          uint32_t char_cp7;
          while (char_pos7 < r2.len && char_index7 < r6.n) {
            if (!utf8_step(r2.s, r2.len, &char_pos7, &char_cp7)) return 6;
            ++char_index7;
          }
          if (char_pos7 < r2.len) {
            size_t char_start7 = char_pos7;
            if (!utf8_step(r2.s, r2.len, &char_pos7, &char_cp7)) return 6;
            r7.s = r2.s + char_start7;
            r7.len = char_pos7 - char_start7;
          }
        }
        if (!*fuel) return 3;
        --*fuel;
        Value r8 = {.s=(const unsigned char*)"", .len=0};
        if (!*fuel) return 3;
        --*fuel;
        Value r9 = {.n=r7.len == r8.len && (!r7.len || !memcmp(r7.s, r8.s, r7.len))};
        if (!*fuel) return 3;
        --*fuel;
        if (r9.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r7;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 198;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r7;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 199;
          continue;
        }
      }
      case 197: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {0};
        if (__builtin_add_overflow(r3.n, r5.n, &r6.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r2;
        next[1] = r6;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 9;
        continue;
      }
      case 198: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        next[5] = r5;
        next[6] = r6;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 200;
        continue;
      }
      case 199: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {.s=(const unsigned char*)"\012", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {.n=r5.len == r6.len && (!r5.len || !memcmp(r5.s, r6.s, r5.len))};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        next[5] = r5;
        next[6] = r7;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 200;
        continue;
      }
      case 200: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        if (!*fuel) return 3;
        --*fuel;
        if (r6.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 201;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 202;
          continue;
        }
      }
      case 201: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {0};
        if (__builtin_sub_overflow(INT64_C(0), r6.n, &r7.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r7;
        return 0;
      }
      case 202: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {.n=INT64_C(2)};
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {0};
        if (__builtin_add_overflow(r3.n, r6.n, &r7.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r2;
        next[1] = r7;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 9;
        continue;
      }
      case 203: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        if (!*fuel) return 3;
        --*fuel;
        Value r8 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        next[5] = r5;
        next[6] = r6;
        next[7] = r7;
        next[8] = r8;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 205;
        continue;
      }
      case 204: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        if (!*fuel) return 3;
        --*fuel;
        Value r8 = {.n=r5.n >= r7.n};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        next[5] = r5;
        next[6] = r6;
        next[7] = r7;
        next[8] = r8;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 205;
        continue;
      }
      case 205: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        Value r8 = args[8];
        if (!*fuel) return 3;
        --*fuel;
        if (r8.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          next[7] = r7;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 206;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          next[7] = r7;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 207;
          continue;
        }
      }
      case 206: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r6;
        return 0;
      }
      case 207: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        if (!*fuel) return 3;
        --*fuel;
        Value r8 = {.n=-1};
        if (r5.n >= 0) {
          size_t char_pos8 = 0;
          int64_t char_index8 = 0;
          uint32_t char_cp8;
          while (char_pos8 < r4.len && char_index8 < r5.n) {
            if (!utf8_step(r4.s, r4.len, &char_pos8, &char_cp8)) return 6;
            ++char_index8;
          }
          if (char_pos8 < r4.len) {
            if (!utf8_step(r4.s, r4.len, &char_pos8, &char_cp8)) return 6;
            r8.n = (int64_t)char_cp8;
          }
        }
        if (!*fuel) return 3;
        --*fuel;
        Value r9 = {.s=(const unsigned char*)"", .len=0};
        if (r5.n >= 0) {
          size_t char_pos9 = 0;
          int64_t char_index9 = 0;
          uint32_t char_cp9;
          while (char_pos9 < r4.len && char_index9 < r5.n) {
            if (!utf8_step(r4.s, r4.len, &char_pos9, &char_cp9)) return 6;
            ++char_index9;
          }
          if (char_pos9 < r4.len) {
            size_t char_start9 = char_pos9;
            if (!utf8_step(r4.s, r4.len, &char_pos9, &char_cp9)) return 6;
            r9.s = r4.s + char_start9;
            r9.len = char_pos9 - char_start9;
          }
        }
        if (!*fuel) return 3;
        --*fuel;
        Value r10 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r11 = {0};
        if (__builtin_add_overflow(r5.n, r10.n, &r11.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        Value r12 = {.s=(const unsigned char*)"", .len=0};
        if (r11.n >= 0) {
          size_t char_pos12 = 0;
          int64_t char_index12 = 0;
          uint32_t char_cp12;
          while (char_pos12 < r4.len && char_index12 < r11.n) {
            if (!utf8_step(r4.s, r4.len, &char_pos12, &char_cp12)) return 6;
            ++char_index12;
          }
          if (char_pos12 < r4.len) {
            size_t char_start12 = char_pos12;
            if (!utf8_step(r4.s, r4.len, &char_pos12, &char_cp12)) return 6;
            r12.s = r4.s + char_start12;
            r12.len = char_pos12 - char_start12;
          }
        }
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca13[ARG_WIDTH] = {0};
        ca13[0] = r8;
        Value cr13[1] = {0};
        int status13 = run_block(4, ca13, cr13, fuel, depth + 1, memory);
        if (status13) return status13;
        Value r13 = cr13[0];
        if (!*fuel) return 3;
        --*fuel;
        if (r13.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          next[7] = r7;
          next[8] = r8;
          next[9] = r9;
          next[10] = r12;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 208;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          next[7] = r7;
          next[8] = r8;
          next[9] = r9;
          next[10] = r12;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 209;
          continue;
        }
      }
      case 208: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        Value r8 = args[8];
        Value r9 = args[9];
        Value r10 = args[10];
        if (!*fuel) return 3;
        --*fuel;
        Value r11 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r12 = {0};
        if (__builtin_add_overflow(r5.n, r11.n, &r12.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        Value r13 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca14[ARG_WIDTH] = {0};
        ca14[0] = r4;
        ca14[1] = r12;
        ca14[2] = r13;
        Value cr14[1] = {0};
        int status14 = run_block(7, ca14, cr14, fuel, depth + 1, memory);
        if (status14) return status14;
        Value r14 = cr14[0];
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca15[ARG_WIDTH] = {0};
        ca15[0] = r5;
        ca15[1] = r14;
        Value cr15[1] = {0};
        int status15 = run_block(10, ca15, cr15, fuel, depth + 1, memory);
        if (status15) return status15;
        Value r15 = cr15[0];
        if (!*fuel) return 3;
        --*fuel;
        Value r16 = {0};
        int text_status16 = text_concat(r6, r15, &r16, memory);
        if (text_status16) return text_status16;
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r4;
        next[1] = r14;
        next[2] = r16;
        next[3] = r7;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 11;
        continue;
      }
      case 209: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        Value r8 = args[8];
        Value r9 = args[9];
        Value r10 = args[10];
        if (!*fuel) return 3;
        --*fuel;
        Value r11 = {.n=INT64_C(47)};
        if (!*fuel) return 3;
        --*fuel;
        Value r12 = {.n=r8.n == r11.n};
        if (!*fuel) return 3;
        --*fuel;
        if (r12.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          next[7] = r7;
          next[8] = r8;
          next[9] = r9;
          next[10] = r10;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 210;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          next[7] = r7;
          next[8] = r8;
          next[9] = r9;
          next[10] = r10;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 211;
          continue;
        }
      }
      case 210: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        Value r8 = args[8];
        Value r9 = args[9];
        Value r10 = args[10];
        if (!*fuel) return 3;
        --*fuel;
        Value r11 = {.s=(const unsigned char*)"\057", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r12 = {.n=r10.len == r11.len && (!r10.len || !memcmp(r10.s, r11.s, r10.len))};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        next[5] = r5;
        next[6] = r6;
        next[7] = r7;
        next[8] = r8;
        next[9] = r9;
        next[10] = r10;
        next[11] = r12;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 212;
        continue;
      }
      case 211: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        Value r8 = args[8];
        Value r9 = args[9];
        Value r10 = args[10];
        if (!*fuel) return 3;
        --*fuel;
        Value r11 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r0;
        next[1] = r1;
        next[2] = r2;
        next[3] = r3;
        next[4] = r4;
        next[5] = r5;
        next[6] = r6;
        next[7] = r7;
        next[8] = r8;
        next[9] = r9;
        next[10] = r10;
        next[11] = r11;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 212;
        continue;
      }
      case 212: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        Value r8 = args[8];
        Value r9 = args[9];
        Value r10 = args[10];
        Value r11 = args[11];
        if (!*fuel) return 3;
        --*fuel;
        if (r11.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          next[7] = r7;
          next[8] = r8;
          next[9] = r9;
          next[10] = r10;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 213;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          next[7] = r7;
          next[8] = r8;
          next[9] = r9;
          next[10] = r10;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 214;
          continue;
        }
      }
      case 213: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        Value r8 = args[8];
        Value r9 = args[9];
        Value r10 = args[10];
        if (!*fuel) return 3;
        --*fuel;
        Value r11 = {.n=INT64_C(2)};
        if (!*fuel) return 3;
        --*fuel;
        Value r12 = {0};
        if (__builtin_add_overflow(r5.n, r11.n, &r12.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca13[ARG_WIDTH] = {0};
        ca13[0] = r4;
        ca13[1] = r12;
        Value cr13[1] = {0};
        int status13 = run_block(8, ca13, cr13, fuel, depth + 1, memory);
        if (status13) return status13;
        Value r13 = cr13[0];
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca14[ARG_WIDTH] = {0};
        ca14[0] = r5;
        ca14[1] = r13;
        Value cr14[1] = {0};
        int status14 = run_block(10, ca14, cr14, fuel, depth + 1, memory);
        if (status14) return status14;
        Value r14 = cr14[0];
        if (!*fuel) return 3;
        --*fuel;
        Value r15 = {0};
        int text_status15 = text_concat(r6, r14, &r15, memory);
        if (text_status15) return text_status15;
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r4;
        next[1] = r13;
        next[2] = r15;
        next[3] = r7;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 11;
        continue;
      }
      case 214: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        Value r8 = args[8];
        Value r9 = args[9];
        Value r10 = args[10];
        if (!*fuel) return 3;
        --*fuel;
        Value r11 = {.n=INT64_C(34)};
        if (!*fuel) return 3;
        --*fuel;
        Value r12 = {.n=r8.n == r11.n};
        if (!*fuel) return 3;
        --*fuel;
        if (r12.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          next[7] = r7;
          next[8] = r8;
          next[9] = r9;
          next[10] = r10;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 215;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          next[7] = r7;
          next[8] = r8;
          next[9] = r9;
          next[10] = r10;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 216;
          continue;
        }
      }
      case 215: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        Value r8 = args[8];
        Value r9 = args[9];
        Value r10 = args[10];
        if (!*fuel) return 3;
        --*fuel;
        Value r11 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r12 = {0};
        if (__builtin_add_overflow(r5.n, r11.n, &r12.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca13[ARG_WIDTH] = {0};
        ca13[0] = r4;
        ca13[1] = r12;
        Value cr13[1] = {0};
        int status13 = run_block(9, ca13, cr13, fuel, depth + 1, memory);
        if (status13) return status13;
        Value r13 = cr13[0];
        if (!*fuel) return 3;
        --*fuel;
        Value r14 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value r15 = {.n=r13.n < r14.n};
        if (!*fuel) return 3;
        --*fuel;
        if (r15.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          next[7] = r7;
          next[8] = r8;
          next[9] = r9;
          next[10] = r10;
          next[11] = r13;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 217;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          next[7] = r7;
          next[8] = r8;
          next[9] = r9;
          next[10] = r10;
          next[11] = r13;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 218;
          continue;
        }
      }
      case 216: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        Value r8 = args[8];
        Value r9 = args[9];
        Value r10 = args[10];
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca11[ARG_WIDTH] = {0};
        ca11[0] = r8;
        Value cr11[1] = {0};
        int status11 = run_block(2, ca11, cr11, fuel, depth + 1, memory);
        if (status11) return status11;
        Value r11 = cr11[0];
        if (!*fuel) return 3;
        --*fuel;
        if (r11.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          next[7] = r7;
          next[8] = r8;
          next[9] = r9;
          next[10] = r10;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 219;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          next[7] = r7;
          next[8] = r8;
          next[9] = r9;
          next[10] = r10;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 220;
          continue;
        }
      }
      case 217: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        Value r8 = args[8];
        Value r9 = args[9];
        Value r10 = args[10];
        Value r11 = args[11];
        if (!*fuel) return 3;
        --*fuel;
        Value r12 = {.s=(const unsigned char*)"\041", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r13 = {0};
        int text_status13 = text_concat(r6, r12, &r13, memory);
        if (text_status13) return text_status13;
        if (!*fuel) return 3;
        --*fuel;
        Value r14 = {0};
        int text_status14 = text_from_int(r5, &r14, memory);
        if (text_status14) return text_status14;
        if (!*fuel) return 3;
        --*fuel;
        Value r15 = {0};
        int text_status15 = text_concat(r13, r14, &r15, memory);
        if (text_status15) return text_status15;
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r15;
        return 0;
      }
      case 218: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        Value r8 = args[8];
        Value r9 = args[9];
        Value r10 = args[10];
        Value r11 = args[11];
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca12[ARG_WIDTH] = {0};
        ca12[0] = r5;
        ca12[1] = r11;
        Value cr12[1] = {0};
        int status12 = run_block(10, ca12, cr12, fuel, depth + 1, memory);
        if (status12) return status12;
        Value r12 = cr12[0];
        if (!*fuel) return 3;
        --*fuel;
        Value r13 = {0};
        int text_status13 = text_concat(r6, r12, &r13, memory);
        if (text_status13) return text_status13;
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r4;
        next[1] = r11;
        next[2] = r13;
        next[3] = r7;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 11;
        continue;
      }
      case 219: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        Value r8 = args[8];
        Value r9 = args[9];
        Value r10 = args[10];
        if (!*fuel) return 3;
        --*fuel;
        Value r11 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r12 = {0};
        if (__builtin_add_overflow(r5.n, r11.n, &r12.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        Value r13 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca14[ARG_WIDTH] = {0};
        ca14[0] = r4;
        ca14[1] = r12;
        ca14[2] = r13;
        Value cr14[1] = {0};
        int status14 = run_block(7, ca14, cr14, fuel, depth + 1, memory);
        if (status14) return status14;
        Value r14 = cr14[0];
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca15[ARG_WIDTH] = {0};
        ca15[0] = r5;
        ca15[1] = r14;
        Value cr15[1] = {0};
        int status15 = run_block(10, ca15, cr15, fuel, depth + 1, memory);
        if (status15) return status15;
        Value r15 = cr15[0];
        if (!*fuel) return 3;
        --*fuel;
        Value r16 = {0};
        int text_status16 = text_concat(r6, r15, &r16, memory);
        if (text_status16) return text_status16;
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r4;
        next[1] = r14;
        next[2] = r16;
        next[3] = r7;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 11;
        continue;
      }
      case 220: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        Value r8 = args[8];
        Value r9 = args[9];
        Value r10 = args[10];
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca11[ARG_WIDTH] = {0};
        ca11[0] = r8;
        Value cr11[1] = {0};
        int status11 = run_block(1, ca11, cr11, fuel, depth + 1, memory);
        if (status11) return status11;
        Value r11 = cr11[0];
        if (!*fuel) return 3;
        --*fuel;
        if (r11.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          next[7] = r7;
          next[8] = r8;
          next[9] = r9;
          next[10] = r10;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 221;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          next[7] = r7;
          next[8] = r8;
          next[9] = r9;
          next[10] = r10;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 222;
          continue;
        }
      }
      case 221: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        Value r8 = args[8];
        Value r9 = args[9];
        Value r10 = args[10];
        if (!*fuel) return 3;
        --*fuel;
        Value r11 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r12 = {0};
        if (__builtin_add_overflow(r5.n, r11.n, &r12.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        Value r13 = {.n=INT64_C(2)};
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca14[ARG_WIDTH] = {0};
        ca14[0] = r4;
        ca14[1] = r12;
        ca14[2] = r13;
        Value cr14[1] = {0};
        int status14 = run_block(7, ca14, cr14, fuel, depth + 1, memory);
        if (status14) return status14;
        Value r14 = cr14[0];
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca15[ARG_WIDTH] = {0};
        ca15[0] = r5;
        ca15[1] = r14;
        Value cr15[1] = {0};
        int status15 = run_block(10, ca15, cr15, fuel, depth + 1, memory);
        if (status15) return status15;
        Value r15 = cr15[0];
        if (!*fuel) return 3;
        --*fuel;
        Value r16 = {0};
        int text_status16 = text_concat(r6, r15, &r16, memory);
        if (text_status16) return text_status16;
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r4;
        next[1] = r14;
        next[2] = r16;
        next[3] = r7;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 11;
        continue;
      }
      case 222: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        Value r8 = args[8];
        Value r9 = args[9];
        Value r10 = args[10];
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca11[ARG_WIDTH] = {0};
        ca11[0] = r9;
        ca11[1] = r10;
        Value cr11[1] = {0};
        int status11 = run_block(6, ca11, cr11, fuel, depth + 1, memory);
        if (status11) return status11;
        Value r11 = cr11[0];
        if (!*fuel) return 3;
        --*fuel;
        if (r11.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          next[7] = r7;
          next[8] = r8;
          next[9] = r9;
          next[10] = r10;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 223;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          next[7] = r7;
          next[8] = r8;
          next[9] = r9;
          next[10] = r10;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 224;
          continue;
        }
      }
      case 223: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        Value r8 = args[8];
        Value r9 = args[9];
        Value r10 = args[10];
        if (!*fuel) return 3;
        --*fuel;
        Value r11 = {.n=INT64_C(2)};
        if (!*fuel) return 3;
        --*fuel;
        Value r12 = {0};
        if (__builtin_add_overflow(r5.n, r11.n, &r12.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        Value r13 = {.n=INT64_C(2)};
        if (!*fuel) return 3;
        --*fuel;
        Value r14 = {0};
        if (__builtin_add_overflow(r5.n, r13.n, &r14.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca15[ARG_WIDTH] = {0};
        ca15[0] = r5;
        ca15[1] = r14;
        Value cr15[1] = {0};
        int status15 = run_block(10, ca15, cr15, fuel, depth + 1, memory);
        if (status15) return status15;
        Value r15 = cr15[0];
        if (!*fuel) return 3;
        --*fuel;
        Value r16 = {0};
        int text_status16 = text_concat(r6, r15, &r16, memory);
        if (text_status16) return text_status16;
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r4;
        next[1] = r12;
        next[2] = r16;
        next[3] = r7;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 11;
        continue;
      }
      case 224: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        Value r8 = args[8];
        Value r9 = args[9];
        Value r10 = args[10];
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca11[ARG_WIDTH] = {0};
        ca11[0] = r8;
        Value cr11[1] = {0};
        int status11 = run_block(5, ca11, cr11, fuel, depth + 1, memory);
        if (status11) return status11;
        Value r11 = cr11[0];
        if (!*fuel) return 3;
        --*fuel;
        if (r11.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          next[7] = r7;
          next[8] = r8;
          next[9] = r9;
          next[10] = r10;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 225;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          next[7] = r7;
          next[8] = r8;
          next[9] = r9;
          next[10] = r10;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 226;
          continue;
        }
      }
      case 225: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        Value r8 = args[8];
        Value r9 = args[9];
        Value r10 = args[10];
        if (!*fuel) return 3;
        --*fuel;
        Value r11 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r12 = {0};
        if (__builtin_add_overflow(r5.n, r11.n, &r12.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        Value r13 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r14 = {0};
        if (__builtin_add_overflow(r5.n, r13.n, &r14.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca15[ARG_WIDTH] = {0};
        ca15[0] = r5;
        ca15[1] = r14;
        Value cr15[1] = {0};
        int status15 = run_block(10, ca15, cr15, fuel, depth + 1, memory);
        if (status15) return status15;
        Value r15 = cr15[0];
        if (!*fuel) return 3;
        --*fuel;
        Value r16 = {0};
        int text_status16 = text_concat(r6, r15, &r16, memory);
        if (text_status16) return text_status16;
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r4;
        next[1] = r12;
        next[2] = r16;
        next[3] = r7;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 11;
        continue;
      }
      case 226: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        Value r7 = args[7];
        Value r8 = args[8];
        Value r9 = args[9];
        Value r10 = args[10];
        if (!*fuel) return 3;
        --*fuel;
        Value r11 = {.s=(const unsigned char*)"\041", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r12 = {0};
        int text_status12 = text_concat(r6, r11, &r12, memory);
        if (text_status12) return text_status12;
        if (!*fuel) return 3;
        --*fuel;
        Value r13 = {0};
        int text_status13 = text_from_int(r5, &r13, memory);
        if (text_status13) return text_status13;
        if (!*fuel) return 3;
        --*fuel;
        Value r14 = {0};
        int text_status14 = text_concat(r12, r13, &r14, memory);
        if (text_status14) return text_status14;
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r14;
        return 0;
      }
      default: return 2;
    }
  }
}
typedef struct { const Value *input; Value *output; uint64_t *fuel; size_t *memory; int status; } DiagramRun;
static void *diagram_run(void *data) {
  DiagramRun *run = data;
  char base;
  diagram_stack_base = (uintptr_t)&base;
  run->status = run_block(0, run->input, run->output, run->fuel, 0, run->memory);
  return NULL;
}
static int diagram_start(DiagramRun *run) {
  pthread_attr_t attr;
  pthread_t thread;
  diagram_stack_budget = DIAGRAM_STACK_BYTES - ((size_t)1 << 20);
  if (!pthread_attr_init(&attr)) {
    int started = !pthread_attr_setstacksize(&attr, DIAGRAM_STACK_BYTES) &&
                  !pthread_create(&thread, &attr, diagram_run, run);
    pthread_attr_destroy(&attr);
    if (started) { pthread_join(thread, NULL); return run->status; }
  }
  diagram_stack_budget = (size_t)4 << 20;
  diagram_run(run);
  return run->status;
}
int main(int argc, char **argv) {
  if (argc == 2 && strcmp(argv[1], "--digest") == 0) { puts(diagram_digest); return 0; }
  if (argc != 4) { fputs("wrong argument count\n", stderr); return 2; }
  Value input[ARG_WIDTH] = {0};
  input[0].s = (const unsigned char*)argv[1];
  input[0].len = strlen(argv[1]);
  if (!valid_utf8(input[0].s, input[0].len)) {
    fputs("expected valid UTF-8 Text argument\n", stderr); return 2;
  }
  char *end1; errno = 0;
  intmax_t value1 = strtoimax(argv[2], &end1, 10);
  if (errno == ERANGE || !argv[2][0] || *end1 || value1 < INT64_MIN || value1 > INT64_MAX) {
    fputs("expected signed 64-bit integer\n", stderr); return 2;
  }
  input[1].n = (int64_t)value1;
  char *end2; errno = 0;
  intmax_t value2 = strtoimax(argv[3], &end2, 10);
  if (errno == ERANGE || !argv[3][0] || *end2 || value2 < INT64_MIN || value2 > INT64_MAX) {
    fputs("expected signed 64-bit integer\n", stderr); return 2;
  }
  input[2].n = (int64_t)value2;
  Value output[OUT_WIDTH] = {0};
  uint64_t fuel = UINT64_MAX;
  const char *fuel_text = getenv("DIAGRAM_FUEL");
  if (fuel_text) {
    char *fuel_end;
    errno = 0;
    uintmax_t fuel_value = strtoumax(fuel_text, &fuel_end, 10);
    if (errno == ERANGE || !fuel_text[0] || *fuel_end || fuel_text[0] == '-' || !fuel_value) {
      fputs("DIAGRAM_FUEL must be a positive integer\n", stderr);
      return 2;
    }
    fuel = (uint64_t)fuel_value;
  }
  size_t memory = 16777216;
  DiagramRun run = {input, output, &fuel, &memory, 0};
  int status = diagram_start(&run);
  if (status) {
    const char *errors[] = {"ok", "integer overflow", "invalid block", "fuel exhausted", "call depth exceeded", "integer division by zero", "Text memory limit exhausted", "invalid internal UTF-8 Text"};
    fprintf(stderr, "%s\n", status <= 7 ? errors[status] : "native flow failure");
    return 3;
  }
  fputs("{\"values\":[", stdout);
  json_text(output[0]);
  fputs("]}\n", stdout);
  return 0;
}
