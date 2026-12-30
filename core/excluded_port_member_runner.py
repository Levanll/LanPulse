"""Private source-only fixed netsh reader boundary prototype.

No system calls on import. Production entry is not wired into any UI or repo.
This source does not prove actual Windows provider behavior. It deliberately
seals the local session on any uncertain launch/drain and never claims that a
stopped UI owns cancellation of an arbitrary OS call/descendant-held pipe.
"""
from __future__ import annotations

import ctypes
from dataclasses import dataclass
import ntpath
import os
import re
import stat
import struct
import subprocess
import sysconfig
import threading
import time

from .excluded_port_member_parser import (
    MAX_RAW_BYTES, normalize_port, parse_membership,
)


_ARGS = ("interface", "ipv4", "show", "excludedportrange", "protocol=tcp", "store=active")
_TIMEOUT = 5.0
_POLL = 0.005
_KILL_WAIT = 1.0
_CHUNK = 4096
_STDERR_CAP = 1024
_STATES = frozenset((
    "listed", "not_listed", "unsupported_output", "malformed", "capped",
    "invalid_input", "incompatible", "unavailable", "timeout", "cancelled",
    "busy", "session_blocked",
))
_PARSE_STATES = frozenset((
    "listed", "not_listed", "unsupported_output", "malformed", "capped",
))


@dataclass(frozen=True)
class ExclusionSnapshot:
    state: str = "unavailable"


@dataclass(frozen=True)
class ExclusionReadResult:
    owner: object
    snapshot: ExclusionSnapshot


def valid_result(value: object) -> bool:
    return (type(value) is ExclusionSnapshot and type(value.state) is str
            and value.state in _STATES)


@dataclass(frozen=True)
class _SystemPath:
    root: str
    system: str
    executable: str


@dataclass(frozen=True)
class _LaunchPlan:
    argv: tuple[str, ...]
    cwd: str
    env: tuple[tuple[str, str], ...]


def _fixed_plan(path: object) -> _LaunchPlan | None:
    """Pure second guard; only resolver-owned native Windows system path."""
    if type(path) is not _SystemPath:
        return None
    root, system, executable = path.root, path.system, path.executable
    if any(type(value) is not str or not value
           or any(ord(ch) < 32 or ord(ch) == 127 or ch == '"' for ch in value)
           for value in (root, system, executable)):
        return None
    drive, _ = ntpath.splitdrive(root)
    if (re.fullmatch(r"[A-Za-z]:", drive, re.ASCII) is None
            or not ntpath.isabs(root) or ntpath.normpath(root) != root
            or ntpath.dirname(root) == root
            or system != ntpath.join(root, "System32")
            or executable != ntpath.join(system, "netsh.exe")):
        return None
    # No arbitrary input or inherited user environment. If the official tool
    # needs anything beyond this minimal OS environment, refuse, no fallback.
    return _LaunchPlan(
        (executable, *_ARGS), system,
        (("SystemRoot", root), ("WINDIR", root), ("PATH", system)),
    )


def _native_supported() -> bool:
    return (os.name == "nt" and struct.calcsize("P") == 8
            and sysconfig.get_platform() == "win-amd64")


def _native_machine(kernel) -> bool:
    """Reject x86 WOW64 and x64-emulated ARM64, not just pointer width."""
    current = kernel.GetCurrentProcess
    current.argtypes = ()
    current.restype = ctypes.c_void_p
    query = kernel.IsWow64Process2
    query.argtypes = (
        ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint16),
        ctypes.POINTER(ctypes.c_uint16),
    )
    query.restype = ctypes.c_int
    process_machine = ctypes.c_uint16(0xffff)
    native_machine = ctypes.c_uint16(0xffff)
    handle = current()
    return bool(
        handle and query(handle, ctypes.byref(process_machine), ctypes.byref(native_machine))
        and process_machine.value == 0x0000 and native_machine.value == 0x8664
    )


