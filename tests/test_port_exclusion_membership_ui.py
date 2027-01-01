"""Synthetic Qt integration; no actual port/provider/network calls."""
from __future__ import annotations

from threading import Event, get_ident
from unittest.mock import Mock

import pytest

from app import i18n_en, i18n_zh
from core import excluded_port_member_runner as svc, i18n, platform_win as pw


_PORT, _OTHER = "45679", "45681"


@pytest.fixture
def live(tmp_path, monkeypatch):
    import socket
    import subprocess
    from PySide6.QtWidgets import QApplication, QMessageBox
    from app.ui import main_window as mw, state as st
    from core.settings import Settings

    app = QApplication.instance() or QApplication(["port-exclusion", "-platform", "offscreen"])
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    old = i18n.get_language()
    monkeypatch.setattr(pw, "app_data_dir", lambda: str(tmp_path))
    monkeypatch.setattr(pw, "computer_name", lambda: "EXAMPLE-PC")
    monkeypatch.setattr(pw, "is_elevated", lambda: False)
    monkeypatch.setattr(mw.HostsPage, "reload", lambda self: None)
    monkeypatch.setattr(mw.MainWindow, "_maybe_check_updates", lambda self: None)
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Yes)
    audit = Mock()
    monkeypatch.setattr(mw, "write_audit", audit)
    forbidden = Mock(side_effect=AssertionError("unexpected native/network/provider"))
    for obj, attr in ((pw, "run_ps"), (pw, "run_ps_json"), (pw, "run_cmd"), (pw, "collect_adapters"),
                      (socket, "socket"), (socket, "getaddrinfo"), (subprocess, "run"), (subprocess, "Popen")):
        monkeypatch.setattr(obj, attr, forbidden)
    boundary = svc._Boundary(forbidden, forbidden)
    monkeypatch.setattr(svc, "_BOUNDARY", boundary)
    monkeypatch.setattr(mw, "read_port_exclusion", forbidden)
    prefs = Settings(str(tmp_path / "prefs.json"), {
        "auto_scan_on_start": False, "allow_network_probe": False, "check_updates": False,
    })
    state = st.AppState(settings=prefs)
    window = mw.MainWindow(state, settings=prefs, elevated=False)
    window.show(); window.switch_page(window.PAGE_SCENARIO); window.resize(1080, 700)
    app.processEvents()
    panel = window.scenario_page.port_exclusion
    release = Event()
    try:
        yield app, window, panel, boundary, forbidden, audit, state, prefs, release
    finally:
        release.set()
        window._runner.wait(5000)
        app.processEvents()
        if window._runner.busy and not window._runner.sensitive_quarantined:
            _drain_ui(app, window._runner)
        window.close()
        window.deleteLater()
        i18n.set_language(old)
        app.processEvents()


def _drain_ui(app, runner):
    from PySide6.QtTest import QTest
    for _ in range(200):
        app.processEvents()
        if not runner.busy:
            return
        QTest.qWait(5)
    pytest.fail("owned task did not reach its exact terminal and drain")


def _worker(live, monkeypatch, state="listed"):
    from app.ui import main_window as mw
    app, window, panel, boundary, forbidden, audit, model, prefs, release = live
    entered, calls = Event(), []
    main_ident = get_ident()

    def fake(*, owner, port, cancel):
        calls.append((owner, port, cancel, get_ident()))
        entered.set()
        if not release.wait(5):
            return svc.ExclusionReadResult(owner, svc.ExclusionSnapshot("timeout"))
        return svc.ExclusionReadResult(owner, svc.ExclusionSnapshot(state))

    monkeypatch.setattr(mw, "read_port_exclusion", fake)

    def start(entry=_PORT):
        panel.entry_input.setPlainText(entry)
        entered.clear(); release.clear()
        panel.btn_read.click()
        assert entered.wait(3)
        assert window._runner.busy and window._pending_kind == "port_exclusion"
        lane = window._port_exclusion_lane
        assert lane is not None and lane[2] is panel and lane[3] is panel._owner
        assert calls[-1][0] is lane[3] and calls[-1][1] == entry and calls[-1][2] is lane[6]
        assert calls[-1][3] != main_ident
        return lane

    def finish():
        release.set()
        assert window._runner.wait(3000)
        _drain_ui(app, window._runner)
        assert not window._runner.busy and not window._pending_kind
        assert window._port_exclusion_lane is None and panel._owner is None

    return start, finish, calls


