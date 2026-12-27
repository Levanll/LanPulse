"""Shared WLAN admission and detached PHY capability tests; no provider calls."""
import base64
import json
import subprocess
from threading import Event, Thread
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import platform_win as pw, wlan_native_session as session
from core import wlan_radio_status as radio, wlan_phy_capability as phy


_GUID = "12345678-1234-1234-1234-123456789abc"
_EXE = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"


def _cell(index,total=1):
    return tuple(total if i==index else 0 for i in range(12))


def snap(state="observed",total=None,counts=None):
    return phy.WlanPhySnapshot(state,total,counts)


def test_closed_phy_counts_and_unsigned_wire_contract():
    assert phy._STATES==("fhss","dsss","irbaseband","ofdm","hrdsss","erp","ht","vht",
                         "dmg","he","eht","unknown")
    assert phy.valid_guid is radio.valid_guid is session.valid_guid
    assert phy.session_blocked is radio.session_blocked is session.session_blocked
    for i in range(12):
        raw={"state":"observed","total":1,"counts":list(_cell(i))}
        value=snap("observed",1,_cell(i))
        assert phy.valid_result(value) and phy.validate_result(raw)==value
        assert phy._parse(json.dumps(raw).encode("ascii"))==value
    assert phy.validate_result({"state":"observed","total":64,"counts":list(_cell(11,64))})==snap("observed",64,_cell(11,64))
    assert phy.validate_result({"state":"observed","total":12,"counts":[1]*12})==snap("observed",12,(1,)*12)
    for state in phy._PROVIDER_STATES:
        assert phy.validate_result({"state":state})==snap(state)
        assert phy.valid_result(snap(state))
        assert phy.validate_result({"state":state,"total":0})==snap("malformed")
    for state in ("invalid_input","busy","timeout","session_blocked"):
        assert phy.valid_result(snap(state))
        assert phy.validate_result({"state":state})==snap("malformed")
    base={"state":"observed","total":1,"counts":list(_cell(4))}
    for raw in (None,[],True,{},{"state":"observed"},{"state":"OBSERVED"},{**base,"total":0},
                {**base,"total":65},{**base,"total":True},{**base,"total":1.0},{**base,"total":"1"},
                {**base,"counts":_cell(4)},{**base,"counts":[1]+[0]*10},{**base,"counts":[1]+[0]*12},
                {**base,"counts":[True]+[0]*11},{**base,"counts":[1.0]+[0]*11},
                {**base,"counts":[-1,2]+[0]*10},{**base,"counts":[2]+[0]*11},{**base,"counts":[0]*12},
                {**base,"guid":"PRIVATE"},{**base,"raw_phy":2147483648},{**base,"frequency":6},
                {**base,"ssid":"PRIVATE"}):
        assert phy.validate_result(raw)==snap("malformed")
    for value in (None,SimpleNamespace(**base),snap("observed",1,None),snap("observed",True,_cell(1)),
                  snap("observed",1,(True,)+(0,)*11),snap("observed",1,(0,)*12),snap("none",0)):
        assert not phy.valid_result(value)
    for output in (None,"",b"",b"PRIVATE",b"x"*513,b"\xff",
                   b'{"state":"none","state":"unavailable"}',
                   br'{"state":"none","\u0073tate":"unavailable"}',
                   b'{"state":"observed","total":NaN,"counts":[]}',
                   b'{"state":"observed","total":Infinity,"counts":[]}',
                   b'{"state":"observed","total":100,"counts":[]}',
                   b'{"state":"observed","total":1e0,"counts":[]}',
                   b'{"state":"observed","total":1,"counts":[1,-0,0,0,0,0,0,0,0,0,0,0]}',
                   b'{"state":"observed","total":1,"counts":[1.0,0,0,0,0,0,0,0,0,0,0,0]}',
                   b'{"state":"observed","total":1,"counts":[1e0,0,0,0,0,0,0,0,0,0,0,0]}',
                   b'{"state":"none"} trailing',
                   b'{"state":"none","raw":"PRIVATE"}'):
        assert phy._parse(output)==snap("malformed")


