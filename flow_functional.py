"""Compile monomorphic scalar functions to checked control-flow blocks."""
from __future__ import annotations

from core import DiagramError
from flow_ir import OPS, Program, SCALARS, VALUE_TYPES
from functional import Morphism, Ty
from flow_graph import inline_graph


def scalar_type(typ):
    if isinstance(typ, Ty) and typ.name in SCALARS and not typ.args:
        return typ.name
    raise DiagramError('flow compilation requires monomorphic scalar types')


def function_parts(expr):
    params, names = [], []
    while expr.op == 'lam':
        typ = expr.type
        if not isinstance(typ, Ty) or typ.name != '->' or len(typ.args) != 2:
            raise DiagramError('flow compilation requires checked functions')
        params.append(scalar_type(typ.args[0]))
        names.append(expr.data[0])
        expr = expr.children[0]
    if not params:
        raise DiagramError('flow compilation requires a scalar function')
    return tuple(params), scalar_type(expr.type), expr, tuple(names)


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
        self.results = [self.parts[entry][1]]
        self.names = [name for name in names if name != '\0start']
        self.definitions = definitions
        self.entry = entry
        self.bindings = bindings
        self.imports = imports
        self.temporary = 0
        self.current_targets = {}

    def new_block(self, params, result):
        index = len(self.blocks)
        self.blocks.append({'params': list(params), 'results': [result],
                            'ops': [], 'end': None, 'types': list(params)})
        return index

    def emit(self, block, op, *args, result):
        target = self.blocks[block]
        register = len(target['types'])
        target['ops'].append([op, *args])
        target['types'].append(result)
        return register

    def capture(self, block, env):
        names = tuple(env)
        regs = [env[name] for name in names]
        types = [self.blocks[block]['types'][reg] for reg in regs]
        return names, regs, types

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

    def aggregate_leaves(self, expr, leaves):
        """Flatten a direct pair/record construction without a runtime aggregate."""
        if expr.op == 'annotate':
            return self.aggregate_leaves(expr.children[0], leaves)
        if expr.op == 'pair':
            return ('pair', self.aggregate_leaves(expr.children[0], leaves),
                    self.aggregate_leaves(expr.children[1], leaves))
        if expr.op == 'record':
            return ('record', {name: self.aggregate_leaves(child, leaves)
                               for name, child in zip(expr.data, expr.children)})
        try:
            scalar_type(expr.type)
        except DiagramError as error:
            raise DiagramError('native flow structural binding requires a direct pair or record construction') from error
        index = len(leaves)
        leaves.append(expr)
        return ('leaf', index)

    def aggregate_bindings(self, pattern, shape, registers, bindings):
        tag = pattern[0]
        if tag == 'bind':
            if shape[0] != 'leaf':
                raise DiagramError('native flow cannot bind an aggregate as a scalar')
            bindings[pattern[1]] = registers[shape[1]]
        elif tag == 'wild':
            return
        elif tag == 'pair' and shape[0] == 'pair':
            self.aggregate_bindings(pattern[1], shape[1], registers, bindings)
            self.aggregate_bindings(pattern[2], shape[2], registers, bindings)
        elif tag == 'record' and shape[0] == 'record':
            fields = shape[1]
            requested = {name for name, _ in pattern[1]}
            if not requested <= fields.keys() or (not pattern[2] and requested != fields.keys()):
                raise DiagramError('native flow record binding shape mismatch')
            for name, subpattern in pattern[1]:
                self.aggregate_bindings(subpattern, fields[name], registers, bindings)
        else:
            raise DiagramError('native flow structural binding shape mismatch')

    def match(self, expr, block, env, *, tail):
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
        outer_names = tuple(env)
        outer_types = [self.blocks[block]['types'][env[name]] for name in outer_names]
        temporary = f'\0match{self.temporary}'
        self.temporary += 1
        env = {**env, temporary: register}
        join = None if tail else self.new_block([*outer_types, scalar_type(expr.type)], self.current_result)

        for index, (pattern, arm) in enumerate(zip(patterns, arms)):
            names, regs, types = self.capture(block, env)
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
            local = dict(zip(names, range(len(names))))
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
                finished, value, local = self.value(arm, target, local)
                arguments = [local[saved] if name == bound and saved is not None else local[name]
                             for name in outer_names]
                self.blocks[finished]['end'] = ['jump', join, [*arguments, value]]
            if not unconditional:
                block, env = fallback, dict(zip(names, range(len(names))))

        if tail:
            return None
        return join, len(outer_names), dict(zip(outer_names, range(len(outer_names))))

    def value(self, expr, block, env):
        op = expr.op
        if op == 'match':
            return self.match(expr, block, env, tail=False)
        if op == 'lit':
            reg = self.emit(block, 'const', expr.data, result=scalar_type(expr.type))
            return block, reg, env
        if op == 'var':
            if expr.data not in env:
                raise DiagramError(f'flow compilation cannot resolve scalar {expr.data}')
            return block, env[expr.data], env
        if op == 'annotate':
            return self.value(expr.children[0], block, env)
        if op == 'let':
            name, recursive = expr.data
            if recursive:
                raise DiagramError('nested recursive functions require top-level definitions')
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
            leaves = []
            shape = self.aggregate_leaves(expr.children[0], leaves)
            block, registers, env = self.arguments(leaves, block, env)
            bindings = {}
            self.aggregate_bindings(pattern, shape, registers, bindings)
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
            names, regs, types = self.capture(block, env)
            result_type = scalar_type(expr.type)
            then_block = self.new_block(types, self.current_result)
            else_block = self.new_block(types, self.current_result)
            join_block = self.new_block([*types, result_type], self.current_result)
            self.blocks[block]['end'] = ['branch', condition, then_block, regs, else_block, regs]
            for target, arm in ((then_block, expr.children[1]), (else_block, expr.children[2])):
                arm_env = dict(zip(names, range(len(names))))
                finished, value, arm_env = self.value(arm, target, arm_env)
                self.blocks[finished]['end'] = ['jump', join_block,
                    [*(arm_env[name] for name in names), value]]
            return join_block, len(names), dict(zip(names, range(len(names))))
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
                if len(args) != len(self.parts[function][0]):
                    raise DiagramError(f'flow call to {name} has wrong arity')
                block, regs, env = self.arguments(args, block, env)
                reg = self.emit(block, 'call', self.targets[function], regs, result=scalar_type(expr.type))
                return block, reg, env
            primitive = name.removeprefix('#operator:')
            if primitive not in {'add', 'sub', 'mul', 'neg', 'not', 'eq_int',
                                 'lt_int', 'le_int', 'gt_int', 'ge_int',
                                 'div_int', 'mod_int', 'upper', 'reverse',
                                 'concat', 'length', 'to_text', 'eq_text'}:
                raise DiagramError(f'flow compilation does not support call {name}')
            block, regs, env = self.arguments(args, block, env)
            reg = self.emit(block, primitive, *regs, result=scalar_type(expr.type))
            return block, reg, env
        raise DiagramError(f'flow compilation does not support {op}')

    def tail(self, expr, block, env):
        if expr.op == 'let_pattern':
            leaves = []
            shape = self.aggregate_leaves(expr.children[0], leaves)
            block, registers, env = self.arguments(leaves, block, env)
            bindings = {}
            self.aggregate_bindings(expr.data, shape, registers, bindings)
            self.tail(expr.children[1], block, {**env, **bindings})
            return
        if expr.op == 'match':
            self.match(expr, block, env, tail=True)
            return
        if expr.op == 'if':
            block, condition, env = self.value(expr.children[0], block, env)
            names, regs, types = self.capture(block, env)
            then_block = self.new_block(types, self.current_result)
            else_block = self.new_block(types, self.current_result)
            self.blocks[block]['end'] = ['branch', condition, then_block, regs, else_block, regs]
            for target, arm in ((then_block, expr.children[1]), (else_block, expr.children[2])):
                self.tail(arm, target, dict(zip(names, range(len(names)))))
            return
        if expr.op == 'let' and not expr.data[1]:
            block, value, env = self.value(expr.children[0], block, env)
            env = {**env, expr.data[0]: value}
            self.tail(expr.children[1], block, env)
            return
        if expr.op == 'app':
            name, args = self.op_call(expr)
            function = self.current_targets.get(name)
            if function is not None and len(args) == len(self.parts[function][0]):
                block, regs, env = self.arguments(args, block, env)
                self.blocks[block]['end'] = ['jump', self.targets[function], regs]
                return
        block, value, _ = self.value(expr, block, env)
        self.blocks[block]['end'] = ['return', [value]]

    def prefix(self, bindings, block, params):
        env = {f'\0arg{index}': index for index in range(len(params))}
        for name, expression, visible in bindings:
            self.current_targets = visible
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
            _, self.current_result, body, params = self.parts[name]
            _, captured, visible = self.definitions[name]
            block, env = self.prefix(captured, target, params)
            env.update({param: env[f'\0arg{index}'] for index, param in enumerate(params)})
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
    while expr.op in ('let', 'letrec_group'):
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
                scalar_type(rhs.type)
                bindings.append((name, rhs, dict(visible)))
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
        raise DiagramError('flow compilation expects a scalar function export')
    return Compiler(definitions, entry, unit.values, tuple(bindings), direct_entry).compile()
