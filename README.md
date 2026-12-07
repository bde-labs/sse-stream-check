# sse-stream-check

See exactly which events a spec-correct Server-Sent Events reader dispatches from a saved stream, and why your parser counted differently.

[![Checks](https://github.com/bde-labs/sse-stream-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/sse-stream-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing
uvx --from git+https://github.com/bde-labs/sse-stream-check sse-stream-check path/to/stream.sse

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/sse-stream-check
sse-stream-check path/to/stream.sse

# Or clone the repository and run the module on the bundled synthetic samples
git clone https://github.com/bde-labs/sse-stream-check.git && cd sse-stream-check
python3 -B -m sse_stream_check samples/valid.sse
python3 -B -m sse_stream_check --stated-events 3 samples/fail.sse
bash check
```

Output of `python3 -B -m sse_stream_check --stated-events 3 samples/fail.sse` (exit code 1):

```text
samples/fail.sse framing info: line endings CRLF=0 LF=11 CR=0
samples/fail.sse fields warning: line 1: field name "Data" is not event, data, id or retry; ignored; differs only in case
samples/fail.sse fields warning: line 3: field name "data " is not event, data, id or retry; ignored; trailing space in name
samples/fail.sse events info: line 7: event 1 type "message" id "7" data 12 characters
samples/fail.sse fields warning: line 8: retry value "2s" is not all ASCII digits; ignored
samples/fail.sse events info: line 10: event 2 type "message" id "7" data 12 characters
samples/fail.sse framing error: line 11: stream ends with an event pending and no blank line; the event is dropped
samples/fail.sse diagnose error: stated 3 events, dispatched 2
samples/fail.sse diagnose info: cause=keeps-last-event
samples/fail.sse summary: events=2 empty_data=0 last_id="7" last_retry=none
total: files=1 error=2 warning=3 info=4
not checked: HTTP headers, chunk boundaries, reconnection, the JSON inside data
```

An offline checker for saved Server-Sent Events streams: the `text/event-stream` bytes that many chat and AI APIs send piece by piece. It reads a saved copy of the bytes and shows, line by line, what the WHATWG rules say a reader would do with them: which events it dispatches, what each event's type, data and id are, and which lines it ignores or drops. If you give it the number of events your own code counted, it names the common parsing shortcut that explains the difference.

**Engineering demo on made-up streams.** It follows the WHATWG HTML Living Standard text, not any vendor's API rules. It does not judge the JSON inside `data`. It only reads files: it never makes a request and never reads a key. Do not save real API traffic, keys or prompts into a sample.

## Run

```
python3 -B -m sse_stream_check [--json] [--stated-events N] [--sentinel TEXT] FILE...
bash check
```

Python 3.9 or later, standard library only, no network, no files written.

- `--sentinel TEXT`: report each event whose data is exactly `TEXT` (for example `[DONE]`). To SSE it is an ordinary event.
- `--stated-events N`: the number of events your own reader counted (one FILE only). When it differs, the tool names the first wrong reader below that gives exactly `N`, or `cause=unknown`.
- Every argument that starts with `-` is an option; give a file named `-x` as `./-x`.
- `--json`: print the dispatched events of one FILE as a JSON array of `{"type", "data", "id"}` objects instead of the findings. The exit code is the same.

## Rules followed

- One leading byte order mark is removed. The rest must be valid UTF-8. A browser replaces bad bytes; this tool is stricter and reports an error with the byte offset.
- A line ends at CRLF, LF or a lone CR, and at nothing else (not at U+2028, U+0085, VT or FF).
- A blank line dispatches the event being built. A line that starts with `:` is a comment.
- Otherwise the line is split at the first colon and one leading space is removed from the value. A line with no colon is a field with an empty value. Field names must be exactly `event`, `data`, `id` or `retry`; any other name, such as `Data` or `data ` (with a space), is ignored.
- `data` adds its value and a line feed. `id` is kept unless it contains NUL. `retry` is kept only if it is one or more ASCII digits (an empty `retry:` is ignored).
- A blank line with no data dispatches nothing and resets the type. `data:` with nothing after it dispatches an event with empty data.
- The last event id carries over to later events. It is set at each blank line.
- At the end of the file, text after the last line ending and any event still being built are dropped.

## Checks

- `framing`: BOM, counts of CRLF, LF and lone CR endings, mixed endings, lone CR (a reader that splits only on LF does not see these lines), invalid UTF-8, a file that ends inside a line, a file that ends with an event pending.
- `fields`: unknown field names (with a hint when the name differs only in case or has a trailing space), an `id` with NUL, a `retry` that is not all ASCII digits.
- `events`: each dispatched event, an event type with no data, empty data, the sentinel.
- `diagnose`: with `--stated-events`, the first of these wrong readers that gives your count: `lf-split-keeps-cr` (splits on LF only and keeps the CR), `keeps-last-event` (also reads the last unfinished line and dispatches the pending event), `case-folds-names` (lower-cases field names), `bom-kept` (keeps the BOM in the first field name), `empty-events-skipped` (drops events with empty data).

A reader that trims all spaces after the colon changes the text of `data`, not the number of events. The tool does not detect it; compare `--json` output instead.

## Output

One line per finding, `<file> <check> <severity>: <message>`, with 1-based line numbers. Stream text is shown as a JSON string, so control characters are escaped. Then one summary line per file, a total line, and this footer:

```
not checked: HTTP headers, chunk boundaries, reconnection, the JSON inside data
```

Exit 0 when there is no `error`, 1 when there is, 2 for bad arguments or a file that is missing, unreadable, empty or larger than 16 MiB.

## Not covered

HTTP headers and content type, chunk boundaries on the network, reconnection and the `Last-Event-ID` header, the JSON inside `data`, and any vendor's message rules.

## Source

WHATWG HTML Living Standard, "Server-sent events", sections "Parsing an event stream" and "Interpreting an event stream" (https://html.spec.whatwg.org/multipage/server-sent-events.html). The rules are restated here in our own words. The sample streams are made up.


## Contributing

Bug reports, new made-up samples and rule fixes are welcome. Open an issue at https://github.com/bde-labs/sse-stream-check/issues or start a thread at https://github.com/bde-labs/sse-stream-check/discussions. Run `bash check` before you send a pull request.