def _directory_text(api) -> str | None:
    api.argtypes = (ctypes.POINTER(ctypes.c_wchar), ctypes.c_uint32)
    api.restype = ctypes.c_uint32
    buffer = ctypes.create_unicode_buffer(32768)
    length = api(buffer, len(buffer))
    if type(length) is not int or not 1 <= length < len(buffer):
        return None
    value = buffer.value
    return value if len(value) == length else None


def _ordinary_canonical(path: str, *, directory: bool) -> bool:
    """Conservative current path check; not an atomic CreateProcess pin."""
    try:
        if (not os.path.isabs(path) or os.path.normpath(path) != path
                or os.path.normcase(os.path.realpath(path, strict=True)) != os.path.normcase(path)):
            return False
        observed = os.lstat(path)
        attributes = getattr(observed, "st_file_attributes", None)
        if type(attributes) is not int or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return False
        return stat.S_ISDIR(observed.st_mode) if directory else stat.S_ISREG(observed.st_mode)
    except Exception:
        return False


def _system_netsh() -> _SystemPath | None:
    """Fixed OS-owned System32 native AMD64 only; no PATH/env fallback."""
    try:
        if not _native_supported():
            return None
        kernel = ctypes.WinDLL("kernel32.dll", winmode=0x00000800)
        if not _native_machine(kernel):
            return None
        root = _directory_text(kernel.GetSystemWindowsDirectoryW)
        actual_system = _directory_text(kernel.GetSystemDirectoryW)
        if root is None or actual_system is None:
            return None
        system = ntpath.join(root, "System32")
        executable = ntpath.join(system, "netsh.exe")
        path = _SystemPath(root, system, executable)
        if (_fixed_plan(path) is None
                or ntpath.normcase(actual_system) != ntpath.normcase(system)
                or not _ordinary_canonical(root, directory=True)
                or not _ordinary_canonical(system, directory=True)
                or not _ordinary_canonical(executable, directory=False)):
            return None
        return path
    except Exception:
        return None


def _spawn_fixed(plan: _LaunchPlan, may_construct):
    """Internal only, never accepts a caller command or arbitrary arguments."""
    if type(plan) is not _LaunchPlan:
        raise ValueError("invalid fixed plan")
    cwd = plan.cwd
    root = ntpath.dirname(cwd)
    expected = _fixed_plan(_SystemPath(root, cwd, ntpath.join(cwd, "netsh.exe")))
    if expected is None or plan != expected:
        raise ValueError("invalid fixed plan")
    # Reobserve native architecture and canonical system path directly before
    # construction. No arbitrary path fallback, no shell, no inherited handles.
    live = _system_netsh()
    if live is None or _fixed_plan(live) != expected:
        raise ValueError("system path changed")
    if not may_construct():
        return None
    # Last in-process permit is not syscall-atomic. A retirement racing this
    # CreateProcess call is handled by the exact late-child ownership handoff.
    return subprocess.Popen(
        list(expected.argv), executable=expected.argv[0], cwd=expected.cwd,
        env=dict(expected.env), shell=False, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0, text=False,
        close_fds=True, creationflags=subprocess.CREATE_NO_WINDOW,
    )


