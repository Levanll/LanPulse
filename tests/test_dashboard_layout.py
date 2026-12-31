"""Viewport-driven layout keeps dashboard actions reachable and singly owned."""
from core import i18n


def test_dashboard_reflows_existing_widgets_and_actions():
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QBoxLayout
    from app.ui.pages.dashboard import DashboardPage

    class State(QObject):
        report_changed = Signal(object)

        def suggested_actions(self):
            return []

    app = QApplication.instance() or QApplication(["dashboard-layout", "-platform", "offscreen"])
    previous_language = i18n.get_language()
    page = DashboardPage(State())
    cards = [card for _, card in page._entry_cards]
    gauge, scan, fix = page.gauge, page.btn_scan, page.btn_fix
    clicks = []
    page.request_scan.connect(lambda: clicks.append("scan"))
    page.request_repair.connect(lambda: clicks.append("fix"))
    for index, signal in enumerate((page.goto_dns, page.goto_hosts, page.goto_backup, page.goto_report)):
        signal.connect(lambda i=index: clicks.append(i))
    try:
        page.show()
        for lang in i18n.available_languages():
            i18n.set_language(lang)
            page.retranslate()
            for width, columns, direction in (
                (1440, 2, QBoxLayout.Direction.LeftToRight),
                (560, 1, QBoxLayout.Direction.TopToBottom),
                (1440, 2, QBoxLayout.Direction.LeftToRight),
            ):
                page.resize(width, 720)
                app.processEvents()
                QTest.qWait(3)
                app.processEvents()
                assert page._top_layout.direction() == direction
                assert page._entry_grid.count() == 4
                for index, card in enumerate(cards):
                    assert page._entry_grid.itemAtPosition(index // columns, index % columns).widget() is card
                    assert card.width() >= card.minimumSizeHint().width()
                assert page.gauge is gauge and page.btn_scan is scan and page.btn_fix is fix
                assert scan.isEnabled() and not fix.isEnabled()
                assert page._health_panel.width() >= scan.minimumSizeHint().width()
                assert clicks == []
        scan.click()
        for card in cards:
            card.click()
        fix.click()
        assert clicks == ["scan", 0, 1, 2, 3]
        page.set_busy(True)
        assert not scan.isEnabled() and not fix.isEnabled()
    finally:
        page.close()
        i18n.set_language(previous_language)
        app.processEvents()


def test_dashboard_main_window_reaches_all_actions_at_effective_large_font(tmp_path, monkeypatch):
    """Measure the actual client viewport, not merely the layout indices."""
    import socket
    import subprocess
    from unittest.mock import Mock
    from PySide6.QtCore import QCoreApplication, QEvent, QPoint
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QMessageBox, QScrollArea
    from app import i18n_en, i18n_zh
    from app.ui import main_window as mw, state as st
    from core import platform_win as pw
    from core.settings import Settings

    app = QApplication.instance() or QApplication(["dashboard-main", "-platform", "offscreen"])
    previous_language = i18n.get_language()
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    monkeypatch.setattr(pw, "app_data_dir", lambda: str(tmp_path))
    monkeypatch.setattr(mw.HostsPage, "reload", lambda self: None)
    monkeypatch.setattr(mw.MainWindow, "_maybe_check_updates", lambda self: None)
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Yes)
    forbidden = Mock(side_effect=AssertionError("native/network/process forbidden"))
    for obj, attr in ((pw, "run_ps"), (pw, "run_ps_json"), (socket, "socket"),
                      (socket, "getaddrinfo"), (subprocess, "run"), (subprocess, "Popen")):
        monkeypatch.setattr(obj, attr, forbidden)
    prefs = Settings(str(tmp_path / "prefs.json"), {
        "auto_scan_on_start": False, "allow_network_probe": False, "check_updates": False,
    })
    def settle():
        app.processEvents()
        QTest.qWait(3)
        app.processEvents()

    def contained(scroll, control):
        viewport = scroll.viewport()
        top = control.mapTo(viewport, QPoint(0, 0))
        bottom = control.mapTo(viewport, QPoint(control.width() - 1, control.height() - 1))
        return (control.isVisible() and 0 < control.width() <= viewport.width()
                and 0 < control.height() <= viewport.height()
                and viewport.rect().contains(top) and viewport.rect().contains(bottom))

    def reaches(scroll, control):
        # Scroll the real page, then measure both corners inside the actual
        # viewport (hidden horizontal scrollbars are not enough).
        for _ in range(10):
            settle()
            scroll.ensureWidgetVisible(control, 0, 0)
            settle()
            if contained(scroll, control):
                return
        raise AssertionError(("dashboard control unreachable", control.accessibleName(),
                              control.size(), scroll.viewport().size()))

    def same_width_font_reflow(window, page, scroll):
        """Change a real button font without resizing the wide client."""
        window.resize(1600, 1100)
        settle()
        assert not page._stacked
        before = page._health_panel.width()
        viewport_width = scroll.viewport().width()
        fix = page.btn_fix
        style, height = fix.styleSheet(), QFontMetrics(fix.font()).height()
        try:
            seen = False
            for pixels in (28, 40, 52, 64, 76):
                fix.setStyleSheet(style + f"\nfont-size:{pixels}px;")
                for _ in range(5):
                    settle()
                required = max(292, page._health_panel.minimumSizeHint().width())
                if required <= before:
                    continue
                seen = True
                assert QFontMetrics(fix.font()).height() > height
                assert scroll.viewport().width() == viewport_width
                assert not page._stacked
                assert (page._health_panel.minimumWidth() ==
                        page._health_panel.maximumWidth() == required)
                assert page._health_panel.width() == required
                assert contained(scroll, fix)
                break
            assert seen, "effective font change did not increase the measured column minimum"
        finally:
            fix.setStyleSheet(style)
            for _ in range(5):
                settle()
        assert QFontMetrics(fix.font()).height() == height
        assert not page._stacked and scroll.viewport().width() == viewport_width
        assert page._health_panel.minimumWidth() == page._health_panel.maximumWidth() == before
        assert page._health_panel.width() == before

    try:
        for lang in ("zh", "en"):
            # Main controls are initialized from the language at construction;
            # a fresh actual window is vital to test real primary labels.
            i18n.set_language(lang)
            window = mw.MainWindow(st.AppState(settings=prefs), settings=prefs)
            page = window.dashboard
            scroll = page.findChild(QScrollArea)
            assert scroll is not None
            cards = [card for _, card in page._entry_cards]
            text_controls = (page.btn_scan, page.btn_fix, page.headline,
                             *(label for card in cards
                               for label in (card._title_label, card._description_label)))
            styles = tuple(w.styleSheet() for w in text_controls)
            try:
                window.show()
                window.switch_page(window.PAGE_OVERVIEW)
                settle()
                assert page.btn_scan.text() == i18n.t("btn.scan")
                assert page.btn_fix.text() == i18n.t("btn.one_click_fix")
                if lang == "en":
                    same_width_font_reflow(window, page, scroll)
                for large in (False, True):
                    for w, style in zip(text_controls, styles):
                        w.setStyleSheet(style)
                    settle()
                    heights = tuple(QFontMetrics(w.font()).height() for w in text_controls)
                    if large:
                        for w, style, height in zip(text_controls, styles, heights):
                            w.setStyleSheet(style + f"\nfont-size:{max(16, (height * 5 + 3) // 4)}px;")
                    window.resize(1440, 900)
                    settle()
                    wide = scroll.viewport().width()
                    window.resize(1080, 700)
                    settle()
                    if large:
                        assert all(QFontMetrics(w.font()).height() > h
                                   for w, h in zip(text_controls, heights))
                    assert 0 < scroll.viewport().width() < wide
                    assert scroll.horizontalScrollBar().maximum() == 0
                    assert scroll.verticalScrollBar().maximum() > 0
                    scroll.verticalScrollBar().setValue(0)
                    settle()
                    assert contained(scroll, page.btn_scan) and contained(scroll, page.btn_fix)
                    assert page.btn_scan.isEnabled() and not page.btn_fix.isEnabled()
                    for card in cards:
                        reaches(scroll, card)
                        assert card.accessibleName() and card.accessibleDescription()
                        for label in (card._title_label, card._description_label):
                            assert label.width() > 0 and label.height() > 0
                            if label.wordWrap():
                                assert label.height() >= label.heightForWidth(label.width()) > 0
                            else:
                                assert label.width() >= QFontMetrics(label.font()).horizontalAdvance(label.text())
                    reaches(scroll, page.btn_scan)
                    assert not window._runner.busy
            finally:
                for w, style in zip(text_controls, styles):
                    w.setStyleSheet(style)
                window.close()
                window.deleteLater()
                QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                settle()
        forbidden.assert_not_called()
    finally:
        i18n.set_language(previous_language)
        settle()
