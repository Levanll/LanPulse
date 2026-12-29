"""View-only diagnostic status filtering: actual Qt and source-row ownership."""
from unittest.mock import Mock
import socket

import pytest
from PySide6.QtCore import QObject, QPoint, Qt, Signal
from PySide6.QtGui import QAccessible
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget

from app import i18n_en, i18n_zh
from app.ui.pages import diagnose as dp
from app.ui.theme import QSS
from core import i18n, platform_win as pw
from core.models import CheckResult, DiagnosticReport, Severity
from core.settings import Settings


class _State(QObject):
    report_changed = Signal(object)

    def __init__(self):
        super().__init__()
        self.report = None
        self.report_historical = False


def _result(row, severity, error="", check_id="synthetic"):
    return CheckResult(check_id=check_id, title=f"Synthetic {row}", category="Network",
                       severity=severity, summary=f"Synthetic result {row}", advice=["Review"],
                       evidence={"synthetic_marker": row}, error=error)


def _results():
    return [_result(0, Severity.OK), _result(1, Severity.INFO),
            _result(2, Severity.WARN, check_id="proxy"), _result(3, Severity.CRITICAL),
            _result(4, Severity.SKIP), _result(5, Severity.WARN, "Synthetic failure"),
            _result(6, Severity.INFO, "Synthetic failure"),
            _result(7, Severity.CRITICAL, "Synthetic failure"),
            _result(8, Severity.WARN, check_id="proxy")]


_EXPECTED = {"all": list(range(9)), "attention": [2, 3, 8], "incomplete": [4, 5, 6, 7],
             "ok": [0], "info": [1],
             "warn": [2, 8], "critical": [3], "skip": [4], "failed": [5, 6, 7]}
_CHIPS = {"ok": 1, "info": 1, "warn": 2, "critical": 1, "skip": 1, "failed": 3}


def test_closed_filter_keeps_canonical_failed_priority_and_source_order():
    results = _results()
    before = [r.to_dict() for r in results]
    assert set(dp._FILTER_KEYS) == set(_EXPECTED)
    for key, expected in _EXPECTED.items():
        assert dp._filter_key(key) == key
        assert [i for i, r in enumerate(results) if dp._matches_filter(r, key)] == expected
    for malformed in (None, 0, True, [], {}, "WARN", "Failed", "warning", " all", "all\n"):
        assert dp._filter_key(malformed) == "all"
        assert all(dp._matches_filter(r, malformed) for r in results)
    assert [r.to_dict() for r in results] == before


@pytest.fixture
def surface(monkeypatch):
    app = QApplication.instance() or QApplication(["diagnostic-display-filter", "-platform", "offscreen"])
    old = i18n.get_language()
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    launch, warning = Mock(), Mock()
    forbidden = Mock(side_effect=AssertionError("unexpected external or persisted effect"))
    monkeypatch.setattr(dp.os, "startfile", launch, raising=False)
    monkeypatch.setattr(dp.QMessageBox, "warning", warning)
    for obj, attr in ((pw, "run_cmd"), (pw, "run_ps"), (socket, "socket"),
                      (socket, "getaddrinfo"), (Settings, "set"), (Settings, "save"),
                      (QApplication, "clipboard")):
        monkeypatch.setattr(obj, attr, forbidden)
    state = _State()
    host = QWidget()
    host.setStyleSheet(QSS)
    layout = QVBoxLayout(host)
    before = QPushButton("Synthetic preceding control")
    layout.addWidget(before)
    page = dp.DiagnosePage(state)
    layout.addWidget(page, 1)
    host.resize(1440, 900)
    host.show()
    app.processEvents()
    try:
        yield app, state, host, before, page, launch, warning
        forbidden.assert_not_called()
    finally:
        host.close()
        host.deleteLater()
        i18n.set_language(old)
        app.processEvents()


def _publish(state, report):
    state.report = report
    state.report_historical = False
    state.report_changed.emit(report)


def _visible(page):
    return [i for i in range(page.table.rowCount()) if not page.table.isRowHidden(i)]


def _set_filter(page, key):
    index = page.filter_combo.findData(key)
    assert index >= 0
    page.filter_combo.setCurrentIndex(index)


