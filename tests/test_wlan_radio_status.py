"""WLAN radio fixed-buffer, launch and ownership tests; no native WLAN calls."""
import base64
import json
import ntpath
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock

import pytest

from core import platform_win as pw, wlan_radio_status as radio, wlan_native_session as session


_GUID = "12345678-1234-1234-1234-123456789abc"
_EXE = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"


def _cell(index, total=1):
    return tuple(total if i == index else 0 for i in range(9))


def test_closed_radio_result_and_canonical_guid():
    assert radio.valid_guid(_GUID)
    for value in (None, True, 1, "", _GUID.upper(), " " + _GUID, _GUID + "\n",
                  "{" + _GUID + "}", _GUID.replace("-", ""), session._ZERO,
                  _GUID[:-1]+"g", _GUID.replace("1", "１", 1), "';exit;#"):
        assert not radio.valid_guid(value)
    for i in range(9):
        raw = {"state":"observed", "total":1, "matrix":list(_cell(i))}
        expected = radio.WlanRadioSnapshot("observed", 1, _cell(i))
        assert radio.validate_result(raw) == expected and radio.valid_result(expected)
    assert radio.validate_result({"state":"observed","total":64,"matrix":list(_cell(8,64))}) == \
        radio.WlanRadioSnapshot("observed",64,_cell(8,64))
    for state in radio._PROVIDER_STATES:
        assert radio.validate_result({"state":state}) == radio.WlanRadioSnapshot(state)
        assert radio.valid_result(radio.WlanRadioSnapshot(state))
    for state in ("invalid_input","timeout","busy","session_blocked"):
        assert radio.valid_result(radio.WlanRadioSnapshot(state))
        assert radio.validate_result({"state":state}) == radio.WlanRadioSnapshot("malformed")
    base={"state":"observed","total":1,"matrix":list(_cell(1))}
    for raw in (None,[],True,{},{"state":"none","total":0},{"state":"OBSERVED"},
                {**base,"total":0},{**base,"total":65},{**base,"total":True},
                {**base,"total":1.0},{**base,"total":"1"},{**base,"matrix":_cell(1)},
                {**base,"matrix":[1]+[0]*7},{**base,"matrix":[1]+[0]*9},
                {**base,"matrix":[True]+[0]*8},{**base,"matrix":[1.0]+[0]*8},
                {**base,"matrix":[-1,2]+[0]*7},{**base,"matrix":[2]+[0]*8},
                {**base,"matrix":[0]*9},{**base,"index":"PRIVATE"}):
        assert radio.validate_result(raw)==radio.WlanRadioSnapshot("malformed")
    for data in (None,"",b"",b"PRIVATE",b" " * 513,b'\xff',
                 b'{"state":"none","state":"unavailable"}',
                 b'{"state":"observed","total":NaN,"matrix":[]}',
                 b'{"state":"none"} trailing', b'{"state":"none","guid":"PRIVATE"}'):
        assert radio._parse(data)==radio.WlanRadioSnapshot("malformed")
    assert radio._parse(json.dumps(base).encode())==radio.WlanRadioSnapshot("observed",1,_cell(1))


