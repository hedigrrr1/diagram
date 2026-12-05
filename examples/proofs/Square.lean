import ScalarValues

-- Graph digest 86adc6f07aee301ca1854e37fe4e9da724650a458f4ec81bbdd5cb039e2bd754
-- Bytecode digest 4d99c80945b4aed7d8e9a69c6ae45619955e9129b2391e67802776beb3e80c5a
namespace Diagram.Certificate
open Diagram.Translation

def source : Graph :=
  ⟨[⟨0, "Int"⟩], [⟨"copy", [0], [⟨1, "Int"⟩, ⟨2, "Int"⟩], .none⟩, ⟨"mul", [1, 2], [⟨3, "Int"⟩], .none⟩], [⟨3, "Int"⟩]⟩

def target : Code :=
  ⟨["Int"], [⟨"copy", [0], ["Int", "Int"], .none⟩, ⟨"mul", [1, 2], ["Int"], .none⟩], [3], ["Int"]⟩

theorem accepted : checked source target = true := by decide

theorem correct (upper : String → String) (args : List Scalar)
    (h : args.map Scalar.tag = target.domain) :
    ∃ ys, graphRun (scalarCall upper) source args = some ys ∧
      consumeRun (scalarCall upper) target args = some ys ∧ ys.map Scalar.tag = target.codomain :=
  scalar_translation_total source target accepted upper args h

end Diagram.Certificate
