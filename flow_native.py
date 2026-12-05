"""Ahead-of-time host executable for checked scalar flow programs."""
from __future__ import annotations

from hashlib import sha256
import os
from pathlib import Path
import subprocess
import tempfile

from core import DiagramError
from flow_ir import OPS, Program
from native import fits, _literal

SUPPORTED = frozenset({'add', 'sub', 'mul', 'neg', 'inc', 'dec', 'double',
                       'eq', 'eq_int', 'lt_int', 'le_int', 'gt_int', 'ge_int',
                       'not', 'div_int', 'mod_int'})
TEXT_OPS = frozenset({'upper', 'reverse', 'concat', 'length', 'to_text'})
MAX_BLOCKS = 512
MAX_OPS = 10000


def reference_operation(op, register):
    """Python reference emitter for the Diagram-authored scalar backend."""
    tag = op[0]
    dest = f'r{register}'
    if tag == 'const':
        value = int(op[1]) if op[1] is not None else 0
        return [f'        int64_t {dest} = {_literal(value)};']
    if tag == 'call':
        target, refs = op[1:]
        rows = ['        if (depth >= 1024) return 4;',
                f'        int64_t ca{register}[ARG_WIDTH] = {{0}};']
        rows += [f'        ca{register}[{i}] = r{ref};' for i, ref in enumerate(refs)]
        rows += [f'        int64_t cr{register}[1] = {{0}};',
                 f'        int status{register} = run_block({target}, ca{register}, cr{register}, fuel, depth + 1);',
                 f'        if (status{register}) return status{register};',
                 f'        int64_t {dest} = cr{register}[0];']
        return rows
    if tag in ('add', 'sub', 'mul', 'neg', 'inc', 'dec', 'double'):
        if tag in ('add', 'sub', 'mul'):
            fn, left, right = tag, f'r{op[1]}', f'r{op[2]}'
        elif tag == 'neg':
            fn, left, right = 'sub', 'INT64_C(0)', f'r{op[1]}'
        else:
            fn = 'mul' if tag == 'double' else 'add' if tag == 'inc' else 'sub'
            left = f'r{op[1]}'
            right = 'INT64_C(2)' if tag == 'double' else 'INT64_C(1)'
        return [f'        int64_t {dest};',
                f'        if (__builtin_{fn}_overflow({left}, {right}, &{dest})) return 1;']
    if tag in ('div_int', 'mod_int'):
        left, right = f'r{op[1]}', f'r{op[2]}'
        rows = [f'        if ({right} == 0) return 5;',
                f'        if ({left} == INT64_MIN && {right} == -1) return 1;']
        if tag == 'div_int':
            rows += [f'        int64_t {dest} = {left} / {right};',
                     f'        int64_t rem{register} = {left} % {right};',
                     f'        if (rem{register} && ((rem{register} < 0) != ({right} < 0))) --{dest};']
        else:
            rows += [f'        int64_t {dest} = {left} % {right};',
                     f'        if ({dest} && (({dest} < 0) != ({right} < 0))) {dest} += {right};']
        return rows
    if tag == 'not':
        return [f'        int64_t {dest} = !r{op[1]};']
    cmp = {'eq': '==', 'eq_int': '==', 'lt_int': '<', 'le_int': '<=',
           'gt_int': '>', 'ge_int': '>='}[tag]
    return [f'        int64_t {dest} = r{op[1]} {cmp} r{op[2]};']


def reference_input(typ, i):
    """Python reference for a scalar CLI argument parser."""
    if typ == 'Bool':
        return [f'  if (!strcmp(argv[{i+1}], "true") || !strcmp(argv[{i+1}], "1")) input[{i}] = 1;',
                f'  else if (!strcmp(argv[{i+1}], "false") || !strcmp(argv[{i+1}], "0")) input[{i}] = 0;',
                '  else { fputs("expected Boolean argument\\n", stderr); return 2; }']
    if typ == 'Unit':
        return [f'  if (strcmp(argv[{i+1}], "null")) {{',
                '    fputs("expected null Unit argument\\n", stderr); return 2;',
                '  }']
    return [f'  char *end{i}; errno = 0;',
            f'  intmax_t value{i} = strtoimax(argv[{i+1}], &end{i}, 10);',
            f'  if (errno == ERANGE || !argv[{i+1}][0] || *end{i} || value{i} < INT64_MIN || value{i} > INT64_MAX) {{',
            '    fputs("expected signed 64-bit integer\\n", stderr); return 2;',
            '  }', f'  input[{i}] = (int64_t)value{i};']


def reference_output(typ, i):
    """Python reference for one scalar JSON result."""
    rows = ["  fputc(',', stdout);"] if i else []
    if typ == 'Bool':
        rows.append(f'  fputs(output[{i}] ? "true" : "false", stdout);')
    elif typ == 'Unit':
        rows.append('  fputs("null", stdout);')
    else:
        rows.append(f'  printf("%" PRId64, output[{i}]);')
    return rows


