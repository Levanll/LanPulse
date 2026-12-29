"""The environment time row is explicitly unverified, never a clock test."""
from __future__ import annotations

import ast
from pathlib import Path

from app import i18n_en, i18n_zh, sysutil
from core import i18n


class _ForbiddenBoundary:
    def __getattr__(self, name):
        raise AssertionError(f"unverified time row accessed system boundary {name}")


def test_time_row_neither_pass_nor_failure_and_no_clock_reference(monkeypatch):
    source = ast.parse(Path(sysutil.__file__).read_text(encoding="utf-8"))
    function = next(node for node in source.body
                    if isinstance(node, ast.FunctionDef) and node.name == "_check_system_time")
    # This row may construct its dataclass and translate fixed strings only.
    calls = [node.func.id for node in ast.walk(function) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Name)]
    assert sorted(calls) == ["EnvCheck", "t", "t"]
    assert not any(isinstance(node, ast.Attribute) for node in ast.walk(function))
    assert not hasattr(sysutil, "_NTDLL_PATH")
    for attr in ("os", "time", "pw", "ctypes"):
        monkeypatch.setattr(sysutil, attr, _ForbiddenBoundary())
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    before = i18n.get_language()
    try:
        for lang in ("en", "zh"):
            i18n.set_language(lang)
            row = sysutil._check_system_time()
            assert row.ok is None and row.severity == "unknown" and row.fix_hint == ""
            assert row.name == i18n.t("env.time.name")
            assert row.detail == i18n.t("env.time.unverified")
            assert "⟦" not in row.name + row.detail
            if lang == "en":
                assert "not independently verified" in row.detail
                assert "not a clock reference" in row.detail
                assert "arbitrary time" in row.detail and "bypass certificate" in row.detail
            else:
                assert "未独立验证" in row.detail and "不是校时基准" in row.detail
                assert "随意修改时间" in row.detail and "绕过证书校验" in row.detail
    finally:
        i18n.set_language(before)


def test_environment_checks_keep_existing_order_and_exact_seven_outcomes(monkeypatch):
    names = ("_check_os", "_check_admin", "_check_powershell", "_check_netsh",
             "_check_hosts_readable", "_check_hosts_writable", "_check_backup_disk")
    expected = [
        sysutil.EnvCheck(name=name, ok=(i % 2 == 0), detail=f"synthetic {i}",
                         severity="ok" if i % 2 == 0 else "warn",
                         fix_hint="" if i % 2 == 0 else f"synthetic hint {i}")
        for i, name in enumerate(names)
    ]
    order = []
    for name, row in zip(names, expected):
        def fake(name=name, row=row):
            order.append(name)
            return row
        monkeypatch.setattr(sysutil, name, fake)
    for attr in ("os", "time", "pw", "ctypes"):
        monkeypatch.setattr(sysutil, attr, _ForbiddenBoundary())
    result = sysutil.run_env_checks()
    assert tuple(order) == names
    assert len(result) == 8 and all(actual is row for actual, row in zip(result, expected))
    assert result[-1].ok is None and result[-1].severity == "unknown"
    assert result[-1].fix_hint == ""


def test_actual_environment_dialog_unknown_neutral_label_and_no_failure_hint():
    from PySide6.QtGui import QAccessible
    from PySide6.QtWidgets import QApplication, QLabel
    from app.ui.main_window import _EnvDialog
    from app.ui.theme import T

    app = QApplication.instance() or QApplication(["env-time", "-platform", "offscreen"])
    i18n.register_all({"zh": i18n_zh.CATALOG, "en": i18n_en.CATALOG})
    original = i18n.get_language()
    try:
        for lang in ("zh", "en"):
            i18n.set_language(lang)
            time_row = sysutil._check_system_time()
            rows = [time_row,
                    sysutil.EnvCheck("Synthetic unknown", None, "neutral detail",
                                     "unknown", "unexpected unknown hint"),
                    sysutil.EnvCheck("Synthetic failure", False, "failure detail",
                                     "warn", "expected failure hint")]
            dialog = _EnvDialog(rows)
            dialog.show()
            try:
                app.processEvents()
                labels = dialog.findChildren(QLabel)
                for row in rows:
                    [name] = [label for label in labels if label.text() == row.name]
                    layout = name.parentWidget().layout()
                    status = layout.itemAt(0).widget()
                    detail = layout.itemAt(2).widget()
                    expected = (i18n.t("common.unknown") if row.ok is None
                                else i18n.t("sev.warn"))
                    assert status.isVisible() and status.text() == expected
                    interface = QAccessible.queryAccessibleInterface(status)
                    assert interface.text(QAccessible.Text.Name) == expected
                    color = T.TEXT_FAINT if row.ok is None else T.WARN
                    assert status.styleSheet() == f"color:{color};"
                    assert detail.text() == row.detail
                all_text = [label.text() for label in labels]
                assert not any("unexpected unknown hint" in value for value in all_text)
                assert any("expected failure hint" in value for value in all_text)
            finally:
                dialog.close()
                dialog.deleteLater()
                app.processEvents()
    finally:
        i18n.set_language(original)
