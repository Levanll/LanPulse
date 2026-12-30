"""Exact sender and sensitive scheduler quarantine; synthetic Qt workers only."""
from __future__ import annotations

from threading import Event

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.ui.worker import TaskResult, TaskRunner


def _app():
    return QApplication.instance() or QApplication(["sensitive-worker", "-platform", "offscreen"])


def _drain(app, runner):
    for _ in range(300):
        app.processEvents()
        if not runner.busy:
            return
        QTest.qWait(5)
    raise AssertionError("synthetic task did not drain")


def test_sensitive_start_before_enqueue_throw_quarantines_without_raw(caplog):
    app = _app()
    runner = TaskRunner()
    sentinel = "PRIVATE_START_BEFORE_ENQUEUE"
    attempts = []

    class Throw:
        def start(self, runnable):
            attempts.append(runnable)
            raise RuntimeError(sentinel)

        def activeThreadCount(self):
            return 0

    runner._pool = Throw()
    outcomes = []
    runner.finished.connect(lambda value: outcomes.append("finished"))
    runner.failed.connect(lambda value: outcomes.append("failed"))
    runner.cancelled.connect(lambda: outcomes.append("cancelled"))
    owner = object()
    try:
        assert runner.run_sensitive(lambda: "never", request_token=owner) == "uncertain"
        assert runner.busy and runner.sensitive_quarantined and not runner.sensitive_admissible
        assert runner._current is attempts[0] and len(attempts) == 1
        assert not runner.run(lambda: "peer")
        assert runner.run_sensitive(lambda: "retry", request_token=object()) == "refused"
        for _ in range(5):
            app.processEvents(); QTest.qWait(5)
        assert runner.busy and runner._current is attempts[0] and not outcomes
        assert sentinel not in caplog.text
    finally:
        runner.deleteLater(); app.processEvents()


def test_sensitive_start_after_enqueue_exact_terminal_only_and_stale_sender(caplog):
    app = _app()
    runner = TaskRunner()
    pool = runner._pool
    entered, release = Event(), Event()
    peer_entered, peer_release = Event(), Event()
    sentinel = "PRIVATE_START_AFTER_ENQUEUE"
    outcomes = []

    class EnqueueThrow:
        def start(self, runnable):
            pool.start(runnable)
            assert entered.wait(3)
            raise RuntimeError(sentinel)

        def activeThreadCount(self):
            return pool.activeThreadCount()

    runner._pool = EnqueueThrow()
    runner.finished.connect(lambda value: outcomes.append(("done", value)))
    runner.failed.connect(lambda value: outcomes.append(("failed", value)))
    runner.cancelled.connect(lambda: outcomes.append(("cancelled", None)))

    def sensitive():
        entered.set()
        release.wait(5)
        return "sensitive-result"

    def peer():
        peer_entered.set()
        peer_release.wait(5)
        return "peer-result"

    try:
        assert runner.run_sensitive(sensitive, request_token=object()) == "uncertain"
        old_signals = runner._current.signals
        assert runner.busy and runner.sensitive_quarantined and not runner.run(peer)
        release.set(); assert pool.waitForDone(3000)
        _drain(app, runner)
        assert outcomes == [("cancelled", None)] and not runner.sensitive_admissible
        runner._pool = pool
        assert runner.run(peer) and peer_entered.wait(3)
        current = runner._current
        old_signals.finished.emit(TaskResult(ok=True, value="late-old"))
        app.processEvents()
        assert runner.busy and runner._current is current
        assert outcomes == [("cancelled", None)]
        peer_release.set(); assert pool.waitForDone(3000); _drain(app, runner)
        assert outcomes == [("cancelled", None), ("done", "peer-result")]
        assert sentinel not in caplog.text
    finally:
        release.set(); peer_release.set(); pool.waitForDone(5000)
        app.processEvents(); runner.deleteLater(); app.processEvents()


def test_old_generic_sender_cannot_clear_sensitive_or_later_generic_lane():
    app = _app()
    runner = TaskRunner()
    first_entered, first_release = Event(), Event()
    second_entered, second_release = Event(), Event()
    third_entered, third_release = Event(), Event()
    outcomes = []
    runner.finished.connect(outcomes.append)

    def task(entered, release, value):
        entered.set()
        release.wait(5)
        return value

    try:
        assert runner.run(task, entered=first_entered, release=first_release, value="first")
        assert first_entered.wait(3)
        stale = runner._current.signals
        first_release.set(); assert runner.wait(3000); _drain(app, runner)
        assert outcomes == ["first"]
        assert runner.run_sensitive(task, request_token=object(), entered=second_entered,
                                    release=second_release, value="second") == "started"
        assert second_entered.wait(3)
        current = runner._current
        sensitive_signals = current.signals
        stale.finished.emit(TaskResult(ok=True, value="stale-generic"))
        app.processEvents()
        assert runner._current is current and runner.busy and outcomes == ["first"]
        second_release.set(); assert runner.wait(3000); _drain(app, runner)
        assert outcomes == ["first", "second"]
        assert runner.run(task, entered=third_entered, release=third_release, value="third")
        assert third_entered.wait(3)
        current = runner._current
        for source in (stale, sensitive_signals):
            source.finished.emit(TaskResult(ok=True, value="stale"))
        app.processEvents()
        assert runner._current is current and runner.busy and outcomes == ["first", "second"]
        third_release.set(); assert runner.wait(3000); _drain(app, runner)
        assert outcomes == ["first", "second", "third"]
    finally:
        first_release.set(); second_release.set(); third_release.set()
        runner.wait(5000); app.processEvents(); runner.deleteLater(); app.processEvents()


