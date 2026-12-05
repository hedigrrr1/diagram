import Scheduling

-- Graph digest ee7475aa44adab2d7b91ba72845e262dcb224ad7ac2565ad56602f8a085e3b22
namespace Diagram.ScheduleCertificate
open Diagram.Scheduling

def footprints : Nat → Foot
  | 0 => ⟨[], [⟨"done", some "0"⟩, ⟨"wire", some "2"⟩]⟩
  | 1 => ⟨[⟨"done", some "0"⟩], [⟨"done", some "1"⟩, ⟨"wire", some "2"⟩, ⟨"wire", some "3"⟩]⟩
  | 2 => ⟨[⟨"done", some "1"⟩, ⟨"world/cell", some "left"⟩], [⟨"done", some "2"⟩, ⟨"wire", some "0"⟩, ⟨"wire", some "3"⟩, ⟨"wire", some "4"⟩, ⟨"world/cell", some "left"⟩]⟩
  | 3 => ⟨[], [⟨"done", some "3"⟩, ⟨"wire", some "5"⟩]⟩
  | 4 => ⟨[⟨"done", some "3"⟩], [⟨"done", some "4"⟩, ⟨"wire", some "5"⟩, ⟨"wire", some "6"⟩]⟩
  | 5 => ⟨[⟨"done", some "4"⟩, ⟨"world/cell", some "right"⟩], [⟨"done", some "5"⟩, ⟨"wire", some "1"⟩, ⟨"wire", some "6"⟩, ⟨"wire", some "7"⟩, ⟨"world/cell", some "right"⟩]⟩
  | _ => ⟨[], []⟩

def original : List Nat := [0, 1, 2, 3, 4, 5]
def batches : List (List Nat) := [[0, 3], [1, 4], [2, 5]]

theorem accepted : checkPlan footprints original batches = true := by decide

theorem correct (body : Nat → Body V O) (s : Store V)
    (actual : List (List Nat)) (orders : BatchOrders batches actual) :
    run footprints body s original = run footprints body s actual.flatten :=
  schedule_sound footprints body s original batches actual accepted orders

end Diagram.ScheduleCertificate
