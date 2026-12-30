"""Source-only fixed IPv4/TCP/active exclusion membership parser prototype.

The future caller must first prove exact owned process exit 0, complete stdout
EOF, empty stderr, no timeout/overflow and the immutable fixed argv. This pure
parser does not and cannot prove any of those conditions itself. It emits no
raw output, range, port, count, error text or provider capability claim.
"""
from __future__ import annotations

import re


MAX_RAW_BYTES = 64 * 1024
MAX_ROWS = 1024
# Maximum structural overhead plus bounded leading/trailing blank lines.
_MAX_LINES = MAX_ROWS + 12
_PORT = re.compile(r"[1-9][0-9]{0,4}", re.ASCII)
_BOUND = r"(?:0|[1-9][0-9]{0,4})"
_ROW = re.compile(
    r"(" + _BOUND + r")[ \t]+(" + _BOUND + r")(?:[ \t]+\*)?", re.ASCII
)
_SEPARATOR = re.compile(r"-{10}[ \t]+-{8}", re.ASCII)
_PROFILES = (
    (
        "Protocol tcp Port Exclusion Ranges",
        re.compile(r"Start Port[ \t]+End Port", re.ASCII),
        "* - Administered port exclusions.",
    ),
    (
        "协议 tcp 端口排除范围",
        re.compile(r"开始端口[ \t]+结束端口", re.ASCII),
        "* - 管理的端口排除。",
    ),
)
_STATES = frozenset((
    "listed", "not_listed", "unsupported_output", "malformed", "capped",
    "invalid_input",
))


def normalize_port(value: object) -> int | None:
    """Only canonical ASCII decimal 1..65535; never trim or coerce."""
    if type(value) is not str or _PORT.fullmatch(value) is None:
        return None
    number = int(value)
    return number if number <= 65535 else None


def _normalized_lines(text: str) -> list[str] | None:
    # Only LF or Windows CRLF throughout; require a complete terminal newline.
    # No splitlines() acceptance of Unicode line/paragraph separators.
    if "\r" in text:
        remaining = text.replace("\r\n", "")
        if "\r" in remaining or "\n" in remaining:
            return None
        text = text.replace("\r\n", "\n")
    if not text.endswith("\n"):
        return None
    # ASCII horizontal spacing only; reject all C0/C1 controls other than
    # the admitted tab and LF. Other lookalikes cannot match the grammar.
    if any((ord(ch) < 32 and ch not in "\t\n")
           or 127 <= ord(ch) <= 159 for ch in text):
        return None
    lines = text[:-1].split("\n")
    return [line.strip(" \t") for line in lines]


def _parse_decoded(text: str, target: int) -> str:
    lines = _normalized_lines(text)
    if lines is None:
        return "malformed"
    if len(lines) > _MAX_LINES:
        return "capped"

    # Permit at most two empty framing lines on either end, never skip
    # arbitrary unexpected content. The terminal newline was checked above.
    first = 0
    while first < len(lines) and lines[first] == "":
        first += 1
    if first > 2 or first == len(lines):
        return "malformed"
    last = len(lines)
    while last > first and lines[last - 1] == "":
        last -= 1
    if len(lines) - last > 2:
        return "malformed"
    rows = lines[first:last]
    profile = next((p for p in _PROFILES if rows[0] == p[0]), None)
    if profile is None:
        return "unsupported_output"

    # Exact observed structural grammar: title, one blank, headings, dash
    # separator, zero or more contiguous rows, one blank, exact footer.
    # No guesses about other locales, protocol case or alternate footers.
    if (len(rows) < 6 or rows[1] != ""
            or profile[1].fullmatch(rows[2]) is None
            or _SEPARATOR.fullmatch(rows[3]) is None
            or rows[-2] != "" or rows[-1] != profile[2]):
        return "malformed"
    data = rows[4:-2]
    if len(data) > MAX_ROWS:
        return "capped"

    # A hit is only published after every row and terminal grammar succeeds.
    # No early "listed" on partially valid output; unsorted/overlap is fine,
    # but duplicate exact endpoint ranges are a conservative HOLD.
    seen: set[tuple[int, int]] = set()
    hit = False
    for row in data:
        match = _ROW.fullmatch(row)
        if match is None:
            return "malformed"
        start, end = int(match[1]), int(match[2])
        if not 0 <= start <= end <= 65535 or (start, end) in seen:
            return "malformed"
        seen.add((start, end))
        if start <= target <= end:
            hit = True
    return "listed" if hit else "not_listed"


def parse_membership(raw: object, port: object) -> str:
    """Interpret one complete trusted stdout snapshot, not port availability.

    Accepted textual examples are exact EN and simplified-ZH table grammar.
    Encodings are strict UTF-8 or CP936/GBK; ASCII is common to both.
    Other formats (including BOM variants) are intentionally unsupported.
    The returned state is independent of the port's actual bind permission.
    """
    target = normalize_port(port)
    if target is None:
        return "invalid_input"
    if type(raw) is not bytes or not raw:
        return "malformed"
    if len(raw) > MAX_RAW_BYTES or raw.count(b"\n") > _MAX_LINES:
        return "capped"
    if raw.startswith((b"\xef\xbb\xbf", b"\xff\xfe", b"\xfe\xff")):
        return "unsupported_output"
    if b"\x00" in raw:
        return "malformed"

    # Deduplicate identical decoded text (ASCII). Distinct decoding outcomes
    # are never resolved by preferring one affirmative result. Unrecognized
    # grammar in another strict decoding does not supply any evidence.
    decoded: set[str] = set()
    for encoding in ("utf-8", "gbk"):
        try:
            decoded.add(raw.decode(encoding, errors="strict"))
        except UnicodeDecodeError:
            pass
    if not decoded:
        return "unsupported_output"
    states = [_parse_decoded(text, target) for text in decoded]
    recognized = [state for state in states if state != "unsupported_output"]
    if not recognized:
        return "unsupported_output"
    if len(recognized) != 1:
        return "malformed"
    state = recognized[0]
    return state if state in _STATES else "malformed"
