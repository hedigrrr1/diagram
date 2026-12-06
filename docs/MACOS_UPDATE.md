# Update Diagram to 3.10.0-alpha43 on macOS

The Git checkout is `~/Downloads/diagram`, with `origin` set to `mrb-eel/diagram`. Use Python 3.12 for the commands below.

## Update the Git checkout

```sh
cd ~/Downloads/diagram
git status --short --branch
git pull --ff-only origin main
python3.12 catlang.py --version
```

The version command prints `diagram-language 3.10.0-alpha43`. If the checkout has local edits, save or commit them before pulling.

Functional `.df` tokenization now runs in a Diagram-authored native helper when a C compiler is available. Python remains the parser, type checker and build driver. To compare the Python reference lexer, run a command with `DIAGRAM_LEXER=python`. See the [native lexer guide](ALPHA39_NATIVE_LEXER.md). The native helper is cached in `~/.cache/diagram/lexer` after its first use. The [README progress dashboard](../README.md) is generated from [release data](progress.json) and checked in CI.

## Build and run a standalone program

```sh
cd ~/Downloads/diagram
python3.12 catlang.py flow-native-build examples/flow-multi.df /tmp/diagram-sum
/tmp/diagram-sum 10 5
```

The executable prints `{"values":[60]}`. The second command runs without Python. The [standalone flow guide](ALPHA18_NATIVE.md) and [roadmap status](ROADMAP_STATUS.md) describe the supported types, 64-bit limit and compiler direction.

To inspect the generated C and compile it directly:

```sh
python3.12 catlang.py flow-native-c examples/flow-multi.df --no-diagram-fold > /tmp/diagram-flow.c
cc -std=c11 -O2 /tmp/diagram-flow.c -o /tmp/diagram-flow
/tmp/diagram-flow 10 5
```

The last command prints `{"values":[60]}`. [The code generation guide](ALPHA25_DIAGRAM_CODEGEN.md) identifies which generated lines come from Diagram source and which compiler stages still run in Python.

Unicode Text and Unit now work in this native flow path. For example:

```sh
python3.12 catlang.py flow-native-build examples/demo.cat /tmp/diagram-shout --name shout
/tmp/diagram-shout 'Straße'
```

The executable prints `{"values":["STRASSE"]}`. See the [native Text guide](ALPHA23_NATIVE_TEXT.md) for UTF-8, Unicode version and memory limits.

The same Text operations now work in `.df` source, including typed `++` concatenation:

```sh
python3.12 catlang.py flow-native-build examples/text-flow.df /tmp/diagram-text
/tmp/diagram-text 'Straße' -17
```

It prints `{"values":["ESSARTS-17"]}`. See the [Text source guide](ALPHA24_TEXT_SOURCE.md).

To inspect the Text-capable C generated from Diagram source and compile it directly:

```sh
python3.12 catlang.py flow-native-c examples/text-flow.df --no-diagram-fold > /tmp/diagram-text-flow.c
cc -std=c11 -O2 /tmp/diagram-text-flow.c -o /tmp/diagram-text-flow
/tmp/diagram-text-flow 'Straße' -17
```

The executable prints `{"values":["ESSARTS-17"]}` without Python. See [Value code generation](ALPHA26_DIAGRAM_VALUE_CODEGEN.md) for the build-time boundary.

Text literal patterns and exact `eq_text` equality also run natively:

```sh
python3.12 catlang.py flow-native-build examples/text-match.df /tmp/diagram-text-match
/tmp/diagram-text-match 'é'
/tmp/diagram-text-match ''
/tmp/diagram-text-match 'é'
```

The three results are `accent`, `empty` and `other`. See [Text matching](ALPHA34_TEXT_MATCH.md) for equality semantics and limits.

Direct pair and record destructuring now compiles to standalone flow without allocating an aggregate:

```sh
python3.12 catlang.py flow-native-build examples/aggregate-flow.df /tmp/diagram-aggregate
/tmp/diagram-aggregate 3 4
```

