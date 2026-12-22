"""HOSTS cleanup safety: purely synthetic data and a fake writer on temp files."""
from pathlib import Path
import hashlib
from types import SimpleNamespace
from unittest.mock import Mock
import pytest

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw
from core.backup import BackupStore
from core.checks.hosts_check import HostsCheck, parse_hosts
from core.hosts_cleanup import plan_cleanup
from core.models import ActionState, CheckResult, DiagnosticReport, Severity
from core.repair.hosts_actions import HostsCleanBadLinesAction
from core.repair.rollback import rollback_item
from core.rootcause import Analysis, RootCause, analyze, suggested_repair_actions

ID = 'hosts.clean_bad_lines'


def test_cleanup_plan_exact_bytes_and_bom():
    original = '\ufeff192.0.2.1 github.com\r\n# 保留\n\r\n192.0.2.2 internal.lan\n0.0.0.0 blocked.test\r\n127.0.0.1 localhost'
    expected = '\ufeff# 保留\n\r\n192.0.2.2 internal.lan\n127.0.0.1 localhost'
    plan = plan_cleanup(original)
    assert plan.state == 'ready' and plan.line_numbers == (1, 5)
    assert plan.output.encode('utf-8') == expected.encode('utf-8')
    assert not parse_hosts(plan.output).suspicious
    assert plan_cleanup('# comment\r\n192.0.2.2 internal.lan').state == 'nothing'
    assert plan_cleanup('\ufeff0.0.0.0 blocked.test\n# keep').reason == 'legacy_review'


def test_cleanup_plan_refuses_collateral_legacy_and_uncertain_input():
    blocked = [
        ('192.0.2.1 github.com unrelated.lan', 'collateral'),
        ('0.0.0.0 blocked.test second.test', 'collateral'),
        ('0.0.0.0 blocked.test # keep this comment', 'collateral'),
        ('0.0.0.0 blocked.test #', 'collateral'),
        ('192.0.2.1 api.microsoft.com', 'legacy_review'),
        ('192.0.2.1 GITHUB.COM.', 'legacy_review'),
        ('0.0.0.0 github.com..', 'format'),
        ('0.0.0.0 0x7f000001', 'format'),
        ('0.0.0.0 127.0.0.1', 'format'),
        ('0.0.0.0 127.1', 'format'),
        ('0.0.0.0 2130706433', 'format'),
        ('0.0.0.0 bad_name', 'format'),
        ('0.0.0.0 blocked.test\x00', 'format'),
        ('0.0.0.0 blocked.test\u2028# note', 'format'),
        ('0.0.0.0 blocked.test\r# note', 'format'),
        ('\ufeff\ufeff0.0.0.0 blocked.test', 'format'),
        ('0.0.0.0 blocked.test\n# ' + b'\xff'.decode('utf-8','surrogateescape'), 'format'),
        ('0.0.0.0 blocked.test\n# ' + b'\xff\xfeX\x00'.decode('utf-8','surrogateescape'), 'format'),
        ('fe80::1%3 github.com', 'format'),
    ]
    for line, reason in blocked:
        plan = plan_cleanup('# keep\n0.0.0.0 safe-candidate.test\n' + line)
        assert (plan.state, plan.reason, plan.line_numbers, plan.output) == ('blocked', reason, (), None), line
    assert plan_cleanup('0.0.0.0 blocked.test').reason == 'empty'
    assert plan_cleanup('\ufeff192.0.2.1 github.com').reason == 'empty'
    assert plan_cleanup('# keep\n0.0.0.0 blocked.test\n0.0.0.0 blocked.test').line_numbers == (2,3)


