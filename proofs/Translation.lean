import Lean

/- Register allocation for Diagram's pure, straight-line graph format.
   The two evaluators have separate stores: explicit wire names on the source
   side and consecutive list positions on the bytecode side. -/
namespace Diagram.Translation
open Lean

inductive Literal where
  | none
  | integer (n : Int)
  | boolean (b : Bool)
  | text (s : String)
  deriving DecidableEq, Repr

structure Port where
  wire : Nat
  «type» : String
  deriving DecidableEq, FromJson

structure Node where
  op : String
  inputs : List Nat
  outputs : List Port
  literal : Literal

structure Graph where
  inputs : List Port
  nodes : List Node
  outputs : List Port

structure Inst where
  op : String
  src : List Nat
  types : List String
  literal : Literal
  deriving DecidableEq

structure Code where
  domain : List String
  code : List Inst
  outputs : List Nat
  codomain : List String
  deriving DecidableEq

abbrev Primitive (V : Type) := String → Literal → List V → Option (List V)

-- Both store interfaces reject an unavailable read.
def wireRead (w : Nat) : List (Nat × V) → Option V
  | [] => none
  | (k, v) :: rest => if w = k then some v else wireRead w rest

def resolve (w : Nat) : List Nat → Option Nat
  | [] => none
  | k :: rest => if w = k then some 0 else (resolve w rest).map Nat.succ

def wireIds (ps : List Port) := ps.map Port.wire
def portTypes (ps : List Port) := ps.map Port.type

def assemble (keys : List Nat) : List Node → List Port → Option (List Inst × List Nat)
  | [], outs => do
    let ret ← (wireIds outs).mapM (fun w => resolve w keys)
    return ([], ret)
  | n :: ns, outs => do
    let src ← n.inputs.mapM (fun w => resolve w keys)
    let (tail, ret) ← assemble (keys ++ wireIds n.outputs) ns outs
    return (⟨n.op, src, portTypes n.outputs, n.literal⟩ :: tail, ret)

def compile (g : Graph) : Option Code := do
  let (code, ret) ← assemble (wireIds g.inputs) g.nodes g.outputs
  return ⟨portTypes g.inputs, code, ret, portTypes g.outputs⟩

def graphSteps (p : Primitive V) (env : List (Nat × V)) : List Node → List Port → Option (List V)
  | [], outs => (wireIds outs).mapM (fun w => wireRead w env)
  | n :: ns, outs => do
    let args ← n.inputs.mapM (fun w => wireRead w env)
    let vals ← p n.op n.literal args
    guard (vals.length = n.outputs.length)
    graphSteps p (env ++ (wireIds n.outputs).zip vals) ns outs

def vmSteps (p : Primitive V) (regs : List V) : List Inst → List Nat → Option (List V)
  | [], outs => outs.mapM (fun i => regs[i]?)
  | i :: rest, outs => do
    let args ← i.src.mapM (fun r => regs[r]?)
    let vals ← p i.op i.literal args
    guard (vals.length = i.types.length)
    vmSteps p (regs ++ vals) rest outs

def graphRun (p : Primitive V) (g : Graph) (args : List V) : Option (List V) := do
  guard (args.length = g.inputs.length)
  graphSteps p ((wireIds g.inputs).zip args) g.nodes g.outputs

def vmRun (p : Primitive V) (bc : Code) (args : List V) : Option (List V) := do
  guard (args.length = bc.domain.length)
  vmSteps p args bc.code bc.outputs

private theorem lookup_resolved (env : List (Nat × V)) (w r : Nat)
    (h : resolve w (env.map Prod.fst) = some r) :
    wireRead w env = (env.map Prod.snd)[r]? := by
  induction env generalizing r with
  | nil => simp [resolve] at h
  | cons kv rest ih =>
    obtain ⟨k, v⟩ := kv
    by_cases eq : w = k
    · simp [resolve, eq] at h
      subst r
      simp [wireRead, eq]
    · cases hr : resolve w (rest.map Prod.fst) with
      | none => simp [resolve, eq, hr] at h
      | some j =>
        simp [resolve, eq, hr] at h
        subst r
        simpa [wireRead, eq] using ih j hr

private theorem reads_resolved (env : List (Nat × V)) (ws rs : List Nat)
    (h : ws.mapM (fun w => resolve w (env.map Prod.fst)) = some rs) :
    ws.mapM (fun w => wireRead w env) = rs.mapM (fun r => (env.map Prod.snd)[r]?) := by
  induction ws generalizing rs with
  | nil => simp at h; subst rs; rfl
  | cons w ws ih =>
    cases hr : resolve w (env.map Prod.fst) <;>
      simp [List.mapM_cons, hr] at h
    rename_i r
    cases ht : ws.mapM (fun w => resolve w (env.map Prod.fst)) <;> simp [ht] at h
    subst rs
    simp only [List.mapM_cons, lookup_resolved env w r hr, ih _ ht]

private theorem zip_cols (ks : List Nat) (vs : List V) (h : ks.length = vs.length) :
    ((ks.zip vs).map Prod.fst = ks) ∧ ((ks.zip vs).map Prod.snd = vs) := by
  induction ks generalizing vs with
  | nil => cases vs <;> simp_all
  | cons k ks ih =>
    cases vs with
    | nil => simp at h
    | cons v vs =>
      simp at h
      obtain ⟨hl, hr⟩ := ih vs h
      exact ⟨congrArg (k :: ·) hl, congrArg (v :: ·) hr⟩

