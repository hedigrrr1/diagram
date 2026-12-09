"""Compile monomorphic scalar-input functions to checked flow blocks."""
from __future__ import annotations

from core import DiagramError
from flow_ir import OPS, Program, SCALARS, VALUE_TYPES
from functional import Morphism, RecordType, Ty, pretty
from flow_graph import inline_graph


def scalar_type(typ):
    if isinstance(typ, Ty) and typ.name in SCALARS and not typ.args:
        return typ.name
    if isinstance(typ, Ty) and typ.name in ('Int64', 'Word64'):
        raise DiagramError(f'native flow compilation does not support {typ.name} yet')
    raise DiagramError('flow compilation requires monomorphic scalar types')


CLASS_COMPARISONS = {'eq': '==', 'lt': '<', 'le': '<=', 'gt': '>', 'ge': '>='}


def native_comparison(operation, operand):
    """Pick the flow primitive for a class comparison at its checked type.

    Native code supports Eq and Ord on Int, and Eq on Text. Any other instance
    (structural comparison of data, lists, records, Text ordering, Int64 or
    Word64) is rejected here rather than approximated.
    """
    if isinstance(operand, Ty) and not operand.args:
        if operand.name == 'Int':
            return operation + '_int'
        if operand.name == 'Text' and operation == 'eq':
            return 'eq_text'
    raise DiagramError(f'native flow compilation supports {CLASS_COMPARISONS[operation]} on Int'
                       f'{" and Text" if operation == "eq" else ""} only, not on {pretty(operand)}')


def aggregate_type(typ):
    return (isinstance(typ, RecordType) or
            isinstance(typ, Ty) and typ.name == 'Pair' and len(typ.args) == 2)


def result_template(typ):
    """Canonical static result layout; records follow their checked field order."""
    if isinstance(typ, RecordType):
        if typ.tail is not None:
            raise DiagramError('native flow aggregate boundary requires a closed record')
        return ('record', {name: result_template(field) for name, field in typ.fields})
    if isinstance(typ, Ty) and typ.name == 'Pair' and len(typ.args) == 2:
        return ('pair', result_template(typ.args[0]), result_template(typ.args[1]))
    return ('leaf', scalar_type(typ))


def result_types(template):
    if template[0] == 'leaf':
        return (template[1],)
    if template[0] == 'pair':
        return result_types(template[1]) + result_types(template[2])
    if template[0] == 'record':
        return tuple(kind for field in template[1].values() for kind in result_types(field))
    raise DiagramError('invalid compiler result layout')


def map_shape(shape, leaf):
    if shape[0] == 'leaf':
        return ('leaf', leaf(shape[1]))
    if shape[0] == 'pair':
        return ('pair', map_shape(shape[1], leaf), map_shape(shape[2], leaf))
    if shape[0] == 'record':
        return ('record', {name: map_shape(part, leaf)
                           for name, part in shape[1].items()})
    raise DiagramError('invalid compiler aggregate shape')


def shape_refs(shape, template=None):
    template = shape if template is None else template
    if shape[0] != template[0]:
        raise DiagramError('native flow aggregate branch shape mismatch')
    if shape[0] == 'leaf':
        return [shape[1]]
    if shape[0] == 'pair':
        return (shape_refs(shape[1], template[1]) +
                shape_refs(shape[2], template[2]))
    if shape[0] != 'record' or shape[1].keys() != template[1].keys():
        raise DiagramError('native flow aggregate branch shape mismatch')
    return [reg for name, part in template[1].items()
            for reg in shape_refs(shape[1][name], part)]


def pattern_names(pattern):
    if pattern[0] == 'bind':
        return (pattern[1],)
    if pattern[0] == 'wild':
        return ()
    if pattern[0] == 'pair':
        return pattern_names(pattern[1]) + pattern_names(pattern[2])
    if pattern[0] == 'record':
        return tuple(name for _, part in pattern[1] for name in pattern_names(part))
    raise DiagramError('native flow requires a structural binding pattern')


def function_parts(expr):
    params, names = [], []
    while expr.op == 'lam':
        typ = expr.type
        if not isinstance(typ, Ty) or typ.name != '->' or len(typ.args) != 2:
            raise DiagramError('flow compilation requires checked functions')
        layout = result_template(typ.args[0])
        params.extend(result_types(layout))
        names.append((expr.data[0], layout))
        expr = expr.children[0]
    if not names:
        raise DiagramError('flow compilation requires a function')
    return tuple(params), result_types(result_template(expr.type)), expr, tuple(names)