def test_canonical_display_and_guarded_suggestions():
    from app.ui.pages.hosts import classify_hosts
    text = ('# keep\n192.0.2.1 api.microsoft.com unrelated.lan\n'
            '255.255.255.255 broadcast.test\n127.0.0.1 localhost6\n'
            'invalid-ip github.com\n192.0.2.1 GITHUB.COM.\n')
    entries = parse_hosts(text).entries
    shown = classify_hosts(text)
    assert [(r['line'],r['ip'],r['domains'],r['risk']) for r in shown] == [(e.line_no,e.ip,e.hostnames,e.kind) for e in entries]
    assert [r['risk'] for r in shown] == ['hijacked','normal','normal','hijacked']
    check = HostsCheck().run(SimpleNamespace(hosts_text=text))
    assert check.severity is Severity.CRITICAL and check.evidence['cleanup_eligible'] is False
    assert ID not in check.action_ids
    assert ID not in analyze([check]).actions()
    assert ID not in suggested_repair_actions(DiagnosticReport(results=[check]))
    safe = HostsCheck().run(SimpleNamespace(hosts_text='# keep\n192.0.2.1 github.com'))
    assert safe.severity is Severity.CRITICAL and safe.evidence['cleanup_eligible'] is True
    assert safe.action_ids == [ID]
    assert analyze([safe]).actions() == [ID]
    assert suggested_repair_actions(DiagnosticReport(results=[safe])) == [ID]
    for value in (None, 1, 'true', False):
        old = CheckResult(check_id='hosts', title='hosts', category='test', severity=Severity.CRITICAL,
                          evidence={'hijacked':[{}], 'cleanup_eligible':value}, action_ids=[ID])
        assert analyze([old]).actions() == []
        assert suggested_repair_actions(DiagnosticReport(results=[old])) == []
    legacy = CheckResult(check_id='hosts', title='hosts', category='test', severity=Severity.CRITICAL,
                         evidence={'hijacked':[{}]}, action_ids=[ID])
    assert analyze([legacy]).actions() == []
    assert suggested_repair_actions(DiagnosticReport(results=[legacy])) == []
    dns = CheckResult(check_id='dns_resolve', title='DNS', category='test', severity=Severity.CRITICAL,
                      evidence={'hijacked': [{}]}, action_ids=[ID, 'dns.flush_cache'])
    assert suggested_repair_actions(DiagnosticReport(results=[dns])) == ['dns.flush_cache']
    assert ID not in analyze([dns]).actions()
    assert ID not in suggested_repair_actions(DiagnosticReport(results=[legacy, safe]))
    assert ID not in analyze([legacy, safe]).actions()
    assert Analysis(root_causes=[RootCause('legacy','t','i','a',action_ids=[ID])]).actions() == []
    safe.action_ids = []
    assert analyze([safe]).actions() == []


def _temp_store(tmp_path, monkeypatch, raw):
    target = tmp_path / 'synthetic-hosts'
    target.write_bytes(raw)
    monkeypatch.setattr(pw, 'HOSTS_PATH', str(target))
    monkeypatch.setattr(pw, 'computer_name', lambda:'synthetic')
    monkeypatch.setattr(pw, 'is_elevated', lambda:True)
    def write(path,text):
        assert Path(path)==target
        target.write_bytes(text.encode('utf-8',errors='surrogateescape'))
    writer = Mock(side_effect=write)
    monkeypatch.setattr(pw, 'write_hosts_file', writer)
    store = BackupStore(root=str(tmp_path/'backups'))
    session = store.begin(kind='synthetic')
    return target,writer,store,session


def test_cleanup_backup_apply_verify_and_existing_rollback(tmp_path, monkeypatch):
    raw = '\ufeff192.0.2.1 github.com\r\n# 保留\n192.0.2.2 internal.lan'.encode('utf-8')
    expected = '\ufeff# 保留\n192.0.2.2 internal.lan'.encode('utf-8')
    target,writer,store,session = _temp_store(tmp_path,monkeypatch,raw)
    action = HostsCleanBadLinesAction(hashlib.sha256(raw).hexdigest())
    assert action.backup(store,session,None)==['hosts']
    assert target.read_bytes()==raw and writer.call_count==0
    assert action.apply(None).state is ActionState.APPLIED
    assert target.read_bytes()==expected and writer.call_count==1
    assert action.verify(None)[0]
    target.write_bytes(expected+b'\n# changed')
    assert not action.verify(None)[0]
    target.write_bytes(expected)
    item=session.items[0]
    rolled=rollback_item(store,session,None,item,elevated=True)
    assert rolled.state is ActionState.ROLLED_BACK and target.read_bytes()==raw
    snapshot=Path(store.snapshot_path(session,item.file_name,'files'))
    snapshot.write_bytes(b'tampered')
    before=writer.call_count
    assert rollback_item(store,session,None,item,elevated=True).state is ActionState.ROLLBACK_FAILED
    assert writer.call_count==before and target.read_bytes()==raw


