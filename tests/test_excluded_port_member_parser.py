"""Synthetic adversarial tests for the private pure parser prototype.

All numeric ranges are invented fixtures, not captured machine state. No OS,
process, provider, network or filesystem operations. These tests are source
only pending independent review; they have not been executed.
"""
from __future__ import annotations

import unittest

from core.excluded_port_member_parser import (
    MAX_RAW_BYTES, MAX_ROWS, normalize_port, parse_membership,
)


EN = (
    "Protocol tcp Port Exclusion Ranges",
    "Start Port    End Port",
    "* - Administered port exclusions.",
)
ZH = (
    "协议 tcp 端口排除范围",
    "开始端口    结束端口",
    "* - 管理的端口排除。",
)


def table(
    rows: tuple[str, ...] = (), *, profile=EN, newline="\r\n",
    leading=1, trailing=1, encoding="utf-8",
) -> bytes:
    title, header, footer = profile
    lines = (
        [""] * leading
        + [title, "", header, "----------    --------"]
        + list(rows) + ["", footer] + [""] * trailing
    )
    return (newline.join(lines) + newline).encode(encoding)


class PortAdmissionTests(unittest.TestCase):
    def test_exact_canonical_port(self):
        for text, expected in (("1", 1), ("9", 9), ("443", 443), ("65535", 65535)):
            self.assertEqual(normalize_port(text), expected)

    def test_invalid_port_without_output_dependency(self):
        class StringSubclass(str):
            pass
        for value in (
            None, False, True, 443, 443.0, b"443", StringSubclass("443"),
            "", "0", "00", "01", "0443", "65536", "99999", "123456",
            " 443", "443 ", "443\n", "443\t", "+443", "-1",
            "4.43", "4e2", "4,43", "４４３", "٤٤٣",
            "443;netsh", "443\x00", "443/udp", "x" * 10000,
        ):
            with self.subTest(value=type(value).__name__):
                self.assertIsNone(normalize_port(value))
                self.assertEqual(parse_membership(None, value), "invalid_input")


class ExactGrammarTests(unittest.TestCase):
    def test_empty_complete_tables(self):
        for profile in (EN, ZH):
            for encoding in ("utf-8", "gbk"):
                for newline in ("\r\n", "\n"):
                    raw = table(profile=profile, encoding=encoding, newline=newline)
                    self.assertEqual(parse_membership(raw, "1"), "not_listed")
                    self.assertEqual(parse_membership(raw, "65535"), "not_listed")

    def test_inclusive_bounds_and_unsorted_overlapping_ranges(self):
        rows = ("  50000        50059     *", "  101   120",
                "  100   105", "65535    65535", "0 0")
        for profile in (EN, ZH):
            for encoding in ("utf-8", "gbk"):
                raw = table(rows, profile=profile, encoding=encoding)
                for port in ("100", "101", "105", "120", "50000", "50059", "65535"):
                    self.assertEqual(parse_membership(raw, port), "listed")
                for port in ("1", "99", "121", "49999", "50060", "65534"):
                    self.assertEqual(parse_membership(raw, port), "not_listed")

    def test_literal_ascii_spacing_only(self):
        raw = table((" \t42\t42\t* \t",), leading=2, trailing=2)
        self.assertEqual(parse_membership(raw, "42"), "listed")
        self.assertEqual(parse_membership(raw, "43"), "not_listed")
        self.assertEqual(parse_membership(table(("42 43",), leading=0, trailing=0), "43"), "listed")

    def test_no_marker_ownership_inference(self):
        plain = table(("1200 1299",))
        marked = table(("1200 1299 *",))
        for raw in (plain, marked):
            self.assertEqual(parse_membership(raw, "1250"), "listed")
            self.assertEqual(parse_membership(raw, "1300"), "not_listed")


