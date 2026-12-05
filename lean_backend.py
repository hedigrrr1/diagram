"""Compile or validate a scalar bytecode artifact with the repository's Lean backend."""
import json
from pathlib import Path
import shutil
import subprocess

from bytecode import Bytecode, MAX_BYTES
from core import DiagramError
from proof_io import lean_list as _list, lean_string as _string, replay_and_write
from functional import Morphism

ROOT = Path(__file__).resolve().parent


def _translate(graph, candidate=None):
    Morphism.import_diagram(graph)
    # Python strings can hold isolated UTF-16 surrogate code points. Lean
    # Strings hold Unicode scalar values. Reject lossy input before JSON parsing.
    literals = [n.literal for n in graph.nodes]
    if candidate is not None:
        literals.extend(i[3] for i in candidate.code)
    try:
        for value in literals:
            if isinstance(value, str):
                value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise DiagramError("Lean text literals require Unicode scalar values") from exc
    request = {"action": "compile", "graph": graph.serialize()}
    if candidate is not None:
        request.update(action="check", bytecode=candidate.data())
    payload = json.dumps(request, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    if len(payload) > 4 * MAX_BYTES:
        raise DiagramError("Lean translation request exceeds 64 MiB")
    lake = shutil.which("lake")
    if lake is None:
        raise DiagramError("Lean backend requires Lake and the toolchain in lean-toolchain")
    try:
        result = subprocess.run(
            [lake, "-q", "exe", "diagram-translate"], cwd=ROOT, input=payload,
            capture_output=True, timeout=180, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise DiagramError("Lean translation exceeded 180 seconds") from exc
    if result.returncode:
        message = (result.stderr or result.stdout).decode("utf-8", errors="replace")
        raise DiagramError(f"Lean translation failed: {message.strip()[-2000:]}")
    return result.stdout


def compile_lean(graph):
    return Bytecode.loads(_translate(graph))


def verify_translation(graph, candidate):
    result = json.loads(_translate(graph, candidate))
    if result != {"verified": True}:
        raise DiagramError("unexpected response from the Lean checker")
    return {"verified": True, "theorem": "Diagram.Translation.scalar_translation_total",
            "graph_digest": graph.digest(), "bytecode_digest": candidate.digest()}


def _literal(value):
    if value is None:
        return ".none"
    if type(value) is bool:
        return ".boolean " + ("true" if value else "false")
    if type(value) is int:
        return f".integer ({value})"
    return ".text " + _string(value)


def _port(port):
    return f"⟨{port.wire}, {_string(port.type)}⟩"


def _proof_source(graph, bc):
    nodes = _list(f"⟨{_string(n.op)}, {_list(map(str, n.inputs))}, "
                  f"{_list(map(_port, n.outputs))}, {_literal(n.literal)}⟩"
                  for n in graph.nodes)
    instructions = _list(f"⟨{_string(op)}, {_list(map(str, src))}, "
                         f"{_list(map(_string, types))}, {_literal(literal)}⟩"
                         for op, src, types, literal in bc.code)
    return f"""import ScalarValues

-- Graph digest {graph.digest()}
-- Bytecode digest {bc.digest()}
namespace Diagram.Certificate
open Diagram.Translation

def source : Graph :=
  ⟨{_list(map(_port, graph.inputs))}, {nodes}, {_list(map(_port, graph.outputs))}⟩

def target : Code :=
  ⟨{_list(map(_string, bc.domain))}, {instructions}, {_list(map(str, bc.outputs))}, {_list(map(_string, bc.codomain))}⟩

theorem accepted : checked source target = true := by decide

theorem correct (upper : String → String) (args : List Scalar)
    (h : args.map Scalar.tag = target.domain) :
    ∃ ys, graphRun (scalarCall upper) source args = some ys ∧
      consumeRun (scalarCall upper) target args = some ys ∧ ys.map Scalar.tag = target.codomain :=
  scalar_translation_total source target accepted upper args h

end Diagram.Certificate
"""


def write_proof(graph, candidate, path):
    """Write a replayable theorem only after Lean has checked the closed instance."""
    report = verify_translation(graph, candidate)
    source = _proof_source(graph, candidate)
    replay_and_write(source, path)
    return {**report, "proof": str(path), "kernel_checked": True}