def test_cleanup_rejects_unsafe_no_backup_and_stale_live(tmp_path, monkeypatch):
    bad=b'# keep\n192.0.2.1 github.com unrelated.lan # keep alias'
    target,writer,store,session=_temp_store(tmp_path,monkeypatch,bad)
    action=HostsCleanBadLinesAction()
    with pytest.raises(ValueError): action.backup(store,session,None)
    assert not session.items and target.read_bytes()==bad
    with pytest.raises(RuntimeError): action.apply(None)
    writer.assert_not_called()
    good=b'# keep\n192.0.2.1 github.com'
    target.write_bytes(good)
    action = HostsCleanBadLinesAction(hashlib.sha256(good).hexdigest())
    action.backup(store,session,None)
    item=session.items[0]
    snapshot=Path(store.snapshot_path(session,item.file_name,'files'))
    snapshot.write_bytes(b'tampered')
    with pytest.raises(RuntimeError): action.apply(None)
    writer.assert_not_called()
    snapshot.write_bytes(good)
    previous=item.payload['sha256']
    item.payload['sha256']='0'*64; store.save(session)
    with pytest.raises(RuntimeError): action.apply(None)
    writer.assert_not_called()
    item.payload['sha256']=previous; store.save(session)
    changed=good+b'\n0.0.0.0 added.test'
    target.write_bytes(changed)
    with pytest.raises(RuntimeError): action.apply(None)
    writer.assert_not_called()
    assert target.read_bytes()==changed


def test_cleanup_backup_digest_mismatch_and_noop(tmp_path,monkeypatch):
    initial=b'# keep\n0.0.0.0 blocked.test'
    target,writer,store,session=_temp_store(tmp_path,monkeypatch,initial)
    capture=store.capture_file
    def tampered(*args,**kwargs):
        item=capture(*args,**kwargs)
        Path(store.snapshot_path(session,item.file_name,'files')).write_bytes(b'tampered')
        return item
    monkeypatch.setattr(store,'capture_file',tampered)
    action=HostsCleanBadLinesAction(hashlib.sha256(initial).hexdigest())
    with pytest.raises(RuntimeError): action.backup(store,session,None)
    with pytest.raises(RuntimeError): action.apply(None)
    writer.assert_not_called()
    assert target.read_bytes()==initial
    monkeypatch.setattr(store,'capture_file',capture)
    target.write_bytes(b'# only comment')
    session=store.begin(kind='noop')
    action=HostsCleanBadLinesAction()
    action.backup(store,session,None)
    assert action.apply(None).state is ActionState.SKIPPED
    assert not action.verify(None)[0]
    writer.assert_not_called()


def test_cleanup_refuses_late_target_change(tmp_path,monkeypatch):
    from core.repair import hosts_actions
    original=b'# keep\n0.0.0.0 block.test'
    target,writer,store,session=_temp_store(tmp_path,monkeypatch,original)
    action=HostsCleanBadLinesAction(hashlib.sha256(original).hexdigest()); action.backup(store,session,None)
    read=Mock(side_effect=[original,original+b'\n# new edit'])
    monkeypatch.setattr(hosts_actions,'_cleanup_target_bytes',read)
    with pytest.raises(RuntimeError): action.apply(None)
    writer.assert_not_called()
    assert read.call_count == 2 and target.read_bytes()==original


