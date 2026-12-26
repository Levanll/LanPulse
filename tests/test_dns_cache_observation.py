"""Synthetic exact-name cache status tests. Never invoke the provider."""
import base64
import subprocess
from unittest.mock import Mock

import pytest

from core import dns_cache_observation as dc
from core import platform_win as pw


def test_name_policy_and_closed_wire():
    for raw,want in (
        ("Example.COM","example.com"),("xn--bcher-kva.example","xn--bcher-kva.example"),
        ("A-b.Example","a-b.example"),("a.b","a.b"),
        (".".join(["a"*63,"b"*63,"c"*63,"d"*61]),".".join(["a"*63,"b"*63,"c"*63,"d"*61])),
    ):
        assert dc.normalize_cache_entry(raw)==want
    for raw in (None,True,1,"", "a", "localhost", ".a", "example.com.", "example..com",
                " example.com","example.com ","example.com\n","a*.example","a?.example",
                "a[1].example","a'.example","http://example.com","example.com:53",
                "example.com/path","-a.example","a-.example","b\u00fccher.example",
                "127.0.0.1","0x7f.0.0.1","foo.123","foo.0x10",
                "a"*64+".example",".".join(["a"*63]*4),"a_b.example","\u212a.example"):
        assert dc.normalize_cache_entry(raw) is None, repr(raw)
    states=("none","capped","unavailable","malformed")
    for state in states:
        assert dc.validate_result({"state":state})==dc.DnsCacheSnapshot(state)
    def raw(counts,total=None):
        return {"state":"observed","total":sum(counts) if total is None else total,
                "counts":dict(zip(dc._KEYS,counts))}
    for counts in ((1,0,0,0),(0,1,0,0),(0,0,1,0),(0,0,0,1),(1,2,3,4),(0,0,0,64)):
        v=dc.validate_result(raw(counts))
        assert v==dc.DnsCacheSnapshot("observed",sum(counts),counts) and dc.valid_result(v)
    for malformed in (None,[],{"state":"none","entry":"secret.example"},
                      {"state":"observed","total":1,"counts":{"success":1}},
                      raw((0,0,0,0)),raw((65,0,0,0)),raw((1,0,0,0),2),
                      raw((True,0,0,0)),raw((1,0,0,0),True),
                      raw((1.0,0,0,0)),raw((-1,2,0,0)),
                      dict(raw((1,0,0,0)),entry="secret.example")):
        assert dc.validate_result(malformed)==dc.DnsCacheSnapshot("malformed")


def test_provider_boundary_and_owner(monkeypatch):
    monkeypatch.setattr(pw,"IS_WINDOWS",True)
    owner=object()
    spy=Mock(return_value=(0,'{"state":"observed","total":1,"counts":{"success":0,"not_exist":1,"no_records":0,"unknown":0}}'))
    monkeypatch.setattr(pw,"run_ps",spy)
    result=dc.read_owned_dns_cache(owner=owner,entry="EXAMPLE.COM")
    assert result.owner is owner and result.snapshot==dc.DnsCacheSnapshot("observed",1,(0,1,0,0))
    spy.assert_called_once_with(dc._READ_PS.replace("__ENTRY__","example.com"),timeout=5.0,merge_stderr=False)
    spy.reset_mock()
    for bad in ("a","*.example","example.com.", "a.example;exit","a'.example","127.0.0.1"):
        assert dc.read_owned_dns_cache(owner=owner,entry=bad).snapshot==dc.DnsCacheSnapshot()
    spy.assert_not_called()
    monkeypatch.setattr(pw,"IS_WINDOWS",False)
    assert dc.read_owned_dns_cache(owner=owner,entry="example.com").snapshot==dc.DnsCacheSnapshot()
    spy.assert_not_called()


