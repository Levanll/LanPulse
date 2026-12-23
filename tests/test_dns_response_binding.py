"""Offline DNS response ownership regression. No actual socket or DNS query."""
import struct
from unittest.mock import Mock

from core.checks import dns_hijack_check as dns, bufferbloat_check as load


_ID = 0x4242
_NAME = "www.example.com"
_QUERY = dns._build_query(_NAME, _ID)
_QUESTION = _QUERY[12:]
_ADDR = b"\xcb\x00\x71\x05"
_OTHER = b"\xc0\x00\x02\x09"
_OWNER = b"\xc0\x0c"
_SUFFIX = b"\xc0\x10"


def _name(*labels):
    return b"".join(bytes([len(label)]) + label for label in labels) + b"\0"


def _rr(owner, data, kind=1, klass=1, length=None):
    return owner + struct.pack(">HHIH", kind, klass, 60, len(data) if length is None else length) + data


def _message(*answers, question=_QUESTION, flags=0x8180, txid=_ID,
             qd=1, authority=(), additional=(), counts=None):
    an, ns, ar = counts if counts is not None else (len(answers), len(authority), len(additional))
    return (struct.pack(">HHHHHH", txid, flags, qd, an, ns, ar) + question
            + b"".join(answers) + b"".join(authority) + b"".join(additional))


def _parse(packet):
    return dns._parse_answers(packet, _QUERY)


def test_exact_question_response_header_and_case():
    valid = _rr(_OWNER, _ADDR)
    mixed = _rr(b"\x03WWW" + _SUFFIX, _ADDR)
    upper_question = _name(b"WWW", b"Example", b"COM") + struct.pack(">HH", 1, 1)
    assert _parse(_message(valid)) == ["203.0.113.5"]
    assert _parse(_message(mixed, question=upper_question)) == ["203.0.113.5"]
    wrong_question = _name(b"www", b"other", b"com") + struct.pack(">HH", 1, 1)
    wrong_type = _QUESTION[:-4] + struct.pack(">HH", 28, 1)
    wrong_class = _QUESTION[:-4] + struct.pack(">HH", 1, 3)
    for packet in (
        _message(valid, question=wrong_question), _message(valid, question=wrong_type),
        _message(valid, question=wrong_class), _message(valid, question=b"", qd=0),
        _message(valid, question=_QUESTION * 2, qd=2), _message(valid, txid=_ID+1),
        _message(valid, flags=0x0180), _message(valid, flags=0x8980),
        _message(valid, flags=0x8380), _message(valid, flags=0x81C0),
    ):
        assert _parse(packet) is None
    assert _parse(_message(valid, flags=0x8183)) == []
    assert _parse(_message(valid, flags=0x8182)) == []
    # AD/CD bits do not authenticate this sample and are not relied upon.
    assert _parse(_message(valid, flags=0x81B0)) == ["203.0.113.5"]


def test_all_declared_frames_and_saturation_are_fail_closed():
    valid = _rr(_OWNER, _ADDR)
    authority = _rr(_OWNER, b"opaque", kind=16)
    additional = _rr(_OWNER, _OTHER)
    complete = _message(valid, authority=(authority,), additional=(additional,))
    assert _parse(complete) == ["203.0.113.5"]
    # A complete first answer never rescues incomplete later sections.
    for packet in (
        complete[:-1], _message(valid, authority=(authority[:-2],)),
        _message(valid, valid[:-1]), _message(valid, counts=(2, 0, 0)),
        _message(valid, counts=(1, 65535, 0)), _message(valid, counts=(1, 0, 1)),
        _message(valid, additional=(_rr(b"\0", b"", kind=41, klass=512),)),
        _message(valid) + b"\0", _message(valid, _rr(_OWNER, b"x", length=4)),
        _message(valid, _rr(_OWNER, b"x", kind=1)), b"",
    ):
        assert _parse(packet) is None
    # A saturated receive buffer is unconfirmed even if framing fits exactly.
    base = _message(valid, additional=(_rr(_OWNER, b"", kind=16),))
    saturated = _message(valid, additional=(_rr(_OWNER, b"x" * (2048-len(base)), kind=16),))
    assert len(saturated) == 2048 and _parse(saturated) is None


