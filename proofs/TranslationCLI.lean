import ScalarValues
open Lean Diagram.Translation

namespace Diagram.Translation.IOCodec

instance : FromJson Literal where
  fromJson?
    | .null => .ok .none
    | .str s => .ok (.text s)
    | .bool b => .ok (.boolean b)
    | j@(.num _) => Literal.integer <$> j.getInt?
    | _ => .error "expected a scalar literal"

instance : ToJson Literal where
  toJson
    | .none => .null
    | .text s => .str s
    | .boolean b => .bool b
    | .integer n => Lean.toJson n

deriving instance FromJson for Node, Graph, Inst, Code
deriving instance ToJson for Inst, Code

def translate (request : Json) : Except String Json := do
  let graphJson ← request.getObjVal? "graph"
  let version : Nat ← graphJson.getObjValAs? Nat "version"
  unless version == 1 || version == 2 do throw "unsupported graph version"
  let orders ← (← graphJson.getObjVal? "orders").getArr?
  unless orders.isEmpty do throw "scalar bytecode cannot encode order edges"
  let g : Graph ← fromJson? graphJson
  match ← request.getObjValAs? String "action" with
  | "compile" =>
    let some bc := compile g | throw "graph reads an undefined wire"
    unless checked g bc do throw "invalid scalar types or register consumption"
    return (toJson bc).setObjVal! "format" "diagram.bytecode.v1"
  | "check" =>
    let raw ← request.getObjVal? "bytecode"
    unless (← raw.getObjValAs? String "format") == "diagram.bytecode.v1" do
      throw "unsupported bytecode version"
    let target : Code ← fromJson? raw
    unless checked g target do throw "bytecode fails the proved translation check"
    return Json.mkObj [("verified", true)]
  | _ => throw "expected compile or check"

end Diagram.Translation.IOCodec

def main : IO UInt32 := do
  let raw ← (← IO.getStdin).readToEnd
  match Json.parse raw >>= Diagram.Translation.IOCodec.translate with
  | .error msg => IO.eprintln msg; return 1
  | .ok result => IO.println result.compress; return 0
