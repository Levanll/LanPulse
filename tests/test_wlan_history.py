"""Synthetic local WLAN history tests; never read runner event logs."""
from types import SimpleNamespace
from unittest.mock import Mock
import base64
import json
import re
import subprocess

import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw, wlan_history as wh


def _row(connected=0, failed=0, disconnected=0):
    return {"connected": connected, "failed": failed, "disconnected": disconnected}


def _ok(rows=None, limited=False):
    return {"state": "ok", "buckets": rows if rows is not None else [_row() for _ in range(4)],
            "limited": limited}


def test_read_only_aggregate_roundtrip(monkeypatch):
    valid = [
        _ok(), _ok([_row(1, 2, 3), _row(4), _row(0, 0, 6), _row(7, 8, 9)]),
        _ok([_row(200), _row(), _row(), _row()]), _ok([_row(), _row(200), _row(), _row()], True),
        _ok([_row(20), _row(30), _row(50), _row(100)], True),
        {"state": "missing"}, {"state": "disabled"}, {"state": "unavailable"},
    ]
    calls = []

    def fake(script, *, timeout, require_output):
        calls.append(script)
        assert timeout == 5.0 and require_output is True
        assert "Microsoft-Windows-WLAN-AutoConfig/Operational" in script
        assert "EventID=8001 or EventID=8002 or EventID=8003" in script
        assert "Get-WinEvent" not in script and "FormatDescription" not in script
        assert ".Message" not in script and ".ToXml" not in script
        assert ".Properties" not in script and "SSID" not in script
        assert "TimeCreated" in script and "$n -le 200" in script
        return current

    monkeypatch.setattr(pw, "run_ps_json", fake)
    for current in valid:
        assert wh.read_wlan_history() == current
    assert len(calls) == len(valid)


def test_invalid_aggregate_is_unavailable():
    invalid = [
        None, [], {}, {"state": "bogus"}, {"state": "missing", "ssid": "private"},
        {"state": "disabled", "extra": 1}, {"state": "unavailable", "extra": 1},
        _ok([_row(), _row()]), _ok([_row(), _row(), _row()]),
        _ok([_row() for _ in range(5)]), _ok([_row(), _row(), _row(), {"connected": 1}]),
        _ok([_row(-1), _row(), _row(), _row()]), _ok([_row(True), _row(), _row(), _row()]),
        _ok([_row("1"), _row(), _row(), _row()]), _ok([_row(201), _row(), _row(), _row()]),
        _ok([_row(100), _row(101), _row(), _row()]), _ok([_row(199), _row(), _row(), _row()], True),
        _ok([_row(), _row(), _row(), _row()], 1),
        {"state": "ok", "limited": False, "buckets": [_row(), _row(), _row(), dict(_row(), SSID="private")]},
    ]
    for index in range(4):
        for bad_row in (None, [], {"connected": 1}, _row(-1), _row(True), _row("1"),
                        _row(201), _row(1.0), dict(_row(), event="private")):
            rows = [_row() for _ in range(4)]
            rows[index] = bad_row
            invalid.append(_ok(rows))
    for bad in invalid:
        assert wh.validate_result(bad) == {"state": "unavailable"}


def test_read_error_is_sanitized(monkeypatch):
    def denied(*args, **kwargs):
        raise pw.PowerShellJSONError("private output sentinel")
    monkeypatch.setattr(pw, "run_ps_json", denied)
    assert wh.read_wlan_history() == {"state": "unavailable"}


