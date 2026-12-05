# Whole-aggregate `if` joins in native flow (v3.10.0-alpha37)

The native flow compiler now joins a pair or record selected by `if` by transferring each scalar field through checked block edges. Later projection or destructuring uses the resulting static aggregate map. Both arms may construct fields in different source orders; record fields are aligned by name at the join. Nested pairs and records, aliases, Text fields and branch-local `let` bindings work within the restricted native subset.

```sh
python3.12 catlang.py flow-native-build examples/aggregate-choice-flow.df /tmp/diagram-aggregate-choice
/tmp/diagram-aggregate-choice -4
/tmp/diagram-aggregate-choice 3
```

The results are `{"values":[-5]}` and `{"values":[13]}`. The executable runs without Python. Only the selected arm executes: a division by zero in the other arm is not evaluated. The focused tests compare source interpreter, functional VM, checked flow and standalone execution, including mixed Text/Int aggregates and reversed record field order.

This is compile-time aggregate elimination over scalar fields. Native flow still cannot return an aggregate from an exported function, accept one as a function parameter, or join aggregate-valued `match` arms. Python remains the frontend, reference implementation and build driver.