def test_composited_scope_and_exact_input_without_native(live):
    from PySide6.QtCore import QMimeData, QTimer
    from PySide6.QtWidgets import QPlainTextEdit
    from app.ui.diagnostic_index_model import INDEX_IDS
    app, window, panel, boundary, forbidden, audit, model, prefs, release = live
    page = window.scenario_page
    guide = page.port_bind_guide
    assert len(INDEX_IDS) == 27 and page._diagnostic_index_targets()["bind_guide"] == (guide.hint, guide.btn_guide)
    assert guide.body.indexOf(panel) >= 0
    assert isinstance(panel.entry_input, QPlainTextEdit)
    assert not panel.entry_input.isUndoRedoEnabled() and not panel.entry_input.acceptDrops()
    assert not panel.entry_input.toPlainText() and not panel.btn_read.isEnabled()
    for bad in ("", "0", "65536", "01", " 42", "42 ", "42\n", "４２", "+42", "42;netsh"):
        panel.entry_input.setPlainText(bad)
        assert not panel.btn_read.isEnabled()
        mime = QMimeData(); mime.setText(bad)
        panel.entry_input.insertFromMimeData(mime)
        assert not panel.entry_input.toPlainText() and not panel.btn_read.isEnabled()
    for good in ("1", "65535", _PORT):
        mime = QMimeData(); mime.setText(good)
        panel.entry_input.insertFromMimeData(mime)
        assert panel.entry_input.toPlainText() == good and panel.btn_read.isEnabled()
    before = panel._generation
    mime = QMimeData(); mime.setText(_PORT); panel.entry_input.insertFromMimeData(mime)
    assert panel._generation > before
    # Existing manual modal never gained a port input or a native action.
    seen, failures = [], []
    def check():
        dialog = guide._dialog
        try:
            assert dialog is app.activeModalWidget()
            assert not dialog.findChildren(QPlainTextEdit)
            window._on_port_exclusion_requested(_PORT, panel._generation)
            assert not window._runner.busy
            seen.append(True)
        except BaseException as exc:
            failures.append(exc)
        finally:
            if dialog is not None:
                dialog.reject()
    QTimer.singleShot(0, check)
    guide.btn_guide.click()
    assert seen == [True] and not failures
    for lang in ("en", "zh"):
        i18n.set_language(lang); page.retranslate(); app.processEvents()
        assert panel.hint.text() == i18n.t("port_exclusion_member.hint")
        assert panel.caveat.text() == i18n.t("port_exclusion_member.caveat")
    forbidden.assert_not_called()


def test_actual_worker_owner_read_stop_and_busy_peer(live, monkeypatch):
    app, window, panel, boundary, forbidden, audit, model, prefs, release = live
    start, finish, calls = _worker(live, monkeypatch)
    before = prefs.as_dict()
    audits = audit.call_count
    lane = start()
    window._on_port_exclusion_requested(_PORT, panel._generation)
    window._on_port_exclusion_stop_requested(object())
    assert len(calls) == 1 and not lane[6].is_set() and window._port_exclusion_lane is lane
    finish()
    assert panel._snapshot == svc.ExclusionSnapshot("listed")
    assert panel.status.text() == i18n.t("port_exclusion_member.listed")
    lane = start(_OTHER)
    panel.btn_stop.click()
    assert lane[6].is_set() and window._runner.busy and panel._state == "stopping"
    finish()
    assert panel._snapshot is None and panel.status.text() == i18n.t("port_exclusion_member.cancelled")
    assert prefs.as_dict() == before and audit.call_count == audits and model.report is None
    forbidden.assert_not_called()


