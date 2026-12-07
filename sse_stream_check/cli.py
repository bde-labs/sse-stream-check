"""Command-line interface for saved streams."""
import json
import re
import sys
from typing import List, Optional, TextIO
from . import checks

USAGE = 'usage: python3 -B -m sse_stream_check [--json] [--stated-events N] [--sentinel TEXT] FILE...'
FOOTER = 'not checked: HTTP headers, chunk boundaries, reconnection, the JSON inside data'
MAX_BYTES = 16777216


def main(argv: List[str], stdout: Optional[TextIO] = None, stderr: Optional[TextIO] = None) -> int:
    if stdout is None:
        stdout = sys.stdout
    if stderr is None:
        stderr = sys.stderr

    def usage_error(message: str) -> int:
        print('error: ' + message, file=stderr)
        print(USAGE, file=stderr)
        return 2

    files = []  # type: List[str]
    seen = set()  # type: set
    sentinel = None  # type: Optional[str]
    stated = None  # type: Optional[int]
    index = 0
    while index < len(argv):
        arg = argv[index]
        if not arg.startswith('-'):
            files.append(arg)
        elif arg not in ('--json', '--stated-events', '--sentinel'):
            return usage_error('unknown option ' + json.dumps(arg))
        else:
            if arg in seen:
                return usage_error(arg + ' given more than once')
            seen.add(arg)
            if arg != '--json':
                index += 1
                if index == len(argv):
                    return usage_error(arg + ' needs a value')
                value = argv[index]
                if arg == '--stated-events':
                    if not re.fullmatch(r'[0-9]{1,9}', value):
                        return usage_error('--stated-events must be 1 to 9 digits')
                    stated = int(value)
                else:
                    if not value:
                        return usage_error('--sentinel must not be empty')
                    sentinel = value
        index += 1
    if not files:
        return usage_error('no FILE given')
    if '--json' in seen and len(files) != 1:
        return usage_error('--json needs exactly one FILE')
    if '--stated-events' in seen and len(files) != 1:
        return usage_error('--stated-events needs exactly one FILE')
    contents = []  # type: List[bytes]
    for path in files:
        try:
            with open(path, 'rb') as handle:
                data = handle.read(MAX_BYTES + 1)
        except OSError:
            print('error: %s: cannot read file' % path, file=stderr)
            return 2
        if not data:
            print('error: %s: file is empty' % path, file=stderr)
            return 2
        if len(data) > MAX_BYTES:
            print('error: %s: file is larger than %d bytes' % (path, MAX_BYTES), file=stderr)
            return 2
        contents.append(data)
    reports = [checks.check_stream(data, sentinel, stated) for data in contents]
    totals = {severity: 0 for severity in checks.SEVERITIES}
    for report in reports:
        for finding in report.findings:
            totals[finding.severity] += 1
    if '--json' in seen:
        print(json.dumps([{'type': e.type, 'data': e.data, 'id': e.id} for e in reports[0].events]), file=stdout)
    else:
        for path, report in zip(files, reports):
            for finding in report.findings:
                print('%s %s %s: %s' % (path, finding.check, finding.severity, finding.message), file=stdout)
            print('%s %s' % (path, report.summary), file=stdout)
        print('total: files=%d error=%d warning=%d info=%d' % (len(files), totals['error'], totals['warning'], totals['info']), file=stdout)
        print(FOOTER, file=stdout)
    return 1 if totals['error'] else 0
