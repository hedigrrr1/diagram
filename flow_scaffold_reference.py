"""Python reference for the native C scaffold emitted from Diagram source."""


def reference_scaffold(value_mode, width, out_width, digest, param_count, memory_limit):
    register_type = 'Value' if value_mode else 'int64_t'
    header = [
        ('/* Diagram native Text flow: checked UTF-8 scalar execution. */' if value_mode
         else '/* Diagram native flow v1: generated from a checked flow artifact. */'),
        '#include <stdint.h>', '#include <inttypes.h>', '#include <stddef.h>',
        '#include <stdio.h>', '#include <stdlib.h>', '#include <string.h>',
        '#include <errno.h>',
        f'#define ARG_WIDTH {width}', f'#define OUT_WIDTH {out_width}',
        f'static const char *diagram_digest = "{digest}";',
    ]
    if value_mode:
        run_open = [
            'static int run_block(int block, const Value *initial, Value *out, uint64_t *fuel, unsigned depth, size_t *memory) {',
            '  (void)depth; (void)memory;',
            '  Value args[ARG_WIDTH] = {0};',
            '  for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = initial[i];',
            '  for (;;) {', '    switch (block) {',
        ]
        main_middle = [
            '  Value output[OUT_WIDTH] = {0};', '  uint64_t fuel = 100000;',
            f'  size_t memory = {memory_limit};',
            '  int status = run_block(0, input, output, &fuel, 0, &memory);',
            '  if (status) {',
            '    const char *errors[] = {"ok", "integer overflow", "invalid block", "fuel exhausted", "call depth exceeded", "integer division by zero", "Text memory limit exhausted", "invalid internal UTF-8 Text"};',
            '    fprintf(stderr, "%s\\n", status <= 7 ? errors[status] : "native flow failure");',
            '    return 3;', '  }', '  fputs("{\\"values\\":[", stdout);',
        ]
    else:
        run_open = [
            'static int run_block(int block, const int64_t *initial, int64_t *out, uint64_t *fuel, unsigned depth) {',
            '  int64_t args[ARG_WIDTH] = {0};',
            '  for (size_t i = 0; i < ARG_WIDTH; ++i) args[i] = initial[i];',
            '  for (;;) {', '    switch (block) {',
        ]
        main_middle = [
            '  int64_t output[OUT_WIDTH] = {0};', '  uint64_t fuel = 100000;',
            '  int status = run_block(0, input, output, &fuel, 0);',
            '  if (status) {',
            '    const char *errors[] = {"ok", "integer overflow", "invalid block", "fuel exhausted", "call depth exceeded", "integer division by zero"};',
            '    fprintf(stderr, "%s\\n", status <= 5 ? errors[status] : "native flow failure");',
            '    return 3;', '  }', '  fputs("{\\"values\\":[", stdout);',
        ]
    return {
        'header': header,
        'run_open': run_open,
        'tick': ['        if (!*fuel) return 3;', '        --*fuel;'],
        'case_close': '      }',
        'run_close': ['      default: return 2;', '    }', '  }', '}'],
        'main_open': [
            'int main(int argc, char **argv) {',
            '  if (argc == 2 && strcmp(argv[1], "--digest") == 0) { puts(diagram_digest); return 0; }',
            f'  if (argc != {param_count + 1}) {{ fputs("wrong argument count\\n", stderr); return 2; }}',
            f'  {register_type} input[ARG_WIDTH] = {{0}};',
        ],
        'main_middle': main_middle,
        'main_close': ['  fputs("]}\\n", stdout);', '  return 0;', '}', ''],
    }


def reference_case(value_mode, block, start, count):
    kind = 'Value' if value_mode else 'int64_t'
    return {'open': f'      case {block}: {{',
            'regs': [f'        {kind} r{i} = args[{i}];'
                     for i in range(start, start + count)]}
