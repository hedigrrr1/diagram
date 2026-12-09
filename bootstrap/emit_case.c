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
#define ARG_WIDTH 8
#define OUT_WIDTH 1
static const char *diagram_digest = "db04a0b912e119c0268a28dca9c8a7f55f65ce98322bca1a3fb2247198adb611";
#define DIAGRAM_STACK_BYTES ((size_t)512 << 20)
static uintptr_t diagram_stack_base;
static size_t diagram_stack_budget;
static inline int diagram_stack_exhausted(void) {
  char marker;
  uintptr_t here = (uintptr_t)&marker;
  if (!diagram_stack_base) return 0;
  return (here < diagram_stack_base ? diagram_stack_base - here : here - diagram_stack_base) > diagram_stack_budget;
}

#define DIAGRAM_TEXT_LIMIT ((size_t)16 * 1024 * 1024)
typedef struct TextRope TextRope;
typedef struct { const unsigned char *s; size_t len; const TextRope *rope; } TextRef;
struct TextRope { TextRef left; TextRef right; };
typedef struct { int64_t n; const unsigned char *s; size_t len; const TextRope *rope; } Value;
#define DIAGRAM_MAYBE_UNUSED __attribute__((unused))

static _Thread_local unsigned char *diagram_slab = NULL;
static _Thread_local size_t diagram_slab_left = 0;

static inline DIAGRAM_MAYBE_UNUSED int text_alloc_raw(size_t size, size_t *memory, void **out) {
  size_t aligned = (size + 7u) & ~(size_t)7u;
  if (aligned < size || aligned > *memory) return 6;
  if (aligned <= 4096) {
    if (diagram_slab_left < aligned) {
      unsigned char *block = malloc(65536);
      if (!block) return 6;
      diagram_slab = block;
      diagram_slab_left = 65536;
    }
    *out = diagram_slab;
    diagram_slab += aligned;
    diagram_slab_left -= aligned;
    *memory -= aligned;
    return 0;
  }
  void *p = malloc(aligned);
  if (!p) return 6;
  *memory -= aligned;
  *out = p;
  return 0;
}

