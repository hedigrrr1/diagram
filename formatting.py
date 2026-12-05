"""Conservative, comment-preserving spacing for Diagram source files."""
from __future__ import annotations

import re

from core import DiagramError
from functional import Parser as FunctionalParser
from modules import split_imports
from syntax import Parser as GraphParser


def syntax_tree(source, suffix):
    if suffix == '.df':
        imports, body = split_imports(source)
        return imports, FunctionalParser(body).parse()
    if suffix == '.cat':
        imports, body = split_imports(source)
        return imports, GraphParser(body).parse()
    raise DiagramError('format expects a .df or .cat file')


def split_comment(line, suffix):
    quoted = escaped = False
    for index, char in enumerate(line):
        if quoted:
            if escaped:
                escaped = False
            elif char == '\\':
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif line.startswith('//', index) or (suffix == '.cat' and char == '#'):
            return line[:index], line[index:]
    return line, ''


def space_code(code, suffix):
    parts = re.split(r'("(?:[^"\\\n]|\\.)*")', code)
    for index in range(0, len(parts), 2):
        part = parts[index]
        part = re.sub(r'\s*,\s*', ', ', part)
        part = re.sub(r'\s*->\s*', ' -> ', part)
        part = re.sub(r'(?<![<>=!])=(?!=)', ' = ', part)
        part = re.sub(r'(?<!:):(?!:)', ': ', part)
        if suffix == '.df':
            part = re.sub(r'\s*\+\+\s*', ' ++ ', part)
            part = re.sub(r'(?<!\+)\s*\+\s*(?!\+)', ' + ', part)
            part = re.sub(r'(?<!\*)\*(?!\*)', ' * ', part)
            part = re.sub(r'(?<=[A-Za-z0-9_)])\s*-\s*(?=[A-Za-z0-9_(])', ' - ', part)
            part = re.sub(r'\s*([/%])\s*', r' \1 ', part)
            part = re.sub(r'\s*(&&|\|\|)\s*', r' \1 ', part)
        part = re.sub(r'\s+([,;)\]}])', r'\1', part)
        part = re.sub(r'([([{])\s+', r'\1', part)
        parts[index] = re.sub(r' {2,}', ' ', part)
    return ''.join(parts).strip()


def brace_delta(code):
    outside_strings = re.sub(r'"(?:[^"\\\n]|\\.)*"', '', code)
    return outside_strings.count('{') - outside_strings.count('}')


def format_source(source, suffix):
    original = syntax_tree(source, suffix)
    lines = []
    depth = 0
    for raw in source.splitlines():
        stripped = raw.strip()
        if not stripped:
            lines.append('')
            continue
        code, comment = split_comment(raw, suffix)
        if suffix == '.cat':
            indentation = '    ' * max(0, depth - int(code.strip().startswith('}')))
            depth += brace_delta(code)
        else:
            indentation = raw[:len(raw) - len(raw.lstrip())].expandtabs(4)
        formatted = space_code(code, suffix)
        if comment:
            formatted += ('  ' if formatted else '') + comment.rstrip()
        lines.append(indentation + formatted)
    result = '\n'.join(lines).rstrip() + '\n'
    if syntax_tree(result, suffix) != original:
        raise DiagramError('formatting changed parsed syntax; no output was written')
    return result
