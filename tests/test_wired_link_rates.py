"""Synthetic wired link projections; no actual adapter/provider queries."""
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import base64
import json
import subprocess

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw, wired_link_rates as wired


def pair(rx=None, tx=None, auth_indicator=None):
    return dict(rx=rx, tx=tx, auth_indicator=auth_indicator)


def payload(total=0, invalid=0, excluded=0, medium_unknown=0, connection_unknown=0,
            disconnected=0, connected=0, capped=False, pairs=None):
    return dict(total=total, invalid=invalid, excluded=excluded, medium_unknown=medium_unknown,
                connection_unknown=connection_unknown, disconnected=disconnected, connected=connected,
                capped=capped, pairs=[] if pairs is None else pairs)


def complete_payload():
    return payload(4, excluded=1, disconnected=1, connected=2,
                   pairs=[pair(100_000_000, 1_000_000_000), pair(2_500_000_000, 2_500_000_000)])


def test_strict_closed_coverage_and_uint64_independence():
    max_rate = (1 << 64) - 2
    for raw, key in [
        (payload(), "empty"), (complete_payload(), "result"),
        (payload(2, excluded=1, disconnected=1), "no_connected"),
        (payload(3, invalid=1, medium_unknown=1, connection_unknown=1), "unknown"),
        (payload(1, connected=1, pairs=[pair()]), "unknown"),
        (payload(1, connected=1, pairs=[pair(None, 100)]), "partial"),
        (payload(1, connected=1, pairs=[pair(100, None)]), "partial"),
        (payload(2, disconnected=1, connected=1, pairs=[pair(1, max_rate)]), "result"),
        (payload(2, invalid=1, connected=1, pairs=[pair(10, 20)]), "partial"),
        (payload(64, connected=64, capped=True, pairs=[pair(max_rate, max_rate)] * 64), "capped"),
    ]:
        result = wired.validate_result(raw)
        assert wired.valid_result(result) and wired.status_key(result) == key
        assert result.total == sum(getattr(result, k) for k in wired._COUNT_KEYS[1:])
        assert len(result.pairs) == result.connected
    assert wired.status_key(wired.WiredSnapshot()) == "unavailable"
    assert wired.status_key(wired.WiredSnapshot("malformed")) == "malformed"
    for raw in (None, [], {}, True, payload(65, invalid=65), payload(1), payload(0, capped=True),
                payload(63, invalid=63, capped=True), payload(1, connected=1),
                payload(0, pairs=[pair(1, 1)]), payload(1, connected=1, pairs=[1]),
                payload(1, connected=1, pairs=[dict(rx=1, tx=2, name="PRIVATE")]),
                payload(1, connected=1, pairs=[dict(rx=1)]), payload(1, connected=1, pairs=pair(1, 1)),
                payload(64, connected=64, pairs=[pair(1, 1)] * 65), {**payload(), "name": "PRIVATE"}):
        assert wired.validate_result(raw) == wired.WiredSnapshot("malformed")
    for key in wired._COUNT_KEYS:
        for bad in (True, False, 0.0, "0", None, [], {}, -1, 65):
            assert wired.validate_result({**payload(), key: bad}) == wired.WiredSnapshot("malformed")
    for bad in (True, False, 0, -1, 1.0, "100", [], {}, (1 << 64) - 1, 1 << 64):
        for p in (pair(bad, 1), pair(1, bad)):
            assert wired.validate_result(payload(1, connected=1, pairs=[p])) == wired.WiredSnapshot("malformed")
    for bad in (0, 1, "true", None, [], {}):
        assert wired.validate_result(payload(capped=bad)) == wired.WiredSnapshot("malformed")
    assert not wired.valid_result(wired.WiredSnapshot("unavailable", total=1))
    assert not wired.valid_result(wired.WiredSnapshot("observed", connected=1, total=1, pairs=(pair(1, 1),)))


