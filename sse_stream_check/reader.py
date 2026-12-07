"""Decode and interpret saved event streams."""
import re
from typing import List, NamedTuple, Optional, Tuple

BOM = b"\xef\xbb\xbf"
KNOWN = ("event", "data", "id", "retry")
VARIANTS = ("lf-split-keeps-cr", "keeps-last-event", "case-folds-names", "bom-kept", "empty-events-skipped")


class Event(NamedTuple):
    type: str
    data: str
    id: str
    line: int


class Note(NamedTuple):
    line: int
    kind: str
    text: str
    event: int


class Decoded(NamedTuple):
    text: Optional[str]
    bom: bool
    bad_offset: int


class Parsed(NamedTuple):
    events: List[Event]
    notes: List[Note]
    crlf: int
    lf: int
    cr: int
    lines: int
    tail: str
    pending: bool
    last_id: str
    last_retry: Optional[str]


def fold(name: str) -> str:
    return ''.join(chr(ord(c) + 32) if 'A' <= c <= 'Z' else c for c in name)


def decode(data: bytes, keep_bom: bool = False) -> Decoded:
    bom = data.startswith(BOM)
    offset = 3 if bom and not keep_bom else 0
    try:
        return Decoded(data[offset:].decode('utf-8'), bom, -1)
    except UnicodeDecodeError as error:
        return Decoded(None, bom, offset + error.start)


def split(text: str, lf_only: bool = False) -> Tuple[List[str], List[str], str]:
    lines = []  # type: List[str]
    endings = []  # type: List[str]
    start = 0
    for match in re.finditer(r'\n' if lf_only else r'\r\n|\r|\n', text):
        lines.append(text[start:match.start()])
        endings.append(match.group())
        start = match.end()
    return lines, endings, text[start:]


def parse(text: str, variant: str = '') -> Parsed:
    if variant and variant not in VARIANTS:
        raise ValueError('unknown variant: ' + variant)
    lines, endings, tail = split(text, variant == 'lf-split-keeps-cr')
    if variant == 'keeps-last-event' and tail:
        lines.append(tail)
        tail = ''
    events = []  # type: List[Event]
    notes = []  # type: List[Note]
    data = event_type = id_buf = last_id = ''
    retry = None  # type: Optional[str]
    for n, line in enumerate(lines, 1):
        if line == '':
            last_id = id_buf
            if not data:
                if event_type:
                    notes.append(Note(n, 'type-reset', event_type, 0))
                event_type = ''
                continue
            value = data[:-1]
            if not (variant == 'empty-events-skipped' and value == ''):
                events.append(Event(event_type or 'message', value, last_id, n))
                notes.append(Note(n, 'dispatch', '', len(events)))
            data = event_type = ''
            continue
        if line.startswith(':'):
            continue
        name, sep, value = line.partition(':')
        if sep and value.startswith(' '):
            value = value[1:]
        if variant == 'case-folds-names':
            name = fold(name)
        if name == 'event':
            event_type = value
        elif name == 'data':
            data += value + '\n'
        elif name == 'id':
            if '\0' in value:
                notes.append(Note(n, 'id-nul', value, 0))
            else:
                id_buf = value
        elif name == 'retry':
            if re.fullmatch(r'[0-9]+', value):
                retry = value.lstrip('0') or '0'
            else:
                notes.append(Note(n, 'retry', value, 0))
        else:
            notes.append(Note(n, 'field', name, 0))
    pending = bool(data or event_type)
    if variant == 'keeps-last-event' and data:
        events.append(Event(event_type or 'message', data[:-1], id_buf, len(lines)))
        notes.append(Note(len(lines), 'dispatch', '', len(events)))
    return Parsed(events, notes, endings.count('\r\n'), endings.count('\n'), endings.count('\r'), len(lines), tail, pending, last_id, retry)


def variant_count(data: bytes, variant: str) -> Optional[int]:
    decoded = decode(data, keep_bom=variant == 'bom-kept')
    if decoded.text is None:
        return None
    return len(parse(decoded.text, variant).events)
