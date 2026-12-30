"""Synthetic local DNS configuration evidence only; no real provider or DNS query."""
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import base64
import json
import subprocess

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw, doh_correlation as doh


def payload(**kwargs):
    return {"state":"observed", **dict.fromkeys(doh._KEYS, 0), "catalog_cap":False, "interface_cap":False, **kwargs}


def complete_payload():
    return payload(catalog_rows=4,catalog_unique=4,interface_rows=2,valid_address_occurrences=5,configured_unique=5,
                   no_observed_catalog_match=1,matched_auto_true_fallback_true=1,matched_auto_true_fallback_false=1,matched_auto_false=2)


def partial_payload():
    return payload(catalog_rows=2,catalog_unique=1,catalog_duplicate_occurrences=1,interface_rows=2,invalid_interface_rows=1,
                   valid_address_occurrences=3,configured_unique=2,configured_duplicate_occurrences=1,invalid_address_items=1,
                   no_observed_catalog_match=1,ambiguous_catalog_key=1)


def capped_payload():
    return payload(catalog_rows=1,catalog_unique=1,interface_rows=128,interface_cap=True,oversized_interface_rows=1,
        valid_address_occurrences=2032,configured_unique=1,configured_duplicate_occurrences=2031,matched_auto_true_fallback_false=1)


def catalog_cap_payload():
    return {"state":"catalog_capped"}


def catalog_bad_payload():
    return {"state":"catalog_malformed"}


def test_closed_catalog_interface_and_unique_counts():
    for raw,key in [
        (payload(),"empty"),(complete_payload(),"result"),(partial_payload(),"partial"),(capped_payload(),"partial_capped"),
        (catalog_cap_payload(),"catalog_capped"),(catalog_bad_payload(),"catalog_malformed"),
        (payload(interface_rows=2),"empty"),
        (payload(interface_rows=1,valid_address_occurrences=1,configured_unique=1,no_observed_catalog_match=1),"unmatched"),
        (payload(interface_rows=1,invalid_address_items=1),"partial"),
        (payload(interface_rows=1,invalid_interface_rows=1),"partial"),
        (payload(interface_rows=1,oversized_interface_rows=1),"partial_capped"),
        (payload(catalog_rows=1,catalog_unique=1,interface_rows=1,valid_address_occurrences=2,configured_unique=1,configured_duplicate_occurrences=1,matched_auto_unknown=1),"partial"),
        (payload(catalog_rows=1,catalog_unique=1,interface_rows=1,valid_address_occurrences=1,configured_unique=1,matched_auto_true_fallback_unknown=1),"partial"),
        *[({"state":x},x) for x in doh._FAILURES[2:]],
    ]:
        result=doh.validate_result(raw)
        assert doh.valid_result(result) and doh.status_key(result)==key
        if result.state=="observed":
            assert result.catalog_rows==result.catalog_unique+result.catalog_duplicate_occurrences+result.catalog_invalid_address
            assert result.valid_address_occurrences==result.configured_unique+result.configured_duplicate_occurrences
            assert result.configured_unique==sum(getattr(result,k) for k in doh._MATCH_KEYS)
    assert doh.status_key(doh.DohSnapshot())=="unavailable"
    assert doh.status_key(doh.DohSnapshot("malformed"))=="malformed"
    for bad in (None,[],{},True,{"state":"unavailable"},{"state":"catalog_unavailable","catalog_rows":1},
                payload(catalog_rows=257,catalog_unique=257),payload(catalog_rows=1),
                payload(catalog_rows=1,catalog_duplicate_occurrences=1),payload(catalog_rows=1,catalog_unique=1,catalog_cap=True),
                payload(catalog_rows=2,catalog_unique=1,catalog_invalid_address=1,interface_rows=1,valid_address_occurrences=1,configured_unique=1,catalog_unconfirmed=1),
                payload(catalog_rows=256,catalog_unique=1,catalog_duplicate_occurrences=255,catalog_cap=True,interface_rows=1,valid_address_occurrences=1,configured_unique=1,catalog_unconfirmed=1),
                payload(interface_rows=1,valid_address_occurrences=1,configured_unique=1,ambiguous_catalog_key=1),
                payload(interface_rows=1,valid_address_occurrences=1,configured_unique=1,matched_auto_false=1),
                payload(catalog_rows=1,catalog_unique=1,interface_rows=1,valid_address_occurrences=2,configured_unique=2,matched_auto_false=2),
                payload(catalog_rows=2,catalog_unique=1,catalog_duplicate_occurrences=1,interface_rows=1,valid_address_occurrences=1,configured_unique=1,matched_auto_false=1),
                payload(catalog_rows=3,catalog_unique=2,catalog_duplicate_occurrences=1,interface_rows=1,valid_address_occurrences=2,configured_unique=2,matched_auto_false=1,matched_auto_unknown=1),
                payload(interface_rows=129,invalid_interface_rows=129),payload(interface_rows=1,invalid_interface_rows=1,oversized_interface_rows=1),
                payload(interface_rows=1,oversized_interface_rows=1,valid_address_occurrences=1,configured_unique=1,no_observed_catalog_match=1),
                payload(interface_rows=1,valid_address_occurrences=17,configured_unique=17,no_observed_catalog_match=17),
                payload(interface_rows=1,valid_address_occurrences=1,configured_duplicate_occurrences=1),
                payload(interface_rows=1,valid_address_occurrences=1,configured_unique=1),
                payload(interface_rows=1,valid_address_occurrences=1,configured_unique=1,catalog_unconfirmed=1),
                payload(interface_rows=127,invalid_interface_rows=127,interface_cap=True),{**payload(),"ServerAddress":"PRIVATE"}):
        assert doh.validate_result(bad)==doh.DohSnapshot("malformed"),bad
    for key in doh._KEYS:
        for bad in (True,False,0.0,"0",None,[],{},-1,2049):
            assert doh.validate_result({**payload(),key:bad})==doh.DohSnapshot("malformed")
    for key in ("catalog_cap","interface_cap"):
        for bad in (0,1,"false",None,[],{}):
            assert doh.validate_result({**payload(),key:bad})==doh.DohSnapshot("malformed")
    assert not doh.valid_result(doh.DohSnapshot("catalog_unavailable",catalog_rows=1))


