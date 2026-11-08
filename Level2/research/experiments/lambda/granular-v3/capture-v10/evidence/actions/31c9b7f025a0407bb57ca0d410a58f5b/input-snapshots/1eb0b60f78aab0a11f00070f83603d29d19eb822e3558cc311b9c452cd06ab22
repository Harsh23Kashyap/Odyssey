"""Conservative parser for pinned DataFusion/Arrow Debug property strings.

Only five source-proven HashMap/HashSet fields have their entry order ignored.
Every other order and literal token is retained, including IndexSet.exprs.
This is a comparison representation; it never replaces raw evidence.
"""
import hashlib
import json
import re

NORMALIZATION_VERSION = 'rust-debug-pinned-unordered-v1'
UNORDERED_FIELDS = {
    ('EquivalenceGroup', 'map'): 'map',
    ('OrderingEquivalenceCache', 'leading_map'): 'map',
    ('LexOrdering', 'set'): 'set',
    ('Schema', 'metadata'): 'map',
    ('Field', 'metadata'): 'map',
}
MAX_TEXT_BYTES = 1024 * 1024
MAX_DEPTH = 128
MAX_TOKENS = 200000
_IDENT = re.compile(r'[A-Za-z_][A-Za-z_0-9]*(?:::[A-Za-z_][A-Za-z_0-9]*)*')
_NUMBER = re.compile(r'[+-]?(?:0x[0-9a-fA-F]+|[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)')
_HEX = frozenset('0123456789abcdefABCDEF')


class DebugSyntaxError(ValueError):
    pass


def _tokens(text):
    if not isinstance(text, str) or not text or len(text.encode('utf-8')) > MAX_TEXT_BYTES:
        raise DebugSyntaxError('missing/oversized Debug text')
    result = []
    i = 0
    while i < len(text):
        if text[i].isspace():
            i += 1
            continue
        start = i
        if text[i] in '\"\'' or text[i] == 'b' and i + 1 < len(text) and text[i + 1] in '\"\'':
            if text[i] == 'b':
                i += 1
            quote = text[i]
            i += 1
            characters = 0
            while i < len(text) and text[i] != quote:
                if text[i] == '\\':
                    i += 1
                    if i >= len(text):
                        raise DebugSyntaxError('truncated escape')
                    escape = text[i]
                    i += 1
                    if escape in '\\\"\'nrt0':
                        pass
                    elif escape == 'x':
                        if len(text[i:i + 2]) != 2 or any(c not in _HEX for c in text[i:i + 2]):
                            raise DebugSyntaxError('invalid hex escape')
                        i += 2
                    elif escape == 'u':
                        if i >= len(text) or text[i] != '{':
                            raise DebugSyntaxError('invalid Unicode escape')
                        end = text.find('}', i + 1)
                        digits = text[i + 1:end] if end >= 0 else ''
                        if not 1 <= len(digits) <= 6 or any(c not in _HEX for c in digits):
                            raise DebugSyntaxError('invalid Unicode escape')
                        value = int(digits, 16)
                        if value > 0x10ffff or 0xd800 <= value <= 0xdfff:
                            raise DebugSyntaxError('invalid Unicode scalar')
                        i = end + 1
                    else:
                        raise DebugSyntaxError('unsupported escape')
                else:
                    if ord(text[i]) < 32:
                        raise DebugSyntaxError('unescaped control character')
                    i += 1
                characters += 1
            if i >= len(text) or quote == "'" and characters != 1:
                raise DebugSyntaxError('unterminated string or invalid character literal')
            i += 1
            result.append(('literal', text[start:i]))
        elif text[i] in '{}[](),:':
            result.append((text[i], text[i]))
            i += 1
        else:
            match = _IDENT.match(text, i) or _NUMBER.match(text, i)
            if not match:
                raise DebugSyntaxError(f'unsupported token at byte/character offset {i}')
            token = match.group()
            result.append(('identifier' if _IDENT.fullmatch(token) else 'number', token))
            i = match.end()
        if len(result) > MAX_TOKENS:
            raise DebugSyntaxError('Debug token limit')
    return result