class _Capture:
    """One raw blocking pipe, fixed-size retained bytes and fixed read buffer."""
    def __init__(self, pipe, cap: int, abort: threading.Event) -> None:
        self.pipe = pipe
        self.buffer = bytearray(cap)
        self.chunk = bytearray(_CHUNK)
        self.used = 0
        self.eof = False
        self.fault = False
        self.overflow = False
        self.abort = abort
        self.done = threading.Event()
        self._finalize_lock = threading.Lock()
        self._retired = False

    @staticmethod
    def _zero(buffer: bytearray) -> bool:
        # Fixed-size, in-place overwrite; no second size-dependent allocation.
        # Best effort only: no whole heap, OS buffer or atomic erasure claim.
        try:
            for index in range(len(buffer)):
                buffer[index] = 0
            return True
        except BaseException:
            return False

    def wipe(self) -> bool:
        # Caller owns completed reader or holds its finalization lock.
        a = self._zero(self.buffer)
        b = self._zero(self.chunk)
        if not (a and b):
            self.fault = True
        return a and b

    def retire(self) -> None:
        # No lock across readinto. If completion wins, retirement wipes;
        # if retirement wins, reader finalization wipes. No done/alive gap.
        with self._finalize_lock:
            self._retired = True
            if self.done.is_set():
                self.wipe()

    def consume(self) -> None:
        try:
            while not self.abort.is_set():
                n = self.pipe.readinto(self.chunk)
                if self.abort.is_set():
                    break
                if type(n) is not int or not 0 <= n <= len(self.chunk):
                    self.fault = True
                    break
                if n == 0:
                    # Raw unbuffered FileIO readinto() = 0 is EOF; no other
                    # value is treated as EOF or a successful short read.
                    self.eof = True
                    break
                end = self.used + n
                if end > len(self.buffer):
                    # No retained bytes beyond cap, including a one-byte
                    # overrun after an exactly full buffer. Never grow either.
                    self.overflow = True
                    break
                self.buffer[self.used:end] = memoryview(self.chunk)[:n]
                self.used = end
        except BaseException:
            # No exception object or raw output leaves the reader.
            self.fault = True
        finally:
            with self._finalize_lock:
                try:
                    if not self._zero(self.chunk):
                        self.fault = True
                    if self._retired or self.abort.is_set():
                        self.wipe()
                except BaseException:
                    self.fault = True
                finally:
                    self.done.set()


def _kill_exact(process) -> None:
    """Only the returned Popen object, never a PID or process-tree search."""
    if process is None:
        return
    try:
        rc = process.poll()
        if rc is None:
            process.kill()
    except BaseException:
        pass
    try:
        process.wait(timeout=_KILL_WAIT)
    except BaseException:
        pass


class _LaunchAttempt:
    """Asynchronous resolver/Popen handoff with one atomic retirement decision.

    Python cannot cancel a system CreateProcess call already in progress.
    If the deadline or Stop wins, no second launch is admitted. Any exact
    late-returned child is owned by this daemon alone and retired there.
    """
    def __init__(self, resolver, spawn, deadline: float,
                 cancel: threading.Event, clock) -> None:
        self._resolver = resolver
        self._spawn = spawn
        self._deadline = deadline
        self._cancel = cancel
        self._clock = clock
        self._lock = threading.Lock()
        self.done = threading.Event()
        self.retired = False
        self.taken = False
        self.spawn_admitted = False
        self.state = "unavailable"
        self.process = None
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        process = None
        state = "unavailable"
        try:
            resolved = self._resolver()
            plan = _fixed_plan(resolved)
            if plan is None:
                state = "incompatible"
                return
            # No OS operations under the retirement lock. A retirement
            # during resolution prevents spawn. Once this exact launch is
            # admitted, a later retirement owns any late-returned child.
            with self._lock:
                if self.retired or self._cancel.is_set():
                    state = "cancelled"
                    return
                if self._clock() >= self._deadline:
                    state = "timeout"
                    return
                self.spawn_admitted = True
            process = self._spawn(plan, self._may_construct)
            if process is not None:
                state = "process"
        except BaseException:
            # No exception details leak. If spawn was admitted, an exception
            # does not prove no child exists; the session remains sealed.
            state = "unavailable"
        finally:
            with self._lock:
                self.process = process
                self.state = state
                late = self.retired
                self.done.set()
            if late:
                # Retirement preceded publication. Only this daemon may
                # terminate this exact returned child; the caller never got
                # it. No pipe reads/close/join on this uncertain path.
                _kill_exact(process)

    def _may_construct(self) -> bool:
        with self._lock:
            return (self.spawn_admitted and not self.retired
                    and not self._cancel.is_set() and self._clock() < self._deadline)

    def claim(self):
        with self._lock:
            if self.retired or self.taken or not self.done.is_set():
                return "unavailable", None, True
            self.taken = True
            return self.state, self.process, self.spawn_admitted

    def retire(self):
        """Caller receives a child only if publication preceded retirement."""
        with self._lock:
            if self.retired:
                return None
            self.retired = True
            if self.done.is_set() and not self.taken:
                return self.process
            return None


