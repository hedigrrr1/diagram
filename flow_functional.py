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


def function_signature(expr):
    typ = expr.type
    if not isinstance(typ, Ty) or typ.name != '->' or len(typ.args) != 2:
        raise DiagramError('flow compilation requires unary functions')
    return scalar_type(typ.args[0]), scalar_type(typ.args[1])


class Compiler:
    def __init__(self, definitions, entry, imports):
        names = [entry, *(name for name in definitions if name != entry)]
        self.targets = {name: index for index, name in enumerate(names)}
        self.blocks = []
        for name in names:
            param, result = function_signature(definitions[name])
            self.new_block([param], result)
        self.results = [function_signature(definitions[entry])[1]]
        self.definitions = definitions
        self.names = names
        self.imports = imports
        self.temporary = 0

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

    def value(self, expr, block, env):
        op = expr.op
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
        if op == 'if':
            block, condition, env = self.value(expr.children[0], block, env)
            names, regs, types = self.capture(block, env)
            result_type = scalar_type(expr.type)
            then_block = self.new_block(types, self.results[0])
            else_block = self.new_block(types, self.results[0])
            join_block = self.new_block([*types, result_type], self.results[0])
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
                    block, arg, env = self.value(args[1], block, env)

                    def emit(operation, *operands):
                        result_type = (VALUE_TYPES[type(operands[0])] if operation == 'const'
                                       else OPS[operation][1])
                        return self.emit(block, operation, *operands, result=result_type)

                    outputs = inline_graph(imported.graph, (arg,), emit)
                    if len(outputs) != 1:
                        raise DiagramError('flow graph call requires one result')
                    return block, outputs[0], env
            if name in self.targets:
                if len(args) != 1:
                    raise DiagramError('flow functions take one scalar argument')
                block, arg, env = self.value(args[0], block, env)
                reg = self.emit(block, 'call', self.targets[name], [arg], result=scalar_type(expr.type))
                return block, reg, env
            primitive = name.removeprefix('#operator:')
            if primitive not in {'add', 'sub', 'mul', 'neg', 'not', 'eq_int',
                                 'lt_int', 'le_int', 'gt_int', 'ge_int',
                                 'div_int', 'mod_int', 'upper'}:
                raise DiagramError(f'flow compilation does not support call {name}')
            operands = []
            for arg_expr in args:
                block, reg, env = self.value(arg_expr, block, env)
                temporary = f'\0flow{self.temporary}'
                self.temporary += 1
                env = {**env, temporary: reg}
                operands.append(temporary)
            regs = [env[name] for name in operands]
            reg = self.emit(block, primitive, *regs, result=scalar_type(expr.type))
            env = {name: value for name, value in env.items() if name not in operands}
            return block, reg, env
        raise DiagramError(f'flow compilation does not support {op}')

    def tail(self, expr, block, env):
        if expr.op == 'if':
            block, condition, env = self.value(expr.children[0], block, env)
            names, regs, types = self.capture(block, env)
            then_block = self.new_block(types, self.results[0])
            else_block = self.new_block(types, self.results[0])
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
            if name in self.targets and len(args) == 1:
                block, value, env = self.value(args[0], block, env)
                self.blocks[block]['end'] = ['jump', self.targets[name], [value]]
                return
        block, value, _ = self.value(expr, block, env)
        self.blocks[block]['end'] = ['return', [value]]

    def compile(self):
        for name in self.names:
            target = self.targets[name]
            fn = self.definitions[name]
            self.tail(fn.children[0], target, {fn.data[0]: 0})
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
    while expr.op in ('let', 'letrec_group'):
        if expr.op == 'let':
            name, recursive = expr.data
            if not recursive or expr.children[0].op != 'lam':
                break
            definitions[name] = expr.children[0]
            expr = expr.children[1]
        else:
            for name, function in zip(expr.data, expr.children[:-1]):
                if function.op != 'lam':
                    raise DiagramError('flow recursive group needs functions')
                definitions[name] = function
            expr = expr.children[-1]
    if expr.op == 'lam':
        definitions['\0entry'] = expr
        entry = '\0entry'
    elif expr.op == 'var' and expr.data in definitions:
        entry = expr.data
    else:
        raise DiagramError('flow compilation expects a scalar function export')
    return Compiler(definitions, entry, unit.values).compile()
