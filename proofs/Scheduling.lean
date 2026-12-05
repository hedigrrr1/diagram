import Std
namespace Diagram.Scheduling

/-- Each coordinate belongs to a namespace. A missing pattern key covers
    every name in that namespace, including a singleton pool coordinate. -/
structure Location where
  space : String
  key : Option String
  deriving DecidableEq

def covers (p x : Location) : Bool :=
  decide (p.space = x.space) && (p.key.isNone || decide (p.key = x.key))

def aliases (p q : Location) : Bool :=
  decide (p.space = q.space) && (p.key.isNone || q.key.isNone || decide (p.key = q.key))

private theorem alias_of_common (p q k : Location) (hp : covers p k = true)
    (hq : covers q k = true) : aliases p q = true := by
  obtain ⟨_, pk⟩ := p; obtain ⟨_, qk⟩ := q
  cases pk <;> cases qk <;> simp_all [covers, aliases]

structure Foot where
  reads : List Location
  writes : List Location

def touches (f : Foot) := f.reads ++ f.writes
def hits (ps : List Location) (k : Location) := ps.any (fun p => covers p k)
def apart (ps qs : List Location) :=
  ps.all (fun p => qs.all (fun q => !(aliases p q)))
def independent (a b : Foot) :=
  apart a.writes (touches b) && apart b.writes (touches a)