def test_fixed_system_root_and_x64_guards_are_mocked(monkeypatch):
    path=SimpleNamespace(splitdrive=ntpath.splitdrive,isabs=ntpath.isabs,normpath=ntpath.normpath,
                         normcase=ntpath.normcase,join=ntpath.join,
                         realpath=Mock(side_effect=lambda p:p),isfile=Mock(return_value=True),
                         islink=Mock(return_value=False))
    monkeypatch.setattr(session,"os",SimpleNamespace(path=path))
    get=Mock()
    def fill(buffer, capacity):
        assert capacity==32768
        buffer.value=r"C:\Windows"
        return len(buffer.value)
    get.side_effect=fill
    load=Mock(return_value=SimpleNamespace(GetSystemWindowsDirectoryW=get))
    monkeypatch.setattr(session.ctypes,"WinDLL",load,raising=False)
    assert session._system_powershell()==_EXE
    load.assert_called_once_with("kernel32.dll",winmode=0x00000800)
    assert get.restype is session.ctypes.c_uint32
    path.isfile.assert_called_once_with(_EXE)
    for bad in (0,32768,True,-1,1):
        get.side_effect=None;get.return_value=bad
        assert session._system_powershell() is None
    get.side_effect=fill;path.realpath.side_effect=lambda p:p if p!=_EXE else r"C:\Other\powershell.exe"
    assert session._system_powershell() is None
    path.realpath.side_effect=lambda p:p;path.islink.return_value=True
    assert session._system_powershell() is None
    monkeypatch.setattr(pw,"IS_WINDOWS",True)
    monkeypatch.setattr(session.struct,"calcsize",lambda _:8)
    monkeypatch.setattr(session.sysconfig,"get_platform",lambda:"win-amd64")
    assert session._supported_process()
    monkeypatch.setattr(session.sysconfig,"get_platform",lambda:"win-arm64")
    assert not session._supported_process()
    monkeypatch.setattr(session.sysconfig,"get_platform",lambda:"win-amd64")
    monkeypatch.setattr(session.struct,"calcsize",lambda _:4)
    assert not session._supported_process()
    monkeypatch.setattr(pw,"IS_WINDOWS",False)
    assert not session._supported_process()


def test_static_command_guid_only_stdin_and_normal_owner(monkeypatch,caplog):
    monkeypatch.setattr(session,"_supported_process",lambda:True)
    monkeypatch.setattr(session,"_system_powershell",lambda:_EXE)
    monkeypatch.setattr(session,"_SEALED",False)
    monkeypatch.setattr(session,"_ABANDONED",None)
    owner=object();child=Mock()
    child.returncode=0
    child.communicate.return_value=(b'{"state":"observed","total":1,"matrix":[0,1,0,0,0,0,0,0,0]}\r\n',None)
    launch=Mock(return_value=child)
    monkeypatch.setattr(subprocess,"Popen",launch)
    result=radio.read_owned_wlan_radio(owner=owner,interface_guid=_GUID)
    assert result.owner is owner and result.snapshot==radio.WlanRadioSnapshot("observed",1,_cell(1))
    launch.assert_called_once_with([_EXE,"-NoLogo","-NoProfile","-NonInteractive","-Command",radio._READ_PS],
                                   stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                                   creationflags=pw.CREATE_NO_WINDOW)
    child.communicate.assert_called_once_with((_GUID+"\n").encode("ascii"),timeout=5.0)
    assert _GUID not in repr(launch.call_args) and _GUID not in repr(result)
    assert not child.kill.called and not child.wait.called and not session._SEALED
    for state in radio._PROVIDER_STATES:
        child.communicate.return_value=(json.dumps({"state":state}).encode(),None)
        assert radio.read_owned_wlan_radio(owner=owner,interface_guid=_GUID).snapshot==radio.WlanRadioSnapshot(state)
    child.communicate.return_value=(b"PRIVATE-OUTPUT",None)
    value=radio.read_owned_wlan_radio(owner=owner,interface_guid=_GUID)
    assert value.snapshot==radio.WlanRadioSnapshot("malformed") and "PRIVATE" not in repr(value)
    launch.reset_mock()
    assert radio.read_owned_wlan_radio(owner=owner,interface_guid="invalid").snapshot.state=="invalid_input"
    monkeypatch.setattr(session,"_supported_process",lambda:False)
    assert radio.read_owned_wlan_radio(owner=owner,interface_guid=_GUID).snapshot.state=="incompatible"
    monkeypatch.setattr(session,"_supported_process",lambda:True)
    monkeypatch.setattr(session,"_system_powershell",lambda:None)
    assert radio.read_owned_wlan_radio(owner=owner,interface_guid=_GUID).snapshot.state=="incompatible"
    launch.assert_not_called()
    assert "PRIVATE" not in caplog.text and _GUID not in caplog.text
    for entry in ("WlanOpenHandle","WlanQueryInterface","WlanFreeMemory","WlanCloseHandle"):
        assert radio._NATIVE_CS.count('EntryPoint="'+entry+'"')==1
    assert radio._NATIVE_CS.count("DllImportSearchPath.System32")==4
    assert "NativeOpen(2u, IntPtr.Zero, out version, out handle)" in radio._NATIVE_CS
    assert "NativeQuery(handle, ref id, 4u, IntPtr.Zero, out size, out data, IntPtr.Zero)" in radio._NATIVE_CS
    for forbidden in ("WlanEnumInterfaces","WlanScan","WlanSetInterface","WlanConnect","WlanGetAvailableNetworkList",
                      "WlanGetNetworkBssList","WlanRegisterNotification","WlanGetProfile",
                      "Location","netsh","Invoke-Expression"):
        assert forbidden not in radio._READ_PS


