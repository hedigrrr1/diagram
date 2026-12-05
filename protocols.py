"""Finite linear protocol descriptors and closed-world scheduling analysis.

The descriptor is the exact word consumed by TS_OPEN_PROTOCOL; its dual is
consumed by TS_ACCEPT_PROTOCOL. This module does not execute kernel syscalls.
"""
import argparse
from dataclasses import dataclass
import heapq
import json
from pathlib import Path

MAX_STEPS = 8
TAGS = ('!Word', '!Bool', '?Word', '?Bool')


@dataclass(frozen=True)
class Protocol:
    """Actions are written from the endpoint's local perspective."""
    steps: tuple[str, ...]

    def __post_init__(self):
        if type(self.steps) is not tuple or not 1 <= len(self.steps) <= MAX_STEPS:
            raise ValueError('a protocol must contain one to eight actions')
        if any(type(step) is not str or step not in TAGS for step in self.steps):
            raise ValueError('expected !Word, !Bool, ?Word or ?Bool')

    def encode(self) -> int:
        return len(self.steps) | sum(TAGS.index(step) << (4 + 2*i)
                                     for i, step in enumerate(self.steps))

    @classmethod
    def decode(cls, code: int):
        if type(code) is not int or not 0 <= code < 1 << 64:
            raise ValueError('expected an unsigned 64-bit protocol word')
        n = code & 15
        if not 1 <= n <= MAX_STEPS or code >> (4 + 2*n):
            raise ValueError('noncanonical protocol word')
        return cls(tuple(TAGS[(code >> (4 + 2*i)) & 3] for i in range(n)))

    def dual(self):
        return Protocol(tuple(TAGS[TAGS.index(step) ^ 2] for step in self.steps))


def parse_plan(data):
    """Validate named participants, session declarations and exact projections.

    Local scripts contain [session name, local action] pairs. Sessions are
    already established; each must appear exactly once per step at each end.
    A plan can describe abstract topologies not admitted by the kernel.
    """
    if not isinstance(data, dict) or set(data) != {'sessions', 'processes'}:
        raise ValueError('expected sessions and processes objects')
    sessions, scripts = data['sessions'], data['processes']
    if not isinstance(sessions, dict) or not isinstance(scripts, dict):
        raise ValueError('sessions and processes must be objects')
    if any(type(name) is not str or not name for name in (*sessions, *scripts)):
        raise ValueError('names must be nonempty strings')
    protocols = {}
    for name, row in sessions.items():
        if not isinstance(row, dict) or set(row) != {'client', 'server', 'protocol'}:
            raise ValueError(f'{name}: expected client, server and protocol')
        a, b, steps = row['client'], row['server'], row['protocol']
        if not isinstance(a, str) or not isinstance(b, str) or a == b or a not in scripts or b not in scripts:
            raise ValueError(f'{name}: invalid endpoints')
        if not isinstance(steps, list):
            raise ValueError(f'{name}: protocol must be a list')
        protocols[name] = (a, b, Protocol(tuple(steps)))
    events, edges, by_session = {}, [], {}
    for actor, script in scripts.items():
        if not isinstance(script, list):
            raise ValueError(f'{actor}: script must be a list')
        counts = {name: 0 for name, (a, b, _) in protocols.items() if actor in (a, b)}
        for i, call in enumerate(script):
            if not isinstance(call, list) or len(call) != 2 or type(call[0]) is not str or call[0] not in counts:
                raise ValueError(f'{actor}: invalid session action at {i}')
            name, action = call
            a, b, proto = protocols[name]
            local = proto if actor == a else proto.dual()
            k = counts[name]
            if k >= len(local.steps) or action != local.steps[k]:
                raise ValueError(f'{actor}: {name} action {k} does not match its projection')
            counts[name] += 1
            event = (actor, i)
            events[event] = {'actor': actor, 'index': i, 'session': name, 'step': k, 'action': action}
            by_session[name, k, actor] = event
            if i:
                edges.append(((actor, i-1), event))
        if any(count != len(protocols[name][2].steps) for name, count in counts.items()):
            raise ValueError(f'{actor}: incomplete protocol projection')
    for name, (a, b, proto) in protocols.items():
        previous_receive = None
        for k, action in enumerate(proto.steps):
            sender, receiver = (a, b) if action[0] == '!' else (b, a)
            send, receive = by_session[name, k, sender], by_session[name, k, receiver]
            edges.append((send, receive))
            if previous_receive is not None:
                edges.append((previous_receive, send))
            previous_receive = receive
    return protocols, events, edges


def analyze_plan(data):
    """Return a complete legal schedule, or a maximal prefix and cycle.

    A send is scheduled only when the session has no buffered message; a
    receive is scheduled only after its send. The analysis concerns successful
    completions, not speculative syscall attempts, cancellation or exit.
    """
    protocols, events, edges = parse_plan(data)
    before = {e: set() for e in events}
    after = {e: set() for e in events}
    for u, v in edges:
        before[v].add(u)
        after[u].add(v)
    ready = [e for e in events if not before[e]]
    heapq.heapify(ready)
    remaining = set(events)
    schedule = []
    while ready:
        e = heapq.heappop(ready)
        remaining.remove(e)
        schedule.append(events[e])
        for v in after[e]:
            before[v].remove(e)
            if not before[v]:
                heapq.heappush(ready, v)
    result = {'status': 'complete' if not remaining else 'deadlock',
              'descriptors': {name: {'client': p.encode(), 'server': p.dual().encode()}
                              for name, (_, _, p) in protocols.items()},
              'schedule': schedule}
    if remaining:
        # Every residual vertex has a residual predecessor. Following these
        # edges must revisit a vertex; reverse the resulting directed cycle.
        path, seen = [], {}
        e = min(remaining)
        while e not in seen:
            seen[e] = len(path)
            path.append(e)
            e = min(before[e])
        cycle = list(reversed(path[seen[e]:] + [e]))
        result['cycle'] = [events[v] for v in cycle]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('plan', type=Path)
    args = parser.parse_args()
    try:
        report = analyze_plan(json.loads(args.plan.read_text(encoding='utf-8')))
    except (OSError, ValueError) as exc:
        parser.exit(2, f'protocols: {exc}\n')
    print(json.dumps(report, indent=2))
    return 0 if report['status'] == 'complete' else 1


if __name__ == '__main__':
    raise SystemExit(main())
