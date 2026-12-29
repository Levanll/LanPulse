"""WLAN AutoConfig BOOL, shared gate and detached ownership tests; no native WLAN calls."""
import base64
import json
import subprocess
from unittest.mock import Mock

import pytest

from core import platform_win as pw, wlan_autoconfig as auto, wlan_radio_status as radio, wlan_phy_capability as phy, wlan_native_session as session


_GUID = "12345678-1234-1234-1234-123456789abc"
_EXE = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"


def test_closed_autoconfig_boolean_and_canonical_guid():
    assert auto.valid_guid(_GUID)
    for value in (None,True,1,"",_GUID.upper()," "+_GUID,_GUID+"\n",
                  "{"+_GUID+"}",_GUID.replace("-",""),session._ZERO,
                  _GUID[:-1]+"g",_GUID.replace("1","１",1),"';exit;#"):
        assert not auto.valid_guid(value)
    for flag in (True,False):
        expected=auto.WlanAutoConfigSnapshot("observed",flag)
        assert auto.valid_result(expected)
        assert auto.validate_result({"state":"observed","enabled":flag})==expected
        assert auto._parse(json.dumps({"state":"observed","enabled":flag}).encode())==expected
    for state in auto._PROVIDER_STATES:
        assert auto.validate_result({"state":state})==auto.WlanAutoConfigSnapshot(state)
    for state in ("invalid_input","timeout","busy","session_blocked"):
        assert auto.valid_result(auto.WlanAutoConfigSnapshot(state))
        assert auto.validate_result({"state":state})==auto.WlanAutoConfigSnapshot("malformed")
    bad=auto.WlanAutoConfigSnapshot("malformed")
    for raw in (None,[],True,{},{"state":"none"},{"state":"observed"},
                {"state":"observed","enabled":0},{"state":"observed","enabled":1},
                {"state":"observed","enabled":-1},{"state":"observed","enabled":"true"},
                {"state":"observed","enabled":None},{"state":"observed","enabled":1.0},
                {"state":"observed","enabled":True,"guid":"PRIVATE"},
                {"state":"unavailable","enabled":False},{"state":"OBSERVED","enabled":False}):
        assert auto.validate_result(raw)==bad
    for output in (None,"",b"",b"PRIVATE",b" "*257,b'\xff',
                   b'{"state":"observed","enabled":false,"enabled":true}',
                   b'{"state":"observed","enabled":0}',
                   b'{"state":"observed","enabled":NaN}',
                   b'{"state":"unavailable","state":"access_denied"}',
                   b'{"state":"observed","enabled":true} trailing'):
        assert auto._parse(output)==bad
    assert not auto.valid_result(auto.WlanAutoConfigSnapshot("observed",1))
    assert not auto.valid_result(auto.WlanAutoConfigSnapshot("unavailable",False))


def test_static_command_guid_only_stdin_and_normal_owner(monkeypatch,caplog):
    monkeypatch.setattr(session,"_supported_process",lambda:True)
    monkeypatch.setattr(session,"_system_powershell",lambda:_EXE)
    monkeypatch.setattr(session,"_SEALED",False)
    monkeypatch.setattr(session,"_ABANDONED",None)
    owner=object();child=Mock()
    child.returncode=0
    child.communicate.return_value=(b'{"state":"observed","enabled":false}\r\n',None)
    launch=Mock(return_value=child)
    monkeypatch.setattr(subprocess,"Popen",launch)
    result=auto.read_owned_wlan_autoconfig(owner=owner,interface_guid=_GUID)
    assert result.owner is owner and result.snapshot==auto.WlanAutoConfigSnapshot("observed",False)
    launch.assert_called_once_with([_EXE,"-NoLogo","-NoProfile","-NonInteractive","-Command",auto._READ_PS],
                                   stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                                   creationflags=pw.CREATE_NO_WINDOW)
    child.communicate.assert_called_once_with((_GUID+"\n").encode("ascii"),timeout=5.0)
    assert _GUID not in repr(launch.call_args) and _GUID not in repr(result)
    assert not child.kill.called and not child.wait.called and not session._SEALED
    for state in auto._PROVIDER_STATES:
        child.communicate.return_value=(json.dumps({"state":state}).encode(),None)
        assert auto.read_owned_wlan_autoconfig(owner=owner,interface_guid=_GUID).snapshot==auto.WlanAutoConfigSnapshot(state)
    child.communicate.return_value=(b"PRIVATE-OUTPUT",None)
    value=auto.read_owned_wlan_autoconfig(owner=owner,interface_guid=_GUID)
    assert value.snapshot==auto.WlanAutoConfigSnapshot("malformed") and "PRIVATE" not in repr(value)
    launch.reset_mock()
    assert auto.read_owned_wlan_autoconfig(owner=owner,interface_guid="invalid").snapshot.state=="invalid_input"
    monkeypatch.setattr(session,"_supported_process",lambda:False)
    assert auto.read_owned_wlan_autoconfig(owner=owner,interface_guid=_GUID).snapshot.state=="incompatible"
    monkeypatch.setattr(session,"_supported_process",lambda:True)
    monkeypatch.setattr(session,"_system_powershell",lambda:None)
    assert auto.read_owned_wlan_autoconfig(owner=owner,interface_guid=_GUID).snapshot.state=="incompatible"
    launch.assert_not_called()
    assert "PRIVATE" not in caplog.text and _GUID not in caplog.text
    for entry in ("WlanOpenHandle","WlanQueryInterface","WlanFreeMemory","WlanCloseHandle"):
        assert auto._NATIVE_CS.count('EntryPoint="'+entry+'"')==1
    assert auto._NATIVE_CS.count("DllImportSearchPath.System32")==4
    assert "NativeOpen(2u, IntPtr.Zero, out version, out handle)" in auto._NATIVE_CS
    assert "NativeQuery(handle, ref id, 1u, IntPtr.Zero, out size, out data, IntPtr.Zero)" in auto._NATIVE_CS
    for forbidden in ("WlanEnumInterfaces","WlanScan","WlanSetInterface","WlanConnect","WlanGetAvailableNetworkList",
                      "WlanGetNetworkBssList","WlanRegisterNotification","WlanGetProfile",
                      "Location","netsh","Invoke-Expression"):
        assert forbidden not in auto._READ_PS