private theorem misses {ps qs : List Location} (h : apart ps qs = true)
    (k : Location) (hit : hits qs k = true) : hits ps k = false := by
  simp only [apart, List.all_eq_true, Bool.not_eq_true'] at h
  obtain ⟨q, hq, hqk⟩ := List.any_eq_true.mp hit
  cases hp : hits ps k with
  | false => rfl
  | true =>
    obtain ⟨p, hp', hpk⟩ := List.any_eq_true.mp hp
    have := alias_of_common p q k hpk hqk
    simp_all

abbrev Store (V : Type) := Location → V
abbrev Body (V O : Type) := (Location → Option V) → O × Store V

def view (f : Foot) (s : Store V) (k : Location) : Option V :=
  if hits (touches f) k then some (s k) else none

def patch (f : Foot) (values s : Store V) (k : Location) :=
  if hits f.writes k then values k else s k

def step (f : Foot) (body : Body V O) (s : Store V) : Store V :=
  patch f (body (view f s)).2 s

private theorem view_patch (a b : Foot) (s t : Store V) (h : apart a.writes (touches b) = true) :
    view b (patch a t s) = view b s := by
  funext k
  by_cases hb : hits (touches b) k = true
  · simp [view, patch, hb, misses h k hb]
  · simp [view, hb]

theorem observed_unchanged (a b : Foot) (x y : Body V O) (s : Store V)
    (h : independent a b = true) :
    (y (view b (step a x s))).1 = (y (view b s)).1 := by
  rw [step, view_patch _ _ _ _ (Bool.and_eq_true_iff.mp h).1]

theorem diamond (a b : Foot) (x y : Body V O) (s : Store V)
    (h : independent a b = true) :
    step b y (step a x s) = step a x (step b y s) := by
  obtain ⟨hab, hba⟩ := Bool.and_eq_true_iff.mp h
  unfold step
  rw [view_patch _ _ _ _ hab, view_patch _ _ _ _ hba]
  funext k
  by_cases hb : hits b.writes k = true
  · have touched : hits (touches b) k = true := by
      unfold hits touches at *
      simp [List.any_append, hb]
    simp [patch, hb, misses hab k touched]
  · simp [patch, hb]

def run (fp : Nat → Foot) (body : Nat → Body V O) (s : Store V) : List Nat → Store V
  | [] => s
  | i :: rest => run fp body (step (fp i) (body i) s) rest

-- Move the selected occurrence to the front through independent actions.
def pull (fp : Nat → Foot) (n : Nat) : List Nat → Option (List Nat)
  | [] => none
  | a :: rest => if a = n then some rest else if independent (fp a) (fp n) then
      (pull fp n rest).map (a :: ·) else none

def reorder (fp : Nat → Foot) (source : List Nat) : List Nat → Bool
  | [] => source.isEmpty
  | n :: ns => match pull fp n source with
    | none => false
    | some rest => reorder fp rest ns

private theorem pull_sound (fp : Nat → Foot) (body : Nat → Body V O)
    (s : Store V) (n : Nat) (xs ys : List Nat) (h : pull fp n xs = some ys) :
    run fp body s xs = run fp body s (n :: ys) := by
  induction xs generalizing ys s with
  | nil => simp [pull] at h
  | cons a rest ih =>
    by_cases same : a = n
    · subst a; simp [pull] at h; subst ys; rfl
    · by_cases ok : independent (fp a) (fp n) = true
      · cases hr : pull fp n rest with
        | none => simp [pull, same, ok, hr] at h
        | some tail =>
          simp [pull, same, ok, hr] at h
          subst ys
          calc
            _ = run fp body (step (fp a) (body a) s) (n :: tail) := ih _ _ hr
            _ = _ := by simp only [run, diamond _ _ _ _ s ok]
      · simp [pull, same, ok] at h

theorem reorder_sound (fp : Nat → Foot) (body : Nat → Body V O)
    (s : Store V) (original target : List Nat) (h : reorder fp original target = true) :
    run fp body s original = run fp body s target := by
  induction target generalizing original s with
  | nil => cases original <;> simp_all [reorder]
  | cons n ns ih =>
    cases hr : pull fp n original with
    | none => simp [reorder, hr] at h
    | some tail =>
      rw [pull_sound fp body s n original tail hr]
      exact ih _ _ (by simpa [reorder, hr] using h)

private theorem suffix_frame (fp : Nat → Foot) (body : Nat → Body V O)
    (s : Store V) (a : Foot) (xs : List Nat) (ok : ∀ i ∈ xs, independent (fp i) a = true)
    (k : Location) (hk : hits (touches a) k = true) : run fp body s xs k = s k := by
  induction xs generalizing s with
  | nil => rfl
  | cons i rest ih =>
    have first := (Bool.and_eq_true_iff.mp (ok i (by simp))).1
    rw [run, ih _ (by intro j hj; exact ok j (by simp [hj]))]
    simp [step, patch, misses first k hk]

/-- Restoring the saved write coordinates of an action after an independent
    suffix yields exactly the result of executing that suffix on its own. -/
theorem selective_undo (fp : Nat → Foot) (body : Nat → Body V O)
    (before : Store V) (a : Nat) (xs : List Nat)
    (ok : ∀ i ∈ xs, independent (fp i) (fp a) = true) :
    patch (fp a) before (run fp body before (a :: xs)) = run fp body before xs := by
  have moved : run fp body before (a :: xs) = step (fp a) (body a) (run fp body before xs) := by
    induction xs generalizing before with
    | nil => rfl
    | cons i tail ih =>
      have first := ok i (by simp)
      simp only [run]
      rw [← diamond _ _ _ _ before first]
      exact ih _ (by intro j hj; exact ok j (by simp [hj]))
  rw [moved]
  funext k
  by_cases ha : hits (fp a).writes k = true
  · have touched : hits (touches (fp a)) k = true := by
      unfold hits touches at *
      simp [List.any_append, ha]
    simp [patch, ha, suffix_frame fp body before (fp a) xs ok k touched]
  · simp [patch, step, ha]

def PairOK (fp : Nat → Foot) (i j : Nat) : Prop := independent (fp i) (fp j) = true
instance (fp : Nat → Foot) : DecidableRel (PairOK fp) := fun _ _ => inferInstanceAs (Decidable (_ = true))

private theorem pair_symm (h : PairOK fp i j) : PairOK fp j i := by
  simpa only [PairOK, independent, Bool.and_comm] using h

theorem batch_perm (fp : Nat → Foot) (body : Nat → Body V O) (s : Store V)
    (perm : xs.Perm ys) (ok : xs.Pairwise (PairOK fp)) :
    run fp body s xs = run fp body s ys := by
  induction perm generalizing s with
  | nil => rfl
  | cons i _ ih => exact ih _ (List.pairwise_cons.mp ok).2
  | swap i j tail =>
    have hij := (List.pairwise_cons.mp ok).1 i (by simp)
    exact congrArg (fun t => run fp body t tail) (diamond _ _ _ _ s hij)
  | trans left _ ih1 ih2 => exact (ih1 _ ok).trans (ih2 _ (ok.perm left pair_symm))

private theorem run_append (fp : Nat → Foot) (body : Nat → Body V O) (s : Store V)
    (xs ys : List Nat) :
    run fp body s (xs ++ ys) = run fp body (run fp body s xs) ys := by
  induction xs generalizing s with
  | nil => rfl
  | cons _ _ ih => exact ih _

inductive BatchOrders : List (List Nat) → List (List Nat) → Prop where
  | nil : BatchOrders [] []
  | cons : xs.Perm ys → BatchOrders as bs → BatchOrders (xs :: as) (ys :: bs)

def checkPlan (fp : Nat → Foot) (original : List Nat) (bs : List (List Nat)) : Bool :=
  reorder fp original bs.flatten && bs.all (fun xs => decide (xs.Pairwise (PairOK fp)))

theorem schedule_sound (fp : Nat → Foot) (body : Nat → Body V O) (s : Store V)
    (original : List Nat) (batches actual : List (List Nat))
    (ok : checkPlan fp original batches = true) (orders : BatchOrders batches actual) :
    run fp body s original = run fp body s actual.flatten := by
  obtain ⟨ordered, pairs⟩ := Bool.and_eq_true_iff.mp ok
  rw [reorder_sound _ body _ _ _ ordered]
  clear ordered ok original
  induction orders generalizing s with
  | nil => rfl
  | cons perm _ ih =>
    simp only [List.all_cons, Bool.and_eq_true, decide_eq_true_eq] at pairs
    simp only [List.flatten_cons, run_append, batch_perm fp body s perm pairs.1]
    exact ih _ pairs.2

/-- The boolean flag selects an occurrence for removal. A cut is admissible
    when each removed occurrence may cross every later retained occurrence. -/
def kept : List (Nat × Bool) → List Nat
  | [] => []
  | (i, cut) :: xs => if cut then kept xs else i :: kept xs

def cutOK (fp : Nat → Foot) : List (Nat × Bool) → Bool
  | [] => true
  | (i, cut) :: xs => cutOK fp xs &&
      (!cut || (kept xs).all (fun j => independent (fp j) (fp i)))

def reverseSelected (fp : Nat → Foot) (body : Nat → Body V O) (s : Store V) :
    List (Nat × Bool) → Store V
  | [] => s
  | (i, cut) :: xs =>
    let endState := reverseSelected fp body (step (fp i) (body i) s) xs
    if cut then patch (fp i) s endState else endState

/-- Rewind selected patches in reverse event order, using the original
    pre-states. Overlaps between two removed events are permitted. -/
theorem cut_sound (fp : Nat → Foot) (body : Nat → Body V O) (s : Store V)
    (events : List (Nat × Bool)) (h : cutOK fp events = true) :
    reverseSelected fp body s events = run fp body s (kept events) := by
  induction events generalizing s with
  | nil => rfl
  | cons event xs ih =>
    obtain ⟨i, flag⟩ := event
    obtain ⟨tailOk, cross⟩ := Bool.and_eq_true_iff.mp h
    cases flag with
    | false => simpa [reverseSelected, kept, run] using ih (step (fp i) (body i) s) tailOk
    | true =>
      simp only [reverseSelected, kept, ite_true]
      rw [ih _ tailOk]
      exact selective_undo fp body s i (kept xs) (List.all_eq_true.mp (by simpa using cross))

end Diagram.Scheduling