@pytest.mark.skipif(not pw.IS_WINDOWS, reason="Windows PowerShell syntax validation")
def test_windows_powershell_source_parse_and_synthetic_buckets(monkeypatch):
    captured = []

    def capture(script, *, timeout, merge_stderr):
        assert timeout == 5.0 and merge_stderr is False
        captured.append(pw._PS_PREFIX + script)
        return 0, json.dumps(_ok())

    monkeypatch.setattr(pw, "run_ps", capture)
    assert wh.read_wlan_history() == _ok()
    assert len(captured) == 1
    payload = base64.b64encode(captured[0].encode("utf-8")).decode("ascii")
    parser = (
        "$src=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('" + payload + "'));"
        "$tokens=$null;$errors=$null;"
        "[void][System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors);"
        "if($errors.Count -ne 0){exit 1};exit 0"
    )
    exe = pw._powershell_exe()
    assert exe, "Windows PowerShell is required"
    # ParseInput does not execute the collector or open any event logs.
    result = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-Command", parser],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, "PowerShell parser rejected the production wrapper"
    # Execute only the fixed pure numeric bucket helper with synthetic ages.
    helper = re.search(r"(?ms)^    (function Get-WlanBucket\(\[double\]\$age\) \{.*?^    \})",
                       wh._WLAN_HISTORY_PS).group(1)
    assert helper == (
        "function Get-WlanBucket([double]$age) {\n"
        "        if ([double]::IsNaN($age) -or [double]::IsInfinity($age) -or $age -lt 0 -or $age -gt 24) { throw 'Unexpected event time' }\n"
        "        if ($age -lt 0.25) { 0 } elseif ($age -lt 1) { 1 } elseif ($age -lt 6) { 2 } else { 3 }\n"
        "    }"
    )
    test = (
        "$ErrorActionPreference='Stop';" + helper + "\n"
        "$values=@(0,0.249999,0.25,0.250001,0.999999,1,5.999999,6,24);"
        "$actual=@($values|ForEach-Object{Get-WlanBucket $_});"
        "if(($actual -join ',') -ne '0,0,1,1,1,2,2,3,3'){exit 1};"
        "foreach($bad in @(-0.01,24.01,[double]::NaN,[double]::PositiveInfinity,[double]::NegativeInfinity)){$rejected=$false;"
        "try{Get-WlanBucket $bad | Out-Null}catch{$rejected=$true};"
        "if(-not $rejected){exit 1}};exit 0"
    )
    result = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-Command", test],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, "Synthetic time-band boundaries failed"


def test_local_history_button_is_explicit_and_result_is_transient():
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QApplication, QScrollArea
    from app.ui.pages.scenario import ScenarioPage

    app = QApplication.instance() or QApplication(["wlan-history", "-platform", "offscreen"])
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    original = i18n.get_language()
    page = None
    try:
        i18n.set_language("en")
        sentinel = object()
        state = SimpleNamespace(report=sentinel)
        page = ScenarioPage(state)
        page.resize(1100, 760)
        page.show()
        app.processEvents()
        history = QSignalSpy(page.wlan_history_requested)
        scenario = QSignalSpy(page.scenario_chosen)
        assert history.count() == 0 and page.wlan_history_result.isHidden()
        page.findChild(QScrollArea).ensureWidgetVisible(page.btn_wlan_history)
        QTest.mouseClick(page.btn_wlan_history, Qt.MouseButton.LeftButton)
        assert history.count() == 1 and scenario.count() == 0
        page.begin_wlan_history()
        assert not page.btn_wlan_history.isEnabled()
        assert page.wlan_history_result.text() == i18n.t("wlan_history.reading")
        QTest.mouseClick(page.btn_wlan_history, Qt.MouseButton.LeftButton)
        assert history.count() == 1
        result = _ok([_row(1, 2, 3), _row(4, 5, 6), _row(7, 8, 9), _row(10, 11, 12)])
        page.finish_wlan_history(result)
        for lang in ("zh", "en"):
            i18n.set_language(lang)
            page.retranslate()
            assert page.wlan_history_result.text() == "\n".join(wh.display_lines(result))
            assert page.btn_wlan_history.text() == i18n.t("wlan_history.button")
            assert page.btn_wlan_history.isEnabled()
        for result in (_ok(), {"state": "disabled"}, {"state": "missing"}, {"state": "unavailable"},
                       _ok([_row(200), _row(), _row(), _row()], True)):
            page.begin_wlan_history()
            assert page.wlan_history_result.text() == i18n.t("wlan_history.reading")
            page.finish_wlan_history(result)
            assert page.wlan_history_result.text() == "\n".join(wh.display_lines(result))
        page.begin_wlan_history()
        page.finish_wlan_history(None)
        assert page.wlan_history_result.isHidden()
        assert page.btn_wlan_history.isEnabled()
        assert state.report is sentinel
        assert history.count() == 1 and scenario.count() == 0
    finally:
        if page is not None:
            page.close()
            page.deleteLater()
        i18n.set_language(original)
        app.processEvents()


