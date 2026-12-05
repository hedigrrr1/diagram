# Standalone Unicode Text and Unit in 3.10.0-alpha23

`flow-native-build` now compiles checked flow programs with `Int`, `Bool`, `Unit` and `Text` values to standalone host executables. Text operations include `upper`, `reverse`, `concat`, `length` and `to_text`. Mixed outputs, branches, jumps and one-result direct calls use the existing flow fuel accounting and the Text-specific call-depth limit below. The executable does not start Python or fall back to the Python VM.

```sh
python3.12 catlang.py flow-native-build examples/demo.cat /tmp/diagram-shout --name shout
/tmp/diagram-shout 'Straße'
```

The result is `{"values":["STRASSE"]}`. A `Text` command-line argument is a raw UTF-8 string; malformed, overlong, surrogate and out-of-range UTF-8 sequences are rejected. A `Unit` argument is the literal `null`. Text output is valid UTF-8 JSON with controls, quotes and backslashes escaped. Command-line arguments cannot contain NUL, but Text constants can.

`upper` uses the frozen [Unicode 15.0.0 table](../runtime/unicode_upper_15_0.txt), generated from Python 3.12. The [generator](../scripts/generate_unicode_upper.py) supports `--check` to reproduce it. `reverse` and `length` count Unicode codepoints, matching Python string slicing and `len` for valid Unicode scalar strings. This defines the native Unicode behavior independently of future changes to the build Python. For exact reference parity, use Python 3.12 with Unicode 15.0.0.

The native target uses signed 64-bit integers and a 100,000-step fuel budget. The Text path has a 256-frame non-tail call limit, at most 256 operations and 64 parameters per block, and a cumulative 16 MiB Text allocation budget per run. A Text constant is limited to 65,536 UTF-8 bytes. The numeric-only path keeps its 1,024-frame limit. Allocation exhaustion and unsupported Unicode surrogates in constants are explicit errors. The `--digest` flag identifies the canonical checked flow artifact; the frozen Unicode table is part of this release's runtime source.

Python still parses, checks and emits C at build time, with a trusted host C compiler producing machine code. The Diagram-authored constant pass only analyzes integer and Boolean operations; Text operations remain opaque to it. Resources, effects, rollback history, records and closures still need broader native representations. This release does not claim full language-native execution or a verified refinement from the Python semantics.
