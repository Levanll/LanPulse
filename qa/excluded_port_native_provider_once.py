"""One synthetic-port native Windows provider acceptance, isolated hosted QA only.

No product edits, no command input from port, no raw provider data in receipt.
A PASS witnesses one admitted same-snapshot grammar agreement, not bindability.
"""
import ntpath
import os
import platform
import re
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

_PORT = "54321"
_TAIL = ("interface", "ipv4", "show", "excludedportrange", "protocol=tcp", "store=active")
_CAP = 64 * 1024
_ROW_CAP = 1024
_STATES = ("ascii", "utf8", "gbk")
_HEADER = (
    ("Protocol tcp Port Exclusion Ranges", "Start Port", "End Port",
     "* - Administered port exclusions."),
    ("协议 tcp 端口排除范围", "开始端口", "结束端口", "* - 管理的端口排除。"),
)


def _strict_shape(text):
    # Independent complete structural parser. No production helper call.
    if not text.endswith("\n"):
        return None
    if "\r" in text:
        if re.search(r"(?<!\r)\n|\r(?!\n)", text):
            return None
        text = text.replace("\r\n", "\n")
    if any((ord(ch) < 32 and ch not in "\t\n") or 127 <= ord(ch) <= 159
           for ch in text):
        return None
    rows = [line.strip(" \t") for line in text[:-1].split("\n")]
    if len(rows) > _ROW_CAP + 12:
        return None
    leading = 0
    trailing = 0
    while rows and rows[0] == "":
        leading += 1
        rows.pop(0)
    while rows and rows[-1] == "":
        trailing += 1
        rows.pop()
    if leading > 2 or trailing > 2 or len(rows) < 6:
        return None
    profile = next((p for p in _HEADER if p[0] == rows[0]), None)
    if profile is None:
        return None
    if not (rows[1] == "" and rows[-2] == "" and rows[-1] == profile[3]
            and re.fullmatch(re.escape(profile[1]) + r"[ \t]+" +
                             re.escape(profile[2]), rows[2], re.ASCII)
            and re.fullmatch(r"-{10}[ \t]+-{8}", rows[3], re.ASCII)):
        return None
    data = rows[4:-2]
    if len(data) > _ROW_CAP:
        return None
    seen = set()
    member = False
    for row in data:
        parts = re.split(r"[ \t]+", row)
        if len(parts) not in (2, 3) or (len(parts) == 3 and parts[2] != "*"):
            return None
        if any(re.fullmatch(r"(?:0|[1-9][0-9]{0,4})", t, re.ASCII) is None
               for t in parts[:2]):
            return None
        low, high = (int(t) for t in parts[:2])
        if not 0 <= low <= high <= 65535 or (low, high) in seen:
            return None
        seen.add((low, high))
        member |= low <= int(_PORT) <= high
    return "listed" if member else "not_listed"


def _independent(raw):
    if (type(raw) is not bytes or not raw or len(raw) > _CAP
            or raw.count(b"\n") > _ROW_CAP + 12 or b"\0" in raw
            or raw.startswith((b"\xef\xbb\xbf", b"\xff\xfe", b"\xfe\xff"))):
        return None, None
    unique = {}
    for codec, label in (("utf-8", "utf8"), ("gbk", "gbk")):
        try:
            decoded = raw.decode(codec, errors="strict")
        except UnicodeDecodeError:
            continue
        if decoded in unique:
            if not raw.isascii():
                return None, None
            unique[decoded] = "ascii"
        else:
            unique[decoded] = label
    supported = []
    for decoded, label in unique.items():
        disposition = _strict_shape(decoded)
        if disposition is not None:
            supported.append((disposition, label))
    if len(supported) != 1:
        return None, None
    return supported[0]


def _fixed_launch_shape(argv, kwargs):
    if type(argv) is not list or len(argv) != 7 or tuple(argv[1:]) != _TAIL:
        return False
    if set(kwargs) != {"executable", "cwd", "env", "shell", "stdin",
                        "stdout", "stderr", "bufsize", "text", "close_fds", "creationflags"}:
        return False
    exe, cwd, env = argv[0], kwargs["cwd"], kwargs["env"]
    if type(exe) is not str or type(cwd) is not str or type(env) is not dict:
        return False
    root = ntpath.dirname(cwd)
    return (ntpath.isabs(root) and ntpath.normpath(root) == root
            and cwd == ntpath.join(root, "System32")
            and exe == ntpath.join(cwd, "netsh.exe") and kwargs["executable"] == exe
            and env == {"SystemRoot": root, "WINDIR": root, "PATH": cwd}
            and kwargs["shell"] is False and kwargs["stdin"] == subprocess.DEVNULL
            and kwargs["stdout"] == subprocess.PIPE and kwargs["stderr"] == subprocess.PIPE
            and type(kwargs["bufsize"]) is int and kwargs["bufsize"] == 0
            and kwargs["text"] is False and kwargs["close_fds"] is True
            and kwargs["creationflags"] == subprocess.CREATE_NO_WINDOW)


