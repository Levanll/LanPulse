"""Pure parsing and synthetic classic status checks; no sockets or native reads."""
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from core.checks import proxy_check as proxy
from core.models import DiagnosticReport,Severity
from core.rootcause import analyze,suggested_repair_actions
from core.i18n import get_language,set_language,t

@pytest.mark.parametrize('left,right,expected', [
 ('http=127.0.0.1:7890;https=[::1]:443','http=127.0.0.1:7890;https=[::1]:443','match'),
 ('HTTP=LocalHost:80;https=[0:0:0:0:0:0:0:1]:443','https=[::1]:443;http=localhost:80','match'),
 ('EXAMPLE.invalid:8080','example.INVALID:8080','match'),
 (' http = a.invalid:80 ; HTTPS = b.invalid:443 ','https=b.invalid:443;http=a.invalid:80','match'),
 ('http=a.invalid:80;https=b.invalid:443','http=b.invalid:443;https=a.invalid:80','different'),
 ('http=a.invalid:80','https=a.invalid:80','different'),
 ('[::1]:80','127.0.0.1:80','different'),
 ('example.invalid.:80','example.invalid:80','different'),
 ('a.invalid:80','a.invalid:81','different'),
 ('a.invalid:80','http=a.invalid:80;https=a.invalid:80','unknown'),
 ('http=a.invalid:80;http=b.invalid:80','http=a.invalid:80;http=b.invalid:80','unknown'),
 ('http=a.invalid:80;a.invalid:80','http=a.invalid:80;a.invalid:80','unknown'),
 ('ftp=a.invalid:21','ftp=a.invalid:21','unknown'),
 ('socks=a.invalid:1080','socks=a.invalid:1080','unknown'),
 ('http=https://a.invalid:80','http=https://a.invalid:80','unknown'),
 ('a.invalid','a.invalid','unknown'),
 ('::1','::1','unknown'),
 ('[fe80::1%2]:80','[fe80::1%2]:80','unknown'),
 ('127.1:80','127.1:80','unknown'),
 ('0x7f000001:80','0x7f000001:80','unknown'),
 ('999.999.0.1:80','999.999.0.1:80','unknown'),
 ('a.invalid:00080','a.invalid:00080','unknown'),
 ('a.invalid:0','a.invalid:0','unknown'),
 ('a.invalid:65536','a.invalid:65536','unknown'),
 ('a.invalid:80;','a.invalid:80;','unknown'),
 ('a.invalid:80,b.invalid:80','a.invalid:80,b.invalid:80','unknown'),
 ('http=a.invalid:80\n','http=a.invalid:80','unknown'),
 ('http=用户.invalid:80','http=用户.invalid:80','unknown'),
 ('','a.invalid:80','unknown'),
 (None,'a.invalid:80','unknown'),
])
def test_static_map_comparison(left,right,expected):
    assert proxy._compare_static_proxy_maps(left,right)==expected

@pytest.mark.parametrize('server,classic,state,severity,score,advice',[
 ('http=127.0.0.1:7890;https=[::1]:443','https=[0:0:0:0:0:0:0:1]:443;http=127.0.0.1:7890','match',Severity.OK,100,False),
 ('http=127.0.0.1:7890;https=[::1]:443','http=127.0.0.1:7891;https=[::1]:443','different',Severity.INFO,96,True),
 ('http=127.0.0.1:7890;https=[::1]:443','127.0.0.1:7890','unknown',Severity.OK,100,False),
 ('http=127.0.0.1:7890','http=127.0.0.1','unknown',Severity.OK,100,False),
 ('http=a.invalid:8080','http=a.invalid:8080','match',Severity.INFO,96,False),
])
def test_enabled_actual_parser_and_report(monkeypatch,server,classic,state,severity,score,advice):
    settings=proxy.ProxySettings(enable=1,server=server)
    monkeypatch.setattr(proxy,'_read_registry',Mock(return_value=settings))
    forbidden=Mock(side_effect=AssertionError('no probe'))
    for attr in ('socket','create_connection','getaddrinfo'):
        monkeypatch.setattr(proxy.socket,attr,forbidden)
    before=get_language()
    try:
        for lang,field in (('en','Proxy Server(s):'),('zh','代理服务器：')):
            set_language(lang)
            cmd=Mock(return_value=(0,field+' '+classic))
            result=proxy.ProxyCheck().run(SimpleNamespace(allow_probe=False,cmd=cmd))
            cmd.assert_called_once_with(('netsh','winhttp','show','proxy'),timeout=15)
            metric,=[m for m in result.metrics if m.name=='metric.consistency']
            assert metric.value==t('check.proxy.static_maps.'+state) and metric.ok is None
            assert metric.note==t('check.proxy.static_maps.scope')
            assert result.severity is severity and result.evidence['winhttp']==classic
            assert result.evidence['winhttp_observed'] is True
            assert (t('check.proxy.advice.consistency') in result.advice) is advice
            report=DiagnosticReport(results=[result]);assert report.score==score
            assert not analyze(report.results).root_causes
            assert result.action_ids==suggested_repair_actions(report)==[]
            assert '⟦' not in metric.value+metric.note
    finally:
        set_language(before)
    forbidden.assert_not_called()

def test_unknown_toggle_direct_and_failed_classic_preserve_boundaries(monkeypatch):
    forbidden=Mock(side_effect=AssertionError("no probe"))
    for attr in ("socket","create_connection","getaddrinfo"):
        monkeypatch.setattr(proxy.socket,attr,forbidden)
    settings=proxy.ProxySettings(enable=2,server="http=127.0.0.1:7890")
    reg=Mock(return_value=settings)
    monkeypatch.setattr(proxy,"_read_registry",reg)
    cmd=Mock(return_value=(0,"Proxy Server(s): http=127.0.0.1:7890"))
    result=proxy.ProxyCheck().run(SimpleNamespace(allow_probe=False,cmd=cmd))
    metric,=[m for m in result.metrics if m.name=="metric.consistency"]
    assert metric.ok is None and metric.value==t("check.proxy.static_maps.unknown")
    assert result.severity is Severity.INFO and not result.action_ids
    reg.return_value=proxy.ProxySettings(enable=0,server="http=127.0.0.1:7890")
    result=proxy.ProxyCheck().run(SimpleNamespace(allow_probe=False,cmd=cmd))
    assert not [m for m in result.metrics if m.name=="metric.consistency"]
    reg.return_value=proxy.ProxySettings(enable=1,server="http=127.0.0.1:7890")
    cmd.return_value=(0,"Direct access (no proxy server).")
    result=proxy.ProxyCheck().run(SimpleNamespace(allow_probe=False,cmd=cmd))
    metric,=[m for m in result.metrics if m.name=="metric.consistency"]
    assert metric.value==t("status.unset") and metric.ok is None
    cmd.return_value=(1,"synthetic failure")
    result=proxy.ProxyCheck().run(SimpleNamespace(allow_probe=False,cmd=cmd))
    metric,=[m for m in result.metrics if m.name=="metric.consistency"]
    assert metric.value==t("check.proxy.winhttp_unverified") and metric.ok is None
    assert result.severity is Severity.INFO and not result.action_ids
    forbidden.assert_not_called()