def test_default_port_indicator_strict_independent_of_speed():
    for flag in ("reported", "not_reported", None):
        for rx, tx, status in ((None, None, "unknown"), (1, None, "partial"), (1, 2, "result")):
            raw = payload(1, connected=1, pairs=[pair(rx, tx, flag)])
            value = wired.validate_result(raw)
            assert value.pairs == (wired.WiredRatePair(rx, tx, flag),)
            assert wired.valid_result(value) and wired.status_key(value) == status
    for bad in (True, False, 0, 1, 2, 1.0, "", "Reported", "authenticated", [],
                {}, "reported ", "PRIVATE"):
        raw = payload(1, connected=1, pairs=[pair(1, 2, bad)])
        assert wired.validate_result(raw) == wired.WiredSnapshot("malformed")
        value = wired.WiredSnapshot("observed", total=1, connected=1,
                                   pairs=(wired.WiredRatePair(1, 2, bad),))
        assert not wired.valid_result(value)
    for bad in ({"rx": 1, "tx": 2},
                {**pair(1, 2, "reported"), "oper_status": 2},
                {**pair(1, 2, "reported"), "identity": "PRIVATE"}):
        assert wired.validate_result(payload(1, connected=1, pairs=[bad])) == wired.WiredSnapshot("malformed")
    worst = payload(64, connected=64, capped=True,
                    pairs=[pair((1 << 64) - 2, (1 << 64) - 2, "not_reported")] * 64)
    assert len(json.dumps(worst)) <= 8192
    assert wired.status_key(wired.validate_result(worst)) == "capped"