def test_three_lane_shared_drain_latch_and_no_overlap(monkeypatch,caplog):
    monkeypatch.setattr(session,"_supported_process",lambda:True)
    monkeypatch.setattr(session,"_system_powershell",lambda:_EXE)
    monkeypatch.setattr(session,"_SEALED",False)
    monkeypatch.setattr(session,"_ABANDONED",None)
    owner=object()
    lanes=(
        (auto.read_owned_wlan_autoconfig,auto._READ_PS,b'{"state":"observed","enabled":true}'),
        (radio.read_owned_wlan_radio,radio._READ_PS,b'{"state":"observed","total":1,"matrix":[1,0,0,0,0,0,0,0,0]}'),
        (phy.read_owned_wlan_phy,phy._READ_PS,b'{"state":"observed","total":1,"counts":[1,0,0,0,0,0,0,0,0,0,0,0]}'),
    )
    for reader,script,output in lanes:
        child=Mock(returncode=0)
        launch=Mock(return_value=child)
        monkeypatch.setattr(subprocess,"Popen",launch)
        def during(*args,**kwargs):
            for other,_,_ in lanes:
                result=other(owner=owner,interface_guid=_GUID)
                assert result.owner is owner and result.snapshot.state=="busy"
            launch.assert_called_once()
            return output,None
        child.communicate.side_effect=during
        assert reader(owner=owner,interface_guid=_GUID).snapshot.state=="observed"
        launch.assert_called_once_with([_EXE,"-NoLogo","-NoProfile","-NonInteractive","-Command",script],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=pw.CREATE_NO_WINDOW)
        assert not session.session_blocked()
        # Uncertain timeout on each lane must block every other lane, not just itself.
        child.reset_mock();launch.reset_mock()
        child.communicate.side_effect=subprocess.TimeoutExpired("PRIVATE",5)
        child.kill.side_effect=RuntimeError("PRIVATE")
        child.wait.side_effect=subprocess.TimeoutExpired("PRIVATE",1)
        assert reader(owner=owner,interface_guid=_GUID).snapshot.state=="timeout"
        assert session.session_blocked() and session._ABANDONED is child
        for other,_,_ in lanes:
            assert other(owner=owner,interface_guid=_GUID).snapshot.state=="session_blocked"
        launch.assert_called_once()
        child.kill.assert_called_once_with();child.wait.assert_called_once_with(timeout=1.0)
        session._SEALED=False;session._ABANDONED=None # reset injected fixture, not production API
    assert "PRIVATE" not in caplog.text and _GUID not in caplog.text


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows detached C# compilation and PowerShell AST only")
def test_windows_compiled_fake_transport_and_fixed_abi():
    exe=pw._powershell_exe()
    assert exe
    source64=base64.b64encode(auto._READ_PS.encode()).decode()
    parse=("$ErrorActionPreference='Stop';"
           "$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+source64+"'));"
           "$tokens=$null;$errors=$null;$ast=[System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
           "if($errors.Count -ne 0){exit 1};"
           "$calls=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst] -and $n.GetCommandName() -ceq 'Add-Type'},$true));"
           "if($calls.Count -ne 1){exit 2};"
           "$reads=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.InvokeMemberExpressionAst] -and $n.Member.Extent.Text -ceq 'Read' -and $n.Expression.Extent.Text -ceq '[LanPulse.WlanAutoConfig.Reader]'},$true));"
           "if($reads.Count -ne 1 -or $reads[0].Arguments.Count -ne 1 -or $reads[0].Arguments[0].Extent.Text -cne '$id'){exit 3};"
           "exit 0")
    parsed=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parse],capture_output=True,timeout=15)
    assert parsed.returncode==0 and parsed.stdout==parsed.stderr==b""
    # Compile exactly the production C# declarations plus a fake transport.
    # No WlanAPI entry point or NativeTransport instance is invoked.
    fixture = r'''
namespace LanPulse.WlanAutoConfig {
    internal sealed class FakeTransport : ITransport {
        internal string Trace="";
        internal uint OpenCode=0, Version=2, QueryCode=0, Size=4, CloseCode=0;
        internal IntPtr Handle=new IntPtr(13), Data=new IntPtr(29);
        internal byte[] Bytes;
        internal bool ThrowOpen, ThrowQuery, ThrowCopy, ThrowFree, ThrowClose;
        public uint Open(out uint version,out IntPtr handle) {
            Trace+="O";version=Version;handle=Handle;
            if(ThrowOpen)throw new Exception("PRIVATE");
            return OpenCode;
        }
        public uint Query(IntPtr handle,Guid id,out uint size,out IntPtr data) {
            Trace+="Q";
            if(handle!=Handle || id.ToString("D")!="12345678-1234-1234-1234-123456789abc")
                throw new Exception("Fixture scope");
            size=Size;data=Data;
            if(ThrowQuery)throw new Exception("PRIVATE");
            return QueryCode;
        }
        public byte[] Copy(IntPtr data) {
            Trace+="P";if(data!=Data || ThrowCopy)throw new Exception("PRIVATE");
            return Bytes;
        }
        public void Free(IntPtr data) {
            Trace+="F";if(data!=Data || ThrowFree)throw new Exception("PRIVATE");
        }
        public uint Close(IntPtr handle) {
            Trace+="C";if(handle!=Handle || ThrowClose)throw new Exception("PRIVATE");
            return CloseCode;
        }
    }

    public static class DetachedTest {
        private const string Id="12345678-1234-1234-1234-123456789abc";
        private static void Need(bool ok) { if(!ok)throw new Exception("Detached assertion"); }
        private static void Put(byte[] b,int off,uint v) {
            for(int i=0;i<4;i++)b[off+i]=(byte)(v>>(8*i));
        }
        private static byte[] Make(uint value) {
            byte[] b=new byte[4];Put(b,0,value);return b;
        }
        private static FakeTransport Good() { return new FakeTransport{Bytes=Make(1)}; }
        private static void Check(FakeTransport t,string want,string trace) {
            Need(Reader.Capture(Id,t)==want);Need(t.Trace==trace);
        }
        private const string Enabled="{\"state\":\"observed\",\"enabled\":true}";
        private const string Disabled="{\"state\":\"observed\",\"enabled\":false}";
        private static void Pin(string method,string entry,Type ret,params Type[] types) {
            var m=typeof(NativeTransport).GetMethod(method,System.Reflection.BindingFlags.NonPublic|System.Reflection.BindingFlags.Static);
            Need(m!=null && m.ReturnType==ret);
            var dll=(DllImportAttribute)Attribute.GetCustomAttribute(m,typeof(DllImportAttribute));
            var paths=(DefaultDllImportSearchPathsAttribute)Attribute.GetCustomAttribute(m,typeof(DefaultDllImportSearchPathsAttribute));
            Need(dll.Value=="wlanapi.dll" && dll.EntryPoint==entry && dll.ExactSpelling &&
                 dll.CallingConvention==CallingConvention.Winapi && paths.Paths==DllImportSearchPath.System32);
            var p=m.GetParameters();Need(p.Length==types.Length);
            for(int i=0;i<p.Length;i++)Need(p[i].ParameterType==types[i]);
        }
        public static string Run() {
            Need(IntPtr.Size==8 && BitConverter.IsLittleEndian && Marshal.SizeOf(typeof(Guid))==16);
            var u=typeof(uint);var ptr=typeof(IntPtr);var g=typeof(Guid);
            Pin("NativeOpen","WlanOpenHandle",u,u,ptr,u.MakeByRefType(),ptr.MakeByRefType());
            Pin("NativeQuery","WlanQueryInterface",u,ptr,g.MakeByRefType(),u,ptr,u.MakeByRefType(),ptr.MakeByRefType(),ptr);
            Pin("NativeFree","WlanFreeMemory",typeof(void),ptr);
            Pin("NativeClose","WlanCloseHandle",u,ptr,ptr);
            Need(Reader.Project(null)==Reader.Malformed && Reader.Project(new byte[3])==Reader.Malformed &&
                 Reader.Project(new byte[5])==Reader.Malformed);
            Need(Reader.Project(Make(0))==Disabled);
            foreach(uint value in new uint[]{1,2,0x80000000u,UInt32.MaxValue}) {
                Need(Reader.Project(Make(value))==Enabled);
                var f=Good();f.Bytes=Make(value);Check(f,Enabled,"OQPFC");
            }
            var off=Good();off.Bytes=Make(0);Check(off,Disabled,"OQPFC");
            var t=Good();Need(Reader.Capture(Id.ToUpperInvariant(),t)==Reader.Malformed && t.Trace=="");
            t=Good();Need(Reader.Capture(Guid.Empty.ToString("D"),t)==Reader.Malformed && t.Trace=="");
            t=Good();t.OpenCode=5;t.Version=0;t.Handle=IntPtr.Zero;Check(t,Reader.Denied,"O");
            t=Good();t.OpenCode=5;Check(t,Reader.Malformed,"O");
            t=Good();t.OpenCode=50;t.Version=0;t.Handle=IntPtr.Zero;Check(t,Reader.Incompatible,"O");
            t=Good();t.OpenCode=1062;t.Version=0;t.Handle=IntPtr.Zero;Check(t,Reader.Unavailable,"O");
            t=Good();t.ThrowOpen=true;Check(t,Reader.Unavailable,"O");
            t=Good();t.Handle=IntPtr.Zero;Check(t,Reader.Malformed,"O");
            t=Good();t.Handle=new IntPtr(-1);Check(t,Reader.Malformed,"O");
            t=Good();t.Version=1;Check(t,Reader.Incompatible,"OC");
            t=Good();t.QueryCode=5;t.Data=IntPtr.Zero;t.Size=0;Check(t,Reader.Denied,"OQC");
            t=Good();t.QueryCode=50;t.Data=IntPtr.Zero;t.Size=0;Check(t,Reader.Incompatible,"OQC");
            t=Good();t.QueryCode=1168;t.Data=IntPtr.Zero;t.Size=0;Check(t,Reader.Unavailable,"OQC");
            t=Good();t.QueryCode=5;Check(t,Reader.Malformed,"OQC");
            t=Good();t.QueryCode=5;t.Data=IntPtr.Zero;Check(t,Reader.Malformed,"OQC");
            t=Good();t.Data=IntPtr.Zero;Check(t,Reader.Malformed,"OQC");
            t=Good();t.Data=new IntPtr(-1);Check(t,Reader.Malformed,"OQC");
            t=Good();t.Data=t.Handle;Check(t,Reader.Malformed,"OQC");
            t=Good();t.ThrowQuery=true;Check(t,Reader.Unavailable,"OQC");
            foreach(uint size in new uint[]{0,3,5,UInt32.MaxValue}) {
                t=Good();t.Size=size;Check(t,Reader.Malformed,"OQFC");
            }
            t=Good();t.Bytes=null;Check(t,Reader.Malformed,"OQPFC");
            t=Good();t.Bytes=Make(0);Check(t,Disabled,"OQPFC");
            t=Good();t.ThrowCopy=true;Check(t,Reader.Unavailable,"OQPFC");
            t=Good();t.ThrowFree=true;Check(t,Reader.Unavailable,"OQPFC");
            t=Good();t.CloseCode=6;Check(t,Reader.Unavailable,"OQPFC");
            t=Good();t.ThrowClose=true;Check(t,Reader.Unavailable,"OQPFC");
            t=Good();t.ThrowFree=true;t.ThrowClose=true;Check(t,Reader.Unavailable,"OQPFC");
            return "DETACHED_WLAN_AUTOCONFIG_ABI_AND_OWNERSHIP_PASS";
        }
    }
}
'''
    compiled_src=auto._NATIVE_CS+fixture
    script=("$ErrorActionPreference='Stop';$src=@'\n"+compiled_src+"\n'@\n"
            "Add-Type -TypeDefinition $src -ErrorAction Stop | Out-Null\n"
            "[LanPulse.WlanAutoConfig.DetachedTest]::Run()\n")
    compiled=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",script],
                            capture_output=True,timeout=30)
    assert compiled.returncode==0 and compiled.stderr==b""
    assert compiled.stdout.strip()==b"DETACHED_WLAN_AUTOCONFIG_ABI_AND_OWNERSHIP_PASS"