def _mock_gate(monkeypatch):
    monkeypatch.setattr(session,"_supported_process",lambda:True)
    monkeypatch.setattr(session,"_system_powershell",lambda:_EXE)
    monkeypatch.setattr(session,"_SEALED",False)
    monkeypatch.setattr(session,"_ABANDONED",None)


def test_fixed_phy_script_read_owner_and_no_raw_output(monkeypatch,caplog):
    _mock_gate(monkeypatch)
    owner=object();child=Mock();child.returncode=0
    child.communicate.return_value=(json.dumps({"state":"observed","total":1,"counts":list(_cell(10))}).encode("ascii"),None)
    launch=Mock(return_value=child);monkeypatch.setattr(subprocess,"Popen",launch)
    value=phy.read_owned_wlan_phy(owner=owner,interface_guid=_GUID)
    assert value.owner is owner and value.snapshot==snap("observed",1,_cell(10))
    launch.assert_called_once_with([_EXE,"-NoLogo","-NoProfile","-NonInteractive","-Command",phy._READ_PS],
                                   stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                                   creationflags=pw.CREATE_NO_WINDOW)
    child.communicate.assert_called_once_with((_GUID+"\n").encode("ascii"),timeout=5.0)
    assert _GUID not in repr(launch.call_args) and _GUID not in repr(value)
    assert not child.kill.called and not child.wait.called and not session.session_blocked()
    for state in phy._PROVIDER_STATES:
        child.communicate.return_value=(json.dumps({"state":state}).encode("ascii"),None)
        assert phy.read_owned_wlan_phy(owner=owner,interface_guid=_GUID).snapshot==snap(state)
    child.communicate.return_value=(b"PRIVATE-OUTPUT",None)
    result=phy.read_owned_wlan_phy(owner=owner,interface_guid=_GUID)
    assert result.owner is owner and result.snapshot==snap("malformed") and "PRIVATE" not in repr(result)
    launch.reset_mock()
    for bad in (None,True,_GUID.upper(),_GUID+"\n","localhost",session._ZERO,"';exit;#"):
        assert phy.read_owned_wlan_phy(owner=owner,interface_guid=bad).snapshot==snap("invalid_input")
    # The shared private gate is not a generic script-launch entry point.
    fail=Mock(side_effect=lambda value:value);out=Mock()
    assert session._read_fixed_child(feature="PRIVATE-SCRIPT",interface_guid=_GUID,on_state=fail,on_output=out)=="incompatible"
    fail.assert_called_once_with("incompatible");out.assert_not_called()
    monkeypatch.setattr(session,"_supported_process",lambda:False)
    assert phy.read_owned_wlan_phy(owner=owner,interface_guid=_GUID).snapshot==snap("incompatible")
    monkeypatch.setattr(session,"_supported_process",lambda:True)
    monkeypatch.setattr(session,"_system_powershell",lambda:None)
    assert phy.read_owned_wlan_phy(owner=owner,interface_guid=_GUID).snapshot==snap("incompatible")
    launch.assert_not_called()
    assert "PRIVATE" not in caplog.text and _GUID not in caplog.text
    assert phy._NATIVE_CS.count("DllImportSearchPath.System32")==4
    for entry in ("WlanOpenHandle","WlanGetInterfaceCapability","WlanFreeMemory","WlanCloseHandle"):
        assert phy._NATIVE_CS.count('EntryPoint="'+entry+'"')==1
    assert "NativeOpen(2u, IntPtr.Zero, out version, out handle)" in phy._NATIVE_CS
    assert "NativeCapability(handle, ref id, IntPtr.Zero, out data)" in phy._NATIVE_CS
    assert "Marshal.ReadInt32(data, offset)" in phy._NATIVE_CS and "Marshal.Copy" not in phy._NATIVE_CS
    for forbidden in ("WlanEnumInterfaces","WlanScan","WlanSetInterface","WlanConnect","WlanQueryInterface",
                      "WlanGetAvailableNetworkList","WlanGetNetworkBssList","WlanRegisterNotification",
                      "WlanGetProfile","Location","netsh","Invoke-Expression"):
        assert forbidden not in phy._READ_PS


