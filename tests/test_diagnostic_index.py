"""Diagnostic index navigation tests. No actual provider, network or repair."""
from __future__ import annotations

import os
import re
import socket
import subprocess
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

from app import i18n_en, i18n_zh
from core import i18n, platform_win as pw
from app.ui.diagnostic_index_model import INDEX_IDS, QUERY_LIMIT, filter_entries, index_entries


def test_diagnostic_index_fixed_bilingual_literal_model():
    i18n.register_all({"en": i18n_en.CATALOG, "zh": i18n_zh.CATALOG})
    old = i18n.get_language()
    try:
        assert len(INDEX_IDS) == len(set(INDEX_IDS)) == 27
        assert INDEX_IDS[-1] == "dhcp_history"
        for language in ("en", "zh"):
            i18n.set_language(language)
            entries = index_entries()
            assert tuple(e.item_id for e in entries) == INDEX_IDS
            assert len({e.title for e in entries}) == len(entries)
            for entry in entries:
                assert entry.title and entry.description
                assert not entry.title.startswith(("diagnostic_index.","⟦"))
                assert not entry.description.startswith(("diagnostic_index.","⟦"))
                assert entry in filter_entries(entries, entry.title)
            assert filter_entries(entries, "") == entries
            assert filter_entries(entries, " \t　") == entries
            assert tuple(x.item_id for x in filter_entries(entries, "ＮＣＳＩ")) == ("ncsi",)
            for query in ("metered", "ＭＥＴＥＲＥＤ", "metered connection", "OneDrive", "store download",
                          "Windows Update", "background sync", "按流量计费", "流量限制", "后台同步", "商店下载", "系统更新"):
                assert tuple(x.item_id for x in filter_entries(entries, query)) == ("connection_cost",)
            assert filter_entries(entries, "metered printer offline") == ()
            for query in ("DoH", "ＤＯＨ", "DNS over HTTPS", "secure DNS", "encrypted DNS",
                          "browser DNS", "加密DNS", "安全DNS", "浏览器DNS"):
                assert tuple(x.item_id for x in filter_entries(entries, query)) == ("doh_correlation",)
            dns_matches=tuple(x.item_id for x in filter_entries(entries, "DNS"))
            assert all(key in dns_matches for key in ("dns_suffix","dns_policy","dns_cache","doh_correlation"))
            assert filter_entries(entries, "DoH printer offline") == ()
            for query in ("DHCP", "ＤＨＣＰ", "APIPA", "169.254", "unable to contact your DHCP server",
                          "valid IP configuration", "DHCP客户端", "无法获取IP地址", "无法联系DHCP服务器",
                          "无有效IP配置", "地址续租"):
                assert tuple(x.item_id for x in filter_entries(entries, query)) == ("dhcp_history",)
            assert all(x.item_id!="dhcp_history" for x in filter_entries(entries, "DNS"))
            assert all(x.item_id!="dhcp_history" for x in filter_entries(entries, "Internet"))
            assert filter_entries(entries, "DHCP printer offline") == ()
            assert tuple(x.item_id for x in filter_entries(entries, "WIFI")) == (
                "wifi_guide","wifi_saved","wlan_history","wlan_radio","wlan_phy","wlan_autoconfig")
            assert tuple(x.item_id for x in filter_entries(entries, "reconnect")) == ("wifi_saved","wlan_autoconfig")
            assert tuple(x.item_id for x in filter_entries(entries, "autoconfig")) == ("wlan_autoconfig",)
            assert tuple(x.item_id for x in filter_entries(entries, "remote TCP")) == ("remote_tcp",)
            assert tuple(x.item_id for x in filter_entries(entries, "DNS cache")) == ("dns_cache",)
            assert tuple(x.item_id for x in filter_entries(entries, "10048")) == ("bind_guide",)
            for query in ("10055","WSAENOBUFS","4227","4231","ephemeral","port exhaustion","端口耗尽","临时端口","１００５５"):
                assert tuple(x.item_id for x in filter_entries(entries, query)) == ("remote_tcp",)
            for query in ("rdp", "remote desktop", "3389", "远程桌面", "ＲＤＰ"):
                assert tuple(x.item_id for x in filter_entries(entries, query)) == ("remote_tcp",)
            for query in ("printer offline", "print queue", "IPP", "WSD", "打印机脱机", "打印队列", "ＩＰＰ"):
                assert tuple(x.item_id for x in filter_entries(entries, query)) == ("lan_route",)
            assert filter_entries(entries, ".*") == ()
            assert filter_entries(entries, "cmd.exe >") == ()
            assert filter_entries(entries, "x"*(QUERY_LIMIT+1)) == ()
            assert filter_entries(entries, None) == ()
            subset=filter_entries(entries,"port")
            assert tuple(e for e in entries if e in subset)==subset
    finally:
        i18n.set_language(old)


def _expected(page):
    # Independent exact widget references; never derive from dialog data.
    return (
        ("ncsi", page.ncsi_probe.hint, page.ncsi_probe.btn_read),
        ("connection_cost", page.connection_cost_hint, page.btn_connection_cost),
        ("profiles", page.network_profiles_hint, page.btn_network_profiles),
        ("wifi_guide", page.wifi_manual_guide, page.wifi_manual_guide),
        ("wifi_saved", page.wifi_saved_networks, page.wifi_saved_networks),
        ("wlan_history", page.wlan_history_hint, page.btn_wlan_history),
        ("wlan_radio", page.wlan_radio.hint, page.wlan_radio.entry_input),
        ("wlan_phy", page.wlan_phy.hint, page.wlan_phy.entry_input),
        ("wlan_autoconfig", page.wlan_autoconfig.hint, page.wlan_autoconfig.entry_input),
        ("counters", page.adapter_counter_hint, page.btn_adapter_counter),
        ("resume", page.resume_hint, page.btn_resume_baseline),
        ("proxy_env", page.proxy_env_hint, page.btn_proxy_env),
        ("wpad", page.wpad_config_hint, page.btn_wpad_config),
        ("dns_suffix", page.dns_suffix_hint, page.btn_dns_suffix),
        ("dns_policy", page.dns_policy_hint, page.btn_dns_policy),
        ("dns_cache", page.dns_cache.hint, page.dns_cache.entry_input),
        ("doh_correlation", page.doh_correlation_hint, page.btn_doh_correlation),
        ("lan_route", page.lan_route_hint, page.lan_route_input),
        ("neighbor", page.ipv4_neighbor.hint, page.ipv4_neighbor.entry_input),
        ("local_tcp", page.local_listener.hint, page.local_listener.port_input),
        ("local_udp", page.local_udp.hint, page.local_udp.port_input),
        ("remote_tcp", page.remote_tcp.hint, page.remote_tcp.entry_input),
        ("bind_guide", page.port_bind_guide.hint, page.port_bind_guide.btn_guide),
        ("mtu", page.mtu_store_hint, page.btn_mtu_store),
        ("wired", page.wired_rates_hint, page.btn_wired_rates),
        ("rsc", page.rsc_status.hint, page.rsc_status.btn_read),
        ("dhcp_history", page.dhcp_history_hint, page.btn_dhcp_history),
    )


