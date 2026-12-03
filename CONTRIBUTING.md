# Contributing

Use Python 3.10 or later. No installation is needed for the reference interpreter.

Before submitting a change, run:

```sh
python3 -m unittest discover -s tests -v
```

Add regression tests for bugs and new language constructs. Keep example programs executable. Changes to typing, effects, rewriting or rollback should document their assumptions and the observations they preserve in `docs/`. Distinguish tested behavior from mathematical proofs and unimplemented proposals. Do not update generated example certificates by hand; regenerate them with the CLI.

Keep the pure functional fragment separate from resource-bearing values until a sound permission discipline supports their use together. In particular, do not admit a new independent composition merely because its data wires are disjoint.

See [the roadmap](docs/ROADMAP_STATUS.md) for the current development scope.
