"""Scalar operations whose semantics must not depend on Python's decimal limit."""
import json
import uuid


def decimal_text(value):
    """Exact signed decimal encoding, without changing interpreter-wide settings.

    Only small (at most nine digit) chunks are passed to str/format. This is a
    value-level operation; JSON transport may still impose separate limits.
    """
    if type(value) is not int:
        raise TypeError('expected an integer')
    if value == 0:
        return '0'
    negative = value < 0
    value = abs(value)
    parts = []
    while value:
        value, remainder = divmod(value, 10**9)
        parts.append(remainder)
    return ('-' if negative else '') + str(parts[-1]) + ''.join(
        f'{part:09d}' for part in reversed(parts[:-1]))


def decimal_int(text):
    """Exact parse of a signed decimal literal of any length (JSON parse_int)."""
    if len(text) < 4000:
        return int(text)
    negative = text.startswith('-')
    digits = text.lstrip('+-')
    value = 0
    for start in range(0, len(digits), 9):
        chunk = digits[start:start + 9]
        value = value * 10 ** len(chunk) + int(chunk)
    return -value if negative else value


def exact_json(value, **options):
    """json.dumps that writes Diagram integers of any size exactly.

    Int is the mathematical integers, so output must not stop at Python's
    4300-digit conversion limit. Large integers are written by decimal_text
    and spliced in; nothing interpreter-wide is changed.
    """
    try:
        return json.dumps(value, **options)
    except ValueError as error:
        if 'integer string conversion' not in str(error):
            raise
    default = options.get('default')
    marker = uuid.uuid4().hex
    large = {}

    def walk(x):
        if type(x) is int and x.bit_length() > 8000:
            key = f'{marker}:{len(large)}'
            large[key] = decimal_text(x)
            return key
        if type(x) in (list, tuple):
            return [walk(item) for item in x]
        if type(x) is dict:
            return {key: walk(item) for key, item in x.items()}
        if x is None or type(x) in (str, int, bool, float) or default is None:
            return x
        return walk(default(x))

    text = json.dumps(walk(value), **options)
    for key, digits in large.items():
        text = text.replace(json.dumps(key), digits)
    return text