def test_fixed_local_read_timeout_and_strict_output(monkeypatch):
    expected=complete_payload();run=Mock(return_value=(0,json.dumps(expected)))
    monkeypatch.setattr(pw,"run_ps",run);owner=object()
    assert wired.read_owned_wired_rates(owner=owner)==wired.WiredReadResult(owner,wired.validate_result(expected))
    run.assert_called_once_with(wired._READ_PS,timeout=5.0,merge_stderr=False)
    script=run.call_args.args[0]
    assert script.count("Get-NetAdapter -Physical -ErrorAction Stop | Select-Object -First 65")==1
    assert script.count("Get-NetAdapter") == 1
    assert script.count("['InterfaceOperationalStatus']") == 1
    assert script.count("['OperationalStatusDownDefaultPortNotAuthenticated']") == 1
    for forbidden in ("-IncludeHidden", "Set-NetAdapter", "Enable-NetAdapter", "Disable-NetAdapter", "Get-NetIPAddress",
                      "InterfaceAlias", "InterfaceIndex", "InstanceID", "MacAddress", "PnPDeviceID", "NdisMedium']",
                      "CimSession", "ComputerName", "Credential", "MediaDuplexState", "Test-NetConnection",
                      "Get-CimClass", "Get-WinEvent", "Get-Service", "netsh", "Cert:", "EapHost"):
        assert forbidden not in script
    for rc in (-1,-2,1,False):
        run.return_value=(rc,"PRIVATE");assert wired.read_wired_rates()==wired.WiredSnapshot()
    run.return_value=(0,json.dumps(payload(64,connected=64,capped=True,pairs=[pair((1<<64)-2,1)]*64)))
    assert wired.status_key(wired.read_wired_rates())=="capped"
    duplicate=json.dumps(expected).replace('"rx": 100000000','"rx": 100000000, "rx": 1')
    duplicate_auth=json.dumps(expected).replace('"auth_indicator": null','"auth_indicator": null, "auth_indicator": "reported"',1)
    assert duplicate_auth != json.dumps(expected)
    for out in (None,"","PRIVATE",duplicate,duplicate_auth,"x"*8193,json.dumps({**expected,"name":"PRIVATE"})):
        run.return_value=(0,out);assert wired.read_wired_rates()==wired.WiredSnapshot("malformed")
    run.side_effect=RuntimeError("PRIVATE")
    assert wired.read_wired_rates()==wired.WiredSnapshot()


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows synthetic CIM projection and parser only")
def test_windows_synthetic_genuine_cim_rows_and_fixed_wrapper():
    payload64=base64.b64encode((pw._PS_PREFIX+wired._READ_PS).encode()).decode()
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+payload64+"'));"
            "$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};exit 0")
    exe=pw._powershell_exe();assert exe
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert result.returncode==0
    fixture=r"""
$ErrorActionPreference='Stop'
function Get-NetAdapter {throw 'live provider forbidden'}
function New-WiredRow {
    param($Class='MSFT_NetAdapter',$Namespace='root/StandardCimv2',$Hardware=$true,$Virtual=$false,
          $Medium=14,$Connection=1,$Rx=100000000,$Tx=1000000000,$BadHardware=$false,
          $BadVirtual=$false,$BadMedium=$false,$BadConnection=$false,$BadRx=$false,$BadTx=$false,
          $MissingRx=$false,$MissingTx=$false)
    $o=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$Namespace)
    $f=[Microsoft.Management.Infrastructure.CimFlags]::None
    if($BadHardware){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('HardwareInterface','true','String',$f))}
    else{[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('HardwareInterface',[bool]$Hardware,'Boolean',$f))}
    if(-not $BadVirtual){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Virtual',[bool]$Virtual,'Boolean',$f))}
    if($BadMedium){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('NdisPhysicalMedium',[uint16]14,'UInt16',$f))}
    else{[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('NdisPhysicalMedium',[uint32]$Medium,'UInt32',$f))}
    if($BadConnection){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('MediaConnectState','1','String',$f))}
    else{[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('MediaConnectState',[uint32]$Connection,'UInt32',$f))}
    if($BadRx){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('ReceiveLinkSpeed',[uint32]123,'UInt32',$f))}
    elseif(-not $MissingRx){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('ReceiveLinkSpeed',[uint64]$Rx,'UInt64',$f))}
    if($BadTx){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('TransmitLinkSpeed','123','String',$f))}
    elseif(-not $MissingTx){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('TransmitLinkSpeed',[uint64]$Tx,'UInt64',$f))}
    [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Name','PRIVATE','String',$f))
    $o
}
function New-AuthRow {
    param($Op=[uint32]2,$OpType='UInt32',$Flag=$true,$FlagType='Boolean',
          $MissingOp=$false,$MissingFlag=$false,$Connection=1,$Medium=14,$MissingRx=$false,$MissingTx=$false)
    $o=New-WiredRow -Connection $Connection -Medium $Medium -MissingRx $MissingRx -MissingTx $MissingTx
    $f=[Microsoft.Management.Infrastructure.CimFlags]::None
    if(-not $MissingOp){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('InterfaceOperationalStatus',$Op,$OpType,$f))}
    if(-not $MissingFlag){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('OperationalStatusDownDefaultPortNotAuthenticated',$Flag,$FlagType,$f))}
    $o
}
$a=New-WiredRow
$b=New-WiredRow -Rx ([uint64]::Parse('18446744073709551614',[System.Globalization.CultureInfo]::InvariantCulture)) -Tx 1
$c=New-WiredRow -Rx 0 -Tx ([uint64]::MaxValue)
$d=New-WiredRow -BadRx $true -Tx 17
$e=New-WiredRow -Rx 33 -BadTx $true
$f=New-WiredRow -MissingRx $true -MissingTx $true
$r=Project-WiredLinks @($a,$b,$c,$d,$e,$f)
if($r.total -ne 6 -or $r.connected -ne 6 -or $r.pairs.Count -ne 6 -or
   $r.pairs[0].rx -ne 100000000 -or $r.pairs[0].tx -ne 1000000000 -or
   $r.pairs[1].rx -ne ([uint64]::Parse('18446744073709551614',[System.Globalization.CultureInfo]::InvariantCulture)) -or $r.pairs[1].tx -ne 1 -or
   $null -ne $r.pairs[2].rx -or $null -ne $r.pairs[2].tx -or
   $null -ne $r.pairs[3].rx -or $r.pairs[3].tx -ne 17 -or
   $r.pairs[4].rx -ne 33 -or $null -ne $r.pairs[4].tx -or
   $null -ne $r.pairs[5].rx -or $null -ne $r.pairs[5].tx){throw 'Rate projection mismatch'}
foreach($record in @((New-WiredRow -Medium 9),(New-WiredRow -Hardware $false),(New-WiredRow -Virtual $true),(New-WiredRow -Medium 18))){
    $p=Project-WiredLinks @($record);if($p.excluded -ne 1 -or $p.connected -ne 0 -or $p.pairs.Count -ne 0){throw 'Excluded record accepted'}
}
foreach($record in @((New-WiredRow -Medium 0),(New-WiredRow -Medium 19),(New-WiredRow -Medium 99),(New-WiredRow -BadMedium $true))){
    $p=Project-WiredLinks @($record);if($p.medium_unknown -ne 1 -or $p.connected -ne 0 -or $p.pairs.Count -ne 0){throw 'Unknown medium accepted'}
}
foreach($record in @((New-WiredRow -Connection 0),(New-WiredRow -Connection 99),(New-WiredRow -BadConnection $true))){
    $p=Project-WiredLinks @($record);if($p.connection_unknown -ne 1 -or $p.connected -ne 0 -or $p.pairs.Count -ne 0){throw 'Unknown connection accepted'}
}
$p=Project-WiredLinks @((New-WiredRow -Connection 2));if($p.disconnected -ne 1 -or $p.connected -ne 0 -or $p.pairs.Count -ne 0){throw 'Disconnected rate accepted'}
foreach($record in @((New-WiredRow -Class 'MSFT_Other'),(New-WiredRow -Namespace 'root/Other'),(New-WiredRow -BadHardware $true),(New-WiredRow -BadVirtual $true),[pscustomobject]@{HardwareInterface=$true})){
    $p=Project-WiredLinks @($record);if($p.invalid -ne 1 -or $p.connected -ne 0 -or $p.pairs.Count -ne 0){throw 'Invalid record accepted'}
}
$authCases=@(
    @{row=(New-AuthRow);want='reported'},
    @{row=(New-AuthRow -Flag $false);want='not_reported'},
    @{row=(New-AuthRow -Op ([uint32]1) -Flag $false);want='not_reported'},
    @{row=(New-AuthRow -Op ([uint32]1));want=$null},
    @{row=(New-AuthRow -Op ([uint32]0));want=$null},
    @{row=(New-AuthRow -Op ([uint32]3) -Flag $false);want=$null},
    @{row=(New-AuthRow -Op ([uint32]4) -Flag $false);want=$null},
    @{row=(New-AuthRow -Op ([uint32]5) -Flag $false);want=$null},
    @{row=(New-AuthRow -Op ([uint32]6));want=$null},
    @{row=(New-AuthRow -Op ([uint32]7));want=$null},
    @{row=(New-AuthRow -Op ([uint32]99));want=$null},
    @{row=(New-AuthRow -Op ([uint16]2) -OpType 'UInt16');want=$null},
    @{row=(New-AuthRow -Op ([uint64]2) -OpType 'UInt64');want=$null},
    @{row=(New-AuthRow -Op '2' -OpType 'String');want=$null},
    @{row=(New-AuthRow -Op $true -OpType 'Boolean');want=$null},
    @{row=(New-AuthRow -Flag 'true' -FlagType 'String');want=$null},
    @{row=(New-AuthRow -Flag ([uint32]1) -FlagType 'UInt32');want=$null},
    @{row=(New-AuthRow -Flag ([uint32]0) -FlagType 'UInt32');want=$null},
    @{row=(New-AuthRow -MissingOp $true);want=$null},
    @{row=(New-AuthRow -MissingFlag $true);want=$null}
)
foreach($case in $authCases){
    $p=Project-WiredLinks @($case.row)
    if($p.total -ne 1 -or $p.connected -ne 1 -or $p.pairs.Count -ne 1 -or
       $p.pairs[0].rx -ne 100000000 -or $p.pairs[0].tx -ne 1000000000 -or
       $case.want -cne $p.pairs[0].auth_indicator){throw 'Auth projection mismatch'}
}
$p=Project-WiredLinks @((New-AuthRow -MissingRx $true -MissingTx $true))
if($p.connected -ne 1 -or $null -ne $p.pairs[0].rx -or $null -ne $p.pairs[0].tx -or $p.pairs[0].auth_indicator -cne 'reported'){throw 'Auth/rate independence'}
$p=Project-WiredLinks @((New-AuthRow -Connection 2),(New-AuthRow -Medium 9))
if($p.connected -ne 0 -or $p.disconnected -ne 1 -or $p.excluded -ne 1 -or $p.pairs.Count -ne 0){throw 'Auth eligibility mismatch'}
# An exception in this optional new property must not discard the speed
# values or change established count/status. Suppressed exception is not raw output.
$authOriginal=(Get-Command Read-WiredAuthIndicator).ScriptBlock
function Read-WiredAuthIndicator($r){throw 'PRIVATE'}
try {
    $p=Project-WiredLinks @($a)
    if($p.connected -ne 1 -or $p.pairs[0].rx -ne 100000000 -or $p.pairs[0].tx -ne 1000000000 -or
       $null -ne $p.pairs[0].auth_indicator){throw 'Auth optional read failure'}
} finally {Set-Item Function:Read-WiredAuthIndicator $authOriginal}
$p=Project-WiredLinks @();if($p.total -ne 0 -or $p.pairs.Count -ne 0){throw 'Empty mismatch'}
$many=@(1..65 | ForEach-Object {$a});$p=Project-WiredLinks $many
if($p.total -ne 64 -or $p.connected -ne 64 -or -not $p.capped -or $p.pairs.Count -ne 64){throw 'Cap mismatch'}
$r | ConvertTo-Json -Depth 4 -Compress
"""
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",wired._PROJECT_PS+fixture],capture_output=True,text=True,timeout=15)
    assert result.returncode==0 and "PRIVATE" not in result.stdout
    raw=json.loads(result.stdout)
    assert wired.validate_result(raw)==wired.validate_result(payload(6,connected=6,pairs=[pair(100000000,1000000000),pair((1<<64)-2,1),pair(),pair(None,17),pair(33,None),pair()]))
    # Execute the complete production wrapper only with the command shadowed.
    wrapper=fixture[:fixture.index('$a=New-WiredRow')] + r"""
function Get-NetAdapter {
    [CmdletBinding()] param([switch]$Physical)
    $script:calls++
    $script:correct=($Physical -and $PSBoundParameters['ErrorAction'] -eq 'Stop')
    New-WiredRow
}
if((Get-Command -Name 'Get-NetAdapter').CommandType -ne 'Function'){throw 'Stub missing'}
$script:calls=0;$script:correct=$false
$result=@(
"""+wired._READ_PS+r"""
)
if($script:calls -ne 1 -or -not $script:correct -or $result.Count -ne 1){throw 'Wrapper call mismatch'}
$result[0]
"""
    result=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",wrapper],capture_output=True,text=True,timeout=15)
    assert result.returncode==0 and wired.validate_result(json.loads(result.stdout))==wired.validate_result(payload(1,connected=1,pairs=[pair(100000000,1000000000)]))


