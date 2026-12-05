# Effect-aware validation in 3.10.0-alpha7

## Interference checking

Graph validation now indexes prior read and write locations. Exact names, wildcard
names and resource kinds each have conservative candidate sets. Location aliases
are still decided by the same `Footprint.conflicts` predicate as before. The
validator excludes already ordered candidates using the propagated effect
reachability bitset, then checks the remaining candidates with the exact
predicate. This retains rejection of unordered interference while avoiding
pairwise comparisons between unrelated named locations and avoiding scans of
ordered candidates.

The candidate index is deliberately a superset: a wildcard location consults
all effects in its resource kind, and an exact location consults both its exact
bucket and wildcard bucket. The exact predicate filters any conservative extra
candidates. This is a validation optimization, not a change to resource
semantics or effect inference.

The targeted checks passed for permissions, foundations and graph semantics:
86 tests. The complete suite ran 591 tests; 2 native guest build tests errored
because the installed Apple Command Line Tools clang does not recognize
`-riscv-add-build-attributes`; 7 tests were skipped by their platform/tool
requirements. No proof-assistant or hardware claim follows from this change.

## Limits

This increment addresses a validator hot path only. It does not provide a
common control-flow IR, general effect polymorphism, whole-language compiler
refinement, distributed fault tolerance, or hardware verification. See the
[master roadmap status](ROADMAP_STATUS.md) for the remaining work.