def test_shared_radio_and_phy_admission_cross_lane_drain_latch(monkeypatch,caplog):
    _mock_gate(monkeypatch)
    owner1,owner2=object(),object()
    reads=((radio.read_owned_wlan_radio,phy.read_owned_wlan_phy,radio._READ_PS,
            b'{"state":"observed","total":1,"matrix":[1,0,0,0,0,0,0,0,0]}',radio.WlanRadioSnapshot("observed",1,(1,)+(0,)*8)),
           (phy.read_owned_wlan_phy,radio.read_owned_wlan_radio,phy._READ_PS,
            b'{"state":"observed","total":1,"counts":[0,0,0,0,0,0,1,0,0,0,0,0]}',snap("observed",1,_cell(6))))
    for first,other,script,raw,expected in reads:
        entered,release=Event(),Event();result=[];errors=[]
        child=Mock();child.returncode=0
        def communicate(data,timeout):
            assert data==(_GUID+"\n").encode("ascii") and timeout==5.0
            entered.set();assert release.wait(5)
            return raw,None
        child.communicate.side_effect=communicate
        launch=Mock(return_value=child);monkeypatch.setattr(subprocess,"Popen",launch)
        def read():
            try:result.append(first(owner=owner1,interface_guid=_GUID))
            except BaseException as exc:errors.append(exc)
        t=Thread(target=read,daemon=True);t.start()
        try:
            assert entered.wait(5)
            other_value=other(owner=owner2,interface_guid=_GUID)
            assert other_value.owner is owner2 and other_value.snapshot.state=="busy"
            assert not session.session_blocked() and launch.call_count==1
        finally:
            release.set();t.join(5)
        assert not t.is_alive() and not errors and len(result)==1
        assert result[0].owner is owner1 and result[0].snapshot==expected
        assert launch.call_args.args[0][-1]==script
        assert session._LOCK.acquire(blocking=False)
        session._LOCK.release()
        assert not session.session_blocked()
    # A timeout seals before bounded cleanup; the other lane cannot launch
    # during that drain, or after the shared latch is left sealed.
    for first,other,script,_,_ in reads:
        session._SEALED=False;session._ABANDONED=None
        cleanup_entered,cleanup_release=Event(),Event();result=[];errors=[]
        child=Mock();child.communicate.side_effect=subprocess.TimeoutExpired("PRIVATE",5)
        def kill():
            cleanup_entered.set();assert cleanup_release.wait(5)
        child.kill.side_effect=kill
        launch=Mock(return_value=child);monkeypatch.setattr(subprocess,"Popen",launch)
        def read_timeout():
            try:result.append(first(owner=owner1,interface_guid=_GUID))
            except BaseException as exc:errors.append(exc)
        t=Thread(target=read_timeout,daemon=True);t.start()
        try:
            assert cleanup_entered.wait(5)
            assert session._SEALED and session._ABANDONED is child
            other_value=other(owner=owner2,interface_guid=_GUID)
            assert other_value.owner is owner2 and other_value.snapshot.state=="busy"
            assert launch.call_count==1 and launch.call_args.args[0][-1]==script
        finally:
            cleanup_release.set();t.join(5)
        assert not t.is_alive() and not errors and len(result)==1
        assert result[0].owner is owner1 and result[0].snapshot.state=="timeout"
        assert other(owner=owner2,interface_guid=_GUID).snapshot.state=="session_blocked"
        assert launch.call_count==1
        child.kill.assert_called_once_with();child.wait.assert_called_once_with(timeout=1.0)
    # In both feature orders an uncertain old attempt seals the other entry.
    for first,other,script,_,_ in reads:
        for mode in ("timeout","constructor","returncode"):
            session._SEALED=False;session._ABANDONED=None
            child=Mock();child.returncode=9;child.communicate.return_value=(b"PRIVATE",None)
            launch=Mock(return_value=child)
            if mode=="timeout":child.communicate.side_effect=subprocess.TimeoutExpired("PRIVATE",5)
            elif mode=="constructor":launch.side_effect=RuntimeError("PRIVATE")
            monkeypatch.setattr(subprocess,"Popen",launch)
            value=first(owner=owner1,interface_guid=_GUID)
            assert value.owner is owner1 and value.snapshot.state==("timeout" if mode=="timeout" else "unavailable")
            assert session._SEALED and session._ABANDONED is (None if mode=="constructor" else child)
            assert radio.session_blocked() and phy.session_blocked()
            blocked=other(owner=owner2,interface_guid=_GUID)
            assert blocked.owner is owner2 and blocked.snapshot.state=="session_blocked"
            assert launch.call_count==1 and launch.call_args.args[0][-1]==script
            if mode=="constructor":
                child.communicate.assert_not_called();child.kill.assert_not_called();child.wait.assert_not_called()
            else:
                child.kill.assert_called_once_with();child.wait.assert_called_once_with(timeout=1.0)
                assert not child.stdout.close.called and not child.stdin.close.called
            assert "PRIVATE" not in repr(value) and _GUID not in repr(value)
    assert "PRIVATE" not in caplog.text and _GUID not in caplog.text