def test_provisional_reentrancy_aba_paste_and_late_discard(live, monkeypatch):
    from PySide6.QtCore import QMimeData
    app, window, panel, boundary, forbidden, audit, model, prefs, release = live
    start, finish, calls = _worker(live, monkeypatch)
    panel.entry_input.setPlainText(_PORT)
    original = panel.status.setText
    for action in ("aba", "stop", "paste", "drop"):
        events = []
        def during_begin(text):
            original(text)
            if events or text != i18n.t("port_exclusion_member.reading"):
                return
            events.append(True)
            if action == "aba":
                panel.entry_input.setPlainText(_OTHER); panel.entry_input.setPlainText(_PORT)
            elif action == "stop":
                panel.btn_stop.click()
            elif action == "paste":
                mime = QMimeData(); mime.setText(_PORT); panel.entry_input.insertFromMimeData(mime)
            else:
                window.switch_page(window.PAGE_OVERVIEW)
        with monkeypatch.context() as local:
            local.setattr(panel.status, "setText", during_begin)
            panel.btn_read.click()
        assert events == [True] and not calls and not window._runner.busy
        assert window._port_exclusion_lane is None and panel._owner is None and panel._snapshot is None
        window.switch_page(window.PAGE_SCENARIO); app.processEvents()
        panel.entry_input.setPlainText(_PORT)
    lane = start()
    panel.entry_input.setPlainText(_OTHER); panel.entry_input.setPlainText(_PORT)
    assert lane[6].is_set()
    finish()
    assert panel._snapshot is None
    forbidden.assert_not_called()


def test_drop_navigation_and_session_latch(live, monkeypatch):
    app, window, panel, boundary, forbidden, audit, model, prefs, release = live
    start, finish, calls = _worker(live, monkeypatch)
    lane = start()
    window.switch_page(window.PAGE_OVERVIEW); app.processEvents()
    assert lane[6].is_set() and not panel.entry_input.toPlainText() and panel._snapshot is None
    window.switch_page(window.PAGE_SCENARIO); app.processEvents()
    assert not panel.btn_read.isEnabled()
    boundary._sealed = True  # synthetic native terminal latch, not a reset
    finish()
    assert panel._snapshot is None and panel.latch.isVisible()
    panel.clear(); panel.entry_input.setPlainText(_PORT)
    panel._request()
    window._on_port_exclusion_requested(_PORT, panel._generation)
    assert len(calls) == 1 and not window._runner.busy and not panel.btn_read.isEnabled()
    window.switch_page(window.PAGE_OVERVIEW); window.switch_page(window.PAGE_SCENARIO)
    app.processEvents()
    assert panel.latch.isVisible() and not panel.entry_input.toPlainText()
    forbidden.assert_not_called()


def test_confirmed_close_sets_exact_event_decline_does_not(live, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    app, window, panel, boundary, forbidden, audit, model, prefs, release = live
    start, finish, calls = _worker(live, monkeypatch)
    lane = start()
    with monkeypatch.context() as local:
        local.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.No)
        assert not window.close()
    assert window.isVisible() and not lane[6].is_set() and not window._closing
    assert not window.close()
    assert lane[6].is_set() and window._closing
    finish()
    assert not window.isVisible() and panel._snapshot is None
    forbidden.assert_not_called()


def test_forged_receipts_and_private_worker_failure(live, monkeypatch, caplog):
    from app.ui import main_window as mw
    app, window, panel, boundary, forbidden, audit, model, prefs, release = live
    sentinel = "PRIVATE_SYNTHETIC_RAW_ERROR_45679"
    def run(fake, expected):
        monkeypatch.setattr(mw, "read_port_exclusion", fake)
        panel.entry_input.setPlainText(_PORT)
        panel.btn_read.click()
        assert window._runner.wait(3000)
        _drain_ui(app, window._runner)
        assert panel._snapshot == svc.ExclusionSnapshot(expected)
        assert window._port_exclusion_lane is None
    run(lambda **kwargs: svc.ExclusionReadResult(object(), svc.ExclusionSnapshot("listed")), "malformed")
    run(lambda **kwargs: svc.ExclusionReadResult(kwargs["owner"], svc.ExclusionSnapshot(sentinel)), "malformed")
    def bad(**kwargs):
        raise RuntimeError(sentinel)
    monkeypatch.setattr(svc, "read_owned", bad)
    run(svc.read_for_ui, "unavailable")
    assert svc.session_blocked() and not panel.btn_read.isEnabled()
    assert sentinel not in caplog.text and sentinel not in panel.status.text()
    forbidden.assert_not_called()


