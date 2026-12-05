"""Lower a pure scalar Diagram to a single flow block, preserving boundary order.

The result describes return values. Stored node order gives one legal schedule
for the validated graph. A graph debugger still uses the original Diagram
for node identities, causal dependencies and rollback.
"""
from bytecode import OPS, SCALARS
from core import Diagram, DiagramError
from flow_ir import Program


def inline_graph(diagram, args, emit):
    """Emit a validated graph's operations and return its output registers.

    args supplies one register per input port. emit(op, *operands) appends
    an instruction to the caller's current block and returns its register.
    The enclosing Program checks the input register types at validation.
    """
    diagram.validate()
    if any(t not in SCALARS for t in (*diagram.domain, *diagram.codomain)):
        raise DiagramError("flow graph boundaries require Int, Bool or Text")
    if len(args) != len(diagram.inputs):
        raise DiagramError("flow graph argument count does not match its input ports")
    for node in diagram.nodes:
        if node.op not in ("id", "copy", "drop", "const") and node.op not in OPS:
            raise DiagramError(f"flow graph requires pure scalar operations, found {node.op}")

    # First validate linear wire use in the graph, then allow the resulting
    # block to refer to an immutable scalar register any number of times.
    registers = {port.wire: reg for port, reg in zip(diagram.inputs, args)}
    for node in diagram.nodes:
        operands = [registers[wire] for wire in node.inputs]
        if node.op == "drop":
            continue
        if node.op in ("id", "copy"):
            for output in node.outputs:
                registers[output.wire] = operands[0]
            continue
        reg = emit("const", node.literal) if node.op == "const" else emit(node.op, *operands)
        registers[node.outputs[0].wire] = reg
    return tuple(registers[port.wire] for port in diagram.outputs)


def compile_graph(diagram: Diagram) -> Program:
    instructions = []

    def emit(op, *operands):
        reg = len(diagram.inputs) + len(instructions)
        instructions.append([op, *operands])
        return reg

    outputs = inline_graph(diagram, range(len(diagram.inputs)), emit)
    return Program.from_data({
        "format": "diagram-flow-v1",
        "results": list(diagram.codomain),
        "blocks": [{
            "params": list(diagram.domain),
            "ops": instructions,
            "end": ["return", list(outputs)],
        }],
    })
