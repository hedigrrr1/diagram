/* Diagram native Text flow: checked UTF-8 scalar execution. */
#include <stdint.h>
#include <inttypes.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#define ARG_WIDTH 14
#define OUT_WIDTH 1
static const char *diagram_digest = "96fb48282dbbac9bc48f4b8e94cbe6bbb59cbc1dd5f065f2e38b23169628c6ad";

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
        if (__builtin_sub_overflow(INT64_C(0), r7.n, &r8.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        Value r9 = {.n=r0.n == r8.n};
        if (!*fuel) return 3;
        --*fuel;
        if (r9.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r3;
          next[4] = r4;
          next[5] = r5;
          next[6] = r6;
          next[7] = r0;
          next[8] = r1;
          next[9] = r2;
          next[10] = r3;
          next[11] = r4;
          next[12] = r5;
          next[13] = r6;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 5;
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
          next[7] = r0;
          next[8] = r1;
          next[9] = r2;
          next[10] = r3;
          next[11] = r4;
          next[12] = r5;
          next[13] = r6;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 6;
          continue;
        }
      }
      case 1: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.n=r0.n == r4.n};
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
          block = 21;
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
          block = 22;
          continue;
        }
      }
      case 2: {
        Value r0 = args[0];
        if (!*fuel) return 3;
        --*fuel;
        Value r1 = {.n=INT64_C(1)};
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
          block = 24;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r0;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 25;
          continue;
        }
      }
      case 3: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.s=(const unsigned char*)"\151\156\164\040\155\141\151\156\050\151\156\164\040\141\162\147\143\054\040\143\150\141\162\040\052\052\141\162\147\166\051\040\173\012", .len=34};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.s=(const unsigned char*)"\040\040\151\146\040\050\141\162\147\143\040\075\075\040\062\040\046\046\040\163\164\162\143\155\160\050\141\162\147\166\133\061\135\054\040\042\055\055\144\151\147\145\163\164\042\051\040\075\075\040\060\051\040\173\040\160\165\164\163\050\144\151\141\147\162\141\155\137\144\151\147\145\163\164\051\073\040\162\145\164\165\162\156\040\060\073\040\175\012", .len=89};
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {0};
        int text_status4 = text_concat(r2, r3, &r4, memory);
        if (text_status4) return text_status4;
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.s=(const unsigned char*)"\040\040\151\146\040\050\141\162\147\143\040\041\075\040", .len=14};
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {0};
        int text_status6 = text_concat(r4, r5, &r6, memory);
        if (text_status6) return text_status6;
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r8 = {0};
        if (__builtin_add_overflow(r1.n, r7.n, &r8.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        Value r9 = {0};
        int text_status9 = text_from_int(r8, &r9, memory);
        if (text_status9) return text_status9;
        if (!*fuel) return 3;
        --*fuel;
        Value r10 = {0};
        int text_status10 = text_concat(r6, r9, &r10, memory);
        if (text_status10) return text_status10;
        if (!*fuel) return 3;
        --*fuel;
        Value r11 = {.s=(const unsigned char*)"\051\040\173\040\146\160\165\164\163\050\042\167\162\157\156\147\040\141\162\147\165\155\145\156\164\040\143\157\165\156\164\134\156\042\054\040\163\164\144\145\162\162\051\073\040\162\145\164\165\162\156\040\062\073\040\175\012", .len=57};
        if (!*fuel) return 3;
        --*fuel;
        Value r12 = {0};
        int text_status12 = text_concat(r10, r11, &r12, memory);
        if (text_status12) return text_status12;
        if (!*fuel) return 3;
        --*fuel;
        Value r13 = {.s=(const unsigned char*)"\040\040", .len=2};
        if (!*fuel) return 3;
        --*fuel;
        Value r14 = {0};
        int text_status14 = text_concat(r12, r13, &r14, memory);
        if (text_status14) return text_status14;
        if (!*fuel) return 3;
        --*fuel;
        Value r15 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r16 = {.n=r0.n == r15.n};
        if (!*fuel) return 3;
        --*fuel;
        if (r16.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r0;
          next[3] = r1;
          next[4] = r14;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 26;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r0;
          next[3] = r1;
          next[4] = r14;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 27;
          continue;
        }
      }
      case 4: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=r0.n == r2.n};
        if (!*fuel) return 3;
        --*fuel;
        if (r3.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r0;
          next[3] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 29;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r0;
          next[3] = r1;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 30;
          continue;
        }
      }
      case 5: {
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
        Value r12 = args[12];
        Value r13 = args[13];
        if (!*fuel) return 3;
        --*fuel;
        if (depth >= 256) return 4;
        Value ca14[ARG_WIDTH] = {0};
        ca14[0] = r8;
        ca14[1] = r9;
        ca14[2] = r10;
        ca14[3] = r11;
        Value cr14[1] = {0};
        int status14 = run_block(1, ca14, cr14, fuel, depth + 1, memory);
        if (status14) return status14;
        Value r14 = cr14[0];
        if (!*fuel) return 3;
        --*fuel;
        Value r15 = {.s=(const unsigned char*)"\037", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r16 = {0};
        int text_status16 = text_concat(r14, r15, &r16, memory);
        if (text_status16) return text_status16;
        if (!*fuel) return 3;
        --*fuel;
        if (depth >= 256) return 4;
        Value ca17[ARG_WIDTH] = {0};
        ca17[0] = r8;
        Value cr17[1] = {0};
        int status17 = run_block(2, ca17, cr17, fuel, depth + 1, memory);
        if (status17) return status17;
        Value r17 = cr17[0];
        if (!*fuel) return 3;
        --*fuel;
        Value r18 = {0};
        int text_status18 = text_concat(r16, r17, &r18, memory);
        if (text_status18) return text_status18;
        if (!*fuel) return 3;
        --*fuel;
        Value r19 = {.s=(const unsigned char*)"\037", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r20 = {0};
        int text_status20 = text_concat(r18, r19, &r20, memory);
        if (text_status20) return text_status20;
        if (!*fuel) return 3;
        --*fuel;
        Value r21 = {.s=(const unsigned char*)"\040\040\040\040\040\040\040\040\151\146\040\050\041\052\146\165\145\154\051\040\162\145\164\165\162\156\040\063\073\012\040\040\040\040\040\040\040\040\055\055\052\146\165\145\154\073", .len=46};
        if (!*fuel) return 3;
        --*fuel;
        Value r22 = {0};
        int text_status22 = text_concat(r20, r21, &r22, memory);
        if (text_status22) return text_status22;
        if (!*fuel) return 3;
        --*fuel;
        Value r23 = {.s=(const unsigned char*)"\037", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r24 = {0};
        int text_status24 = text_concat(r22, r23, &r24, memory);
        if (text_status24) return text_status24;
        if (!*fuel) return 3;
        --*fuel;
        Value r25 = {.s=(const unsigned char*)"\040\040\040\040\040\040\144\145\146\141\165\154\164\072\040\162\145\164\165\162\156\040\062\073\012\040\040\040\040\175\012\040\040\175\012\175", .len=36};
        if (!*fuel) return 3;
        --*fuel;
        Value r26 = {0};
        int text_status26 = text_concat(r24, r25, &r26, memory);
        if (text_status26) return text_status26;
        if (!*fuel) return 3;
        --*fuel;
        Value r27 = {.s=(const unsigned char*)"\037", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r28 = {0};
        int text_status28 = text_concat(r26, r27, &r28, memory);
        if (text_status28) return text_status28;
        if (!*fuel) return 3;
        --*fuel;
        if (depth >= 256) return 4;
        Value ca29[ARG_WIDTH] = {0};
        ca29[0] = r8;
        ca29[1] = r12;
        Value cr29[1] = {0};
        int status29 = run_block(3, ca29, cr29, fuel, depth + 1, memory);
        if (status29) return status29;
        Value r29 = cr29[0];
        if (!*fuel) return 3;
        --*fuel;
        Value r30 = {0};
        int text_status30 = text_concat(r28, r29, &r30, memory);
        if (text_status30) return text_status30;
        if (!*fuel) return 3;
        --*fuel;
        Value r31 = {.s=(const unsigned char*)"\037", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r32 = {0};
        int text_status32 = text_concat(r30, r31, &r32, memory);
        if (text_status32) return text_status32;
        if (!*fuel) return 3;
        --*fuel;
        if (depth >= 256) return 4;
        Value ca33[ARG_WIDTH] = {0};
        ca33[0] = r8;
        ca33[1] = r13;
        Value cr33[1] = {0};
        int status33 = run_block(4, ca33, cr33, fuel, depth + 1, memory);
        if (status33) return status33;
        Value r33 = cr33[0];
        if (!*fuel) return 3;
        --*fuel;
        Value r34 = {0};
        int text_status34 = text_concat(r32, r33, &r34, memory);
        if (text_status34) return text_status34;
        if (!*fuel) return 3;
        --*fuel;
        Value r35 = {.s=(const unsigned char*)"\037", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r36 = {0};
        int text_status36 = text_concat(r34, r35, &r36, memory);
        if (text_status36) return text_status36;
        if (!*fuel) return 3;
        --*fuel;
        Value r37 = {.s=(const unsigned char*)"\040\040\146\160\165\164\163\050\042\135\175\134\156\042\054\040\163\164\144\157\165\164\051\073\012\040\040\162\145\164\165\162\156\040\060\073\012\175\012", .len=39};
        if (!*fuel) return 3;
        --*fuel;
        Value r38 = {0};
        int text_status38 = text_concat(r36, r37, &r38, memory);
        if (text_status38) return text_status38;
        if (!*fuel) return 3;
        --*fuel;
        Value r39 = {.s=(const unsigned char*)"\037", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r40 = {0};
        int text_status40 = text_concat(r38, r39, &r40, memory);
        if (text_status40) return text_status40;
        if (!*fuel) return 3;
        --*fuel;
        Value r41 = {.s=(const unsigned char*)"\040\040\040\040\040\040\175", .len=7};
        if (!*fuel) return 3;
        --*fuel;
        Value r42 = {0};
        int text_status42 = text_concat(r40, r41, &r42, memory);
        if (text_status42) return text_status42;
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r42;
        return 0;
      }
      case 6: {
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
        Value r12 = args[12];
        Value r13 = args[13];
        if (!*fuel) return 3;
        --*fuel;
        Value r14 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value r15 = {.n=r7.n == r14.n};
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
          next[11] = r11;
          next[12] = r12;
          next[13] = r13;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 7;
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
          next[11] = r11;
          next[12] = r12;
          next[13] = r13;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 8;
          continue;
        }
      }
      case 7: {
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
        Value r12 = args[12];
        Value r13 = args[13];
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r8;
        next[1] = r9;
        next[2] = r10;
        next[3] = r11;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 1;
        continue;
      }
      case 8: {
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
        Value r12 = args[12];
        Value r13 = args[13];
        if (!*fuel) return 3;
        --*fuel;
        Value r14 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r15 = {.n=r7.n == r14.n};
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
          next[11] = r11;
          next[12] = r12;
          next[13] = r13;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 9;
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
          next[11] = r11;
          next[12] = r12;
          next[13] = r13;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 10;
          continue;
        }
      }
      case 9: {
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
        Value r12 = args[12];
        Value r13 = args[13];
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r8;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 2;
        continue;
      }
      case 10: {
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
        Value r12 = args[12];
        Value r13 = args[13];
        if (!*fuel) return 3;
        --*fuel;
        Value r14 = {.n=INT64_C(2)};
        if (!*fuel) return 3;
        --*fuel;
        Value r15 = {.n=r7.n == r14.n};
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
          next[11] = r11;
          next[12] = r12;
          next[13] = r13;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 11;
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
          next[11] = r11;
          next[12] = r12;
          next[13] = r13;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 12;
          continue;
        }
      }
      case 11: {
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
        Value r12 = args[12];
        Value r13 = args[13];
        if (!*fuel) return 3;
        --*fuel;
        Value r14 = {.s=(const unsigned char*)"\040\040\040\040\040\040\040\040\151\146\040\050\041\052\146\165\145\154\051\040\162\145\164\165\162\156\040\063\073\012\040\040\040\040\040\040\040\040\055\055\052\146\165\145\154\073", .len=46};
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r14;
        return 0;
      }
      case 12: {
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
        Value r12 = args[12];
        Value r13 = args[13];
        if (!*fuel) return 3;
        --*fuel;
        Value r14 = {.n=INT64_C(3)};
        if (!*fuel) return 3;
        --*fuel;
        Value r15 = {.n=r7.n == r14.n};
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
          next[11] = r11;
          next[12] = r12;
          next[13] = r13;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 13;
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
          next[11] = r11;
          next[12] = r12;
          next[13] = r13;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 14;
          continue;
        }
      }
      case 13: {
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
        Value r12 = args[12];
        Value r13 = args[13];
        if (!*fuel) return 3;
        --*fuel;
        Value r14 = {.s=(const unsigned char*)"\040\040\040\040\040\040\144\145\146\141\165\154\164\072\040\162\145\164\165\162\156\040\062\073\012\040\040\040\040\175\012\040\040\175\012\175", .len=36};
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r14;
        return 0;
      }
      case 14: {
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
        Value r12 = args[12];
        Value r13 = args[13];
        if (!*fuel) return 3;
        --*fuel;
        Value r14 = {.n=INT64_C(4)};
        if (!*fuel) return 3;
        --*fuel;
        Value r15 = {.n=r7.n == r14.n};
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
          next[11] = r11;
          next[12] = r12;
          next[13] = r13;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 15;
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
          next[11] = r11;
          next[12] = r12;
          next[13] = r13;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 16;
          continue;
        }
      }
      case 15: {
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
        Value r12 = args[12];
        Value r13 = args[13];
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r8;
        next[1] = r12;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 3;
        continue;
      }
      case 16: {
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
        Value r12 = args[12];
        Value r13 = args[13];
        if (!*fuel) return 3;
        --*fuel;
        Value r14 = {.n=INT64_C(5)};
        if (!*fuel) return 3;
        --*fuel;
        Value r15 = {.n=r7.n == r14.n};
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
          next[11] = r11;
          next[12] = r12;
          next[13] = r13;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 17;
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
          next[11] = r11;
          next[12] = r12;
          next[13] = r13;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 18;
          continue;
        }
      }
      case 17: {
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
        Value r12 = args[12];
        Value r13 = args[13];
        if (!*fuel) return 3;
        --*fuel;
        Value next[ARG_WIDTH] = {0};
        next[0] = r8;
        next[1] = r13;
        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
        block = 4;
        continue;
      }
      case 18: {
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
        Value r12 = args[12];
        Value r13 = args[13];
        if (!*fuel) return 3;
        --*fuel;
        Value r14 = {.n=INT64_C(6)};
        if (!*fuel) return 3;
        --*fuel;
        Value r15 = {.n=r7.n == r14.n};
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
          next[11] = r11;
          next[12] = r12;
          next[13] = r13;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 19;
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
          next[11] = r11;
          next[12] = r12;
          next[13] = r13;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 20;
          continue;
        }
      }
      case 19: {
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
        Value r12 = args[12];
        Value r13 = args[13];
        if (!*fuel) return 3;
        --*fuel;
        Value r14 = {.s=(const unsigned char*)"\040\040\146\160\165\164\163\050\042\135\175\134\156\042\054\040\163\164\144\157\165\164\051\073\012\040\040\162\145\164\165\162\156\040\060\073\012\175\012", .len=39};
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r14;
        return 0;
      }
      case 20: {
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
        Value r12 = args[12];
        Value r13 = args[13];
        if (!*fuel) return 3;
        --*fuel;
        Value r14 = {.s=(const unsigned char*)"\040\040\040\040\040\040\175", .len=7};
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r14;
        return 0;
      }
      case 21: {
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
        Value r8 = {.s=(const unsigned char*)"\057\052\040\104\151\141\147\162\141\155\040\156\141\164\151\166\145\040\124\145\170\164\040\146\154\157\167\072\040\143\150\145\143\153\145\144\040\125\124\106\055\070\040\163\143\141\154\141\162\040\145\170\145\143\165\164\151\157\156\056\040\052\057", .len=63};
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
        block = 23;
        continue;
      }
      case 22: {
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
        Value r8 = {.s=(const unsigned char*)"\057\052\040\104\151\141\147\162\141\155\040\156\141\164\151\166\145\040\146\154\157\167\040\166\061\072\040\147\145\156\145\162\141\164\145\144\040\146\162\157\155\040\141\040\143\150\145\143\153\145\144\040\146\154\157\167\040\141\162\164\151\146\141\143\164\056\040\052\057", .len=69};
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
        block = 23;
        continue;
      }
      case 23: {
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
        Value r9 = {.s=(const unsigned char*)"\012", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r10 = {0};
        int text_status10 = text_concat(r8, r9, &r10, memory);
        if (text_status10) return text_status10;
        if (!*fuel) return 3;
        --*fuel;
        Value r11 = {.s=(const unsigned char*)"\043\151\156\143\154\165\144\145\040\074\163\164\144\151\156\164\056\150\076\012\043\151\156\143\154\165\144\145\040\074\151\156\164\164\171\160\145\163\056\150\076\012\043\151\156\143\154\165\144\145\040\074\163\164\144\144\145\146\056\150\076\012", .len=62};
        if (!*fuel) return 3;
        --*fuel;
        Value r12 = {0};
        int text_status12 = text_concat(r10, r11, &r12, memory);
        if (text_status12) return text_status12;
        if (!*fuel) return 3;
        --*fuel;
        Value r13 = {.s=(const unsigned char*)"\043\151\156\143\154\165\144\145\040\074\163\164\144\151\157\056\150\076\012\043\151\156\143\154\165\144\145\040\074\163\164\144\154\151\142\056\150\076\012\043\151\156\143\154\165\144\145\040\074\163\164\162\151\156\147\056\150\076\012", .len=59};
        if (!*fuel) return 3;
        --*fuel;
        Value r14 = {0};
        int text_status14 = text_concat(r12, r13, &r14, memory);
        if (text_status14) return text_status14;
        if (!*fuel) return 3;
        --*fuel;
        Value r15 = {.s=(const unsigned char*)"\043\151\156\143\154\165\144\145\040\074\145\162\162\156\157\056\150\076\012", .len=19};
        if (!*fuel) return 3;
        --*fuel;
        Value r16 = {0};
        int text_status16 = text_concat(r14, r15, &r16, memory);
        if (text_status16) return text_status16;
        if (!*fuel) return 3;
        --*fuel;
        Value r17 = {.s=(const unsigned char*)"\043\144\145\146\151\156\145\040\101\122\107\137\127\111\104\124\110\040", .len=18};
        if (!*fuel) return 3;
        --*fuel;
        Value r18 = {0};
        int text_status18 = text_concat(r16, r17, &r18, memory);
        if (text_status18) return text_status18;
        if (!*fuel) return 3;
        --*fuel;
        Value r19 = {0};
        int text_status19 = text_from_int(r5, &r19, memory);
        if (text_status19) return text_status19;
        if (!*fuel) return 3;
        --*fuel;
        Value r20 = {0};
        int text_status20 = text_concat(r18, r19, &r20, memory);
        if (text_status20) return text_status20;
        if (!*fuel) return 3;
        --*fuel;
        Value r21 = {.s=(const unsigned char*)"\012", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r22 = {0};
        int text_status22 = text_concat(r20, r21, &r22, memory);
        if (text_status22) return text_status22;
        if (!*fuel) return 3;
        --*fuel;
        Value r23 = {.s=(const unsigned char*)"\043\144\145\146\151\156\145\040\117\125\124\137\127\111\104\124\110\040", .len=18};
        if (!*fuel) return 3;
        --*fuel;
        Value r24 = {0};
        int text_status24 = text_concat(r22, r23, &r24, memory);
        if (text_status24) return text_status24;
        if (!*fuel) return 3;
        --*fuel;
        Value r25 = {0};
        int text_status25 = text_from_int(r6, &r25, memory);
        if (text_status25) return text_status25;
        if (!*fuel) return 3;
        --*fuel;
        Value r26 = {0};
        int text_status26 = text_concat(r24, r25, &r26, memory);
        if (text_status26) return text_status26;
        if (!*fuel) return 3;
        --*fuel;
        Value r27 = {.s=(const unsigned char*)"\012", .len=1};
        if (!*fuel) return 3;
        --*fuel;
        Value r28 = {0};
        int text_status28 = text_concat(r26, r27, &r28, memory);
        if (text_status28) return text_status28;
        if (!*fuel) return 3;
        --*fuel;
        Value r29 = {.s=(const unsigned char*)"\163\164\141\164\151\143\040\143\157\156\163\164\040\143\150\141\162\040\052\144\151\141\147\162\141\155\137\144\151\147\145\163\164\040\075\040\042", .len=37};
        if (!*fuel) return 3;
        --*fuel;
        Value r30 = {0};
        int text_status30 = text_concat(r28, r29, &r30, memory);
        if (text_status30) return text_status30;
        if (!*fuel) return 3;
        --*fuel;
        Value r31 = {0};
        int text_status31 = text_concat(r30, r7, &r31, memory);
        if (text_status31) return text_status31;
        if (!*fuel) return 3;
        --*fuel;
        Value r32 = {.s=(const unsigned char*)"\042\073", .len=2};
        if (!*fuel) return 3;
        --*fuel;
        Value r33 = {0};
        int text_status33 = text_concat(r31, r32, &r33, memory);
        if (text_status33) return text_status33;
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r33;
        return 0;
      }
      case 24: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.s=(const unsigned char*)"\163\164\141\164\151\143\040\151\156\164\040\162\165\156\137\142\154\157\143\153\050\151\156\164\040\142\154\157\143\153\054\040\143\157\156\163\164\040\126\141\154\165\145\040\052\151\156\151\164\151\141\154\054\040\126\141\154\165\145\040\052\157\165\164\054\040\165\151\156\164\066\064\137\164\040\052\146\165\145\154\054\040\165\156\163\151\147\156\145\144\040\144\145\160\164\150\054\040\163\151\172\145\137\164\040\052\155\145\155\157\162\171\051\040\173\012", .len=116};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.s=(const unsigned char*)"\040\040\050\166\157\151\144\051\144\145\160\164\150\073\040\050\166\157\151\144\051\155\145\155\157\162\171\073\012", .len=29};
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {0};
        int text_status4 = text_concat(r2, r3, &r4, memory);
        if (text_status4) return text_status4;
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.s=(const unsigned char*)"\040\040\126\141\154\165\145\040\141\162\147\163\133\101\122\107\137\127\111\104\124\110\135\040\075\040\173\060\175\073\012", .len=31};
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {0};
        int text_status6 = text_concat(r4, r5, &r6, memory);
        if (text_status6) return text_status6;
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {.s=(const unsigned char*)"\040\040\146\157\162\040\050\163\151\172\145\137\164\040\151\040\075\040\060\073\040\151\040\074\040\101\122\107\137\127\111\104\124\110\073\040\053\053\151\051\040\141\162\147\163\133\151\135\040\075\040\151\156\151\164\151\141\154\133\151\135\073\012", .len=63};
        if (!*fuel) return 3;
        --*fuel;
        Value r8 = {0};
        int text_status8 = text_concat(r6, r7, &r8, memory);
        if (text_status8) return text_status8;
        if (!*fuel) return 3;
        --*fuel;
        Value r9 = {.s=(const unsigned char*)"\040\040\146\157\162\040\050\073\073\051\040\173\012\040\040\040\040\163\167\151\164\143\150\040\050\142\154\157\143\153\051\040\173", .len=33};
        if (!*fuel) return 3;
        --*fuel;
        Value r10 = {0};
        int text_status10 = text_concat(r8, r9, &r10, memory);
        if (text_status10) return text_status10;
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r10;
        return 0;
      }
      case 25: {
        Value r0 = args[0];
        Value r1 = args[1];
        if (!*fuel) return 3;
        --*fuel;
        Value r2 = {.s=(const unsigned char*)"\163\164\141\164\151\143\040\151\156\164\040\162\165\156\137\142\154\157\143\153\050\151\156\164\040\142\154\157\143\153\054\040\143\157\156\163\164\040\151\156\164\066\064\137\164\040\052\151\156\151\164\151\141\154\054\040\151\156\164\066\064\137\164\040\052\157\165\164\054\040\165\151\156\164\066\064\137\164\040\052\146\165\145\154\054\040\165\156\163\151\147\156\145\144\040\144\145\160\164\150\051\040\173\012", .len=104};
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.s=(const unsigned char*)"\040\040\151\156\164\066\064\137\164\040\141\162\147\163\133\101\122\107\137\127\111\104\124\110\135\040\075\040\173\060\175\073\012", .len=33};
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {0};
        int text_status4 = text_concat(r2, r3, &r4, memory);
        if (text_status4) return text_status4;
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.s=(const unsigned char*)"\040\040\146\157\162\040\050\163\151\172\145\137\164\040\151\040\075\040\060\073\040\151\040\074\040\101\122\107\137\127\111\104\124\110\073\040\053\053\151\051\040\141\162\147\163\133\151\135\040\075\040\151\156\151\164\151\141\154\133\151\135\073\012", .len=63};
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {0};
        int text_status6 = text_concat(r4, r5, &r6, memory);
        if (text_status6) return text_status6;
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {.s=(const unsigned char*)"\040\040\146\157\162\040\050\073\073\051\040\173\012\040\040\040\040\163\167\151\164\143\150\040\050\142\154\157\143\153\051\040\173", .len=33};
        if (!*fuel) return 3;
        --*fuel;
        Value r8 = {0};
        int text_status8 = text_concat(r6, r7, &r8, memory);
        if (text_status8) return text_status8;
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r8;
        return 0;
      }
      case 26: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.s=(const unsigned char*)"\126\141\154\165\145", .len=5};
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
        block = 28;
        continue;
      }
      case 27: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.s=(const unsigned char*)"\151\156\164\066\064\137\164", .len=7};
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
        block = 28;
        continue;
      }
      case 28: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {0};
        int text_status6 = text_concat(r4, r5, &r6, memory);
        if (text_status6) return text_status6;
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {.s=(const unsigned char*)"\040\151\156\160\165\164\133\101\122\107\137\127\111\104\124\110\135\040\075\040\173\060\175\073", .len=24};
        if (!*fuel) return 3;
        --*fuel;
        Value r8 = {0};
        int text_status8 = text_concat(r6, r7, &r8, memory);
        if (text_status8) return text_status8;
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r8;
        return 0;
      }
      case 29: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.s=(const unsigned char*)"\040\040\126\141\154\165\145\040\157\165\164\160\165\164\133\117\125\124\137\127\111\104\124\110\135\040\075\040\173\060\175\073\012", .len=33};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.s=(const unsigned char*)"\040\040\165\151\156\164\066\064\137\164\040\146\165\145\154\040\075\040\061\060\060\060\060\060\073\012", .len=26};
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {0};
        int text_status6 = text_concat(r4, r5, &r6, memory);
        if (text_status6) return text_status6;
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {.s=(const unsigned char*)"\040\040\163\151\172\145\137\164\040\155\145\155\157\162\171\040\075\040", .len=18};
        if (!*fuel) return 3;
        --*fuel;
        Value r8 = {0};
        int text_status8 = text_concat(r6, r7, &r8, memory);
        if (text_status8) return text_status8;
        if (!*fuel) return 3;
        --*fuel;
        Value r9 = {0};
        int text_status9 = text_from_int(r3, &r9, memory);
        if (text_status9) return text_status9;
        if (!*fuel) return 3;
        --*fuel;
        Value r10 = {0};
        int text_status10 = text_concat(r8, r9, &r10, memory);
        if (text_status10) return text_status10;
        if (!*fuel) return 3;
        --*fuel;
        Value r11 = {.s=(const unsigned char*)"\073\012", .len=2};
        if (!*fuel) return 3;
        --*fuel;
        Value r12 = {0};
        int text_status12 = text_concat(r10, r11, &r12, memory);
        if (text_status12) return text_status12;
        if (!*fuel) return 3;
        --*fuel;
        Value r13 = {.s=(const unsigned char*)"\040\040\151\156\164\040\163\164\141\164\165\163\040\075\040\162\165\156\137\142\154\157\143\153\050\060\054\040\151\156\160\165\164\054\040\157\165\164\160\165\164\054\040\046\146\165\145\154\054\040\060\054\040\046\155\145\155\157\162\171\051\073\012", .len=63};
        if (!*fuel) return 3;
        --*fuel;
        Value r14 = {0};
        int text_status14 = text_concat(r12, r13, &r14, memory);
        if (text_status14) return text_status14;
        if (!*fuel) return 3;
        --*fuel;
        Value r15 = {.s=(const unsigned char*)"\040\040\151\146\040\050\163\164\141\164\165\163\051\040\173\012", .len=16};
        if (!*fuel) return 3;
        --*fuel;
        Value r16 = {0};
        int text_status16 = text_concat(r14, r15, &r16, memory);
        if (text_status16) return text_status16;
        if (!*fuel) return 3;
        --*fuel;
        Value r17 = {.s=(const unsigned char*)"\040\040\040\040\143\157\156\163\164\040\143\150\141\162\040\052\145\162\162\157\162\163\133\135\040\075\040\173\042\157\153\042\054\040\042\151\156\164\145\147\145\162\040\157\166\145\162\146\154\157\167\042\054\040\042\151\156\166\141\154\151\144\040\142\154\157\143\153\042\054\040\042\146\165\145\154\040\145\170\150\141\165\163\164\145\144\042\054\040\042\143\141\154\154\040\144\145\160\164\150\040\145\170\143\145\145\144\145\144\042\054\040\042\151\156\164\145\147\145\162\040\144\151\166\151\163\151\157\156\040\142\171\040\172\145\162\157\042\054\040\042\124\145\170\164\040\155\145\155\157\162\171\040\154\151\155\151\164\040\145\170\150\141\165\163\164\145\144\042\054\040\042\151\156\166\141\154\151\144\040\151\156\164\145\162\156\141\154\040\125\124\106\055\070\040\124\145\170\164\042\175\073\012", .len=203};
        if (!*fuel) return 3;
        --*fuel;
        Value r18 = {0};
        int text_status18 = text_concat(r16, r17, &r18, memory);
        if (text_status18) return text_status18;
        if (!*fuel) return 3;
        --*fuel;
        Value r19 = {.s=(const unsigned char*)"\040\040\040\040\146\160\162\151\156\164\146\050\163\164\144\145\162\162\054\040\042\045\163\134\156\042\054\040\163\164\141\164\165\163\040\074\075\040\067\040\077\040\145\162\162\157\162\163\133\163\164\141\164\165\163\135\040\072\040\042\156\141\164\151\166\145\040\146\154\157\167\040\146\141\151\154\165\162\145\042\051\073\012", .len=83};
        if (!*fuel) return 3;
        --*fuel;
        Value r20 = {0};
        int text_status20 = text_concat(r18, r19, &r20, memory);
        if (text_status20) return text_status20;
        if (!*fuel) return 3;
        --*fuel;
        Value r21 = {.s=(const unsigned char*)"\040\040\040\040\162\145\164\165\162\156\040\063\073\012\040\040\175\012\040\040\146\160\165\164\163\050\042\173\134\042\166\141\154\165\145\163\134\042\072\133\042\054\040\163\164\144\157\165\164\051\073", .len=51};
        if (!*fuel) return 3;
        --*fuel;
        Value r22 = {0};
        int text_status22 = text_concat(r20, r21, &r22, memory);
        if (text_status22) return text_status22;
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r22;
        return 0;
      }
      case 30: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.s=(const unsigned char*)"\040\040\151\156\164\066\064\137\164\040\157\165\164\160\165\164\133\117\125\124\137\127\111\104\124\110\135\040\075\040\173\060\175\073\012", .len=35};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {.s=(const unsigned char*)"\040\040\165\151\156\164\066\064\137\164\040\146\165\145\154\040\075\040\061\060\060\060\060\060\073\012", .len=26};
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {0};
        int text_status6 = text_concat(r4, r5, &r6, memory);
        if (text_status6) return text_status6;
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {.s=(const unsigned char*)"\040\040\151\156\164\040\163\164\141\164\165\163\040\075\040\162\165\156\137\142\154\157\143\153\050\060\054\040\151\156\160\165\164\054\040\157\165\164\160\165\164\054\040\046\146\165\145\154\054\040\060\051\073\012", .len=54};
        if (!*fuel) return 3;
        --*fuel;
        Value r8 = {0};
        int text_status8 = text_concat(r6, r7, &r8, memory);
        if (text_status8) return text_status8;
        if (!*fuel) return 3;
        --*fuel;
        Value r9 = {.s=(const unsigned char*)"\040\040\151\146\040\050\163\164\141\164\165\163\051\040\173\012", .len=16};
        if (!*fuel) return 3;
        --*fuel;
        Value r10 = {0};
        int text_status10 = text_concat(r8, r9, &r10, memory);
        if (text_status10) return text_status10;
        if (!*fuel) return 3;
        --*fuel;
        Value r11 = {.s=(const unsigned char*)"\040\040\040\040\143\157\156\163\164\040\143\150\141\162\040\052\145\162\162\157\162\163\133\135\040\075\040\173\042\157\153\042\054\040\042\151\156\164\145\147\145\162\040\157\166\145\162\146\154\157\167\042\054\040\042\151\156\166\141\154\151\144\040\142\154\157\143\153\042\054\040\042\146\165\145\154\040\145\170\150\141\165\163\164\145\144\042\054\040\042\143\141\154\154\040\144\145\160\164\150\040\145\170\143\145\145\144\145\144\042\054\040\042\151\156\164\145\147\145\162\040\144\151\166\151\163\151\157\156\040\142\171\040\172\145\162\157\042\175\073\012", .len=141};
        if (!*fuel) return 3;
        --*fuel;
        Value r12 = {0};
        int text_status12 = text_concat(r10, r11, &r12, memory);
        if (text_status12) return text_status12;
        if (!*fuel) return 3;
        --*fuel;
        Value r13 = {.s=(const unsigned char*)"\040\040\040\040\146\160\162\151\156\164\146\050\163\164\144\145\162\162\054\040\042\045\163\134\156\042\054\040\163\164\141\164\165\163\040\074\075\040\065\040\077\040\145\162\162\157\162\163\133\163\164\141\164\165\163\135\040\072\040\042\156\141\164\151\166\145\040\146\154\157\167\040\146\141\151\154\165\162\145\042\051\073\012", .len=83};
        if (!*fuel) return 3;
        --*fuel;
        Value r14 = {0};
        int text_status14 = text_concat(r12, r13, &r14, memory);
        if (text_status14) return text_status14;
        if (!*fuel) return 3;
        --*fuel;
        Value r15 = {.s=(const unsigned char*)"\040\040\040\040\162\145\164\165\162\156\040\063\073\012\040\040\175\012\040\040\146\160\165\164\163\050\042\173\134\042\166\141\154\165\145\163\134\042\072\133\042\054\040\163\164\144\157\165\164\051\073", .len=51};
        if (!*fuel) return 3;
        --*fuel;
        Value r16 = {0};
        int text_status16 = text_concat(r14, r15, &r16, memory);
        if (text_status16) return text_status16;
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r16;
        return 0;
      }
      default: return 2;
    }
  }
}
int main(int argc, char **argv) {
  if (argc == 2 && strcmp(argv[1], "--digest") == 0) { puts(diagram_digest); return 0; }
  if (argc != 8) { fputs("wrong argument count\n", stderr); return 2; }
  Value input[ARG_WIDTH] = {0};
  char *end0; errno = 0;
  intmax_t value0 = strtoimax(argv[1], &end0, 10);
  if (errno == ERANGE || !argv[1][0] || *end0 || value0 < INT64_MIN || value0 > INT64_MAX) {
    fputs("expected signed 64-bit integer\n", stderr); return 2;
  }
  input[0].n = (int64_t)value0;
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
  char *end3; errno = 0;
  intmax_t value3 = strtoimax(argv[4], &end3, 10);
  if (errno == ERANGE || !argv[4][0] || *end3 || value3 < INT64_MIN || value3 > INT64_MAX) {
    fputs("expected signed 64-bit integer\n", stderr); return 2;
  }
  input[3].n = (int64_t)value3;
  input[4].s = (const unsigned char*)argv[5];
  input[4].len = strlen(argv[5]);
  if (!valid_utf8(input[4].s, input[4].len)) {
    fputs("expected valid UTF-8 Text argument\n", stderr); return 2;
  }
  char *end5; errno = 0;
  intmax_t value5 = strtoimax(argv[6], &end5, 10);
  if (errno == ERANGE || !argv[6][0] || *end5 || value5 < INT64_MIN || value5 > INT64_MAX) {
    fputs("expected signed 64-bit integer\n", stderr); return 2;
  }
  input[5].n = (int64_t)value5;
  char *end6; errno = 0;
  intmax_t value6 = strtoimax(argv[7], &end6, 10);
  if (errno == ERANGE || !argv[7][0] || *end6 || value6 < INT64_MIN || value6 > INT64_MAX) {
    fputs("expected signed 64-bit integer\n", stderr); return 2;
  }
  input[6].n = (int64_t)value6;
  Value output[OUT_WIDTH] = {0};
  uint64_t fuel = 100000;
  size_t memory = 16777216;
  int status = run_block(0, input, output, &fuel, 0, &memory);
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