def test_fixed_local_commands_timeout_and_closed_output(monkeypatch):
    expected=complete_payload();run=Mock(return_value=(0,json.dumps(expected)))
    monkeypatch.setattr(pw,"run_ps",run);owner=object()
    assert doh.read_owned_doh_correlation(owner=owner)==doh.DohReadResult(owner,doh.validate_result(expected))
    run.assert_called_once_with(doh._READ_PS,timeout=5.0,merge_stderr=False)
    script=run.call_args.args[0]
    assert script.count("Get-DnsClientDohServerAddress -ErrorAction Stop | Select-Object -First 257")==1
    assert script.count("Get-DnsClientServerAddress -ErrorAction Stop | Select-Object -First 129")==1
    assert script.index("$catalog=Read-DohCatalog")<script.index("$rows=@(Get-DnsClientServerAddress")
    for forbidden in ("DohTemplate", "InterfaceAlias", "InterfaceIndex", "InstanceID", "ComputerName", "CimSession", "Credential",
                      "Resolve-DnsName", "Set-DnsClient", "Add-DnsClient", "Remove-DnsClient", "Get-DnsClientNrptPolicy", "GetHostAddresses"):
        assert forbidden not in script
    for code in (-1,-2,1,False):
        run.return_value=(code,"PRIVATE");assert doh.read_doh_correlation()==doh.DohSnapshot()
    for state in doh._FAILURES[2:]:
        run.return_value=(0,json.dumps({"state":state}));assert doh.read_doh_correlation()==doh.DohSnapshot(state)
    duplicate=json.dumps(expected)[:-1]+',"interface_rows":2}'
    for out in (None,"","PRIVATE","x"*2049,duplicate,json.dumps({**expected,"DohTemplate":"PRIVATE"})):
        run.return_value=(0,out);assert doh.read_doh_correlation()==doh.DohSnapshot("malformed")
    run.side_effect=RuntimeError("PRIVATE");assert doh.read_doh_correlation()==doh.DohSnapshot()


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows synthetic CIM rows, literal parser and stubbed wrapper only")
def test_windows_synthetic_cim_literal_matching_flags_and_caps():
    script64=base64.b64encode((pw._PS_PREFIX+doh._READ_PS).encode()).decode()
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+script64+"'));"
            "$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};exit 0")
    exe=pw._powershell_exe();assert exe
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert result.returncode==0
    fixture=r"""
$ErrorActionPreference='Stop'
function Get-DnsClientDohServerAddress {throw 'live provider forbidden'}
function Get-DnsClientServerAddress {throw 'live provider forbidden'}
function New-CatalogRow {
    param($Address='192.0.2.1',$Auto=$true,$Fallback=$false,
          $Class='MSFT_DNSClientDohServerAddress',$Namespace='root/StandardCimv2',$BadAddress=$false,$BadAuto=$false,$MissingFallback=$false)
    $r=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$Namespace)
    $f=[Microsoft.Management.Infrastructure.CimFlags]::None
    if($BadAddress){[void]$r.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('ServerAddress',[uint32]1,'UInt32',$f))}
    else{[void]$r.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('ServerAddress',$Address,'String',$f))}
    if($BadAuto){[void]$r.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('AutoUpgrade','false','String',$f))}
    else{[void]$r.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('AutoUpgrade',[bool]$Auto,'Boolean',$f))}
    if(-not $MissingFallback){[void]$r.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('AllowFallbackToUdp',[bool]$Fallback,'Boolean',$f))}
    [void]$r.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('DohTemplate','PRIVATE_TEMPLATE','String',$f))
    $r
}
function New-ConfigRow {
    param([string[]]$Addresses=@(),$Class='MSFT_DNSClientServerAddress',$Namespace='root/StandardCimv2',$BadType=$false,$Missing=$false)
    $r=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$Namespace)
    $f=[Microsoft.Management.Infrastructure.CimFlags]::None
    if($BadType){[void]$r.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('ServerAddresses','192.0.2.1','String',$f))}
    elseif(-not $Missing){[void]$r.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('ServerAddresses',$Addresses,'StringArray',$f))}
    [void]$r.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('InterfaceAlias','PRIVATE_ALIAS','String',$f))
    $r
}
# Canonical byte match without accepting alternative IPv4, dotted IPv6 or scope.
if((Get-LiteralKey '2001:DB8::1') -cne (Get-LiteralKey '2001:0db8:0:0:0:0:0:1') -or
   (Get-LiteralKey '2001:db8::1') -ceq (Get-LiteralKey '2001:db8::2') -or
   $null -eq (Get-LiteralKey '::1') -or $null -eq (Get-LiteralKey '127.0.0.1') -or
   $null -eq (Get-LiteralKey '192.0.2.1')){throw 'Literal canonical key mismatch'}
foreach($bad in @($null,1,'','2001:db8:::1','2001:db8::1%4','fe80::1','169.254.1.1',
                  '::ffff:c000:201','::ffff:192.0.2.1','::c000:201','2001:db8::192.0.2.1',
                  '192.000.2.1','192.0.2','0xc0000201','3221225985','192.0.2.256','192.0.2.1 ',
                  ' 192.0.2.1','[2001:db8::1]','0.0.0.0','::','ff00::1','255.255.255.255','PRIVATE')){
    if($null -ne (Get-LiteralKey $bad)){throw 'Rejected address form accepted'}
}
$a=New-CatalogRow -Fallback $true
$b=New-CatalogRow -Address '2001:db8::1'
$c=New-CatalogRow -Address '192.0.2.3' -Auto $false -Fallback $true
$d=New-CatalogRow -Address '192.0.2.4' -Auto $false -MissingFallback $true
$e=New-CatalogRow -Address '2001:db8::2'
$f=New-CatalogRow -Address '2001:0DB8:0:0:0:0:0:2' -Auto $false
$g=New-CatalogRow -Address '192.0.2.5' -BadAuto $true
$h=New-CatalogRow -Address '192.0.2.6' -MissingFallback $true
$catalog=Read-DohCatalog @($a,$b,$c,$d,$e,$f,$g,$h)
if($catalog.catalog_rows -ne 8 -or $catalog.catalog_unique -ne 7 -or
   $catalog.catalog_duplicate_occurrences -ne 1 -or $catalog.catalog_invalid_address -ne 0){throw 'Catalog coverage mismatch'}
$x=New-ConfigRow -Addresses @('192.0.2.1','2001:0DB8:0:0:0:0:0:1','192.0.2.3','192.0.2.4','2001:db8::2','192.0.2.9','192.000.2.1','192.0.2.1','192.0.2.5','192.0.2.6')
$y=New-ConfigRow -Addresses @('2001:db8::1')
$z=New-ConfigRow -Addresses @()
$r=Project-DohCorrelation $catalog @($x,$y,$z,(New-ConfigRow -BadType $true),(New-ConfigRow -Class 'MSFT_Other'),(New-ConfigRow -Namespace 'root/Other'),(New-ConfigRow -Missing $true))
if($r.interface_rows -ne 7 -or $r.invalid_interface_rows -ne 4 -or $r.valid_address_occurrences -ne 10 -or
   $r.configured_unique -ne 8 -or $r.configured_duplicate_occurrences -ne 2 -or $r.invalid_address_items -ne 1 -or
   $r.matched_auto_true_fallback_true -ne 1 -or $r.matched_auto_true_fallback_false -ne 1 -or
   $r.matched_auto_false -ne 2 -or $r.matched_auto_unknown -ne 1 -or $r.matched_auto_true_fallback_unknown -ne 1 -or
   $r.ambiguous_catalog_key -ne 1 -or $r.no_observed_catalog_match -ne 1){throw 'Correlation counts mismatch'}
foreach($bad in @((New-CatalogRow -BadAddress $true),(New-CatalogRow -Address 'fe80::1'),(New-CatalogRow -Class 'MSFT_Other'),
                  (New-CatalogRow -Namespace 'root/Other'),[pscustomobject]@{ServerAddress='192.0.2.1'})){
    $invalid=Read-DohCatalog @($a,$bad)
    $p=Project-DohCorrelation $invalid @($x)
    if($invalid.catalog_invalid_address -ne 1 -or $p.state -ne 'catalog_malformed' -or $p.Count -ne 1){throw 'Malformed catalog yielded correlation'}
}
$many=@(1..257 | ForEach-Object {$a});$capped=Read-DohCatalog $many;$p=Project-DohCorrelation $capped @($x)
if(-not $capped.catalog_cap -or $capped.catalog_rows -ne 256 -or $p.state -ne 'catalog_capped' -or $p.Count -ne 1){throw 'Catalog cap yielded correlation'}
$long=New-ConfigRow -Addresses ([string[]]@(1..17 | ForEach-Object {'192.0.2.1'}))
$many=@($long)+@(1..128 | ForEach-Object {$x});$p=Project-DohCorrelation $catalog $many
if($p.interface_rows -ne 128 -or -not $p.interface_cap -or $p.oversized_interface_rows -ne 1 -or
   $p.valid_address_occurrences -ne 1143 -or $p.configured_unique -ne 8 -or $p.configured_duplicate_occurrences -ne 1135){throw 'Interface/address cap mismatch'}
$p=Project-DohCorrelation (Read-DohCatalog @()) @($x)
if($p.catalog_rows -ne 0 -or $p.configured_unique -ne 8 -or $p.no_observed_catalog_match -ne 8 -or $p.invalid_address_items -ne 1){throw 'Empty catalog handling mismatch'}
$r | ConvertTo-Json -Compress

"""
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",doh._PROJECT_PS+fixture],capture_output=True,text=True,timeout=20)
    assert result.returncode==0 and "PRIVATE" not in result.stdout and "192.0.2" not in result.stdout and "2001:db8" not in result.stdout
    expected=payload(catalog_rows=8,catalog_unique=7,catalog_duplicate_occurrences=1,
        interface_rows=7,invalid_interface_rows=4,valid_address_occurrences=10,configured_unique=8,configured_duplicate_occurrences=2,
        invalid_address_items=1,matched_auto_true_fallback_true=1,matched_auto_true_fallback_false=1,matched_auto_false=2,
        matched_auto_unknown=1,matched_auto_true_fallback_unknown=1,ambiguous_catalog_key=1,no_observed_catalog_match=1)
    assert doh.validate_result(json.loads(result.stdout))==doh.validate_result(expected)
    # Verify the full wrapper's two unqualified commands are shadowed in this
    # disposable process. Outer counters prove unavailable or incomplete catalogs made no second read.
    wrapper=fixture[:fixture.index('# Canonical byte match')]+r"""
function Get-DnsClientDohServerAddress {
    [CmdletBinding()] param()
    $script:catalogCalls++
    $script:catalogCorrect=($PSBoundParameters['ErrorAction'] -eq 'Stop')
    if($script:mode -eq 'throws'){throw 'synthetic catalog failure'}
    if($script:mode -eq 'malformed'){New-CatalogRow -BadAddress $true;return}
    if($script:mode -eq 'capped'){1..257 | ForEach-Object {New-CatalogRow};return}
    New-CatalogRow
}
function Get-DnsClientServerAddress {
    [CmdletBinding()] param()
    $script:configCalls++
    $script:configCorrect=($PSBoundParameters['ErrorAction'] -eq 'Stop')
    if($script:mode -eq 'configthrows'){throw 'synthetic configuration failure'}
    New-ConfigRow -Addresses @('192.0.2.1')
}
foreach($name in @('Get-DnsClientDohServerAddress','Get-DnsClientServerAddress')){
    if((Get-Command -Name $name).CommandType -ne 'Function'){throw 'Stub missing; do not run wrapper'}
}
foreach($case in @('throws','malformed','capped','configthrows','success')) {
    $script:mode=$case;$script:catalogCalls=0;$script:configCalls=0;$script:catalogCorrect=$false;$script:configCorrect=$false
    $result=@(
"""+doh._READ_PS+r"""
    )
    if($script:catalogCalls -ne 1 -or -not $script:catalogCorrect -or $result.Count -ne 1){throw 'Wrapper catalog call mismatch'}
    if($case -in @('throws','malformed','capped')) {
        if($script:configCalls -ne 0){throw 'Read interface despite invalid catalog'}
    } elseif($script:configCalls -ne 1 -or -not $script:configCorrect){throw 'Wrapper config call mismatch'}
    $result[0]
}
"""
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",wrapper],capture_output=True,text=True,timeout=20)
    assert result.returncode==0 and "PRIVATE" not in result.stdout
    outputs=[json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    assert [doh.validate_result(x) for x in outputs]==[
        doh.DohSnapshot("catalog_unavailable"),
        doh.DohSnapshot("catalog_malformed"),doh.DohSnapshot("catalog_capped"),doh.DohSnapshot("config_unavailable"),
        doh.validate_result(payload(catalog_rows=1,catalog_unique=1,interface_rows=1,valid_address_occurrences=1,configured_unique=1,matched_auto_true_fallback_false=1))]


def test_bilingual_config_only_and_distinct_coverage():
    old=i18n.get_language()
    try:
        for lang in ("zh","en"):
            i18n.set_language(lang)
            lines=doh.display_lines(doh.validate_result(complete_payload()))
            assert lines[0]==i18n.t("doh_correlation.result")
            assert lines[1]==i18n.t("doh_correlation.catalog_counts",catalog_rows=4,catalog_invalid_address=0,catalog_unique=4,catalog_duplicate_occurrences=0)
            assert lines[2]==i18n.t("doh_correlation.catalog_cap_no")
            assert lines[4]==i18n.t("doh_correlation.row_cap_no")
            assert lines[-2]==i18n.t("doh_correlation.flag_counts",**{key:complete_payload()[key] for key in doh._MATCH_KEYS})
            assert doh.display_lines(doh.validate_result(capped_payload()))[4]==i18n.t("doh_correlation.row_cap_yes")
            assert doh.display_lines(doh.validate_result(catalog_cap_payload()))==[i18n.t("doh_correlation.catalog_capped"),i18n.t("doh_correlation.caution")]
            assert lines[-1]==i18n.t("doh_correlation.caution")
            for state in doh._FAILURES:
                assert doh.display_lines(doh.DohSnapshot(state))==[i18n.t("doh_correlation."+state),i18n.t("doh_correlation.caution")]
    finally:i18n.set_language(old)


def _inspect_dialog(page,expected,*,clear=False):
    from PySide6.QtCore import QPoint,QTimer
    from PySide6.QtGui import QTextCursor
    from PySide6.QtWidgets import QApplication,QPlainTextEdit
    app=QApplication.instance();errors=[];seen=[]
    assert page.btn_doh_details.isEnabled()
    def inspect():
        seen.append(True)
        try:
            dialog=app.activeModalWidget();assert dialog is page._doh_dialog
            view=dialog.findChild(QPlainTextEdit)
            assert view.isReadOnly() and view.isVisible()
            assert view.toPlainText()==expected and view.accessibleName()==i18n.t("doh_correlation.details")
            guidance = (("不代表实际 DNS 加密或明文流量", "浏览器安全 DNS 设置", "DNS 服务器分配", "先咨询 IT", "不要为排障关闭加密 DNS 或启用未加密回退",
                         "预置但未使用的条目", "已断开及虚拟接口", "不代表当前连接使用该服务器")
                        if i18n.get_language()=="zh" else
                        ("not actual encrypted or unencrypted DNS traffic", "browser’s Secure DNS setting", "DNS server assignment",
                         "ask IT", "do not disable encrypted DNS or enable unencrypted fallback",
                         "preinstalled but unused entries", "disconnected and virtual interfaces", "does not establish that the current connection uses the server"))
            assert all(fragment in view.toPlainText() for fragment in guidance)
            assert dialog.width()<=max(570,page.window().width())
            assert dialog.height()<=max(400,page.window().height())
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(0,0)))
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(view.width()-1,view.height()-1)))
            assert view.horizontalScrollBar().maximum()==0
            view.moveCursor(QTextCursor.MoveOperation.End);app.processEvents()
            # Cursor movement may leave the caret visible one scrollbar step
            # before the maximum. Verify the actual scrollbar can reach its
            # end and the final text remains visible, not a pixel assumption.
            bar=view.verticalScrollBar();bar.setValue(bar.maximum());app.processEvents()
            assert bar.value()==bar.maximum() and view.viewport().rect().intersects(view.cursorRect())
            if clear:page.clear_doh_correlation()
        except BaseException as exc:errors.append(exc)
        finally:
            dialog=app.activeModalWidget()
            if dialog is not None:dialog.reject()
    QTimer.singleShot(0,inspect)
    page.btn_doh_details.click()
    assert seen==[True] and page._doh_dialog is None and not errors,errors


