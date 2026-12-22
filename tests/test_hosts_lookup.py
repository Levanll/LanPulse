"""Saved HOSTS snapshot lookup; synthetic rows and intercepted GUI operations only."""
from types import SimpleNamespace
from unittest.mock import Mock
import socket
import pytest
from core.hosts_lookup import AddressKind as K, HostMatch, lookup_saved_hosts, normalize_hosts_name


@pytest.mark.parametrize('value', ['', None, 'x..com', 'x.com..', 'x_foo', '-x', 'x-', 'https://x.com', 'x.com/path', 'x.com:80', 'x.com ', ' x.com', '例子.com', '127.0.0.1', '127.1', '0x7f.0x1', '0x7f000001', '::1', '[::1]', '1'])
def test_invalid_host(value):
    assert normalize_hosts_name(value) is None
    assert lookup_saved_hosts('127.0.0.1 host', value) is None


@pytest.mark.parametrize(('raw','expected'), [('HOST.','host'), ('FOO.LOCAL.','foo.local'), ('localhost','localhost'), ('x.123','x.123'), ('XN--FIQS8S.com','xn--fiqs8s.com')])
def test_valid_local_name(raw, expected):
    assert normalize_hosts_name(raw) == expected


def test_hostname_length_bounds():
    assert normalize_hosts_name('x' * 64) is None
    assert normalize_hosts_name('.'.join(['x' * 63] * 4)) is None
    limit = '.'.join(['x' * 63] * 3 + ['y' * 61])
    assert len(limit) == 253 and normalize_hosts_name(limit) == limit


def test_exact_strict_rows_and_categories():
    snapshot = '\ufeff# ignored host\r\n127.0.0.2\tHOST host. other-private\r::1 host\n0.0.0.0 host # comment\n:: host\n255.255.255.255 host\n169.254.1.2 host\nfe80::1 host\n::ffff:127.0.0.1 host\n10.0.0.1 host\n2001:db8::1 host\n10.0.0.2 sub.host host2 # host\nnot-an-ip host\n10.0.0.3 host..\n10.0.0.4 host invalid_\nfe80::1%3 host\n10.0.0.5 unrelated # host'
    answer = lookup_saved_hosts(snapshot, 'HOST.')
    assert answer.total == 10
    assert answer.rows == tuple(HostMatch(i, kind) for i, kind in enumerate((K.LOOPBACK,K.LOOPBACK,K.UNSPECIFIED,K.UNSPECIFIED,K.BROADCAST,K.LINK_LOCAL,K.LINK_LOCAL,K.MAPPED,K.IPV4,K.IPV6), 2))
    assert 'other-private' not in repr(answer) and '127.0.0.2' not in repr(answer)
    assert lookup_saved_hosts(snapshot, 'sub').total == 0


def test_count_is_not_capped():
    answer = lookup_saved_hosts('\n'.join(['10.0.0.1 host']*27), 'host')
    assert answer.total == 27 and len(answer.rows) == 20
    assert answer.rows[-1].line == 20
    assert lookup_saved_hosts('', 'host').total == 0


