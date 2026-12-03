"""Finite shared-resource semantics. No host I/O or implicit global mutation.

A fragment is a finite partial map of integer cells and an optional exclusive
pool coordinate. Disjoint fragments compose by union. The full world has a
pool coordinate and conserved capacity = free + number of allocated cells.
"""
from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True)
class Cell:
    name: str


@dataclass(frozen=True)
class Outcome:
    ok: bool
    value: int | None = None
    error: str | None = None

    @staticmethod
    def success(value=0):
        return Outcome(True, value)

    @staticmethod
    def failure(error):
        return Outcome(False, error=error)


# A None cell key in a static footprint denotes any cell, NOT an actual key.
Location = tuple[str, str | None]
POOL = ('pool', None)
VAULT_POOL = ('vault_pool', None)


def vault_location(name):
    return ('vault', name)


def cell_location(name):
    return ('cell', name)


def aliases(a, b):
    return a[0] == b[0] and (a[1] is None or b[1] is None or a[1] == b[1])


@dataclass(frozen=True)
class Footprint:
    reads: frozenset[Location] = frozenset()
    writes: frozenset[Location] = frozenset()

    @property
    def locations(self):
        return self.reads | self.writes

    def conflicts(self, other):
        return (any(aliases(a, b) for a in self.writes for b in other.locations)
                or any(aliases(a, b) for a in other.writes for b in self.locations))

    def covers(self, actual):
        def includes(a, b):
            return a[0] == b[0] and (a[1] is None or a[1] == b[1])
        return all(any(includes(a, b) for a in self.reads) for b in actual.reads) and all(
            any(includes(a, b) for a in self.writes) for b in actual.writes)


EMPTY = Footprint()
EFFECT_OPS = frozenset({'get_cell', 'put_cell', 'add_cell', 'alloc_cell', 'free_cell'})


def footprint(op, name=None):
    if op not in EFFECT_OPS:
        return EMPTY
    loc = cell_location(name)
    if op == 'get_cell':
        return Footprint(frozenset({loc}))
    if op in ('alloc_cell', 'free_cell'):
        # A global finite pool can interfere even for different cell names.
        locations = frozenset({loc, POOL})
    else:
        locations = frozenset({loc})
    return Footprint(locations, locations)


@dataclass(frozen=True)
class Fragment:
    cells: tuple[tuple[str, int], ...] = ()
    free: int | None = None
    vault: tuple[tuple[str, int, int | None], ...] = ()
    vault_free: int | None = None

    def __post_init__(self):
        if type(self.cells) is not tuple or any(type(pair) is not tuple or len(pair) != 2 for pair in self.cells):
            raise ValueError('cells must be an immutable tuple of pairs')
        if any(type(k) is not str or type(v) is not int for k, v in self.cells):
            raise ValueError('cells require string names and integer values')
        if len(dict(self.cells)) != len(self.cells):
            raise ValueError('duplicate cell names')
        if self.free is not None and (type(self.free) is not int or self.free < 0):
            raise ValueError('pool must be a nonnegative integer or absent')
        object.__setattr__(self, 'cells', tuple(sorted(self.cells)))
        if type(self.vault) is not tuple or any(type(e) is not tuple or len(e) != 3 or
                type(e[0]) is not str or not e[0] or type(e[1]) is not int or e[1] < 1 or
                (e[2] is not None and type(e[2]) is not int) for e in self.vault):
            raise ValueError('invalid protected store entry')
        if len({e[0] for e in self.vault}) != len(self.vault):
            raise ValueError('duplicate protected resource names')
        if self.vault_free is not None and (type(self.vault_free) is not int or self.vault_free < 0):
            raise ValueError('invalid protected pool')
        object.__setattr__(self, 'vault', tuple(sorted(self.vault)))

    @classmethod
    def world(cls, cells=None, capacity=0, vault_capacity=0, vault=()):
        cells = {} if cells is None else cells
        if type(cells) is not dict or type(capacity) is not int or capacity < len(cells):
            raise ValueError('capacity must be an integer at least the number of cells')
        if type(vault) is not tuple:
            raise ValueError('vault entries must be a tuple')
        # Validate entries before counting active allocations.
        part = cls(vault=vault)
        owned = sum(v is not None for _, _, v in part.vault)
        if type(vault_capacity) is not int or vault_capacity < owned:
            raise ValueError('protected capacity must cover active allocations')
        return cls(tuple(cells.items()), capacity - len(cells), part.vault, vault_capacity - owned)

    @property
    def capacity(self):
        if self.free is None:
            raise ValueError('not a full world: missing pool coordinate')
        return len(self.cells) + self.free

    @property
    def vault_capacity(self):
        if self.vault_free is None:
            raise ValueError('missing protected pool coordinate')
        return sum(v is not None for _, _, v in self.vault) + self.vault_free

    def join(self, other):
        if (dict(self.cells).keys() & dict(other.cells).keys() or self.free is not None and other.free is not None
                or {e[0] for e in self.vault} & {e[0] for e in other.vault}
                or self.vault_free is not None and other.vault_free is not None):
            raise ValueError('resource fragments overlap')
        return Fragment(self.cells + other.cells, self.free if self.free is not None else other.free,
                        self.vault + other.vault, self.vault_free if self.vault_free is not None else other.vault_free)

    def project(self, locations):
        if any(kind in ('cell', 'vault') and name is None for kind, name in locations):
            raise ValueError('cannot project wildcard locations')
        return Fragment(tuple((k, v) for k, v in self.cells if cell_location(k) in locations),
                        self.free if POOL in locations else None,
                        tuple(e for e in self.vault if vault_location(e[0]) in locations),
                        self.vault_free if VAULT_POOL in locations else None)

    def replace(self, locations, part):
        if part.project(locations) != part:
            raise ValueError('replacement writes outside its region')
        rest = Fragment(tuple((k, v) for k, v in self.cells if cell_location(k) not in locations),
                        None if POOL in locations else self.free,
                        tuple(e for e in self.vault if vault_location(e[0]) not in locations),
                        None if VAULT_POOL in locations else self.vault_free)
        return rest.join(part)


def execute(op, args, part):
    """Evaluate using ONLY the actual footprint projection, never the full world."""
    key = args[0].name
    cells = dict(part.cells)
    pool = part.free
    if op == 'get_cell':
        result = Outcome.success(cells[key]) if key in cells else Outcome.failure('missing')
    elif op in ('put_cell', 'add_cell'):
        if key not in cells:
            result = Outcome.failure('missing')
        else:
            cells[key] = args[1] if op == 'put_cell' else cells[key] + args[1]
            result = Outcome.success(cells[key])
    elif op == 'alloc_cell':
        if key in cells:
            result = Outcome.failure('exists')
        elif pool == 0:
            result = Outcome.failure('exhausted')
        else:
            cells[key] = args[1]
            pool -= 1
            result = Outcome.success(cells[key])
    elif op == 'free_cell':
        if key not in cells:
            result = Outcome.failure('missing')
        else:
            result = Outcome.success(cells.pop(key))
            pool += 1
    else:
        raise ValueError(f'not a shared effect: {op}')
    return (result,), Fragment(tuple(cells.items()), pool)
