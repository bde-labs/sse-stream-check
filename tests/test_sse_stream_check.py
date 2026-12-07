import io
import json
import os
import unittest
from typing import List, Optional, Tuple

from sse_stream_check import checks, cli, reader

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FOOT = cli.FOOTER


def events(data: bytes) -> List[Tuple[str, str, str]]:
    decoded = reader.decode(data)
    assert decoded.text is not None
    return [(e.type, e.data, e.id) for e in reader.parse(decoded.text).events]


def lines(data: bytes, sentinel: Optional[str] = None, stated: Optional[int] = None) -> List[str]:
    report = checks.check_stream(data, sentinel, stated)
    return ["%s %s: %s" % f for f in report.findings] + [report.summary]


def run(argv: List[str]) -> Tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    code = cli.main(argv, out, err)
    return code, out.getvalue(), err.getvalue()


def sample(name: str) -> str:
    return os.path.join("samples", name)


def ev(n: int, line: int, kind: str, ident: str, size: int) -> str:
    return 'events info: line %d: event %d type "%s" id "%s" data %d characters' % (line, n, kind, ident, size)


ENDINGS = "framing info: line endings CRLF=%d LF=%d CR=%d"


class ReaderTests(unittest.TestCase):
    def test_lf(self) -> None:
        self.assertEqual(events(b"data: a\n\ndata: b\n\n"), [("message", "a", ""), ("message", "b", "")])

    def test_crlf(self) -> None:
        self.assertEqual(events(b"data: a\r\n\r\ndata: b\r\n\r\n"), [("message", "a", ""), ("message", "b", "")])

    def test_lone_cr(self) -> None:
        self.assertEqual(events(b"data: a\r\rdata: b\r\r"), [("message", "a", ""), ("message", "b", "")])

    def test_mixed_endings(self) -> None:
        got = events(b"data: a\r\n\ndata: b\r\rdata: c\n\r\n")
        self.assertEqual([e[1] for e in got], ["a", "b", "c"])

    def test_final_cr_ends_line(self) -> None:
        self.assertEqual(events(b"data: a\r\r"), [("message", "a", "")])

    def test_pending_event_dropped(self) -> None:
        self.assertEqual(events(b"data: a\n\ndata: b\n"), [("message", "a", "")])

    def test_unterminated_line_dropped(self) -> None:
        self.assertEqual(events(b"data: a\n\ndata: b"), [("message", "a", "")])

    def test_two_data_lines(self) -> None:
        self.assertEqual(events(b"data: x\ndata: y\n\n"), [("message", "x\ny", "")])

    def test_one_space_removed(self) -> None:
        self.assertEqual(events(b"data:x\ndata:  y\n\n"), [("message", "x\n y", "")])

    def test_tab_not_removed(self) -> None:
        self.assertEqual(events(b"data:\ta\n\n"), [("message", "\ta", "")])

    def test_bom_removed(self) -> None:
        self.assertEqual(events(b"\xef\xbb\xbfdata: a\n\n"), [("message", "a", "")])

    def test_second_bom_kept(self) -> None:
        self.assertEqual(events(b"\xef\xbb\xbf\xef\xbb\xbfdata: a\n\ndata: b\n\n"), [("message", "b", "")])

    def test_empty_data_events(self) -> None:
        self.assertEqual(events(b"data:\n\ndata\n\ndata: z\n\n"), [("message", "", ""), ("message", "", ""), ("message", "z", "")])

    def test_comment_ignored(self) -> None:
        self.assertEqual(events(b"data: a\n: ignored\ndata: b\n\n"), [("message", "a\nb", "")])

    def test_ids_persist(self) -> None:
        got = events(b"id: 7\ndata: a\n\ndata: b\n\nid: 9\ndata: c\n\n")
        self.assertEqual([e[2] for e in got], ["7", "7", "9"])

    def test_id_with_nul_ignored(self) -> None:
        got = events(b"id: 5\ndata: a\n\nid: x\0y\ndata: b\n\n")
        self.assertEqual([e[2] for e in got], ["5", "5"])

    def test_empty_id_resets(self) -> None:
        got = events(b"id: 1\ndata: a\n\nid\ndata: b\n\n")
        self.assertEqual([e[2] for e in got], ["1", ""])

    def test_case_names_ignored(self) -> None:
        self.assertEqual(events(b"Data: a\n\nDATA: b\n\ndata: c\n\n"), [("message", "c", "")])

    def test_space_before_colon_ignored(self) -> None:
        self.assertEqual(events(b"data : a\n\ndata: b\n\n"), [("message", "b", "")])

    def test_event_without_data(self) -> None:
        self.assertEqual(events(b"event: ping\n\ndata: a\n\n"), [("message", "a", "")])

    def test_typed_events(self) -> None:
        got = events(b"event: ping\ndata: a\n\nevent: ping\n\ndata: b\n\nevent: x\ndata: c\n\ndata: d\n\n")
        self.assertEqual(got, [("ping", "a", ""), ("message", "b", ""), ("x", "c", ""), ("message", "d", "")])

    def test_event_line_without_colon(self) -> None:
        self.assertEqual(events(b"event\ndata: a\n\n"), [("message", "a", "")])

    def test_done_is_ordinary(self) -> None:
        self.assertEqual(events(b'data: {"a":1}\n\ndata: [DONE]\n\n'), [("message", '{"a":1}', ""), ("message", "[DONE]", "")])

    def test_colons_in_value(self) -> None:
        self.assertEqual(events(b"data: a:b: c\n\n"), [("message", "a:b: c", "")])

    def test_leading_blank_lines(self) -> None:
        self.assertEqual(events(b"\n\n\ndata: a\n\n"), [("message", "a", "")])

    def test_utf8_text(self) -> None:
        self.assertEqual(events(b"data: caf\xc3\xa9\n\n"), [("message", "caf\u00e9", "")])

    def test_only_cr_and_lf_end_lines(self) -> None:
        got = events(b"data: a\xe2\x80\xa8b\x0bc\x0cd\x1ce\xc2\x85f\n\n")
        self.assertEqual(got, [("message", "a\u2028b\x0bc\x0cd\x1ce\x85f", "")])

    def test_retry_values(self) -> None:
        parsed = reader.parse("retry: 1500\ndata: a\n\nretry: 15x\ndata: b\n\n")
        self.assertEqual(parsed.last_retry, "1500")
        self.assertEqual([n.kind for n in parsed.notes if n.kind == "retry"], ["retry"])

    def test_retry_ascii_digits_only(self) -> None:
        parsed = reader.parse("retry: \u00b2\nretry: \u0661\nretry:\ndata: a\n\n")
        self.assertIsNone(parsed.last_retry)
        self.assertEqual(len([n for n in parsed.notes if n.kind == "retry"]), 3)

    def test_retry_long_digits(self) -> None:
        parsed = reader.parse("retry: 000" + "9" * 5000 + "\nretry: 0000\n")
        self.assertEqual(parsed.last_retry, "0")
        parsed = reader.parse("retry: 007" + "1" * 5000 + "\n")
        self.assertEqual(parsed.last_retry, "7" + "1" * 5000)

    def test_last_id_set_at_blank_line(self) -> None:
        self.assertEqual(reader.parse("id: 3\ndata: a\n\nid: 4\n\n").last_id, "4")
        self.assertEqual(reader.parse("id: 3\ndata: a\n\nid: 4\n").last_id, "3")

    def test_fold_ascii_only(self) -> None:
        self.assertEqual(reader.fold("DaTA"), "data")
        self.assertEqual(reader.fold("\u0130D"), "\u0130d")

    def test_unknown_variant(self) -> None:
        with self.assertRaises(ValueError):
            reader.parse("data: a\n\n", "trims-all-spaces")

    def test_variant_counts(self) -> None:
        table = [
            (b"data: a\r\n\r\ndata: b\r\n\r\n", "lf-split-keeps-cr", 0),
            (b"data: a\r\rdata: b\r\r", "lf-split-keeps-cr", 0),
            (b"data: a\r\n\ndata: b\r\rdata: c\n\r\n", "lf-split-keeps-cr", 1),
            (b"data: a\n\ndata: b\n", "keeps-last-event", 2),
            (b"data: a\n\ndata: b", "keeps-last-event", 2),
            (b"Data: a\n\nDATA: b\n\ndata: c\n\n", "case-folds-names", 3),
            (b"\xef\xbb\xbfdata: a\n\n", "bom-kept", 0),
            (b"data: a\n\n", "bom-kept", 1),
            (b"data:\n\ndata\n\ndata: z\n\n", "empty-events-skipped", 1),
        ]
        for data, variant, count in table:
            with self.subTest(variant=variant, data=data):
                self.assertEqual(reader.variant_count(data, variant), count)
        self.assertIsNone(reader.variant_count(b"\xff", "bom-kept"))


