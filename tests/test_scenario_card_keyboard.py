"""Exercise Qt scene navigation without an application or network handler."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication

from app.ui.pages.scenario import ScenarioPage
from app.ui.theme import QSS
from core import i18n


def test_scenario_cards_are_reachable_and_only_deliberate_activation_emits():
    app = QApplication.instance() or QApplication(["scenario-keyboard", "-platform", "offscreen"])
    previous = i18n.get_language()
    page = None
    try:
        i18n.set_language("en")
        page = ScenarioPage(object())
        page.setStyleSheet(QSS)
        page.resize(1100, 760)
        page.show()
        app.processEvents()
        first, second = page._cards[:2]
        spy = QSignalSpy(page.scenario_chosen)
        page.btn_all.setFocus()
        for _ in range(12):
            QTest.keyClick(app.focusWidget(), Qt.Key.Key_Tab)
            if first.hasFocus():
                break
        assert first.hasFocus()
        assert spy.count() == 0
        QTest.keyClick(first, Qt.Key.Key_Return)
        QTest.keyClick(first, Qt.Key.Key_Enter)
        assert spy.count() == 0
        QTest.keyClick(first, Qt.Key.Key_Space)
        assert spy.count() == 1 and spy.at(0) == [first.scenario.scenario_id]
        QTest.keyClick(first, Qt.Key.Key_Tab)
        assert second.hasFocus()
        QTest.keyClick(second, Qt.Key.Key_Space)
        assert spy.count() == 2 and spy.at(1) == [second.scenario.scenario_id]
        assert QAccessible.queryAccessibleInterface(second).role() == QAccessible.Role.Button

        for lang in ("zh", "en"):
            i18n.set_language(lang)
            page.retranslate()
            assert second.accessibleName() == i18n.t(second.scenario.name_key)
            assert second.accessibleDescription() == i18n.t(second.scenario.desc_key)
            assert spy.count() == 2

        position = second.title.mapTo(second, second.title.rect().center())
        QTest.mouseClick(second, Qt.MouseButton.RightButton, pos=position)
        assert spy.count() == 2
        QTest.mouseClick(second, Qt.MouseButton.LeftButton, pos=position)
        assert spy.count() == 3 and spy.at(2) == [second.scenario.scenario_id]
        second.setEnabled(False)
        QTest.keyClick(second, Qt.Key.Key_Space)
        QTest.mouseClick(second, Qt.MouseButton.LeftButton, pos=position)
        assert spy.count() == 3
    finally:
        i18n.set_language(previous)
        if page is not None:
            page.close()
            page.deleteLater()
        app.processEvents()