def test_main_window_uses_shared_runner_without_touching_report():
    from app.ui import main_window as mw

    page = Mock()
    runner = Mock(busy=False)
    runner.run.return_value = True
    sentinel = object()
    window = SimpleNamespace(_closing=False, _runner=runner, _pending_kind="",
                             scenario_page=page, state=SimpleNamespace(report=sentinel),
                             toast=Mock(), pt=Mock(), _flush_pending_update_check=Mock())
    runner.busy = True
    window._pending_kind = "repair"
    mw.MainWindow._on_wlan_history_requested(window)
    assert window._pending_kind == "repair" and runner.run.call_count == 0
    page.begin_wlan_history.assert_not_called()
    window.toast.show_message.assert_called_once_with(i18n.t("wlan_history.busy"))
    runner.busy = False
    window._pending_kind = ""
    mw.MainWindow._on_wlan_history_requested(window)
    assert window._pending_kind == "wlan_history"
    runner.run.assert_called_once_with(mw.read_wlan_history)
    page.begin_wlan_history.assert_called_once_with()
    runner.busy = True
    mw.MainWindow._on_wlan_history_requested(window)
    assert runner.run.call_count == 1 and window._pending_kind == "wlan_history"
    mw.MainWindow._dispatch_task_done(window, _ok())
    page.finish_wlan_history.assert_called_once_with(_ok())
    assert window._pending_kind == ""
    runner.busy = False
    runner.run.return_value = False
    mw.MainWindow._on_wlan_history_requested(window)
    assert window._pending_kind == ""
    page.finish_wlan_history.assert_called_with({"state": "unavailable"})
    window._pending_kind = "wlan_history"
    mw.MainWindow._dispatch_task_failed(window, "private output sentinel")
    page.finish_wlan_history.assert_called_with({"state": "unavailable"})
    window._pending_kind = "wlan_history"
    mw.MainWindow._on_task_cancelled(window)
    page.finish_wlan_history.assert_called_with(None)
    assert window._pending_kind == ""
    assert window.state.report is sentinel
    window._pending_kind = "update"
    window._on_update_found = Mock()
    before = page.finish_wlan_history.call_count
    mw.MainWindow._dispatch_task_done(window, _ok())
    assert page.finish_wlan_history.call_count == before
    window._on_update_found.assert_called_once_with(_ok())
    window._closing = True
    before = runner.run.call_count
    mw.MainWindow._on_wlan_history_requested(window)
    assert runner.run.call_count == before