def _natural_height(label):
    from PySide6.QtWidgets import QLabel
    ref = QLabel(label.parentWidget())
    try:
        ref.setObjectName(label.objectName())
        ref.setStyleSheet(label.styleSheet())
        ref.setFont(label.font())
        ref.setTextFormat(label.textFormat())
        ref.setWordWrap(label.wordWrap())
        ref.setAlignment(label.alignment())
        ref.setMargin(label.margin())
        ref.setIndent(label.indent())
        ref.setFrameStyle(label.frameStyle())
        ref.setContentsMargins(label.contentsMargins())
        ref.setTextInteractionFlags(label.textInteractionFlags())
        ref.setSizePolicy(label.sizePolicy())
        ref.setText(label.text()); ref.ensurePolished()
        assert ref.minimumHeight() == ref.minimumWidth() == 0
        assert ref.font() == label.font()
        assert ref.fontMetrics().lineSpacing() == label.fontMetrics().lineSpacing()
        assert ref.contentsMargins() == label.contentsMargins()
        assert ref.frameWidth() == label.frameWidth()
        assert ref.margin() == label.margin() and ref.indent() == label.indent()
        assert ref.alignment() == label.alignment() and ref.wordWrap() == label.wordWrap()
        assert ref.textFormat() == label.textFormat() and ref.text() == label.text()
        return ref.heightForWidth(label.width())
    finally:
        ref.deleteLater()



