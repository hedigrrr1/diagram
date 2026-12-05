"""Scalar operations whose semantics must not depend on Python's decimal limit."""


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
