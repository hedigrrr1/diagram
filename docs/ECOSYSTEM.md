# Modules and tools

## Modules

Import declarations appear before the rest of a source file. Import paths are
relative to the importing file, or start with `@std/` (bundled library) or
`@pkg/<name>/` (a local dependency). Import aliases must be distinct.

```ocaml
import "@std/math.cat" as math;
import "@std/text.cat" as text;

diagram process = math.square ** text.twice;
```

```sh
python3 catlang.py run examples/modules/pipeline.cat process --args '[3,"ab"]'
```

Each `.cat` file exports the definitions it declares. Imports themselves are
not re-exported; a module can explicitly alias an imported definition with a
`diagram` declaration. Qualified references work in diagram expressions and
function bodies. The imported graph is inlined, so ownership and effect
checking still take place on the combined graph. Cyclic imports are rejected.

A `.df` file exports its final expression as a single value. A record can group named functions and data under the import alias. Its top-level
`let` bindings are private. Constructors declared with `pub type` are available as `alias::Constructor`. A pure graph enters the functional
frontend as a `Hom`; a resource-bearing or effectful graph enters as a `Plan`.

```ocaml
import "@std/id.df" as id;
import "@std/twice.df" as twice;
import "@std/math.cat" as math;

let pipeline = compose(math.square,math.square) in
(id(true), twice(fun x -> x+1, run(pipeline,2)))
```

The result is `(true,18)`. Polymorphic imports are independently instantiated
at each use. A module can export nominal types declared with `pub type`. A private nominal type may be hidden inside a closure with a public signature. Imported functional modules are checked
without evaluation. When execution is requested, all imports are evaluated
eagerly, once per evaluation, using the same fuel counter as the entry point.
An unused import can therefore diverge. Cycles between modules are not allowed.

`fun`, `fun-check`, `plan-export` and `lower` resolve source imports. The graph
compiler specializes imported functional expressions and pure diagrams within
its straight-line fragment. The `--import FILE NAME` option still imports a
named pure diagram. See the [functional language guide](FUNCTIONAL_LANGUAGE.md)
for the graph boundary and supported expressions.

| Bundled module | Exports |
| --- | --- |
| `math.cat` | Square, cube, negate and sum of squares |
| `text.cat` | Text duplication and length paired with the original text |
| `id.df`, `compose.df`, `twice.df`, `flip.df` | Polymorphic combinators |
| `list.df` | `fold`, `rev`, `map`, `filter`, `length`, `append` |
| `vector2.df` | `add`, `scale`, `dot` on two-dimensional integer vectors |

## Local dependencies

Create a project and a manifest:

```sh
python3 catlang.py project-init ./my_project my_project
```

A manifest named `diagram.json` defines the root and local dependency paths.
For example, if `vendor/util/id.df` already exists, use:

```json
{
  "name": "my_project",
  "dependencies": {"util": "vendor/util"}
}
```

A source file in the project can then import it:

```ocaml
import "@pkg/util/id.df" as id;
id(42)
```

Create and verify a deterministic content lock:

```sh
python3 catlang.py project-lock ./my_project
python3 catlang.py project-verify ./my_project
```

The lock records the relative dependency path and SHA-256 of each `.cat`,
`.df` and dependency `diagram.json` file. Verification detects changed,
missing or additional files, and changed dependency mappings. It rejects
symlinks in dependency trees. A fresh lock is generated intentionally with
`project-lock`; verification does not change the lock. Projects can also
operate without a manifest, in which case the initial file's directory is the
root. Relative imports are restricted to their project or dependency root;
stdlib imports are confined to the bundled stdlib directory.

This is local vendoring and integrity checking, not a registry or a version
solver. Normal compilation does not automatically check the lock; use
`project-verify` before a build. The lock does not cover application sources,
Python, native toolchains or the bundled standard library. There are no
install scripts, network fetches, signatures or authenticity guarantees.
Path restrictions are not a security sandbox for hostile host processes.

## REPL

```sh
python3 catlang.py repl
```

```text
diagram> :let id = fun x -> x
id: ('a -> 'a)
diagram> (id(42),id(true))
(Int, Bool) = [42, true]
diagram> :load examples/demo.cat as demo
diagram> run(demo.bump,8)
Int = 9
```

`:type EXPR` infers a type without evaluation. `:env` lists session bindings;
`:reset` clears them. `:load FILE as ALIAS` imports a graph or functional
module. A binding is only committed after successful checking and evaluation.
Functions, matches and bindings may span several lines; an interactive continuation
prompt appears until the expression is syntactically complete. See the
[REPL guide](ALPHA14_ERGONOMICS.md).

## Formatting

Use `python3.12 catlang.py format FILE` to preview consistent source spacing.
Add `--check` for an exit status suitable for scripts, or `--write` to update
the file after the formatter confirms the parsed syntax is unchanged. The
stdio language server also supports document formatting. See the
[formatting guide](ALPHA15_FORMATTING.md) for the supported scope.

Functional parser and type errors now include source locations in the REPL,
`fun-check` CLI and language server. See the [diagnostics guide](ALPHA16_DIAGNOSTICS.md).
Bindings are immutable within a session; use a new name or reset. The REPL
currently reads one expression per line and does not persist sessions to disk.

## Interactive debugger

```sh
python3 catlang.py debugger examples/demo.cat independent --args '[4,"hello"]'
```

Commands:

| Command | Operation |
| --- | --- |
| `state` | Print the current live values, history, ready nodes and simulated world. |
| `step` or `step NODE` | Execute one enabled node. |
| `run` | Execute the remaining diagram. |
| `undo NODE` | Remove a node and its causal descendants. |
| `mark NAME` | Save a named checkpoint. |
| `goto NAME` or `goto ID` | Reconstruct a checkpoint by replay. |
| `tree` | List the checkpoint tree. |
| `quit` | Exit. |

For `independent`, execute `step 0`, `mark before`, `run`, `undo 0`,
`goto before`, `step 2`, then `tree`. Undo retains the executed uppercase
branch. The debugger uses the existing logical timeline and does not reverse
external I/O. It supports the graph machine, not the structured task machine.

## Editor integration

`python3 catlang.py lsp` serves JSON-RPC over standard input/output. It supports
full-document synchronization, diagnostic notifications, symbol completion
and hover for builtins, imported definitions and graph signatures. Unsaved
open modules are checked using editor buffers rather than disk copies.
Diagnostics do not execute functional programs. Locations for some inference
errors are approximate; scope-aware local-variable completion, go-to-definition,
rename and formatting are not implemented.

Neovim 0.11+ can use the included configuration in
`editors/neovim/diagram.lua`. Set the environment variables before starting it:

```sh
export DIAGRAM_HOME="$HOME/Downloads/diagram"
export DIAGRAM_PYTHON=python3.12
```

Source the Lua file from your Neovim configuration, for example:

```lua
dofile(vim.env.DIAGRAM_HOME .. '/editors/neovim/diagram.lua')
```

The `editors/vscode/` directory contains an unpacked syntax-highlighting
extension for `.cat` and `.df`. To install it locally on macOS or Linux:

```sh
mkdir -p ~/.vscode/extensions
cp -R editors/vscode ~/.vscode/extensions/mrb-eel.diagram-language-3.10.0-alpha37
```

Reload VS Code. This extension provides syntax highlighting and brackets, not
a VS Code language-server client. The server protocol is tested in Python and
through a real subprocess; the Neovim and VS Code integrations have not been
run in an editor in the release environment.