def _check_rows(page, report, key, expected):
    assert page._filter == key and page.filter_combo.currentData() == key
    assert page._report is report and page._results is report.results
    assert page.table.rowCount() == len(report.results)
    assert _visible(page) == expected
    for row, item in enumerate(report.results):
        source = page.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        assert type(source) is int and source == row
        assert page._rendered_results[row] is item
    count = i18n.t("diagnose.filter.count", shown=len(expected), total=len(report.results))
    if not report.results:
        count += "\n" + i18n.t("diagnose.filter.empty_report")
    elif not expected:
        count += "\n" + i18n.t("diagnose.filter.no_match")
    if report.results and key == "incomplete":
        count += "\n" + i18n.t("diagnose.filter.incomplete_note")
    assert page.filter_count.text() == count and page.filter_count.accessibleName() == count
    accessible = QAccessible.queryAccessibleInterface(page.filter_count)
    assert accessible.text(QAccessible.Text.Name) == count


def _check_chips(page):
    chips = {page.summary_chips.itemAt(i).widget()._sev:
             page.summary_chips.itemAt(i + 1).widget().text()
             for i in range(0, page.summary_chips.count(), 2)}
    assert chips == {k: f"×{v}" for k, v in _CHIPS.items()}


def _check_geometry(host, page):
    for widget in (page.filter_label, page.filter_combo, page.filter_count, page.table, page.detail_view):
        assert widget.isVisible() and widget.width() > 0 and widget.height() > 0
        assert host.rect().contains(widget.mapTo(host, QPoint(0, 0)))
        assert host.rect().contains(widget.mapTo(host, QPoint(widget.width()-1, widget.height()-1)))
    assert page.filter_label.textFormat() == Qt.TextFormat.PlainText
    assert page.filter_label.width() >= page.filter_label.sizeHint().width()
    assert page.filter_combo.width() >= page.filter_combo.sizeHint().width()
    assert page.filter_count.textFormat() == Qt.TextFormat.PlainText and page.filter_count.wordWrap()
    height = page.filter_count.heightForWidth(page.filter_count.width())
    assert height > 0 and page.filter_count.height() >= height


def _no_selection(page):
    assert not page.table.selectionModel().selectedRows()
    assert not page.table.selectionModel().currentIndex().isValid()
    assert page._detail_result is None and page.detail_badge.isHidden()
    assert page.detail_title.text() == i18n.t("diagnose.pick_one")
    assert not page.detail_view.toPlainText()
    assert page.btn_proxy_settings.isHidden()


def _click_filter(app, page, key):
    combo = page.filter_combo
    index = combo.model().index(combo.findData(key), 0)
    assert index.isValid()
    QTest.mouseClick(combo, Qt.MouseButton.LeftButton)
    app.processEvents()
    view = combo.view()
    assert view.isVisible()
    view.scrollTo(index)
    app.processEvents()
    # Qt starts a double-click-interval blockMouseReleaseTimer when the
    # popup is opened by a mouse event. Respect that bounded release guard
    # before the next actual click instead of sending two immediate clicks.
    interval = QApplication.doubleClickInterval()
    assert 0 < interval <= 2000
    QTest.qWait(interval + 50)
    assert view.isVisible()
    rect = view.visualRect(index)
    assert rect.isValid() and view.viewport().rect().contains(rect.center())
    assert view.indexAt(rect.center()) == index
    QTest.mouseMove(view.viewport(), rect.center())
    app.processEvents()
    assert view.isVisible() and view.indexAt(rect.center()) == index
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())
    app.processEvents()
    assert combo.currentData() == key and not view.isVisible()


def _click_row(page, row):
    item = page.table.item(row, 0)
    assert not page.table.isRowHidden(row)
    page.table.scrollToItem(item)
    rect = page.table.visualItemRect(item)
    assert rect.isValid() and page.table.viewport().rect().contains(rect.center())
    QTest.mouseClick(page.table.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())
    assert [idx.row() for idx in page.table.selectionModel().selectedRows()] == [row]