@pytest.mark.skipif(not pw.IS_WINDOWS,reason="Windows detached C# compilation and PowerShell AST only")
def test_windows_compiled_phy_fake_offsets_and_ownership():
    exe=pw._powershell_exe()
    assert exe
    source64=base64.b64encode(phy._READ_PS.encode()).decode()
    parse=("$ErrorActionPreference='Stop';"
           "$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+source64+"'));"
           "$tokens=$null;$errors=$null;$ast=[System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
           "if($errors.Count -ne 0){exit 1};"
           "$calls=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst] -and $n.GetCommandName() -ceq 'Add-Type'},$true));"
           "if($calls.Count -ne 1){exit 2};"
           "$reads=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.InvokeMemberExpressionAst] -and $n.Member.Extent.Text -ceq 'Read' -and $n.Expression.Extent.Text -ceq '[LanPulse.WlanPhyCapability.Reader]'},$true));"
           "if($reads.Count -ne 1 -or $reads[0].Arguments.Count -ne 1 -or $reads[0].Arguments[0].Extent.Text -cne '$id'){exit 3};"
           "exit 0")
    parsed=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",parse],capture_output=True,timeout=15)
    assert parsed.returncode==0 and parsed.stdout==parsed.stderr==b""
    # Compile production C# plus a fake transport. The only NativeTransport
    # method used below reads allocated synthetic memory, never a WLAN API.
    fixture=r'''
namespace LanPulse.WlanPhyCapability {
    internal sealed class FakeTransport : ITransport {
        internal string Trace="";
        internal uint OpenCode=0,Version=2,CapabilityCode=0,CloseCode=0,Count=1;
        internal IntPtr Handle=new IntPtr(13),Data=new IntPtr(29);
        internal uint[] Types=new uint[]{7};
        internal bool ThrowOpen,ThrowCapability,ThrowFree,ThrowClose;
        internal int ThrowRead=-1;
        internal System.Collections.Generic.List<int> Offsets=new System.Collections.Generic.List<int>();
        public uint Open(out uint version,out IntPtr handle) {
            Trace+="O";version=Version;handle=Handle;
            if(ThrowOpen)throw new Exception("PRIVATE");
            return OpenCode;
        }
        public uint Capability(IntPtr handle,Guid id,out IntPtr data) {
            Trace+="Q";
            if(handle!=Handle || id.ToString("D")!="12345678-1234-1234-1234-123456789abc")
                throw new Exception("Fixture scope");
            data=Data;
            if(ThrowCapability)throw new Exception("PRIVATE");
            return CapabilityCode;
        }
        public uint ReadUInt32(IntPtr data,int offset) {
            Trace+="R";Offsets.Add(offset);
            if(data!=Data || offset==ThrowRead)throw new Exception("PRIVATE");
            if(offset==16)return Count;
            if(offset<20 || (offset-20)%4!=0 || (offset-20)/4>=Types.Length)
                throw new Exception("Fixture offset");
            return Types[(offset-20)/4];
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
        private static FakeTransport Good() { return new FakeTransport(); }
        private static void Check(FakeTransport t,string want,string trace,params int[] offsets) {
            Need(Reader.Capture(Id,t)==want);Need(t.Trace==trace);
            Need(t.Offsets.Count==offsets.Length);
            for(int i=0;i<offsets.Length;i++)Need(t.Offsets[i]==offsets[i]);
        }
        private static string Cell(int cell,int total) {
            string[] cells=new string[]{"0","0","0","0","0","0","0","0","0","0","0","0"};
            cells[cell]=total.ToString(CultureInfo.InvariantCulture);
            return "{\"state\":\"observed\",\"total\":"+total.ToString(CultureInfo.InvariantCulture)+
                ",\"counts\":["+String.Join(",",cells)+"]}";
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
            Need(Reader.StructSize==276 && Reader.CountOffset==16 && Reader.FirstTypeOffset==20 && Reader.MaxPhys==64u);
            var u=typeof(uint);var ptr=typeof(IntPtr);var g=typeof(Guid);
            Pin("NativeOpen","WlanOpenHandle",u,u,ptr,u.MakeByRefType(),ptr.MakeByRefType());
            Pin("NativeCapability","WlanGetInterfaceCapability",u,ptr,g.MakeByRefType(),ptr,ptr.MakeByRefType());
            Pin("NativeFree","WlanFreeMemory",typeof(void),ptr);
            Pin("NativeClose","WlanCloseHandle",u,ptr,ptr);
            var cap=typeof(NativeTransport).GetMethod("NativeCapability",
                System.Reflection.BindingFlags.NonPublic|System.Reflection.BindingFlags.Static);
            Need(cap.GetParameters()[3].IsOut && !cap.GetParameters()[1].IsOut);
            // Synthetic owned memory only, verifies real signed-to-unsigned read
            // and offset admission without invoking any WLAN API.
            IntPtr block=Marshal.AllocHGlobal(284);
            try {
                IntPtr data=IntPtr.Add(block,4);
                for(int off=0;off<280;off+=4)Marshal.WriteInt32(data,off,unchecked((int)0xdeadbeefu));
                Marshal.WriteInt32(data,16,2);Marshal.WriteInt32(data,20,unchecked((int)0x80000000u));
                Marshal.WriteInt32(data,24,unchecked((int)0xffffffffu));
                var n=new NativeTransport();
                Need(n.ReadUInt32(data,16)==2u && n.ReadUInt32(data,20)==0x80000000u &&
                     n.ReadUInt32(data,24)==0xffffffffu && n.ReadUInt32(data,272)==0xdeadbeefu);
                foreach(int bad in new int[]{-4,0,4,8,12,15,17,19,21,273,275,276}) {
                    bool rejected=false;try{n.ReadUInt32(data,bad);}catch(ArgumentOutOfRangeException){rejected=true;}
                    Need(rejected);
                }
            } finally { Marshal.FreeHGlobal(block); }
            var t=Good();t.Count=0;Check(t,Reader.None,"OQRFC",16);
            foreach(uint count in new uint[]{65,UInt32.MaxValue}) {
                t=Good();t.Count=count;Check(t,Reader.Malformed,"OQRFC",16);
            }
            foreach(uint value in new uint[]{1,2,3,4,5,6,7,8,9,10,11,0,12,0x7fffffffu,0x80000000u,0xffffffffu}) {
                t=Good();t.Types=new uint[]{value,UInt32.MaxValue}; // unused slot witness
                int cell=value>=1u && value<=11u?(int)value-1:11;
                Check(t,Cell(cell,1),"OQRRFC",16,20);
            }
            t=Good();t.Count=12;t.Types=new uint[]{1,2,3,4,5,6,7,8,9,10,11,0};
            Check(t,"{\"state\":\"observed\",\"total\":12,\"counts\":[1,1,1,1,1,1,1,1,1,1,1,1]}",
                  "OQ"+new String('R',13)+"FC",16,20,24,28,32,36,40,44,48,52,56,60,64);
            t=Good();t.Count=64;t.Types=new uint[64];
            int[] offsets=new int[65];offsets[0]=16;
            for(int i=0;i<64;i++){t.Types[i]=11;offsets[i+1]=20+4*i;}
            Check(t,Cell(10,64),"OQ"+new String('R',65)+"FC",offsets);
            t=Good();Need(Reader.Capture(Id.ToUpperInvariant(),t)==Reader.Malformed && t.Trace=="");
            t=Good();Need(Reader.Capture(Guid.Empty.ToString("D"),t)==Reader.Malformed && t.Trace=="");
            t=Good();t.OpenCode=5;t.Version=0;t.Handle=IntPtr.Zero;Check(t,Reader.Denied,"O");
            t=Good();t.OpenCode=5;Check(t,Reader.Malformed,"O");
            t=Good();t.OpenCode=50;t.Version=0;t.Handle=IntPtr.Zero;Check(t,Reader.Incompatible,"O");
            t=Good();t.OpenCode=1062;t.Version=0;t.Handle=IntPtr.Zero;Check(t,Reader.Unavailable,"O");
            t=Good();t.ThrowOpen=true;Check(t,Reader.Unavailable,"O");
            t=Good();t.Handle=IntPtr.Zero;Check(t,Reader.Malformed,"O");
            t=Good();t.Handle=new IntPtr(-1);Check(t,Reader.Malformed,"O");
            t=Good();t.Version=1;Check(t,Reader.Incompatible,"OC");
            t=Good();t.CapabilityCode=5;t.Data=IntPtr.Zero;Check(t,Reader.Denied,"OQC");
            t=Good();t.CapabilityCode=50;t.Data=IntPtr.Zero;Check(t,Reader.Incompatible,"OQC");
            t=Good();t.CapabilityCode=1168;t.Data=IntPtr.Zero;Check(t,Reader.Unavailable,"OQC");
            t=Good();t.CapabilityCode=5;Check(t,Reader.Malformed,"OQC");
            t=Good();t.Data=IntPtr.Zero;Check(t,Reader.Malformed,"OQC");
            t=Good();t.Data=new IntPtr(-1);Check(t,Reader.Malformed,"OQC");
            t=Good();t.Data=t.Handle;Check(t,Reader.Malformed,"OQC");
            t=Good();t.ThrowCapability=true;Check(t,Reader.Unavailable,"OQC");
            t=Good();t.ThrowRead=16;Check(t,Reader.Unavailable,"OQRFC",16);
            t=Good();t.ThrowRead=20;Check(t,Reader.Unavailable,"OQRRFC",16,20);
            t=Good();t.ThrowFree=true;Check(t,Reader.Unavailable,"OQRRFC",16,20);
            t=Good();t.CloseCode=6;Check(t,Reader.Unavailable,"OQRRFC",16,20);
            t=Good();t.ThrowClose=true;Check(t,Reader.Unavailable,"OQRRFC",16,20);
            t=Good();t.ThrowFree=true;t.ThrowClose=true;Check(t,Reader.Unavailable,"OQRRFC",16,20);
            t=Good();t.Count=65;t.ThrowFree=true;Check(t,Reader.Unavailable,"OQRFC",16);
            return "DETACHED_WLAN_PHY_ABI_OFFSETS_AND_OWNERSHIP_PASS";
        }
    }
}
'''
    compiled_src=phy._NATIVE_CS+fixture
    script=("$ErrorActionPreference='Stop';$src=@'\n"+compiled_src+"\n'@\n"
            "Add-Type -TypeDefinition $src -ErrorAction Stop | Out-Null\n"
            "[LanPulse.WlanPhyCapability.DetachedTest]::Run()\n")
    compiled=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",script],
                            capture_output=True,timeout=30)
    assert compiled.returncode==0 and compiled.stderr==b""
    assert compiled.stdout.strip()==b"DETACHED_WLAN_PHY_ABI_OFFSETS_AND_OWNERSHIP_PASS"
