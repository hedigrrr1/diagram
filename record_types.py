"""Structural record types and immutable values for the functional frontend."""
from dataclasses import dataclass

from core import DiagramError


@dataclass(frozen=True)
class RecordType:
    fields: tuple
    tail: object = None  # A fresh inference variable for the remaining fields.

    def map_types(self, transform):
        fields = [(k, transform(t)) for k, t in self.fields]
        tail = transform(self.tail) if self.tail is not None else None
        # Substitution can expose more fields on an open row.
        if isinstance(tail, RecordType):
            fields.extend(tail.fields)
            tail = tail.tail
        return record_type(fields, tail)


def record_type(fields, tail=None):
    fields = tuple(sorted(fields, key=lambda item: item[0]))
    if len({k for k, _ in fields}) != len(fields):
        raise DiagramError("duplicate label in record type")
    return RecordType(fields, tail)


@dataclass(frozen=True)
class Record:
    fields: tuple

    def get(self, label):
        for key, value in self.fields:
            if key == label:
                return value
        raise DiagramError(f"record has no field {label}")

    def updated(self, changes):
        current = dict(self.fields)
        for key, val in changes:
            if key not in current:
                raise DiagramError(f"record has no field {key}")
            current[key] = val
        return Record(tuple(current.items()))