def test_actual_bilingual_filter_keyboard_pointer_geometry_and_full_report(surface):
    app, state, host, before, page, launch, warning = surface
    assert not page.filter_combo.isEnabled()
    assert page.filter_count.text() == i18n.t("diagnose.filter.no_report")
    stale = DiagnosticReport(results=[_result(0, Severity.WARN, check_id="proxy")])
    state.report_changed.emit(stale)  # No actual current report exists.
    assert page._report is None and page._results == []
    assert page.table.rowCount() == 0 and not page.filter_combo.isEnabled()
    _no_selection(page)
    launch.assert_not_called()
    for lang in ("zh", "en"):
        i18n.set_language(lang)
        host.setStyleSheet(QSS)
        host.resize(1440, 900)
        results = _results()
        report = DiagnosticReport(host="synthetic-host", results=results)
        snapshot = report.to_dict()
        score = report.score
        _publish(state, report)
        page.retranslate()
        app.processEvents()
        _check_rows(page, report, "all", _EXPECTED["all"])
        _check_chips(page)
        assert page.filter_combo.isEnabled() and not page.filter_combo.isEditable()
        assert page.filter_label.text() == i18n.t("diagnose.filter.label")
        accessible = QAccessible.queryAccessibleInterface(page.filter_combo)
        assert accessible.text(QAccessible.Text.Name) == i18n.t("diagnose.filter.label")
        assert [page.filter_combo.itemData(i) for i in range(page.filter_combo.count())] == list(dp._FILTER_KEYS)
        for i, key in enumerate(dp._FILTER_KEYS):
            expected = i18n.t(f"diagnose.filter.{key}" if key in ("all", "attention", "incomplete") else f"sev.{key}")
            assert page.filter_combo.itemText(i) == expected
        _check_geometry(host, page)
        normal = page.filter_combo.font().pointSizeF()
        # The app stylesheet supplies explicit point sizes. In this synthetic
        # host deliberately enlarge only these three controls, then verify
        # actual font and actual bounds; no product font override.
        host.setStyleSheet(QSS + "\nQLabel#DiagnosisFilterLabel, QLabel#DiagnosisFilterCount, "
                           "QComboBox#DiagnosisFilter { font-size: 14pt; }")
        host.resize(1080, 700)
        app.processEvents()
        assert host.width() == 1080 and host.height() == 700
        assert normal > 0 and page.filter_combo.font().pointSizeF() > normal
        for widget in (page.filter_label, page.filter_count):
            assert widget.font().pointSizeF() >= 14
        _check_geometry(host, page)
        before.setFocus()
        QTest.keyClick(before, Qt.Key.Key_Tab)
        assert app.focusWidget() is page.filter_combo
        QTest.keyClick(page.filter_combo, Qt.Key.Key_Down)
        _check_rows(page, report, "attention", _EXPECTED["attention"])
        _no_selection(page)
        assert app.focusWidget() is page.filter_combo
        QTest.keyClick(page.filter_combo, Qt.Key.Key_Tab)
        assert app.focusWidget() is page.table
        _click_filter(app, page, "failed")
        _check_rows(page, report, "failed", _EXPECTED["failed"])
        _no_selection(page)
        _set_filter(page, "attention")
        _click_row(page, 2)
        assert page._detail_result is results[2] and page.btn_proxy_settings.isVisible()
        for key, expected in _EXPECTED.items():
            _set_filter(page, key)
            app.processEvents()
            _check_rows(page, report, key, expected)
            _check_chips(page)
            _check_geometry(host, page)
        _set_filter(page, "all")
        _click_row(page, 8)
        assert page._detail_result is results[8]
        _set_filter(page, "warn")
        assert page._detail_result is results[8] and page.btn_proxy_settings.isVisible()
        i18n.set_language("en" if lang == "zh" else "zh")
        page.retranslate()
        app.processEvents()
        _check_rows(page, report, "warn", _EXPECTED["warn"])
        assert page._detail_result is results[8] and page.table.currentRow() == 8
        _check_geometry(host, page)
        _set_filter(page, "skip")
        _no_selection(page)
        page.retranslate()
        _no_selection(page)
        # Invalid item data is not allowed to leave a surprising hidden view.
        page.filter_combo.addItem("Synthetic invalid status", True)
        page.filter_combo.setCurrentIndex(page.filter_combo.count()-1)
        _check_rows(page, report, "all", _EXPECTED["all"])
        assert page.filter_combo.count() == len(dp._FILTER_KEYS)
        item = page.table.item(0, 0)
        # QVariant equality may treat 0 and False as equal; setData can
        # therefore be a no-op. Establish the malformed type explicitly.
        item.setData(Qt.ItemDataRole.UserRole, None)
        assert item.data(Qt.ItemDataRole.UserRole) is None
        item.setData(Qt.ItemDataRole.UserRole, False)
        assert item.data(Qt.ItemDataRole.UserRole) is False
        assert not page._visible_row(0)  # bool False must not be accepted as row 0.
        page.table.selectRow(0)
        _no_selection(page)
        assert state.report is report and report.results is results
        assert report.to_dict() == snapshot and report.score == score
        assert all(report.results[i] is item for i, item in enumerate(results))
        launch.assert_not_called()
        warning.assert_not_called()


