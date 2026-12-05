"""Use typed pattern matrices to find uncovered inputs and shadowed match arms."""
from dataclasses import dataclass
import json

from functional import BOOL, INT, TEXT, UNIT, RecordType, Ty, Var, map_children


@dataclass(frozen=True)
class Case:
    head: str
    parts: tuple = ()


# None represents an unconstrained pattern. A row contains one pattern per
# column. Specializing a column on a constructor replaces it with its fields.
class MatchAnalysis:
    def __init__(self, ctors):
        self.families = {}
        for name, (scheme, arity) in ctors.items():
            result = scheme.type
            fields = []
            for _ in range(arity):
                arg, result = result.args
                fields.append(arg)
            local = name.split('::')[-1]
            family = self.families.setdefault(result.name, {})
            family.setdefault(local, (name, result.args, tuple(fields)))

    def signature(self, t):
        """Map every possible head to its field types for finite head sets."""
        if isinstance(t, RecordType):
            return {'record': tuple(ft for _, ft in t.fields)}
        if t == BOOL:
            return {'false': (), 'true': ()}
        if t == UNIT:
            return {'unit': ()}
        if not isinstance(t, Ty):
            return {}
        if t.name == 'Pair':
            return {'pair': t.args}
        if t.name == '#list':
            return {'nil': (), 'cons': (t.args[0], t)}
        def substitute(typ, args):
            if isinstance(typ, Var):
                return args[typ.id]
            return map_children(typ, lambda child: substitute(child, args))
        heads = {}
        for local, (_, params, fields) in self.families.get(t.name, {}).items():
            args = {param.id: arg for param, arg in zip(params, t.args)}
            heads[local] = tuple(substitute(field, args) for field in fields)
        return heads

    def normalize(self, p, t):
        tag = p[0]
        if tag in ('wild', 'bind'):
            return None
        if tag == 'lit':
            return Case('unit' if p[1] is None else json.dumps(p[1], ensure_ascii=False))
        if tag == 'list':
            tail = self.normalize(p[2], t) if p[2] is not None else Case('nil')
            for item in reversed(p[1]):
                tail = Case('cons', (self.normalize(item, t.args[0]), tail))
            return tail
        if tag == 'record':
            fields = dict(p[1])
            return Case('record', tuple(self.normalize(fields[k], ft) if k in fields else None
                                        for k, ft in t.fields))
        if tag == 'pair':
            return Case('pair', tuple(self.normalize(q, ft) for q, ft in zip(p[1:], t.args)))
        head = p[1].split('::')[-1]
        fields = self.signature(t)[head]
        return Case(head, tuple(self.normalize(q, ft) for q, ft in zip(p[2], fields)))

    def useful(self, rows, candidate, types):
        """Return a symbolic witness for candidate minus rows, or None."""
        self.remaining -= 1
        if self.remaining < 0:
            raise AnalysisLimit
        if not rows:
            return candidate
        if not candidate or any(all(p is None for p in row) for row in rows):
            return None
        t, rest = types[0], types[1:]
        first, tail = candidate[0], candidate[1:]
        sig = self.signature(t)
        seen = {row[0].head for row in rows if row[0] is not None}

        def specialize(head, fields, args):
            expanded = []
            for p, *others in rows:
                if p is None:
                    expanded.append((None,) * len(fields) + tuple(others))
                elif p.head == head:
                    expanded.append(p.parts + tuple(others))
            witness = self.useful(expanded, args + tail, fields + rest)
            if witness is not None:
                return (Case(head, witness[:len(fields)]),) + witness[len(fields):]
            return None

        if first is not None:
            return specialize(first.head, sig.get(first.head, ()), first.parts)
        if sig and seen == sig.keys():
            for head, fields in sig.items():
                witness = specialize(head, fields, (None,) * len(fields))
                if witness is not None:
                    return witness
            return None
        default = [row[1:] for row in rows if row[0] is None]
        witness = self.useful(default, tail, rest)
        if witness is None:
            return None
        missing = next((h for h in sig if h not in seen), None)
        if missing is not None:
            example = Case(missing, (None,) * len(sig[missing]))
        elif t == INT:
            example = Case(next(str(n) for n in range(len(seen)+1) if str(n) not in seen))
        elif t == TEXT:
            for n in range(len(seen)+1):
                literal = json.dumps('' if n == 0 else str(n))
                if literal not in seen:
                    break
            example = Case(literal)
        else:
            example = None
        return (example,) + witness

    def describe(self, p, t):
        if p is None:
            return '_'
        head = p.head
        fields = self.signature(t).get(head, ())
        args = [self.describe(q, ft) for q, ft in zip(p.parts, fields)]
        if head == 'record':
            names = [key + '=' + arg for (key, _), arg in zip(t.fields, args)]
            if t.tail is not None:
                names.append('..')
            return '{' + ', '.join(names) + '}'
        if head == 'pair': return '(' + ', '.join(args) + ')'
        if head == 'cons': return '[' + args[0] + ', ..' + args[1] + ']'
        if head == 'nil': return '[]'
        if head == 'unit': return '()'
        if isinstance(t, Ty) and head in self.families.get(t.name, {}):
            name = self.families[t.name][head][0]
            return name + ('(' + ', '.join(args) + ')' if args else '')
        return head


class AnalysisLimit(Exception):
    pass


def diagnostics(inference, ctors, parser):
    analysis = MatchAnalysis(ctors)
    issues = []
    for expr, scrutinee in inference.matches:
        offset, offsets = parser.match_sites[id(expr)]
        typ = inference.apply(scrutinee)
        rows = []
        analysis.remaining = 8192
        try:
            for i, (pattern, _) in enumerate(expr[2]):
                row = (analysis.normalize(pattern, typ),)
                if analysis.useful(rows, row, (typ,)) is None:
                    issues.append((offsets[i], 'unreachable-case', f'case {i+1} is covered by earlier cases'))
                rows.append(row)
            missing = analysis.useful(rows, (None,), (typ,))
            if missing is not None:
                example = analysis.describe(missing[0], typ)
                issues.append((offset, 'missing-case', f'match is missing a case for {example}'))
        except (AnalysisLimit, RecursionError):
            issues.append((offset, 'analysis-limit', 'match coverage exceeded the analysis limit'))
    return sorted(issues)