def test_timeout_unknown_drain_and_overlap_seal_without_retry(monkeypatch,caplog):
    monkeypatch.setattr(session,"_supported_process",lambda:True)
    monkeypatch.setattr(session,"_system_powershell",lambda:_EXE)
    monkeypatch.setattr(session,"_SEALED",False)
    monkeypatch.setattr(session,"_ABANDONED",None)
    owner=object();child=Mock();launch=Mock(return_value=child)
    monkeypatch.setattr(subprocess,"Popen",launch)
    assert session._LOCK.acquire(blocking=False)
    try:
        assert radio.read_owned_wlan_radio(owner=owner,interface_guid=_GUID).snapshot.state=="busy"
        launch.assert_not_called()
    finally:
        session._LOCK.release()
    for failure,expected in ((subprocess.TimeoutExpired("PRIVATE",5),"timeout"),
                             (RuntimeError("PRIVATE"),"unavailable")):
        session._SEALED=False;session._ABANDONED=None;child.reset_mock();launch.reset_mock()
        child.communicate.side_effect=failure
        child.kill.side_effect=RuntimeError("PRIVATE")
        child.wait.side_effect=subprocess.TimeoutExpired("PRIVATE",1)
        result=radio.read_owned_wlan_radio(owner=owner,interface_guid=_GUID)
        assert result.owner is owner and result.snapshot.state==expected
        assert session._SEALED and session._ABANDONED is child
        child.communicate.assert_called_once_with((_GUID+"\n").encode("ascii"),timeout=5.0)
        child.kill.assert_called_once_with();child.wait.assert_called_once_with(timeout=1.0)
        assert not child.stdout.close.called and not child.stdin.close.called
        assert radio.read_owned_wlan_radio(owner=owner,interface_guid=_GUID).snapshot.state=="session_blocked"
        launch.assert_called_once()
        assert "PRIVATE" not in repr(result)
    session._SEALED=False;session._ABANDONED=None;launch.reset_mock();child.reset_mock()
    child.communicate.side_effect=None;child.communicate.return_value=(b"PRIVATE",None);child.returncode=9
    assert radio.read_owned_wlan_radio(owner=owner,interface_guid=_GUID).snapshot.state=="unavailable"
    assert session._SEALED and session._ABANDONED is child
    child.kill.assert_called_once_with();child.wait.assert_called_once_with(timeout=1.0)
    # No constructor exception class alone proves CreateProcess never happened.
    for failure in (FileNotFoundError("PRIVATE"),PermissionError("PRIVATE"),RuntimeError("PRIVATE")):
        session._SEALED=False;session._ABANDONED=None;launch.reset_mock()
        launch.side_effect=failure
        assert radio.read_owned_wlan_radio(owner=owner,interface_guid=_GUID).snapshot.state=="unavailable"
        assert session._SEALED and session._ABANDONED is None
        assert radio.read_owned_wlan_radio(owner=owner,interface_guid=_GUID).snapshot.state=="session_blocked"
        launch.assert_called_once()

    # Ordinary return-code accessor failure is also an unknown exit receipt.
    session._SEALED=False;session._ABANDONED=None
    child=Mock();child.communicate.return_value=(b"PRIVATE",None)
    type(child).returncode=PropertyMock(side_effect=RuntimeError("PRIVATE"))
    launch=Mock(return_value=child);monkeypatch.setattr(subprocess,"Popen",launch)
    assert radio.read_owned_wlan_radio(owner=owner,interface_guid=_GUID).snapshot.state=="unavailable"
    assert session._SEALED and session._ABANDONED is child
    child.kill.assert_called_once_with();child.wait.assert_called_once_with(timeout=1.0)
    assert radio.read_owned_wlan_radio(owner=owner,interface_guid=_GUID).snapshot.state=="session_blocked"
    launch.assert_called_once()

    for failure in (KeyboardInterrupt("PRIVATE"),SystemExit("PRIVATE")):
        for stage in ("constructor","communicate","returncode"):
            session._SEALED=False;session._ABANDONED=None
            child=Mock();child.communicate.return_value=(b"PRIVATE",None);child.returncode=0
            launch=Mock(return_value=child);monkeypatch.setattr(subprocess,"Popen",launch)
            if stage=="constructor":
                launch.side_effect=failure
            elif stage=="communicate":
                child.communicate.side_effect=failure
            else:
                type(child).returncode=PropertyMock(side_effect=failure)
            with pytest.raises(type(failure)) as caught:
                radio.read_owned_wlan_radio(owner=owner,interface_guid=_GUID)
            assert caught.value is failure
            assert session._SEALED and session._ABANDONED is (None if stage=="constructor" else child)
            if stage=="constructor":
                child.communicate.assert_not_called();child.kill.assert_not_called();child.wait.assert_not_called()
            else:
                child.communicate.assert_called_once_with((_GUID+"\n").encode("ascii"),timeout=5.0)
                child.kill.assert_called_once_with();child.wait.assert_called_once_with(timeout=1.0)
                assert not child.stdout.close.called and not child.stdin.close.called
            assert radio.read_owned_wlan_radio(owner=owner,interface_guid=_GUID).snapshot.state=="session_blocked"
            launch.assert_called_once()

    # A second interrupt during bounded cleanup must not replace the first.
    session._SEALED=False;session._ABANDONED=None
    first=KeyboardInterrupt("PRIVATE")
    child=Mock();child.communicate.side_effect=first;child.kill.side_effect=SystemExit("PRIVATE")
    launch=Mock(return_value=child);monkeypatch.setattr(subprocess,"Popen",launch)
    with pytest.raises(KeyboardInterrupt) as caught:
        radio.read_owned_wlan_radio(owner=owner,interface_guid=_GUID)
    assert caught.value is first and session._SEALED and session._ABANDONED is child
    child.communicate.assert_called_once_with((_GUID+"\n").encode("ascii"),timeout=5.0)
    child.kill.assert_called_once_with();child.wait.assert_not_called()
    assert not child.stdout.close.called and not child.stdin.close.called
    assert radio.read_owned_wlan_radio(owner=owner,interface_guid=_GUID).snapshot.state=="session_blocked"
    launch.assert_called_once()
    assert "PRIVATE" not in caplog.text and _GUID not in caplog.text


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows detached C# compilation and PowerShell AST only")
def test_windows_compiled_fake_transport_and_fixed_abi():
    exe=pw._powershell_exe()
    assert exe
    source64=base64.b64encode(radio._READ_PS.encode()).decode()
    parse=("$ErrorActionPreference='Stop';"
           "$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+source64+"'));"
           "$tokens=$null;$errors=$null;$ast=[System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
           "if($errors.Count -ne 0){exit 1};"
           "$calls=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst] -and $n.GetCommandName() -ceq 'Add-Type'},$true));"
           "if($calls.Count -ne 1){exit 2};"
           "$reads=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.InvokeMemberExpressionAst] -and $n.Member.Extent.Text -ceq 'Read' -and $n.Expression.Extent.Text -ceq '[LanPulse.WlanRadio.Reader]'},$true));"
           "if($reads.Count -ne 1 -or $reads[0].Arguments.Count -ne 1 -or $reads[0].Arguments[0].Extent.Text -cne '$id'){exit 3};"
           "exit 0")
    parsed=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parse],capture_output=True,timeout=15)
    assert parsed.returncode==0 and parsed.stdout==parsed.stderr==b""
    # Compile exactly the production C# declarations plus a fake transport.
    # No WlanAPI entry point or NativeTransport instance is invoked.
    fixture = r'''
namespace LanPulse.WlanRadio {
    internal sealed class FakeTransport : ITransport {
        internal string Trace="";
        internal uint OpenCode=0, Version=2, QueryCode=0, Size=772, CloseCode=0;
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
        private static byte[] Make(uint count) {
            byte[] b=new byte[772];Put(b,0,count);
            for(uint i=0;i<count && i<64;i++) {
                Put(b,4+12*(int)i,i);Put(b,8+12*(int)i,1);Put(b,12+12*(int)i,1);
            }
            return b;
        }
        private static FakeTransport Good() { return new FakeTransport{Bytes=Make(1)}; }
        private static void Check(FakeTransport t,string want,string trace) {
            Need(Reader.Capture(Id,t)==want);Need(t.Trace==trace);
        }
        private static string Cell(int cell,int total) {
            string[] cells=new string[]{"0","0","0","0","0","0","0","0","0"};
            cells[cell]=total.ToString(CultureInfo.InvariantCulture);
            return "{\"state\":\"observed\",\"total\":"+total.ToString(CultureInfo.InvariantCulture)+
                ",\"matrix\":["+String.Join(",",cells)+"]}";
        }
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
            Need(Reader.Project(null)==Reader.Malformed && Reader.Project(new byte[771])==Reader.Malformed &&
                 Reader.Project(new byte[773])==Reader.Malformed);
            Need(Reader.Project(Make(0))==Reader.None && Reader.Project(Make(65))==Reader.Malformed);
            Need(Reader.Project(Make(64))==Cell(0,64));
            uint[] states=new uint[]{1,2,0};
            for(int h=0;h<3;h++)for(int s=0;s<3;s++) {
                var b=Make(1);Put(b,8,states[s]);Put(b,12,states[h]);
                Put(b,16,UInt32.MaxValue); // unused region deliberately not parsed
                Need(Reader.Project(b)==Cell(h*3+s,1));
                var f=Good();f.Bytes=b;Check(f,Cell(h*3+s,1),"OQPFC");
            }
            var mixed=Make(9);
            for(int h=0;h<3;h++)for(int s=0;s<3;s++) {
                int off=4+(h*3+s)*12;Put(mixed,off+4,states[s]);Put(mixed,off+8,states[h]);
            }
            Need(Reader.Project(mixed)=="{\"state\":\"observed\",\"total\":9,\"matrix\":[1,1,1,1,1,1,1,1,1]}");
            var bad=Make(2);Put(bad,16,0);Need(Reader.Project(bad)==Reader.Malformed);
            bad=Make(1);Put(bad,4,64);Need(Reader.Project(bad)==Reader.Malformed);
            bad=Make(1);Put(bad,8,3);Need(Reader.Project(bad)==Reader.Malformed);
            bad=Make(1);Put(bad,12,UInt32.MaxValue);Need(Reader.Project(bad)==Reader.Malformed);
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
            foreach(uint size in new uint[]{0,771,773,UInt32.MaxValue}) {
                t=Good();t.Size=size;Check(t,Reader.Malformed,"OQFC");
            }
            t=Good();t.Bytes=null;Check(t,Reader.Malformed,"OQPFC");
            t=Good();t.Bytes=Make(0);Check(t,Reader.None,"OQPFC");
            t=Good();t.ThrowCopy=true;Check(t,Reader.Unavailable,"OQPFC");
            t=Good();t.ThrowFree=true;Check(t,Reader.Unavailable,"OQPFC");
            t=Good();t.CloseCode=6;Check(t,Reader.Unavailable,"OQPFC");
            t=Good();t.ThrowClose=true;Check(t,Reader.Unavailable,"OQPFC");
            t=Good();t.ThrowFree=true;t.ThrowClose=true;Check(t,Reader.Unavailable,"OQPFC");
            return "DETACHED_WLAN_RADIO_ABI_AND_OWNERSHIP_PASS";
        }
    }
}
'''
    compiled_src=radio._NATIVE_CS+fixture
    script=("$ErrorActionPreference='Stop';$src=@'\n"+compiled_src+"\n'@\n"
            "Add-Type -TypeDefinition $src -ErrorAction Stop | Out-Null\n"
            "[LanPulse.WlanRadio.DetachedTest]::Run()\n")
    compiled=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",script],
                            capture_output=True,timeout=30)
    assert compiled.returncode==0 and compiled.stderr==b""
    assert compiled.stdout.strip()==b"DETACHED_WLAN_RADIO_ABI_AND_OWNERSHIP_PASS"
