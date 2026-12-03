"""Linear, generation-indexed permissions for a separate protected store.

All constructors are trusted Python-side representations. Source programs may
only obtain authority through the typed primitives below. This is an in-machine
permission calculus, not a cryptographic token format or a host sandbox.
"""
from __future__ import annotations
from dataclasses import dataclass
from fractions import Fraction
from effects import Footprint, EMPTY, Fragment, Outcome, VAULT_POOL, vault_location


@dataclass(frozen=True, order=True)
class Share:
    name: str
    generation: int
    amount: Fraction

    def __post_init__(self):
        if (type(self.name) is not str or not self.name or type(self.generation) is not int
                or self.generation < 1 or type(self.amount) is not Fraction
                or not 0 < self.amount <= 1):
            raise ValueError('invalid fractional right')

    @property
    def key(self):
        return self.name, self.generation


@dataclass(frozen=True)
class Rights:
    shares: tuple[Share, ...] = ()

    def __post_init__(self):
        if type(self.shares) is not tuple or any(type(s) is not Share for s in self.shares):
            raise ValueError('rights require an immutable tuple of shares')
        if len({s.key for s in self.shares}) != len(self.shares):
            raise ValueError('duplicate right in bundle')
        object.__setattr__(self, 'shares', tuple(sorted(self.shares)))

    @classmethod
    def from_totals(cls, totals):
        return cls(tuple(Share(n, g, q) for (n, g), q in totals.items() if q))

    @classmethod
    def full(cls, name, generation):
        return cls((Share(name, generation, Fraction(1)),))

    def totals(self):
        return {s.key: s.amount for s in self.shares}

    def join(self, other):
        totals = self.totals()
        for key, q in other.totals().items():
            totals[key] = totals.get(key, Fraction(0)) + q
        return Rights.from_totals(totals)

    def split(self, ratio=Fraction(1, 2)):
        if type(ratio) is not Fraction or not 0 < ratio < 1:
            raise ValueError('split ratio must be strictly between zero and one')
        return (Rights(tuple(Share(s.name, s.generation, s.amount * ratio) for s in self.shares)),
                Rights(tuple(Share(s.name, s.generation, s.amount * (1 - ratio)) for s in self.shares)))

    def partition(self, name):
        return (Rights(tuple(s for s in self.shares if s.name == name)),
                Rights(tuple(s for s in self.shares if s.name != name)))

    def without(self, key):
        return Rights(tuple(s for s in self.shares if s.key != key))


@dataclass(frozen=True)
class Authority:
    keys: tuple[tuple[str, int], ...] = ()

    def __post_init__(self):
        if type(self.keys) is not tuple or any(type(k) is not tuple or len(k) != 2 or
                type(k[0]) is not str or not k[0] or type(k[1]) is not int or k[1] < 1 for k in self.keys):
            raise ValueError('invalid revocation authority')
        if len(set(self.keys)) != len(self.keys):
            raise ValueError('duplicated authority')
        object.__setattr__(self, 'keys', tuple(sorted(self.keys)))

    def join(self, other):
        return Authority(self.keys + other.keys)

    def partition(self, name):
        return (Authority(tuple(k for k in self.keys if k[0] == name)),
                Authority(tuple(k for k in self.keys if k[0] != name)))

    def without(self, key):
        return Authority(tuple(k for k in self.keys if k != key))


SIGNATURES = {
    'cap_empty': ((), ('Rights',)),
    'auth_empty': ((), ('Authority',)),
    'cap_split': (('Rights',), ('Rights', 'Rights')),
    'cap_split_ratio': (('Rights', 'Int', 'Int'), ('Rights', 'Rights', 'Outcome')),
    'cap_join': (('Rights', 'Rights'), ('Rights',)),
    'cap_partition': (('Rights', 'Text'), ('Rights', 'Rights')),
    'auth_join': (('Authority', 'Authority'), ('Authority',)),
    'auth_partition': (('Authority', 'Text'), ('Authority', 'Authority')),
    'cap_alloc': (('Text', 'Int'), ('Rights', 'Authority', 'Outcome')),
    'cap_read': (('Rights', 'Text'), ('Rights', 'Outcome')),
    'cap_write': (('Rights', 'Text', 'Int'), ('Rights', 'Outcome')),
    'cap_release': (('Rights', 'Authority', 'Text'), ('Rights', 'Authority', 'Outcome')),
    'cap_revoke': (('Authority', 'Text'), ('Authority', 'Rights', 'Outcome')),
    'cap_retire': (('Rights',), ('Rights',)),
}
STATEFUL = frozenset({'cap_alloc', 'cap_read', 'cap_write', 'cap_release', 'cap_revoke', 'cap_retire'})
NAME_ARG = {'cap_alloc': 0, 'cap_read': 1, 'cap_write': 1, 'cap_release': 2, 'cap_revoke': 1}