def test_qt_cleanup_button_matches_plan_and_never_writes(monkeypatch):
    from PySide6.QtCore import QObject,Signal,Qt
    from PySide6.QtTest import QSignalSpy,QTest
    from PySide6.QtWidgets import QApplication
    from app.ui.pages.hosts import HostsPage
    from app.ui.pages.repair import RepairPage
    from core.action_ids import ACTIONS
    class State(QObject):
        report_changed = Signal(object)
    app=QApplication.instance() or QApplication(['hosts-cleanup','-platform','offscreen'])
    i18n.register_all({'en':i18n_en.CATALOG,'zh':i18n_zh.CATALOG})
    original=i18n.get_language()
    content={'text':'# keep\n192.0.2.1 api.microsoft.com'}
    reader=Mock(side_effect=lambda _path:content['text'])
    monkeypatch.setattr(pw,'read_text_file',reader)
    writer=Mock(side_effect=AssertionError('unexpected write'))
    monkeypatch.setattr(pw,'write_hosts_file',writer)
    page=None
    try:
        state=State(); page=HostsPage(state)
        page.resize(1100,700); page.show(); app.processEvents()
        spy=QSignalSpy(page.request_clean)
        assert not page.btn_clean.isEnabled()
        assert page._records[0]['risk']=='hijacked'
        QTest.mouseClick(page.btn_clean,Qt.MouseButton.LeftButton)
        assert spy.count()==0
        content['text']='# keep\n192.0.2.1 github.com'
        page.reload()
        assert page.btn_clean.isEnabled()
        for lang in ('zh','en'):
            i18n.set_language(lang); page.retranslate(); app.processEvents()
            assert page.btn_clean.text()==i18n.t('hosts.cleanup.ready',n=1)
            assert i18n.t('hosts.cleanup.eligible_row') in page.table.item(0,3).text()
        QTest.mouseClick(page.btn_clean,Qt.MouseButton.LeftButton)
        assert spy.count()==1
        page.btn_edit.setChecked(True); assert not page.btn_clean.isEnabled()
        page.btn_edit.setChecked(False); assert page.btn_clean.isEnabled()
        page.begin_lookup_mutation(); assert not page.btn_clean.isEnabled()
        assert i18n.t('hosts.cleanup.eligible_row') not in page.table.item(0,3).text()
        page.reload(); assert not page.btn_clean.isEnabled()
        page.finish_lookup_mutation(); assert not page.btn_clean.isEnabled()
        page.reload(); assert page.btn_clean.isEnabled()
        reader.side_effect=OSError('synthetic denied')
        page.reload(); assert not page.btn_clean.isEnabled()
        writer.assert_not_called()
        assert not ACTIONS[ID].default_selected
        rows={aid:SimpleNamespace(meta=ACTIONS[aid],set_selected=Mock()) for aid in (ID,'dns.flush_cache')}
        fake=SimpleNamespace(_receipt_only=False,_rows=rows,_refresh_info=Mock())
        RepairPage._select_safe(fake)
        rows[ID].set_selected.assert_called_once_with(False)
        rows['dns.flush_cache'].set_selected.assert_called_once_with(True)
    finally:
        if page is not None:
            page.close(); page.deleteLater()
        i18n.set_language(original); app.processEvents()


def test_reviewed_digest_required_and_conflicting_plan_aborts(tmp_path,monkeypatch):
    from core.repair.engine import RepairEngine, RepairPlan
    original=b'# keep\n0.0.0.0 block.test'
    target,writer,store,session=_temp_store(tmp_path,monkeypatch,original)
    with pytest.raises(ValueError): HostsCleanBadLinesAction().backup(store,session,None)
    assert not session.items
    reviewed = hashlib.sha256(original).hexdigest()
    target.write_bytes(b'# keep\n0.0.0.0 new.test')
    with pytest.raises(RuntimeError): HostsCleanBadLinesAction(reviewed).backup(store,session,None)
    assert not session.items
    plan=RepairPlan(action_ids=[ID,'hosts.restore_default'],params={ID:{'reviewed_sha256':reviewed}})
    assert reviewed not in str(plan.to_dict())
    engine=RepairEngine(store=store)
    with pytest.raises(ValueError): engine.plan(plan.action_ids,None)
    report=engine.execute(plan,None)
    assert report.aborted and not report.session_id and not report.results
    writer.assert_not_called()


def test_cleanup_rejects_hardlinks_and_wrong_manifest_owner(tmp_path,monkeypatch):
    import os
    raw=b'# keep\n0.0.0.0 block.test'
    target,writer,store,session=_temp_store(tmp_path,monkeypatch,raw)
    action=HostsCleanBadLinesAction(hashlib.sha256(raw).hexdigest())
    other=tmp_path/'linked-fixture'
    os.link(target,other)
    with pytest.raises(ValueError): action.backup(store,session,None)
    assert not session.items
    other.unlink()
    action.backup(store,session,None)
    item=session.items[0]
    item.action_id='hosts.restore_default'; store.save(session)
    with pytest.raises(RuntimeError): action.apply(None)
    item.action_id=ID; store.save(session)
    snapshot=Path(store.snapshot_path(session,item.file_name,'files'))
    os.link(snapshot,other)
    with pytest.raises(ValueError): action.apply(None)
    writer.assert_not_called()
    other.unlink()
    assert target.read_bytes()==raw