def _forbid(monkeypatch):
    forbidden=Mock(side_effect=AssertionError("unexpected provider or network"))
    for owner,name in ((pw,"run_ps"),(pw,"run_ps_json"),(pw,"run_cmd"),(pw,"collect_adapters"),
                       (socket,"socket"),(socket,"getaddrinfo"),(subprocess,"Popen"),(subprocess,"run")):
        monkeypatch.setattr(owner,name,forbidden)
    monkeypatch.setattr(os, "startfile", forbidden, raising=False)
    return forbidden


def _app():
    from PySide6.QtWidgets import QApplication
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    return QApplication.instance() or QApplication(["diagnostic-index","-platform","offscreen"])


def _page(app,language,width=1080,scale=1.0):
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    i18n.set_language(language)
    sentinel=object()
    page=ScenarioPage(SimpleNamespace(report=sentinel))
    page.setStyleSheet(re.sub(r"font-size: ([0-9.]+)pt",
        lambda m:f"font-size: {float(m[1])*scale}pt",QSS))
    page.resize(width,700);page.show();page.activateWindow()
    app.setActiveWindow(page);app.processEvents()
    return page,sentinel


def _select(dialog,item_id):
    from PySide6.QtCore import Qt
    rows=[i for i in range(dialog.results.count())
          if dialog.results.item(i).data(Qt.ItemDataRole.UserRole)==item_id]
    assert len(rows)==1, item_id
    dialog.results.setCurrentRow(rows[0])
    assert dialog.results.currentItem().isSelected() and dialog.btn_go.isEnabled()
    assert dialog.description.text()==next(e.description for e in index_entries() if e.item_id==item_id)


def _modal(app,page,inspect,keyboard=False):
    from PySide6.QtCore import QTimer,Qt
    from PySide6.QtTest import QTest
    errors=[];seen=[]
    def check():
        dialog=page._diagnostic_index_dialog
        try:
            assert dialog is not None and dialog is app.activeModalWidget() and dialog.isVisible()
            # The offscreen plugin does not guarantee OS activation delivery.
            # Activate actual windows, not individual search/target controls.
            dialog.activateWindow();app.setActiveWindow(dialog);app.processEvents()
            assert dialog.isActiveWindow() and dialog is app.activeModalWidget()
            def restore_owner(_result):
                active=app.activeModalWidget()
                if page.isVisible() and not dialog.isVisible() and (active is None or active is dialog):
                    owner=page.window()
                    owner.activateWindow();app.setActiveWindow(owner)
            dialog.finished.connect(restore_owner)
            inspect(dialog);seen.append(True)
        except BaseException as exc:errors.append(exc)
        finally:
            if dialog is not None and dialog.isVisible():dialog.reject()
    owner=page.window();owner.activateWindow();app.setActiveWindow(owner);app.processEvents()
    timer=QTimer();timer.setSingleShot(True);timer.timeout.connect(check)
    timer.start(0)
    try:
        if keyboard:
            page.btn_jump_index.setFocus();QTest.keyClick(page.btn_jump_index,Qt.Key.Key_Space)
        else:
            page.btn_jump_index.click()
    finally:
        timer.stop();app.processEvents()
    if errors:raise errors[0]
    assert seen==[True]
    assert page._diagnostic_index_dialog is None and not page._diagnostic_index_opening


def _signals(page,expected):
    from PySide6.QtTest import QSignalSpy
    from PySide6.QtWidgets import QPushButton,QLineEdit,QPlainTextEdit,QComboBox
    spies=[]
    for name in dir(page):
        if name.endswith("_requested") or name=="scenario_chosen":
            signal=getattr(page,name)
            if hasattr(signal,"connect"):spies.append(QSignalSpy(signal))
    for _,_,target in expected:
        if isinstance(target,QPushButton):spies.append(QSignalSpy(target.clicked))
        elif isinstance(target,(QLineEdit,QPlainTextEdit)):spies.append(QSignalSpy(target.textChanged))
        elif isinstance(target,QComboBox):spies.append(QSignalSpy(target.currentIndexChanged))
    return spies


def _visible_target(page,target):
    scroll=page._scenario_scroll;viewport=scroll.viewport()
    assert target.isVisible()
    top=target.mapTo(viewport,target.rect().topLeft())
    bottom=target.mapTo(viewport,target.rect().bottomRight())
    assert viewport.rect().contains(top) and viewport.rect().contains(bottom)
    assert scroll.horizontalScrollBar().maximum()==0


