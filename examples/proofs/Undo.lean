import Scheduling

-- Graph digest ee7475aa44adab2d7b91ba72845e262dcb224ad7ac2565ad56602f8a085e3b22
namespace Diagram.UndoCertificate
open Diagram.Scheduling

def footprints : Nat → Foot
  | 0 => ⟨[], [⟨"done", some "0"⟩, ⟨"wire", some "2"⟩]⟩
  | 1 => ⟨[⟨"done", some "0"⟩], [⟨"done", some "1"⟩, ⟨"wire", some "2"⟩, ⟨"wire", some "3"⟩]⟩
  | 2 => ⟨[⟨"done", some "1"⟩, ⟨"world/cell", some "left"⟩], [⟨"done", some "2"⟩, ⟨"wire", some "0"⟩, ⟨"wire", some "3"⟩, ⟨"wire", some "4"⟩, ⟨"world/cell", some "left"⟩]⟩
  | 3 => ⟨[], [⟨"done", some "3"⟩, ⟨"wire", some "5"⟩]⟩
  | 4 => ⟨[⟨"done", some "3"⟩], [⟨"done", some "4"⟩, ⟨"wire", some "5"⟩, ⟨"wire", some "6"⟩]⟩
  | 5 => ⟨[⟨"done", some "4"⟩, ⟨"world/cell", some "right"⟩], [⟨"done", some "5"⟩, ⟨"wire", some "1"⟩, ⟨"wire", some "6"⟩, ⟨"wire", some "7"⟩, ⟨"world/cell", some "right"⟩]⟩
  | _ => ⟨[], []⟩

def events : List (Nat × Bool) := [(0, true), (1, true), (2, true), (3, false), (4, false), (5, false)]

theorem accepted : cutOK footprints events = true := by decide

theorem correct (body : Nat → Body V O) (before : Store V) :
    reverseSelected footprints body before events = run footprints body before (kept events) :=
  cut_sound footprints body before events accepted

end Diagram.UndoCertificate