def test_four_wlan_bands_exact_bilingual_and_responsive_geometry(monkeypatch):
    from PySide6.QtCore import QPoint, QRect, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLabel
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS

    app = QApplication.instance() or QApplication(["wlan-history-bands", "-platform", "offscreen"])
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    old = i18n.get_language()
    forbidden = Mock(side_effect=AssertionError("unexpected WLAN provider read"))
    monkeypatch.setattr(pw, "run_ps", forbidden)
    monkeypatch.setattr(pw, "run_ps_json", forbidden)
    sentinel = object()
    state = SimpleNamespace(report=sentinel)
    page = ScenarioPage(state)
    page.setStyleSheet(QSS)
    label = page.wlan_history_result
    area = page._scenario_scroll
    controls = (page.wlan_history_hint, page.btn_wlan_history, label,
                page.dhcp_history_hint, page.btn_dhcp_history)
    original_styles = {widget: widget.styleSheet() for widget in controls}
    rows = [_row(1, 2, 3), _row(4, 5, 6), _row(7, 8, 9), _row(10, 11, 12)]
    labels = {
        "zh": ("不足 15 分钟前", "15 分钟至不足 1 小时前", "1 至不足 6 小时前", "6–24 小时前"),
        "en": ("Less than 15 minutes ago", "15 minutes to under 1 hour ago",
               "1 to under 6 hours ago", "6–24 hours ago"),
    }

    def place(widget, offset):
        viewport = area.viewport()
        scroll = area.verticalScrollBar()
        point = widget.mapTo(viewport, QPoint(0, offset))
        target = scroll.value() + point.y() - viewport.height() // 2
        scroll.setValue(max(scroll.minimum(), min(scroll.maximum(), target)))
        app.processEvents()

    def natural_height():
        # Unconstrained ordinary QLabel with the same effective rendering
        # properties, outside the tested layout. Never clear the live minimum.
        reference = QLabel(label.parentWidget())
        try:
            reference.setStyleSheet(label.styleSheet())
            reference.setFont(label.font())
            reference.setTextFormat(label.textFormat())
            reference.setWordWrap(label.wordWrap())
            reference.setAlignment(label.alignment())
            reference.setMargin(label.margin())
            reference.setIndent(label.indent())
            reference.setFrameStyle(label.frameStyle())
            reference.setContentsMargins(label.contentsMargins())
            reference.setTextInteractionFlags(label.textInteractionFlags())
            reference.setText(label.text())
            reference.ensurePolished()
            assert reference.minimumHeight() == 0 and reference.minimumWidth() == 0
            assert reference.font() == label.font()
            assert reference.fontMetrics().lineSpacing() == label.fontMetrics().lineSpacing()
            assert reference.contentsMargins() == label.contentsMargins()
            assert reference.frameWidth() == label.frameWidth()
            assert reference.margin() == label.margin() and reference.indent() == label.indent()
            assert reference.alignment() == label.alignment()
            assert reference.wordWrap() == label.wordWrap() and reference.textFormat() == label.textFormat()
            assert reference.textInteractionFlags() == label.textInteractionFlags()
            assert reference.text() == label.text()
            return reference.heightForWidth(label.width())
        finally:
            reference.deleteLater()

    def settled_geometry():
        # The measured-height label owns a queued zero-delay fit. Allow
        # bounded ordinary event processing, never force a size or layout.
        previous = None
        sample = None
        for _ in range(10):
            app.processEvents()
            QTest.qWait(2)
            content = area.widget()
            viewport = area.viewport()
            sample = (
                viewport.width(), viewport.height(), content.width(), content.height(),
                tuple((widget.mapTo(content, QPoint(0, 0)).x(),
                       widget.mapTo(content, QPoint(0, 0)).y(), widget.width(), widget.height(),
                       widget.minimumHeight(), widget.heightForWidth(widget.width()))
                      for widget in controls),
            )
            required = label.heightForWidth(label.width())
            if (sample == previous and label.isVisible() and required > 0
                    and label.minimumHeight() == required and label.height() >= required):
                natural = natural_height()
                if natural == required:
                    return
            previous = sample
        pytest.fail(f"WLAN geometry did not settle within 10 bounded event polls: {sample}")

    def full_geometry():
        settled_geometry()
        viewport = area.viewport()
        assert label.isVisible() and label.wordWrap()
        assert label.textFormat() == Qt.TextFormat.PlainText
        assert 0 < label.width() <= viewport.width()
        required = label.heightForWidth(label.width())
        assert required > 0 and label.height() >= required
        assert label.minimumHeight() == required == natural_height()
        if label.height() <= viewport.height():
            place(label, label.height() // 2)
            assert viewport.rect().contains(label.mapTo(viewport, QPoint(0, 0)))
            assert viewport.rect().contains(label.mapTo(viewport, QPoint(label.width()-1, label.height()-1)))
        else:
            place(label, 0)
            assert viewport.rect().contains(label.mapTo(viewport, QPoint(0, 0)))
            assert viewport.rect().contains(label.mapTo(viewport, QPoint(label.width()-1, 0)))
            top_scroll = area.verticalScrollBar().value()
            place(label, label.height()-1)
            assert viewport.rect().contains(label.mapTo(viewport, QPoint(0, label.height()-1)))
            assert viewport.rect().contains(label.mapTo(viewport, QPoint(label.width()-1, label.height()-1)))
            assert area.verticalScrollBar().value() > top_scroll
        # Same history panel: exact content-coordinate rectangles cannot
        # overlap or clip each other. Scroll each full control into view.
        content = area.widget()
        rectangles = []
        for widget in controls:
            assert widget.isVisible() and widget.width() > 0 and widget.height() > 0
            rect = QRect(widget.mapTo(content, QPoint(0, 0)), widget.size())
            assert content.rect().contains(rect.topLeft()) and content.rect().contains(rect.bottomRight())
            assert all(not rect.intersects(previous) and previous.bottom() < rect.top()
                       for previous in rectangles)
            rectangles.append(rect)
            if widget is label:
                continue  # Strict label fit / top and bottom reach proved above.
            assert widget.width() <= viewport.width() and widget.height() <= viewport.height()
            if widget in (page.wlan_history_hint, page.dhcp_history_hint):
                assert widget.wordWrap()
                needed = widget.heightForWidth(widget.width())
                assert needed > 0 and widget.height() >= needed
            else:
                assert widget.isEnabled()
                assert widget.width() >= widget.sizeHint().width()
                assert widget.height() >= widget.sizeHint().height()
            place(widget, widget.height() // 2)
            assert viewport.rect().contains(widget.mapTo(viewport, QPoint(0, 0)))
            assert viewport.rect().contains(widget.mapTo(viewport, QPoint(widget.width()-1, widget.height()-1)))

    try:
        page.resize(1440, 900)
        page.show()
        app.processEvents()
        for lang in ("zh", "en"):
            i18n.set_language(lang)
            page.retranslate()
            for widget in controls:
                widget.setStyleSheet(original_styles[widget])
            page.resize(1440, 900)
            app.processEvents()
            normal = {widget: widget.font().pointSizeF() for widget in controls}
            assert all(size > 0 for size in normal.values())
            page.begin_wlan_history()
            page.finish_wlan_history(_ok(rows))
            expected = [i18n.t("wlan_history.band_row", band=band, **row)
                        for band, row in zip(labels[lang], rows)]
            assert label.text().splitlines() == expected + [i18n.t("wlan_history.caution")]
            assert page.btn_wlan_history.isEnabled()
            assert state.report is sentinel
            full_geometry()
            # Production QSS sets explicit font sizes. A scoped synthetic
            # stylesheet enlarges actual controls without changing product QSS.
            for widget, size in normal.items():
                widget.setStyleSheet(original_styles[widget] + f"\nfont-size: {size+2}pt;")
            page.resize(1080, 700)
            app.processEvents()
            assert page.width() == 1080 and page.height() == 700
            assert all(widget.font().pointSizeF() > size for widget, size in normal.items())
            full_geometry()
            long_minimum = label.minimumHeight()
            long_width, long_height, long_font = label.width(), label.height(), label.font()
            page.begin_wlan_history()
            assert label.text() == i18n.t("wlan_history.reading") and not page.btn_wlan_history.isEnabled()
            settled_geometry()
            assert label.width() == long_width and label.font() == long_font
            assert label.minimumHeight() < long_minimum  # Long -> short, no stale minimum.
            assert label.height() < long_height  # Actual allocation also shrinks.
            for result in (_ok(), _ok([_row(200), _row(), _row(), _row()], True),
                           {"state": "missing"}, {"state": "disabled"}, {"state": "unavailable"}):
                page.begin_wlan_history()
                page.finish_wlan_history(result)
                assert label.text() == "\n".join(wh.display_lines(result))
                if result["state"] == "ok":
                    lines = label.text().splitlines()
                    assert len(lines) == 6
                    assert lines[:4] == [i18n.t("wlan_history.band_row", band=band, **row)
                                         for band, row in zip(labels[lang], result["buckets"])]
                    assert lines[4] == i18n.t("wlan_history.limited" if result["limited"] else "wlan_history.empty")
                    assert lines[5] == i18n.t("wlan_history.caution")
                full_geometry()
                assert state.report is sentinel
            page.begin_wlan_history()
            page.finish_wlan_history(_ok(rows))
            full_geometry()
            # Same long content, resize both directions and retain precise fit.
            page.resize(1440, 900)
            app.processEvents()
            assert page.width() == 1440 and page.height() == 900
            full_geometry()
            page.resize(1080, 700)
            app.processEvents()
            assert page.width() == 1080 and page.height() == 700
            full_geometry()
            long_minimum = label.minimumHeight()
            page.begin_wlan_history()
            page.finish_wlan_history(None)
            assert label.isHidden() and page.btn_wlan_history.isEnabled()
            page.begin_wlan_history()  # Hidden -> visible short loading text.
            assert label.isVisible() and not page.btn_wlan_history.isEnabled()
            assert label.text() == i18n.t("wlan_history.reading")
            settled_geometry()
            assert label.minimumHeight() < long_minimum
            page.finish_wlan_history(_ok(rows))
            full_geometry()
            page.begin_wlan_history()
            page.finish_wlan_history(None)
            assert label.isHidden() and page.btn_wlan_history.isEnabled()
        forbidden.assert_not_called()
    finally:
        page.close()
        page.deleteLater()
        i18n.set_language(old)
        app.processEvents()