def test_hosts_page_saved_snapshot(monkeypatch):
    from PySide6.QtCore import QObject, Signal, Qt
    from PySide6.QtTest import QTest, QSignalSpy
    from PySide6.QtWidgets import QApplication
    from app import i18n_en, i18n_zh
    from app.ui.pages.hosts import HostsPage
    from core import i18n, platform_win as pw
    app = QApplication.instance() or QApplication(['hosts-test','-platform','offscreen'])
    i18n.register_all({'zh':i18n_zh.CATALOG,'en':i18n_en.CATALOG})
    for kind in K:
        assert 'hosts.lookup.kind.' + kind.value in i18n_en.CATALOG
        assert 'hosts.lookup.kind.' + kind.value in i18n_zh.CATALOG
    old = i18n.get_language()
    i18n.set_language('en')
    class State(QObject):
        report_changed = Signal(object)
    snapshot = '# fixture\n127.0.0.2 target PRIVATE-ALIAS\n:: target\n10.0.0.2 other'
    read = Mock(return_value=snapshot)
    monkeypatch.setattr(pw, 'read_text_file', read)
    prohibited = Mock(side_effect=AssertionError('no IO from lookup'))
    monkeypatch.setattr(pw, 'write_hosts_file', prohibited)
    monkeypatch.setattr(socket, 'getaddrinfo', prohibited)
    monkeypatch.setattr(socket, 'socket', prohibited)
    state = State()
    page = HostsPage(state)
    page.resize(1000,650); page.show(); app.processEvents()
    save = QSignalSpy(page.request_save_text); clean = QSignalSpy(page.request_clean); restore = QSignalSpy(page.request_restore)
    try:
        table_rows = page.table.rowCount(); clean_enabled = page.btn_clean.isEnabled()
        page.lookup_input.setText('TARGET.')
        assert page._lookup_result is None
        QTest.mouseClick(page.lookup_button, Qt.MouseButton.LeftButton)
        assert page._lookup_result.total == 2
        result = page.lookup_result_text.toPlainText()
        assert '127.0.0.2' not in result and 'PRIVATE-ALIAS' not in result
        assert i18n.t('hosts.lookup.kind.loopback') in result
        assert page.table.rowCount() == table_rows and page.btn_clean.isEnabled() == clean_enabled
        for lang in ('zh','en'):
            i18n.set_language(lang); page.retranslate()
            assert i18n.t('hosts.lookup.kind.loopback') in page.lookup_result_text.toPlainText()
        assert read.call_count == 1
        page.lookup_input.setText('https://target')
        page.lookup_button.click()
        assert page.lookup_result_text.toPlainText() == i18n.t('hosts.lookup.invalid')
        page.lookup_input.setText('other')
        assert page._lookup_result is None
        QTest.keyClick(page.lookup_input, Qt.Key.Key_Return)
        assert page._lookup_result.total == 1
        page.btn_edit.setChecked(True)
        assert not page.lookup_input.isEnabled() and page.lookup_input.text() == ''
        page.editor.setPlainText('10.0.0.1 draft')
        page.lookup_input.setText('draft'); page._run_lookup()
        assert page._lookup_result is None
        page.btn_edit.setChecked(False)
        page.lookup_input.setText('draft'); page.lookup_button.click()
        assert page._lookup_result.total == 0
        read.side_effect = OSError('fixture read error'); page.btn_reload.click()
        assert not page.lookup_input.isEnabled() and page._lookup_result is None
        assert page.lookup_result_text.toPlainText() == i18n.t('hosts.lookup.unavailable')
        read.side_effect = None; read.return_value = ''; page.btn_reload.click()
        page.lookup_input.setText('target'); page.lookup_button.click()
        assert page._lookup_result.total == 0
        page.begin_lookup_mutation()
        assert not page.lookup_input.isEnabled() and page._lookup_result is None
        read.return_value = snapshot; page.btn_reload.click()
        assert not page.lookup_input.isEnabled()
        page.finish_lookup_mutation()
        assert not page.lookup_input.isEnabled()
        page.btn_reload.click(); page.lookup_input.setText('target'); page.lookup_button.click()
        assert page._lookup_result.total == 2
        assert read.call_count == 5
        assert save.count() == clean.count() == restore.count() == 0
        prohibited.assert_not_called()
    finally:
        page.close(); page.deleteLater(); i18n.set_language(old); app.processEvents()


