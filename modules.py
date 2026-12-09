"""File modules and deterministic local dependency resolution.

Imports are source-level bindings, not host Python imports. A loader represents
one compilation session; a fresh loader sees edits to the source tree.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
from hashlib import sha256
import json
import re
from core import DiagramError, TYPES
from syntax import compile_source
from functional import (Parser, Infer, Scheme, Var, Ty, free, setup, Evaluator, deep,
                        Morphism, Plan, KW, pretty, map_children, children, RecordType,
                        NominalName, Constructor, PublicType, arrow, Builtin, INT,
                        INT64_MIN, INT64_MAX, WORD64_MODULUS)

FIXED_WIDTH = {'Int64': (INT64_MIN, INT64_MAX), 'Word64': (0, WORD64_MODULUS - 1)}

STDLIB = Path(__file__).resolve().parent / 'stdlib'
MANIFEST = 'diagram.json'
LOCK = 'diagram.lock.json'
NAME = re.compile(r'[A-Za-z_][A-Za-z_0-9]*\Z')
SKIP = re.compile(r'(?:\s+|//[^\n]*|#[^\n]*)*')
IMPORT = re.compile(r'import\s+("(?:[^"\\\n]|\\.)*")\s+as\s+([A-Za-z_][A-Za-z_0-9]*)\s*;')
MAX_SOURCE = 2_000_000


def split_imports(source):
    """Read a prefix of import declarations, retaining original line offsets."""
    pos = 0; imports = []; aliases = set()
    while True:
        start = SKIP.match(source, pos).end()
        if not re.match(r'import\b', source[start:]): break
        m = IMPORT.match(source, start)
        if not m: raise DiagramError(f'{source.count(chr(10),0,start)+1}:1: expected import "path" as name;')
        path, alias = json.loads(m[1]), m[2]
        if alias in aliases or alias in KW or alias in {'import','as','def','diagram','return'}:
            raise DiagramError(f'duplicate or reserved import alias {alias}')
        if not path or '\x00' in path or '\\' in path: raise DiagramError('invalid module path')
        aliases.add(alias); imports.append((path, alias)); pos = m.end()
    prefix = ''.join('\n' if c=='\n' else ' ' for c in source[:pos])
    return tuple(imports), prefix + source[pos:]


def inside(path, root):
    path = Path(path).resolve(); root = Path(root).resolve()
    if not path.is_relative_to(root): raise DiagramError(f'path escapes module root: {path}')
    return path


def project_root(source):
    p = Path(source).resolve().parent
    return next((r for r in (p,*p.parents) if (r/MANIFEST).is_file()), p)


def read_manifest(root):
    root = Path(root).resolve(); f = root/MANIFEST
    if not f.exists(): return {'name':root.name,'dependencies':{}}
    d = json.loads(f.read_text(encoding='utf-8'))
    if (not isinstance(d,dict) or set(d)-{'name','dependencies'} or
            not isinstance(d.get('name'),str) or not NAME.fullmatch(d['name']) or
            not isinstance(d.get('dependencies',{}),dict)):
        raise DiagramError('invalid project manifest: expected name and local dependencies')
    for name,p in d.get('dependencies',{}).items():
        if not NAME.fullmatch(name) or not isinstance(p,str) or not p or Path(p).is_absolute():
            raise DiagramError('invalid local dependency')
        base=inside(root/p,root)
        if base==root or not base.is_dir(): raise DiagramError(f'dependency {name} must be a project subdirectory')
        if (root/p).is_symlink(): raise DiagramError(f'dependency {name} cannot be a symlink')
    return {'name':d['name'],'dependencies':d.get('dependencies',{})}


def lock_data(root):
    root=Path(root).resolve(); manifest=read_manifest(root); deps={}
    for name,relative in sorted(manifest['dependencies'].items()):
        base=inside(root/relative,root); files={}
        for path in sorted(base.rglob('*')):
            if path.is_symlink(): raise DiagramError(f'symlink in dependency {name}: {path.relative_to(base)}')
            if path.is_file() and (path.suffix in ('.cat','.df') or path.name==MANIFEST):
                files[path.relative_to(base).as_posix()]=sha256(path.read_bytes()).hexdigest()
        deps[name]={'path':Path(relative).as_posix(),'files':files}
    return {'format':1,'project':manifest['name'],'dependencies':deps}


def write_lock(root):
    root=Path(root).resolve()
    if not (root/MANIFEST).is_file(): raise DiagramError('no diagram.json in project root')
    data=lock_data(root)
    (root/LOCK).write_text(json.dumps(data,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    return data


def verify_lock(root):
    root=Path(root).resolve()
    if not (root/MANIFEST).is_file(): raise DiagramError('no diagram.json in project root')
    if not (root/LOCK).is_file(): raise DiagramError('missing diagram.lock.json; run project-lock')
    if json.loads((root/LOCK).read_text(encoding='utf-8')) != lock_data(root):
        raise DiagramError('local dependencies changed; inspect and regenerate the lock')
    return True


def init_project(root,name):
    root=Path(root).resolve()
    if not NAME.fullmatch(name): raise DiagramError('project name must be an identifier')
    root.mkdir(parents=True,exist_ok=True)
    with (root/MANIFEST).open('x',encoding='utf-8') as f:
        json.dump({'name':name,'dependencies':{}},f,indent=2); f.write('\n')
    return root/MANIFEST


def fresh_type(inf,t):
    """Rename all free variables of an independently inferred closed scheme.

    Class constraints stamped on the exported variables carry over.
    """
    m={v:inf.fresh() for v in sorted(free(t))}
    def go(x):
        if isinstance(x,Var):
            if x.classes:
                inf.classes[m[x.id].id] = inf.classes.get(m[x.id].id, frozenset()) | x.classes
            return m[x.id]
        return map_children(x, go)
    return go(t)


def public_type(t):
    if isinstance(t,Var): return True
    if isinstance(t, RecordType): return all(map(public_type, children(t)))
    visible = isinstance(t.name, NominalName) or t.name in (TYPES | {'Unit','Int64','Word64','Pair','Hom','Plan','->','#list'})
    return visible and all(map(public_type, t.args))


@dataclass
class Unit:
    type: object
    expr: tuple
    values: dict
    dependencies: dict
    exports: dict = field(default_factory=dict)
    catalog: dict = field(default_factory=dict)
    revision: str | None = None
    pattern_issues: tuple = ()
    plan_info: object = None
    effect_info: object = None
    ir: object = None
    adts: dict = field(default_factory=dict)
    ctor_lookup: dict = field(default_factory=dict)

    def evaluate(self,evaluator,cache):
        key=id(self)
        if key not in cache:
            vals={**self.values,**{n:u.evaluate(evaluator,cache) for n,u in self.dependencies.items()}}
            program = self.ir if getattr(evaluator, 'accepts_typed_ir', False) and self.ir is not None else self.expr
            cache[key]=evaluator.eval(program,vals)
        return cache[key]


@deep
def prepare(source, diagrams=None, bindings=None, dependencies=None, *,
            module_name='<expression>', revision=None, interfaces=None, check_patterns=False):
    """Type-check without evaluating imported expressions or bindings."""
    parser = Parser(source)
    ds, e = parser.parse()
    for node in parser.match_nodes:
        # Runtime match failures report the module and source offset.
        node.where = f'{module_name}: at offset {node.offset}'
    identity = revision if revision is not None else object()
    public_names = {n: NominalName(identity, module_name, n) for n in parser.public_types}
    interfaces = {**(interfaces or {}), **{n: u.exports for n, u in (dependencies or {}).items()}}
    inf, env, vals, ctors = setup(ds, diagrams or {}, public_names=public_names, interfaces=interfaces,
                                  derives=parser.derives)
    exports = {}
    catalog = {key: definition for dep in (dependencies or {}).values()
               for key, definition in dep.catalog.items()}
    for definitions in interfaces.values():
        catalog.update((d.name, d) for d in definitions.values())
    adts = {}
    ctor_lookup = {}
    def _record_adt(owner, members):
        if owner in adts:
            return
        variants = []
        for local_name, ctor_type, arity, rank in sorted(members, key=lambda item: item[3]):
            cur = ctor_type
            fields = []
            for _ in range(arity):
                arg, cur = cur.args
                fields.append(arg)
            param_ids = tuple(a.id for a in cur.args)
            variants.append((rank, local_name, param_ids, tuple(fields)))
        adts[owner] = tuple(variants)
    for definition in catalog.values():
        _record_adt(
            definition.name,
            [(local, c.type, c.arity, c.rank) for local, c in definition.constructors.items()],
        )
    for alias, definitions in interfaces.items():
        for definition in definitions.values():
            for local, c in definition.constructors.items():
                ctor_lookup[f'{alias}::{local}'] = (definition.name, c.rank)
    for name, params, variants in ds:
        owner = public_names.get(name, name)
        _record_adt(
            owner,
            [(label, env[label].type, len(fields), rank)
             for rank, (label, fields) in enumerate(variants)],
        )
        for rank, (label, _) in enumerate(variants):
            ctor_lookup[label] = (owner, rank)
    for name, params, variants in ds:
        if name in public_names:
            members = {}
            for rank, (label, fields) in enumerate(variants):
                t = env[label].type
                if not public_type(t):
                    raise DiagramError(f'public constructor {label} exposes a private nominal type')
                members[label] = Constructor(vals['#ctor:' + label], t, len(fields), rank)
            definition = PublicType(public_names[name], len(params), members,
                                    parser.derives.get(name, frozenset()))
            exports[name] = definition
            catalog[definition.name] = definition
    for n,(t,v) in (bindings or {}).items():
        if n in env: raise DiagramError(f'duplicate imported name {n}')
        t=fresh_type(inf,t); env[n]=Scheme(frozenset(free(t)),t,v.footprint() if isinstance(v, Plan) else None); vals[n]=v
    for n,u in (dependencies or {}).items():
        if n in env: raise DiagramError(f'duplicate imported name {n}')
        t=fresh_type(inf,u.type); env[n]=Scheme(frozenset(free(t)),t,u.effect_info)
    inferred = inf.stamp(inf.infer(e, env, ctors))
    from functional_ir import build as build_functional_ir
    typed_ir = build_functional_ir(e, {key: inf.apply(t) for key, t in inf.node_types.items()})
    issues = []
    if check_patterns:
        from pattern_coverage import diagnostics
        for offset, kind, message in diagnostics(inf, ctors, parser):
            line = source.count('\n', 0, offset) + 1
            column = offset - source.rfind('\n', 0, offset)
            issues.append({'module': module_name, 'line': line, 'column': column,
                           'kind': kind, 'message': message})
    effect_info = inf.plan_info.get(id(e))
    return Unit(inferred, e, vals, dict(dependencies or {}), exports, catalog,
                revision, tuple(issues), effect_info, effect_info, typed_ir,
                adts, ctor_lookup)


def with_arguments(unit, args):
    """Apply a module's exported value to typed JSON data without evaluating it."""
    if type(args) is not list:
        raise DiagramError('--args requires a JSON array of positional arguments')

    constructor_env = {}
    constructor_values = {}
    constructor_ids = {}

    def variant(x, expected):
        if (type(x) is not dict or x.keys() != {'constructor', 'fields'} or
                type(x['constructor']) is not str or type(x['fields']) is not list):
            raise DiagramError(f'{pretty(expected)} needs a constructor and an array of fields')
        definition = unit.catalog[expected.name]
        label = x['constructor']
        member = definition.constructors.get(label.rsplit('::', 1)[-1])
        if member is None or label not in (member.tag.local, str(member.tag)):
            raise DiagramError(f'unknown constructor {label} for {pretty(expected)}')
        if len(x['fields']) != member.arity:
            raise DiagramError(f'{label} needs {member.arity} fields')
        if member.tag not in constructor_ids:
            name = f'#variant{len(constructor_ids)}'
            constructor_ids[member.tag] = name
            t = fresh_type(inf, member.type)
            constructor_env[name] = Scheme(frozenset(free(t)), t)
            constructor_values[name] = member.value()
        name = constructor_ids[member.tag]
        typ = inf.instance(constructor_env[name])
        params = []
        for _ in x['fields']:
            param, typ = typ.args
            params.append(param)
        inf.unify(typ, expected)
        expr = ('var', name)
        for field, param in zip(x['fields'], params):
            expr = ('app', expr, literal(field, param))
        return expr

    def literal(x, expected):
        expected = inf.apply(expected)
        if isinstance(expected, Ty) and expected.name in unit.catalog:
            return variant(x, expected)
        if isinstance(expected, Ty) and expected.name in FIXED_WIDTH and type(x) is int:
            # A JSON integer for a fixed-width parameter must already be in
            # range: no implicit wrapping or clamping on input.
            low, high = FIXED_WIDTH[expected.name]
            if not low <= x <= high:
                raise DiagramError(f'{x} is outside the {expected.name} range [{low}, {high}]')
            name = '#' + expected.name
            if name not in constructor_env:
                constructor_env[name] = Scheme(frozenset(), arrow(INT, expected))
                constructor_values[name] = Builtin(lambda value: value, 1)
            return ('app', ('var', name), ('lit', x))
        if x is None or type(x) in (bool, int, str):
            return ('lit', x)
        if type(x) is list:
            if isinstance(expected, Ty) and expected.name == 'Pair':
                if len(x) != 2:
                    raise DiagramError('JSON pair requires two elements')
                return ('pair', literal(x[0], expected.args[0]), literal(x[1], expected.args[1]))
            item = expected.args[0] if isinstance(expected, Ty) and expected.name == '#list' else inf.fresh()
            return ('list', tuple(literal(v, item) for v in x), None)
        if type(x) is dict:
            if any(not NAME.fullmatch(k) or k in KW for k in x):
                raise DiagramError('JSON record keys must be Diagram field names')
            fields = dict(expected.fields) if isinstance(expected, RecordType) else {}
            return ('record', tuple((k, literal(v, fields[k] if k in fields else inf.fresh()))
                                    for k, v in x.items()))
        raise DiagramError('argument must be Int, Bool, Text, null, an array, or a record')

    inf = Infer()
    t = fresh_type(inf, unit.type)
    expr = ('var', '#entry')
    for index, value in enumerate(args, 1):
        param, result = inf.fresh(), inf.fresh()
        try:
            inf.unify(t, arrow(param, result))
            arg = literal(value, param)
            inf.unify(param, inf.infer(arg, constructor_env, {}))
        except DiagramError as exc:
            raise DiagramError(f'argument {index}: {exc}') from exc
        expr = ('app', expr, arg)
        t = result
    return Unit(inf.stamp(t), expr, constructor_values, {'#entry': unit},
                catalog=unit.catalog)