def footprint(op, args, actual=False):
    if op not in STATEFUL:
        return EMPTY
    if op == 'cap_retire':
        names = {s.name for s in args[0].shares} if actual else {None}
        return Footprint(frozenset(vault_location(n) for n in names))
    name = args[NAME_ARG[op]]
    loc = vault_location(name if type(name) is str else None)
    if op == 'cap_read':
        return Footprint(frozenset({loc}))
    locs = frozenset({loc, VAULT_POOL}) if op in ('cap_alloc', 'cap_release') else frozenset({loc})
    return Footprint(locs, locs)


def execute(op, args, part=Fragment()):
    """Only the supplied footprint projection is available to a stateful op."""
    if op == 'cap_empty': return (Rights(),), part
    if op == 'auth_empty': return (Authority(),), part
    if op == 'cap_split': return args[0].split(), part
    if op == 'cap_split_ratio':
        r, num, den = args
        if not 0 < num < den: return (r, Rights(), Outcome.failure('invalid_ratio')), part
        return (*r.split(Fraction(num, den)), Outcome.success()), part
    if op in ('cap_join', 'auth_join'): return (args[0].join(args[1]),), part
    if op in ('cap_partition', 'auth_partition'): return args[0].partition(args[1]), part
    entries = {n: (g, v) for n, g, v in part.vault}
    free = part.vault_free
    if op == 'cap_retire':
        rights, = args
        return (Rights(tuple(s for s in rights.shares if s.name in entries and
                             entries[s.name][0] == s.generation and entries[s.name][1] is not None)),), part
    name = args[NAME_ARG[op]]
    generation, value = entries.get(name, (0, None))
    key = name, generation
    active = value is not None
    fail = Outcome.failure
    ok = Outcome.success
    if op == 'cap_alloc':
        if not name: return (Rights(), Authority(), fail('invalid_name')), part
        if active: return (Rights(), Authority(), fail('exists')), part
        if free == 0: return (Rights(), Authority(), fail('exhausted')), part
        generation += 1
        entries[name] = (generation, args[1]); free -= 1
        outs = Rights.full(name, generation), Authority(((name, generation),)), ok(args[1])
    elif op == 'cap_revoke':
        auth = args[0]
        if not active or key not in auth.keys: return (auth, Rights(), fail('denied')), part
        new = name, generation + 1
        entries[name] = (new[1], value)
        outs = auth.without(key).join(Authority((new,))), Rights.full(*new), ok(value)
    else:
        rights = args[0]
        q = rights.totals().get(key, Fraction(0)) if active else Fraction(0)
        denied = 'stale' if any(s.name == name and (s.generation != generation or not active) for s in rights.shares) else 'denied'
        if op == 'cap_read':
            return (rights, ok(value) if q > 0 else fail(denied)), part
        if op == 'cap_write':
            if q != 1: return (rights, fail(denied if q == 0 else 'denied')), part
            entries[name] = (generation, args[2]); outs = rights, ok(args[2])
        elif op == 'cap_release':
            auth = args[1]
            if q != 1 or key not in auth.keys:
                return (rights, auth, fail(denied if q == 0 else 'denied')), part
            entries[name] = (generation, None); free += 1
            outs = rights.without(key), auth.without(key), ok(value)
        else:
            raise ValueError(f'unknown capability operation {op}')
    return outs, Fragment(part.cells, part.free, tuple((n, g, v) for n, (g, v) in entries.items()), free)


def check_ledger(values, world):
    """Global accounting, including stale (revoked or released) generations."""
    entries = {n: (g, v) for n, g, v in world.vault}
    active = {(n, g) for n, (g, v) in entries.items() if v is not None}
    totals = {}; authorities = []
    for val in values:
        if type(val) is Rights:
            for s in val.shares:
                if s.name not in entries or s.generation > entries[s.name][0]:
                    raise ValueError('right for unknown resource generation')
                totals[s.key] = totals.get(s.key, Fraction(0)) + s.amount
        elif type(val) is Authority:
            authorities.extend(val.keys)
    if any(q > 1 for q in totals.values()):
        raise ValueError('fractional ownership exceeds one')
    if any(totals.get(k) != 1 for k in active):
        raise ValueError('live ownership is not conserved')
    if len(set(authorities)) != len(authorities) or set(authorities) != active:
        raise ValueError('revocation authority is not conserved')