def test_qt_confirm_binds_saved_snapshot_and_no_bulk_report_route(tmp_path,monkeypatch):
    from PySide6.QtWidgets import QApplication
    from app.ui import main_window as mw, state as state_mod
    from core.settings import Settings
    app=QApplication.instance() or QApplication(['hosts-review','-platform','offscreen'])
    monkeypatch.setattr(pw,'app_data_dir',lambda:str(tmp_path))
    monkeypatch.setattr(pw,'computer_name',lambda:'EXAMPLE-PC')
    monkeypatch.setattr(mw.MainWindow,'_maybe_check_updates',lambda self:None)
    forbidden=Mock(side_effect=AssertionError('unexpected native IO'))
    monkeypatch.setattr(pw,'run_cmd',forbidden); monkeypatch.setattr(pw,'write_hosts_file',forbidden)
    monkeypatch.setattr(pw,'collect_adapters',forbidden)
    content={'text':'# keep\r\n0.0.0.0 first.test'}
    reader=Mock(side_effect=lambda _path:content['text'])
    monkeypatch.setattr(pw,'read_text_file',reader)
    prefs=Settings(str(tmp_path/'prefs.json'),{'auto_scan_on_start':False,'allow_network_probe':False,'check_updates':False})
    state=state_mod.AppState(settings=prefs)
    monkeypatch.setattr(state,'create_context',Mock(return_value=SimpleNamespace()))
    window=mw.MainWindow(state,settings=prefs,elevated=True)
    page=window.hosts_page
    run=Mock(return_value=False)
    monkeypatch.setattr(window._runner,'run',run)
    window.show();window.switch_page(window.PAGE_HOSTS);app.processEvents()
    try:
        seen=[]
        def change_during_confirm(*args,**kwargs):
            seen.append(kwargs['detail_note'])
            content['text']='# keep\r\n0.0.0.0 second.test'; page.reload()
            return True
        monkeypatch.setattr(mw,'confirm_repair_actions',change_during_confirm)
        page.btn_clean.click(); assert len(seen)==1 and not run.called
        assert '2' in seen[0]
        assert page.reviewed_cleanup()[0]==hashlib.sha256(content['text'].encode()).hexdigest()
        # Unbound generic repair and report suggestions cannot execute cleanup.
        safe=HostsCheck().run(SimpleNamespace(hosts_text=content['text']))
        state.set_report(DiagnosticReport(results=[safe])); assert ID not in state.suggested_actions()
        assert not window._do_execute([ID]) and not run.called
        captured=[]
        def accept(*args,**kwargs):
            captured.append(kwargs['detail_note']);return True
        monkeypatch.setattr(mw,'confirm_repair_actions',accept)
        page.btn_clean.click()
        run.assert_called_once();assert captured
        assert run.call_args.kwargs['params']=={ID:{'reviewed_sha256':hashlib.sha256(content['text'].encode()).hexdigest()}}
        assert not page.btn_clean.isEnabled()  # refused runner also demands fresh Reload
        forbidden.assert_not_called()
    finally:
        window._runner.busy=False; window._closing=False
        window.close();window.deleteLater();app.processEvents()


def test_reader_and_context_preserve_exact_synthetic_bytes(tmp_path,monkeypatch):
    from PySide6.QtCore import QObject,Signal
    from PySide6.QtWidgets import QApplication
    from app.ui.pages.hosts import HostsPage
    from core.context import DiagnosticContext
    class State(QObject):
        report_changed=Signal(object)
    app=QApplication.instance() or QApplication(['hosts-exact-reader','-platform','offscreen'])
    target=tmp_path/'hosts-fixture'; monkeypatch.setattr(pw,'HOSTS_PATH',str(target))
    forbidden=Mock(side_effect=AssertionError('unexpected native IO'))
    monkeypatch.setattr(pw,'run_cmd',forbidden); monkeypatch.setattr(pw,'write_hosts_file',forbidden)
    original=b'\xef\xbb\xbf# keep\r\n0.0.0.0 target.test\n# tail'
    target.write_bytes(original)
    state=State();page=HostsPage(state)
    try:
        for raw,eligible in ((original,True),(b'# keep\r0.0.0.0 target.test',False),
                             (b'\xef\xbb\xbf\xef\xbb\xbf# keep\n0.0.0.0 target.test',False),
                             (b'# \xff\n0.0.0.0 target.test',False)):
            target.write_bytes(raw)
            ctx=DiagnosticContext(elevated=False,hostname='EXAMPLE',os_name='Windows',build=0,allow_probe=False)
            assert ctx.hosts_text.encode('utf-8',errors='surrogateescape')==raw
            result=HostsCheck().run(ctx)
            assert result.evidence['cleanup_eligible'] is eligible
            page.reload()
            assert page._raw.encode('utf-8',errors='surrogateescape')==raw
            assert bool(page.reviewed_cleanup()) is eligible
            assert page.btn_clean.isEnabled() is eligible
        forbidden.assert_not_called()
    finally:
        page.close();page.deleteLater();app.processEvents()
