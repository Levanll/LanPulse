"""Private synthetic fake-process tests; no netsh, OS or actual process."""
from __future__ import annotations

import ctypes
import stat
import subprocess
import threading
import unittest
from unittest.mock import patch

from core import excluded_port_member_runner as r
from core.excluded_port_member_parser import MAX_RAW_BYTES


PATH = r._SystemPath(
    r"C:\Windows", r"C:\Windows\System32", r"C:\Windows\System32\netsh.exe")
GOOD = (
    b"\r\nProtocol tcp Port Exclusion Ranges\r\n\r\n"
    b"Start Port    End Port\r\n----------    --------\r\n"
    b"   42         42\r\n\r\n* - Administered port exclusions.\r\n"
)


class ManualClock:
    def __init__(self):
        self._value = 100.0
        self._lock = threading.Lock()

    def __call__(self):
        with self._lock:
            return self._value

    def expire(self):
        with self._lock:
            self._value += 100.0


class FakePipe:
    def __init__(self, raw=b"", *, block=None, bad=None, close_error=False):
        self.raw = raw
        self.offset = 0
        self.block = block
        self.bad = bad
        self.close_error = close_error
        self.read_sizes = []
        self.closed = 0
        self.entered = threading.Event()

    def readinto(self, buffer):
        self.read_sizes.append(len(buffer))
        self.entered.set()
        if self.block is not None and not self.block.wait(4):
            raise RuntimeError("test block did not release")
        if self.bad is not None:
            if isinstance(self.bad, BaseException):
                raise self.bad
            return self.bad
        n = min(len(buffer), len(self.raw) - self.offset)
        buffer[:n] = self.raw[self.offset:self.offset + n]
        self.offset += n
        return n

    def close(self):
        self.closed += 1
        if self.close_error:
            raise RuntimeError("synthetic close error")


class FakeProcess:
    def __init__(self, stdout=None, stderr=None, *, rc=0, wait_override=None):
        self.stdout = stdout if stdout is not None else FakePipe(GOOD)
        self.stderr = stderr if stderr is not None else FakePipe()
        self.rc = rc
        self.wait_override = wait_override
        self.kills = 0
        self.waits = []
        self.killed = threading.Event()
        self.waited = threading.Event()

    def poll(self):
        return self.rc

    def kill(self):
        self.kills += 1
        self.rc = -9
        self.killed.set()

    def wait(self, timeout):
        self.waits.append(timeout)
        self.waited.set()
        if self.wait_override is not None:
            return self.wait_override
        if self.rc is None:
            raise subprocess.TimeoutExpired("synthetic", timeout)
        return self.rc


class Factory:
    def __init__(self, process=None, *, resolve=PATH):
        self.process = process or FakeProcess()
        self.resolve_value = resolve
        self.resolutions = 0
        self.plans = []

    def resolver(self):
        self.resolutions += 1
        return self.resolve_value

    def spawn(self, plan, permit):
        self.plans.append(plan)
        if not permit():
            return None
        return self.process

    def boundary(self, clock=None):
        return r._Boundary(self.resolver, self.spawn,
                           timeout=5.0, clock=clock or ManualClock())


def start_read(boundary, owner, port="42", cancel=None):
    done = threading.Event()
    result = []

    def target():
        try:
            result.append(boundary.read(owner=owner, port=port, cancel=cancel))
        finally:
            done.set()

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    return thread, done, result


def finish(case, job):
    thread, done, result = job
    case.assertTrue(done.wait(2))
    thread.join(0.2)
    case.assertFalse(thread.is_alive())
    case.assertEqual(len(result), 1)
    return result[0]


def state(value):
    assert r.valid_result(value.snapshot)
    return value.snapshot.state


class Callable:
    def __init__(self, callback):
        self.callback = callback
        self.argtypes = None
        self.restype = None

    def __call__(self, *args):
        return self.callback(*args)