static inline DIAGRAM_MAYBE_UNUSED int text_alloc(size_t len, size_t *memory, unsigned char **out) {
  if (len == SIZE_MAX) return 6;
  void *p = NULL;
  if (text_alloc_raw(len + 1, memory, &p)) return 6;
  unsigned char *bytes = p;
  bytes[len] = 0;
  *out = bytes;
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

static inline DIAGRAM_MAYBE_UNUSED int text_cli_input(const char *arg, int index, Value *out) {
  const char *stdin_env = getenv("DIAGRAM_STDIN_ARG");
  if (stdin_env && stdin_env[0] >= '0' && stdin_env[0] <= '9') {
    char *end;
    long target = strtol(stdin_env, &end, 10);
    if (!*end && target == (long)index) {
      size_t cap = 4096, len = 0;
      unsigned char *buf = malloc(cap);
      if (!buf) return 1;
      for (;;) {
        if (len == cap) {
          if (cap >= DIAGRAM_TEXT_LIMIT) {
            int extra = fgetc(stdin);
            if (extra != EOF) { free(buf); return 1; }
            break;
          }
          size_t next = cap * 2;
          if (next > DIAGRAM_TEXT_LIMIT) next = DIAGRAM_TEXT_LIMIT;
          unsigned char *grown = realloc(buf, next);
          if (!grown) { free(buf); return 1; }
          buf = grown;
          cap = next;
        }
        size_t got = fread(buf + len, 1, cap - len, stdin);
        len += got;
        if (got == 0) {
          if (ferror(stdin)) { free(buf); return 1; }
          break;
        }
      }
      if (!valid_utf8(buf, len)) { free(buf); return 1; }
      out->s = buf;
      out->len = len;
      out->rope = NULL;
      return 0;
    }
  }
  out->s = (const unsigned char*)arg;
  out->len = strlen(arg);
  out->rope = NULL;
  return !valid_utf8(out->s, out->len);
}

static inline DIAGRAM_MAYBE_UNUSED int text_flat(Value input, Value *out, size_t *memory) {
  if (!input.rope) {
    *out = input;
    return 0;
  }
  unsigned char *p;
  if (text_alloc(input.len, memory, &p)) return 6;
  size_t cap = 64, sp = 0, written = 0;
  TextRef *stack = malloc(cap * sizeof(TextRef));
  if (!stack) return 6;
  TextRef cur = {input.s, input.len, input.rope};
  for (;;) {
    while (cur.rope) {
      if (sp == cap) {
        size_t next = cap * 2;
        TextRef *grown = realloc(stack, next * sizeof(TextRef));
        if (!grown) { free(stack); return 6; }
        stack = grown;
        cap = next;
      }
      stack[sp++] = cur.rope->right;
      cur = cur.rope->left;
    }
    if (cur.len) {
      memcpy(p + written, cur.s, cur.len);
      written += cur.len;
    }
    if (!sp) break;
    cur = stack[--sp];
  }
  free(stack);
  out->s = p;
  out->len = written;
  out->rope = NULL;
  return 0;
}

static inline DIAGRAM_MAYBE_UNUSED int text_concat(Value a, Value b, Value *out, size_t *memory) {
  if (b.len > SIZE_MAX - a.len) return 6;
  size_t len = a.len + b.len;
  if (len > DIAGRAM_TEXT_LIMIT) return 6;
  if (!a.len) { *out = b; return 0; }
  if (!b.len) { *out = a; return 0; }
  if (!a.rope && !b.rope && len <= 96) {
    unsigned char *p;
    if (text_alloc(len, memory, &p)) return 6;
    memcpy(p, a.s, a.len);
    memcpy(p + a.len, b.s, b.len);
    out->s = p;
    out->len = len;
    out->rope = NULL;
    return 0;
  }
  void *raw = NULL;
  if (text_alloc_raw(sizeof(TextRope), memory, &raw)) return 6;
  TextRope *node = raw;
  node->left = (TextRef){a.s, a.len, a.rope};
  node->right = (TextRef){b.s, b.len, b.rope};
  out->s = NULL;
  out->len = len;
  out->rope = node;
  return 0;
}

static inline DIAGRAM_MAYBE_UNUSED int text_reverse(Value input, Value *out, size_t *memory) {
  Value flat = {0};
  if (text_flat(input, &flat, memory)) return 6;
  unsigned char *p;
  if (text_alloc(flat.len, memory, &p)) return 6;
  size_t end = flat.len, at = 0;
  while (end) {
    size_t start = end - 1;
    while (start && (flat.s[start] & 0xC0) == 0x80) --start;
    size_t width = end - start;
    memcpy(p + at, flat.s + start, width);
    at += width;
    end = start;
  }
  out->s = p;
  out->len = flat.len;
  out->rope = NULL;
  return 0;
}

static inline DIAGRAM_MAYBE_UNUSED int text_length(Value input, Value *out) {
  int64_t count = 0;
  if (!input.rope) {
    for (size_t i = 0; i < input.len; ++i)
      if ((input.s[i] & 0xC0) != 0x80) {
        if (count == INT64_MAX) return 1;
        ++count;
      }
    out->n = count;
    return 0;
  }
  size_t cap = 64, sp = 0;
  TextRef *stack = malloc(cap * sizeof(TextRef));
  if (!stack) return 6;
  TextRef cur = {input.s, input.len, input.rope};
  for (;;) {
    while (cur.rope) {
      if (sp == cap) {
        size_t next = cap * 2;
        TextRef *grown = realloc(stack, next * sizeof(TextRef));
        if (!grown) { free(stack); return 6; }
        stack = grown;
        cap = next;
      }
      stack[sp++] = cur.rope->right;
      cur = cur.rope->left;
    }
    for (size_t i = 0; i < cur.len; ++i)
      if ((cur.s[i] & 0xC0) != 0x80) {
        if (count == INT64_MAX) { free(stack); return 1; }
        ++count;
      }
    if (!sp) break;
    cur = stack[--sp];
  }
  free(stack);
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
  out->rope = NULL;
  return 0;
}

static inline DIAGRAM_MAYBE_UNUSED int text_eq(Value a, Value b, Value *out, size_t *memory) {
  if (a.len != b.len) { out->n = 0; return 0; }
  if (!a.len) { out->n = 1; return 0; }
  Value fa = {0}, fb = {0};
  if (text_flat(a, &fa, memory)) return 6;
  if (text_flat(b, &fb, memory)) return 6;
  out->n = !memcmp(fa.s, fb.s, fa.len);
  return 0;
}

static inline DIAGRAM_MAYBE_UNUSED int text_lt(Value a, Value b, Value *out, size_t *memory) {
  Value fa = {0}, fb = {0};
  if (text_flat(a, &fa, memory)) return 6;
  if (text_flat(b, &fb, memory)) return 6;
  size_t min_len = fa.len < fb.len ? fa.len : fb.len;
  int cmp = min_len ? memcmp(fa.s, fb.s, min_len) : 0;
  out->n = cmp < 0 || (cmp == 0 && fa.len < fb.len);
  return 0;
}

typedef struct { const unsigned char *s; size_t len; int64_t index; size_t pos; } TextCursor;
static _Thread_local TextCursor diagram_cursor = {NULL, 0, 0, 0};

static inline DIAGRAM_MAYBE_UNUSED int text_seek(Value flat, int64_t target, size_t *out_pos, int *found) {
  if (target < 0) { *found = 0; return 0; }
  size_t pos = 0;
  int64_t idx = 0;
  if (diagram_cursor.s == flat.s && diagram_cursor.len == flat.len) {
    if (target >= diagram_cursor.index) {
      idx = diagram_cursor.index;
      pos = diagram_cursor.pos;
    } else if (diagram_cursor.index - target <= target) {
      idx = diagram_cursor.index;
      pos = diagram_cursor.pos;
      while (idx > target && pos > 0) {
        --pos;
        while (pos > 0 && (flat.s[pos] & 0xC0) == 0x80) --pos;
        --idx;
      }
    }
  }
  while (pos < flat.len && idx < target) {
    if (flat.s[pos] < 0x80) { ++pos; ++idx; }
    else {
      uint32_t cp;
      if (!utf8_step(flat.s, flat.len, &pos, &cp)) return 6;
      ++idx;
    }
  }
  diagram_cursor.s = flat.s;
  diagram_cursor.len = flat.len;
  diagram_cursor.index = idx;
  diagram_cursor.pos = pos;
  *out_pos = pos;
  *found = (pos < flat.len && idx == target);
  return 0;
}

static inline DIAGRAM_MAYBE_UNUSED int text_char_at(Value input, int64_t index, Value *out, size_t *memory) {
  out->s = (const unsigned char*)"";
  out->len = 0;
  out->rope = NULL;
  if (index < 0) return 0;
  Value flat = {0};
  if (text_flat(input, &flat, memory)) return 6;
  size_t pos = 0;
  int found = 0;
  int status = text_seek(flat, index, &pos, &found);
  if (status) return status;
  if (!found) return 0;
  size_t start = pos;
  uint32_t cp;
  if (!utf8_step(flat.s, flat.len, &pos, &cp)) return 6;
  out->s = flat.s + start;
  out->len = pos - start;
  return 0;
}

static inline DIAGRAM_MAYBE_UNUSED int text_codepoint_at(Value input, int64_t index, Value *out, size_t *memory) {
  out->n = -1;
  if (index < 0) return 0;
  Value flat = {0};
  if (text_flat(input, &flat, memory)) return 6;
  size_t pos = 0;
  int found = 0;
  int status = text_seek(flat, index, &pos, &found);
  if (status) return status;
  if (!found) return 0;
  uint32_t cp;
  if (!utf8_step(flat.s, flat.len, &pos, &cp)) return 6;
  out->n = (int64_t)cp;
  return 0;
}

static inline DIAGRAM_MAYBE_UNUSED void json_text_bytes(const unsigned char *s, size_t len) {
  static const char hex[] = "0123456789abcdef";
  for (size_t i = 0; i < len; ++i) {
    unsigned c = s[i];
    if (c == '"' || c == '\\') { fputc('\\', stdout); fputc((int)c, stdout); }
    else if (c < 0x20) {
      fputs("\\u00", stdout);
      fputc(hex[(c >> 4) & 15], stdout);
      fputc(hex[c & 15], stdout);
    } else fputc((int)c, stdout);
  }
}

static inline DIAGRAM_MAYBE_UNUSED void json_text(Value value) {
  fputc('"', stdout);
  if (!value.rope) {
    json_text_bytes(value.s, value.len);
    fputc('"', stdout);
    return;
  }
  size_t cap = 64, sp = 0;
  TextRef *stack = malloc(cap * sizeof(TextRef));
  if (!stack) { fputc('"', stdout); return; }
  TextRef cur = {value.s, value.len, value.rope};
  for (;;) {
    while (cur.rope) {
      if (sp == cap) {
        size_t next = cap * 2;
        TextRef *grown = realloc(stack, next * sizeof(TextRef));
        if (!grown) { free(stack); fputc('"', stdout); return; }
        stack = grown;
        cap = next;
      }
      stack[sp++] = cur.rope->right;
      cur = cur.rope->left;
    }
    json_text_bytes(cur.s, cur.len);
    if (!sp) break;
    cur = stack[--sp];
  }
  free(stack);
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
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.s=(const unsigned char*)"\040\040\040\040\040\040\143\141\163\145\040", .len=11};
        if (!*fuel) return 3;
        --*fuel;
        Value r5 = {0};
        int text_status5 = text_from_int(r1, &r5, memory);
        if (text_status5) return text_status5;
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {0};
        int text_status6 = text_concat(r4, r5, &r6, memory);
        if (text_status6) return text_status6;
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {.s=(const unsigned char*)"\072\040\173", .len=3};
        if (!*fuel) return 3;
        --*fuel;
        Value r8 = {0};
        int text_status8 = text_concat(r6, r7, &r8, memory);
        if (text_status8) return text_status8;
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca9[ARG_WIDTH] = {0};
        ca9[0] = r0;
        ca9[1] = r2;
        ca9[2] = r3;
        Value cr9[1] = {0};
        int status9 = run_block(1, ca9, cr9, fuel, depth + 1, memory);
        if (status9) return status9;
        Value r9 = cr9[0];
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
      case 1: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        if (!*fuel) return 3;
        --*fuel;
        Value r3 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value r4 = {.n=r2.n == r3.n};
        if (!*fuel) return 3;
        --*fuel;
        if (r4.n) {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r0;
          next[4] = r1;
          next[5] = r2;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 2;
          continue;
        } else {
          Value next[ARG_WIDTH] = {0};
          next[0] = r0;
          next[1] = r1;
          next[2] = r2;
          next[3] = r0;
          next[4] = r1;
          next[5] = r2;
          for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];
          block = 3;
          continue;
        }
      }
      case 2: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {.s=(const unsigned char*)"", .len=0};
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r6;
        return 0;
      }
      case 3: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        if (!*fuel) return 3;
        --*fuel;
        Value r6 = {0};
        int text_status6 = text_from_int(r4, &r6, memory);
        if (text_status6) return text_status6;
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {.n=INT64_C(0)};
        if (!*fuel) return 3;
        --*fuel;
        Value r8 = {.n=r3.n == r7.n};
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
          block = 4;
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
          block = 5;
          continue;
        }
      }
      case 4: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {.s=(const unsigned char*)"\151\156\164\066\064\137\164", .len=7};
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
        block = 6;
        continue;
      }
      case 5: {
        Value r0 = args[0];
        Value r1 = args[1];
        Value r2 = args[2];
        Value r3 = args[3];
        Value r4 = args[4];
        Value r5 = args[5];
        Value r6 = args[6];
        if (!*fuel) return 3;
        --*fuel;
        Value r7 = {.s=(const unsigned char*)"\126\141\154\165\145", .len=5};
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
        block = 6;
        continue;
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
        if (!*fuel) return 3;
        --*fuel;
        Value r8 = {.s=(const unsigned char*)"\012\040\040\040\040\040\040\040\040", .len=9};
        if (!*fuel) return 3;
        --*fuel;
        Value r9 = {0};
        int text_status9 = text_concat(r8, r7, &r9, memory);
        if (text_status9) return text_status9;
        if (!*fuel) return 3;
        --*fuel;
        Value r10 = {.s=(const unsigned char*)"\040\162", .len=2};
        if (!*fuel) return 3;
        --*fuel;
        Value r11 = {0};
        int text_status11 = text_concat(r9, r10, &r11, memory);
        if (text_status11) return text_status11;
        if (!*fuel) return 3;
        --*fuel;
        Value r12 = {0};
        int text_status12 = text_concat(r11, r6, &r12, memory);
        if (text_status12) return text_status12;
        if (!*fuel) return 3;
        --*fuel;
        Value r13 = {.s=(const unsigned char*)"\040\075\040\141\162\147\163\133", .len=8};
        if (!*fuel) return 3;
        --*fuel;
        Value r14 = {0};
        int text_status14 = text_concat(r12, r13, &r14, memory);
        if (text_status14) return text_status14;
        if (!*fuel) return 3;
        --*fuel;
        Value r15 = {0};
        int text_status15 = text_concat(r14, r6, &r15, memory);
        if (text_status15) return text_status15;
        if (!*fuel) return 3;
        --*fuel;
        Value r16 = {.s=(const unsigned char*)"\135\073", .len=2};
        if (!*fuel) return 3;
        --*fuel;
        Value r17 = {0};
        int text_status17 = text_concat(r15, r16, &r17, memory);
        if (text_status17) return text_status17;
        if (!*fuel) return 3;
        --*fuel;
        Value r18 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r19 = {0};
        if (__builtin_add_overflow(r4.n, r18.n, &r19.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        Value r20 = {.n=INT64_C(1)};
        if (!*fuel) return 3;
        --*fuel;
        Value r21 = {0};
        if (__builtin_sub_overflow(r5.n, r20.n, &r21.n)) return 1;
        if (!*fuel) return 3;
        --*fuel;
        if (diagram_stack_exhausted()) return 4;
        Value ca22[ARG_WIDTH] = {0};
        ca22[0] = r3;
        ca22[1] = r19;
        ca22[2] = r21;
        Value cr22[1] = {0};
        int status22 = run_block(1, ca22, cr22, fuel, depth + 1, memory);
        if (status22) return status22;
        Value r22 = cr22[0];
        if (!*fuel) return 3;
        --*fuel;
        Value r23 = {0};
        int text_status23 = text_concat(r17, r22, &r23, memory);
        if (text_status23) return text_status23;
        if (!*fuel) return 3;
        --*fuel;
        out[0] = r23;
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
  if (argc != 5) { fputs("wrong argument count\n", stderr); return 2; }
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
