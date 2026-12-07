"""Report findings for an event stream."""
import json
from typing import List, NamedTuple, Optional
from . import reader

SEVERITIES = ('error', 'warning', 'info')


class Finding(NamedTuple):
    check: str
    severity: str
    message: str


class Report(NamedTuple):
    findings: List[Finding]
    events: List[reader.Event]
    summary: str


def show(text: str) -> str:
    return json.dumps(text)


def check_stream(data: bytes, sentinel: Optional[str] = None, stated: Optional[int] = None) -> Report:
    findings = []  # type: List[Finding]
    decoded = reader.decode(data)
    if decoded.text is None:
        findings.append(Finding('framing', 'error', 'not valid UTF-8 at byte %d; no events read' % decoded.bad_offset))
        if stated is not None and stated != 0:
            findings.extend([Finding('diagnose', 'error', 'stated %d events, dispatched 0' % stated), Finding('diagnose', 'info', 'cause=unknown')])
        return Report(findings, [], 'summary: events=0 empty_data=0 last_id="" last_retry=none')
    parsed = reader.parse(decoded.text)
    if decoded.bom:
        findings.append(Finding('framing', 'info', 'BOM removed'))
    findings.append(Finding('framing', 'info', 'line endings CRLF=%d LF=%d CR=%d' % (parsed.crlf, parsed.lf, parsed.cr)))
    kinds = [name for name, count in [('CRLF', parsed.crlf), ('LF', parsed.lf), ('CR', parsed.cr)] if count]
    if len(kinds) > 1:
        findings.append(Finding('framing', 'warning', 'mixed line endings (%s)' % ', '.join(kinds)))
    if parsed.cr:
        findings.append(Finding('framing', 'warning', '%d lone CR line endings; a reader that splits only on LF will not see these as lines' % parsed.cr))
    for note in parsed.notes:
        prefix = 'line %d: ' % note.line
        if note.kind == 'field':
            name = note.text
            trimmed = name.rstrip(' \t')
            hint = ''
            if trimmed != name and trimmed in reader.KNOWN:
                hint = '; trailing space in name'
            elif reader.fold(name) in reader.KNOWN:
                hint = '; differs only in case'
            elif trimmed != name and reader.fold(trimmed) in reader.KNOWN:
                hint = '; differs in case and has trailing space'
            findings.append(Finding('fields', 'warning', prefix + 'field name %s is not event, data, id or retry; ignored%s' % (show(name), hint)))
        elif note.kind == 'id-nul':
            findings.append(Finding('fields', 'warning', prefix + 'id contains NUL; ignored'))
        elif note.kind == 'retry':
            findings.append(Finding('fields', 'warning', prefix + 'retry value %s is not all ASCII digits; ignored' % show(note.text)))
        elif note.kind == 'type-reset':
            findings.append(Finding('events', 'info', prefix + 'event type %s followed by a blank line with no data; nothing dispatched, type reset' % show(note.text)))
        elif note.kind == 'dispatch':
            event = parsed.events[note.event - 1]
            findings.append(Finding('events', 'info', prefix + 'event %d type %s id %s data %d characters' % (note.event, show(event.type), show(event.id), len(event.data))))
            if event.data == '':
                findings.append(Finding('events', 'info', prefix + 'event %d has empty data' % note.event))
            if sentinel is not None and event.data == sentinel:
                findings.append(Finding('events', 'info', prefix + 'event %d data equals the sentinel %s; an ordinary event to SSE' % (note.event, show(sentinel))))
    if parsed.tail:
        findings.append(Finding('framing', 'error', 'line %d: stream ends inside a line; dropped text %s (%d characters)' % (parsed.lines + 1, show(parsed.tail[:30]), len(parsed.tail))))
    if parsed.pending:
        findings.append(Finding('framing', 'error', 'line %d: stream ends with an event pending and no blank line; the event is dropped' % parsed.lines))
    count = len(parsed.events)
    if stated is not None and stated != count:
        findings.append(Finding('diagnose', 'error', 'stated %d events, dispatched %d' % (stated, count)))
        cause = next((v for v in reader.VARIANTS if reader.variant_count(data, v) == stated), 'unknown')
        findings.append(Finding('diagnose', 'info', 'cause=' + cause))
    summary = 'summary: events=%d empty_data=%d last_id=%s last_retry=%s' % (count, sum(e.data == '' for e in parsed.events), show(parsed.last_id), parsed.last_retry or 'none')
    return Report(findings, parsed.events, summary)
