"""Unicode Text and Unit host code generation for checked scalar flow.

Generated binaries carry the build Python's Unicode uppercase mapping. Text is
UTF-8 at the CLI boundary, with explicit rejection of invalid input bytes.
"""
from __future__ import annotations

from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from core import DiagramError
from native import _literal

MAX_TEXT_CONSTANT = 65536
MAX_TEXT_MEMORY = 16 * 1024 * 1024
MAX_TEXT_WIDTH = 64
MAX_TEXT_BLOCK_OPS = 256
UPPER_TABLE = Path(__file__).resolve().parent / 'runtime' / 'unicode_upper_15_0.txt'


def _bytes_literal(data: bytes) -> str:
    return '"' + ''.join(f'\\{byte:03o}' for byte in data) + '"'


def _constant(value: str) -> bytes:
    try:
        data = value.encode('utf-8')
    except UnicodeEncodeError as error:
        raise DiagramError('native Text constant contains an invalid Unicode surrogate') from error
    if len(data) > MAX_TEXT_CONSTANT:
        raise DiagramError('native Text constant exceeds 65536 UTF-8 bytes')
    return data


@lru_cache(maxsize=1)
def _upper_table():
    result = []
    raw = UPPER_TABLE.read_text(encoding='ascii').splitlines()
    if not raw or raw[0] != '# Diagram Unicode uppercase table; UCD 15.0.0; scalar to UTF-8 bytes.':
        raise DiagramError('invalid frozen Unicode uppercase table header')
    previous = -1
    for row in raw[1:]:
        code_hex, bytes_hex = row.split(' ')
        code, mapped = int(code_hex, 16), bytes.fromhex(bytes_hex)
        if code <= previous or code > 0x10FFFF or 0xD800 <= code <= 0xDFFF or not mapped:
            raise DiagramError('invalid frozen Unicode uppercase table entry')
        mapped.decode('utf-8')
        result.append((code, mapped))
        previous = code
    return tuple(result)


RUNTIME = r'''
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
'''

UPPER_RUNTIME = r'''
typedef struct { uint32_t code; const unsigned char *bytes; unsigned char len; } Upper;
static const Upper upper_table[] = {
'''

UPPER_FUNCTIONS = r'''
};
static inline DIAGRAM_MAYBE_UNUSED const Upper *upper_lookup(uint32_t code) {
  size_t lo = 0, hi = sizeof upper_table / sizeof upper_table[0];
  while (lo < hi) {
    size_t mid = lo + (hi - lo) / 2;
    if (upper_table[mid].code < code) lo = mid + 1;
    else hi = mid;
  }
  if (lo < sizeof upper_table / sizeof upper_table[0] && upper_table[lo].code == code)
    return &upper_table[lo];
  return NULL;
}
static inline DIAGRAM_MAYBE_UNUSED int text_upper(Value input, Value *out, size_t *memory) {
  size_t at = 0, needed = 0;
  uint32_t cp;
  while (at < input.len) {
    size_t start = at;
    if (!utf8_step(input.s, input.len, &at, &cp)) return 7;
    const Upper *entry = upper_lookup(cp);
    size_t width = entry ? entry->len : at - start;
    if (width > SIZE_MAX - needed) return 6;
    needed += width;
  }
  unsigned char *p;
  if (text_alloc(needed, memory, &p)) return 6;
  at = 0;
  size_t written = 0;
  while (at < input.len) {
    size_t start = at;
    if (!utf8_step(input.s, input.len, &at, &cp)) return 7;
    const Upper *entry = upper_lookup(cp);
    const unsigned char *source = entry ? entry->bytes : input.s + start;
    size_t width = entry ? entry->len : at - start;
    memcpy(p + written, source, width);
    written += width;
  }
  out->s = p;
  out->len = needed;
  return 0;
}
'''