def test_geometry_bilingual_narrow_and_large_font(live):
    from PySide6.QtCore import QPoint, QSize, Qt
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLabel, QPushButton
    app, window, panel, boundary, forbidden, audit, model, prefs, release = live
    scroll = window.scenario_page._scenario_scroll
    controls = (panel.hint, panel.entry_input, panel.btn_read, panel.btn_stop,
                panel.btn_clear, panel.status, panel.caveat, panel.privacy, panel.latch)

    def reach(control):
        last = None
        for _ in range(20):
            app.processEvents(); QTest.qWait(5)
            w, h = control.width(), control.height()
            assert 0 < w <= scroll.viewport().width() and 0 < h <= scroll.viewport().height()
            center = control.mapTo(scroll.widget(), QPoint(w//2, h//2))
            scroll.ensureVisible(center.x(), center.y(), (w+1)//2, (h+1)//2)
            app.processEvents(); QTest.qWait(5)
            a = control.mapTo(scroll.viewport(), QPoint(0, 0))
            b = control.mapTo(scroll.viewport(), QPoint(w-1, h-1))
            valid = (control.isVisible() and scroll.viewport().rect().contains(a)
                     and scroll.viewport().rect().contains(b))
            if isinstance(control, QLabel):
                natural = _natural_height(control)
                valid = valid and h >= natural == control.heightForWidth(w) == control.minimumHeight() > 0
                assert control.wordWrap() and control.textFormat() == Qt.TextFormat.PlainText
                assert control.textInteractionFlags() == Qt.TextInteractionFlag.NoTextInteraction
            if isinstance(control, QPushButton):
                valid = valid and w >= control.sizeHint().width() and h >= control.sizeHint().height()
            signature = (w, h, a.x(), a.y(), b.x(), b.y(), control.minimumHeight())
            if valid and signature == last:
                return
            last = signature if valid else None
        pytest.fail("port exclusion control not fully reachable with stable geometry")

    for language in ("en", "zh"):
        i18n.set_language(language)
        window.scenario_page.retranslate()
        for large in (False, True):
            styles = tuple(c.styleSheet() for c in controls)
            heights = tuple(QFontMetrics(c.font()).height() for c in controls)
            try:
                if large:
                    for c, style, height in zip(controls, styles, heights):
                        c.setStyleSheet(style + f"\nfont-size:{max(16, (height*5+3)//4)}px;")
                    app.processEvents()
                    assert all(QFontMetrics(c.font()).height() > h for c, h in zip(controls, heights))
                panel.entry_input.setPlainText(_PORT)
                owner = object()
                assert panel.begin(owner, _PORT, panel._generation)
                panel.finish(owner, svc.ExclusionSnapshot("listed"))
                for width, height in ((1440, 900), (1080, 700)):
                    window.resize(width, height); app.processEvents()
                    assert window.size() == QSize(width, height)
                    assert scroll.horizontalScrollBar().maximum() == 0
                    for control in controls[:-1]:
                        reach(control)
                    assert scroll.horizontalScrollBar().maximum() == 0
            finally:
                for c, style in zip(controls, styles):
                    c.setStyleSheet(style)
                app.processEvents()
                assert all(QFontMetrics(c.font()).height() == h for c, h in zip(controls, heights))
    boundary._sealed = True
    panel._render()
    reach(panel.latch)
    forbidden.assert_not_called()


def test_actual_smb_and_exclusion_shared_runner_both_directions(live, monkeypatch):
    from app.ui import main_window as mw
    from core.smb_client_policy import SmbClientPolicy, SmbReadResult
    app, window, panel, boundary, forbidden, audit, model, prefs, release = live
    page = window.scenario_page
    start, finish, exclusion_calls = _worker(live, monkeypatch)
    smb_entered, smb_calls = Event(), []
    expected = SmbClientPolicy(True, False)

    def smb(*, owner):
        smb_calls.append(owner)
        smb_entered.set()
        if not release.wait(5):
            return SmbReadResult(owner, SmbClientPolicy())
        return SmbReadResult(owner, expected)

    monkeypatch.setattr(mw, "read_owned_policy", smb)

    def drain_smb():
        release.set()
        assert window._runner.wait(3000)
        _drain_ui(app, window._runner)
        assert not window._pending_kind and window._smb_owner is page._smb_owner is None
        assert page._smb_policy == expected

    panel.entry_input.setPlainText(_PORT)
    release.clear(); smb_entered.clear()
    page.btn_smb_policy.click()
    assert smb_entered.wait(3) and window._pending_kind == "smb_policy"
    panel.btn_read.click()
    assert not exclusion_calls and window._port_exclusion_lane is None
    assert window._smb_owner is smb_calls[-1] is page._smb_owner
    drain_smb()

    lane = start(_OTHER)
    page.btn_smb_policy.click()
    assert len(smb_calls) == 1 and window._port_exclusion_lane is lane
    assert window._pending_kind == "port_exclusion" and not lane[6].is_set()
    finish()
    assert panel._snapshot == svc.ExclusionSnapshot("listed")
    assert page._smb_policy == expected
    forbidden.assert_not_called()


def test_actual_smb_and_exclusion_provisional_render_reentry(live, monkeypatch):
    from app.ui import main_window as mw
    from core.smb_client_policy import SmbClientPolicy, SmbReadResult
    app, window, panel, boundary, forbidden, audit, model, prefs, release = live
    page = window.scenario_page
    start, finish, exclusion_calls = _worker(live, monkeypatch)
    smb_entered, smb_calls = Event(), []
    expected = SmbClientPolicy(False, True)

    def smb(*, owner):
        smb_calls.append(owner)
        smb_entered.set()
        if not release.wait(5):
            return SmbReadResult(owner, SmbClientPolicy())
        return SmbReadResult(owner, expected)

    monkeypatch.setattr(mw, "read_owned_policy", smb)

    def drain():
        release.set()
        assert window._runner.wait(3000)
        _drain_ui(app, window._runner)
        assert window._pending_kind == ""
        assert window._smb_owner is page._smb_owner is panel._owner is window._port_exclusion_lane is None
        assert page._smb_policy == expected and panel._snapshot is None

    panel.entry_input.setPlainText(_PORT)
    original = page.smb_policy_status.setText
    events = []
    def smb_render(text):
        original(text)
        if events or text != i18n.t("smb_policy.reading"):
            return
        events.append(True)
        assert window._peer_admission_depth > 0 and not window._pending_kind
        panel.btn_read.click()
        assert not window._runner.busy and window._port_exclusion_lane is None

    release.clear(); smb_entered.clear()
    with monkeypatch.context() as local:
        local.setattr(page.smb_policy_status, "setText", smb_render)
        page.btn_smb_policy.click()
    assert events == [True] and smb_entered.wait(3)
    assert window._pending_kind == "smb_policy" and window._peer_admission_depth == 0
    assert not exclusion_calls
    drain()

    original_port = panel.status.setText
    events.clear(); release.clear(); smb_entered.clear()
    def port_render(text):
        original_port(text)
        if events or text != i18n.t("port_exclusion_member.reading"):
            return
        events.append(True)
        assert panel._owner is not None and not window._pending_kind
        page.btn_smb_policy.click()

    with monkeypatch.context() as local:
        local.setattr(panel.status, "setText", port_render)
        panel.btn_read.click()
    assert events == [True] and smb_entered.wait(3) and len(smb_calls) == 2
    assert window._pending_kind == "smb_policy" and window._port_exclusion_lane is None
    assert not exclusion_calls and panel._owner is None
    drain()

    def broken():
        assert window._peer_admission_depth == 1
        panel.btn_read.click()
        raise RuntimeError("synthetic peer begin")
    with pytest.raises(RuntimeError):
        window._peer_begin(broken)
    assert window._peer_admission_depth == 0 and not window._runner.busy
    assert window._port_exclusion_lane is panel._owner is None and not exclusion_calls
    forbidden.assert_not_called()


def test_actual_sensitive_worker_failure_outside_wrapper_seals_and_is_private(live, monkeypatch, caplog):
    from app.ui import main_window as mw
    app, window, panel, boundary, forbidden, audit, model, prefs, release = live
    sentinel = "PRIVATE_SENSITIVE_OUTSIDE_WRAPPER_45679"
    def bad(**kwargs):
        raise RuntimeError(sentinel)
    monkeypatch.setattr(mw, "read_port_exclusion", bad)
    panel.entry_input.setPlainText(_PORT)
    panel.btn_read.click()
    assert window._runner.wait(3000)
    _drain_ui(app, window._runner)
    assert window._port_exclusion_lane is panel._owner is None
    assert boundary._sealed and panel._snapshot == svc.ExclusionSnapshot("unavailable")
    assert sentinel not in caplog.text and sentinel not in panel.status.text()
    forbidden.assert_not_called()


def test_sensitive_scheduler_uncertain_after_enqueue_quarantine_and_close(live, monkeypatch, caplog):
    from PySide6.QtWidgets import QMessageBox
    from app.ui import main_window as mw
    app, window, panel, boundary, forbidden, audit, model, prefs, release = live
    runner = window._runner
    pool = runner._pool
    entered = Event()
    sentinel = "PRIVATE_SENSITIVE_SCHEDULER_45679"
    calls = []
    def fake(*, owner, port, cancel):
        calls.append((owner, port, cancel))
        entered.set()
        release.wait(5)
        return svc.ExclusionReadResult(owner, svc.ExclusionSnapshot("listed"))

    class EnqueueThenThrow:
        def start(self, runnable):
            pool.start(runnable)
            assert entered.wait(3)
            raise RuntimeError(sentinel)

        def activeThreadCount(self):
            return pool.activeThreadCount()

        def waitForDone(self, msec):
            return pool.waitForDone(msec)

    monkeypatch.setattr(runner, "_pool", EnqueueThenThrow())
    monkeypatch.setattr(mw, "read_port_exclusion", fake)
    panel.entry_input.setPlainText(_PORT)
    panel.btn_read.click()
    lane = window._port_exclusion_lane
    assert lane is not None and calls == [(lane[3], _PORT, lane[6])]
    assert lane[6].is_set() and runner.busy and runner.sensitive_quarantined
    assert window._pending_kind == "port_exclusion" and boundary._sealed
    assert panel.status.text() == i18n.t("port_exclusion_member.quarantined")
    window.scenario_page.btn_smb_policy.click()
    assert window._pending_kind == "port_exclusion"
    with monkeypatch.context() as local:
        local.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.No)
        assert not window.close()
    assert not window.close()  # Yes: exact Event remains set, no fake exit
    assert window.isVisible() and not window._closing and runner.busy
    assert sentinel not in caplog.text
    release.set(); assert runner.wait(3000); _drain_ui(app, runner)
    assert window._port_exclusion_lane is panel._owner is None and not window._pending_kind
    assert panel._snapshot is None and not panel.btn_read.isEnabled()
    assert boundary._sealed and not runner.sensitive_admissible
    forbidden.assert_not_called()


def test_exact_peer_pre_pending_begin_inventory():
    import ast
    from pathlib import Path
    from app.ui import main_window as mw
    tree = ast.parse(Path(mw.__file__).read_text(encoding="utf-8"))
    cls, = [node for node in tree.body if isinstance(node, ast.ClassDef)
            and node.name == "MainWindow"]
    expected = {
        "_on_resume_requested",
        "_on_listener_requested",
        "_on_udp_requested",
        "_on_route_pref_requested",
        "_on_dns_reg_requested",
        "_on_dns_cache_requested",
        "_on_ipv4_neighbor_requested",
        "_on_dhcp_client_service_requested",
        "_on_remote_tcp_requested",
        "_on_wlan_radio_requested",
        "_on_wlan_phy_requested",
        "_on_wlan_autoconfig_requested",
        "_on_rsc_status_requested",
        "_on_prefix_precedence_requested",
        "_on_ncsi_probe_requested",
        "_on_smb_policy_requested",
        "_on_discovery_services_requested",
        "_on_protocol_bindings_requested",
        "_on_ipv6_global_policy_requested",
        "_on_firewall_policy_requested",
        "_on_wired_rates_requested",
        "_on_power_config_requested",
        "_on_default_neighbor_requested",
        "_on_dns_client_service_requested",
        "_on_mtu_store_requested",
        "_on_conflict_history_requested",
        "_on_wpad_config_requested",
        "_on_connection_cost_requested",
        "_on_doh_correlation_requested",
    }
    actual = set()
    for fn in cls.body:
        if not isinstance(fn, ast.FunctionDef):
            continue
        calls = [node for node in ast.walk(fn) if isinstance(node, ast.Call)]
        if not any(isinstance(call.func, ast.Attribute) and call.func.attr == "run"
                   and (isinstance(call.func.value, ast.Name) and call.func.value.id == "runner"
                        or isinstance(call.func.value, ast.Attribute) and call.func.value.attr == "_runner")
                   for call in calls):
            continue
        pending = [node.lineno for node in ast.walk(fn) if isinstance(node, ast.Assign)
                   and any(isinstance(target, ast.Attribute) and target.attr == "_pending_kind"
                           for target in node.targets)]
        if fn.name == "_submit_write":
            # Existing shared write helper is called only after its caller
            # publishes pending. Check that exact caller set below.
            continue
        if not pending:
            continue
        early = [call for call in calls if call.lineno < min(pending)]
        reserved = [call for call in early if isinstance(call.func, ast.Attribute)
                    and call.func.attr == "_peer_begin"]
        direct = [call for call in early if isinstance(call.func, ast.Attribute)
                  and (call.func.attr == "begin" or call.func.attr.startswith("begin_"))]
        assert not direct, fn.name
        if reserved:
            assert len(reserved) == 1 and isinstance(reserved[0].args[0], ast.Attribute)
            assert (reserved[0].args[0].attr == "begin"
                    or reserved[0].args[0].attr.startswith("begin_"))
            actual.add(fn.name)
    assert actual == expected
    callers = set()
    for fn in cls.body:
        if not isinstance(fn, ast.FunctionDef):
            continue
        calls = [node for node in ast.walk(fn) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Attribute) and node.func.attr == "_submit_write"]
        if calls:
            pending = [node.lineno for node in ast.walk(fn) if isinstance(node, ast.Assign)
                       and any(isinstance(target, ast.Attribute) and target.attr == "_pending_kind"
                               for target in node.targets)]
            assert pending and min(pending) < min(call.lineno for call in calls)
            callers.add(fn.name)
    assert callers == {"_do_rollback", "_manual_backup", "_save_hosts_text"}


@pytest.mark.parametrize("close", [False, True])
def test_stopped_then_unexpected_sensitive_failure_still_seals(live, monkeypatch, caplog, close):
    from app.ui import main_window as mw
    app, window, panel, boundary, forbidden, audit, model, prefs, release = live
    entered = Event()
    sentinel = "PRIVATE_STOPPED_SENSITIVE_45679"
    calls, failures, cancelled = [], [], []
    runner = window._runner
    runner.failed.connect(failures.append)
    runner.cancelled.connect(lambda: cancelled.append(True))

    def bad(*, owner, port, cancel):
        calls.append((owner, port, cancel))
        entered.set()
        release.wait(5)
        raise RuntimeError(sentinel)

    monkeypatch.setattr(mw, "read_port_exclusion", bad)
    panel.entry_input.setPlainText(_PORT)
    panel.btn_read.click()
    assert entered.wait(3)
    lane = window._port_exclusion_lane
    assert lane is not None and calls == [(lane[3], _PORT, lane[6])]
    if close:
        assert not window.close() and window._closing
    else:
        panel.btn_stop.click()
    assert lane[6].is_set() and runner.busy
    release.set(); assert runner.wait(3000)
    _drain_ui(app, runner)
    assert failures == ["sensitive_unavailable"] and not cancelled
    assert boundary._sealed and not runner.sensitive_admissible
    assert window._port_exclusion_lane is panel._owner is None and not window._pending_kind
    assert panel._snapshot is None and sentinel not in caplog.text
    if close:
        assert not window.isVisible()
    else:
        assert panel.latch.isVisible()
        panel.clear(); panel.entry_input.setPlainText(_PORT)
        panel._request()
        window._on_port_exclusion_requested(_PORT, panel._generation)
        assert len(calls) == 1 and not runner.busy and not panel.btn_read.isEnabled()
    assert runner.run_sensitive(lambda: None, request_token=object()) == "refused"
    forbidden.assert_not_called()