class _Parser:
    def __init__(self, text):
        self.tokens = _tokens(text)
        self.index = 0

    def peek(self):
        return self.tokens[self.index][0] if self.index < len(self.tokens) else None

    def take(self, kind=None):
        if self.index == len(self.tokens) or kind is not None and self.peek() != kind:
            raise DebugSyntaxError('unexpected token or end of Debug text')
        token = self.tokens[self.index]
        self.index += 1
        return token

    def sequence(self, close, depth, named=False):
        entries = []
        if self.peek() == close:
            self.take(close)
            return entries
        while True:
            if named:
                key = self.take('identifier')[1]
                if '::' in key:
                    raise DebugSyntaxError('invalid struct field')
                self.take(':')
                entries.append((key, self.value(depth + 1)))
            else:
                entries.append(self.value(depth + 1))
            if self.peek() == close:
                self.take(close)
                return entries
            self.take(',')
            if self.peek() == close:
                self.take(close)
                return entries

    def braces(self, depth):
        self.take('{')
        if self.peek() == '}':
            self.take('}')
            return ('brace-empty',)
        entries = []
        kind = None
        while True:
            key = self.value(depth + 1)
            keyed = self.peek() == ':'
            current = 'brace-map' if keyed else 'brace-sequence'
            if kind is not None and current != kind:
                raise DebugSyntaxError('mixed keyed/unkeyed brace entries')
            kind = current
            if keyed:
                self.take(':')
                entries.append((key, self.value(depth + 1)))
            else:
                entries.append(key)
            if self.peek() == '}':
                self.take('}')
                return (kind, tuple(entries))
            self.take(',')
            if self.peek() == '}':
                self.take('}')
                return (kind, tuple(entries))

    def value(self, depth=0):
        if depth > MAX_DEPTH:
            raise DebugSyntaxError('Debug nesting limit')
        kind = self.peek()
        if kind == '{':
            return self.braces(depth)
        if kind in ('[', '('):
            self.take()
            return ('list' if kind == '[' else 'tuple', tuple(self.sequence(']' if kind == '[' else ')', depth)))
        token_kind, token = self.take()
        if token_kind not in ('identifier', 'number', 'literal'):
            raise DebugSyntaxError('expected Debug value')
        if token_kind == 'identifier' and self.peek() == '{':
            self.take('{')
            fields = self.sequence('}', depth, named=True)
            if len({name for name, value in fields}) != len(fields):
                raise DebugSyntaxError('duplicate struct field')
            return ('struct', token, tuple(fields))
        if token_kind == 'identifier' and self.peek() == '(':
            self.take('(')
            return ('call', token, tuple(self.sequence(')', depth)))
        return ('atom', token_kind, token)


def _encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def _normalize(value, role=None):
    tag = value[0]
    if role is not None:
        expected = 'brace-map' if role == 'map' else 'brace-sequence'
        if tag == 'brace-empty':
            return ('unordered-' + role, ())
        if tag != expected:
            raise DebugSyntaxError('allowlisted collection has unexpected Debug shape')
        entries = [(_normalize(k), _normalize(v)) for k, v in value[1]] if role == 'map' else [_normalize(v) for v in value[1]]
        keys = [_encoded(item[0] if role == 'map' else item) for item in entries]
        if len(set(keys)) != len(keys):
            raise DebugSyntaxError('duplicate key/member in allowlisted hash collection')
        return ('unordered-' + role, tuple(sorted(entries, key=_encoded)))
    if tag == 'struct':
        return (tag, value[1], tuple((name, _normalize(child, UNORDERED_FIELDS.get((value[1], name)))) for name, child in value[2]))
    if tag == 'call':
        return (tag, value[1], tuple(_normalize(child) for child in value[2]))
    if tag in ('list', 'tuple', 'brace-sequence'):
        return (tag, tuple(_normalize(child) for child in value[1]))
    if tag == 'brace-map':
        return (tag, tuple((_normalize(k), _normalize(v)) for k, v in value[1]))
    return value


def normalize_debug(text, expected_root=None):
    """Return an exact tagged tree, changing only allowlisted iteration order."""
    parser = _Parser(text)
    parsed = parser.value()
    if parser.peek() is not None:
        raise DebugSyntaxError('trailing unparsed Debug text')
    if expected_root is not None and (parsed[0] != 'struct' or parsed[1] != expected_root):
        raise DebugSyntaxError('unexpected Debug root type')
    return _normalize(parsed)


def normalized_sha256(value):
    return hashlib.sha256(_encoded(value).encode('utf-8')).hexdigest()
