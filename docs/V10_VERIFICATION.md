# v1.0 foundations verification record

The starting archive was `diagram-github-v0.9.0.zip` with 102 repository
files under `diagram/`. The unmodified baseline passed 344 tests.

The following checks were executed on macOS arm64 (Darwin 25.2.0), Python
3.12.16, and Lean 4.36.0:

| Check | Observed result |
|---|---|
| `python3.12 catlang.py project-verify` | `{"verified": true}` |
| `python3.12 -m unittest tests.test_foundations -v` | 7 tests passed |
| `python3.12 -m unittest tests.test_audit -v` | 19 tests passed |
| `python3.12 -m unittest tests.test_compiler_fuzz -v` | 1 generated-graph test passed (12 graphs, 48 inputs) |
| `python3.12 -m unittest discover -s tests -q` | 371 tests passed |
| `python3.12 benchmarks/audit_suite.py` | 143 prefixes, 37 terminal schedules, 564 rollback checks; all exhaustive |
| `python3.12 benchmarks/native_bench.py --iterations 100 --repeats 7` | four execution paths agreed on two scalar workloads; raw samples in `V10_BENCHMARK.json` |
| `lean proofs/Core.lean` | type checked successfully |
| `python3.12 catlang.py --version` | `diagram-language 1.0.0` |

The tests use fixed seeds and local fixtures. They exercise exact rational
share accounting, host-boundary forgery rejection, generation revocation,
malformed rewrite certificates, failed undo atomicity, composition
provenance, forged transition and trace rejection, bounded schedule exploration,
and pure compiler agreement. The Lean file proves statements about its own
finite model. Neither the test suite nor these model proofs establish general
Python implementation correctness. The direct Python comparison excludes
Diagram validation and history; the native and bytecode paths reuse prepared
programs. The measurements are restricted microbenchmarks, not language-wide
speed claims. CI is configured in `.github/workflows/tests.yml` and
`.github/workflows/foundations.yml`; hosted GitHub jobs were not run during
this local verification.

From the repository root, repeat with:

```sh
python3.12 catlang.py project-verify
python3.12 -m unittest discover -s tests -q
lean proofs/Core.lean
python3.12 benchmarks/audit_suite.py
python3.12 benchmarks/native_bench.py --iterations 100 --repeats 7
```

To create the same archive layout from the same file bytes:

```sh
python3.12 scripts/package.py diagram-github-v1.0.0.zip
```