class NativePlanTests(unittest.TestCase):
    def test_pure_exact_plan_and_closed_inputs(self):
        p = r._fixed_plan(PATH)
        self.assertEqual(p.argv, (
            PATH.executable, "interface", "ipv4", "show", "excludedportrange",
            "protocol=tcp", "store=active",
        ))
        self.assertEqual(p.cwd, PATH.system)
        self.assertEqual(dict(p.env), {
            "SystemRoot": PATH.root, "WINDIR": PATH.root, "PATH": PATH.system,
        })
        for value in (
            None, PATH.executable,
            r._SystemPath(r"C:\Windows\..\Else", PATH.system, PATH.executable),
            r._SystemPath(r"C:\Windows", r"C:\Else", r"C:\Else\netsh.exe"),
            r._SystemPath(PATH.root, PATH.system, r"C:\Windows\System32\other.exe"),
            r._SystemPath(r"\\server\Windows", PATH.system, PATH.executable),
            r._SystemPath("C:Windows", PATH.system, PATH.executable),
            r._SystemPath("C:\nWindows", PATH.system, PATH.executable),
            r._SystemPath("C:\\W\"indows", PATH.system, PATH.executable),
        ):
            self.assertIsNone(r._fixed_plan(value))

    def test_native_machine_exact_types_and_architecture(self):
        class Kernel:
            pass
        for process_machine, native_machine, rc, accepted in (
            (0, 0x8664, 1, True), (0x014c, 0x8664, 1, False),
            (0, 0xaa64, 1, False), (0x8664, 0xaa64, 1, False),
            (0, 0x8664, 0, False),
        ):
            kernel = Kernel()
            kernel.GetCurrentProcess = Callable(lambda: 123)

            def query(handle, process_ptr, native_ptr):
                self.assertEqual(handle, 123)
                ctypes.cast(process_ptr, ctypes.POINTER(ctypes.c_uint16))[0] = process_machine
                ctypes.cast(native_ptr, ctypes.POINTER(ctypes.c_uint16))[0] = native_machine
                return rc

            kernel.IsWow64Process2 = Callable(query)
            self.assertIs(r._native_machine(kernel), accepted)
            self.assertEqual(kernel.GetCurrentProcess.argtypes, ())
            self.assertIs(kernel.GetCurrentProcess.restype, ctypes.c_void_p)
            self.assertEqual(kernel.IsWow64Process2.argtypes, (
                ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint16),
                ctypes.POINTER(ctypes.c_uint16),
            ))
            self.assertIs(kernel.IsWow64Process2.restype, ctypes.c_int)

    def test_directory_exact_length(self):
        def correct(buffer, cap):
            self.assertEqual(cap, 32768)
            buffer.value = PATH.root
            return len(PATH.root)
        api = Callable(correct)
        self.assertEqual(r._directory_text(api), PATH.root)
        self.assertEqual(api.argtypes, (ctypes.POINTER(ctypes.c_wchar), ctypes.c_uint32))
        self.assertIs(api.restype, ctypes.c_uint32)
        for value in (0, 32768, 32769, True, -1):
            self.assertIsNone(r._directory_text(Callable(lambda b, n: value)))

        def mismatch(buffer, cap):
            buffer.value = PATH.root
            return len(PATH.root) - 1
        self.assertIsNone(r._directory_text(Callable(mismatch)))

    def test_system_path_no_fallback_with_mocked_os(self):
        class Kernel:
            pass
        kernel = Kernel()
        kernel.GetSystemWindowsDirectoryW = object()
        kernel.GetSystemDirectoryW = object()
        with (patch.object(r, "_native_supported", return_value=True),
              patch.object(r.ctypes, "WinDLL", return_value=kernel, create=True) as dll,
              patch.object(r, "_native_machine", return_value=True),
              patch.object(r, "_directory_text", side_effect=[PATH.root, PATH.system]),
              patch.object(r, "_ordinary_canonical", return_value=True) as guard):
            self.assertEqual(r._system_netsh(), PATH)
            dll.assert_called_once_with("kernel32.dll", winmode=0x00000800)
            self.assertEqual(guard.call_args_list, [
                unittest.mock.call(PATH.root, directory=True),
                unittest.mock.call(PATH.system, directory=True),
                unittest.mock.call(PATH.executable, directory=False),
            ])
        with (patch.object(r, "_native_supported", return_value=False),
              patch.object(r.ctypes, "WinDLL", create=True) as dll):
            self.assertIsNone(r._system_netsh())
            dll.assert_not_called()
        with (patch.object(r, "_native_supported", return_value=True),
              patch.object(r.ctypes, "WinDLL", return_value=kernel, create=True),
              patch.object(r, "_native_machine", return_value=True),
              patch.object(r, "_directory_text", side_effect=[PATH.root, r"C:\Else"])):
            self.assertIsNone(r._system_netsh())

    def test_path_reparse_or_nonregular_rejected_with_mocked_fs(self):
        class Observed:
            st_mode = stat.S_IFREG
            st_file_attributes = 0
        path = "/synthetic/netsh.exe"
        observed = Observed()
        with (patch.object(r.os.path, "isabs", return_value=True),
              patch.object(r.os.path, "normpath", return_value=path),
              patch.object(r.os.path, "realpath", return_value=path) as real,
              patch.object(r.os.path, "normcase", side_effect=lambda x: x),
              patch.object(r.os, "lstat", return_value=observed),
              patch.object(r.stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400, create=True)):
            self.assertTrue(r._ordinary_canonical(path, directory=False))
            real.assert_called_once_with(path, strict=True)
            observed.st_file_attributes = 0x400
            self.assertFalse(r._ordinary_canonical(path, directory=False))
            observed.st_file_attributes = 0
            observed.st_mode = stat.S_IFDIR
            self.assertFalse(r._ordinary_canonical(path, directory=False))
            self.assertTrue(r._ordinary_canonical(path, directory=True))
            observed.st_file_attributes = None
            self.assertFalse(r._ordinary_canonical(path, directory=True))

    def test_actual_spawn_adapter_only_mocked_popen(self):
        plan = r._fixed_plan(PATH)
        fake = FakeProcess()
        with (patch.object(r, "_system_netsh", return_value=PATH),
              patch.object(r.subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True),
              patch.object(r.subprocess, "Popen", return_value=fake) as popen):
            self.assertIs(r._spawn_fixed(plan, lambda: True), fake)
            popen.assert_called_once_with(
                list(plan.argv), executable=PATH.executable, cwd=PATH.system,
                env=dict(plan.env), shell=False, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0,
                text=False, close_fds=True, creationflags=0x08000000,
            )
            popen.reset_mock()
            self.assertIsNone(r._spawn_fixed(plan, lambda: False))
            popen.assert_not_called()
        with (patch.object(r, "_system_netsh", return_value=None),
              patch.object(r.subprocess, "Popen") as popen):
            with self.assertRaises(ValueError):
                r._spawn_fixed(plan, lambda: True)
            popen.assert_not_called()
        with patch.object(r.subprocess, "Popen") as popen:
            bad = r._LaunchPlan((PATH.executable, "set"), PATH.system, plan.env)
            with self.assertRaises(ValueError):
                r._spawn_fixed(bad, lambda: True)
            popen.assert_not_called()


