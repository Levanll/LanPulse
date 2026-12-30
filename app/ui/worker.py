"""后台任务执行器。

体检与修复都是阻塞型系统调用（PowerShell 每次 1-3 秒），必须离开 UI 线程，
否则窗口会白屏。这里用 QThreadPool + QRunnable 提供"一个任务、一个进度、一个结果"
的最小模型，不引入 asyncio（Qt 事件循环与 asyncio 混用会带来生命周期问题）。
"""
from __future__ import annotations

import inspect
import logging
import traceback
from threading import Event
from concurrent.futures import CancelledError
from dataclasses import dataclass
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal, Slot

log = logging.getLogger("lanpulse.worker")


@dataclass
class TaskResult:
    ok: bool
    value: Any = None
    error: str = ""


class _Signals(QObject):
    progress = Signal(int, int, str)   # done, total, 说明
    finished = Signal(object)           # TaskResult


class _Runnable(QRunnable):
    def __init__(self, fn: Callable[..., Any], kwargs: dict[str, Any], cancellable: bool) -> None:
        super().__init__()
        self.fn = fn
        self.kwargs = kwargs
        self.signals = _Signals()
        self._cancelled = Event()
        self.cancellable = cancellable
        self.setAutoDelete(True)

    def cancel(self) -> bool:
        if not self.cancellable:
            return False
        self._cancelled.set()
        return True

    def report(self, done: int, total: int, text: str = "") -> None:
        if self.is_cancelled():
            raise CancelledError
        self.signals.progress.emit(done, total, text)

    def is_cancelled(self) -> bool:
        return self._cancelled.is_set()

    @Slot()
    def run(self) -> None:
        try:
            # 只有任务函数显式声明了 progress 形参时才注入进度回调，
            # 这样同一 runner 既能跑带进度的体检，也能跑无进度的简单操作。
            if "progress" in inspect.signature(self.fn).parameters:
                self.kwargs = {**self.kwargs, "progress": self.report}
            if self.is_cancelled():
                raise CancelledError
            value = self.fn(**self.kwargs)
            self.signals.finished.emit(TaskResult(ok=True, value=value))
        except CancelledError:
            self.signals.finished.emit(TaskResult(ok=False, error="任务已取消"))
        except Exception as exc:  # noqa: BLE001 - 后台任务异常必须回到 UI 展示
            log.error("后台任务失败: %s\n%s", exc, traceback.format_exc())
            self.signals.finished.emit(TaskResult(ok=False, error=f"{type(exc).__name__}: {exc}"))


@dataclass(frozen=True)
class _SensitiveTerminal:
    # A normal pre-call cancellation is not an unexpected worker failure.
    state: str
    value: Any = None


class _SensitiveRunnable(_Runnable):
    """Opt-in task: no raw exception or traceback crosses the worker."""

    @Slot()
    def run(self) -> None:
        try:
            if self.is_cancelled():
                result = _SensitiveTerminal("pre_cancelled")
            else:
                result = _SensitiveTerminal("returned", self.fn(**self.kwargs))
        except BaseException:
            result = _SensitiveTerminal("unexpected")
        try:
            self.signals.finished.emit(result)
        except BaseException:
            # No emitted terminal is assumed. Admission remains quarantined.
            pass


