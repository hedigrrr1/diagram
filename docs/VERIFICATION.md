# Verification tools

The graph audit and trace checker operate on the finite explicit diagram
language. They do not run real system calls or check arbitrary functional or
structured task programs.

## Explore schedules

```sh
python3 catlang.py audit examples/resources.cat distinct \
  --args '[4,5]' --world '{"cells":{"left":0,"right":0},"capacity":2}' \
  --rollback
```

This checks 69 prefixes, 20 complete schedules and 310 cascading undo commands.
`--limit N` bounds the number of processed prefixes; an unfinished report has
`exhaustive: false`. A state, record or rollback mismatch raises an error.

## Export and verify an execution trace

```sh
python3 catlang.py trace-export examples/permissions.cat roundtrip \
  --args '[7]' --world '{"cells":{},"capacity":0,"vault_capacity":1}' \
  > trace.json
python3 catlang.py trace-verify examples/permissions.cat roundtrip trace.json \
  --args '[7]' --world '{"cells":{},"capacity":0,"vault_capacity":1}'
```

The checker replays the records using the separate full-state oracle. Altering
outputs, resources, ordering or the initial-state claim invalidates the trace.
The verifier accepts legal incomplete prefixes as well as complete traces, and
reports which was supplied. Trace files can contain sensitive input values and
virtual file contents. They must not be treated as authentication or published
without inspecting the contents.

## Precedence provenance

```sh
python3 catlang.py effects examples/composition.cat left
python3 catlang.py effects examples/composition.cat right
```

Both graphs infer no conflict after the write's cell name becomes known. The
`orders` list contains all precedence edges; `inferred_orders` identifies the
ones that the compiler may re-derive during inlining. Version 1 serialized
files are accepted with their order edges treated as explicit. The mathematical
contract and limitations are in [V10_SEMANTICS.md](V10_SEMANTICS.md).

## Reproduce the finite audit set

```sh
python3 benchmarks/audit_suite.py
python3 -m unittest discover -s tests -v
```

These checks are separate from the native timing benchmarks. The finite audit
is a differential experiment, not a proof of the entire implementation.