class CaptureTests(unittest.TestCase):
    def test_exact_cap_is_confirmed_by_eof_and_fixed_chunks(self):
        pipe = FakePipe(b"1234567")
        c = r._Capture(pipe, 7, threading.Event())
        c.consume()
        self.assertTrue(c.eof and c.done.is_set() and not c.overflow and not c.fault)
        self.assertEqual(bytes(c.buffer), b"1234567")
        self.assertEqual(c.used, 7)
        self.assertEqual(pipe.read_sizes, [r._CHUNK, r._CHUNK])
        self.assertEqual(len(c.buffer), 7)
        self.assertEqual(len(c.chunk), r._CHUNK)

    def test_overflow_never_grows_retained_buffer(self):
        # Exactly one full chunk then one excess byte. All allocations fixed.
        pipe = FakePipe(b"x" * (r._CHUNK + 1))
        c = r._Capture(pipe, r._CHUNK, threading.Event())
        c.consume()
        self.assertTrue(c.overflow and not c.eof)
        self.assertEqual(c.used, r._CHUNK)
        self.assertEqual(len(c.buffer), r._CHUNK)
        self.assertEqual(pipe.read_sizes, [r._CHUNK, r._CHUNK])
        c.wipe()
        self.assertEqual(bytes(c.buffer), b"\0" * r._CHUNK)

    def test_retire_after_finalize_publication_wipes_even_before_thread_exit(self):
        capture = r._Capture(FakePipe(b"private fixture bytes"), 32, threading.Event())
        entered, release = threading.Event(), threading.Event()
        original_done = capture.done

        class DelayedDone:
            def is_set(self):
                return original_done.is_set()

            def set(self):
                # Reader is inside finalization lock after observing abort.
                entered.set()
                if not release.wait(4):
                    raise RuntimeError("fixture did not release")
                original_done.set()

        capture.done = DelayedDone()
        reader = threading.Thread(target=capture.consume, daemon=True)
        reader.start()
        retirement_done = threading.Event()

        def retire():
            capture.abort.set()
            capture.retire()
            retirement_done.set()

        retiring = threading.Thread(target=retire, daemon=True)
        try:
            self.assertTrue(entered.wait(2))
            self.assertEqual(bytes(capture.buffer[:capture.used]), b"private fixture bytes")
            retiring.start()
            self.assertTrue(capture.abort.wait(2))
        finally:
            release.set()
        self.assertTrue(retirement_done.wait(2))
        reader.join(0.2)
        retiring.join(0.2)
        self.assertTrue(original_done.is_set())
        self.assertEqual(bytes(capture.buffer), bytes(32))
        self.assertEqual(bytes(capture.chunk), bytes(r._CHUNK))

    def test_retire_before_reader_finalization_wipes_when_read_returns(self):
        release = threading.Event()
        pipe = FakePipe(b"private fixture bytes", block=release)
        capture = r._Capture(pipe, 32, threading.Event())
        reader = threading.Thread(target=capture.consume, daemon=True)
        reader.start()
        try:
            self.assertTrue(pipe.entered.wait(2))
            capture.abort.set()
            capture.retire()
            self.assertFalse(capture.done.is_set())
        finally:
            release.set()
        self.assertTrue(capture.done.wait(2))
        self.assertEqual(bytes(capture.buffer), bytes(32))
        self.assertEqual(bytes(capture.chunk), bytes(r._CHUNK))

    def test_wipe_fault_marks_completed_capture_unavailable_without_losing_done(self):
        capture = r._Capture(FakePipe(b"fixture"), 32, threading.Event())
        with patch.object(r._Capture, "_zero", return_value=False):
            capture.consume()
        self.assertTrue(capture.done.is_set() and capture.fault)

    def test_invalid_or_exception_read_is_not_eof(self):
        for value in (True, -1, r._CHUNK + 1, "1", RuntimeError("synthetic raw error")):
            c = r._Capture(FakePipe(bad=value), 7, threading.Event())
            c.consume()
            self.assertTrue(c.fault and c.done.is_set() and not c.eof)
            self.assertEqual(c.used, 0)