class TaskRunner(QObject):
    """UI 侧的任务发起器。同一 runner 串行化，避免体检与修复并发改状态。"""

    finished = Signal(object)
    failed = Signal(str)
    progress = Signal(int, int, str)
    started = Signal()
    cancelled = Signal()
    sensitive_blocked = Signal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._current: _Runnable | None = None
        self.busy = False
        self._generic_start_uncertain = False
        self._sensitive_uncertain = False
        self._sensitive_starting = False
        self._sensitive_token = None
        self._sensitive_terminal = None
        self._sensitive_drain_checks = 0
        self._sensitive_timer = None
        self._sensitive_watchdog = None

    def run(self, fn: Callable[..., Any], *, cancellable: bool = True, **kwargs: Any) -> bool:
        if self.busy:
            return False
        r = _Runnable(fn, kwargs, cancellable)
        r.signals.progress.connect(self._on_progress)
        r.signals.finished.connect(self._on_done)
        self._current = r
        self.busy = True
        try:
            self._pool.start(r)
        except RuntimeError:
            # Preserve the generic lane's existing behavior, but a failed
            # start cannot establish no runnable was enqueued. Never admit a
            # sensitive lane later in this process on that uncertain pool.
            self._generic_start_uncertain = True
            self._current = None
            self.busy = False
            log.exception("后台线程启动失败")
            return False
        except BaseException:
            self._generic_start_uncertain = True
            raise
        self.started.emit()
        return True

    @property
    def sensitive_admissible(self) -> bool:
        return not self._generic_start_uncertain and not self._sensitive_uncertain

    @property
    def sensitive_quarantined(self) -> bool:
        return type(self._current) is _SensitiveRunnable and self._sensitive_uncertain

    def run_sensitive(self, fn: Callable[..., Any], *, request_token: object,
                      **kwargs: Any) -> str:
        """Single opt-in sensitive submission; no raw scheduler diagnostics.

        After the start call is attempted, failure is uncertain; keep the
        exact runnable and busy gate until its exact terminal and pool drain.
        """
        if self.busy or request_token is None or not self.sensitive_admissible:
            return "refused"
        try:
            r = _SensitiveRunnable(fn, kwargs, True)
            r.signals.finished.connect(self._on_sensitive_done)
            if self._sensitive_timer is None:
                timer = QTimer(self)
                timer.setSingleShot(True)
                timer.timeout.connect(self._check_sensitive_drain)
                self._sensitive_timer = timer
            if self._sensitive_watchdog is None:
                watchdog = QTimer(self)
                watchdog.setSingleShot(True)
                watchdog.timeout.connect(self._sensitive_watchdog_timeout)
                self._sensitive_watchdog = watchdog
        except BaseException:
            return "refused"  # no pool.start attempted
        self._current = r
        self.busy = True
        self._sensitive_token = request_token
        self._sensitive_terminal = None
        self._sensitive_drain_checks = 0
        self._sensitive_starting = True
        try:
            self._pool.start(r)
        except BaseException:
            self._sensitive_uncertain = True
            try:
                r.cancel()
            except BaseException:
                pass
            state = "uncertain"
        else:
            state = "started"
        finally:
            self._sensitive_starting = False
        # Even a synchronous terminal during start cannot release admission
        # before the caller receives the scheduling disposition.
        if self._sensitive_terminal is not None:
            self._schedule_sensitive_drain()
        if state == "started":
            try:
                if self._sensitive_terminal is None:
                    self._sensitive_watchdog.start(8000)
                self.started.emit()
            except BaseException:
                self._mark_sensitive_blocked()
                state = "uncertain"
        return state

    def _mark_sensitive_blocked(self) -> None:
        if type(self._current) is not _SensitiveRunnable:
            return
        self._sensitive_uncertain = True
        try:
            if self._sensitive_timer is not None:
                self._sensitive_timer.stop()
            if self._sensitive_watchdog is not None:
                self._sensitive_watchdog.stop()
        except BaseException:
            pass
        try:
            self._current.cancel()
        except BaseException:
            pass
        try:
            self.sensitive_blocked.emit(self._sensitive_token)
        except BaseException:
            pass

    def _schedule_sensitive_drain(self) -> None:
        try:
            self._sensitive_timer.start(5)
        except BaseException:
            self._mark_sensitive_blocked()

    @Slot()
    def _sensitive_watchdog_timeout(self) -> None:
        # A nominally accepted scheduler handoff without an exact terminal
        # is not proof of completion. Quarantine without restarting.
        if type(self._current) is _SensitiveRunnable and self._sensitive_terminal is None:
            self._mark_sensitive_blocked()

    @Slot(object)
    def _on_sensitive_done(self, res: _SensitiveTerminal) -> None:
        try:
            self._receive_sensitive_terminal(res)
        except BaseException:
            self._mark_sensitive_blocked()

    def _receive_sensitive_terminal(self, res: _SensitiveTerminal) -> None:
        current = self._current
        if (type(current) is not _SensitiveRunnable or self.sender() is not current.signals
                or self._sensitive_terminal is not None):
            return
        if (type(res) is not _SensitiveTerminal or type(res.state) is not str
                or res.state not in ("returned", "pre_cancelled", "unexpected")
                or (res.state != "returned" and res.value is not None)):
            self._mark_sensitive_blocked()
            return
        self._sensitive_terminal = (current, res)
        self._sensitive_watchdog.stop()
        if not self._sensitive_starting:
            self._schedule_sensitive_drain()

    @Slot()
    def _check_sensitive_drain(self) -> None:
        try:
            self._check_sensitive_drain_inner()
        except BaseException:
            self._mark_sensitive_blocked()

    def _check_sensitive_drain_inner(self) -> None:
        terminal = self._sensitive_terminal
        current = self._current
        if (type(current) is not _SensitiveRunnable or terminal is None
                or terminal[0] is not current or self._sensitive_starting):
            return
        try:
            active = self._pool.activeThreadCount()
        except BaseException:
            self._mark_sensitive_blocked()
            return
        # This private pool has one admission. An exact terminal proves
        # this runnable executed; zero active threads then witnesses drain.
        # Never block the UI with waitForDone, join or forced termination.
        if type(active) is not int or active < 0:
            self._mark_sensitive_blocked()
            return
        if active:
            self._sensitive_drain_checks += 1
            if self._sensitive_drain_checks >= 200:
                self._mark_sensitive_blocked()
            else:
                self._schedule_sensitive_drain()
            return
        res = terminal[1]
        cancelled = current.is_cancelled()
        if res.state == "unexpected":
            # Stop must not conceal an unexpected escape. Preserve the
            # exact terminal but permanently refuse future sensitive starts.
            self._sensitive_uncertain = True
        try:
            self._sensitive_timer.stop()
        except BaseException:
            self._mark_sensitive_blocked()
            return
        self._sensitive_terminal = None
        self._sensitive_token = None
        self._current = None
        self.busy = False
        # An uncertain start stays blocked for future sensitive attempts
        # even after exact terminal/drain permits unrelated peers again.
        try:
            if res.state == "unexpected":
                self.failed.emit("sensitive_unavailable")
            elif cancelled or res.state == "pre_cancelled":
                self.cancelled.emit()
            else:
                self.finished.emit(res.value)
        except BaseException:
            # No sensitive raw error is forwarded from dispatch.
            pass

    def cancel(self) -> bool:
        """只请求取消。工作线程真正返回前不释放 busy，也不启动新任务。"""
        return self._current is not None and self._current.cancel()

    @Slot(int, int, str)
    def _on_progress(self, done: int, total: int, text: str) -> None:
        current = self._current
        if (type(current) is _Runnable and self.sender() is current.signals
                and not current.is_cancelled()):
            self.progress.emit(done, total, text)

    @Slot(object)
    def _on_done(self, res: TaskResult) -> None:
        # Ignore stale queued signals or a signal from another owned lane.
        current = self._current
        if type(current) is not _Runnable or self.sender() is not current.signals:
            return
        # 取消可能发生在 worker 发信号和主线程收到结果之间。
        cancelled = current.is_cancelled()
        self.busy = False
        self._current = None
        if cancelled:
            self.cancelled.emit()
        elif res.ok:
            self.finished.emit(res.value)
        else:
            self.failed.emit(res.error)

    def wait(self, msec: int = 5000) -> bool:
        return self._pool.waitForDone(msec)


__all__ = ["TaskRunner", "TaskResult"]
