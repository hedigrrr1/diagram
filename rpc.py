"""Versioned, typed scalar RPC with a durable duplicate-suppression inbox.

Only explicitly deployed pure bytecode is executable. Transport is for trusted
peers on loopback, not a sandbox, authentication protocol or general RPC server.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
import socket
import socketserver
import sqlite3
import struct
from types import MappingProxyType

from bytecode import Bytecode, OPS, scalar_type
from core import DiagramError

MAX_PACKET = 1024 * 1024
MAX_CODE = 4096
MAX_BOUNDARY = 64
MAX_BITS = 4096
MAX_TEXT = 16384
FORMAT = 'diagram.rpc.v1'
LABEL = re.compile(r'[A-Za-z0-9_.-]{1,128}\Z')
HEX = re.compile(r'[0-9a-f]{64}\Z')


class ProtocolError(DiagramError):
    pass


class BudgetError(DiagramError):
    pass


def label(s):
    if type(s) is not str or not LABEL.fullmatch(s):
        raise ProtocolError('invalid protocol identifier')
    return s


def fields(obj, names):
    if type(obj) is not dict or set(obj) != set(names.split()):
        raise ProtocolError('invalid protocol fields')


def dump(obj):
    try:
        raw = json.dumps(obj, sort_keys=True, separators=(',', ':'),
                         ensure_ascii=True, allow_nan=False).encode('ascii')
    except (ValueError, TypeError, RecursionError) as e:
        raise ProtocolError('invalid JSON payload') from e
    if len(raw) > MAX_PACKET:
        raise ProtocolError('packet too large')
    return raw


def load(raw):
    if type(raw) is not bytes or len(raw) > MAX_PACKET:
        raise ProtocolError('invalid packet size')
    def pairs(items):
        result = {}
        for k, v in items:
            if k in result:
                raise ProtocolError('duplicate JSON key')
            result[k] = v
        return result
    try:
        return json.loads(raw, object_pairs_hook=pairs)
    except (ValueError, UnicodeError, RecursionError) as e:
        raise ProtocolError('invalid packet JSON') from e


def bounded(value):
    t = scalar_type(value)
    if t is None:
        raise ProtocolError('RPC values must be scalars')
    if (t == 'Int' and value.bit_length() > MAX_BITS or
            t == 'Text' and len(value) > MAX_TEXT):
        raise BudgetError('scalar budget exceeded')
    return value


def admitted(bc):
    if type(bc) is not Bytecode:
        raise ProtocolError('expected bytecode deployment')
    bc.validate()
    if len(bc.code) > MAX_CODE or max(len(bc.domain), len(bc.codomain)) > MAX_BOUNDARY:
        raise BudgetError('deployment budget exceeded')
    for op, _, _, literal in bc.code:
        if op == 'const': bounded(literal)
    # The fingerprint must be serializable before deployment.
    bc.digest()
    return bc


def evaluate(bc, args):
    """Execute checked scalar instructions, bounding each intermediate value."""
    if tuple(map(scalar_type, args)) != bc.domain:
        raise ProtocolError('RPC argument type mismatch')
    regs = dict(enumerate(map(bounded, args)))
    nxt = len(regs)
    for op, src, types, literal in bc.code:
        xs = tuple(regs.pop(r) for r in src)
        if op == 'const': ys = (literal,)
        elif op == 'id': ys = xs
        elif op == 'copy': ys = xs * 2
        elif op == 'drop': ys = ()
        else: ys = OPS[op][2](*xs)
        if tuple(map(scalar_type, ys)) != types:
            raise ProtocolError('invalid primitive result')
        for y in ys:
            regs[nxt] = bounded(y)
            nxt += 1
    return [regs[r] for r in bc.outputs]


def request(client, call_id, service, bc, args):
    admitted(bc)
    if type(args) not in (list, tuple) or tuple(map(scalar_type, args)) != bc.domain:
        raise ProtocolError('RPC argument type mismatch')
    obj = {'format': FORMAT, 'client': label(client), 'id': label(call_id),
           'service': label(service), 'digest': bc.digest(),
           'args': list(map(bounded, args))}
    dump(obj)
    return obj


def validate_request(req):
    fields(req, 'format client id service digest args')
    if req['format'] != FORMAT:
        raise ProtocolError('unsupported RPC version')
    for key in ('client', 'id', 'service'): label(req[key])
    if type(req['digest']) is not str or not HEX.fullmatch(req['digest']):
        raise ProtocolError('invalid deployment digest')
    if type(req['args']) is not list or len(req['args']) > MAX_BOUNDARY:
        raise ProtocolError('invalid argument list')
    for x in req['args']: bounded(x)
    return dump(req)


def fingerprint(req):
    return hashlib.sha256(validate_request(req)).hexdigest()


def reply(req, status, payload):
    return {'format': FORMAT, 'client': req['client'], 'id': req['id'],
            'request': fingerprint(req), 'status': status, 'payload': payload}


def validate_reply(req, bc, obj):
    fields(obj, 'format client id request status payload')
    if (obj['format'] != FORMAT or obj['client'] != req['client'] or
            obj['id'] != req['id'] or obj['request'] != fingerprint(req)):
        raise ProtocolError('response does not match request')
    if obj['status'] == 'ok':
        if type(obj['payload']) is not list or tuple(map(scalar_type, obj['payload'])) != bc.codomain:
            raise ProtocolError('invalid RPC result type')
        for x in obj['payload']: bounded(x)
    elif obj['status'] in ('failed', 'rejected'):
        if obj['payload'] not in ('budget', 'unknown_service', 'digest_mismatch',
                                  'type_mismatch', 'id_conflict'):
            raise ProtocolError('invalid RPC error')
        if (obj['status'] == 'failed') != (obj['payload'] == 'budget'):
            raise ProtocolError('inconsistent RPC error status')
    else:
        raise ProtocolError('unknown RPC status')
    return obj


class Inbox:
    """One durable inbox per stable worker identity; no eviction of call IDs.

    SQLite transactions serialize duplicate detection, result computation and
    commit. A crash before commit leaves no record, and a lost reply after
    commit is resolved by retrying the identical request against this inbox.
    """
    def __init__(self, path, services):
        self.services = MappingProxyType({label(k): admitted(v) for k, v in services.items()})
        self.db = sqlite3.connect(str(path), timeout=5, isolation_level=None)
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS inbox ('
                        'client TEXT NOT NULL, id TEXT NOT NULL, '
                        'request BLOB NOT NULL, response BLOB NOT NULL, '
                        'PRIMARY KEY(client,id))')

    def close(self): self.db.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()

    def count(self):
        return self.db.execute('SELECT COUNT(*) FROM inbox').fetchone()[0]

    def handle(self, req):
        raw = validate_request(req)
        self.db.execute('BEGIN IMMEDIATE')
        try:
            row = self.db.execute('SELECT request,response FROM inbox WHERE client=? AND id=?',
                                  (req['client'], req['id'])).fetchone()
            if row is not None:
                result = (load(row[1]) if row[0] == raw else
                          reply(req, 'rejected', 'id_conflict'))
            else:
                bc = self.services.get(req['service'])
                if bc is None: result = reply(req, 'rejected', 'unknown_service')
                elif bc.digest() != req['digest']: result = reply(req, 'rejected', 'digest_mismatch')
                elif tuple(map(scalar_type, req['args'])) != bc.domain:
                    result = reply(req, 'rejected', 'type_mismatch')
                else:
                    try:
                        result = reply(req, 'ok', evaluate(bc, req['args']))
                        encoded = dump(result)
                    except (BudgetError, ProtocolError):
                        result = reply(req, 'failed', 'budget')
                        encoded = dump(result)
                    self.db.execute('INSERT INTO inbox VALUES(?,?,?,?)',
                                    (req['client'], req['id'], raw, encoded))
            self.db.execute('COMMIT')
            return result
        except BaseException:
            self.db.execute('ROLLBACK')
            raise


class TransportError(DiagramError):
    """The caller cannot establish whether the remote request committed."""


def _read(sock, n):
    chunks = bytearray()
    while len(chunks) < n:
        part = sock.recv(n - len(chunks))
        if not part: raise TransportError('peer closed connection')
        chunks.extend(part)
    return bytes(chunks)


def receive(sock):
    n, = struct.unpack('!I', _read(sock, 4))
    if not 0 < n <= MAX_PACKET: raise ProtocolError('invalid frame length')
    return load(_read(sock, n))


def send(sock, obj):
    raw = dump(obj)
    sock.sendall(struct.pack('!I', len(raw)) + raw)


class _Handler(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.settimeout(self.server.io_timeout)
        try:
            req = receive(self.request)
            result = self.server.inbox.handle(req)
            send(self.request, result)
        except (OSError, DiagramError, sqlite3.Error):
            # Malformed frames and unavailable storage are not commitments.
            # An unavailable response remains ambiguous at the caller.
            return


class Worker(socketserver.TCPServer):
    allow_reuse_address = True
    def __init__(self, port, inbox, io_timeout=3):
        # Only a loopback interface is supported by this experimental transport.
        if type(port) is not int or not 0 <= port <= 65535:
            raise ProtocolError('invalid worker port')
        self.inbox = inbox
        self.io_timeout = io_timeout
        super().__init__(('127.0.0.1', port), _Handler)


def tcp_exchange(port, req, timeout=2):
    if type(port) is not int or not 0 < port <= 65535:
        raise ProtocolError('invalid worker port')
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=timeout) as s:
            s.settimeout(timeout)
            send(s, req)
            return receive(s)
    except (OSError, TransportError) as e:
        raise TransportError('RPC reply unavailable') from e


@dataclass(frozen=True)
class Result:
    status: str
    payload: object
    attempts: int
    def data(self): return {'status': self.status, 'payload': self.payload, 'attempts': self.attempts}


def call(exchange, req, bc, attempts=3):
    """Retry identical packets only; exhaustion reports unknown, not failure."""
    if type(attempts) is not int or not 1 <= attempts <= 100:
        raise ProtocolError('invalid retry budget')
    admitted(bc)
    validate_request(req)
    if req['digest'] != bc.digest() or tuple(map(scalar_type, req['args'])) != bc.domain:
        raise ProtocolError('request does not match local deployment')
    for i in range(1, attempts+1):
        try:
            obj = validate_reply(req, bc, exchange(req))
        except TransportError:
            continue
        return Result(obj['status'], obj['payload'], i)
    return Result('unknown', None, attempts)


class FaultLink:
    """Finite deterministic fault script for tests; after it ends, deliver normally."""
    def __init__(self, inbox, script=()):
        self.inbox = inbox
        self.script = iter(script)
        self.events = []

    def __call__(self, req):
        action = next(self.script, 'deliver')
        self.events.append(action)
        if action == 'drop_request': raise TransportError('request lost')
        if action not in ('deliver', 'drop_reply', 'duplicate'):
            raise ProtocolError('unknown fault action')
        result = self.inbox.handle(req)
        if action == 'drop_reply': raise TransportError('reply lost after commit')
        if action == 'duplicate' and self.inbox.handle(req) != result:
            raise ProtocolError('duplicate response diverged')
        return result