def test_actual_empty_historical_and_stale_filter_never_launch_hidden_proxy(surface):
    app, state, host, before, page, launch, warning = surface
    for lang in ("zh", "en"):
        i18n.set_language(lang)
        page.retranslate()
        results = _results()
        report = DiagnosticReport(host="synthetic-host", results=results)
        snapshot = report.to_dict()
        _publish(state, report)
        _set_filter(page, "warn")
        _click_row(page, 2)
        assert page._detail_result is results[2] and page.btn_proxy_settings.isVisible()
        stale = DiagnosticReport(host="stale synthetic report",
                                 results=[_result(0, Severity.WARN, check_id="proxy")])
        original_meta = page.meta.text()
        original_detail = page.detail_view.toPlainText()
        state.report_changed.emit(stale)  # Late A, while actual current B is displayed.
        assert state.report is report and page._report is report and page._results is results
        _check_rows(page, report, "warn", _EXPECTED["warn"])
        _check_chips(page)
        assert page.table.currentRow() == 2 and page._selected_visible_row() == 2
        assert page._detail_result is results[2] and page.btn_proxy_settings.isVisible()
        assert page.meta.text() == original_meta and page.detail_view.toPlainText() == original_detail
        launch.assert_not_called()
        QTest.mouseClick(page.btn_proxy_settings, Qt.MouseButton.LeftButton)
        launch.assert_called_once_with("ms-settings:network-proxy")
        _set_filter(page, "failed")
        _no_selection(page)
        page.table.selectRow(2)  # A programmatic attempt to select hidden proxy.
        page._open_proxy_settings()  # No stale or invisible action may launch.
        _no_selection(page)
        launch.assert_called_once_with("ms-settings:network-proxy")
        _set_filter(page, "warn")
        _click_row(page, 8)
        assert page._detail_result is results[8]
        # An untyped source mapping is rejected even if its text matches the row.
        item = page.table.item(8, 0)
        # QVariant equality may treat a numeric string and integer as equal.
        # Assert the actual stored wrong type, not just a setData attempt.
        item.setData(Qt.ItemDataRole.UserRole, None)
        assert item.data(Qt.ItemDataRole.UserRole) is None
        item.setData(Qt.ItemDataRole.UserRole, "8")
        assert type(item.data(Qt.ItemDataRole.UserRole)) is str and item.data(Qt.ItemDataRole.UserRole) == "8"
        page._open_proxy_settings()
        _no_selection(page)
        launch.assert_called_once_with("ms-settings:network-proxy")
        page.retranslate()  # Renderer rebuilds the source mapping.
        _click_row(page, 8)
        state.report_historical = True
        page.retranslate()
        _check_rows(page, report, "warn", _EXPECTED["warn"])
        assert page._detail_result is results[8] and page.btn_proxy_settings.isHidden()
        assert i18n.t("report.historical_short") in page.meta.text()
        page._open_proxy_settings()
        launch.assert_called_once_with("ms-settings:network-proxy")
        assert report.to_dict() == snapshot
        state.report_historical = False
        page.retranslate()
        assert page.btn_proxy_settings.isVisible()
        state.report = DiagnosticReport(results=[_result(0, Severity.WARN)])
        state.report_changed.emit(stale)  # Neither displayed B nor late A is actual current C.
        assert page._report is report and page._report is not stale
        assert page.table.rowCount() == 0 and not page.filter_combo.isEnabled()
        _no_selection(page)
        page._open_proxy_settings()  # State changed before its actual report signal.
        _no_selection(page)
        assert page.table.rowCount() == 0 and not page.filter_combo.isEnabled()
        launch.assert_called_once_with("ms-settings:network-proxy")
        new = state.report
        state.report_changed.emit(new)
        _check_rows(page, new, "all", [0])
        assert page._detail_result is new.results[0]
        _set_filter(page, "critical")
        _check_rows(page, new, "critical", [])
        _no_selection(page)
        host.setStyleSheet(QSS + "\nQLabel#DiagnosisFilterLabel, QLabel#DiagnosisFilterCount, "
                           "QComboBox#DiagnosisFilter { font-size: 14pt; }")
        host.resize(1080, 700)
        app.processEvents()
        assert host.width() == 1080 and host.height() == 700
        assert page.filter_count.font().pointSizeF() >= 14
        _check_geometry(host, page)
        _set_filter(page, "all")
        _check_rows(page, new, "all", [0])
        _no_selection(page)  # Clearing a filter does not choose another result.
        _publish(state, DiagnosticReport(results=[]))
        _check_rows(page, state.report, "all", [])
        assert not page.filter_combo.isEnabled()
        _no_selection(page)
        assert report.to_dict() == snapshot
        warning.assert_not_called()
        launch.reset_mock()


