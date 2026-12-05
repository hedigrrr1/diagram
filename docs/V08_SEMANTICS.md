# Portable bytecode and scalar native semantics

## Scope

The backend is defined for finite acyclic graphs over the pure scalar types
`Int`, `Bool` and `Text`. The C target supports only `Int` and `Bool`. It does
not execute resource operations, task programs, general functional closures,
explicit precedence edges or external effects. Its observation is the ordered
final boundary, not execution history, resource usage, timing or rollback.

The integer reference model is $\mathbb Z$ (Python arbitrary-precision
integers, subject to host resource and conversion limits). Booleans are a
distinct type, not a subtype of `Int`. Text has Python's Unicode string
semantics. Termination in the finite fragment assumes each host primitive
returns and enough host resources are available.

## 1. Bytecode format and typing

A bytecode object contains a domain $D$, a codomain $C$, an ordered sequence
of instructions and a list $o$ of output registers. Its serialized format is
`diagram.bytecode.v1`. Input registers are numbered consecutively from zero;
each instruction allocates its outputs consecutively after all earlier
registers. An instruction consists of an opcode, ordered source registers,
ordered output types and an optional scalar literal. The opcode signatures
are defined separately from the graph validator in `bytecode.py`.

Let $L$ be a finite map from live register identifiers to scalar types, and
$n$ the next fresh register identifier. For a primitive with signature
$\sigma=(A_1,\ldots,A_k)\to(B_1,\ldots,B_m)$, the typing transition is

$$
\frac{L(r_i)=A_i\quad r_i\ne r_j\ (i\ne j)\quad
\sigma\text{ is valid for the opcode and literal}}
{(L,n)\longrightarrow
\left((L\setminus\{r_1,\ldots,r_k\})\cup
\{n+j:B_{j+1}\mid 0\le j<m\},\ n+m\right)}.
$$

Registers are consumed once. `copy` explicitly creates two fresh registers;
`drop` consumes its input without output. `id` creates a fresh output of the
same type. Constants consume no registers. All scalar types admit these
structural operations. The verifier accepts only if the final live register
set is exactly the ordered output boundary (each register occurs once), with
types $C$. It rejects unknown opcodes and versions, unexpected literals,
non-integer register identifiers (including Python booleans), duplicate JSON
keys, missing or extra fields and invalid types. Explicit file and instruction
budgets bound the accepted representation, not the computation's integer or
string sizes.

### Proposition 1 (preservation and finite execution)

Given accepted bytecode and inputs realizing $D$, after each successful
instruction the runtime live registers realize exactly the corresponding
typing map $L$. Every output has its declared type. Under totality and host
resource assumptions, the evaluator finishes after exactly the listed
instructions.

**Proof.** Initially $L$ enumerates $D$, and the host input checker enforces
its ordered types. The induction hypothesis supplies values of the correct
types at every source register. For structural instructions, the specified
copy, identity, discard and constant operations produce the declared number
and types of values. Each supported primitive has the declared scalar
signature. Removing the source registers and adding the outputs therefore
realizes the next typing map. Fresh numbering prevents overwriting a live
register. The final check ensures that precisely the declared outputs remain.
The list is finite and no instruction can branch or loop. $\square$

This is a written argument about the instruction semantics and verifier. The
Python implementation and its host primitives are not mechanically verified.

## 2. Translation from graphs

The compiler traverses a validated pure graph in its stored topological
order. It maps each graph input wire to the corresponding input register and
assigns fresh consecutive registers to every node's ordered outputs.
Registers appearing in node inputs and the final boundary are obtained from
this map. The compiler reconstructs the graph from the bytecode and checks
exact structural canonical equality with the original graph. The reconstructed
graph is used for translation validation, not for VM evaluation.

### Proposition 2 (scalar simulation)

Let $d$ be a graph admitted by the bytecode compiler and $b$ its output. For
all well-typed inputs $x$ on which the reference scalar evaluator returns,

$$
\operatorname{eval}_{\mathrm{VM}}(b,x)=\operatorname{eval}_{\mathrm{graph}}(d,x).
$$

**Proof.** The wire-to-register map preserves the ordered boundary and
producer/consumer incidence. The reconstructed graph has the same generator
identities and literals. Run the graph in the stored order. Induct over the
nodes: the register corresponding to each live wire contains the same value
as the graph machine. The two scalar primitive definitions agree on their
input domains, and the structural operations consume and produce the same
values. Consequently the invariant holds after each instruction. At the
boundary the invariant gives the result. Independent pure nodes on disjoint
wires commute, so changing the legal schedule cannot alter the final scalar
values under these assumptions. $\square$