def reference_operation(op, register):
    """Python reference for a single Value-register C operation."""
    rows = []
    tag = op[0]
    dest = f'r{register}'
    if tag in ('const', 'const_i64'):
        value = op[1]
        if type(value) is str:
            data = _constant(value)
            rows.append(f'        Value {dest} = {{.s=(const unsigned char*){_bytes_literal(data)}, .len={len(data)}}};')
        else:
            number = int(value) if value is not None else 0
            rows.append(f'        Value {dest} = {{.n={_literal(number)}}};')
    elif tag == 'const_w64':
        rows.append(f'        Value {dest} = {{.n=(int64_t)UINT64_C({op[1]})}};')
    elif tag in ('i64_from_int', 'i64_to_int', 'w64_from_int'):
        rows.append(f'        Value {dest} = {{.n=r{op[1]}.n}};')
    elif tag == 'w64_to_int':
        rows += [f'        if ((uint64_t)r{op[1]}.n > (uint64_t)INT64_MAX) return 1;',
                 f'        Value {dest} = {{.n=r{op[1]}.n}};']
    elif tag == 'call':
        target, refs = op[1:]
        rows += ['        if (diagram_stack_exhausted()) return 4;',
                  f'        Value ca{register}[ARG_WIDTH] = {{0}};']
        rows += [f'        ca{register}[{i}] = r{ref};' for i, ref in enumerate(refs)]
        rows += [f'        Value cr{register}[1] = {{0}};',
                  f'        int status{register} = run_block({target}, ca{register}, cr{register}, fuel, depth + 1, memory);',
                  f'        if (status{register}) return status{register};',
                  f'        Value {dest} = cr{register}[0];']
    elif tag == 'call_many':
        target, refs, count = op[1:]
        rows += ['        if (diagram_stack_exhausted()) return 4;',
                 f'        Value ca{register}[ARG_WIDTH] = {{0}};']
        rows += [f'        ca{register}[{i}] = r{ref};' for i, ref in enumerate(refs)]
        rows += [f'        Value cr{register}[{max(1, count)}] = {{0}};',
                 f'        int status{register} = run_block({target}, ca{register}, cr{register}, fuel, depth + 1, memory);',
                 f'        if (status{register}) return status{register};']
        rows += [f'        Value r{register+i} = cr{register}[{i}];' for i in range(count)]
    elif tag in ('add', 'sub', 'mul', 'neg', 'inc', 'dec', 'double',
                 'i64_add', 'i64_sub', 'i64_mul', 'i64_neg'):
        base = tag.removeprefix('i64_')
        if base in ('add', 'sub', 'mul'):
            fn, left, right = base, f'r{op[1]}.n', f'r{op[2]}.n'
        elif base == 'neg':
            fn, left, right = 'sub', 'INT64_C(0)', f'r{op[1]}.n'
        else:
            fn = 'mul' if base == 'double' else 'add' if base == 'inc' else 'sub'
            left = f'r{op[1]}.n'
            right = 'INT64_C(2)' if base == 'double' else 'INT64_C(1)'
        rows += [f'        Value {dest} = {{0}};',
                  f'        if (__builtin_{fn}_overflow({left}, {right}, &{dest}.n)) return 1;']
    elif tag in ('div_int', 'mod_int', 'i64_div', 'i64_mod'):
        left, right = f'r{op[1]}.n', f'r{op[2]}.n'
        if tag in ('div_int', 'i64_div'):
            rows += [f'        if ({right} == 0) return 5;',
                     f'        if ({left} == INT64_MIN && {right} == -1) return 1;',
                     f'        Value {dest} = {{0}};',
                     f'        {dest}.n = {left} / {right};',
                     f'        int64_t rem{register} = {left} % {right};',
                     f'        if (rem{register} && ((rem{register} < 0) != ({right} < 0))) --{dest}.n;']
        else:
            rows += [f'        if ({right} == 0) return 5;',
                     f'        Value {dest} = {{0}};',
                     f'        if (!({left} == INT64_MIN && {right} == -1)) {{',
                     f'          {dest}.n = {left} % {right};',
                     f'          if ({dest}.n && (({dest}.n < 0) != ({right} < 0))) {dest}.n += {right};',
                     '        }']
    elif tag in ('w64_add', 'w64_sub', 'w64_mul'):
        sym = {'w64_add': '+', 'w64_sub': '-', 'w64_mul': '*'}[tag]
        rows.append(f'        Value {dest} = {{.n=(int64_t)((uint64_t)r{op[1]}.n {sym} (uint64_t)r{op[2]}.n)}};')
    elif tag == 'w64_neg':
        rows.append(f'        Value {dest} = {{.n=(int64_t)(UINT64_C(0) - (uint64_t)r{op[1]}.n)}};')
    elif tag in ('w64_div', 'w64_mod'):
        sym = '/' if tag == 'w64_div' else '%'
        rows += [f'        if (r{op[2]}.n == 0) return 5;',
                 f'        Value {dest} = {{.n=(int64_t)((uint64_t)r{op[1]}.n {sym} (uint64_t)r{op[2]}.n)}};']
    elif tag in ('w64_eq', 'w64_lt', 'w64_le', 'w64_gt', 'w64_ge'):
        cmp = {'w64_eq': '==', 'w64_lt': '<', 'w64_le': '<=', 'w64_gt': '>', 'w64_ge': '>='}[tag]
        rows.append(f'        Value {dest} = {{.n=(uint64_t)r{op[1]}.n {cmp} (uint64_t)r{op[2]}.n}};')
    elif tag == 'not':
        rows.append(f'        Value {dest} = {{.n=!r{op[1]}.n}};')
    elif tag == 'eq_text':
        left, right = f'r{op[1]}', f'r{op[2]}'
        rows.append(f'        Value {dest} = {{.n={left}.len == {right}.len && '
                    f'(!{left}.len || !memcmp({left}.s, {right}.s, {left}.len))}};')
    elif tag == 'lt_text':
        left, right = f'r{op[1]}', f'r{op[2]}'
        rows += [f'        size_t lt_len{register} = {left}.len < {right}.len ? {left}.len : {right}.len;',
                 f'        int lt_cmp{register} = lt_len{register} ? memcmp({left}.s, {right}.s, lt_len{register}) : 0;',
                 f'        Value {dest} = {{.n=lt_cmp{register} < 0 || (lt_cmp{register} == 0 && {left}.len < {right}.len)}};']
    elif tag == 'char_at':
        source, index = f'r{op[1]}', f'r{op[2]}.n'
        rows += [f'        Value {dest} = {{.s=(const unsigned char*)"", .len=0}};',
                 f'        if ({index} >= 0) {{',
                 f'          size_t char_pos{register} = 0;',
                 f'          int64_t char_index{register} = 0;',
                 f'          uint32_t char_cp{register};',
                 f'          while (char_pos{register} < {source}.len && char_index{register} < {index}) {{',
                 f'            if (!utf8_step({source}.s, {source}.len, &char_pos{register}, &char_cp{register})) return 6;',
                 f'            ++char_index{register};',
                 '          }',
                 f'          if (char_pos{register} < {source}.len) {{',
                 f'            size_t char_start{register} = char_pos{register};',
                 f'            if (!utf8_step({source}.s, {source}.len, &char_pos{register}, &char_cp{register})) return 6;',
                 f'            {dest}.s = {source}.s + char_start{register};',
                 f'            {dest}.len = char_pos{register} - char_start{register};',
                 '          }', '        }']
    elif tag == 'codepoint_at':
        source, index = f'r{op[1]}', f'r{op[2]}.n'
        rows += [f'        Value {dest} = {{.n=-1}};',
                 f'        if ({index} >= 0) {{',
                 f'          size_t char_pos{register} = 0;',
                 f'          int64_t char_index{register} = 0;',
                 f'          uint32_t char_cp{register};',
                 f'          while (char_pos{register} < {source}.len && char_index{register} < {index}) {{',
                 f'            if (!utf8_step({source}.s, {source}.len, &char_pos{register}, &char_cp{register})) return 6;',
                 f'            ++char_index{register};',
                 '          }',
                 f'          if (char_pos{register} < {source}.len) {{',
                 f'            if (!utf8_step({source}.s, {source}.len, &char_pos{register}, &char_cp{register})) return 6;',
                 f'            {dest}.n = (int64_t)char_cp{register};',
                 '          }', '        }']
    elif tag in ('eq', 'eq_int', 'lt_int', 'le_int', 'gt_int', 'ge_int',
                 'i64_eq', 'i64_lt', 'i64_le', 'i64_gt', 'i64_ge'):
        cmp = {'eq': '==', 'eq_int': '==', 'lt_int': '<', 'le_int': '<=',
               'gt_int': '>', 'ge_int': '>=',
               'i64_eq': '==', 'i64_lt': '<', 'i64_le': '<=',
               'i64_gt': '>', 'i64_ge': '>='}[tag]
        rows.append(f'        Value {dest} = {{.n=r{op[1]}.n {cmp} r{op[2]}.n}};')
    elif tag in ('upper', 'reverse', 'concat', 'length', 'to_text'):
        function = {'upper': 'text_upper', 'reverse': 'text_reverse',
                    'concat': 'text_concat', 'length': 'text_length',
                    'to_text': 'text_from_int'}[tag]
        rows.append(f'        Value {dest} = {{0}};')
        args = ', '.join(f'r{ref}' for ref in op[1:])
        extra = '' if tag == 'length' else ', memory'
        rows += [f'        int text_status{register} = {function}({args}, &{dest}{extra});',
                  f'        if (text_status{register}) return text_status{register};']
    else:
        raise DiagramError(f'native Text flow does not support {tag}')
    return rows