def test_only_matching_answer_owner_and_unambiguous_cname_chain():
    valid = _rr(_OWNER, _ADDR)
    unrelated = _rr(_name(b"unrelated", b"example", b"com"), _OTHER)
    assert _parse(_message(unrelated)) == []
    assert _parse(_message(unrelated, valid)) == ["203.0.113.5"]
    assert _parse(_message(additional=(valid,))) == []
    # Prefix + suffix pointer must resolve to the actual owner.
    assert _parse(_message(_rr(b"\x03www" + _OWNER, _ADDR))) == []
    target_wire = b"\x05alias" + _SUFFIX
    cname = _rr(_OWNER, target_wire, kind=5)
    terminal = _rr(target_wire, _ADDR)
    assert _parse(_message(cname, unrelated, terminal)) == ["203.0.113.5"]
    assert _parse(_message(terminal, cname)) == ["203.0.113.5"]
    # CNAME RDATA was decoded, so a later owner may point to it directly.
    cname_data_offset = 12 + len(_QUESTION) + len(_OWNER) + 10
    cname_pointer = struct.pack(">H", 0xC000 | cname_data_offset)
    assert _parse(_message(cname, _rr(cname_pointer, _ADDR))) == ["203.0.113.5"]
    second = b"\x05final" + _SUFFIX
    assert _parse(_message(cname, _rr(target_wire, second, kind=5), _rr(second, _ADDR))) == ["203.0.113.5"]
    assert _parse(_message(cname, unrelated)) == []
    assert _parse(_message(cname, additional=(terminal,))) == []
    for packet in (
        _message(cname, valid, terminal),  # CNAME and A on this chain's same owner
        _message(cname, _rr(_OWNER, second, kind=5), terminal),
        _message(cname, _rr(target_wire, _OWNER, kind=5)),  # cycle
        _message(_rr(_OWNER, _OWNER, kind=5)),  # self cycle
        _message(_rr(_OWNER, target_wire+b"\0", kind=5), terminal),
        _message(_rr(_OWNER, target_wire[:-1], kind=5), terminal),
    ):
        assert _parse(packet) is None


def test_name_boundary_and_compression_errors_never_return_partial_a():
    valid = _rr(_OWNER, _ADDR)
    owner_offset = 12 + len(_QUESTION) + len(valid)
    for bad in (
        b"\xc0\xff",  # forward/outside
        struct.pack(">H", 0xC000|owner_offset),  # self pointer
        b"\xc0\x0d",  # inside label, not a known boundary
        b"\xc0\x00",  # DNS header rather than name
        b"\x40"+b"x"*64+b"\0",
        b"\x3f"+b"x"*63+b"\x3f"+b"x"*63+b"\x3f"+b"x"*63+b"\x3f"+b"x"*63+b"\0",
        b"\x80",
    ):
        assert _parse(_message(valid, _rr(bad, _OTHER))) is None
    assert _parse(_message(valid, question=b"\xc0\x0c"+struct.pack(">HH",1,1))) is None
    # No parser fallback to names inside opaque RDATA.
    opaque = _rr(_OWNER, _name(b"opaque", b"example", b"com"), kind=16)
    opaque_offset = 12+len(_QUESTION)+len(_OWNER)+10
    assert _parse(_message(opaque, _rr(struct.pack(">H",0xC000|opaque_offset), _ADDR))) is None


def _fake_socket(monkeypatch, replies):
    sock = Mock()
    sock.recvfrom.side_effect = [*replies, TimeoutError("synthetic timeout")]
    factory = Mock(return_value=sock)
    monkeypatch.setattr(dns.socket, "socket", factory)
    monkeypatch.setattr(dns.random, "randint", lambda *_: _ID)
    return sock, factory


def test_wrong_endpoint_question_or_frame_ignored_without_retransmission(monkeypatch):
    response = _message(_rr(_OWNER, _ADDR))
    server = "192.0.2.53"
    good = (response, (server, 53))
    bad = [
        (response, (server, 5353)), (response, (server, True)),
        (response, (server, 53, 0, 0)), (response, [server, 53]),
        (response, None), (response, ()), (response, ("198.51.100.9", 53)),
        (_message(_rr(_OWNER, _ADDR), txid=_ID+1), (server,53)),
        (_message(_rr(_OWNER, _ADDR), question=_name(b"other")+struct.pack(">HH",1,1)), (server,53)),
        (_message(_rr(_OWNER, _ADDR), flags=0x8380), (server,53)),
        (response[:-1], (server,53)),
    ]
    sock, factory = _fake_socket(monkeypatch, bad+[good])
    ips, duration = dns.query_dns(server, _NAME)
    assert ips == ["203.0.113.5"] and duration is not None
    factory.assert_called_once_with(dns.socket.AF_INET, dns.socket.SOCK_DGRAM)
    sock.sendto.assert_called_once_with(_QUERY, (server,53))
    assert sock.recvfrom.call_count == len(bad)+1
    assert all(call.args == (2048,) for call in sock.recvfrom.call_args_list)
    sock.close.assert_called_once()
    sock, factory = _fake_socket(monkeypatch, bad)
    assert dns.query_dns(server, _NAME) == ([], None)
    sock.sendto.assert_called_once_with(_QUERY, (server,53))
    sock.close.assert_called_once()