private theorem steps_correct (p : Primitive V) (env : List (Nat × V))
    (ns : List Node) (outs : List Port) (code : List Inst) (ret : List Nat)
    (h : assemble (env.map Prod.fst) ns outs = some (code, ret)) :
    graphSteps p env ns outs = vmSteps p (env.map Prod.snd) code ret := by
  induction ns generalizing env code ret with
  | nil =>
    cases hr : (wireIds outs).mapM (fun w => resolve w (env.map Prod.fst)) <;>
      simp [assemble, hr] at h
    obtain ⟨rfl, rfl⟩ := h
    exact reads_resolved _ _ _ hr
  | cons n ns ih =>
    cases hr : n.inputs.mapM (fun w => resolve w (env.map Prod.fst)) <;>
      simp [assemble, hr] at h
    rename_i src
    cases ht : assemble (env.map Prod.fst ++ wireIds n.outputs) ns outs with
    | none => simp [ht] at h
    | some pair =>
      obtain ⟨tail, out⟩ := pair
      simp [ht] at h
      obtain ⟨rfl, rfl⟩ := h
      simp only [graphSteps, vmSteps, reads_resolved _ _ _ hr]
      cases ha : src.mapM (fun r => (env.map Prod.snd)[r]?) <;> simp
      rename_i args
      cases hv : p n.op n.literal args <;> simp
      rename_i vals
      by_cases len : vals.length = n.outputs.length
      · have hz := zip_cols (wireIds n.outputs) vals (by simpa [wireIds] using len.symm)
        have step_eq := ih (env ++ (wireIds n.outputs).zip vals) tail out (by simpa [hz.1] using ht)
        simpa [guard, len, portTypes, hz.2] using step_eq
      · simp [guard, len, portTypes]
        rfl

/-- Register allocation preserves results, primitive failures and arity failures.
    The quantifiers range over every input, value type and partial primitive algebra. -/
theorem compile_correct (g : Graph) (bc : Code) (h : compile g = some bc)
    (p : Primitive V) (args : List V) : graphRun p g args = vmRun p bc args := by
  cases ha : assemble (wireIds g.inputs) g.nodes g.outputs <;> simp [compile, ha] at h
  rename_i pair
  obtain ⟨code, ret⟩ := pair
  subst bc
  by_cases len : args.length = g.inputs.length
  · have hz := zip_cols (wireIds g.inputs) args (by simpa [wireIds] using len.symm)
    have step_eq := steps_correct p ((wireIds g.inputs).zip args) g.nodes g.outputs code ret
      (by simpa [hz.1] using ha)
    simpa [guard, graphRun, vmRun, len, portTypes, hz.2] using step_eq
  · simp [guard, graphRun, vmRun, portTypes, len]
    rfl


-- A consumed register stays in the backing array and becomes unreadable.
def takeable (next : Nat) (used : List Nat) : List Nat → Bool
  | [] => true
  | r :: rs => r < next && !(used.contains r) && takeable next (r :: used) rs

def linearCheck (next : Nat) (used : List Nat) : List Inst → List Nat → Bool
  | [], outs => takeable next used outs && used.length + outs.length == next
  | i :: rest, outs => takeable next used i.src &&
      linearCheck (next + i.types.length) (i.src ++ used) rest outs

def consumeSteps (p : Primitive V) (regs : List V) (used : List Nat) :
    List Inst → List Nat → Option (List V)
  | [], outs => do
    guard (takeable regs.length used outs && used.length + outs.length == regs.length)
    outs.mapM (fun r => regs[r]?)
  | i :: rest, outs => do
    guard (takeable regs.length used i.src)
    let args ← i.src.mapM (fun r => regs[r]?)
    let vals ← p i.op i.literal args
    guard (vals.length = i.types.length)
    consumeSteps p (regs ++ vals) (i.src ++ used) rest outs

def consumeRun (p : Primitive V) (bc : Code) (args : List V) := do
  guard (args.length = bc.domain.length)
  consumeSteps p args [] bc.code bc.outputs

private theorem checked_steps (p : Primitive V) (regs : List V) (used : List Nat)
    (code : List Inst) (outs : List Nat) (h : linearCheck regs.length used code outs = true) :
    consumeSteps p regs used code outs = vmSteps p regs code outs := by
  induction code generalizing regs used with
  | nil =>
    unfold linearCheck at h
    simp [consumeSteps, vmSteps, h, guard]
  | cons i rest ih =>
    obtain ⟨canRead, tailOk⟩ := Bool.and_eq_true_iff.mp h
    simp only [consumeSteps, vmSteps, canRead]
    cases hr : i.src.mapM (fun r => regs[r]?) with
    | none => rfl
    | some args =>
      cases hv : p i.op i.literal args with
      | none => simp [guard, hv]
      | some vals =>
        by_cases len : vals.length = i.types.length
        · simpa [guard, hv, len] using ih (regs ++ vals) (i.src ++ used) (by simpa [len] using tailOk)
        · simp [guard, hv, len]; rfl

/-- The executable validator requires the exact emitted program and successful
    linear consumption, including the final boundary. -/
def accepts (g : Graph) (target : Code) : Bool :=
  decide (compile g = some target) && linearCheck target.domain.length [] target.code target.outputs

theorem accepts_sound (g : Graph) (target : Code) (h : accepts g target = true)
    (p : Primitive V) (args : List V) :
    graphRun p g args = consumeRun p target args := by
  obtain ⟨eqCode, linear⟩ := Bool.and_eq_true_iff.mp h
  rw [compile_correct g target (of_decide_eq_true eqCode) p args]
  by_cases len : args.length = target.domain.length
  · simpa [guard, vmRun, consumeRun, len] using
      (checked_steps p args [] target.code target.outputs (by simpa [len] using linear)).symm
  · simp [guard, vmRun, consumeRun, len]; rfl

end Diagram.Translation
