# Bytecode and native execution

The reference interpreter and portable VM require Python 3.10 or later. The
native backend additionally requires GCC or Clang on a POSIX host. On macOS,
Apple's Command Line Tools provide `cc` (`xcode-select --install` if needed).
The native backend targets the host architecture; there is no cross-compiler
or bundled machine-code binary.

The checked `Int`/`Bool`/`Unit`/`Text` flow fragment also builds a standalone host executable:

```sh
python3.12 catlang.py flow-native-build examples/flow-multi.df /tmp/diagram-sum
/tmp/diagram-sum 10 5
```

The second command runs directly as machine code, without Python. This path
supports branches and recursion with explicit 64-bit overflow and fuel errors.
See the [native Text guide](ALPHA23_NATIVE_TEXT.md) for the current scope.
The [Text source guide](ALPHA24_TEXT_SOURCE.md) shows a `.df` program that
uses these operations and compiles directly to a standalone executable.
The [compiler stage guide](ALPHA22_TYPED_PASS.md) describes Diagram-authored
constant propagation, branch simplification and checked artifact output.

## Portable register bytecode

```sh
python3 catlang.py bytecode-export examples/demo.cat independent > program.bc.json
python3 catlang.py bytecode-check program.bc.json
python3 catlang.py bytecode-run program.bc.json --args '[4,"hello"]'
```

The last command returns `[6, "HELLO"]`. Bytecode uses versioned JSON, exact
scalar constants, ordered boundaries and typed instructions. All registers
are assigned once and consumed once. Validation is independent of the graph
interpreter. The Python API supports a reusable validated executable:

```python
from bytecode import Bytecode

with open('program.bc.json', 'rb') as f:
    bc = Bytecode.loads(f.read())
vm = bc.prepare()
assert vm.run([4, 'hello']) == (6, 'HELLO')
```

The VM supports pure `Int`, `Bool` and `Text`. Integer arithmetic is exact,
subject to host limits (including Python's limits on decimal conversions).
Neither the bytecode validator nor the graph validator is a sandbox or a
bound on the memory used by arbitrary integer/string computations.

## Native execution

For checked scalar flow programs, `flow-native-c` prints standalone C. Numeric and Text-capable instruction, terminator, typed CLI boundary and C scaffold fragments come from Diagram source. The [case emitter](../compiler/emit_case.df), [native scaffold emitter](../compiler/emit_scaffold_native.df) and [native interface emitter](../compiler/emit_io_native.df) have checked-in C bootstrap sources and run as native compiler helpers when a C compiler is available. Their digests and emitted fragments are checked against the current Diagram sources and Python references. Alpha34 adds exact [Text equality and literal matching](ALPHA34_TEXT_MATCH.md); alpha35 erases [direct pair and record destructuring](ALPHA35_AGGREGATE_FLOW.md) into scalar registers, alpha36 carries [static aggregate aliases](ALPHA36_AGGREGATE_ALIASES.md) across branches, alpha37 joins [whole aggregates selected by `if`](ALPHA37_AGGREGATE_CHOICE.md), and alpha38 joins [whole aggregates selected by `match`](ALPHA38_AGGREGATE_MATCH.md). Functional source tokenization now runs through a [Diagram-authored native lexer](ALPHA39_NATIVE_LEXER.md) when a C compiler is available; alpha40 caches the checked helper across commands as described in the [progress release note](ALPHA40_PROGRESS.md). Parsing, type checking, other compiler stages, fragment assembly, the fixed Text C runtime and Unicode table preparation remain Python build-time work. Alpha41 exports [static aggregate result ports](ALPHA41_AGGREGATE_RESULTS.md) for pairs and closed records. Alpha42 accepts [static aggregate input ports](ALPHA42_AGGREGATE_INPUTS.md) for closed pairs and records and forwards them through direct calls and tail jumps. Alpha43 adds [non-tail aggregate helper calls](ALPHA43_AGGREGATE_CALLS.md) through a checked multi-result flow operation. The compiled executable itself does not invoke Python. See [native interface helper](ALPHA33_NATIVE_INTERFACE.md).

```sh
python3 catlang.py native-run examples/rewrite.cat pipeline --args '[2,3,4,true]'
```

Result:

```json
{"result": [28, true], "backend": "native"}
```

`--strict` makes integer overflow an explicit error instead of recomputing in
the exact VM. For example:

```sh
python3 catlang.py native-run examples/demo.cat roundtrip --args '[9223372036854775807]'
```

This returns the input and reports `vm-fallback`: incrementing the maximum
signed 64-bit value would overflow, even though the final result fits.

The native target supports only `Int`/`Bool` graphs with the listed arithmetic
and structural primitives. It rejects text and effectful graphs, including
ones that discard all effectful or textual results. It preserves final values,
not logical event histories or strict overflow status under arbitrary rewrites.

## C output and ahead-of-time libraries

```sh
python3 catlang.py native-c examples/rewrite.cat pipeline > kernel.c
cc -std=c11 -O2 -I include kernel.c examples/native_host.c -o native-host
./native-host
```

This prints `28 1`. The header documents the fixed C ABI, including error
codes and required buffer lengths. The host application owns its buffers.

On macOS:

```sh
python3 catlang.py native-build examples/rewrite.cat pipeline pipeline.dylib
python3 catlang.py native-run examples/rewrite.cat pipeline \
    --trusted-library ./pipeline.dylib --args '[2,3,4,true]'
```

On Linux, use `pipeline.so` instead. The library can be reused without compiling
again. Loading an AOT library checks its embedded bytecode digest against the
expected graph translation. **Use only locally trusted libraries and compiler
binaries.** Native code executes inside the host process; matching the digest
is not verification of foreign code. `--cc` selects a trusted GCC/Clang
executable when building (otherwise `$CC` or `cc`). No arbitrary C functions
can be imported into the resource-aware language as certified pure primitives.

The Python API compiles once and reuses the kernel:

```python
from syntax import compile_source
from bytecode import compile as compile_vm
from native import NativeKernel

with open('examples/rewrite.cat') as f:
    d = compile_source(f.read())['pipeline']
bc = compile_vm(d)
with NativeKernel(bc) as k:
    assert k.run([2, 3, 4, True], fallback=False) == (28, True)
```

## Microbenchmarks

```sh
python3 benchmarks/native_bench.py --iterations 100 --repeats 3
```

The script first checks all three results, then measures warmed repeated
calls. It reports compilation/setup time separately. A recorded local run on
Linux x86-64 with Python 3.13.5 and GCC 14.2 is in
[`NATIVE_BENCHMARK.json`](NATIVE_BENCHMARK.json).

The reference measurement constructs a history-recording `Machine` for each
call. The prepared VM and native measurements reuse an already validated
program. These are intentionally different execution contracts; the result
is not a like-for-like claim about debugger performance. The alternating
40-node chain is also a particularly simple target for C optimization. Neither
workload represents general functional, concurrent or resource-aware code.

See [V08_SEMANTICS.md](V08_SEMANTICS.md) for the mathematical semantics,
translation argument, overflow counterexample and trust assumptions.
