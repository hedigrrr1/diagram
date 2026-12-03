# Structured tasks

The `.json` task format represents finite first-order task programs. Use `python3 catlang.py tasks FILE --args JSON` to execute them. The task interpreter shares the value types, primitive signatures and resource model of the diagram interpreter. It does not implement a new unrestricted functional syntax.

## Program format

A program has a root task, a list of task declarations and optional channels. Every declaration has `name`, `inputs` (ordered `[register, type]` pairs), `outputs` (ordered types) and `body`. Each nonroot task has exactly one syntactic spawn site. A register must be consumed before a task can finish; explicit `copy` and `drop` are allowed for unrestricted values. Registers cannot be rebound.

A minimal example:

```json
{
  "root": "main",
  "channels": [
    {"name":"input", "sender":"main", "receiver":"worker", "payload":["Int"], "capacity":1}
  ],
  "tasks": [
    {"name":"main", "inputs":[["x","Int"]], "outputs":["Text","Int"], "body":[
      {"kind":"spawn", "child":"worker", "args":[], "future":"f"},
      {"kind":"send", "channel":"input", "args":["x"]},
      {"kind":"await", "future":"f", "bind":["status","value"]},
      {"kind":"finish", "args":["status","value"]}
    ]},
    {"name":"worker", "inputs":[], "outputs":["Int"], "body":[
      {"kind":"receive", "channel":"input", "bind":["x"]},
      {"kind":"op", "op":"inc", "args":["x"], "bind":["y"]},
      {"kind":"finish", "args":["y"]}
    ]}
  ]
}
```

| Instruction kind | Fields | Semantics |
| --- | --- | --- |
| `op` | `op`, `args`, `bind`, optional `literal` for `const` | Execute a typed diagram primitive |
| `spawn` | `child`, `args`, `future` | Move input values into a fresh child and bind its future |
| `send` | `channel`, `args` | Move a typed message into the FIFO; blocks when full |
| `receive` | `channel`, `bind` | Move the first message into registers; blocks when empty |
| `await` | `future`, `bind` | Consume future and move child status and result to parent |
| `cancel` | `future` | Request cancellation, retaining the future |
| `checkpoint` | `args` | Return specified output values if cancellation requested; otherwise continue |
| `finish` | `args`, optional `failed` | Complete with all live registers as typed outputs; `failed: true` returns explicit failure status |

Future bindings are not ordinary values. Await binds `Text` status followed by the child's complete typed output boundary. Channels are bounded and have fixed endpoints. There is no automatic cleanup or dropping of queued linear messages.

## Examples and inspection

```sh
python3 catlang.py tasks examples/tasks.json --args '["x",17]' \
  --world '{"cells":{},"capacity":0,"vault_capacity":1}' --trace

python3 catlang.py tasks examples/tasks.json --args '["x",17]' \
  --world '{"cells":{},"capacity":0,"vault_capacity":1}' --explore 1000

python3 catlang.py tasks examples/cancellation.json --args '[{"permit":"p"}]' --explore 1000
```

The first program sends protected rights to a worker, which reads the resource and returns the rights through its future. The parent releases the resource. The second example exposes the cancellation race: the child may finish normally before observing the request or return `cancelled` at a checkpoint. Both outcomes preserve the permit.

Schedules can be `forward`, `reverse`, or seeded `random`. A finite `--max-steps N` exposes an intermediate snapshot. To reverse a recorded event, use `--undo ID --cascade`; `--rerun` resumes after undo. Use `--trace` to list event IDs and dependencies. When exploring schedules, `exhaustive: false` means the prefix budget was exhausted; the report cannot certify outcomes not yet explored. Deadlock and stranded queues are returned as explicit machine statuses.

## Python API

```python
from effects import Fragment
from tasks import Program, Machine, task_from_diagram
from syntax import compile_source

with open('examples/demo.cat') as source:
    diagram = compile_source(source.read())['independent']

task = task_from_diagram(diagram, 'main')
machine = Machine(Program('main', (task,)), (4, 'hello'), Fragment.world())
assert machine.run() == 'complete'
assert machine.result() == ('ok', (6, 'HELLO'))
```

`Machine.ready()` lists enabled task names, `step(name)` performs one atomic transition, `history` exposes immutable event records, `snapshot()` returns detached state containers, and `undo(id, cascade=True)` reconstructs the retained subhistory. `Machine.independence(a,b)` is a concrete sufficient test for commuting enabled transitions; `check_diamond(a,b)` checks the two schedules. `explore(program, inputs, world, limit)` enumerates bounded prefixes and includes witnesses. These operations act on a simulated store, not host resources.
