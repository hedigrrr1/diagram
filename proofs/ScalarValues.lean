import ScalarTyping
namespace Diagram.Translation

inductive Scalar where
  | integer (n : Int)
  | boolean (b : Bool)
  | text (s : String)
  deriving DecidableEq, Repr

def Scalar.tag : Scalar → String
  | .integer _ => "Int"
  | .boolean _ => "Bool"
  | .text _ => "Text"

-- Unicode uppercasing is a host operation. The theorem holds for every
-- choice of the same total uppercase function on both sides.
def scalarCall (upper : String → String) : Primitive Scalar
  | "const", .integer n, [] => some [.integer n]
  | "const", .boolean b, [] => some [.boolean b]
  | "const", .text s, [] => some [.text s]
  | "id", .none, [x] => some [x]
  | "copy", .none, [x] => some [x, x]
  | "drop", .none, [_] => some []
  | "inc", .none, [.integer n] => some [.integer (n + 1)]
  | "dec", .none, [.integer n] => some [.integer (n - 1)]
  | "double", .none, [.integer n] => some [.integer (2 * n)]
  | "add", .none, [.integer n, .integer m] => some [.integer (n + m)]
  | "mul", .none, [.integer n, .integer m] => some [.integer (n * m)]
  | "eq", .none, [.integer n, .integer m] => some [.boolean (n == m)]
  | "not", .none, [.boolean b] => some [.boolean (!b)]
  | "upper", .none, [.text s] => some [.text (upper s)]
  | "reverse", .none, [.text s] => some [.text (String.ofList s.toList.reverse)]
  | "concat", .none, [.text s, .text t] => some [.text (s ++ t)]
  | "length", .none, [.text s] => some [.integer (Int.ofNat s.length)]
  | "to_text", .none, [.integer n] => some [.text (toString n)]
  | _, _, _ => none

theorem scalar_implements (upper : String → String) : Implements Scalar.tag (scalarCall upper) := by
  intro op lit args ts hs
  generalize ht : args.map Scalar.tag = tags at hs
  unfold scalarSignature at hs
  split at hs <;> simp_all only [Option.some.injEq, reduceCtorEq]
  all_goals subst ts
  all_goals cases args with
    | nil => simp_all [scalarCall, Scalar.tag]
    | cons a rest =>
      cases rest with
      | nil => cases a <;> simp_all [scalarCall, Scalar.tag]
      | cons b rest =>
        cases rest with
        | nil => cases a <;> cases b <;> simp_all [scalarCall, Scalar.tag]
        | cons _ _ => simp_all

theorem scalar_translation_total (g : Graph) (bc : Code) (h : checked g bc = true)
    (upper : String → String) (args : List Scalar) (ha : args.map Scalar.tag = bc.domain) :
    ∃ ys, graphRun (scalarCall upper) g args = some ys ∧
      consumeRun (scalarCall upper) bc args = some ys ∧ ys.map Scalar.tag = bc.codomain :=
  checked_total g bc h Scalar.tag (scalarCall upper) (scalar_implements upper) args ha

end Diagram.Translation