def emit_c(program):
    if not isinstance(program, Program):
        raise DiagramError('native flow build requires a checked flow program')
    if len(program.blocks) > MAX_BLOCKS or sum(len(b.ops) for b in program.blocks) > MAX_OPS:
        raise DiagramError('native flow block/instruction budget exceeded')
    uses_text = False
    for block in program.blocks:
        if any(t not in ('Int', 'Bool', 'Unit', 'Text') for t in (*block.signature.params, *block.signature.results)):
            raise DiagramError('native flow supports only Int, Bool, Unit and Text')
        uses_text |= 'Text' in (*block.signature.params, *block.signature.results)
        for op in block.ops:
            if op[0] == 'const':
                if type(op[1]) not in (int, bool, type(None), str) or (type(op[1]) is int and not fits(op[1])):
                    raise DiagramError('native flow constant must fit signed 64-bit Int, Bool, Unit or Text')
                uses_text |= type(op[1]) is str
            elif op[0] != 'call' and op[0] not in SUPPORTED and op[0] not in TEXT_OPS:
                raise DiagramError(f'native flow does not support {op[0]}')
            uses_text |= op[0] in TEXT_OPS
    if uses_text:
        from flow_native_text import emit_c_text
        return emit_c_text(program)
    from flow_diagram_codegen import emit_block, emit_io
    input_rows, output_rows = emit_io(program, False)
    if len(input_rows) != len(program.params) or len(output_rows) != len(program.results):
        raise DiagramError('Diagram native interface omitted a boundary')
    width = max(1, *(len(b.signature.params) for b in program.blocks))
    outputs = max(1, len(program.results))
    digest = sha256(program.dumps().encode()).hexdigest()
    lines = [
        '/* Diagram native flow v1: generated from a checked flow artifact. */',
        '#include <stdint.h>', '#include <inttypes.h>', '#include <stddef.h>',
        '#include <stdio.h>', '#include <stdlib.h>', '#include <string.h>',
        '#include <errno.h>',
        f'#define ARG_WIDTH {width}', f'#define OUT_WIDTH {outputs}',
        f'static const char *diagram_digest = "{digest}";',
        'static int run_block(int block, const int64_t *initial, int64_t *out, uint64_t *fuel, unsigned depth) {',
        '  int64_t args[ARG_WIDTH] = {0};',
        '  for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = initial[i];',
        '  for (;;) {', '    switch (block) {',
    ]

    def tick():
        return ['        if (!*fuel) return 3;', '        --*fuel;']

    def transfer(target, refs):
        result = ['        int64_t next[ARG_WIDTH] = {0};']
        result += [f'        next[{i}] = r{ref};' for i, ref in enumerate(refs)]
        result += ['        for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = next[i];',
                   f'        block = {target};', '        continue;']
        return result

    for index, block in enumerate(program.blocks):
        lines += [f'      case {index}: {{']
        for i in range(len(block.signature.params)):
            lines.append(f'        int64_t r{i} = args[{i}];')
        register = len(block.signature.params)
        diagram_ops, diagram_term = emit_block(block)
        if len(diagram_ops) != len(block.ops):
            raise DiagramError('Diagram scalar codegen omitted an operation')
        for op, emitted in zip(block.ops, diagram_ops):
            lines += tick()
            expected = reference_operation(op, register)
            if emitted != expected:
                raise DiagramError(f'Diagram scalar codegen disagrees with Python for {op[0]}')
            lines += emitted
            register += 1
        lines += tick()
        end = block.end
        if end[0] == 'return':
            expected_term = [f'        out[{i}] = r{ref};' for i, ref in enumerate(end[1])]
            expected_term.append('        return 0;')
        elif end[0] == 'jump':
            expected_term = transfer(end[1], end[2])
        else:
            expected_term = [f'        if (r{end[1]}) {{']
            expected_term += ['  ' + row for row in transfer(end[2], end[3])]
            expected_term.append('        } else {')
            expected_term += ['  ' + row for row in transfer(end[4], end[5])]
            expected_term.append('        }')
        if diagram_term != expected_term:
            raise DiagramError(f'Diagram scalar codegen disagrees with Python for {end[0]} terminator')
        lines += diagram_term
        lines.append('      }')
    lines += ['      default: return 2;', '    }', '  }', '}']
    lines += [
        'int main(int argc, char **argv) {',
        '  if (argc == 2 && strcmp(argv[1], "--digest") == 0) { puts(diagram_digest); return 0; }',
        f'  if (argc != {len(program.params) + 1}) {{ fputs("wrong argument count\\n", stderr); return 2; }}',
        '  int64_t input[ARG_WIDTH] = {0};',
    ]
    for i, (typ, emitted) in enumerate(zip(program.params, input_rows)):
        if emitted != reference_input(typ, i):
            raise DiagramError(f'Diagram native interface disagrees with Python for argument {i}')
        lines += emitted
    lines += ['  int64_t output[OUT_WIDTH] = {0};', '  uint64_t fuel = 100000;',
              '  int status = run_block(0, input, output, &fuel, 0);',
              '  if (status) {',
              '    const char *errors[] = {"ok", "integer overflow", "invalid block", "fuel exhausted", "call depth exceeded", "integer division by zero"};',
              '    fprintf(stderr, "%s\\n", status <= 5 ? errors[status] : "native flow failure");',
              '    return 3;', '  }', '  fputs("{\\"values\\":[", stdout);']
    for i, (typ, emitted) in enumerate(zip(program.results, output_rows)):
        if emitted != reference_output(typ, i):
            raise DiagramError(f'Diagram native interface disagrees with Python for result {i}')
        lines += emitted
    lines += ['  fputs("]}\\n", stdout);', '  return 0;', '}', '']
    return '\n'.join(lines)


def build_executable(program, output, compiler=None):
    source = emit_c(program)
    dest = Path(output).absolute()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.diagram-flow-build-', dir=dest.parent) as directory:
        c_file = Path(directory) / 'flow.c'
        executable = Path(directory) / 'flow'
        c_file.write_text(source, encoding='ascii')
        command = [compiler or os.environ.get('CC', 'cc'), '-std=c11', '-O2',
                   '-Wall', '-Wextra', str(c_file), '-o', str(executable)]
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise DiagramError(f'native flow compiler unavailable or timed out: {error}') from error
        if result.returncode:
            raise DiagramError(f'native flow compilation failed: {result.stderr[-4000:]}')
        os.replace(executable, dest)
    return dest