@deep
def evaluate(unit, fuel=None, *, engine='interpreter'):
    """Evaluate a checked unit. Fuel is opt-in: None runs without a step bound."""
    from functional import check_fuel
    check_fuel(fuel)
    if engine == 'vm':
        from functional_vm import FunctionalVM
        return unit.evaluate(FunctionalVM(fuel), {})
    if engine != 'interpreter':
        raise DiagramError(f'unknown functional engine {engine}')
    return unit.evaluate(Evaluator(fuel),{})


class ModuleLoader:
    def __init__(self,root,overrides=None,*,check_patterns=False):
        self.check_patterns = check_patterns
        self.root=Path(root).resolve(); self.manifest=read_manifest(self.root)
        self.overrides={Path(k).resolve():v for k,v in (overrides or {}).items()}
        self.cats={}; self.units={}; self.active=[]

    @classmethod
    def for_file(cls,file,overrides=None,*,check_patterns=False):
        return cls(project_root(file),overrides,check_patterns=check_patterns)

    def _source(self,path):
        if path in self.overrides: source=self.overrides[path]
        else:
            with path.open('rb') as f: raw=f.read(MAX_SOURCE+1)
            if len(raw)>MAX_SOURCE: raise DiagramError(f'module too large: {path}')
            source=raw.decode('utf-8')
        if len(source)>MAX_SOURCE: raise DiagramError(f'module too large: {path}')
        return source

    def _path(self,path):
        p=Path(path).resolve()
        return inside(p, STDLIB if p.is_relative_to(STDLIB) else self.root)

    def resolve(self,source,request):
        if request.startswith('@std/'):
            return inside(STDLIB/request[5:],STDLIB)
        if request.startswith('@pkg/'):
            parts=request.split('/',2)
            if len(parts)!=3 or parts[1] not in self.manifest['dependencies']:
                raise DiagramError(f'unknown local dependency {request}')
            base=inside(self.root/self.manifest['dependencies'][parts[1]],self.root)
            return inside(base/parts[2],base)
        if Path(request).is_absolute() or request.startswith('@'): raise DiagramError('imports must use relative paths or @std/ or @pkg/')
        base=STDLIB if source.is_relative_to(STDLIB) else self.root
        if base==self.root:
            roots=[inside(self.root/p,self.root) for p in self.manifest['dependencies'].values()]
            matches=[p for p in roots if source.is_relative_to(p)]
            if matches: base=max(matches,key=lambda p:len(p.parts))
        return inside(source.parent/request,base)

    def _enter(self,path):
        if path in self.active:
            raise DiagramError('module cycle: '+' -> '.join(p.name for p in (*self.active,path)))
        if len(self.active)>=100: raise DiagramError('module depth limit exceeded')
        self.active.append(path)

    def cat(self,file):
        path=self._path(file)
        if path.suffix!='.cat': raise DiagramError('diagram import requires a .cat module')
        if path in self.cats: return self.cats[path].copy()
        self._enter(path)
        try:
            imports,source=split_imports(self._source(path)); env={}
            for request,alias in imports:
                for n,d in self.cat(self.resolve(path,request)).items(): env[f'{alias}.{n}']=d
            result=compile_source(source,env); self.cats[path]=result
            return result.copy()
        except (DiagramError,OSError,ValueError) as exc:
            raise DiagramError(f'{path.name}: {exc}') from exc
        finally: self.active.pop()

    def functional(self,file,diagrams=None):
        path=self._path(file)
        if path.suffix!='.df': raise DiagramError('functional import requires a .df module')
        if not diagrams and path in self.units: return self.units[path]
        self._enter(path)
        try:
            imports,source=split_imports(self._source(path)); ds=dict(diagrams or {}); units={}
            for request,alias in imports:
                target=self.resolve(path,request)
                if target.suffix=='.cat':
                    for n,d in self.cat(target).items():
                        name=f'{alias}.{n}'
                        if name in ds: raise DiagramError(f'duplicate imported name {name}')
                        try: ds[name]=Morphism.import_diagram(d)
                        except DiagramError: ds[name]=Plan.import_diagram(d)
                elif target.suffix=='.df':
                    u=self.functional(target)
                    if not public_type(u.type): raise DiagramError(f'{target.name}: cannot export a nominal algebraic type')
                    units[alias]=u
                else: raise DiagramError('expected .cat or .df module')
            # A second import of the same snapshot agrees across loaders. A
            # changed defining module or functional dependency is a new revision.
            snapshot = [str(path), source, [(n, dep.revision) for n, dep in units.items()]]
            revision = sha256(json.dumps(snapshot).encode()).hexdigest()
            display = ('@std/' + path.relative_to(STDLIB).as_posix() if path.is_relative_to(STDLIB)
                       else path.relative_to(self.root).as_posix())
            u = prepare(source, ds, dependencies=units, module_name=display, revision=revision,
                        check_patterns=self.check_patterns)
            if not diagrams: self.units[path]=u
            return u
        except (DiagramError,OSError,ValueError) as exc:
            raise DiagramError(f'{path.name}: {exc}') from exc
        finally: self.active.pop()


def compile_file(file): return ModuleLoader.for_file(file).cat(file)
