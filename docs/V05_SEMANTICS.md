# Structured tasks and causal communication

Version 0.5.0 adds a finite task machine over the resource primitives of [v0.4](V04_SEMANTICS.md). It is a separate typed execution frontend, not a concurrent implementation of the higher-order functional evaluator. `tasks.py` contains the transition rules; the `.json` syntax is a data-only task representation. All operations are atomic simulated transitions.

## 1. Static structure

A program consists of a finite rooted tree of task declarations, each with a finite body, ordered input and output types, and a unique name. Every nonroot declaration has exactly one syntactic spawn site; each activation runs at most once. Cancellation may prevent a spawn site from being reached. Channels have a fixed sender, receiver, ordered payload type and positive integral capacity. There are no dynamic endpoints, recursion or channel closure in this fragment.

A task's typing environment is a finite map of live registers to types. Instructions consume their input registers and introduce fresh output registers. Copy and disposal are inherited from the diagram type system and remain restricted to unrestricted types. A future $\mathrm{Future}_t(B)$ for a child $t$ with result boundary $B$ is introduced only by spawn. It is neither an ordinary primitive argument nor a channel payload. Cancel may inspect it without consuming it. Await consumes it exactly once.

Write $\Gamma \vdash a : \Gamma'$ for one instruction's typing judgment. If the child has boundary $A\to B$, the spawn and await rules are schematically

$$
\frac{\Gamma = \Gamma_0\uplus A}{\Gamma\vdash\mathrm{spawn}_t(A):\Gamma_0\uplus\mathrm{Future}_t(B)}
$$

$$
\frac{\Gamma = \Gamma_0\uplus\mathrm{Future}_t(B)}{\Gamma\vdash\mathrm{await}_t:\Gamma_0\uplus\mathrm{Text}\uplus B}.
$$

Here $\uplus$ is disjoint union of named register contexts, not unrestricted copying. `Text` carries `ok`, `failed` or `cancelled`. A send consumes the channel's payload boundary; a receive introduces exactly that boundary. Only the declared endpoint task can perform either instruction. The finish and checkpoint rules require that their argument lists enumerate the entire live context in output-boundary order; therefore neither rule can abandon a future or omit a linear resource. A checkpoint leaves the context unchanged on its noncancelled path.

## 2. Configurations and atomic transitions

A configuration is $(W,T,Q)$, where $W$ is a complete resource world, $T$ is the map of activated task records and $Q$ is the collection of FIFO queues. A record contains a program counter, a live context, a cancellation request bit, a status, and a result tuple. Spawn transfers its arguments into a fresh activation and creates the unique parent future. Send moves values from registers to the tail of a queue, and receive moves its head into new registers. A full queue disables sends; an empty queue disables receives. Await is enabled only when its child has finished, and moves the child's result into the parent, marking the child joined and clearing the child's result.

Cancel sets the child's request bit if it is running, without destroying its context. Checkpoint tests that bit and, if set, finishes with status `cancelled` and the declared output tuple. Finish yields status `ok` or explicit `failed` with the same typed boundary. These are cooperative cancellation and explicit failures, not exception unwinding. Cancellation does not interrupt a blocked operation, undo previously sent messages, or automatically cancel descendants. A child can finish before a request is observed.

The reference machine validates each transition on a detached copy of the state before committing it. Its complete result is defined only if the root has finished and all queues are empty. If the root is running but no instruction is enabled, the machine reports `deadlock`; if it has finished with queued messages, it reports `stranded` rather than discarding them. These are concrete terminal observations, not proofs of deadlock freedom or protocol compatibility.

## 3. Resource and task invariants

Let $V(S)$ be the multiset of values in live task registers, queued messages and uncollected results of state $S$, excluding private future handles. Inactive declarations and execution history are not owners. The sum of fractional rights for every resource generation is at most one; for each active generation it is exactly one, with exactly one live revocation authority. The two finite pool invariants of v0.4 remain unchanged. The multiset of original file tokens is conserved. Every activated, unjoined nonroot task has exactly one live future held by its parent.

**Proposition (preservation, restricted task machine).** Starting from a well-typed program and valid initial state, every enabled transition preserves typing and the resource and future invariants, assuming the previously specified primitive transitions preserve their local invariants.

*Proof.* Induct on the number of transitions. For a primitive, use its input/output typing rule, footprint projection and the v0.4 resource-conservation argument with all other task registers and queued values as the frame. Spawn, send, receive, await and finish move values between disjoint ownership locations without changing $V(S)$; their static rules ensure that the receiving boundary has the required types. Spawn adds exactly one new activation and one future. Await removes that future and clears the child's result, so no second await is possible. A finish or cancelled checkpoint cannot contain an unjoined child future by the return rule. Cancel only changes a flag. A noncancelled checkpoint changes no values. Bounded queue operations preserve capacity by their enabling conditions. No other transitions exist. The machine checks the global ledger and unique-handle invariant after every step. $\square$