The independent signature/evaluation table is intentionally small. A future
opcode must be added to both models, tested and justified; structural equality
alone cannot prove agreement of the primitive implementations.

## 3. Native interpretation

Write $I=[-2^{63},2^{63}-1] \cap \mathbb Z$. Each native register contains a
C `int64_t`. Booleans are encoded by 0 and 1, with separate boundary type
metadata. For input values outside $I$, a typed host wrapper rejects the
native call before conversion. The code generator supports explicit
copy/drop/identity, integer/Boolean constants, increment, decrement, double,
addition, multiplication, integer equality and Boolean negation. It emits only
fixed C templates and checked integer literals, never source text as C code.

The native evaluator is partial on $\mathbb Z$: every constant and arithmetic
intermediate must lie in $I$. Addition, subtraction and multiplication use
GCC/Clang checked-overflow builtins. The assumed compiler contract is that
these operations detect out-of-range mathematical results rather than causing
undefined signed overflow. The minimum signed literal uses `INT64_MIN`.
Booleans remain 0 or 1. All outputs are stored only after the last successful
instruction.

### Proposition 3 (native success and exact fallback)

For an admitted graph and a typed input, let $b$ be its validated bytecode.
Assume the C compiler, linker, loader, ABI and fixed code templates implement
the stated semantics correctly. If native execution succeeds, then

$$
\operatorname{decode}(\operatorname{eval}_{\mathrm C}(b,x))
=\operatorname{eval}_{\mathrm{VM}}(b,x).
$$

If any input, constant or intermediate integer cannot be represented in $I$,
strict native execution reports overflow; default execution recomputes the
whole graph with the exact VM. Thus default execution preserves scalar final
values on inputs for which the exact evaluator returns, provided compilation
and the host environment succeed.

**Proof.** Induct on instructions, strengthening the simulation invariant so
that every native integer is the exact VM integer and each Boolean is its 0/1
encoding. The invariant holds for checked inputs. Structural instructions
preserve it; constants either encode exactly or report overflow. Checked
arithmetic either reports overflow or returns the exact representable result.
Equality and negation preserve the encoding. No successful instruction
introduces an invalid Boolean or an out-of-range integer. Consequently a
successful native run returns precisely the encoded VM boundary. On overflow
no output has been published and no effect has occurred. Re-evaluation from
the original input is permitted because the entire admitted fragment is pure.
The VM simulation gives the claimed result. $\square$

Compiler errors, loader errors, exhausted host memory and invalid input types
are not numerical overflow and are not silently converted into a successful
result. The fallback does not extend the native language to text or effects.

### Counterexample: final-value equality does not imply native-status equality

Let $f(x)=x+1$ and $g(x)=x-1$. Over $\mathbb Z$, $g\circ f=1$. At
$x=2^{63}-1$, the original composite overflows its intermediate native
register; the identity does not. Hence the existing integer rewrite
certificates do not preserve strict native overflow observations. They do
preserve the final-value observation with exact fallback under Proposition 3.
The compiler does not claim strict-native-status or cost equivalence.

## 4. Native ABI and trust boundary

The generated C exports `diagram_run` and `diagram_bytecode_sha256`. The ABI
uses input/output arrays of `int64_t` and their lengths. See
[`diagram_native.h`](../include/diagram_native.h). Return status 0 means
success, 1 means overflow, and 2 means invalid length, null nonempty buffer
or noncanonical Boolean input. The caller must supply valid readable and
writable buffers of the declared lengths. This is not a memory-safe ABI for
arbitrary invalid pointers. The host wrapper owns the arrays and checks
boundary types before each call.

The embedded SHA-256 digest identifies the exact serialized bytecode; it
allows detection of accidental mismatches on loading an AOT artifact. It is
self-reported by the library, not evidence that the machine code is correct.
Only trusted locally built libraries may be loaded. Native dynamic libraries
and the selected compiler have the full privileges of the process. This
interface does not authorize arbitrary foreign primitives within the Diagram
language and does not certify foreign code, purity or security.

## 5. Cost and verification

Validation walks the instruction and register lists once (expected linear time
with hash maps, excluding serialization, literal processing and graph
canonicalization). The prepared VM can be reused without reconstructing the
graph. Native compilation and loading occur before calls. The native C code
contains one straight-line template per instruction and is subject to
compiler optimization. No debugger history is retained in either fast path.

Regression tests compare the native and bytecode paths with the reference
interpreter, including exact boundary cases and malformed artifacts. Tests
are evidence for the implementation, not a machine-checked compiler proof.
See the [backend guide](NATIVE.md) and the recorded [microbenchmark](NATIVE_BENCHMARK.json).