def test_raw_failures_and_closed_json(monkeypatch,caplog):
    monkeypatch.setattr(pw,"IS_WINDOWS",True)
    owner=object()
    for response,state in (
        ((1,"PRIVATE secret.example"),"unavailable"),
        ((True,'{"state":"none"}'),"unavailable"),
        ((0,"PRIVATE secret.example"),"malformed"),
        ((0,'{"state":"none","state":"capped"}'),"malformed"),
        ((0,'{"state":"observed","total":1,"counts":{"success":1,"success":1,"not_exist":0,"no_records":0,"unknown":0}}'),"malformed"),
        ((0,'{"state":"observed","total":NaN}'),"malformed"),
        ((0,"x"*513),"malformed"),
        ((0,""),"malformed"),((0,None),"malformed"),
    ):
        monkeypatch.setattr(pw,"run_ps",Mock(return_value=response))
        r=dc.read_owned_dns_cache(owner=owner,entry="secret.example")
        assert r.owner is owner and r.snapshot==dc.DnsCacheSnapshot(state)
        assert "secret.example" not in repr(r.snapshot) and "PRIVATE" not in repr(r.snapshot)
    monkeypatch.setattr(pw,"run_ps",Mock(side_effect=RuntimeError("PRIVATE secret.example")))
    assert dc.read_owned_dns_cache(owner=owner,entry="secret.example").snapshot==dc.DnsCacheSnapshot()
    assert "PRIVATE" not in caplog.text and "secret.example" not in caplog.text
    # Exercise the real helper's timeout formatting under a mocked process.
    # The embedded name can be in pw.run_cmd's local timeout text; only the
    # generic result may escape this feature boundary.
    monkeypatch.undo()
    monkeypatch.setattr(pw,"IS_WINDOWS",True)
    monkeypatch.setattr(pw,"_powershell_exe",lambda:"synthetic-powershell.exe")
    process=Mock(side_effect=subprocess.TimeoutExpired(["synthetic-powershell.exe"],5))
    monkeypatch.setattr(subprocess,"run",process)
    result=dc.read_owned_dns_cache(owner=owner,entry="secret.example")
    assert result.owner is owner and result.snapshot==dc.DnsCacheSnapshot()
    process.assert_called_once()
    args,kwargs=process.call_args
    assert "secret.example" in args[0][-1] and kwargs["timeout"]==5.0
    assert "secret.example" not in repr(result.snapshot) and "secret.example" not in caplog.text


