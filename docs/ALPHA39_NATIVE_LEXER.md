# Diagram-authored native functional lexer (v3.10.0-alpha39)

Functional source token boundaries now come from [Diagram source](../compiler/lex_spans.df) when a C compiler is available. The lexer is compiled to a standalone host helper from [checked-in bootstrap C](../bootstrap/lex_spans.c). Python verifies that the executable's checked flow digest matches the current Diagram source, validates every returned span, and passes the tokens to the existing Python parser. This replaces the regular-expression lexer in the ordinary `.df` frontend path; parsing, type checking and orchestration still run in Python.

The Diagram helper handles the existing token grammar: identifiers, decimal integers, quoted strings and escapes, comments, punctuation, two-character operators and Python 3.12's 29 Unicode whitespace characters. It reports source offsets in Unicode code points. `char_at` and `codepoint_at` are total Text operations added to the interpreter, functional VM, checked flow and standalone native target. Out-of-range indices yield empty Text and `-1`, respectively.

The helper scans source in 256-code-point chunks so each invocation stays within the native flow fuel bound. Python checks that the spans are positive, contiguous, in bounds and make progress. The checked-in helper is rebuilt once per process; a stale bootstrap digest fails closed. The Python regular-expression lexer remains the reference and is selected with `DIAGRAM_LEXER=python`. It is also used when no C compiler is available, the source contains NUL, or its UTF-8 command-line argument would exceed 64 KiB. Invalid source is rejected with its offset.

```sh
python3.12 catlang.py flow-native-c compiler/lex_spans.df --no-diagram-fold > /tmp/diagram-lex-spans.c
cmp /tmp/diagram-lex-spans.c bootstrap/lex_spans.c
cc -std=c11 -O2 bootstrap/lex_spans.c -o /tmp/diagram-lex-spans
/tmp/diagram-lex-spans 'fun x -> x+1' 0 256
```

The last command prints `{"values":["0:3;3:1;4:1;5:1;6:2;8:1;9:1;10:1;11:1;"]}`. Tests compare native spans with the Python reference across the repository's `.df` sources, malformed strings, Unicode whitespace and invalid characters. Runtime Text lookup is compared across interpreter, VM, flow and native execution. The compiler is still only partly written in Diagram; the parser, type checker, flow lowering and build driver remain Python.