def test_actual_combined_skipped_failed_filter_note_and_stale_owner(surface):
    app, state, host, before, page, launch, warning = surface
    for lang in ("zh", "en"):
        i18n.set_language(lang)
        host.setStyleSheet(QSS + "\nQLabel#DiagnosisFilterLabel, QLabel#DiagnosisFilterCount, "
                           "QComboBox#DiagnosisFilter { font-size: 14pt; }")
        host.resize(1080, 700)
        results = [_result(0, Severity.SKIP), _result(1, Severity.SKIP, "Synthetic execution error"),
                   _result(2, Severity.WARN, check_id="proxy"),
                   _result(3, Severity.WARN, "Synthetic execution error", check_id="proxy"),
                   _result(4, Severity.OK)]
        report = DiagnosticReport(host="synthetic-host", results=results)
        snapshot, score = report.to_dict(), report.score
        _publish(state, report)
        page.retranslate()
        app.processEvents()
        assert host.width() == 1080 and host.height() == 700
        assert page.filter_count.font().pointSizeF() >= 14
        _click_row(page, 2)
        assert page._detail_result is results[2] and page.btn_proxy_settings.isVisible()
        before.setFocus()
        QTest.keyClick(before, Qt.Key.Key_Tab)
        assert app.focusWidget() is page.filter_combo
        QTest.keyClick(page.filter_combo, Qt.Key.Key_Down)
        _check_rows(page, report, "attention", [2])
        assert page._detail_result is results[2]
        QTest.keyClick(page.filter_combo, Qt.Key.Key_Down)
        app.processEvents()
        _check_rows(page, report, "incomplete", [0, 1, 3])
        _no_selection(page)
        assert app.focusWidget() is page.filter_combo
        _check_geometry(host, page)
        assert page.table.item(0, 1).data(Qt.ItemDataRole.AccessibleTextRole) == i18n.t("sev.skip")
        assert page.table.item(1, 1).data(Qt.ItemDataRole.AccessibleTextRole) == i18n.t("sev.failed")
        assert page.table.item(3, 1).data(Qt.ItemDataRole.AccessibleTextRole) == i18n.t("sev.failed")
        _click_filter(app, page, "skip")
        _check_rows(page, report, "skip", [0])
        assert i18n.t("diagnose.filter.incomplete_note") not in page.filter_count.text()
        _click_row(page, 0)
        _click_filter(app, page, "incomplete")
        assert page._detail_result is results[0] and page.table.currentRow() == 0
        _click_row(page, 1)
        _click_filter(app, page, "failed")
        _check_rows(page, report, "failed", [1, 3])
        assert page._detail_result is results[1] and page.table.currentRow() == 1
        _click_filter(app, page, "incomplete")
        _check_rows(page, report, "incomplete", [0, 1, 3])
        assert page._detail_result is results[1] and page.table.currentRow() == 1
        state.report_historical = True
        page.retranslate()
        _check_rows(page, report, "incomplete", [0, 1, 3])
        assert page._detail_result is results[1] and page.btn_proxy_settings.isHidden()
        state.report_historical = False
        page.retranslate()
        _check_rows(page, report, "incomplete", [0, 1, 3])
        _click_row(page, 3)
        assert page._detail_result is results[3] and page.btn_proxy_settings.isHidden()
        page._open_proxy_settings()  # Failed proxy row must not launch an OS action.
        launch.assert_not_called()
        stale = DiagnosticReport(host="late synthetic", results=[_result(0, Severity.SKIP)])
        state.report_changed.emit(stale)
        _check_rows(page, report, "incomplete", [0, 1, 3])
        assert page._detail_result is results[3] and page.table.currentRow() == 3
        _check_geometry(host, page)
        new = DiagnosticReport(host="current synthetic", results=[_result(0, Severity.OK)])
        state.report = new
        state.report_changed.emit(stale)
        assert page.table.rowCount() == 0 and not page.filter_combo.isEnabled()
        assert page.filter_count.text() == page.filter_count.accessibleName() == i18n.t("diagnose.filter.no_report")
        _no_selection(page)
        _publish(state, new)
        _check_rows(page, new, "all", [0])
        _click_filter(app, page, "incomplete")
        _check_rows(page, new, "incomplete", [])
        _no_selection(page)
        _check_geometry(host, page)
        _set_filter(page, "all")
        _check_rows(page, new, "all", [0])
        _no_selection(page)
        assert report.to_dict() == snapshot and report.score == score and report.results is results
        assert all(report.results[i] is r for i, r in enumerate(results))
        launch.assert_not_called()
        warning.assert_not_called()