class BoundaryTests(unittest.TestCase):
    def test_success_exact_owner_and_no_input_in_command(self):
        first, second = object(), object()
        f = Factory()
        boundary = f.boundary()
        answer = boundary.read(owner=first, port="42")
        self.assertIs(answer.owner, first)
        self.assertIsNot(answer.owner, second)
        self.assertEqual(state(answer), "listed")
        self.assertEqual(f.plans, [r._fixed_plan(PATH)])
        self.assertNotIn("42", f.plans[0].argv)
        self.assertEqual(f.process.stdout.closed, 1)
        self.assertEqual(f.process.stderr.closed, 1)
        self.assertEqual(f.process.kills, 0)
        self.assertEqual(f.process.waits, [0])
        self.assertEqual(f.process.stdout.read_sizes, [r._CHUNK, r._CHUNK])

    def test_invalid_or_pre_cancelled_never_resolves_or_spawns(self):
        f = Factory()
        b = f.boundary()
        owner = object()
        self.assertEqual(state(b.read(owner=owner, port="42;netsh")), "invalid_input")
        cancel = threading.Event()
        cancel.set()
        self.assertEqual(state(b.read(owner=owner, port="42", cancel=cancel)), "cancelled")
        self.assertEqual(f.resolutions, 0)
        self.assertEqual(f.plans, [])

    def test_incompatible_path_or_spawn_error(self):
        f = Factory(resolve=None)
        b = f.boundary()
        self.assertEqual(state(b.read(owner=object(), port="42")), "incompatible")
        self.assertEqual(f.plans, [])
        def broken(plan, permit):
            raise RuntimeError("private synthetic marker")
        b = r._Boundary(lambda: PATH, broken, clock=ManualClock())
        answer = b.read(owner=object(), port="42")
        self.assertEqual(state(answer), "unavailable")
        self.assertNotIn("private synthetic marker", repr(answer.snapshot))
        self.assertEqual(state(b.read(owner=object(), port="42")), "session_blocked")

    def test_stderr_nonempty_and_nonzero_never_classify(self):
        for rc in (0, 7):
            p = FakeProcess(stderr=FakePipe(b"private raw diagnostic"), rc=rc)
            f = Factory(p)
            b = f.boundary()
            answer = b.read(owner=object(), port="42")
            self.assertEqual(state(answer), "unavailable")
            self.assertNotIn("private raw diagnostic", repr(answer.snapshot))
            self.assertEqual(p.stdout.closed, 1)
            self.assertEqual(p.stderr.closed, 1)
            self.assertEqual(p.kills, 0)
            if rc:
                self.assertEqual(state(b.read(owner=object(), port="42")), "session_blocked")
                self.assertEqual(len(f.plans), 1)

    def test_nonzero_known_drain_cancel_and_deadline_still_seal(self):
        for expired in (False, True):
            clock, cancel = ManualClock(), threading.Event()

            class ClosingPipe(FakePipe):
                def close(self):
                    super().close()
                    if expired:
                        clock.expire()
                    else:
                        cancel.set()

            p = FakeProcess(stdout=ClosingPipe(GOOD), rc=7)
            f = Factory(p)
            b = f.boundary(clock)
            answer = b.read(owner=object(), port="42", cancel=cancel)
            self.assertEqual(state(answer), "timeout" if expired else "cancelled")
            self.assertIsNone(b._abandoned)
            self.assertEqual(p.kills, 0)
            self.assertEqual(p.waits, [0])
            self.assertEqual((p.stdout.closed, p.stderr.closed), (1, 1))
            self.assertEqual(state(b.read(owner=object(), port="42")), "session_blocked")
            self.assertEqual(len(f.plans), 1)

    def test_event_allocation_failure_cannot_strand_gate(self):
        f = Factory()
        b = f.boundary()
        cancel = threading.Event()
        # Patch constructor via subclass to retain isinstance/type semantics
        # for the supplied exact Event while failing the local abort creation.
        class FailOnceEvent(threading.Event):
            fail = False

            def __init__(self):
                if self.fail:
                    raise MemoryError("synthetic")
                super().__init__()

        supplied = FailOnceEvent()
        with patch.object(r.threading, "Event", FailOnceEvent):
            FailOnceEvent.fail = True
            self.assertEqual(state(b.read(owner=object(), port="42", cancel=supplied)), "unavailable")
            self.assertEqual(state(b.read(owner=object(), port="42")), "unavailable")
        self.assertEqual(f.resolutions, 0)
        self.assertEqual(state(b.read(owner=object(), port="42", cancel=cancel)), "listed")

    def test_partial_capture_allocation_failure_retains_exact_child_and_seals(self):
        f = Factory(FakeProcess(rc=None))
        b = f.boundary()
        original = r._Capture
        built = []

        def factory(pipe, cap, abort):
            if built:
                raise MemoryError("synthetic")
            capture = original(pipe, cap, abort)
            built.append(capture)
            return capture

        with patch.object(r, "_Capture", side_effect=factory):
            self.assertEqual(state(b.read(owner=object(), port="42")), "unavailable")
        self.assertTrue(f.process.waited.wait(2))
        self.assertEqual(f.process.kills, 1)
        self.assertEqual(b._abandoned[2], built)
        self.assertTrue(built[0]._retired)
        self.assertEqual(bytes(built[0].buffer), bytes(MAX_RAW_BYTES))
        self.assertEqual(state(b.read(owner=object(), port="42")), "session_blocked")
        self.assertEqual(len(f.plans), 1)

    def test_reader_start_failure_and_poll_fault_seal_owned_child(self):
        original_start = threading.Thread.start
        for failure in ("start", "start_after", "poll"):
            p = FakeProcess(rc=None)
            f = Factory(p)
            b = f.boundary()
            started = []

            def start(thread):
                target = getattr(thread, "_target", None)
                if getattr(target, "__name__", "") == "consume":
                    started.append(thread)
                    if len(started) == 2:
                        if failure == "start":
                            raise RuntimeError("synthetic")
                        if failure == "start_after":
                            original_start(thread)
                            raise RuntimeError("synthetic")
                return original_start(thread)

            if failure == "poll":
                def poll():
                    raise RuntimeError("synthetic")
                p.poll = poll
            with patch.object(r.threading.Thread, "start", start):
                self.assertEqual(state(b.read(owner=object(), port="42")), "unavailable")
            self.assertTrue(p.waited.wait(2))
            self.assertEqual(state(b.read(owner=object(), port="42")), "session_blocked")
            self.assertEqual(len(f.plans), 1)
            self.assertIs(b._abandoned[1], p)
            for cap in b._abandoned[2]:
                self.assertTrue(cap._retired)
            for cap, thread in zip(b._abandoned[2], started):
                if thread.ident is not None:
                    self.assertTrue(cap.done.wait(2))
                self.assertEqual(bytes(cap.buffer), bytes(len(cap.buffer)))

    def test_finalization_fault_never_classifies_even_after_eof(self):
        f = Factory()
        b = f.boundary()
        with patch.object(r._Capture, "_zero", return_value=False):
            self.assertEqual(state(b.read(owner=object(), port="42")), "unavailable")
        self.assertEqual(state(b.read(owner=object(), port="42")), "session_blocked")
        self.assertEqual(len(f.plans), 1)

    def test_wipe_failure_does_not_override_closed_result_or_strand_gate(self):
        f = Factory()
        b = f.boundary()
        original = r._Capture.wipe

        def broken(capture):
            raise MemoryError("synthetic")

        with patch.object(r._Capture, "wipe", broken):
            self.assertEqual(state(b.read(owner=object(), port="42")), "listed")
        self.assertEqual(state(b.read(owner=object(), port="42")), "session_blocked")
        self.assertEqual(len(f.plans), 1)
        self.assertIs(r._Capture.wipe, original)

    def test_publication_before_retire_hands_only_exact_unclaimed_child(self):
        p = FakeProcess(rc=None)
        f = Factory(p)
        clock = ManualClock()
        attempt = r._LaunchAttempt(f.resolver, f.spawn, clock() + 5, threading.Event(), clock)
        attempt.thread.start()
        self.assertTrue(attempt.done.wait(2))
        self.assertIs(attempt.retire(), p)
        self.assertIsNone(attempt.retire())
        self.assertEqual(attempt.claim(), ("unavailable", None, True))
        attempt.thread.join(0.2)
        self.assertEqual(p.kills, 0)
        self.assertEqual(p.waits, [])
        self.assertEqual(len(f.plans), 1)

    def test_claim_before_retire_never_reissues_exact_child(self):
        p = FakeProcess(rc=None)
        f = Factory(p)
        clock = ManualClock()
        attempt = r._LaunchAttempt(f.resolver, f.spawn, clock() + 5, threading.Event(), clock)
        attempt.thread.start()
        self.assertTrue(attempt.done.wait(2))
        self.assertEqual(attempt.claim(), ("process", p, True))
        self.assertIsNone(attempt.retire())
        self.assertEqual(attempt.claim(), ("unavailable", None, True))
        attempt.thread.join(0.2)
        self.assertEqual(p.kills, 0)
        self.assertEqual(p.waits, [])
        self.assertEqual(len(f.plans), 1)

    def test_capped_stdout_or_stderr_kills_only_exact_child_and_seals(self):
        for stdout, stderr in (
            (FakePipe(b"x" * (MAX_RAW_BYTES + 1)), FakePipe()),
            (FakePipe(GOOD), FakePipe(b"x" * (r._STDERR_CAP + 1))),
        ):
            p = FakeProcess(stdout, stderr, rc=None)
            unrelated = FakeProcess(rc=None)
            f = Factory(p)
            b = f.boundary()
            self.assertEqual(state(b.read(owner=object(), port="42")), "capped")
            self.assertTrue(p.waited.wait(2))
            self.assertEqual(p.kills, 1)
            self.assertEqual(unrelated.kills, 0)
            self.assertEqual(p.stdout.closed, 0)
            self.assertEqual(p.stderr.closed, 0)
            self.assertEqual(state(b.read(owner=object(), port="42")), "session_blocked")
            self.assertEqual(len(f.plans), 1)
            for cap, limit in zip(b._abandoned[2], (MAX_RAW_BYTES, r._STDERR_CAP)):
                self.assertLessEqual(cap.used, limit)
                self.assertEqual(len(cap.buffer), limit)

    def test_bad_read_or_wait_mismatch_refuses(self):
        for p in (
            FakeProcess(stdout=FakePipe(bad=RuntimeError("synthetic")), rc=None),
            FakeProcess(rc=0, wait_override=7),
            FakeProcess(stdout=FakePipe(GOOD, close_error=True), rc=0),
        ):
            f = Factory(p)
            b = f.boundary()
            self.assertEqual(state(b.read(owner=object(), port="42")), "unavailable")
            self.assertEqual(state(b.read(owner=object(), port="42")), "session_blocked")
            self.assertEqual(len(f.plans), 1)

    def test_timeout_while_spawn_blocked_late_exact_child_retired(self):
        entered, release = threading.Event(), threading.Event()
        p = FakeProcess(rc=None)
        clock, owner = ManualClock(), object()
        plans = []

        def spawn(plan, permit):
            self.assertTrue(permit())
            plans.append(plan)
            entered.set()
            release.wait(4)
            return p

        b = r._Boundary(lambda: PATH, spawn, clock=clock)
        job = start_read(b, owner)
        try:
            self.assertTrue(entered.wait(2))
            clock.expire()
            answer = finish(self, job)
            self.assertIs(answer.owner, owner)
            self.assertEqual(state(answer), "timeout")
            self.assertEqual(state(b.read(owner=object(), port="42")), "session_blocked")
            self.assertEqual(len(plans), 1)
            self.assertEqual(p.kills, 0)
        finally:
            release.set()
        self.assertTrue(p.waited.wait(2))
        self.assertEqual(p.kills, 1)
        self.assertEqual(p.stdout.read_sizes, [])
        self.assertEqual(p.stderr.read_sizes, [])
        self.assertEqual(p.stdout.closed, 0)
        self.assertEqual(p.stderr.closed, 0)

    def test_timeout_while_resolver_blocked_prevents_late_spawn(self):
        entered, release = threading.Event(), threading.Event()
        clock, owner = ManualClock(), object()
        calls = []

        def resolver():
            entered.set()
            release.wait(4)
            return PATH
        def spawn(plan, permit):
            calls.append(plan)
            return FakeProcess()

        b = r._Boundary(resolver, spawn, clock=clock)
        job = start_read(b, owner)
        try:
            self.assertTrue(entered.wait(2))
            clock.expire()
            self.assertEqual(state(finish(self, job)), "timeout")
            self.assertEqual(state(b.read(owner=object(), port="42")), "session_blocked")
        finally:
            release.set()
        self.assertTrue(b._abandoned[0].done.wait(2))
        self.assertEqual(calls, [])

    def test_late_preconstruction_permit_refuses_new_process(self):
        entered, release = threading.Event(), threading.Event()
        clock = ManualClock()
        constructed = []

        def spawn(plan, permit):
            entered.set()
            release.wait(4)
            if permit():
                constructed.append(plan)
                return FakeProcess()
            return None

        b = r._Boundary(lambda: PATH, spawn, clock=clock)
        job = start_read(b, object())
        try:
            self.assertTrue(entered.wait(2))
            clock.expire()
            self.assertEqual(state(finish(self, job)), "timeout")
        finally:
            release.set()
        self.assertTrue(b._abandoned[0].done.wait(2))
        self.assertEqual(constructed, [])
        self.assertEqual(state(b.read(owner=object(), port="42")), "session_blocked")

    def test_stop_while_spawn_blocked_busy_peer_owner_never_gets_old_result(self):
        entered, release, cancel = threading.Event(), threading.Event(), threading.Event()
        owner, peer, clock = object(), object(), ManualClock()
        p = FakeProcess(rc=None)
        plans = []

        def spawn(plan, permit):
            self.assertTrue(permit())
            plans.append(plan)
            entered.set()
            release.wait(4)
            return p

        b = r._Boundary(lambda: PATH, spawn, clock=clock)
        job = start_read(b, owner, cancel=cancel)
        try:
            self.assertTrue(entered.wait(2))
            peer_answer = b.read(owner=peer, port="43")
            self.assertIs(peer_answer.owner, peer)
            self.assertEqual(state(peer_answer), "busy")
            cancel.set()
            answer = finish(self, job)
            self.assertIs(answer.owner, owner)
            self.assertIsNot(answer.owner, peer)
            self.assertEqual(state(answer), "cancelled")
            blocked = b.read(owner=peer, port="43")
            self.assertIs(blocked.owner, peer)
            self.assertEqual(state(blocked), "session_blocked")
            self.assertEqual(len(plans), 1)
        finally:
            release.set()
        self.assertTrue(p.waited.wait(2))
        self.assertEqual(p.kills, 1)

    def test_exited_process_with_blocked_pipe_never_proves_drain(self):
        release = threading.Event()
        pipe = FakePipe(GOOD, block=release)
        p = FakeProcess(stdout=pipe, rc=0)
        f = Factory(p)
        clock = ManualClock()
        b = f.boundary(clock)
        job = start_read(b, object())
        try:
            self.assertTrue(pipe.entered.wait(2))
            clock.expire()
            self.assertEqual(state(finish(self, job)), "timeout")
            self.assertTrue(p.waited.wait(2))
            self.assertEqual(p.kills, 0)  # exact process already exited
            self.assertEqual(pipe.closed, 0)
            self.assertEqual(p.stderr.closed, 0)
            self.assertEqual(state(b.read(owner=object(), port="42")), "session_blocked")
        finally:
            release.set()
        self.assertTrue(b._abandoned[2][0].done.wait(2))
        self.assertEqual(pipe.closed, 0)
        self.assertEqual(len(f.plans), 1)


