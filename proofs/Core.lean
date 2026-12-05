import Std

/-!
An intentionally small model of Diagram's protected-resource and rollback core.
This file proves properties of the definitions below. It does not import, extract,
or verify the Python interpreter.
-/

namespace Diagram.Foundation

/- Separate syntax sorts make an ill-typed scalar term unrepresentable.
Evaluation is total on this terminating fragment. -/
inductive IntExpr where
  | lit (value : Int)
  | inc (arg : IntExpr)
  | dec (arg : IntExpr)
  | add (left right : IntExpr)

inductive BoolExpr where
  | lit (value : Bool)
  | not (arg : BoolExpr)

def IntExpr.eval : IntExpr → Int
  | .lit v => v
  | .inc e => e.eval + 1
  | .dec e => e.eval - 1
  | .add a b => a.eval + b.eval

def BoolExpr.eval : BoolExpr → Bool
  | .lit v => v
  | .not e => !e.eval

theorem inc_dec_sound (e : IntExpr) :
    (IntExpr.dec (IntExpr.inc e)).eval = e.eval := by
  simp [IntExpr.eval]

theorem not_not_sound (e : BoolExpr) :
    (BoolExpr.not (BoolExpr.not e)).eval = e.eval := by
  simp [BoolExpr.eval]

theorem add_comm_sound (a b : IntExpr) :
    (IntExpr.add a b).eval = (IntExpr.add b a).eval := by
  simp [IntExpr.eval, Int.add_comm]

/- A call-by-value small-step relation for the integer expression fragment. -/
inductive IntStep : IntExpr → IntExpr → Prop where
  | incArg : IntStep e e' → IntStep (.inc e) (.inc e')
  | incLit : IntStep (.inc (.lit n)) (.lit (n + 1))
  | decArg : IntStep e e' → IntStep (.dec e) (.dec e')
  | decLit : IntStep (.dec (.lit n)) (.lit (n - 1))
  | addLeft : IntStep a a' → IntStep (.add a b) (.add a' b)
  | addRight : IntStep b b' → IntStep (.add (.lit a) b) (.add (.lit a) b')
  | addLit : IntStep (.add (.lit a) (.lit b)) (.lit (a + b))

theorem int_progress (e : IntExpr) :
    (∃ n, e = .lit n) ∨ (∃ e', IntStep e e') := by
  induction e with
  | lit n => exact Or.inl ⟨n, rfl⟩
  | inc e ih =>
      rcases ih with ⟨n, hn⟩ | ⟨e', hs⟩
      · subst e
        exact Or.inr ⟨.lit (n + 1), IntStep.incLit⟩
      · exact Or.inr ⟨.inc e', IntStep.incArg hs⟩
  | dec e ih =>
      rcases ih with ⟨n, hn⟩ | ⟨e', hs⟩
      · subst e
        exact Or.inr ⟨.lit (n - 1), IntStep.decLit⟩
      · exact Or.inr ⟨.dec e', IntStep.decArg hs⟩
  | add a b iha ihb =>
      rcases iha with ⟨n, hn⟩ | ⟨a', hs⟩
      · subst a
        rcases ihb with ⟨m, hm⟩ | ⟨b', hsb⟩
        · subst b
          exact Or.inr ⟨.lit (n + m), IntStep.addLit⟩
        · exact Or.inr ⟨.add (.lit n) b', IntStep.addRight hsb⟩
      · exact Or.inr ⟨.add a' b, IntStep.addLeft hs⟩

theorem int_step_preserves_value {e e' : IntExpr} (h : IntStep e e') :
    e.eval = e'.eval := by
  induction h with
  | incArg _ ih => simp [IntExpr.eval, ih]
  | incLit => rfl
  | decArg _ ih => simp [IntExpr.eval, ih]
  | decLit => rfl
  | addLeft _ ih => simp [IntExpr.eval, ih]
  | addRight _ ih => simp [IntExpr.eval, ih]
  | addLit => rfl

/- The denotation of the pure composition/tensor operations is a function.
These laws concern denotation, not graph structural equality or effects. -/
def compose (f : A → B) (g : B → C) : A → C := fun a => g (f a)
def tensor (f : A → B) (g : C → D) : A × C → B × D :=
  fun (a, c) => (f a, g c)

theorem compose_assoc (f : A → B) (g : B → C) (h : C → D) :
    compose (compose f g) h = compose f (compose g h) := by
  rfl

theorem compose_left_id (f : A → B) : compose id f = f := by
  rfl

theorem compose_right_id (f : A → B) : compose f id = f := by
  rfl

theorem tensor_interchange (f : A → B) (g : C → D)
    (h : B → E) (k : D → F) :
    compose (tensor f g) (tensor h k) =
      tensor (compose f h) (compose g k) := by
  rfl

structure Right where
  generation : Nat
  units : Nat
  deriving DecidableEq, Repr

structure Cell where
  generation : Nat
  value : Int
  deriving DecidableEq, Repr

def readable (c : Cell) (r : Right) : Prop :=
  r.generation = c.generation ∧ 0 < r.units

def writable (capacity : Nat) (c : Cell) (r : Right) : Prop :=
  r.generation = c.generation ∧ r.units = capacity

def split (r : Right) (left : Nat) : Right × Right :=
  ({ r with units := left }, { r with units := r.units - left })

theorem split_conserves (r : Right) (left : Nat) (h : left ≤ r.units) :
    (split r left).1.units + (split r left).2.units = r.units := by
  simp [split]
  omega

theorem split_preserves_generation (r : Right) (left : Nat) :
    (split r left).1.generation = r.generation ∧
    (split r left).2.generation = r.generation := by
  simp [split]

theorem proper_fraction_cannot_write (capacity : Nat) (c : Cell) (r : Right)
    (h : r.units < capacity) : ¬ writable capacity c r := by
  intro hw
  simp only [writable] at hw
  omega

def revoke (c : Cell) : Cell := { c with generation := c.generation + 1 }

theorem revoked_right_is_stale (c : Cell) (r : Right)
    (h : r.generation = c.generation) : ¬ readable (revoke c) r := by
  intro hr
  simp only [readable, revoke] at hr
  omega

theorem revoked_right_cannot_write (capacity : Nat) (c : Cell) (r : Right)
    (h : r.generation = c.generation) : ¬ writable capacity (revoke c) r := by
  intro hw
  simp only [writable, revoke] at hw
  omega

structure World where
  left : Int
  right : Int
  deriving DecidableEq, Repr

def writeLeft (w : World) (v : Int) : World := { w with left := v }
def writeRight (w : World) (v : Int) : World := { w with right := v }

theorem disjoint_writes_commute (w : World) (a b : Int) :
    writeRight (writeLeft w a) b = writeLeft (writeRight w b) a := by
  cases w
  rfl

theorem rollback_left_preserves_right (before : World) (a b : Int) :
    writeLeft (writeRight (writeLeft before a) b) before.left =
    writeRight before b := by
  cases before
  rfl

theorem rollback_both_restores (before : World) (a b : Int) :
    writeRight
      (writeLeft (writeRight (writeLeft before a) b) before.left)
      before.right = before := by
  cases before
  rfl

end Diagram.Foundation