class Compiler:
    def __init__(self, definitions, entry, imports, bindings, direct_entry):
        self.wrapper = bool(bindings) and not direct_entry
        names = [*(['\0start'] if self.wrapper else []),
                 entry, *(name for name in definitions if name != entry)]
        self.targets = {name: index for index, name in enumerate(names)}
        self.blocks = []
        self.parts = {name: function_parts(definition[0]) for name, definition in definitions.items()}
        for name in names:
            params, result, _, _ = self.parts[entry if name == '\0start' else name]
            self.new_block(params, result)
        self.results = list(self.parts[entry][1])
        self.names = [name for name in names if name != '\0start']
        self.definitions = definitions
        self.entry = entry
        self.bindings = bindings
        self.imports = imports
        self.temporary = 0
        self.current_targets = {}

    def new_block(self, params, result):
        index = len(self.blocks)
        self.blocks.append({'params': list(params), 'results': list(result),
                            'ops': [], 'end': None, 'types': list(params)})
        return index

    def emit(self, block, op, *args, result):
        target = self.blocks[block]
        register = len(target['types'])
        target['ops'].append([op, *args])
        target['types'].append(result)
        return register

    def emit_many(self, block, target, args, results):
        current = self.blocks[block]
        register = len(current['types'])
        current['ops'].append(['call_many', target, args, len(results)])
        current['types'].extend(results)
        return register

    def capture(self, block, env):
        names = tuple(env)
        regs = []
        local = {}
        for name in names:
            value = env[name]
            if type(value) is int:
                local[name] = len(regs)
                regs.append(value)
            else:
                def capture_leaf(register):
                    index = len(regs)
                    regs.append(register)
                    return index
                local[name] = map_shape(value, capture_leaf)
        types = [self.blocks[block]['types'][reg] for reg in regs]
        return names, regs, types, local

    def capture_values(self, env, names):
        regs = []
        def add(register):
            regs.append(register)
            return register
        for name in names:
            value = env[name]
            if type(value) is int:
                regs.append(value)
            else:
                map_shape(value, add)
        return regs

    def local_path(self, name, env):
        parts = name.split('.')
        for count in range(1, len(parts) + 1):
            prefix = '.'.join(parts[:count])
            if prefix not in env:
                continue
            value = env[prefix]
            for label in parts[count:]:
                if type(value) is not tuple or value[0] != 'record' or label not in value[1]:
                    raise DiagramError(f'native flow cannot resolve aggregate field {name}')
                value = value[1][label]
            return value[1] if type(value) is tuple and value[0] == 'leaf' else value
        raise DiagramError(f'flow compilation cannot resolve scalar {name}')

    def op_call(self, expr):
        arguments = []
        while expr.op == 'app':
            fn, arg = expr.children
            arguments.append(arg)
            expr = fn
        if expr.op != 'var':
            raise DiagramError('flow compilation requires direct scalar calls')
        return expr.data, tuple(reversed(arguments))

    def arguments(self, expressions, block, env):
        saved = []
        for expression in expressions:
            block, register, env = self.value(expression, block, env)
            temporary = f'\0flow{self.temporary}'
            self.temporary += 1
            env = {**env, temporary: register}
            saved.append(temporary)
        registers = [env[name] for name in saved]
        return block, registers, {name: value for name, value in env.items() if name not in saved}

    def function_arguments(self, expressions, layouts, block, env):
        saved = []
        for expression, (_, layout) in zip(expressions, layouts):
            block, shape, env = self.aggregate_value(expression, block, env)
            for register in shape_refs(shape, layout):
                temporary = f'\0flow{self.temporary}'
                self.temporary += 1
                env = {**env, temporary: register}
                saved.append(temporary)
        registers = [env[name] for name in saved]
        return block, registers, {name: value for name, value in env.items() if name not in saved}

    def parameter_bindings(self, layouts, env):
        bindings = {}
        index = 0

        def next_register(_):
            nonlocal index
            register = env[f'\0arg{index}']
            index += 1
            return register

        for name, layout in layouts:
            shape = map_shape(layout, next_register)
            bindings[name] = shape[1] if shape[0] == 'leaf' else shape
        return bindings

    def graph_leaves(self, expr, shape):
        if expr.op == 'annotate':
            return self.graph_leaves(expr.children[0], shape)
        if isinstance(shape, Ty) and shape.name == 'Unit' and not shape.args:
            if expr.op != 'lit' or expr.data is not None:
                raise DiagramError('flow graph Unit input requires a literal ()')
            return ()
        if isinstance(shape, Ty) and shape.name == 'Pair' and len(shape.args) == 2:
            if expr.op != 'pair':
                raise DiagramError('flow graph pair input requires a direct pair expression')
            return (self.graph_leaves(expr.children[0], shape.args[0]) +
                    self.graph_leaves(expr.children[1], shape.args[1]))
        scalar_type(shape)
        return (expr,)

    def aggregate_value(self, expr, block, env):
        if expr.op == 'annotate':
            return self.aggregate_value(expr.children[0], block, env)
        if expr.op == 'var':
            value = self.local_path(expr.data, env)
            return block, ('leaf', value) if type(value) is int else value, env
        if expr.op == 'field':
            block, shape, env = self.aggregate_value(expr.children[0], block, env)
            if shape[0] != 'record' or expr.data not in shape[1]:
                raise DiagramError('native flow aggregate field is unavailable')
            return block, shape[1][expr.data], env
        if expr.op == 'app':
            name, args = self.op_call(expr)
            if name in ('fst', 'snd') and len(args) == 1:
                block, shape, env = self.aggregate_value(args[0], block, env)
                if shape[0] != 'pair':
                    raise DiagramError('native flow projection requires a pair')
                return block, shape[1 if name == 'fst' else 2], env
        if expr.op == 'pair':
            block, left, env = self.aggregate_value(expr.children[0], block, env)
            temporary = f'\0aggregate{self.temporary}'
            self.temporary += 1
            block, right, env = self.aggregate_value(expr.children[1], block,
                                                      {**env, temporary: left})
            left = env[temporary]
            return block, ('pair', left, right), {key: value for key, value in env.items()
                                                  if key != temporary}
        if expr.op == 'record':
            saved = []
            for name, child in zip(expr.data, expr.children):
                block, value, env = self.aggregate_value(child, block, env)
                temporary = f'\0aggregate{self.temporary}'
                self.temporary += 1
                env = {**env, temporary: value}
                saved.append((name, temporary))
            fields = {name: env[temporary] for name, temporary in saved}
            temporary_names = {temporary for _, temporary in saved}
            return block, ('record', fields), {key: value for key, value in env.items()
                                               if key not in temporary_names}
        if expr.op == 'let' and not expr.data[1]:
            name = expr.data[0]
            rhs = expr.children[0]
            if aggregate_type(rhs.type):
                block, value, env = self.aggregate_value(rhs, block, env)
            else:
                block, value, env = self.value(rhs, block, env)
            inner = dict(env)
            saved = None
            if name in inner:
                saved = f'\0saved{self.temporary}'
                self.temporary += 1
                inner[saved] = inner[name]
            inner[name] = value
            block, shape, inner = self.aggregate_value(expr.children[1], block, inner)
            result = {key: val for key, val in inner.items() if key != name}
            if saved is not None:
                result[name] = result.pop(saved)
            return block, shape, result
        if expr.op == 'let_pattern':
            block, value, env = self.aggregate_value(expr.children[0], block, env)
            bindings = {}
            self.aggregate_bindings(expr.data, value, bindings)
            inner = dict(env)
            saved = {}
            for name in bindings:
                if name in inner:
                    temporary = f'\0saved{self.temporary}'
                    self.temporary += 1
                    inner[temporary] = inner[name]
                    saved[name] = temporary
            inner.update(bindings)
            block, shape, inner = self.aggregate_value(expr.children[1], block, inner)
            result = {key: val for key, val in inner.items() if key not in bindings}
            for name, temporary in saved.items():
                result[name] = result.pop(temporary)
            return block, shape, result
        if expr.op == 'if' and aggregate_type(expr.type):
            block, condition, env = self.value(expr.children[0], block, env)
            names, regs, types, base_local = self.capture(block, env)
            then_block = self.new_block(types, self.current_result)
            else_block = self.new_block(types, self.current_result)
            self.blocks[block]['end'] = ['branch', condition, then_block, regs,
                                         else_block, regs]
            outcomes = [self.aggregate_value(arm, target, dict(base_local))
                        for target, arm in ((then_block, expr.children[1]),
                                            (else_block, expr.children[2]))]
            return self.join_aggregate(outcomes, names, types, base_local)
        if expr.op == 'match' and aggregate_type(expr.type):
            return self.match(expr, block, env, tail=False, aggregate=True)
        if expr.op == 'app' and aggregate_type(expr.type):
            name, args = self.op_call(expr)
            function = self.current_targets.get(name)
            if function is None:
                raise DiagramError('native flow aggregate call requires a direct compiled function')
            layouts = self.parts[function][3]
            if len(args) != len(layouts):
                raise DiagramError(f'flow call to {name} has wrong arity')
            block, regs, env = self.function_arguments(args, layouts, block, env)
            layout = result_template(expr.type)
            results = result_types(layout)
            start = self.emit_many(block, self.targets[function], regs, results)
            index = 0

            def next_register(_):
                nonlocal index
                register = start + index
                index += 1
                return register

            return block, map_shape(layout, next_register), env
        try:
            scalar_type(expr.type)
        except DiagramError as error:
            raise DiagramError('native flow aggregate requires scalar fields') from error
        block, register, env = self.value(expr, block, env)
        return block, ('leaf', register), env

    def aggregate_bindings(self, pattern, shape, bindings):
        tag = pattern[0]
        if tag == 'bind':
            bindings[pattern[1]] = shape[1] if shape[0] == 'leaf' else shape
        elif tag == 'wild':
            return
        elif tag == 'pair' and shape[0] == 'pair':
            self.aggregate_bindings(pattern[1], shape[1], bindings)
            self.aggregate_bindings(pattern[2], shape[2], bindings)
        elif tag == 'record' and shape[0] == 'record':
            fields = shape[1]
            requested = {name for name, _ in pattern[1]}
            if not requested <= fields.keys() or (not pattern[2] and requested != fields.keys()):
                raise DiagramError('native flow record binding shape mismatch')
            for name, subpattern in pattern[1]:
                self.aggregate_bindings(subpattern, fields[name], bindings)
        else:
            raise DiagramError('native flow structural binding shape mismatch')

    def join_aggregate(self, outcomes, names, types, base_local):
        template = outcomes[0][1]
        result_types = [self.blocks[outcomes[0][0]]['types'][ref]
                        for ref in shape_refs(template)]
        for finished, shape, _ in outcomes[1:]:
            refs = shape_refs(shape, template)
            if [self.blocks[finished]['types'][ref] for ref in refs] != result_types:
                raise DiagramError('native flow aggregate branch type mismatch')
        join = self.new_block([*types, *result_types], self.current_result)
        for finished, shape, arm_env in outcomes:
            self.blocks[finished]['end'] = ['jump', join,
                [*self.capture_values(arm_env, names), *shape_refs(shape, template)]]
        positions = iter(range(len(types), len(types) + len(result_types)))
        return join, map_shape(template, lambda _: next(positions)), base_local

    def match(self, expr, block, env, *, tail, aggregate=False):
        subject, *arms = expr.children
        kind = scalar_type(subject.type)
        patterns = expr.data
        accepted = {'Int': (int,), 'Bool': (bool,), 'Unit': (type(None),),
                    'Text': (str,)}
        if kind not in accepted:
            raise DiagramError('flow match requires Int, Bool, Unit or Text input')
        covered = set()
        total = False
        for index, pattern in enumerate(patterns):
            tag = pattern[0]
            if tag in ('wild', 'bind') or (tag == 'lit' and kind == 'Unit'):
                total = True
            elif tag == 'lit' and type(pattern[1]) in accepted[kind]:
                covered.add(pattern[1])
            else:
                raise DiagramError('flow match supports scalar literals and catch-all bindings')
            if total and index != len(patterns) - 1:
                raise DiagramError('flow match has cases after a catch-all')
        if not total and not (kind == 'Bool' and covered == {True, False}):
            raise DiagramError('flow match needs a catch-all or exhaustive Boolean cases')

        block, register, env = self.value(subject, block, env)
        outer_names, _, outer_types, outer_local = self.capture(block, env)
        temporary = f'\0match{self.temporary}'
        self.temporary += 1
        env = {**env, temporary: register}
        join = None if tail or aggregate else self.new_block(
            [*outer_types, scalar_type(expr.type)], self.current_result)
        outcomes = []

        for index, (pattern, arm) in enumerate(zip(patterns, arms)):
            names, regs, types, base_local = self.capture(block, env)
            target = self.new_block(types, self.current_result)
            is_last = index == len(patterns) - 1
            unconditional = pattern[0] in ('wild', 'bind') or kind == 'Unit' or is_last
            if unconditional:
                self.blocks[block]['end'] = ['jump', target, regs]
            else:
                fallback = self.new_block(types, self.current_result)
                if kind == 'Bool':
                    condition = env[temporary]
                    if pattern[1] is True:
                        self.blocks[block]['end'] = ['branch', condition, target, regs, fallback, regs]
                    else:
                        self.blocks[block]['end'] = ['branch', condition, fallback, regs, target, regs]
                else:
                    literal = self.emit(block, 'const', pattern[1], result=kind)
                    equality = 'eq_text' if kind == 'Text' else 'eq_int'
                    condition = self.emit(block, equality, env[temporary], literal, result='Bool')
                    self.blocks[block]['end'] = ['branch', condition, target, regs, fallback, regs]
            local = dict(base_local)
            bound = pattern[1] if pattern[0] == 'bind' else None
            saved = None
            if bound is not None:
                if bound in local:
                    saved = f'\0saved{self.temporary}'
                    self.temporary += 1
                    local[saved] = local[bound]
                local[bound] = local[temporary]
            if tail:
                self.tail(arm, target, local)
            else:
                if aggregate:
                    finished, value, local = self.aggregate_value(arm, target, local)
                else:
                    finished, value, local = self.value(arm, target, local)
                original = dict(local)
                if saved is not None:
                    original[bound] = local[saved]
                if aggregate:
                    outcomes.append((finished, value, original))
                else:
                    arguments = self.capture_values(original, outer_names)
                    self.blocks[finished]['end'] = ['jump', join, [*arguments, value]]
            if not unconditional:
                block, env = fallback, base_local

        if tail:
            return None
        if aggregate:
            return self.join_aggregate(outcomes, outer_names, outer_types, outer_local)
        return join, len(outer_types), outer_local

    def value(self, expr, block, env):
        op = expr.op
        if op == 'match':
            return self.match(expr, block, env, tail=False)
        if op == 'lit':
            reg = self.emit(block, 'const', expr.data, result=scalar_type(expr.type))
            return block, reg, env
        if op == 'var':
            value = self.local_path(expr.data, env)
            if type(value) is not int:
                raise DiagramError('native flow aggregate must be destructured or projected')
            return block, value, env
        if op == 'annotate':
            return self.value(expr.children[0], block, env)
        if op == 'field':
            block, shape, env = self.aggregate_value(expr, block, env)
            if shape[0] != 'leaf':
                raise DiagramError('native flow aggregate field must be projected to a scalar')
            return block, shape[1], env
        if op == 'let':
            name, recursive = expr.data
            if recursive:
                raise DiagramError('nested recursive functions require top-level definitions')
            if aggregate_type(expr.children[0].type):
                block, reg, env = self.aggregate_value(expr.children[0], block, env)
            else:
                block, reg, env = self.value(expr.children[0], block, env)
            inner = dict(env)
            saved = None
            if name in env:
                saved = f'\0saved{self.temporary}'
                self.temporary += 1
                inner[saved] = env[name]
            inner[name] = reg
            block, value, inner = self.value(expr.children[1], block, inner)
            result = {key: val for key, val in inner.items() if key != name}
            if saved is not None:
                result[name] = result.pop(saved)
            return block, value, result
        if op == 'let_pattern':
            pattern = expr.data
            block, shape, env = self.aggregate_value(expr.children[0], block, env)
            bindings = {}
            self.aggregate_bindings(pattern, shape, bindings)
            inner = dict(env)
            saved = {}
            for name in bindings:
                if name in inner:
                    temporary = f'\0saved{self.temporary}'
                    self.temporary += 1
                    inner[temporary] = inner[name]
                    saved[name] = temporary
            inner.update(bindings)
            block, value, inner = self.value(expr.children[1], block, inner)
            result = {key: reg for key, reg in inner.items() if key not in bindings}
            for name, temporary in saved.items():
                result[name] = result.pop(temporary)
            return block, value, result
        if op == 'if':
            block, condition, env = self.value(expr.children[0], block, env)
            names, regs, types, base_local = self.capture(block, env)
            result_type = scalar_type(expr.type)
            then_block = self.new_block(types, self.current_result)
            else_block = self.new_block(types, self.current_result)
            join_block = self.new_block([*types, result_type], self.current_result)
            self.blocks[block]['end'] = ['branch', condition, then_block, regs, else_block, regs]
            for target, arm in ((then_block, expr.children[1]), (else_block, expr.children[2])):
                arm_env = dict(base_local)
                finished, value, arm_env = self.value(arm, target, arm_env)
                self.blocks[finished]['end'] = ['jump', join_block,
                    [*self.capture_values(arm_env, names), value]]
            return join_block, len(types), base_local
        if op == 'app':
            name, args = self.op_call(expr)
            if name == 'run' and len(args) == 2 and args[0].op == 'var':
                imported = self.imports.get(args[0].data)
                if isinstance(imported, Morphism):
                    leaves = self.graph_leaves(args[1], imported.source)
                    block, regs, env = self.arguments(leaves, block, env)

                    def emit(operation, *operands):
                        result_type = (VALUE_TYPES[type(operands[0])] if operation == 'const'
                                       else OPS[operation][1])
                        return self.emit(block, operation, *operands, result=result_type)

                    outputs = inline_graph(imported.graph, regs, emit)
                    if not outputs:
                        return block, self.emit(block, 'const', None, result='Unit'), env
                    if len(outputs) != 1:
                        raise DiagramError('flow graph call requires one scalar result or Unit')
                    return block, outputs[0], env
            function = self.current_targets.get(name)
            if function is not None:
                layouts = self.parts[function][3]
                if len(args) != len(layouts):
                    raise DiagramError(f'flow call to {name} has wrong arity')
                block, regs, env = self.function_arguments(args, layouts, block, env)
                reg = self.emit(block, 'call', self.targets[function], regs, result=scalar_type(expr.type))
                return block, reg, env
            if name in ('fst', 'snd') and len(args) == 1:
                block, selected, env = self.aggregate_value(expr, block, env)
                if selected[0] != 'leaf':
                    raise DiagramError('native flow projection requires a scalar field')
                return block, selected[1], env
            primitive = name.removeprefix('#operator:')
            if primitive in CLASS_COMPARISONS and name.startswith('#operator:'):
                primitive = native_comparison(primitive, args[0].type)
            if primitive not in {'add', 'sub', 'mul', 'neg', 'not', 'eq_int',
                                 'lt_int', 'le_int', 'gt_int', 'ge_int',
                                 'div_int', 'mod_int', 'upper', 'reverse',
                                 'concat', 'length', 'to_text', 'eq_text',
                                 'char_at', 'codepoint_at'}:
                raise DiagramError(f'flow compilation does not support call {name}')
            block, regs, env = self.arguments(args, block, env)
            reg = self.emit(block, primitive, *regs, result=scalar_type(expr.type))
            return block, reg, env
        raise DiagramError(f'flow compilation does not support {op}')

    def tail(self, expr, block, env):
        if expr.op == 'let_pattern':
            block, shape, env = self.aggregate_value(expr.children[0], block, env)
            bindings = {}
            self.aggregate_bindings(expr.data, shape, bindings)
            self.tail(expr.children[1], block, {**env, **bindings})
            return
        if expr.op == 'match':
            self.match(expr, block, env, tail=True)
            return
        if expr.op == 'if':
            block, condition, env = self.value(expr.children[0], block, env)
            names, regs, types, base_local = self.capture(block, env)
            then_block = self.new_block(types, self.current_result)
            else_block = self.new_block(types, self.current_result)
            self.blocks[block]['end'] = ['branch', condition, then_block, regs, else_block, regs]
            for target, arm in ((then_block, expr.children[1]), (else_block, expr.children[2])):
                self.tail(arm, target, dict(base_local))
            return
        if expr.op == 'let' and not expr.data[1]:
            if aggregate_type(expr.children[0].type):
                block, value, env = self.aggregate_value(expr.children[0], block, env)
            else:
                block, value, env = self.value(expr.children[0], block, env)
            env = {**env, expr.data[0]: value}
            self.tail(expr.children[1], block, env)
            return
        if expr.op == 'app':
            name, args = self.op_call(expr)
            function = self.current_targets.get(name)
            if function is not None and len(args) == len(self.parts[function][3]):
                block, regs, env = self.function_arguments(
                    args, self.parts[function][3], block, env)
                self.blocks[block]['end'] = ['jump', self.targets[function], regs]
                return
        if aggregate_type(expr.type):
            block, shape, _ = self.aggregate_value(expr, block, env)
            values = shape_refs(shape, result_template(expr.type))
        else:
            block, value, _ = self.value(expr, block, env)
            values = [value]
        self.blocks[block]['end'] = ['return', values]

    def prefix(self, bindings, block, params):
        env = {f'\0arg{index}': index for index in range(len(params))}
        for name, expression, visible in bindings:
            self.current_targets = visible
            if type(name) is tuple:
                block, shape, env = self.aggregate_value(expression, block, env)
                bound = {}
                self.aggregate_bindings(name, shape, bound)
                env = {**env, **bound}
            elif aggregate_type(expression.type):
                block, shape, env = self.aggregate_value(expression, block, env)
                env = {**env, name: shape}
            else:
                block, value, env = self.value(expression, block, env)
                env = {**env, name: value}
        return block, env

    def compile(self):
        if self.wrapper:
            params, self.current_result, _, _ = self.parts[self.entry]
            block, env = self.prefix(self.bindings, 0, params)
            self.blocks[block]['end'] = ['jump', self.targets[self.entry],
                                         [env[f'\0arg{index}'] for index in range(len(params))]]
        for name in self.names:
            target = self.targets[name]
            _, self.current_result, body, layouts = self.parts[name]
            _, captured, visible = self.definitions[name]
            block, env = self.prefix(captured, target, self.parts[name][0])
            env.update(self.parameter_bindings(layouts, env))
            self.current_targets = visible
            self.tail(body, block, env)
        blocks = []
        for block in self.blocks:
            blocks.append({key: block[key] for key in ('params', 'results', 'ops', 'end')})
        return Program.from_data({'format': 'diagram-flow-v1', 'results': self.results,
                                  'blocks': blocks})