def test_actual_missing_or_link_local_ipv4_guidance_retains_renew_scope(surface):
    """Only the advice changes; the synthetic report and actual Qt path remain scoped."""
    from types import SimpleNamespace

    from core.checks.adapter_check import AdapterCheck
    from core.checks.ip_check import IpConfigCheck
    from core.rootcause import analyze, suggested_repair_actions

    app, state, host, _, page, launch, warning = surface
    host.resize(1080, 700)
    app.processEvents()
    keys = ("check.adapter.advice.apipa", "check.ip.advice.regain",
            "check.ip.advice.apipa", "rootcause.dhcp_failed.advice")

    for lang in ("zh", "en"):
        i18n.set_language(lang)
        catalog = {key: i18n.t(key) for key in keys}
        for key, text in catalog.items():
            for term in ("802.1X", "Wired-AutoConfig", "WLAN-AutoConfig", "Operational", "DHCP", "IT"):
                assert term in text
            if lang == "zh":
                assert "家庭网络" in text and "路由器" in text
                assert "受管理网络在修改或重复续租前应先咨询 IT" in text
                assert "不要自行修改认证策略或证书" in text
                assert "不能确定故障原因" in text
                assert ("重新获取 IP 地址" in text) == (key != keys[3])
            else:
                assert "home network that expects DHCP" in text and "router" in text
                assert "On managed networks, ask IT before changes or repeated renewals" in text
                assert "Do not change authentication policy or certificates yourself" in text
                assert "does not establish the cause" in text
                assert ("Reacquire IP address" in text) == (key != keys[3])

        observed_overflow = False
        # Synthetic exact current adapter identity only; no provider, service or
        # authentication observation. The eligible missing-IP case explicitly
        # supplies the existing origin flag to exercise that bounded branch.
        for eligible in (True, False):
            for address in ("169.254.3.4", ""):
                adapter = pw.AdapterInfo(
                    name="Synthetic Ethernet", status="Up", if_index=17,
                    interface_guid="{00000000-0000-0000-0000-000000000001}",
                    ipv4=[address] if address else [], prefix_len=16 if address else 0,
                    dhcp=True, ipv4_dhcp_enabled=eligible, dhcp_renew_identity_valid=True)
                ctx = SimpleNamespace(adapters=[adapter], primary=adapter)
                ip = IpConfigCheck().run(ctx)
                expected = ["adapter.renew_dhcp"] if eligible else []
                assert ip.severity is Severity.CRITICAL and ip.action_ids == expected
                ip_key = (keys[2] if address else keys[1]) if eligible else keys[3]
                assert ip.advice == [catalog[ip_key]]
                results = [ip]
                if address:
                    link = AdapterCheck().run(ctx)
                    assert link.severity is Severity.CRITICAL and link.action_ids == expected
                    assert link.advice == [catalog[keys[0] if eligible else keys[3]]]
                    results.append(link)
                    cause, = analyze(results).root_causes
                    assert cause.rule_id == ("dhcp_failed" if eligible else "ipv4_link_local")
                    assert cause.title_key == "rootcause.dhcp_failed.title"
                    assert cause.advice_key == (keys[2] if eligible else keys[3])
                    assert cause.action_ids == expected
                report = DiagnosticReport(host="synthetic-host", results=results)
                assert report.score == (10 if address else 55)
                assert suggested_repair_actions(report) == expected
                before = report.to_dict()
                _publish(state, report)
                page.retranslate()
                app.processEvents()
                _set_filter(page, "all")
                for row, result in enumerate(results):
                    _click_row(page, row)
                    app.processEvents()
                    assert page._detail_result is result
                    assert result.advice[0] in page.detail_view.toPlainText()
                    assert not page.btn_proxy_settings.isVisible()
                    assert page.detail_view.isVisible() and page.detail_view.height() > 0
                    bar = page.detail_view.verticalScrollBar()
                    if bar.maximum() > 0:
                        observed_overflow = True
                        bar.setValue(bar.maximum())
                        app.processEvents()
                        assert bar.value() == bar.maximum()
                        bar.setValue(bar.minimum())
                assert report.to_dict() == before
        assert observed_overflow
    launch.assert_not_called()
    warning.assert_not_called()