The conservation theorem does not say that a resource can always be recovered by the root: an undelivered message still owns its payload. Nor does the ledger authenticate untrusted Python callers. Runtime objects are trusted host representations; the source format cannot mint protected rights or private future handles.

**Proposition (finite transition bound).** Every execution performs at most $\sum_t |\mathrm{body}(t)|$ transitions. Each successful transition increments exactly one activation's program counter, and every activation is created at most once. This excludes infinite transition sequences but does not exclude deadlock, stranded messages or an externally chosen finite step budget. $\square$

## 4. Independence and schedule equivalence

Associate to each enabled transition $a$ its touched control coordinates $C_a$ (own task, additionally the child on spawn/cancel/await) and its touched queue coordinate, if any. Treat all accesses to the same queue or task-control record as conflicting. Primitive transitions also have actual projected store read/write footprints $R_a,W_a$. A sufficient condition for independence of two enabled transitions is

$$
C_a\cap C_b=\varnothing,\qquad
W_a\cap(R_b\cup W_b)=\varnothing,\qquad
W_b\cap(R_a\cup W_a)=\varnothing.
$$

In this notation queue coordinates are included in $C$. The condition is conservative: even two queue operations whose results might happen to commute are treated as dependent.

**Proposition (local diamond).** If two transitions are enabled in a valid state and satisfy the condition above, both execution orders are enabled, reach the same configuration, and have equal per-transition observations.

*Proof.* Neither transition can change the other's task record, queue, or enablement conditions. The inputs of each primitive remain unchanged, and its read and write projection is unchanged by the other. The two deterministic local computations therefore have identical outputs and local observations in either order. Updates to disjoint control records and queues commute; store updates commute because their write coordinates are disjoint and neither reads the other's writes. The combined configuration agrees on every coordinate. By preservation both intermediate configurations are valid. $\square$

Consequently, executions connected by adjacent swaps of these independent enabled transitions agree on their final state and their event-indexed observations (up to chronological event ID renaming). This is not an assertion that all schedules are equivalent. Two tasks writing the same cell, competing for a finite pool, or racing a cancel request against a checkpoint may exhibit different observations. `Machine.independence` computes a concrete sufficient certificate using tentative pure state transitions; `Machine.check_diamond` compares the two local schedules. Neither is a static proof for arbitrary input states.

## 5. Causal rollback

An event stores its activation, program counter, instruction kind, touched coordinates, actual store footprint and local observation. Its predecessor set includes every earlier event with overlapping control/queue coordinates or conflicting store footprints. This conservative dependence relation is acyclic in event order. It includes spawn-before-child, send/receive FIFO order, child-finish-before-await, cancel/checkpoint order and shared resource interference.

To undo event $e$, remove $e$ and every event transitively dependent on it. Undo without cascade is allowed only when no such dependent has executed. The remaining history is downward closed in the dependence relation. The machine reconstructs the retained history from the initial configuration, checks each recorded event including its observation and predecessor IDs, and commits the reconstructed state only after the entire replay succeeds. Event IDs remain fresh after undo.

**Proposition (selective replay).** Under the deterministic local transition hypotheses of Section 4, the retained subsequence after cascading undo is executable and reproduces its recorded local observations.

*Proof.* Each removed event preceding a retained event must be independent of it in the recorded history, since a direct conflict would have forced removal of the latter. Move removed events rightwards across retained events by adjacent swaps. For such a swap, the later event was already enabled before the earlier independent event: its enabling conditions and register arguments concern untouched control and queue coordinates, and its actual primitive footprint depends on those unchanged arguments. Its state projection is also unchanged. Thus the local diamond argument applies to each swap, preserving observations. Repeating gives an execution with all retained events first in original relative order. Their predecessor sets are exactly the original sets because no deleted predecessor can remain on a retained event. Executing that prefix reconstructs the state. $\square$

The implementation validates replay rather than relying solely on this written argument. Rollback cost is proportional to replay of the retained history, not a constant-time inverse log. The retained observations are in-machine observations only. No host I/O is performed and no external message is reversed.

## 6. Integration and bounded exploration

`task_from_diagram` translates a validated first-order graph to a task by following its stored topological order, mapping each wire to one register and appending a finish instruction. The translation preserves the chosen serial evaluation by induction on the graph's nodes. It does not assert equivalence with every possible interleaving alongside other tasks.

`explore` enumerates enabled schedule prefixes for fixed inputs and an initial world, up to an explicit prefix budget. It groups terminal schedules by machine status, result (or blocked snapshot), and final resource world. Each group includes a witness schedule. A budget-exhausted report is marked nonexhaustive, and says nothing about unvisited schedules. No reduction based on the local diamond property is used in this version.

## 7. Scope

The tasks model is finite and single-activation, with bounded single-sender/single-receiver channels, explicit join and cooperative cancellation. It has no general session-type checking, dynamic task creation in loops, automatic supervision/retry, real asynchronous I/O, host-thread scheduling for effectful programs, or automatic cancellation cleanup. Separate-process pure graph execution from v0.3 is unchanged. The proofs above are written arguments for the restricted transition model, not mechanized verification of the Python implementation or a production runtime.
