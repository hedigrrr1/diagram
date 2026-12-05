import Translation

namespace Diagram.Translation

-- Diagram's pure scalar signatures, including the structural operations.
def scalarSignature : Primitive String
  | "const", .integer _, [] => some ["Int"]
  | "const", .boolean _, [] => some ["Bool"]
  | "const", .text _, [] => some ["Text"]
  | "id", .none, [t] => some [t]
  | "copy", .none, [t] => some [t, t]
  | "drop", .none, [_] => some []
  | "inc", .none, ["Int"] | "dec", .none, ["Int"] | "double", .none, ["Int"] => some ["Int"]
  | "add", .none, ["Int", "Int"] | "mul", .none, ["Int", "Int"] => some ["Int"]
  | "eq", .none, ["Int", "Int"] => some ["Bool"]
  | "not", .none, ["Bool"] => some ["Bool"]
  | "upper", .none, ["Text"] | "reverse", .none, ["Text"] => some ["Text"]
  | "concat", .none, ["Text", "Text"] => some ["Text"]
  | "length", .none, ["Text"] => some ["Int"]
  | "to_text", .none, ["Int"] => some ["Text"]
  | _, _, _ => none

def isScalar (t : String) := ["Int", "Bool", "Text"].contains t

def typedSteps (regs : List String) : List Inst → List Nat → List String → Bool
  | [], out, cod => decide (out.mapM (fun r => regs[r]?) = some cod)
  | i :: rest, out, cod =>
    match i.src.mapM (fun r => regs[r]?) with
    | none => false
    | some ts => decide (scalarSignature i.op i.literal ts = some i.types) &&
        typedSteps (regs ++ i.types) rest out cod

def checked (g : Graph) (bc : Code) : Bool :=
  accepts g bc && bc.domain.all isScalar && typedSteps bc.domain bc.code bc.outputs bc.codomain

def Implements (tag : V → String) (p : Primitive V) : Prop :=
  ∀ op lit args ts, scalarSignature op lit (args.map tag) = some ts →
    ∃ ys, p op lit args = some ys ∧ ys.map tag = ts

private theorem read_typed (tag : V → String) (vs : List V) (ids : List Nat) (ts : List String)
    (h : ids.mapM (fun r => (vs.map tag)[r]?) = some ts) :
    ∃ xs, ids.mapM (fun r => vs[r]?) = some xs ∧ xs.map tag = ts := by
  induction ids generalizing ts with
  | nil => simp at h; subst ts; exact ⟨[], rfl, rfl⟩
  | cons i rest ih =>
    cases hi : vs[i]? with
    | none => simp [List.mapM_cons, List.getElem?_map, hi] at h
    | some v =>
      cases hr : rest.mapM (fun r => (vs.map tag)[r]?) with
      | none =>
        simp only [List.mapM_cons, hr] at h
        simp [hi] at h
      | some types =>
        simp only [List.mapM_cons, hr] at h
        simp [hi] at h
        subst ts
        obtain ⟨xs, hx, ht⟩ := ih types hr
        exact ⟨v :: xs, by simp [List.mapM_cons, hi, hx], by simp [ht]⟩

private theorem typed_progress (tag : V → String) (p : Primitive V) (impl : Implements tag p)
    (vs : List V) (code : List Inst) (out : List Nat) (cod : List String)
    (valid : typedSteps (vs.map tag) code out cod = true) :
    ∃ ys, vmSteps p vs code out = some ys ∧ ys.map tag = cod := by
  induction code generalizing vs with
  | nil => exact read_typed _ _ _ _ (of_decide_eq_true valid)
  | cons i rest ih =>
    cases hr : i.src.mapM (fun r => (vs.map tag)[r]?) with
    | none => simp only [typedSteps, hr, Bool.false_eq_true] at valid
    | some ts =>
      obtain ⟨hsig, htail⟩ := Bool.and_eq_true_iff.mp (by simpa only [typedSteps, hr] using valid)
      obtain ⟨xs, hx, hts⟩ := read_typed _ _ _ _ hr
      obtain ⟨vals, hv, hvts⟩ := impl i.op i.literal xs i.types (by simpa [hts] using of_decide_eq_true hsig)
      have len : vals.length = i.types.length := by simpa using congrArg List.length hvts
      obtain ⟨ys, hy, result⟩ := ih (vs ++ vals) (by simpa [hvts] using htail)
      exact ⟨ys, by simp [vmSteps, hx, hv, guard, len, hy], result⟩

/-- An accepted translation returns the same well-typed output on both machines
    for every well-typed input, provided its primitive calls implement the signatures. -/
theorem checked_total (g : Graph) (bc : Code) (h : checked g bc = true)
    (tag : V → String) (p : Primitive V) (impl : Implements tag p) (args : List V)
    (argTypes : args.map tag = bc.domain) :
    ∃ ys, graphRun p g args = some ys ∧ consumeRun p bc args = some ys ∧ ys.map tag = bc.codomain := by
  obtain ⟨pair, types⟩ := Bool.and_eq_true_iff.mp h
  obtain ⟨accepted, _⟩ := Bool.and_eq_true_iff.mp pair
  obtain ⟨ys, hy, tags⟩ := typed_progress tag p impl args bc.code bc.outputs bc.codomain
    (by simpa [argTypes] using types)
  have len : args.length = bc.domain.length := by simpa using congrArg List.length argTypes
  have hp : vmRun p bc args = some ys := by simpa [vmRun, guard, len] using hy
  have alloc := of_decide_eq_true (Bool.and_eq_true_iff.mp accepted).1
  have graph := (compile_correct g bc alloc p args).trans hp
  exact ⟨ys, graph, (accepts_sound g bc accepted p args).symm.trans graph, tags⟩

end Diagram.Translation