def test_matching_parse_without_relevant_a_never_supplies_comparison():
    # DNS comparison remains unconfirmed rather than treating unrelated A
    # or an empty result as a verified resolver mismatch.
    other = _message(_rr(_name(b"unrelated",b"example",b"com"), b"\x7f\0\0\1"))
    result = _parse(other)
    assert result == []
    assert dns._classify(result, [["1.1.1.1"], ["8.8.8.8"]]) == "unknown"
    good = _parse(_message(_rr(_OWNER, b"\x7f\0\0\1")))
    assert dns._classify(good, [["1.1.1.1"], ["8.8.8.8"]]) == "suspicious"


def test_bufferbloat_accepts_only_matching_a_or_cname_rtt(monkeypatch):
    server = "192.0.2.53"
    endpoint = (server, 53)
    direct = _message(_rr(_OWNER, _ADDR))
    target = b"\x05alias" + _SUFFIX
    chain = _message(_rr(_OWNER, target, kind=5), _rr(target, _ADDR))
    unrelated = _message(_rr(_name(b"unrelated", b"example", b"com"), _OTHER))
    truncated = _message(_rr(_OWNER, _ADDR), flags=0x8380)
    for response, accepted in ((direct, True), (chain, True),
                               (unrelated, False), (truncated, False)):
        sock, factory = _fake_socket(monkeypatch, [(response, endpoint)])
        rtt = load._ping_rtt(server, _NAME)
        assert (rtt is not None) == accepted
        sock.sendto.assert_called_once_with(_QUERY, endpoint)
        factory.assert_called_once_with(dns.socket.AF_INET, dns.socket.SOCK_DGRAM)
        assert max(call.args[0] for call in sock.settimeout.call_args_list) <= load.PING_TIMEOUT
        sock.close.assert_called_once()


def test_a_valid_frame_received_after_budget_is_not_a_latency_sample(monkeypatch):
    server = "192.0.2.53"
    sock, _ = _fake_socket(monkeypatch, [(_message(_rr(_OWNER, _ADDR)), (server, 53))])
    ticks = iter([0.0, 0.0, 3.0])
    monkeypatch.setattr(dns.time, "perf_counter", lambda: next(ticks, 3.0))
    parse = Mock(side_effect=AssertionError("late receive must not be parsed"))
    monkeypatch.setattr(dns, "_parse_answers", parse)
    assert dns.query_dns(server, _NAME, timeout=2.0) == ([], None)
    sock.sendto.assert_called_once_with(_QUERY, (server, 53))
    assert sock.recvfrom.call_count == 1
    parse.assert_not_called()
    sock.close.assert_called_once()

def test_receive_rtt_excludes_parser_duration_and_rejects_overbudget_parse(monkeypatch):
    server = "192.0.2.53"
    endpoint = (server, 53)
    response = _message(_rr(_OWNER, _ADDR))
    for completed, expected in ((0.8, (["203.0.113.5"], 500.0)), (3.0, ([], None))):
        sock, factory = _fake_socket(monkeypatch, [(response, endpoint)])
        ticks = iter([0.0, 0.0, 0.5, completed])
        monkeypatch.setattr(dns.time, "perf_counter", lambda: next(ticks))
        assert dns.query_dns(server, _NAME, timeout=2.0) == expected
        sock.sendto.assert_called_once_with(_QUERY, endpoint)
        factory.assert_called_once_with(dns.socket.AF_INET, dns.socket.SOCK_DGRAM)
        assert sock.recvfrom.call_count == 1
        sock.close.assert_called_once()


def test_oversized_original_query_rejected_before_name_decode(monkeypatch):
    oversized = _QUERY + b"x" * (272-len(_QUERY))
    assert len(oversized) == 272
    decode = Mock(side_effect=AssertionError("oversized query must not enter parser"))
    monkeypatch.setattr(dns, "_dns_name", decode)
    assert dns._parse_answers(_message(_rr(_OWNER, _ADDR)), oversized) is None
    decode.assert_not_called()