def test_bilingual_exact_rate_format_and_limits():
    old=i18n.get_language()
    try:
        for lang in ("zh","en"):
            i18n.set_language(lang)
            lines=wired.display_lines(wired.validate_result(complete_payload()))
            assert lines[0]==i18n.t("wired_rates.result")
            assert lines[2]==i18n.t("wired_rates.row",index=1,rx="100 Mbit/s",tx="1000 Mbit/s")
            assert lines[3]==i18n.t("wired_rates.auth_row",index=1,state=i18n.t("wired_rates.value_unknown"))
            auth = wired.validate_result(payload(3,connected=3,pairs=[pair(None,None,"reported"),
                pair(1,2,"not_reported"),pair(None,None)]))
            detail = wired.display_lines(auth)
            for index,state in ((1,"auth_reported"),(2,"auth_not_reported"),(3,"value_unknown")):
                assert detail[2*index+1]==i18n.t("wired_rates.auth_row",index=index,state=i18n.t("wired_rates."+state))
            boundaries = (("未报告不代表认证成功或无需认证","并非 TCP/UDP 端口或交换机端口编号","不要据此禁用认证")
                          if lang=="zh" else ("Not reported does not mean authentication succeeded or is unnecessary",
                          "not a TCP/UDP port or switch port number","do not disable authentication"))
            assert all(fragment in detail[-1] for fragment in boundaries)
            assert wired._rate_label(1)=="0.000001 Mbit/s"
            assert wired._rate_label(2_500_123_456)=="2500.123456 Mbit/s"
            assert wired._rate_label((1<<64)-2)=="18446744073709.551614 Mbit/s"
            assert wired._rate_label(None)==i18n.t("wired_rates.value_unknown")
            lines=wired.display_lines(wired.validate_result(payload(1,connected=1,pairs=[pair(None,1)])))
            assert lines[0]==i18n.t("wired_rates.partial") and i18n.t("wired_rates.value_unknown") in lines[2]
            assert lines[-1]==i18n.t("wired_rates.caution")
            assert ("不是实际吞吐量" if lang=="zh" else "not measured throughput") in lines[-1]
    finally:i18n.set_language(old)


