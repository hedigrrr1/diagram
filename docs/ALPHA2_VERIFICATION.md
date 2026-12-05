# v3.9.0-alpha2 local verification

This archive extends the user-supplied `diagram-github-v3.9.0-alpha1.zip`.
The two supplied copies of that source archive had identical SHA-256 hashes.
The two RV64 image archives were also identical. The standalone
`V32_SEMANTICS.md` matched the v3.2 archive; the v3.9 source contains a later
revision of that document.

Executed on macOS arm64 (Darwin 25.2.0), Python 3.12.16, Lean 4.36.0,
Homebrew Clang/LLD 23.1.7 and QEMU 11.1.4:

| Check | Result |
|---|---|
| `python3.12 catlang.py project-verify` | verified |
| `python3.12 -m unittest discover -s tests -q` with `RISCV_CLANG` and `RISCV_LLD` set to the Homebrew tools | 570 run, 570 passed, 0 skipped |
| Two loopback RPC integration tests | passed with local socket permission |
| Pinned prebuilt RV64 parent/child guests | software instruction oracle agreed with the host C ledger over 80 schedules |
| `python3.12 scripts/verify_rv64_images.py --mode all` | all 23 prebuilt kernel images booted under QEMU 11.1.4 and passed their mode-specific serial transcript validators; per-image hashes in `V39_ALPHA2_QEMU.json` |
| `python3.12 scripts/verify_rv64_source.py --mode all` with the same cross-toolchain | all 23 modes built from current source and passed their QEMU boot validators; built-image hashes in `V39_ALPHA2_SOURCE_QEMU.json` |
| Repeated source build on the same toolchain | 23 of 23 ELF hashes matched the first source build |
| Extracted GitHub-ready ZIP | one `diagram/` root; project verification and Lean passed; all 23 source modes rebuilt and booted, with hashes matching the working tree build |
| `lean proofs/Core.lean` | checked |
| `python3.12 benchmarks/audit_suite.py` | five fixed audits exhaustive |
| `python3.12 benchmarks/native_bench.py --iterations 100 --repeats 7` | all four paths agreed on two scalar workloads; raw timings in `V39_ALPHA2_BENCHMARK.json` |

The ordinary test run requires local loopback socket permission for two RPC
integration tests. This workspace initially denied socket binding; those tests
passed when rerun with that permission. The systems CLI test now invokes the
same Python interpreter as the test suite, rather than the machine's default
`python3` executable.

The two prebuilt guest fixtures came from the supplied RV64 image archive and
are pinned by SHA-256: parent
`7477738ff5a3e6937db9da90622b94dd8408fc9f82927af4926dbd7468526264`,
child `bd7f5e4459ed716773e26abf9727769f88c07c5daad65752781249c8125cab9c`.
Their software-oracle run checks those bytes against the compiled C ledger.
Homebrew Clang/LLD 23.1.7 enabled source builds, and all 23 source-built
images passed the same mode-specific boot contracts as the supplied images.
None of the 23 source-built ELF hashes matched the corresponding supplied
prebuilt ELF hash. Two independent builds on this host and toolchain produced
identical hashes for all 23 modes. The prebuilt bytes' provenance therefore
remains unestablished; differing toolchains or build inputs may explain the
hash differences. QEMU execution does not establish that QEMU implements physical
hardware exactly, or any hardware refinement theorem. The Lean file proves
properties of separate finite
models, not the Python, C or RV64 implementations. The benchmark compares
different execution contracts and does not establish a general speed claim.
Hosted GitHub CI was configured but not run locally.