def _accept():
    if (os.name != "nt" or platform.machine().upper() != "AMD64"
            or struct.calcsize("P") != 8 or sys.version_info[:2] != (3, 12)):
        return "HOLD_HOST"
    # -I isolates arbitrary inherited module paths. Only exact checkout root.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from core import excluded_port_member_runner as runner
    from core import excluded_port_member_parser as parser
    if (runner._ARGS != _TAIL or runner._BOUNDARY._spawn is not runner._spawn_fixed
            or runner._BOUNDARY._resolver is not runner._system_netsh
            or runner._BOUNDARY._timeout != 5.0 or runner.session_blocked()
            or parser.MAX_RAW_BYTES != _CAP or parser.MAX_ROWS != _ROW_CAP):
        return "HOLD_SOURCE"
    owner, cancel = object(), threading.Event()
    original_spawn, original_parser = subprocess.Popen, runner.parse_membership
    calls = 0
    calls_parse = 0
    owned = None
    encoding = None
    agreed = False
    # Dispositions never recorded in receipt. Keep only in-memory comparison.
    parse_result = None
    shape_ok = False

    def observe_launch(argv, **kwargs):
        nonlocal calls, owned, shape_ok
        calls += 1
        shape_ok = calls == 1 and _fixed_launch_shape(argv, kwargs)
        if not shape_ok:
            raise RuntimeError("provider gate")
        owned = original_spawn(argv, **kwargs)
        return owned

    def observe_parse(raw, port):
        nonlocal calls_parse, encoding, agreed, parse_result
        calls_parse += 1
        if calls_parse != 1 or port != _PORT or owned is None:
            return "malformed"
        # Callback itself must receive only a known completed owned read.
        if (owned.poll() != 0 or owned.returncode != 0
                or not owned.stdout.closed or not owned.stderr.closed):
            return "malformed"
        independent, label = _independent(raw)
        actual = original_parser(raw, port)
        agreed = independent in ("listed", "not_listed") and independent == actual
        encoding = label if agreed else None
        parse_result = actual if agreed else None
        return actual

    # Observe the original actual creation, never fake, never run another
    # command. Keep the observer installed until process exit: if a native
    # creation is late after uncertain return, it cannot fall back and retry.
    subprocess.Popen = observe_launch
    runner.parse_membership = observe_parse
    started = time.monotonic()
    result = runner.read_owned(owner=owner, port=_PORT, cancel=cancel)
    elapsed = time.monotonic() - started
    if (calls != 1 or not shape_ok or owned is None or calls_parse != 1
            or not agreed or encoding not in _STATES or runner.session_blocked()
            or runner._BOUNDARY._abandoned is not None
            or type(result) is not runner.ExclusionReadResult or result.owner is not owner
            or not runner.valid_result(result.snapshot) or result.snapshot.state != parse_result
            or owned.poll() != 0 or owned.returncode != 0
            or not owned.stdout.closed or not owned.stderr.closed
            or not 0 <= elapsed < runner._TIMEOUT):
        return "HOLD_PROVIDER"
    return {"ascii": "PASS_ASCII", "utf8": "PASS_UTF8", "gbk": "PASS_GBK"}[encoding]


def main():
    # Preserve a single receipt fd and redirect *both* streams to the null
    # sink before imports/actual native action. No raw logs, error or repr.
    receipt = None
    receipt_attempted = False
    try:
        receipt = os.dup(1)
        os.set_inheritable(receipt, False)
        null = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(null, 1)
            os.dup2(null, 2)
        finally:
            os.close(null)
        try:
            code = _accept()
        except BaseException:
            code = "HOLD_UNEXPECTED"
        allowed = {"PASS_ASCII", "PASS_UTF8", "PASS_GBK", "HOLD_HOST",
                   "HOLD_SOURCE", "HOLD_PROVIDER", "HOLD_UNEXPECTED"}
        if code not in allowed:
            code = "HOLD_UNEXPECTED"
        receipt_attempted = True
        os.write(receipt, ("native_exclusion_provider_v1:" + code + "\n").encode("ascii"))
        fd, receipt = receipt, None
        os.close(fd)
        if not code.startswith("PASS_"):
            # Give production's existing bounded exact-child cleanup daemon
            # a short grace, without additional command, retry, or join.
            # No guarantee of cleanup if creation/read remains uncertain.
            time.sleep(1.25)
        return 0 if code.startswith("PASS_") else 1
    except BaseException:
        if receipt is not None and not receipt_attempted:
            receipt_attempted = True
            try:
                os.write(receipt, b"native_exclusion_provider_v1:HOLD_UNEXPECTED\n")
                os.close(receipt)
            except BaseException:
                pass
        os._exit(1)


if __name__ == "__main__":
    raise SystemExit(main())