@pytest.mark.parametrize('kind,completion', [
    ('clean','done'), ('restore','failed'), ('clean','cancelled'),
    ('clean','refused'), ('rollback','done'), ('rollback','refused'),
    ('save','done'), ('save','failed'), ('dryrun','done'), ('unrelated','done'),
])
def test_main_window_snapshot_invalidation(tmp_path, monkeypatch, kind, completion):
    from PySide6.QtWidgets import QApplication, QMessageBox
    from app.ui import main_window as mw, state as state_mod
    from core import platform_win as pw
    from core.settings import Settings
    app = QApplication.instance() or QApplication(['hosts-main-test','-platform','offscreen'])
    monkeypatch.setattr(pw, 'app_data_dir', lambda: str(tmp_path))
    monkeypatch.setattr(pw, 'computer_name', lambda: 'EXAMPLE-PC')
    monkeypatch.setattr(mw.MainWindow, '_maybe_check_updates', lambda self: None)
    monkeypatch.setattr(mw, 'write_audit', Mock())
    monkeypatch.setattr(QMessageBox, 'critical', Mock())
    monkeypatch.setattr(QMessageBox, 'exec', lambda self: QMessageBox.StandardButton.Yes)
    forbidden = Mock(side_effect=AssertionError('unexpected native IO'))
    monkeypatch.setattr(pw, 'run_cmd', forbidden)
    monkeypatch.setattr(pw, 'write_hosts_file', forbidden)
    monkeypatch.setattr(pw, 'collect_adapters', forbidden)
    read = Mock(return_value='# fixture\n0.0.0.0 target' if kind in ('clean','dryrun') else '127.0.0.2 target')
    monkeypatch.setattr(pw, 'read_text_file', read)
    settings = Settings(str(tmp_path/'prefs.json'), {'auto_scan_on_start':False,
                       'allow_network_probe':False,'check_updates':False})
    state = state_mod.AppState(settings=settings)
    monkeypatch.setattr(state, 'create_context', Mock(return_value=SimpleNamespace()))
    window = mw.MainWindow(state, settings=settings, elevated=True)
    page = window.hosts_page
    run = Mock(return_value=(completion != 'refused'))
    monkeypatch.setattr(window._runner, 'run', run)
    monkeypatch.setattr(window, '_render_repair_report', Mock())
    monkeypatch.setattr(window, '_render_rollback', Mock())
    window.show(); window.switch_page(window.PAGE_HOSTS); app.processEvents()
    try:
        page.lookup_input.setText('target'); page.lookup_button.click()
        assert page._lookup_result.total == 1
        if kind == 'rollback':
            window._do_rollback('synthetic session', '0'*64)
        elif kind == 'save':
            window._save_hosts_text('# synthetic changed')
        else:
            aid = {'clean':'hosts.clean_bad_lines', 'restore':'hosts.restore_default',
                   'dryrun':'hosts.clean_bad_lines', 'unrelated':'dns.flush_cache'}[kind]
            params = {aid:{'reviewed_sha256':page.reviewed_cleanup()[0]}} if kind in ('clean','dryrun') else None
            assert window._do_execute([aid], dry_run=kind=='dryrun', params=params) is (completion!='refused')
        run.assert_called_once()
        changes = kind not in ('dryrun', 'unrelated')
        if changes:
            assert not page.lookup_input.isEnabled() and page._lookup_result is None
            assert page._lookup_mutating is (completion != 'refused')
            if completion != 'refused':
                # Explicit reload during an in-flight mutation must not establish freshness.
                page.reload()
                assert not page.lookup_input.isEnabled()
        else:
            assert page.lookup_input.isEnabled() and page._lookup_result.total == 1
        if completion == 'done':
            if kind == 'save':
                read.return_value = '::1 newtarget'
                window._on_task_done({'session':SimpleNamespace(session_id='fixture'),
                                      'result':SimpleNamespace(state=mw.ActionState.APPLIED)})
            else:
                window._on_task_done(object())
        elif completion == 'failed':
            window._on_task_failed('synthetic failure')
        elif completion == 'cancelled':
            window._on_task_cancelled()
        assert not page._lookup_mutating and window._pending_kind == ''
        if kind == 'save' and completion == 'done':
            assert page.lookup_input.isEnabled()
            page.lookup_input.setText('newtarget'); page.lookup_button.click()
            assert page._lookup_result.total == 1
        elif changes:
            assert not page.lookup_input.isEnabled() and page._lookup_result is None
            page.reload(); page.lookup_input.setText('target'); page.lookup_button.click()
            assert page._lookup_result.total == 1
        else:
            assert page.lookup_input.isEnabled() and page._lookup_result.total == 1
        forbidden.assert_not_called()
    finally:
        window._runner.busy = False
        window._closing = False
        window.close(); window.deleteLater(); app.processEvents()