def _inspect_dialog(page,expected,*,clear=False):
    from PySide6.QtCore import QPoint,QTimer
    from PySide6.QtGui import QTextCursor
    from PySide6.QtWidgets import QApplication,QPlainTextEdit
    app=QApplication.instance();errors=[];seen=[]
    assert page.btn_wired_details.isEnabled()
    def inspect():
        seen.append(True)
        try:
            dialog=app.activeModalWidget();assert dialog is page._wired_dialog
            view=dialog.findChild(QPlainTextEdit)
            assert view.isReadOnly() and view.isVisible()
            assert view.toPlainText()==expected and view.accessibleName()==i18n.t("wired_rates.details")
            guidance = (("100 Mbit/s 或收发速率不同", "不一定是故障", "Windows 设置 > 网络和 Internet > 以太网",
                         "已知正常的网线", "支持预期速率的端口", "先咨询 IT", "不要仅凭本结果强制设置速率/双工或更改电源设置")
                        if i18n.get_language()=="zh" else
                        ("100 Mbit/s value or different receive/send rates", "neither is automatically a fault",
                         "Windows Settings > Network & internet > Ethernet", "known-good cable",
                         "port rated for the expected speed", "ask IT first", "Do not force speed/duplex or change power settings"))
            assert all(fragment in view.toPlainText() for fragment in guidance)
            assert dialog.width()<=max(570,page.window().width())
            assert dialog.height()<=max(400,page.window().height())
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(0,0)))
            assert dialog.rect().contains(view.mapTo(dialog,QPoint(view.width()-1,view.height()-1)))
            assert view.horizontalScrollBar().maximum()==0
            view.moveCursor(QTextCursor.MoveOperation.End);app.processEvents()
            assert view.verticalScrollBar().value()==view.verticalScrollBar().maximum()
            if clear:page.clear_wired_rates()
        except BaseException as exc:errors.append(exc)
        finally:
            dialog=app.activeModalWidget()
            if dialog is not None:dialog.reject()
    QTimer.singleShot(0,inspect)
    page.btn_wired_details.click()
    assert seen==[True] and page._wired_dialog is None and not errors,errors


