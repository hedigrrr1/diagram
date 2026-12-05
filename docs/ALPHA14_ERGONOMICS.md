# A smoother REPL in Diagram 3.10.0-alpha14

The functional REPL now reads an expression until its syntax is complete. This makes multiline functions and `match` expressions usable directly at the prompt. Interactive terminals show `diagram> ` for a new expression and `...    > ` while waiting for its next line. Piped input uses the same logic.

```text
diagram> :let twice = fun x ->
...    >   x + x
twice: (Int -> Int)
diagram> match twice(3) with
...    >   | 6 -> 42
...    >   | n -> n
...    > end
Int = 42
```

`:help` lists commands on separate lines and `:env` explains how to add the first binding. Lexical errors and unfinished expressions show a line and caret. Type errors still show the checker message without a precise source location; typed source spans and broader diagnostic recovery remain open work. `:quit` exits and Ctrl-C clears an unfinished expression.

This change affects the interactive frontend only. The parser, checker, graph runtime and flow artifact contracts remain as documented in [functional language](FUNCTIONAL_LANGUAGE.md) and [roadmap status](ROADMAP_STATUS.md).