def reference_terminator(end):
    """Python reference for Value-register return, jump and branch."""
    def transfer(target, refs):
        rows = ['        Value next[ARG_WIDTH] = {0};']
        rows += [f'        next[{i}] = r{ref};' for i, ref in enumerate(refs)]
        rows += ['        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];',
                 f'        block = {target};', '        continue;']
        return rows

    if end[0] == 'return':
        return ([f'        out[{i}] = r{ref};' for i, ref in enumerate(end[1])]
                + ['        return 0;'])
    if end[0] == 'jump':
        return transfer(end[1], end[2])
    rows = [f'        if (r{end[1]}.n) {{']
    rows += ['  ' + row for row in transfer(end[2], end[3])]
    rows.append('        } else {')
    rows += ['  ' + row for row in transfer(end[4], end[5])]
    rows.append('        }')
    return rows


def reference_input(typ, i):
    """Python reference for a Value-register CLI argument parser."""
    if typ == 'Bool':
        return [f'  if (!strcmp(argv[{i+1}], "true") || !strcmp(argv[{i+1}], "1")) input[{i}].n = 1;',
                f'  else if (!strcmp(argv[{i+1}], "false") || !strcmp(argv[{i+1}], "0")) input[{i}].n = 0;',
                '  else { fputs("expected Boolean argument\\n", stderr); return 2; }']
    if typ == 'Unit':
        return [f'  if (strcmp(argv[{i+1}], "null")) {{',
                '    fputs("expected null Unit argument\\n", stderr); return 2;',
                '  }']
    if typ == 'Text':
        return [f'  input[{i}].s = (const unsigned char*)argv[{i+1}];',
                f'  input[{i}].len = strlen(argv[{i+1}]);',
                f'  if (!valid_utf8(input[{i}].s, input[{i}].len)) {{',
                '    fputs("expected valid UTF-8 Text argument\\n", stderr); return 2;',
                '  }']
    if typ == 'Word64':
        return [f'  char *end{i}; errno = 0;',
                f'  uintmax_t value{i} = strtoumax(argv[{i+1}], &end{i}, 10);',
                f'  if (errno == ERANGE || argv[{i+1}][0] < \'0\' || argv[{i+1}][0] > \'9\' || *end{i} || value{i} > UINT64_MAX) {{',
                '    fputs("expected unsigned 64-bit integer\\n", stderr); return 2;',
                '  }', f'  input[{i}].n = (int64_t)(uint64_t)value{i};']
    return [f'  char *end{i}; errno = 0;',
            f'  intmax_t value{i} = strtoimax(argv[{i+1}], &end{i}, 10);',
            f'  if (errno == ERANGE || !argv[{i+1}][0] || *end{i} || value{i} < INT64_MIN || value{i} > INT64_MAX) {{',
            '    fputs("expected signed 64-bit integer\\n", stderr); return 2;',
            '  }', f'  input[{i}].n = (int64_t)value{i};']