def test_qt_explicit_read_partial_stale_cancel_clear_and_language(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QSignalSpy
    from app.ui.pages.scenario import ScenarioPage
    forbidden=Mock(side_effect=AssertionError("no live read"));monkeypatch.setattr(pw,"run_ps",forbidden)
    app=QApplication.instance() or QApplication(["wired-profile","-platform","offscreen"])
    i18n.register_all({"zh":i18n_zh.CATALOG,"en":i18n_en.CATALOG})
    old=i18n.get_language();sentinel=object();page=ScenarioPage(SimpleNamespace(report=sentinel))
    try:
        page.resize(813,700);page.show();app.processEvents()
        reads=QSignalSpy(page.wired_rates_requested);stops=QSignalSpy(page.wired_rates_stop_requested)
        assert reads.count()==0 and not page.btn_wired_details.isEnabled()
        page.btn_wired_rates.click();assert reads.count()==1
        owner=object();assert page.begin_wired_rates(owner)
        assert not page.btn_wired_rates.isEnabled() and page.btn_wired_stop.isEnabled()
        page.finish_wired_rates(object(),wired.validate_result(complete_payload()))
        assert page._wired_rates is None
        # Positive auth indication is independent of missing rates. No new
        # read, owner, or action; use the exact existing dialog.
        observed=wired.validate_result(payload(3,connected=3,pairs=[pair(1,None,"reported"),
            pair(None,None,"not_reported"),pair(None,None)]))
        page.finish_wired_rates(owner,observed)
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            assert page.wired_rates_status.text()==i18n.t("wired_rates.partial")
            _inspect_dialog(page,"\n".join(wired.display_lines(observed)))
            assert reads.count()==1 and stops.count()==0
            assert page._wired_rates is observed and page.state.report is sentinel
        owner=object();assert page.begin_wired_rates(owner)
        assert page._wired_rates is None and not page.btn_wired_details.isEnabled()
        page.btn_wired_stop.click();assert stops.count()==1
        page.stop_wired_rates(owner);page.finish_wired_rates(owner,wired.validate_result(complete_payload()))
        assert page._wired_rates is None and page.wired_rates_status.text()==i18n.t("wired_rates.cancelled")
        for lang in ("zh", "en"):
            i18n.set_language(lang);page.retranslate()
            for value,key in (
                (wired.validate_result(payload()),"empty"),
                (wired.validate_result(payload(64,connected=64,capped=True,pairs=[pair(100000000,1000000000)]*64)),"capped"),
                (wired.validate_result(payload(2,invalid=2)),"unknown"),
                (wired.validate_result(payload(1,disconnected=1)),"no_connected"),
                (wired.WiredSnapshot("malformed"),"malformed"),
                (wired.WiredSnapshot(),"unavailable"),
            ):
                owner=object();assert page.begin_wired_rates(owner)
                page.finish_wired_rates(owner,value)
                assert page.wired_rates_status.text()==i18n.t("wired_rates."+key)
                _inspect_dialog(page,"\n".join(wired.display_lines(value)),clear=True)
                assert not page.btn_wired_details.isEnabled() and page._wired_rates is None
                assert reads.count()==1
        page.finish_wired_rates(owner,wired.validate_result(complete_payload()))
        assert page._wired_rates is None and page.state.report is sentinel
        forbidden.assert_not_called()
    finally:page.close();page.deleteLater();i18n.set_language(old);app.processEvents()


def test_shared_runner_busy_refusal_and_owner_mismatch():
    from app.ui import main_window as mw
    runner=Mock(busy=True);runner.run.return_value=True;runner.cancel.return_value=True
    page=Mock();page.begin_wired_rates.return_value=True
    w=SimpleNamespace(_closing=False,_runner=runner,_pending_kind="repair",_wired_owner=None,scenario_page=page,toast=Mock())
    w._peer_admission_depth = 0
    w._peer_begin = lambda begin, *args: mw.MainWindow._peer_begin(w, begin, *args)
    w._finish_wired_rates=lambda *a,**k:mw.MainWindow._finish_wired_rates(w,*a,**k)
    mw.MainWindow._on_wired_rates_requested(w)
    page.begin_wired_rates.assert_not_called();runner.run.assert_not_called()
    runner.busy=False
    mw.MainWindow._on_wired_rates_requested(w)
    owner=w._wired_owner
    runner.run.assert_called_once_with(mw.read_owned_wired_rates,owner=owner)
    mw.MainWindow._on_wired_rates_stop_requested(w)
    page.stop_wired_rates.assert_called_once_with(owner)
    runner.cancel.assert_called_once()
    mw.MainWindow._dispatch_task_done(w,wired.WiredReadResult(object(),wired.validate_result(complete_payload())))
    page.finish_wired_rates.assert_called_once_with(owner,wired.WiredSnapshot("malformed"))
    runner.run.return_value=False
    mw.MainWindow._on_wired_rates_requested(w)
    assert w._wired_owner is None and w._pending_kind==""
    assert page.finish_wired_rates.call_args.args[1]==wired.WiredSnapshot()


def test_actual_main_min_window_both_locales_overflow_safe_no_probes(tmp_path,monkeypatch):
    import socket
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QApplication,QMessageBox
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    app=QApplication.instance() or QApplication(["wired-profile-main","-platform","offscreen"])
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    forbidden=Mock(side_effect=AssertionError("network/native call"))
    for obj,attr in ((pw,"run_ps"),(socket,"socket"),(socket,"getaddrinfo")):
        monkeypatch.setattr(obj,attr,forbidden)
    entered=Event();release=Event();calls=[]
    expected=wired.validate_result(payload(64,connected=64,pairs=[pair((1<<64)-2,(1<<64)-2)]*64))
    def fake_read(*,owner):
        calls.append(owner)
        if len(calls)>1:
            entered.set()
            assert release.wait(5)
        return wired.WiredReadResult(owner,expected)
    monkeypatch.setattr(mw,"read_owned_wired_rates",fake_read)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs)
    window.show();window.switch_page(window.PAGE_SCENARIO);window.resize(1080,700)
    page=window.scenario_page;finished=QSignalSpy(window._runner.finished);cancelled=QSignalSpy(window._runner.cancelled)
    old=i18n.get_language()
    try:
        assert not calls
        page.btn_wired_rates.click()
        assert window._runner.wait(1000);app.processEvents()
        assert page._wired_rates==expected and finished.count()==1
        scroll=page._scenario_scroll
        for lang in ("zh","en"):
            i18n.set_language(lang);page.retranslate();app.processEvents()
            prior=scroll.widget().minimumWidth()
            scroll.widget().setMinimumWidth(scroll.viewport().width()+80);app.processEvents()
            assert scroll.widget().width()>scroll.viewport().width()
            scroll.horizontalScrollBar().setValue(0)
            for control in (page.wired_rates_hint,page.btn_wired_rates,page.btn_wired_stop,
                            page.btn_wired_details,page.btn_wired_clear,page.wired_rates_status):
                scroll.ensureWidgetVisible(control);app.processEvents()
                assert control.isVisible()
                assert control.mapTo(scroll.viewport(),QPoint(0,0)).x()>=0
                assert control.mapTo(scroll.viewport(),QPoint(control.width()-1,0)).x()<scroll.viewport().width()
            _inspect_dialog(page,"\n".join(wired.display_lines(expected)))
            assert len(calls)==1
            scroll.widget().setMinimumWidth(prior);app.processEvents()
        page.btn_wired_rates.click();assert entered.wait(5)
        page.btn_wired_stop.click();release.set()
        assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==1 and page._wired_rates is None
        entered.clear();release.clear();page.btn_wired_rates.click();assert entered.wait(5)
        assert not window.close()
        release.set();assert window._runner.wait(1000);app.processEvents()
        assert cancelled.count()==2 and not window.isVisible() and page._wired_rates is None
        assert len(calls)==3 and state.report is None and not prefs.get_bool("allow_network_probe")
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents();window.close();window.deleteLater()
        i18n.set_language(old);app.processEvents()
