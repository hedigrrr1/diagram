# v3.9.0-alpha3 verification

Alpha3 extends the previously tested v3.9.0-alpha2 source archive. The local environment used macOS arm64, Python 3.12.16, Lean 4.36.0, Clang and LLD 23.1.7 for RV64, and QEMU 11.1.4.

| Check | Observed result |
|---|---|
| Full Python suite with RV64 tools and loopback enabled | 579 tests passed, zero skips |
| Project lock verification | Passed |
| Five exhaustive graph audits | 143 schedule prefixes, 37 terminal schedules, 564 rollback checks |
| Lean build and finite core | `lake build` and `lean proofs/Core.lean` passed |
| Compiler certificate | Square example compiled through Lean and ran in the existing VM. Separate Python compiler output passed Lean validation. The closed proof replays in Lean. |
| Scheduler certificate | The distinct-cell program's batched order differed from source order. The proof checked all within-batch permutations in the footprint model. |
| Undo certificate | The production machine and independent replay agreed on the survivor state. The closed cut certificate replayed in Lean. |
| Rejections | Valid but altered bytecode, ill-typed and repeated-register instructions, tampered scalar proofs, conflicting batches and a cut retaining a dependent were rejected. |
| Unicode and integers | A proof with non-BMP text, a NUL, quotation mark, backslash and a negative integer beyond 64 bits replayed successfully. |
| Hosted CI | Workflow included. Results above are local runs. |

Lean's `#print axioms` reported `propext`, `Classical.choice` and `Quot.sound` for `scalar_translation_total`, and `propext` and `Quot.sound` for `schedule_sound` and `cut_sound`. The proof semantics, trusted interfaces and replay commands are described in [checked semantics](CHECKED_SEMANTICS.md).

The [alpha2 verification record](ALPHA2_VERIFICATION.md) preserves the earlier separate 23-mode rebuild and QEMU comparisons. The kernel source and supplied images in alpha3 have the same bytes as in alpha2. Physical hardware testing, a general compiler refinement, distributed authority and the remaining roadmap work stay open.