def test_qt_explicit_read_partial_stale_cancel_clear_and_language(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QSignalSpy
    from app.ui.pages.scenario import ScenarioPage
    forbidden=Mock(side_effect=AssertionError("no live read"));monkeypatch.setattr(pw,"run_ps",forbidden)
    app=QApplication.instance() or QApplication(["doh-profile","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language();sentinel=object();page=ScenarioPage(SimpleNamespace(report=sentinel))
    try:
        page.resize(813,700);page.show();app.processEvents()
        reads=QSignalSpy(page.doh_correlation_requested);stops=QSignalSpy(page.doh_correlation_stop_requested)
        assert reads.count()==0 and not page.btn_doh_details.isEnabled()
        page.btn_doh_correlation.click();assert reads.count()==1
        owner=object();assert page.begin_doh_correlation(owner)
        assert not page.btn_doh_correlation.isEnabled() and page.btn_doh_stop.isEnabled()
        page.finish_doh_correlation(object(),doh.validate_result(complete_payload()))
        assert page._doh_correlation is None
        page.finish_doh_correlation(owner,doh.validate_result(partial_payload()))
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert page.doh_correlation_status.text()==i18n.t("doh_correlation.partial")
            _inspect_dialog(page,"\n".join(doh.display_lines(doh.validate_result(partial_payload()))))
            assert reads.count()==1
        owner=object();assert page.begin_doh_correlation(owner)
        assert page._doh_correlation is None and not page.btn_doh_details.isEnabled()
        page.btn_doh_stop.click();assert stops.count()==1
        page.stop_doh_correlation(owner);page.finish_doh_correlation(owner,doh.validate_result(complete_payload()))
        assert page._doh_correlation is None and page.doh_correlation_status.text()==i18n.t("doh_correlation.cancelled")
        for lang in ("zh", "en"):
            i18n.set_language(lang);page.retranslate()
            for value,key in (
                (doh.validate_result(payload()),"empty"),
                (doh.validate_result(capped_payload()),"partial_capped"),
                (doh.validate_result(partial_payload()),"partial"),
                (doh.validate_result(catalog_cap_payload()),"catalog_capped"),
                (doh.validate_result(catalog_bad_payload()),"catalog_malformed"),
                (doh.DohSnapshot("catalog_unavailable"),"catalog_unavailable"),
                (doh.DohSnapshot("config_unavailable"),"config_unavailable"),
                (doh.validate_result(payload(interface_rows=1,valid_address_occurrences=1,configured_unique=1,no_observed_catalog_match=1)),"unmatched"),
                (doh.DohSnapshot("malformed"),"malformed"),
                (doh.DohSnapshot(),"unavailable"),
            ):
                owner=object();assert page.begin_doh_correlation(owner)
                page.finish_doh_correlation(owner,value)
                assert page.doh_correlation_status.text()==i18n.t("doh_correlation."+key)
                _inspect_dialog(page,"\n".join(doh.display_lines(value)),clear=True)
                assert not page.btn_doh_details.isEnabled() and page._doh_correlation is None
                assert reads.count()==1
        page.finish_doh_correlation(owner,doh.validate_result(complete_payload()))
        assert page._doh_correlation is None and page.state.report is sentinel
        forbidden.assert_not_called()
    finally:page.close();page.deleteLater();i18n.set_language(old);app.processEvents()


def test_shared_runner_busy_refusal_and_owner_mismatch():
    from app.ui import main_window as mw
    runner=Mock(busy=True);runner.run.return_value=True;runner.cancel.return_value=True
    page=Mock();page.begin_doh_correlation.return_value=True
    w=SimpleNamespace(_closing=False,_runner=runner,_pending_kind="repair",_doh_owner=None,scenario_page=page,toast=Mock())
    w._peer_admission_depth = 0
    w._peer_begin = lambda begin, *args: mw.MainWindow._peer_begin(w, begin, *args)
    w._finish_doh_correlation=lambda *a,**k:mw.MainWindow._finish_doh_correlation(w,*a,**k)
    mw.MainWindow._on_doh_correlation_requested(w)
    page.begin_doh_correlation.assert_not_called();runner.run.assert_not_called()
    runner.busy=False
    mw.MainWindow._on_doh_correlation_requested(w)
    owner=w._doh_owner
    runner.run.assert_called_once_with(mw.read_owned_doh_correlation,owner=owner)
    mw.MainWindow._on_doh_correlation_stop_requested(w)
    page.stop_doh_correlation.assert_called_once_with(owner)
    runner.cancel.assert_called_once()
    mw.MainWindow._dispatch_task_done(w,doh.DohReadResult(object(),doh.validate_result(complete_payload())))
    page.finish_doh_correlation.assert_called_once_with(owner,doh.DohSnapshot("malformed"))
    runner.run.return_value=False
    mw.MainWindow._on_doh_correlation_requested(w)
    assert w._doh_owner is None and w._pending_kind==""
    assert page.finish_doh_correlation.call_args.args[1]==doh.DohSnapshot()


def test_actual_main_min_window_both_locales_overflow_safe_no_probes(tmp_path,monkeypatch):
    import socket
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["doh-profile-main","-platform","offscreen"])
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    forbidden=Mock(side_effect=AssertionError("network/native call"))
    for obj,attr in ((pw,"run_ps"),(socket,"socket"),(socket,"getaddrinfo")):
        monkeypatch.setattr(obj,attr,forbidden)
    entered=Event();release=Event();calls=[]
    expected=doh.validate_result(capped_payload())
    def fake_read(*,owner):
        calls.append(owner)
        if len(calls)>1:
            entered.set()
            assert release.wait(5)
        return doh.DohReadResult(owner,expected)
    monkeypatch.setattr(mw,"read_owned_doh_correlation",fake_read)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs)
    window.show();window.switch_page(window.PAGE_SCENARIO);window.resize(1080,700)
    page=window.scenario_page;finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    old=i18n.get_language()
    try:
        assert not calls
        page.btn_doh_correlation.click()
        assert window._runner.wait(1000);app.processEvents()
        assert page._doh_correlation==expected and finished.count()==1
        scroll=page._scenario_scroll
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            prior=scroll.widget().minimumWidth()
            scroll.widget().setMinimumWidth(scroll.viewport().width()+80);app.processEvents()
            assert scroll.widget().width()>scroll.viewport().width()
            scroll.horizontalScrollBar().setValue(0)
            for control in (page.doh_correlation_hint,page.btn_doh_correlation,page.btn_doh_stop,
                            page.btn_doh_details,page.btn_doh_clear,page.doh_correlation_status):
                scroll.ensureWidgetVisible(control);app.processEvents()
                assert control.isVisible()
                assert control.mapTo(scroll.viewport(),QPoint(0,0)).x()>=0
                assert control.mapTo(scroll.viewport(),QPoint(control.width()-1,0)).x()<scroll.viewport().width()
            _inspect_dialog(page,"\n".join(doh.display_lines(expected)))
            assert len(calls)==1
            scroll.widget().setMinimumWidth(prior);app.processEvents()
        page.btn_doh_correlation.click();assert entered.wait(5)
        page.btn_doh_stop.click();release.set()
        assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==1 and page._doh_correlation is None
        entered.clear();release.clear();page.btn_doh_correlation.click();assert entered.wait(5)
        assert not window.close()
        release.set();assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==2 and not window.isVisible() and page._doh_correlation is None
        assert len(calls)==3 and state.report is None and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()
