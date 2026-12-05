# Direct aggregate erasure in native flow (v3.10.0-alpha35)

Diagram now compiles an immediately destructured pair or record construction into scalar flow registers. For example, `let (a, b) = (x + 1, y + 2) in a * b` evaluates the two fields in source order and binds their registers without creating a pair at runtime. Closed and open record patterns, nested pairs and records, wildcards, Text fields and shadowed names work in this direct form.

```sh
python3.12 catlang.py flow-native-build examples/aggregate-flow.df /tmp/diagram-aggregate
/tmp/diagram-aggregate 3 4
```

The executable prints `{"values":[16]}` without Python. The compiler still evaluates every field, including ignored ones: `let {x, ..} = {x=1, ignored=1/n} in x` fails when `n` is zero. Tail-position destructuring feeds recursive calls through flow jumps; a 5,000-step sum passed in both checked flow and the standalone executable.

The source interpreter and functional VM retain ordinary pair and record values. Native flow erases only a direct construction in a `let` pattern. A pair or record stored in a variable, returned, passed to a general function or selected dynamically still needs a runtime aggregate representation and is not covered by this increment. Python remains the frontend, reference evaluator and build driver; the generated program runs without it.