def reference_output(typ, i):
    """Python reference for one Value-register JSON result."""
    rows = ["  fputc(',', stdout);"] if i else []
    if typ == 'Bool':
        rows.append(f'  fputs(output[{i}].n ? "true" : "false", stdout);')
    elif typ == 'Unit':
        rows.append('  fputs("null", stdout);')
    elif typ == 'Text':
        rows.append(f'  json_text(output[{i}]);')
    elif typ == 'Word64':
        rows.append(f'  printf("%" PRIu64, (uint64_t)output[{i}].n);')
    else:
        rows.append(f'  printf("%" PRId64, output[{i}].n);')
    return rows


def emit_c_text(program):
    from flow_ir import operation_width
    from flow_diagram_codegen import emit_value_block, emit_case, emit_io, emit_scaffold
    if any(len(b.signature.params) > MAX_TEXT_WIDTH for b in program.blocks):
        raise DiagramError('native Text flow supports at most 64 parameters per block')
    if any(len(b.ops) > MAX_TEXT_BLOCK_OPS for b in program.blocks):
        raise DiagramError('native Text flow supports at most 256 operations per block')
    input_rows, output_rows = emit_io(program, True)
    if len(input_rows) != len(program.params) or len(output_rows) != len(program.results):
        raise DiagramError('Diagram native interface omitted a boundary')
    digest = sha256(program.dumps().encode()).hexdigest()
    width = max(1, *(len(b.signature.params) for b in program.blocks))
    outputs = max(1, len(program.results))
    uses_upper = any(op[0] == 'upper' for b in program.blocks for op in b.ops)
    scaffold = emit_scaffold(True, width, outputs, digest, len(program.params), MAX_TEXT_MEMORY)
    lines = [*scaffold['header'], *RUNTIME.splitlines()]
    if uses_upper:
        lines += UPPER_RUNTIME.splitlines()
        for code, value in _upper_table():
            lines.append(f'  {{{code}, (const unsigned char*){_bytes_literal(value)}, {len(value)}}},')
        lines += UPPER_FUNCTIONS.splitlines()
    lines += scaffold['run_open']

    def tick():
        return scaffold['tick']

    for index, block in enumerate(program.blocks):
        case_open, registers = emit_case(True, index, len(block.signature.params))
        lines += [case_open, *registers]
        register = len(block.signature.params)
        diagram_ops, diagram_end = emit_value_block(block)
        if len(diagram_ops) != len(block.ops):
            raise DiagramError('Diagram Value codegen omitted an operation')
        for op, emitted in zip(block.ops, diagram_ops):
            lines += tick()
            expected = reference_operation(op, register)
            if emitted != expected:
                raise DiagramError(f'Diagram Value codegen disagrees with Python for {op[0]}')
            lines += emitted
            register += operation_width(op)
        lines += tick()
        expected_end = reference_terminator(block.end)
        if diagram_end != expected_end:
            raise DiagramError(f'Diagram Value codegen disagrees with Python for {block.end[0]} terminator')
        lines += diagram_end
        lines.append(scaffold['case_close'])
    lines += scaffold['run_close']
    lines += scaffold['main_open']
    for i, (typ, emitted) in enumerate(zip(program.params, input_rows)):
        if emitted != reference_input(typ, i):
            raise DiagramError(f'Diagram native interface disagrees with Python for argument {i}')
        lines += emitted
    lines += scaffold['main_middle']
    for i, (typ, emitted) in enumerate(zip(program.results, output_rows)):
        if emitted != reference_output(typ, i):
            raise DiagramError(f'Diagram native interface disagrees with Python for result {i}')
        lines += emitted
    lines += scaffold['main_close']
    return '\n'.join(lines)
