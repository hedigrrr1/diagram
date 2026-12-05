# Text operations in functional source — 3.10.0-alpha24

Ordinary `.df` programs now bind `upper : Text -> Text`, `reverse : Text -> Text`, `concat : Text -> Text -> Text`, `length : Text -> Int` and `to_text : Int -> Text`. `a ++ b` is typed Text concatenation at the same precedence as integer `+`; it associates to the left. The compiler lowers these direct calls to checked scalar flow operations. The functional interpreter and VM use the same source-level functions; the native flow target uses the frozen Unicode 15.0.0 Text runtime described in [native Text](ALPHA23_NATIVE_TEXT.md).

```ocaml
fun s n -> reverse(upper(s)) ++ to_text(n)
```

This is [examples/text-flow.df](../examples/text-flow.df). Run and build it on macOS with Python 3.12:

```sh
python3.12 catlang.py fun examples/text-flow.df --engine vm --args '["Straße",-17]'
python3.12 catlang.py flow-native-build examples/text-flow.df /tmp/diagram-text
/tmp/diagram-text 'Straße' -17
```

The VM value is `ESSARTS-17`, and the executable prints `{"values":["ESSARTS-17"]}` without starting Python. `concat` remains curried and can be partially applied in the interpreter and VM. Native flow compilation still requires direct scalar calls; general closures, records, resource effects and arbitrary-precision integers need broader native representations. The formatter keeps `++` intact, and the VS Code functional grammar recognizes it as one operator. The executable retains alpha23's Text and call limits.
