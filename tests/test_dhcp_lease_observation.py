"""Source-only synthetic Python boundary tests; no real WMI/PowerShell provider."""
from unittest.mock import Mock

import pytest

from core import dhcp_lease_observation as lease


@pytest.mark.parametrize("text,expected", [
    ("1", 1), ("4294967294", 4294967294), ("0", None), ("4294967295", None),
    ("01", None), (" 1", None), ("1 ", None), ("1\n", None), ("+1", None),
    ("１", None), ("1;Get-WmiObject", None), (1, None), (True, None), (None, None),
])
def test_index(text, expected):
    assert lease.normalize_index(text) == expected


@pytest.mark.parametrize("raw,expected", [
    ({"state":"none"}, ("none","unknown","not_evaluated")),
    ({"state":"multiple"}, ("multiple","unknown","not_evaluated")),
    ({"state":"unavailable"}, ("unavailable","unknown","not_evaluated")),
    ({"state":"observed","dhcp":"enabled","timing":"expired"}, ("observed","enabled","expired")),
    ({"state":"observed","dhcp":"enabled","timing":"within_hour"}, ("observed","enabled","within_hour")),
    ({"state":"observed","dhcp":"enabled","timing":"later"}, ("observed","enabled","later")),
    ({"state":"observed","dhcp":"enabled","timing":"unknown"}, ("observed","enabled","unknown")),
    ({"state":"observed","dhcp":"unknown","timing":"not_evaluated"}, ("observed","unknown","not_evaluated")),
    ({"state":"observed","dhcp":"disabled","timing":"not_evaluated"}, ("observed","disabled","not_evaluated")),
    ({"state":"observed","dhcp":"disabled","timing":"expired"}, ("malformed","unknown","not_evaluated")),
    ({"state":"observed","dhcp":"enabled","timing":"not_evaluated"}, ("malformed","unknown","not_evaluated")),
    ({"state":"observed","dhcp":True,"timing":"later"}, ("malformed","unknown","not_evaluated")),
    ({"state":"observed","dhcp":"enabled","timing":"later","ip":"private"}, ("malformed","unknown","not_evaluated")),
    ({"state":"none","extra":1}, ("malformed","unknown","not_evaluated")),
    ({"state":"Observed"}, ("malformed","unknown","not_evaluated")),
    ({"state":"malformed"}, ("malformed","unknown","not_evaluated")),
    ([], ("malformed","unknown","not_evaluated")),
    (None, ("malformed","unknown","not_evaluated")),
])
def test_wire(raw, expected):
    result = lease.validate_result(raw)
    assert (result.state,result.dhcp,result.timing) == expected
    assert lease.valid_result(result)


@pytest.mark.parametrize("response,expected", [
    ((0,'{"state":"observed","dhcp":"enabled","timing":"later"}'),"observed"),
    ((0,'{"state":"none"}'),"none"), ((0,'{"state":"multiple"}'),"multiple"),
    ((0,'{"state":"none","state":"multiple"}'),"malformed"),
    ((0,'{"state":NaN}'),"malformed"), ((0,'x'*257),"malformed"),
    ((0,''),"malformed"), ((0,3),"malformed"),
    ((1,'{"state":"none"}'),"unavailable"), ((True,'{"state":"none"}'),"unavailable"),
])
def test_reader_fixed_bounded(monkeypatch, response, expected):
    monkeypatch.setattr(lease.pw,"IS_WINDOWS",True)
    run=Mock(return_value=response)
    monkeypatch.setattr(lease.pw,"run_ps",run)
    owner=object()
    result=lease.read_owned_dhcp_lease(owner=owner,index="4294967294")
    assert result.owner is owner and result.snapshot.state == expected
    run.assert_called_once_with(lease._READ_PS.replace("__INDEX__","4294967294"),timeout=5.0,merge_stderr=False)
    assert "__INDEX__" not in run.call_args.args[0]


@pytest.mark.parametrize("windows,index", [(False,"1"),(True,"1;echo raw"),(True,"4294967295")])
def test_no_query_if_invalid_or_nonwindows(monkeypatch, windows, index):
    monkeypatch.setattr(lease.pw,"IS_WINDOWS",windows)
    run=Mock(side_effect=AssertionError("must not query"))
    monkeypatch.setattr(lease.pw,"run_ps",run)
    owner=object()
    result=lease.read_owned_dhcp_lease(owner=owner,index=index)
    assert result.owner is owner and result.snapshot == lease.DhcpLeaseSnapshot()
    run.assert_not_called()


def test_failure_hides_raw(monkeypatch):
    monkeypatch.setattr(lease.pw,"IS_WINDOWS",True)
    run=Mock(side_effect=RuntimeError("sensitive source output"))
    monkeypatch.setattr(lease.pw,"run_ps",run)
    result=lease.read_owned_dhcp_lease(owner=object(),index="12")
    assert result.snapshot == lease.DhcpLeaseSnapshot()
    assert "sensitive" not in repr(result.snapshot)