The result is `{"values":[16]}`. See [aggregate flow](ALPHA35_AGGREGATE_FLOW.md) for supported patterns and the remaining aggregate boundary.

Named pairs and records can now be projected or destructured later, including across branches and top-level captures:

```sh
python3.12 catlang.py flow-native-build examples/aggregate-alias-flow.df /tmp/diagram-aggregate-alias
/tmp/diagram-aggregate-alias -4
/tmp/diagram-aggregate-alias 3
```

The results are `{"values":[-1]}` and `{"values":[6]}`. See [aggregate aliases](ALPHA36_AGGREGATE_ALIASES.md) for the exact static subset.

Whole pairs and records selected by `if` can now cross native flow joins:

```sh
python3.12 catlang.py flow-native-build examples/aggregate-choice-flow.df /tmp/diagram-aggregate-choice
/tmp/diagram-aggregate-choice -4
/tmp/diagram-aggregate-choice 3
```

The results are `{"values":[-5]}` and `{"values":[13]}`. See [aggregate choices](ALPHA37_AGGREGATE_CHOICE.md) for branch and field-order semantics.

Whole pairs and records selected by `match` also cross native flow joins:

```sh
python3.12 catlang.py flow-native-build examples/aggregate-match-flow.df /tmp/diagram-aggregate-match
/tmp/diagram-aggregate-match 0
/tmp/diagram-aggregate-match 3
```

The results are `{"values":[3]}` and `{"values":[13]}`. See [aggregate matching](ALPHA38_AGGREGATE_MATCH.md) for supported patterns and field-order semantics.

Pair and record results now leave native programs as ordered scalar ports:

```sh
python3.12 catlang.py flow-native-build examples/aggregate-return-flow.df /tmp/diagram-aggregate-return
/tmp/diagram-aggregate-return -4
/tmp/diagram-aggregate-return 3
```

The results are `{"values":[-4,-3,"negative"]}` and `{"values":[5,6,"positive"]}`. See [aggregate result ports](ALPHA41_AGGREGATE_RESULTS.md) for field order and the remaining dynamic boundaries.

Closed pair and record inputs can also cross the native boundary as ordered scalar ports:

```sh
python3.12 catlang.py flow-native-build examples/aggregate-ports-flow.df /tmp/diagram-ports
/tmp/diagram-ports go 3 4
```

The executable prints `{"values":["GO",4,6]}`. The input ports are the label Text and position x/y Int values; the output ports are the uppercased label and next x/y values. See [aggregate input ports](ALPHA42_AGGREGATE_INPUTS.md) for the static layout and limits.

A native helper can now return a pair or record to its caller for further computation:

```sh
python3.12 catlang.py flow-native-build examples/aggregate-helper-flow.df /tmp/diagram-helper
/tmp/diagram-helper -4
/tmp/diagram-helper 3
```

The results are `{"values":[-4,-3,"neg:-7"]}` and `{"values":[5,6,"pos:11"]}`. See [aggregate helper calls](ALPHA43_AGGREGATE_CALLS.md) for the checked multi-result call and static limits.

Unicode character lookup now compiles to a standalone program:

```sh
python3.12 catlang.py flow-native-build examples/text-index-flow.df /tmp/diagram-text-index
/tmp/diagram-text-index 'aé🙂z' 2
```

The result is `{"values":["🙂"]}`. See the [native lexer guide](ALPHA39_NATIVE_LEXER.md) for the `char_at` and `codepoint_at` semantics and the Diagram-authored lexer bootstrap.

The generated CLI parsing and JSON result statements now also come from Diagram source. The [interface code generation guide](ALPHA27_DIAGRAM_IO_CODEGEN.md) describes the Python reference checks and remaining build-time stages.

The generated C scaffold, block case setup, fuel checks and process entry point now also come from Diagram source. See the [scaffold guide](ALPHA28_DIAGRAM_SCAFFOLD.md) for the remaining Python build-time work.