def test_unproved_pool_drain_retains_current_and_notifies_exact_token():
    app = _app()
    runner = TaskRunner()
    pool = runner._pool
    token = object()
    blocked = []

    class Undrained:
        def start(self, runnable):
            pool.start(runnable)

        def activeThreadCount(self):
            return 1  # synthetic refusal, not a real process or cleanup claim

    runner._pool = Undrained()
    runner.sensitive_blocked.connect(blocked.append)
    try:
        assert runner.run_sensitive(lambda: "never dispatched", request_token=token) == "started"
        assert pool.waitForDone(3000)
        for _ in range(100):
            app.processEvents()
            if runner._sensitive_terminal is not None:
                break
            QTest.qWait(5)
        assert runner._sensitive_terminal is not None and runner.busy
        current = runner._current
        runner._sensitive_drain_checks = 199
        runner._check_sensitive_drain()
        assert blocked == [token] and runner.busy and runner._current is current
        assert runner.sensitive_quarantined and not runner.run(lambda: "peer")
    finally:
        runner._sensitive_timer.stop()
        pool.waitForDone(3000); app.processEvents()
        runner.deleteLater(); app.processEvents()


def test_generic_ambiguous_start_preserves_generic_contract_and_refuses_sensitive():
    app = _app()
    runner = TaskRunner()
    pool = runner._pool

    class Throw:
        def start(self, runnable):
            raise RuntimeError("synthetic generic scheduling failure")

    runner._pool = Throw()
    try:
        assert not runner.run(lambda: None)
        assert not runner.busy and runner._current is None
        assert not runner.sensitive_admissible
        assert runner.run_sensitive(lambda: None, request_token=object()) == "refused"
        runner._pool = pool
        assert runner.run(lambda: "generic remains allowed")
        assert pool.waitForDone(3000); _drain(app, runner)
    finally:
        pool.waitForDone(5000); app.processEvents()
        runner.deleteLater(); app.processEvents()


def test_nominally_accepted_without_terminal_watchdog_quarantines_not_completes():
    app = _app()
    runner = TaskRunner()
    starts, blocked, outcomes = [], [], []
    owner = object()

    class NoTerminal:
        def start(self, runnable):
            starts.append(runnable)  # no actual enqueue, synthetic missing terminal

        def activeThreadCount(self):
            return 0

    runner._pool = NoTerminal()
    runner.sensitive_blocked.connect(blocked.append)
    runner.finished.connect(outcomes.append)
    try:
        assert runner.run_sensitive(lambda: "never", request_token=owner) == "started"
        runner._sensitive_watchdog_timeout()
        assert blocked == [owner] and not outcomes
        assert runner.busy and runner._current is starts[0] and runner.sensitive_quarantined
        assert not runner.run(lambda: "peer") and len(starts) == 1
    finally:
        runner._sensitive_watchdog.stop()
        runner.deleteLater(); app.processEvents()


def test_sensitive_pre_call_cancel_remains_normal_and_reusable():
    app = _app()
    runner = TaskRunner()
    pool = runner._pool
    deferred, calls, cancelled, failures = [], [], [], []

    class Deferred:
        def start(self, runnable):
            deferred.append(runnable)

        def activeThreadCount(self):
            return pool.activeThreadCount()

    runner._pool = Deferred()
    runner.cancelled.connect(lambda: cancelled.append(True))
    runner.failed.connect(failures.append)
    try:
        assert runner.run_sensitive(lambda: calls.append(True), request_token=object()) == "started"
        assert runner.cancel() and runner.busy and len(deferred) == 1
        pool.start(deferred[0]); assert pool.waitForDone(3000)
        _drain(app, runner)
        assert cancelled == [True] and not failures and not calls
        assert runner.sensitive_admissible
        runner._pool = pool
        assert runner.run_sensitive(lambda: "next", request_token=object()) == "started"
        assert pool.waitForDone(3000); _drain(app, runner)
        assert runner.sensitive_admissible and not failures
    finally:
        pool.waitForDone(5000); app.processEvents()
        runner.deleteLater(); app.processEvents()