def test_actual_diagnostic_index_all_targets_bilingual_navigation_only(monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy,QTest
    from app.ui.pages import port_exclusion_membership as membership
    from core.excluded_port_member_runner import ExclusionSnapshot
    from core import connection_cost as costs, doh_correlation as doh, dhcp_history as dhcp
    # Synthetic previous receipt; do not consult or mutate the provider/session.
    monkeypatch.setattr(membership,"session_blocked",lambda:False)
    app=_app();old=i18n.get_language();forbidden=_forbid(monkeypatch)
    monkeypatch.setattr(costs,"read_connection_cost",forbidden)
    monkeypatch.setattr(costs,"read_owned_connection_cost",forbidden)
    monkeypatch.setattr(doh,"read_doh_correlation",forbidden)
    monkeypatch.setattr(doh,"read_owned_doh_correlation",forbidden)
    monkeypatch.setattr(dhcp,"read_dhcp_history",forbidden)
    try:
        for language in ("en","zh"):
            page,sentinel=_page(app,language)
            try:
                expected=_expected(page)
                assert tuple(key for key,_,_ in expected)==INDEX_IDS
                targets=page._diagnostic_index_targets()
                assert tuple(targets)==INDEX_IDS
                assert all(targets[key][0] is hint and targets[key][1] is target
                           for key,hint,target in expected)
                page.lan_route_input.setText("192.168.1.70")
                page.local_listener.port_input.setPlainText("443")
                page.wlan_radio.entry_input.setPlainText("12345678-1234-1234-1234-123456789abc")
                original=(page.lan_route_input.text(),page.local_listener.port_input.toPlainText(),
                          page.wlan_radio.entry_input.toPlainText())
                panel=page.port_exclusion
                entry="45679"
                panel.entry_input.setPlainText(entry)
                owner=object();generation=panel._generation
                assert panel.begin(owner,entry,generation)
                prior=ExclusionSnapshot("not_listed")
                panel.finish(owner,prior)
                assert panel._snapshot is prior and panel._owner is None
                assert panel._state=="result" and panel.status.text()==i18n.t("port_exclusion_member.not_listed")
                cost_owner=object()
                cost_prior=costs.CostSnapshot("observed","fixed",(True,None,False,False))
                assert page.begin_connection_cost(cost_owner)
                page.finish_connection_cost(cost_owner,cost_prior)
                assert page._connection_cost is cost_prior and page._cost_owner is None
                cost_status=page.connection_cost_status.text()
                assert cost_status==i18n.t("connection_cost.result")
                doh_owner=object()
                doh_prior=doh.DohSnapshot("observed",catalog_rows=1,catalog_unique=1,
                    interface_rows=1,valid_address_occurrences=1,configured_unique=1,matched_auto_false=1)
                assert doh.valid_result(doh_prior) and page.begin_doh_correlation(doh_owner)
                page.finish_doh_correlation(doh_owner,doh_prior)
                assert page._doh_correlation is doh_prior and page._doh_owner is None
                doh_status=page.doh_correlation_status.text()
                assert doh_status==i18n.t("doh_correlation.result")
                dhcp_prior=dhcp.DhcpHistory("observed",((1,0,0),(0,2,0),(0,0,3)))
                assert dhcp.valid_result(dhcp_prior)
                page.finish_dhcp_history(dhcp_prior)
                assert page._dhcp_history is dhcp_prior and not page._dhcp_history_loading
                dhcp_status=page.dhcp_history_result.text()
                assert dhcp_status=="\n".join(dhcp.display_lines(dhcp_prior)) and page.dhcp_history_result.isVisible()
                spies=_signals(page,expected)
                spies.extend(QSignalSpy(button.clicked) for button in
                             (page.btn_cost_stop,page.btn_cost_details,page.btn_cost_clear,
                              page.btn_doh_stop,page.btn_doh_details,page.btn_doh_clear))
                spies.extend(QSignalSpy(signal) for signal in (panel.requested,panel.stop_requested,
                            panel.entry_input.textChanged,panel.btn_read.clicked,panel.btn_stop.clicked,
                            panel.btn_clear.clicked))
                assert page.btn_jump_index.accessibleName()==i18n.t("diagnostic_index.open")
                assert page.btn_jump_index.accessibleDescription()==i18n.t("diagnostic_index.open_description")
                for number,(key,hint,target) in enumerate(expected):
                    was_enabled=target.isEnabled()
                    keyboard=bool(number%2) or key=="bind_guide"
                    def inspect(dialog):
                        assert dialog.results.count()==len(INDEX_IDS) and not dialog.btn_go.isEnabled()
                        assert dialog.search.text()==""
                        if key=="connection_cost":
                            dialog.search.setText("OneDrive" if language=="en" else "按流量计费")
                            assert dialog.results.count()==1 and not dialog.btn_go.isEnabled()
                            assert dialog.results.item(0).data(Qt.ItemDataRole.UserRole)=="connection_cost"
                        if key=="doh_correlation":
                            dialog.search.setText("secure DNS" if language=="en" else "安全DNS")
                            assert dialog.results.count()==1 and not dialog.btn_go.isEnabled()
                            assert dialog.results.item(0).data(Qt.ItemDataRole.UserRole)=="doh_correlation"
                        if key=="dhcp_history":
                            dialog.search.setText("APIPA" if language=="en" else "无法获取IP地址")
                            assert dialog.results.count()==1 and not dialog.btn_go.isEnabled()
                            assert dialog.results.item(0).data(Qt.ItemDataRole.UserRole)=="dhcp_history"
                        if key=="bind_guide":
                            # Follow the two actual translated labels named in the WSL cue.
                            title=i18n.t("diagnostic_index.bind_guide.title")
                            cue=page.wsl_guest_hint.text()
                            assert page.btn_jump_index.accessibleName() in cue and title in cue
                            dialog.search.setText(title)
                            assert dialog.results.count()==1
                            assert dialog.results.item(0).text()==title
                            assert dialog.results.item(0).data(Qt.ItemDataRole.UserRole)=="bind_guide"
                            assert not dialog.btn_go.isEnabled()
                        if key=="lan_route":
                            dialog.search.setText("printer offline" if language=="en" else "打印机脱机")
                            assert dialog.results.count()==1 and not dialog.btn_go.isEnabled()
                            assert dialog.results.item(0).data(Qt.ItemDataRole.UserRole)=="lan_route"
                        if key=="remote_tcp":
                            dialog.search.setText("10055" if language=="en" else "端口耗尽")
                            assert dialog.results.count()==1 and not dialog.btn_go.isEnabled()
                            assert dialog.results.item(0).data(Qt.ItemDataRole.UserRole)=="remote_tcp"
                            dialog.search.setText("Remote Desktop" if language=="en" else "远程桌面")
                            assert dialog.results.count()==1 and not dialog.btn_go.isEnabled()
                            assert dialog.results.item(0).data(Qt.ItemDataRole.UserRole)=="remote_tcp"
                        _select(dialog,key)
                        if keyboard:
                            dialog.btn_go.setFocus();QTest.keyClick(dialog.btn_go,Qt.Key.Key_Space)
                        else:
                            QTest.mouseClick(dialog.btn_go,Qt.MouseButton.LeftButton)
                    _modal(app,page,inspect,keyboard=keyboard)
                    assert target.isEnabled()==was_enabled
                    assert (target if was_enabled else page.btn_jump_index).hasFocus(),key
                    _visible_target(page,target)
                    assert original==(page.lan_route_input.text(),page.local_listener.port_input.toPlainText(),
                                      page.wlan_radio.entry_input.toPlainText())
                    assert page.state.report is sentinel
                    assert panel.entry_input.toPlainText()==entry and panel._snapshot is prior
                    assert panel._generation==generation and panel._owner is None and panel._state=="result"
                    assert panel.status.text()==i18n.t("port_exclusion_member.not_listed")
                    assert page._connection_cost is cost_prior and page._cost_owner is None
                    assert page._cost_state=="result" and page.connection_cost_status.text()==cost_status
                    assert page._cost_dialog is None
                    assert page._doh_correlation is doh_prior and page._doh_owner is None
                    assert page._doh_state=="result" and page.doh_correlation_status.text()==doh_status
                    assert page._doh_dialog is None
                    assert page._dhcp_history is dhcp_prior and not page._dhcp_history_loading
                    assert page.dhcp_history_result.text()==dhcp_status and page.dhcp_history_result.isVisible()
                    assert all(spy.count()==0 for spy in spies)
                # The same curated target is still navigation-only if the
                # existing reader is owned and its Read button is disabled.
                busy_owner=object()
                assert page.begin_connection_cost(busy_owner)
                def busy_cost(dialog):
                    _select(dialog,"connection_cost");dialog.btn_go.click()
                _modal(app,page,busy_cost,keyboard=True)
                assert not page.btn_connection_cost.isEnabled() and page.btn_jump_index.hasFocus()
                _visible_target(page,page.btn_connection_cost)
                assert page._cost_owner is busy_owner and page._cost_state=="reading"
                assert page._connection_cost is None and page._cost_dialog is None
                assert page.connection_cost_status.text()==i18n.t("connection_cost.reading")
                assert page.state.report is sentinel and all(spy.count()==0 for spy in spies)
                page.finish_connection_cost(busy_owner,cost_prior)
                assert page._connection_cost is cost_prior and page._cost_owner is None
                doh_busy_owner=object()
                assert page.begin_doh_correlation(doh_busy_owner)
                def busy_doh(dialog):
                    _select(dialog,"doh_correlation");dialog.btn_go.click()
                for expected_state in ("reading","stopping"):
                    if expected_state=="stopping":
                        page.stop_doh_correlation(doh_busy_owner)
                    _modal(app,page,busy_doh,keyboard=True)
                    assert not page.btn_doh_correlation.isEnabled() and page.btn_jump_index.hasFocus()
                    _visible_target(page,page.btn_doh_correlation)
                    assert page._doh_owner is doh_busy_owner and page._doh_state==expected_state
                    assert page._doh_correlation is None and page._doh_dialog is None
                    assert page.doh_correlation_status.text()==i18n.t("doh_correlation."+expected_state)
                    assert page.state.report is sentinel and all(spy.count()==0 for spy in spies)
                page.finish_doh_correlation(doh_busy_owner,doh_prior)
                assert page._doh_correlation is None and page._doh_owner is None and page._doh_state=="cancelled"
                page.begin_dhcp_history()
                assert page._dhcp_history is None and page._dhcp_history_loading
                def go_dhcp(dialog):
                    _select(dialog,"dhcp_history");dialog.btn_go.click()
                _modal(app,page,go_dhcp,keyboard=True)
                assert not page.btn_dhcp_history.isEnabled() and page.btn_jump_index.hasFocus()
                _visible_target(page,page.btn_dhcp_history)
                assert page._dhcp_history is None and page._dhcp_history_loading
                assert page.dhcp_history_result.text()==i18n.t("dhcp_history.reading")
                assert page.state.report is sentinel and all(spy.count()==0 for spy in spies)
                page.finish_dhcp_history(None)
                assert page._dhcp_history is None and not page._dhcp_history_loading
                assert page.btn_dhcp_history.isEnabled() and not page.dhcp_history_result.isVisible()
                _modal(app,page,go_dhcp,keyboard=True)
                assert page.btn_dhcp_history.hasFocus()
                _visible_target(page,page.btn_dhcp_history)
                assert page._dhcp_history is None and not page._dhcp_history_loading
                assert not page.dhcp_history_result.isVisible()
                assert page.state.report is sentinel and all(spy.count()==0 for spy in spies)
                forbidden.assert_not_called()
            finally:
                page.close();page.deleteLater();app.processEvents()
    finally:i18n.set_language(old)


def test_actual_diagnostic_index_filter_keyboard_cancel_and_reset(monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    app=_app();old=i18n.get_language();forbidden=_forbid(monkeypatch)
    page,sentinel=_page(app,"en");original_jump=page._jump_index_to
    jumps=[]
    def jump(epoch,chosen,source,hint,target):
        jumps.append((source,hint,target));original_jump(epoch,chosen,source,hint,target)
    monkeypatch.setattr(page,"_jump_index_to",jump)
    spies=_signals(page,_expected(page))
    try:
        def no_match_then_cancel(dialog):
            assert dialog.search.hasFocus() and dialog.results.count()==27
            assert not dialog.btn_go.isEnabled() and dialog.results.currentItem() is None
            dialog.search.setText("wifi")
            assert dialog.results.count()==6 and not dialog.btn_go.isEnabled()
            assert tuple(dialog.results.item(i).data(Qt.ItemDataRole.UserRole) for i in range(dialog.results.count())) == (
                "wifi_guide","wifi_saved","wlan_history","wlan_radio","wlan_phy","wlan_autoconfig")
            _select(dialog,"wlan_radio")
            dialog.search.setText(".* cmd.exe")
            assert dialog.results.count()==0 and not dialog.btn_go.isEnabled()
            assert dialog.count.text()==i18n.t("diagnostic_index.no_results")
            dialog.search.setFocus();QTest.keyClick(dialog.search,Qt.Key.Key_Return)
            assert dialog.isVisible() and not jumps
            dialog.accept();assert dialog.isVisible() and not jumps
            QTest.keyClick(dialog.search,Qt.Key.Key_Escape)
        _modal(app,page,no_match_then_cancel,keyboard=True)
        assert not jumps
        def select_cancel(dialog):
            assert dialog.search.text()=="" and dialog.results.count()==27
            _select(dialog,"ncsi")
            dialog.btn_close.click()
        _modal(app,page,select_cancel);assert not jumps
        def keyboard_go(dialog):
            assert dialog.search.text()=="" and not dialog.btn_go.isEnabled()
            dialog.search.setText("ＮＣＳＩ")
            assert dialog.results.count()==1
            QTest.keyClick(dialog.search,Qt.Key.Key_Return)
            assert dialog.isVisible() and not jumps
            dialog.search.setFocus();QTest.keyClick(dialog.search,Qt.Key.Key_Tab);app.processEvents()
            assert dialog.results.hasFocus() or dialog.results.viewport().hasFocus()
            assert not dialog.btn_go.isEnabled()  # Focus alone is not selection.
            QTest.keyClick(dialog.results,Qt.Key.Key_Down);app.processEvents()
            assert dialog.results.currentItem().data(Qt.ItemDataRole.UserRole)=="ncsi"
            assert dialog.results.currentItem().isSelected() and dialog.btn_go.isEnabled()
            assert dialog.isVisible() and not jumps
            # Explicit Space on a current-but-unselected item selects only.
            dialog.results.clearSelection();assert not dialog.btn_go.isEnabled()
            QTest.keyClick(dialog.results,Qt.Key.Key_Space);app.processEvents()
            assert dialog.results.currentItem().isSelected() and dialog.btn_go.isEnabled()
            assert dialog.isVisible() and not jumps
            QTest.keyClick(dialog.results,Qt.Key.Key_Return)
            assert dialog.isVisible() and not jumps
            dialog.search.setFocus();QTest.keyClick(dialog.search,Qt.Key.Key_Return)
            assert dialog.isVisible() and not jumps and dialog.btn_go.isEnabled()
            dialog.results.setFocus();QTest.keyClick(dialog.results,Qt.Key.Key_Tab);app.processEvents()
            assert dialog.description_scroll.hasFocus()
            QTest.keyClick(dialog.description_scroll,Qt.Key.Key_Tab);app.processEvents()
            assert dialog.btn_go.hasFocus()
            QTest.keyClick(dialog.btn_go,Qt.Key.Key_Space)
        _modal(app,page,keyboard_go,keyboard=True)
        assert jumps==[(page.btn_jump_index,page.ncsi_probe.hint,page.ncsi_probe.btn_read)]
        assert page.ncsi_probe.btn_read.hasFocus()
        _visible_target(page,page.ncsi_probe.btn_read)
        assert page.state.report is sentinel and all(spy.count()==0 for spy in spies)
        forbidden.assert_not_called()
    finally:
        page.close();page.deleteLater();i18n.set_language(old);app.processEvents()


def test_actual_diagnostic_index_disabled_target_active_task_preserved(tmp_path,monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from PySide6.QtTest import QSignalSpy
    from app.ui import main_window as mw,state as st
    from core.settings import Settings
    from core import ncsi_probe_config as svc
    app=_app();old=i18n.get_language();i18n.set_language("zh");forbidden=_forbid(monkeypatch)
    monkeypatch.setattr(pw,"app_data_dir",lambda:str(tmp_path))
    monkeypatch.setattr(pw,"computer_name",lambda:"EXAMPLE-PC")
    monkeypatch.setattr(pw,"is_elevated",lambda:False)
    monkeypatch.setattr(mw.HostsPage,"reload",lambda self:None)
    monkeypatch.setattr(mw.MainWindow,"_maybe_check_updates",lambda self:None)
    monkeypatch.setattr(QMessageBox,"exec",lambda self:QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(svc,"_bind_getter",forbidden)
    monkeypatch.setattr(svc,"_SEALED",Event())
    audit=Mock();monkeypatch.setattr(mw,"write_audit",audit)
    prefs=Settings(str(tmp_path/"prefs.json"),{"auto_scan_on_start":False,"allow_network_probe":False,"check_updates":False})
    state=st.AppState(settings=prefs);window=mw.MainWindow(state,settings=prefs,elevated=False)
    window.show();window.switch_page(window.PAGE_SCENARIO);window.resize(1080,700);app.processEvents()
    page=window.scenario_page;panel=page.ncsi_probe
    entered,release=Event(),Event();calls=[]
    value=svc.NcsiProbeSnapshot("observed",("absent","explicit_one","explicit_zero"))
    def read(*,owner):
        calls.append(owner);entered.set();assert release.wait(8)
        return svc.NcsiProbeReadResult(owner,value)
    monkeypatch.setattr(mw,"read_owned_ncsi_probe_config",read)
    stop=QSignalSpy(panel.stop_requested);requests=QSignalSpy(panel.requested)
    cancelled=QSignalSpy(window._runner.cancelled)
    try:
        before_prefs=prefs.as_dict();before_audit=audit.call_count
        panel.btn_read.click();assert entered.wait(4) and window._runner.busy
        owner=window._ncsi_probe_owner
        assert owner is panel._owner is calls[0] and not panel.btn_read.isEnabled()
        def jump_disabled(dialog):
            _select(dialog,"ncsi");dialog.btn_go.click()
        _modal(app,page,jump_disabled)
        assert not panel.btn_read.isEnabled() and page.btn_jump_index.hasFocus()
        _visible_target(page,panel.btn_read)
        assert window._runner.busy and window._pending_kind=="ncsi_probe"
        assert owner is window._ncsi_probe_owner is panel._owner and panel._snapshot is None
        assert len(calls)==requests.count()==1 and stop.count()==cancelled.count()==0
        assert prefs.as_dict()==before_prefs and audit.call_count==before_audit and state.report is None
        release.set();assert window._runner.wait(4000);app.processEvents()
        assert panel._snapshot==value and panel.btn_read.isEnabled()
        assert not window._pending_kind and not window._runner.busy and window._ncsi_probe_owner is panel._owner is None
        forbidden.assert_not_called()
    finally:
        release.set();window._runner.wait();app.processEvents()
        window.close();window.deleteLater();i18n.set_language(old);app.processEvents()


def test_actual_diagnostic_index_invalidated_modal_and_reentrant_navigation(monkeypatch):
    app=_app();old=i18n.get_language();forbidden=_forbid(monkeypatch)
    page,sentinel=_page(app,"en");original=page._jump_index_to;jumps=[]
    def jump(epoch,chosen,source,hint,target):
        # Synchronous focus/scroll callback must not admit a second dialog.
        assert page._diagnostic_index_opening and page._diagnostic_index_dialog is None
        page._open_diagnostic_index()
        assert page._diagnostic_index_dialog is None
        jumps.append((source,hint,target));original(epoch,chosen,source,hint,target)
    monkeypatch.setattr(page,"_jump_index_to",jump)
    spies=_signals(page,_expected(page))
    try:
        def retranslate_on_accept(dialog):
            page._open_diagnostic_index();assert page._diagnostic_index_dialog is dialog
            _select(dialog,"ncsi")
            def translate():
                i18n.set_language("zh");page.retranslate()
            dialog.accepted.connect(translate)
            dialog.btn_go.click()
        _modal(app,page,retranslate_on_accept)
        assert not jumps and i18n.get_language()=="zh"
        actual_map=page._diagnostic_index_targets
        with monkeypatch.context() as m:
            def stale_target(dialog):
                _select(dialog,"ncsi")
                def swap():
                    def changed():
                        targets=actual_map();targets["ncsi"]=(page.ncsi_probe.hint,page.btn_jump_proxy);return targets
                    m.setattr(page,"_diagnostic_index_targets",changed)
                dialog.accepted.connect(swap);dialog.btn_go.click()
            _modal(app,page,stale_target)
        assert not jumps
        def hide_page(dialog):
            _select(dialog,"ncsi");page.hide()
            assert not page.isVisible()
        _modal(app,page,hide_page)
        assert not jumps
        page.show();app.processEvents()
        def fresh(dialog):
            assert dialog.search.text()=="";_select(dialog,"ncsi");dialog.btn_go.click()
        _modal(app,page,fresh)
        assert jumps==[(page.btn_jump_index,page.ncsi_probe.hint,page.ncsi_probe.btn_read)]
        # Actual synchronous focusChanged callback invalidates the old epoch
        # before the helper may issue either explicit scroll operation.
        scroll=page._scenario_scroll;bar=scroll.verticalScrollBar()
        target=page.btn_proxy_env
        explicit_value=Mock(wraps=bar.setValue)
        explicit_ensure=Mock(wraps=scroll.ensureWidgetVisible)
        seen=[]
        def focus_invalidation(before,after):
            if after is target:
                seen.append(after)
                page.retranslate()
        with monkeypatch.context() as m:
            m.setattr(bar,"setValue",explicit_value)
            m.setattr(scroll,"ensureWidgetVisible",explicit_ensure)
            app.focusChanged.connect(focus_invalidation)
            try:
                def focus_stale(dialog):
                    _select(dialog,"proxy_env");dialog.btn_go.click()
                _modal(app,page,focus_stale)
            finally:
                app.focusChanged.disconnect(focus_invalidation)
        assert seen==[target]
        assert len(jumps)==2
        explicit_value.assert_not_called()
        explicit_ensure.assert_not_called()
        # Inject another synchronous callback at explicit setValue, retaining
        # its real Qt operation. A stale navigation must not continue to ensure.
        explicit_ensure=Mock(wraps=scroll.ensureWidgetVisible)
        actual_set=bar.setValue;value_seen=[]
        def invalidate_after_value(value):
            actual_set(value);value_seen.append(value);page.retranslate()
        with monkeypatch.context() as m:
            m.setattr(bar,"setValue",invalidate_after_value)
            m.setattr(scroll,"ensureWidgetVisible",explicit_ensure)
            def value_stale(dialog):
                _select(dialog,"ncsi");dialog.btn_go.click()
            _modal(app,page,value_stale)
        assert len(value_seen)==1 and len(jumps)==3
        explicit_ensure.assert_not_called()
        def close_page(dialog):
            _select(dialog,"proxy_env");page.close()
        _modal(app,page,close_page)
        assert len(jumps)==3 and not page.isVisible()
        assert page.state.report is sentinel and all(spy.count()==0 for spy in spies)
        forbidden.assert_not_called()
    finally:
        page.close();page.deleteLater();i18n.set_language(old);app.processEvents()


def _natural_height(label):
    from PySide6.QtWidgets import QLabel
    ref=QLabel(label.parentWidget())
    try:
        ref.setObjectName(label.objectName());ref.setStyleSheet(label.styleSheet());ref.setFont(label.font())
        ref.setTextFormat(label.textFormat());ref.setWordWrap(label.wordWrap())
        ref.setAlignment(label.alignment());ref.setMargin(label.margin());ref.setIndent(label.indent())
        ref.setFrameStyle(label.frameStyle());ref.setContentsMargins(label.contentsMargins())
        ref.setTextInteractionFlags(label.textInteractionFlags());ref.setSizePolicy(label.sizePolicy())
        ref.setText(label.text());ref.ensurePolished()
        assert ref.font()==label.font() and ref.contentsMargins()==label.contentsMargins()
        assert ref.frameWidth()==label.frameWidth() and ref.wordWrap()==label.wordWrap()
        return ref.heightForWidth(label.width())
    finally:
        ref.deleteLater()


def _assert_wrapped_title(view,item):
    # Independently measure exact native Qt lines and compare actual painted
    # row geometry; no assumption that a title fits on one line.
    from math import ceil
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFont,QTextLayout,QTextOption
    viewport=view.viewport();rect=view.visualItemRect(item)
    assert viewport.rect().contains(rect),item.text()
    assert viewport.width()-2<=rect.width()<=viewport.width(),item.text()
    assert view.horizontalScrollBar().maximum()==0
    font=item.data(Qt.ItemDataRole.FontRole)
    font=font if isinstance(font,QFont) else view.font()
    expected=QTextLayout(item.text(),font)
    settings=QTextOption()
    settings.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    settings.setTextDirection(view.layoutDirection())
    expected.setTextOption(settings)
    expected.beginLayout()
    lines=[];height=0.0
    try:
        while True:
            line=expected.createLine()
            if not line.isValid():break
            line.setLineWidth(rect.width()-12)
            assert line.naturalTextWidth()<=rect.width()-12+1,item.text()
            lines.append(item.text()[line.textStart():line.textStart()+line.textLength()])
            height+=line.height()
    finally:
        expected.endLayout()
    assert "".join(lines)==item.text() and len(lines)>=1
    assert rect.height()>=ceil(height)+8,item.text()
    painted=viewport.grab(rect)
    assert not painted.isNull() and painted.width()>=rect.width() and painted.height()>=rect.height()
    return len(lines)


def _dialog_geometry_state(dialog):
    # Failure diagnostics: identify actual width pressure instead of inferring
    # it from the outer window alone; only fixed synthetic UI labels.
    controls=("hint","search_label","search","count","results","description_scroll","btn_go","btn_close")
    widgets={}
    for name in controls:
        widget=getattr(dialog,name)
        widgets[name]=(str(widget.size()),str(widget.minimumSize()),
                       str(widget.minimumSizeHint()),str(widget.sizeHint()),
                       widget.font().pointSizeF(),str(widget.sizePolicy().horizontalPolicy()))
    return (str(dialog.size()),str(dialog.minimumSize()),str(dialog.minimumSizeHint()),
            str(dialog.layout().minimumSize()),widgets,
            tuple(str(dialog.layout().itemAt(i).minimumSize()) for i in range(dialog.layout().count())))


def _assert_dialog_size(dialog,w,h,language,scale,outer_width,stage):
    from PySide6.QtCore import QSize
    actual=dialog.size()
    minimum=dialog.layout().minimumSize()
    if actual!=QSize(w,h) or minimum.width()>w or minimum.height()>h:
        # Explicit message avoids pytest shortening the tuple's layout/row
        # evidence in failures; the exact strict size condition is retained.
        raise AssertionError(f"{language=}, {scale=}, {outer_width=}, {stage=}, "
                             f"requested={w}x{h}; {_dialog_geometry_state(dialog)}")


def _assert_compact_action_button(button):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QPushButton,QStyle,QStyleOptionButton
    opt=QStyleOptionButton()
    button.initStyleOption(opt)
    assert opt.text==button.text()
    contents=button.style().subElementRect(QStyle.SubElement.SE_PushButtonContents,opt,button)
    required=button.fontMetrics().size(Qt.TextFlag.TextShowMnemonic.value,opt.text)
    assert contents.width()>=required.width() and contents.height()>=required.height(),opt.text
    assert button.rect().contains(contents)
    # Compare against the actual inherited Ghost style, without the local
    # side-padding override. Vertical natural size and font must stay exact.
    reference=QPushButton(button.text(),button.parentWidget())
    try:
        reference.setObjectName(button.objectName())
        reference.setAutoDefault(False);reference.setDefault(False)
        reference.setEnabled(button.isEnabled());reference.ensurePolished()
        assert reference.font()==button.font()
        assert button.sizeHint().height()==reference.sizeHint().height()
        assert button.minimumSizeHint().height()==reference.minimumSizeHint().height()
        assert button.sizeHint().width()<=reference.sizeHint().width()
        return reference.minimumSizeHint().width(),button.minimumSizeHint().width()
    finally:
        reference.deleteLater()


def test_actual_diagnostic_index_narrow_large_geometry_and_all_titles(monkeypatch):
    from math import ceil
    from PySide6.QtCore import QSize,Qt
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QAbstractItemView,QLineEdit
    app=_app();old=i18n.get_language();forbidden=_forbid(monkeypatch)
    try:
        for language in ("en","zh"):
            for width,scale in ((813,1.0),(813,1.4),(813,1.6),(570,1.0)):
                page,sentinel=_page(app,language,width,scale)
                try:
                    b=page.btn_jump_index
                    nav=page.layout().itemAt(0).widget().layout()
                    legacy=nav.itemAt(1).layout()
                    assert legacy.count()==3
                    assert tuple(legacy.itemAt(i).widget() for i in range(3))==(
                        page.btn_jump_proxy,page.btn_jump_lan,page.btn_jump_dns)
                    assert nav.itemAt(2).widget() is b
                    assert page.rect().contains(b.mapTo(page,b.rect().topLeft()))
                    assert page.rect().contains(b.mapTo(page,b.rect().bottomRight()))
                    assert b.isVisible() and b.width()>=max(b.minimumSizeHint().width(),b.sizeHint().width(),
                                                            QFontMetrics(b.font()).horizontalAdvance(b.text()))
                    assert b.height()>=b.minimumSizeHint().height()
                    original=page._diagnostic_index_targets()
                    def geometry(dialog):
                        sizes=((570,460),(420,300 if scale==1.0 else 360))
                        for w,h in sizes:
                            dialog.resize(w,h);app.processEvents()
                            _assert_dialog_size(dialog,w,h,language,scale,width,"resize")
                            margins=dialog.layout().contentsMargins()
                            assert (margins.left(),margins.top(),margins.right(),margins.bottom())==(6,3,6,3)
                            assert dialog.layout().spacing()==2
                            assert dialog.layout().itemAt(1).layout().spacing()==4
                            assert dialog.layout().itemAt(5).layout().spacing()==4
                            assert dialog.results.minimumSizeHint()==QSize(120,60)
                            assert dialog.results.sizeHint()==QSize(240,120)
                            assert dialog.search.accessibleDescription()==i18n.t("diagnostic_index.search_placeholder")
                            assert dialog.search.width()>=max(140,QFontMetrics(dialog.search.font()).horizontalAdvance("xxxxxx")+40)
                            assert dialog.search.height()>=QLineEdit.minimumSizeHint(dialog.search).height()
                            assert dialog.search_label.width()>=QFontMetrics(dialog.search_label.font()).horizontalAdvance(dialog.search_label.text())
                            assert dialog.search_label.height()>=QFontMetrics(dialog.search_label.font()).height()
                            for row in range(dialog.results.count()):
                                item=dialog.results.item(row)
                                dialog.results.setCurrentRow(row);app.processEvents()
                                dialog.results.scrollToItem(item,QAbstractItemView.ScrollHint.PositionAtCenter)
                                app.processEvents()
                                assert _assert_wrapped_title(dialog.results,item)>=1
                                _assert_dialog_size(dialog,w,h,language,scale,width,"row:"+item.text())
                                for label in (dialog.hint,dialog.count):
                                    assert label.wordWrap() and label.text()
                                    assert label.height()>=label.heightForWidth(label.width())==_natural_height(label)>0
                                assert dialog.description.wordWrap()
                                assert dialog.description.height()>=dialog.description.heightForWidth(
                                    dialog.description.width())==_natural_height(dialog.description)>0
                                assert dialog.description.text()
                                details=dialog.description_scroll;pane=details.viewport()
                                assert details.widget() is dialog.description
                                assert details.minimumSizeHint()==QSize(120,56)
                                assert details.accessibleName()==dialog.description.text()
                                assert details.horizontalScrollBar().maximum()==0
                                assert dialog.description.width()==pane.width()
                                vbar=details.verticalScrollBar()
                                vbar.setValue(vbar.minimum());app.processEvents()
                                assert pane.rect().contains(dialog.description.mapTo(
                                    pane,dialog.description.rect().topLeft()))
                                vbar.setValue(vbar.maximum());app.processEvents()
                                assert pane.rect().contains(dialog.description.mapTo(
                                    pane,dialog.description.rect().bottomRight()))
                                _assert_dialog_size(dialog,w,h,language,scale,width,"details:"+item.text())
                            for widget in (dialog.hint,dialog.search_label,dialog.search,dialog.count,
                                           dialog.results,dialog.description_scroll,dialog.btn_go,dialog.btn_close):
                                assert widget.isVisible() and dialog.rect().contains(widget.geometry()),widget.objectName()
                            action_sizes=[]
                            actions=dialog.layout().itemAt(5).layout()
                            margins=dialog.layout().contentsMargins()
                            assert actions.minimumSize().width()<=w-margins.left()-margins.right(),_dialog_geometry_state(dialog)
                            for button in (dialog.btn_go,dialog.btn_close):
                                assert button.width()>=max(button.minimumSizeHint().width(),button.sizeHint().width(),
                                                           QFontMetrics(button.font()).horizontalAdvance(button.text()))
                                assert button.height()>=button.minimumSizeHint().height()
                                action_sizes.append(_assert_compact_action_button(button))
                            if language=="en" and scale==1.6 and w==420:
                                old=sum(pair[0] for pair in action_sizes)+actions.spacing()+margins.left()+margins.right()
                                new=sum(pair[1] for pair in action_sizes)+actions.spacing()+margins.left()+margins.right()
                                assert old>420 and new<=420 and old-new>=8,(old,new,action_sizes)
                        # Force wrapping of an actual unchanged title at the
                        # original narrow width, with height to expose both
                        # lines. Its item font is synthetic only for this QA.
                        if width==813 and scale==1.0:
                            from PySide6.QtGui import QFont
                            dialog.resize(420,460);app.processEvents()
                            view=dialog.results
                            item=max((view.item(i) for i in range(view.count())),
                                     key=lambda it:QFontMetrics(view.font()).horizontalAdvance(it.text()))
                            prior=item.data(Qt.ItemDataRole.FontRole)
                            font=QFont(view.font())
                            for _ in range(8):
                                if QFontMetrics(font).horizontalAdvance(item.text())>view.viewport().width()-12:
                                    break
                                if font.pixelSize()>0:font.setPixelSize(ceil(font.pixelSize()*1.2))
                                else:font.setPointSizeF(max(1.0,font.pointSizeF())*1.2)
                            assert QFontMetrics(font).horizontalAdvance(item.text())>view.viewport().width()-12
                            try:
                                item.setFont(font);view.setCurrentItem(item);app.processEvents()
                                view.scrollToItem(item,QAbstractItemView.ScrollHint.PositionAtCenter)
                                app.processEvents()
                                assert _assert_wrapped_title(view,item)>=2
                                assert dialog.size()==QSize(420,460)
                            finally:
                                item.setData(Qt.ItemDataRole.FontRole,prior);app.processEvents()
                        QTest.mouseClick(dialog.btn_close,Qt.MouseButton.LeftButton)
                    _modal(app,page,geometry)
                    assert page.state.report is sentinel and page._diagnostic_index_targets()==original
                    if width==813:assert page._scenario_scroll.horizontalScrollBar().maximum()==0
                    forbidden.assert_not_called()
                finally:
                    page.close();page.deleteLater();app.processEvents()
    finally:i18n.set_language(old)