class CheckTests(unittest.TestCase):
    def test_clean_lf(self) -> None:
        self.assertEqual(lines(b"data: a\n\ndata: b\n\n"), [
            ENDINGS % (0, 4, 0), ev(1, 2, "message", "", 1), ev(2, 4, "message", "", 1),
            'summary: events=2 empty_data=0 last_id="" last_retry=none'])

    def test_lone_cr_warning(self) -> None:
        got = lines(b"data: a\r\rdata: b\r\r")
        self.assertEqual(got[:2], [
            ENDINGS % (0, 0, 4),
            "framing warning: 4 lone CR line endings; a reader that splits only on LF will not see these as lines"])

    def test_mixed_warning(self) -> None:
        got = lines(b"data: a\r\n\ndata: b\r\rdata: c\n\r\n")
        self.assertEqual(got[:3], [
            ENDINGS % (2, 2, 2),
            "framing warning: mixed line endings (CRLF, LF, CR)",
            "framing warning: 2 lone CR line endings; a reader that splits only on LF will not see these as lines"])
        self.assertEqual(len(got), 7)

    def test_crlf_and_lf_mixed(self) -> None:
        self.assertEqual(lines(b"data: a\r\n\n")[:2], [ENDINGS % (1, 1, 0), "framing warning: mixed line endings (CRLF, LF)"])

    def test_bom_info(self) -> None:
        self.assertEqual(lines(b"\xef\xbb\xbfdata: a\n\n")[0], "framing info: BOM removed")

    def test_not_utf8(self) -> None:
        self.assertEqual(lines(b"\xff\xfe"), [
            "framing error: not valid UTF-8 at byte 0; no events read",
            'summary: events=0 empty_data=0 last_id="" last_retry=none'])

    def test_not_utf8_offset_counts_bom(self) -> None:
        self.assertEqual(lines(b"\xef\xbb\xbfdata: \xc3\n\n")[0], "framing error: not valid UTF-8 at byte 9; no events read")

    def test_not_utf8_surrogate(self) -> None:
        self.assertEqual(lines(b"data: \xed\xa0\x80\n\n")[0], "framing error: not valid UTF-8 at byte 6; no events read")

    def test_unterminated_line(self) -> None:
        got = lines(b"data: a\n\ndata: b")
        self.assertEqual(got[-2], 'framing error: line 3: stream ends inside a line; dropped text "data: b" (7 characters)')

    def test_unterminated_line_shortened(self) -> None:
        got = lines(b"data: " + b"x" * 40)
        self.assertEqual(got, [
            ENDINGS % (0, 0, 0),
            'framing error: line 1: stream ends inside a line; dropped text "data: ' + "x" * 24 + '" (46 characters)',
            'summary: events=0 empty_data=0 last_id="" last_retry=none'])

    def test_pending_event(self) -> None:
        got = lines(b"data: a\n\ndata: b\n")
        self.assertEqual(got[-2], "framing error: line 3: stream ends with an event pending and no blank line; the event is dropped")

    def test_pending_type_only(self) -> None:
        got = lines(b"data: a\n\nevent: x\n")
        self.assertEqual(got[-2], "framing error: line 3: stream ends with an event pending and no blank line; the event is dropped")

    def test_id_only_not_pending(self) -> None:
        got = lines(b"id: 3\ndata: a\n\nid: 4\n")
        self.assertEqual(got, [ENDINGS % (0, 4, 0), ev(1, 3, "message", "3", 1),
                               'summary: events=1 empty_data=0 last_id="3" last_retry=none'])

    def test_unterminated_and_pending(self) -> None:
        got = lines(b"data: a\ndata: b")
        self.assertEqual(got[1:3], [
            'framing error: line 2: stream ends inside a line; dropped text "data: b" (7 characters)',
            "framing error: line 1: stream ends with an event pending and no blank line; the event is dropped"])

    def test_field_hints(self) -> None:
        got = lines(b"Data: a\nDATA: b\ndata : c\ndata\t: d\nData : e\nfoo: f\n data: g\nretry : 1\n\n")
        self.assertEqual(got[1:9], [
            'fields warning: line 1: field name "Data" is not event, data, id or retry; ignored; differs only in case',
            'fields warning: line 2: field name "DATA" is not event, data, id or retry; ignored; differs only in case',
            'fields warning: line 3: field name "data " is not event, data, id or retry; ignored; trailing space in name',
            'fields warning: line 4: field name "data\\t" is not event, data, id or retry; ignored; trailing space in name',
            'fields warning: line 5: field name "Data " is not event, data, id or retry; ignored; differs in case and has trailing space',
            'fields warning: line 6: field name "foo" is not event, data, id or retry; ignored',
            'fields warning: line 7: field name " data" is not event, data, id or retry; ignored',
            'fields warning: line 8: field name "retry " is not event, data, id or retry; ignored; trailing space in name'])

    def test_comment_prints_nothing(self) -> None:
        self.assertEqual(len(lines(b": hello\n:\ndata: a\n\n")), 3)

    def test_id_nul_warning(self) -> None:
        got = lines(b"id: 5\ndata: a\n\nid: x\0y\ndata: b\n\n")
        self.assertEqual(got[2], "fields warning: line 4: id contains NUL; ignored")
        self.assertEqual(got[3], ev(2, 6, "message", "5", 1))

    def test_retry_warnings(self) -> None:
        got = lines(b"retry: 1500\ndata: a\n\nretry: 15x\nretry:\ndata: b\n\n")
        self.assertEqual(got[2:4], [
            'fields warning: line 4: retry value "15x" is not all ASCII digits; ignored',
            'fields warning: line 5: retry value "" is not all ASCII digits; ignored'])
        self.assertEqual(got[-1], 'summary: events=2 empty_data=0 last_id="" last_retry=1500')

    def test_type_reset(self) -> None:
        self.assertEqual(lines(b"event: ping\n\ndata: a\n\n")[1:3], [
            'events info: line 2: event type "ping" followed by a blank line with no data; nothing dispatched, type reset',
            ev(1, 4, "message", "", 1)])

    def test_blank_lines_without_type_print_nothing(self) -> None:
        self.assertEqual(len(lines(b"\n\n\ndata: a\n\n")), 3)

    def test_empty_data_info(self) -> None:
        got = lines(b"data:\n\ndata\n\ndata: z\n\n")
        self.assertEqual(got[1:6], [
            ev(1, 2, "message", "", 0), "events info: line 2: event 1 has empty data",
            ev(2, 4, "message", "", 0), "events info: line 4: event 2 has empty data",
            ev(3, 6, "message", "", 1)])
        self.assertEqual(got[-1], 'summary: events=3 empty_data=2 last_id="" last_retry=none')

    def test_sentinel(self) -> None:
        got = lines(b'data: {"a":1}\n\ndata: [DONE]\n\n', sentinel="[DONE]")
        self.assertEqual(got[2:4], [ev(2, 4, "message", "", 6),
                                    'events info: line 4: event 2 data equals the sentinel "[DONE]"; an ordinary event to SSE'])
        self.assertEqual(len(got), 5)

    def test_no_sentinel_no_info(self) -> None:
        self.assertEqual(len(lines(b"data: [DONE]\n\n")), 3)

    def test_text_is_escaped(self) -> None:
        got = lines(b"event: a\x1b\rdata: b\x00\r\r")
        escaped = "a" + "\\" + "u001b"  # json.dumps("a\x1b"); kept apart so issue tools do not rewrite it
        self.assertIn('events info: line 3: event 1 type "%s" id "" data 2 characters' % escaped, got)

    def test_diagnose_causes(self) -> None:
        table = [
            (b"data: a\n\ndata: b\n", 2, "keeps-last-event"),
            (b"data: a\n\ndata: b", 2, "keeps-last-event"),
            (b"data: a\r\rdata: b\r\r", 0, "lf-split-keeps-cr"),
            (b"Data: a\n\nDATA: b\n\ndata: c\n\n", 3, "case-folds-names"),
            (b"\xef\xbb\xbfdata: a\n\n", 0, "bom-kept"),
            (b"data:\n\ndata\n\ndata: z\n\n", 1, "empty-events-skipped"),
            (b"data:\n\ndata\n\ndata: z\n\n", 7, "unknown"),
        ]
        for data, stated, cause in table:
            with self.subTest(data=data, stated=stated):
                got = lines(data, stated=stated)
                dispatched = len(events(data))
                self.assertEqual(got[-3:-1], ["diagnose error: stated %d events, dispatched %d" % (stated, dispatched),
                                              "diagnose info: cause=" + cause])

    def test_diagnose_order(self) -> None:
        got = lines(b"data: a\r\n\r\ndata: b\r\n\r\n", stated=0)
        self.assertEqual(got[-2], "diagnose info: cause=lf-split-keeps-cr")

    def test_diagnose_match_prints_nothing(self) -> None:
        self.assertFalse([x for x in lines(b"data: a\n\n", stated=1) if x.startswith("diagnose")])

    def test_diagnose_not_utf8(self) -> None:
        self.assertEqual(lines(b"\xff", stated=1), [
            "framing error: not valid UTF-8 at byte 0; no events read",
            "diagnose error: stated 1 events, dispatched 0", "diagnose info: cause=unknown",
            'summary: events=0 empty_data=0 last_id="" last_retry=none'])


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cwd = os.getcwd()
        os.chdir(ROOT)

    def tearDown(self) -> None:
        os.chdir(self.cwd)

    def expected(self, name: str) -> str:
        with open(sample(name), "r", encoding="ascii", newline="") as handle:
            return handle.read()

    def test_valid_sample(self) -> None:
        self.assertEqual(run(["--sentinel", "[DONE]", sample("valid.sse")]), (0, self.expected("valid.expected"), ""))

    def test_fail_sample(self) -> None:
        self.assertEqual(run(["--stated-events", "3", sample("fail.sse")]), (1, self.expected("fail.expected"), ""))

    def test_json(self) -> None:
        code, out, err = run(["--json", sample("valid.sse")])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out), [
            {"type": "delta", "data": '{"text":"Hel"}', "id": "1"},
            {"type": "delta", "data": '{"text":"lo"}', "id": "2"},
            {"type": "message", "data": "line one\nline two", "id": "2"},
            {"type": "message", "data": "[DONE]", "id": "2"}])
        self.assertEqual(out.count("\n"), 1)

    def test_json_keeps_exit_code(self) -> None:
        code, out, _ = run(["--json", sample("fail.sse")])
        self.assertEqual(code, 1)
        self.assertEqual([e["data"] for e in json.loads(out)], ['{"text":"c"}', '{"text":"d"}'])

    def test_two_files(self) -> None:
        code, out, _ = run([sample("valid.sse"), sample("fail.sse")])
        self.assertEqual(code, 1)
        self.assertIn("total: files=2 error=1 warning=3 info=9\n" + FOOT + "\n", out)

    def test_usage_errors(self) -> None:
        table = [
            ([], "no FILE given"),
            (["-x", "f"], 'unknown option "-x"'),
            (["-", "f"], 'unknown option "-"'),
            (["--stated-events=3", "f"], 'unknown option "--stated-events=3"'),
            (["--stat", "3", "f"], 'unknown option "--stat"'),
            (["--json", "--json", "f"], "--json given more than once"),
            (["f", "--sentinel"], "--sentinel needs a value"),
            (["--stated-events", "-1", "f"], "--stated-events must be 1 to 9 digits"),
            (["--stated-events", "1234567890", "f"], "--stated-events must be 1 to 9 digits"),
            (["--stated-events", "\u0663", "f"], "--stated-events must be 1 to 9 digits"),
            (["--sentinel", "", "f"], "--sentinel must not be empty"),
            (["--json", "a", "b"], "--json needs exactly one FILE"),
            (["--stated-events", "2", "a", "b"], "--stated-events needs exactly one FILE"),
        ]
        for argv, message in table:
            with self.subTest(argv=argv):
                self.assertEqual(run(argv), (2, "", "error: %s\n%s\n" % (message, cli.USAGE)))

    def test_unreadable_files(self) -> None:
        self.assertEqual(run(["samples/missing.sse"]), (2, "", "error: samples/missing.sse: cannot read file\n"))
        self.assertEqual(run(["tests"]), (2, "", "error: tests: cannot read file\n"))
        self.assertEqual(run(["tests/__init__.py"]), (2, "", "error: tests/__init__.py: file is empty\n"))
        self.assertEqual(run([sample("valid.sse"), "samples/missing.sse"]), (2, "", "error: samples/missing.sse: cannot read file\n"))

    def test_size_limit(self) -> None:
        saved = cli.MAX_BYTES
        cli.MAX_BYTES = 10
        try:
            self.assertEqual(run([sample("valid.sse")]), (2, "", "error: samples/valid.sse: file is larger than 10 bytes\n"))
        finally:
            cli.MAX_BYTES = saved

    def test_constants(self) -> None:
        self.assertEqual(cli.MAX_BYTES, 16777216)
        self.assertEqual(reader.VARIANTS, ("lf-split-keeps-cr", "keeps-last-event", "case-folds-names", "bom-kept", "empty-events-skipped"))
        self.assertEqual(checks.SEVERITIES, ("error", "warning", "info"))


if __name__ == "__main__":
    unittest.main()