Block case declarations now run through a native helper compiled from Diagram-generated C. To inspect its reproducible source and run it directly:

```sh
python3.12 catlang.py flow-native-c compiler/emit_case.df --no-diagram-fold > /tmp/emit_case.c
cmp /tmp/emit_case.c bootstrap/emit_case.c
cc -std=c11 -O2 bootstrap/emit_case.c -o /tmp/diagram-emit-case
/tmp/diagram-emit-case 0 7 0 3
```

The last command prints a `case 7` C fragment in JSON Text. The [native helper guide](ALPHA31_NATIVE_COMPILER_HELPER.md) explains its source digest and Python reference checks.

The C scaffold also runs through a native Diagram helper, which returns all eight sections in one call. Its checked-in C source is reproducible:

```sh
python3.12 catlang.py flow-native-c compiler/emit_scaffold_native.df --no-diagram-fold > /tmp/emit_scaffold.c
cmp /tmp/emit_scaffold.c bootstrap/emit_scaffold.c
```

See the [scaffold helper guide](ALPHA32_NATIVE_SCAFFOLD.md) for its digest check and Python reference boundary.

The typed command-line argument and result emitter also runs as a native Diagram helper. Its checked-in C source is reproducible:

```sh
python3.12 catlang.py flow-native-c compiler/emit_io_native.df --no-diagram-fold > /tmp/emit_io.c
cmp /tmp/emit_io.c bootstrap/emit_io.c
```

See the [interface helper guide](ALPHA33_NATIVE_INTERFACE.md) for the supported type codes, reference checks and VM fallback.

`flow-native-build` runs integer and Boolean constant analysis written in Diagram for every candidate block, then checks accepted folds and branch choices against the native Diagram kernel and Python reference. The pass receives typed `Instr` values and can emit a reusable artifact through `flow-optimize`. At most 256 native folds are checked per build. See the [full-block analysis guide](ALPHA29_FULL_BLOCK_ANALYSIS.md); add `--no-diagram-fold` to compare an unoptimized build.

To run that Diagram-authored kernel directly:

```sh
python3.12 catlang.py flow-native-build compiler/scalar_fold.df /tmp/diagram-fold
/tmp/diagram-fold 0 7 3
```

It prints `{"values":[10]}`. Opcode `0` selects addition.

To see the compiler pass affect an ordinary program, build `examples/flow-fold.df` with and without `--no-diagram-fold`. Both executables print `{"values":[52]}` for input `7`; their `--digest` values identify distinct checked flow artifacts.

`examples/flow-branch-fold.df` shows a known comparison selecting one branch. Build it with `flow-native-build`; the executable prints `{"values":[8]}` for input `7`.

Diagram now also prunes unreachable blocks before folding and a dead branch arm after simplification. Its reachability map is checked against the Python reference before block targets are renumbered. See the [reachability guide](ALPHA30_REACHABILITY.md).

To inspect and reuse the checked optimized flow artifact:

```sh
python3.12 catlang.py flow-optimize examples/flow-branch-fold.df --output /tmp/diagram-branch.flow.json
python3.12 catlang.py flow-check /tmp/diagram-branch.flow.json
python3.12 catlang.py flow-native-build /tmp/diagram-branch.flow.json /tmp/diagram-branch --no-diagram-fold
/tmp/diagram-branch 7
```

`flow-check` reports two blocks in this optimized artifact. Its digest differs from the unoptimized source because the dead arm is removed.

## Install from the release ZIP

The ZIP has one `diagram/` root. Download `diagram-github-v3.10.0-alpha43.zip` into `~/Downloads`, then extract it in a separate directory if you want a standalone copy. Keep using the Git checkout for incremental updates.

```sh
cd ~/Downloads
mkdir -p diagram-alpha43-zip
unzip -q diagram-github-v3.10.0-alpha43.zip -d diagram-alpha43-zip
cd diagram-alpha43-zip/diagram
python3.12 catlang.py --version
```