def compile_unit(unit):
    expr = unit.ir
    if expr is None:
        raise DiagramError('flow compilation requires a checked functional module')
    definitions = {}
    bindings = []
    visible = {}
    while expr.op in ('let', 'let_pattern', 'letrec_group'):
        if expr.op == 'let':
            name, recursive = expr.data
            rhs = expr.children[0]
            if rhs.op == 'lam':
                key = f'\0def{len(definitions)}'
                scope = {**visible, **({name: key} if recursive else {})}
                definitions[key] = (rhs, tuple(bindings), scope)
                visible[name] = key
            else:
                if recursive:
                    raise DiagramError('flow recursive bindings require functions')
                if not aggregate_type(rhs.type):
                    scalar_type(rhs.type)
                bindings.append((name, rhs, dict(visible)))
                visible.pop(name, None)
            expr = expr.children[1]
        elif expr.op == 'let_pattern':
            rhs = expr.children[0]
            if not aggregate_type(rhs.type):
                raise DiagramError('native flow top-level binding requires a pair or record')
            bindings.append((expr.data, rhs, dict(visible)))
            for name in pattern_names(expr.data):
                visible.pop(name, None)
            expr = expr.children[1]
        else:
            group = {name: f'\0def{len(definitions) + index}'
                     for index, name in enumerate(expr.data)}
            scope = {**visible, **group}
            for name, function in zip(expr.data, expr.children[:-1]):
                if function.op != 'lam':
                    raise DiagramError('flow recursive group needs functions')
                definitions[group[name]] = (function, tuple(bindings), scope)
            visible.update(group)
            expr = expr.children[-1]
    if expr.op == 'lam':
        definitions['\0entry'] = (expr, tuple(bindings), dict(visible))
        entry = '\0entry'
        direct_entry = True
    elif expr.op == 'var' and expr.data in visible:
        entry = visible[expr.data]
        direct_entry = False
    else:
        raise DiagramError('flow compilation expects a function export')
    return Compiler(definitions, entry, unit.values, tuple(bindings), direct_entry).compile()