class FailClosedTests(unittest.TestCase):
    def assert_no_membership(self, raw, port="42"):
        self.assertIn(parse_membership(raw, port), {
            "malformed", "unsupported_output", "capped",
        })

    def test_raw_type_and_size(self):
        class BytesSubclass(bytes):
            pass
        good = table(("42 42",))
        for raw in (None, "", b"", good.decode("ascii"), bytearray(good),
                    memoryview(good), BytesSubclass(good)):
            self.assertEqual(parse_membership(raw, "42"), "malformed")
        self.assertEqual(parse_membership(b"x" * (MAX_RAW_BYTES + 1), "42"), "capped")

    def test_bad_numeric_rows_are_never_partial_hit(self):
        bad = (
            "1", "42 42 extra", "42 43*",
            "42 42 **", "42 42 * extra", "43 42",
            "65536 65536", "42 100000", "-1 42", "+1 42",
            "042 42", "42 0042", "4.2 42", "4e1 42",
            "４２ ４２", "٤٢ ٤٢", "42\u00a042",
            "42\u200b 42", "42\u2028 42", "42\x1b 42",
            "42\x00 42", "42\x7f 42", "42 42 43",
            "42/43 44", "42, 43", "42 43 # note",
        )
        for row in bad:
            with self.subTest(row=row):
                # A matching valid first row must not salvage a later bad row.
                self.assert_no_membership(table(("42 42", row)))
                self.assert_no_membership(table((row, "42 42")))
                self.assert_no_membership(table((row,)), "65535")

    def test_duplicate_ranges_rejected_even_if_marker_differs(self):
        for rows in (
            ("42 42", "42 42"),
            ("42 42", "42 42 *"),
            ("1 100", "1 100"),
        ):
            self.assertEqual(parse_membership(table(rows), "42"), "malformed")

    def test_row_cap_and_exact_boundary(self):
        rows = tuple(f"{i} {i}" for i in range(MAX_ROWS))
        self.assertEqual(parse_membership(table(rows), str(MAX_ROWS - 1)), "listed")
        self.assertEqual(parse_membership(table(rows), str(MAX_ROWS)), "not_listed")
        extra = (*rows, f"{MAX_ROWS} {MAX_ROWS}")
        self.assertEqual(parse_membership(table(extra), "42"), "capped")
        # Cap breaches cannot salvage a valid hit from the prefix.
        too_many = table(tuple("42 42" for _ in range(MAX_ROWS + 20)))
        self.assertEqual(parse_membership(too_many, "42"), "capped")

    def test_complete_footer_and_no_trailing_content(self):
        good = table(("42 42",), newline="\n", trailing=0)
        self.assertEqual(parse_membership(good, "42"), "listed")
        footer = EN[2].encode("ascii")
        cut = good.index(footer)
        for raw in (
            good[:cut], good[:cut + len(footer) - 1],
            good.rstrip(b"\n"), good + b"warning\n", good + b"C:\\> \n",
            good + good, good.replace(footer, b"* - Unknown footer."),
            good.replace(footer, b"* Administered port exclusions."),
            good.replace(footer, footer + b"\n" + footer),
            good.replace(b"\n\n" + footer, b"\n" + footer),
            good.replace(b"\n\n" + footer, b"\n\n\n" + footer),
            good + b"\n\n\n",
            b"\n\n\n" + good,
        ):
            self.assert_no_membership(raw)

    def test_header_and_table_shape(self):
        good = table(("42 42", "50 60"), newline="\n", leading=0, trailing=0)
        title, header, footer = (x.encode("ascii") for x in EN)
        for raw in (
            good.replace(title, b"Protocol udp Port Exclusion Ranges"),
            good.replace(title, b"Protocol TCP Port Exclusion Ranges"),
            good.replace(title, b"Protocol tcp Dynamic Port Range"),
            good.replace(title, b"Protocol tcp Port Exclusion Ranges (IPv6)"),
            good.replace(header, b"Start Port End Port Owner"),
            good.replace(header, b"Start  Port End Port"),
            good.replace(b"----------    --------", b"---------    --------"),
            good.replace(b"----------    --------", b"----------    -------"),
            good.replace(b"42 42\n50 60", b"42 42\n\n50 60"),
            good.replace(title + b"\n\n", title + b"\n"),
            good.replace(title + b"\n\n", title + b"\n\n\n"),
            good.replace(header, header + b"\n" + header),
            good.replace(title, title + b"\n" + title),
            good.replace(footer, ZH[2].encode("utf-8")),
            good.replace(header, ZH[1].encode("utf-8")),
            b"Access is denied.\n", b"\r\n", b"RANDOM 42 42\n",
        ):
            self.assert_no_membership(raw)
        self.assertEqual(parse_membership(
            good.replace(title, b"Protocol udp Port Exclusion Ranges"), "42"),
            "unsupported_output")

    def test_encoding_and_newline_variants(self):
        good = table(("42 42",), newline="\n")
        zh = table(("42 42",), profile=ZH)
        for raw in (
            b"\xef\xbb\xbf" + good, b"\xff\xfe" + good, b"\xfe\xff" + good,
            good.decode("ascii").encode("utf-16"),
            good.replace(b"\n", b"\r"), good.replace(b"\n", b"\r\n", 1),
            good.replace(b"\n", b"\n\x00", 1), good.replace(b"\n", b"\n\x1b", 1),
            good.replace(b"\n", b"\n\x7f", 1),
            good.replace(b"42 42", b"42\xff 42"),
            zh.decode("utf-8").replace("tcp", "ｔｃｐ").encode("utf-8"),
            zh.decode("utf-8").replace("管理的端口排除。", "管理的端口排除.").encode("gbk"),
        ):
            self.assert_no_membership(raw)
        self.assertEqual(parse_membership(b"\xef\xbb\xbf" + good, "42"), "unsupported_output")


if __name__ == "__main__":
    unittest.main()