class _Boundary:
    """One-shot lease per request; permanent session seal on uncertainty.

    Constructor injection is private to deterministic fake-process tests.
    Production-facing read_owned() below always uses the fixed instance.
    """
    def __init__(self, resolver, spawn, *, timeout: float = _TIMEOUT,
                 clock=time.monotonic) -> None:
        self._resolver = resolver
        self._spawn = spawn
        self._timeout = timeout
        self._clock = clock
        self._lock = threading.Lock()
        self._sealed = False
        self._abandoned = None

    def _abandon(self, attempt, process, captures, threads, abort: threading.Event) -> None:
        # First fail closed, then attempt bounded cleanup on one separate
        # daemon. Do not join/close a possibly blocked reader/pipe or claim
        # process-tree death. Keep the exact owned objects alive, at most one
        # abandoned request, until app exit. No PID lookup, no taskkill.
        self._sealed = True
        abort.set()
        # Retire the launch handoff first. If it has not published, its own
        # daemon owns eventual late cleanup; it can never be claimed again.
        pending = attempt.retire() if attempt is not None else None
        owned = process if process is not None else pending
        self._abandoned = (attempt, owned, captures, threads, None)
        # Retirement handshake does not wait for native reads or thread exit.
        # Even an unstarted or partially started reader cannot retain new
        # bytes after eventual finalization. A blocked reader stays bounded.
        for capture in captures:
            try:
                capture.retire()
            except BaseException:
                pass

        def cleanup() -> None:
            _kill_exact(owned)

        try:
            cleanup_thread = threading.Thread(target=cleanup, daemon=True)
            self._abandoned = (attempt, owned, captures, threads, cleanup_thread)
            cleanup_thread.start()
        except BaseException:
            # A failed cleanup launch never reopens the lease.
            pass

    def read(self, *, owner: object, port: object,
             cancel: threading.Event | None = None) -> ExclusionReadResult:
        def result(state: str) -> ExclusionReadResult:
            return ExclusionReadResult(owner, ExclusionSnapshot(
                state if state in _STATES else "unavailable"
            ))

        if normalize_port(port) is None:
            return result("invalid_input")
        if cancel is None:
            try:
                cancel = threading.Event()
            except Exception:
                return result("unavailable")
        if type(cancel) is not threading.Event:
            return result("invalid_input")
        if cancel.is_set():
            return result("cancelled")
        # Allocate local bookkeeping before taking the lease. A failure
        # here cannot strand the gate or admit any native operation.
        try:
            attempt = None
            process = None
            captures = []
            threads = []
            abort = threading.Event()
            uncertain = False
        except Exception:
            return result("unavailable")
        if not self._lock.acquire(blocking=False):
            return result("busy")
        try:
            if self._sealed:
                return result("session_blocked")
            deadline = self._clock() + self._timeout
            # Resolve and construct on a separate daemon, so the worker
            # does not wait unboundedly for Popen or a blocked system path
            # call. If startup itself is uncertain the lease remains held.
            attempt = _LaunchAttempt(self._resolver, self._spawn, deadline, cancel, self._clock)
            uncertain = True
            attempt.thread.start()
            while True:
                if cancel.is_set():
                    return result("cancelled")
                now = self._clock()
                if now >= deadline:
                    return result("timeout")
                if attempt.done.is_set():
                    launch_state, process, admitted = attempt.claim()
                    if launch_state != "process":
                        # A completed resolver refusal before the spawn
                        # admission is known to have created no child.
                        if not admitted:
                            uncertain = False
                        return result(launch_state)
                    break
                cancel.wait(min(_POLL, max(0.0, deadline - self._clock())))
            if cancel.is_set():
                return result("cancelled")
            if self._clock() >= deadline:
                return result("timeout")
            if (process.stdout is None or process.stderr is None
                    or process.stdout is process.stderr):
                return result("unavailable")

            captures.append(_Capture(process.stdout, MAX_RAW_BYTES, abort))
            captures.append(_Capture(process.stderr, _STDERR_CAP, abort))
            for capture in captures:
                thread = threading.Thread(target=capture.consume, daemon=True)
                threads.append(thread)
                thread.start()

            while True:
                if cancel.is_set():
                    return result("cancelled")
                if any(c.overflow for c in captures):
                    return result("capped")
                if any(c.fault for c in captures):
                    return result("unavailable")
                now = self._clock()
                if now >= deadline:
                    return result("timeout")
                rc = process.poll()
                if rc is not None and type(rc) is not int:
                    return result("unavailable")
                drained = all(c.done.is_set() and c.eof and not thread.is_alive()
                              for c, thread in zip(captures, threads))
                if rc is not None and drained:
                    # Recheck after acquiring completion witnesses: a fault
                    # published by finalization after the first scan wins.
                    if any(c.fault or c.overflow for c in captures):
                        return result("unavailable")
                    # A completed known drain is the only path allowed to
                    # close the pipe handles. Poll/wait exact same Popen.
                    final_rc = process.wait(timeout=0)
                    if type(final_rc) is not int or final_rc != rc:
                        return result("unavailable")
                    process.stdout.close()
                    process.stderr.close()
                    uncertain = False
                    if rc != 0:
                        # Seal even if cancellation/deadline won during
                        # completed drain. No uncertainty/kill claim here.
                        self._sealed = True
                    if cancel.is_set():
                        return result("cancelled")
                    if self._clock() >= deadline:
                        return result("timeout")
                    if rc != 0:
                        return result("unavailable")
                    if captures[1].used != 0:
                        return result("unavailable")
                    raw = bytes(memoryview(captures[0].buffer)[:captures[0].used])
                    state = parse_membership(raw, port)
                    if cancel.is_set():
                        return result("cancelled")
                    if self._clock() >= deadline:
                        return result("timeout")
                    return result(state if state in _PARSE_STATES else "unavailable")
                cancel.wait(min(_POLL, max(0.0, deadline - self._clock())))
        except Exception:
            return result("unavailable")
        finally:
            try:
                if uncertain:
                    self._sealed = True
                    try:
                        self._abandon(attempt, process, captures, threads, abort)
                    except BaseException:
                        # Never replace the closed receipt or reopen the
                        # session because cleanup bookkeeping failed.
                        pass
                else:
                    for capture in captures:
                        try:
                            if not capture.wipe():
                                self._sealed = True
                        except BaseException:
                            self._sealed = True
            finally:
                self._lock.release()


_BOUNDARY = _Boundary(_system_netsh, _spawn_fixed)


def read_owned(*, owner: object, port: object,
               cancel: threading.Event | None = None) -> ExclusionReadResult:
    """Fixed local feature entry. No command/path/provider injection."""
    return _BOUNDARY.read(owner=owner, port=port, cancel=cancel)


def session_blocked() -> bool:
    """Nonblocking sticky local latch; no reset or new native operation."""
    return _BOUNDARY._sealed


def seal_session() -> None:
    """Conservative feature-only seal for an unexpected scheduling boundary."""
    _BOUNDARY._sealed = True


def read_for_ui(*, owner: object, port: object,
                cancel: threading.Event) -> ExclusionReadResult:
    """Contain unexpected feature exceptions before generic worker logging."""
    try:
        return read_owned(owner=owner, port=port, cancel=cancel)
    except BaseException:
        # Unexpected escape cannot prove no process was created. Fail closed;
        # never expose arbitrary exception text to generic task logging.
        seal_session()
        return ExclusionReadResult(owner, ExclusionSnapshot("unavailable"))