@pytest.mark.skipif(not pw.IS_WINDOWS, reason="Windows native synthetic PowerShell")
def test_windows_synthetic_projection_and_command_ast():
    # Native PowerShell parser and detached MMI synthetic instances only.
    # Never load the production provider block into the execution fixture.
    exe=pw._powershell_exe()
    assert exe
    script=dc._READ_PS.replace("__ENTRY__","synthetic.example")
    encoded=base64.b64encode((pw._PS_PREFIX+script).encode()).decode()
    parser=("$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+encoded+"'));"
            "$tokens=$null;$errors=$null;$ast=[System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
            "if($errors.Count -ne 0){exit 1};"
            "$calls=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst] -and $n.GetCommandName() -like '*Get-DnsClientCache'},$true));"
            "if($calls.Count -ne 1 -or $calls[0].GetCommandName() -cne 'DnsClient\\Get-DnsClientCache'){exit 2};"
            "$elements=@($calls[0].CommandElements|ForEach-Object {$_.Extent.Text});"
            "if(($elements -join '|') -cne 'DnsClient\\Get-DnsClientCache|-Entry|$entry|-ErrorAction|Stop'){exit 3};"
            "$limit=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst] -and $n.GetCommandName() -ceq 'Select-Object'},$true));"
            "if($limit.Count -ne 1 -or (@($limit[0].CommandElements|ForEach-Object {$_.Extent.Text}) -join '|') -cne 'Select-Object|-First|65'){exit 4};"
            "exit 0")
    r=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parser],capture_output=True,text=True,timeout=15)
    assert r.returncode==0
    fixture=r"""
$ErrorActionPreference='Stop'
function New-Row {
 param([string]$Entry='synthetic.example',[uint32]$Status=0,
       [string]$Class='MSFT_DNSClientCache',[string]$Namespace='root/StandardCimv2',
       [string]$Mode='', [switch]$NoEntry,[switch]$BadEntry)
 $o=[Microsoft.Management.Infrastructure.CimInstance]::new($Class,$Namespace)
 $f=[Microsoft.Management.Infrastructure.CimFlags]::None
 if(-not $NoEntry) {
  if($BadEntry){[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Entry',[uint32]1,'UInt32',$f))}
  else{[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Entry',$Entry,'String',$f))}
 }
 switch -CaseSensitive ($Mode) {
  'missing' {}
  'null' {[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Status',$null,'UInt32',$f))}
  'string' {[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Status','9003','String',$f))}
  'numeric' {[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Status',[uint16]9003,'UInt16',$f))}
  default {[void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create('Status',$Status,'UInt32',$f))}
 }
 foreach($field in @('Name','Data','InstanceId','Caption')) {
  [void]$o.CimInstanceProperties.Add([Microsoft.Management.Infrastructure.CimProperty]::Create($field,'PRIVATE-UNACCESSED','String',$f))
 }
 $o
}
foreach($text in @('a','LOCALHOST','*.example','a?.example','synthetic.example.','127.0.0.1','foo.123',
                    'synthetic.example ','synthetic.example;exit',('synthetic.example'+[char]10),42,$null)){
 $bad=$false;try{$null=Get-DnsCacheEntry $text}catch{$bad=$true}
 if(-not $bad){throw 'Invalid exact name accepted'}
}
if((Get-DnsCacheEntry 'synthetic.example') -cne 'synthetic.example'){throw 'Canonical name'}
foreach($pair in @(@([uint32]0,'success'),@([uint32]9003,'not_exist'),@([uint32]9701,'no_records'),@([uint32]1,'unknown'))){
 $row=New-Row -Entry 'SYNTHETIC.EXAMPLE' -Status $pair[0]
 $status=$row.CimInstanceProperties['Status']
 if($null -eq $status -or $status.CimType.ToString() -cne 'UInt32' -or
    $status.Value.GetType() -ne [uint32] -or $status.Value -ne $pair[0]){throw 'Synthetic typed status witness'}
 $z=Project-DnsCacheEntries @($row) 'synthetic.example'
 if($z.state -cne 'observed' -or $z.total -ne 1 -or $z.Count -ne 3 -or
    $z.counts.Count -ne 4 -or $z.counts[$pair[1]] -ne 1){throw 'Observed status mismatch'}
}
foreach($mode in @('missing','null','string','numeric')){
 $row=New-Row -Mode $mode
 $status=$row.CimInstanceProperties['Status']
 switch -CaseSensitive ($mode) {
  'missing' {if($null -ne $status){throw 'Missing witness'}}
  'null' {if($null -eq $status -or $status.CimType.ToString() -cne 'UInt32' -or $null -ne $status.Value){throw 'Null witness'}}
  'string' {if($null -eq $status -or $status.CimType.ToString() -cne 'String' -or $status.Value.GetType() -ne [string]){throw 'String witness'}}
  'numeric' {if($null -eq $status -or $status.CimType.ToString() -cne 'UInt16' -or $status.Value.GetType() -ne [uint16]){throw 'Numeric witness'}}
 }
 $z=Project-DnsCacheEntries @($row) 'synthetic.example'
 if($z.state -cne 'observed' -or $z.total -ne 1 -or $z.counts.unknown -ne 1){throw 'Unknown witness'}
}
foreach($bad in @((New-Row -Class 'Wrong'),(New-Row -Namespace 'root/Other'),
                 (New-Row -Entry 'other.example'),(New-Row -Entry 'synthetic.example.'),
                 (New-Row -NoEntry),(New-Row -BadEntry),[pscustomobject]@{Entry='synthetic.example';Status=0})){
 $z=Project-DnsCacheEntries @((New-Row),$bad) 'synthetic.example'
 if($z.state -cne 'malformed' -or $z.Count -ne 1){throw 'Wrong identity not rejected'}
}
$z=Project-DnsCacheEntries $null 'synthetic.example'
if($z.state -cne 'malformed' -or $z.Count -ne 1){throw 'Null input not rejected'}
$z=Project-DnsCacheEntries @($null) 'synthetic.example'
if($z.state -cne 'malformed' -or $z.Count -ne 1){throw 'Null row not rejected'}
$z=Project-DnsCacheEntries @() 'synthetic.example'
if($z.state -cne 'none' -or $z.Count -ne 1){throw 'Empty mismatch'}
$row=New-Row -Status 9003
$z=Project-DnsCacheEntries (@($row)*64) 'synthetic.example'
if($z.state -cne 'observed' -or $z.total -ne 64 -or $z.counts.not_exist -ne 64){throw 'Row limit mismatch'}
$z=Project-DnsCacheEntries (@($row)*65) 'synthetic.example'
if($z.state -cne 'capped' -or $z.Count -ne 1){throw 'Sentinel mismatch'}
$script:calls=0
$read={
 param([string]$entry)
 $script:calls++
 if($entry -cne 'synthetic.example'){throw 'Wrong entry'}
 Write-Warning 'PRIVATE-UNACCESSED'
 New-Row -Status 9003
 New-Row -Status 9701
}
$z=Observe-DnsCacheEntries $read 'synthetic.example'
if($script:calls -ne 1 -or $z.state -cne 'observed' -or $z.counts.not_exist -ne 1 -or $z.counts.no_records -ne 1){throw 'Injected reader mismatch'}
$z=Observe-DnsCacheEntries {throw 'PRIVATE-UNACCESSED'} 'synthetic.example'
if($z.state -cne 'unavailable' -or $z.Count -ne 1){throw 'Generic failure mismatch'}
Write-Output 'QA_DNS_CACHE_SYNTHETIC_PROJECTION=PASS'
"""
    # The fixture calls only the extracted projector/injected reader, and
    # the production delegate is absent from this executable string.
    body=dc._PROJECT_PS+fixture
    assert "Get-DnsClientCache" not in body
    r=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",pw._PS_PREFIX+body],
                     capture_output=True,text=True,timeout=30)
    assert r.returncode==0 and r.stderr=="" and r.stdout.splitlines()==["QA_DNS_CACHE_SYNTHETIC_PROJECTION=PASS"]
