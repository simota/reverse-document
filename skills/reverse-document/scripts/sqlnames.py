"""SQL identifier spelling shared by extraction, inventory and citation checks.

Qualification is structural: ``sales.orders`` and ``"sales.orders"`` are
different names. Unquoted components compare without case; quoted case is
preserved conservatively because the extractor does not know the SQL dialect.
No default schema or search path is inferred here.
"""
import re


BARE = r"[^\W\d][\w$]*"
PART = rf'(?:{BARE}|"(?:[^"\x00]|"")+"|`(?:[^`\x00]|``)+`|\[(?:[^\]\x00]|\]\])+\])'
NAME = rf"{PART}(?:\s*\.\s*{PART})*"
TOKEN = re.compile(PART)
FULL = re.compile(NAME)
CREATE_PREFIX = r"\bCREATE\s+(?:TEMP(?:ORARY)?\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(" + NAME + ")"
CREATE_NAME = re.compile(CREATE_PREFIX + r"(?![\w$.\"`\[\]])", re.I)
CREATE = re.compile(CREATE_PREFIX + r"\s*\(", re.I)


def components(value):
    """Return (decoded spelling, quoted) components, or None for a non-name."""
    if not isinstance(value, str) or not FULL.fullmatch(value.strip()):
        return None
    parts = []
    for match in TOKEN.finditer(value):
        token = match.group()
        quoted = token[0] in '\"`['
        if quoted:
            close = "]" if token[0] == "[" else token[0]
            token = token[1:-1].replace(close + close, close)
        parts.append((token, quoted))
    return parts


def encode(value):
    """Unambiguous spelling of one component, quoting only when necessary."""
    if re.fullmatch(BARE, value) and value == value.lower():
        return value
    return '"' + value.replace('"', '""') + '"'


def display(value):
    """Keep ordinary legacy names; retain quotes that carry identity."""
    parts = components(value)
    if parts is None:
        return value
    return ".".join(encode(text) if quoted else text for text, quoted in parts)


def key(value):
    parts = components(value)
    if parts is None:
        return str(value).lower()
    return ".".join(encode(text if quoted else text.lower()) for text, quoted in parts)


def mentions(text, name, *, first_line_only=False):
    """Match a complete qualified name, allowing the original quote style."""
    wanted = components(name)
    if wanted is None:
        return False
    identity = key(name)
    line_end = text.find("\n")
    for match in FULL.finditer(text):
        if first_line_only and line_end >= 0 and match.start() > line_end:
            break
        if key(match.group()) == identity:
            return True
    return False
