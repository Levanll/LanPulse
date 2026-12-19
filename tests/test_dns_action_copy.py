"""Verify the DNS action label and hint through the Qt controls, offline."""
from PySide6.QtCore import QObject, Signal
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication

from app.ui.pages.dns import DNS_PLANS, DnsPage
from core import i18n


class _State(QObject):
    report_changed = Signal(object)
    report = None


def test_dns_action_copy_tracks_language_and_keeps_the_selected_plan():
    app = QApplication.instance() or QApplication(["dns-action-copy", "-platform", "offscreen"])
    old_language = i18n.get_language()
    page = None
    try:
        i18n.set_language("en")
        page = DnsPage(_State())
        spy = QSignalSpy(page.request_apply_plan)
        assert page.btn_apply.text() == "Apply selected plan"

        for index, plan in enumerate(DNS_PLANS):
            page._select_plan(plan["id"])
            for language in ("zh", "en"):
                i18n.set_language(language)
                page.retranslate()
                assert spy.count() == index
                if plan["servers"]:
                    assert page.btn_apply.text() == {
                        "zh": "应用所选方案", "en": "Apply selected plan",
                    }[language]
                    assert " / ".join(plan["servers"]) in page.plan_hint.text()
                    assert page.plan_hint.text().startswith({
                        "zh": "将把当前上网网卡", "en": "Change DNS on the current Internet adapter",
                    }[language])
                else:
                    assert page.btn_apply.text() == {
                        "zh": "恢复自动获取", "en": "Restore automatic DNS",
                    }[language]
                    assert page.plan_hint.text().startswith({
                        "zh": "将把 DNS 恢复为由 DHCP", "en": "Restore automatic DNS from DHCP",
                    }[language])

            # No actual change handler is connected; only observe the signal.
            page.btn_apply.click()
            assert spy.at(index) == [plan["id"], plan["servers"]]
        _check_keyboard_plan_choice(page, app)
    finally:
        i18n.set_language(old_language)
        if page is not None:
            page.close()
            page.deleteLater()
        app.processEvents()


def _check_keyboard_plan_choice(page, app):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QAccessible
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QRadioButton

    page._select_plan("ali_tencent")
    spy = QSignalSpy(page.request_apply_plan)
    page.resize(1024, 768)
    page.show()
    page.btn_apply.setFocus()
    app.processEvents()
    for _ in range(8):
        QTest.keyClick(app.focusWidget(), Qt.Key.Key_Tab)
        if isinstance(app.focusWidget(), QRadioButton):
            break
    assert isinstance(app.focusWidget(), QRadioButton)
    assert app.focusWidget() is page._plan_controls["ali_tencent"]
    assert app.focusWidget().isChecked()

    # Direction keys follow the visible 2-by-2 layout. Selecting is not applying.
    for key, expected in (
        (Qt.Key.Key_Right, "dns114"), (Qt.Key.Key_Down, "dhcp"),
        (Qt.Key.Key_Left, "overseas"), (Qt.Key.Key_Right, "dhcp"),
    ):
        QTest.keyClick(app.focusWidget(), key)
        assert page._selected_plan == expected
        assert app.focusWidget() is page._plan_controls[expected]
        assert [pid for pid, choice in page._plan_controls.items() if choice.isChecked()] == [expected]
        assert spy.count() == 0

    dhcp = page._plan_controls["dhcp"]
    accessible = QAccessible.queryAccessibleInterface(dhcp)
    assert accessible.role() == QAccessible.Role.RadioButton
    assert accessible.text(QAccessible.Text.Name) == "Automatic (router-assigned)"
    i18n.set_language("zh")
    page.retranslate()
    assert dhcp.isChecked() and app.focusWidget() is dhcp
    assert accessible.text(QAccessible.Text.Name) == "自动获取（路由器下发）"
    assert page.btn_apply.text() == "恢复自动获取"

    # The checked choice is the group's single tab stop in either direction.
    QTest.keyClick(dhcp, Qt.Key.Key_Tab)
    assert app.focusWidget() is page.btn_apply
    QTest.keyClick(page.btn_apply, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
    assert app.focusWidget() is dhcp
    QTest.keyClick(dhcp, Qt.Key.Key_Tab)
    assert app.focusWidget() is page.btn_apply and spy.count() == 0
    QTest.keyClick(page.btn_apply, Qt.Key.Key_Space)
    assert spy.count() == 1 and spy.at(0) == ["dhcp", []]

    card = page._plan_cards["dns114"]
    QTest.mouseClick(card, Qt.MouseButton.RightButton, pos=QPoint(2, 2))
    assert page._selected_plan == "dhcp"
    QTest.mouseClick(card, Qt.MouseButton.LeftButton, pos=QPoint(2, 2))
    assert page._selected_plan == "dns114" and page._plan_controls["dns114"].isChecked()
    assert spy.count() == 1