class UiBoundaryTests(unittest.TestCase):
    def test_ui_wrapper_exact_result_and_unexpected_exception_seal(self):
        owner, cancel = object(), threading.Event()
        boundary = Factory().boundary()
        expected = r.ExclusionReadResult(owner, r.ExclusionSnapshot("listed"))
        with (patch.object(r, "_BOUNDARY", boundary),
              patch.object(r, "read_owned", return_value=expected) as read):
            self.assertIs(r.read_for_ui(owner=owner, port="42", cancel=cancel), expected)
            read.assert_called_once_with(owner=owner, port="42", cancel=cancel)
            self.assertFalse(r.session_blocked())
        with (patch.object(r, "_BOUNDARY", boundary),
              patch.object(r, "read_owned", side_effect=RuntimeError("PRIVATE-RAW"))):
            answer = r.read_for_ui(owner=owner, port="42", cancel=cancel)
            self.assertIs(answer.owner, owner)
            self.assertEqual(answer.snapshot.state, "unavailable")
            self.assertNotIn("PRIVATE-RAW", repr(answer))
            self.assertTrue(r.session_blocked())
            r.seal_session()
            self.assertTrue(r.session_blocked())
            self.assertEqual(boundary.read(owner=owner, port="42").snapshot.state, "session_blocked")


if __name__ == "__main__":
    unittest.main()
