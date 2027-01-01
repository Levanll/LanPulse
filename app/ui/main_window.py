"""主窗口：侧栏导航 + 页面容器 + 状态栏 + 全局动作编排。

编排原则：页面只发信号，主窗口负责跨模块调度（体检、修复、回滚、导出），
并且**所有改系统的入口都收敛到 _do_execute / _do_rollback 两个方法**，
便于审计与统一加保护（例如未提权时拦截高危动作）。
"""
from __future__ import annotations

import logging
import os
import time
from dataclasses import replace
from threading import Event

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup, QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QLabel, QMainWindow,
    QApplication, QMessageBox, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

from core import platform_win as pw
from core import i18n
from core import update as update_mod
from core.context import DiagnosticContext
from core.wlan_history import read_wlan_history
from core.dhcp_history import DhcpHistory, read_dhcp_history, valid_result as valid_dhcp_history
from core.dns_suffix_hint import DnsSuffixHint, read_dns_suffix_hint, valid_result as valid_dns_suffix
from core.dns_policy_hint import DnsPolicyHint, read_dns_policy_hint, valid_result as valid_dns_policy
from core.ip_address_states import AddressStates, read_address_states, valid_result as valid_ip_states
from core.proxy_environment import ProxyEnvironment, read_proxy_environment, valid_result as valid_proxy_env
from core.net_device_codes import NetDeviceCodes, read_net_device_codes, valid_result as valid_net_device_codes
from core.wifi_availability import WifiAvailability, read_wifi_availability, valid_result as valid_wifi_availability
from core.adapter_counter_hint import AdapterCounterHint, read_adapter_counter_hint, valid_result as valid_adapter_counter
from core.connection_observation import observe, valid_observation
from core.resume_comparison import CaptureResult, capture as capture_resume, valid_snapshot as valid_resume_snapshot
from core.destination_lookup import LookupResult, lookup_hostname, normalize_hostname
from core.lan_route_hint import RouteHint, normalize_private_ipv4, read_lan_route, valid_hint as valid_lan_route
from core.portal_hint import PortalHint, read_hint
from core.network_profile_hint import ProfileSnapshot, ProfileStatus, read_profiles
from core.smb_client_policy import SmbClientPolicy, SmbReadResult, read_owned_policy, valid_result as valid_smb_policy
from core.local_tcp_listener import ListenerReadResult, ListenerSnapshot, normalize_port, read_owned_listener, valid_result as valid_listener
from core.local_udp_endpoint import UdpEndpointReadResult, UdpEndpointSnapshot, read_owned_udp_endpoint, valid_result as valid_udp_endpoint
from core.remote_tcp_states import (RemoteTcpReadResult, RemoteTcpSnapshot, normalize_remote_ipv4,
    read_owned_remote_tcp, valid_result as valid_remote_tcp)
from core.ip_interface_route_preferences import (RoutePreferenceReadResult, RoutePreferenceSnapshot,
    normalize_index, normalize_family, read_owned_route_preferences, valid_result as valid_route_preferences)
from core.dns_registration_config import (DnsRegistrationReadResult, DnsRegistrationSnapshot,
    normalize_index as normalize_dns_reg_index, read_owned_dns_registration, valid_result as valid_dns_registration)
from core.dns_cache_observation import (DnsCacheReadResult, DnsCacheSnapshot,
    normalize_cache_entry, read_owned_dns_cache, valid_result as valid_dns_cache)
from core.ipv4_neighbor_cache import (IPv4NeighborReadResult, IPv4NeighborSnapshot,
    normalize_index as normalize_neighbor_index, read_owned_ipv4_neighbor, valid_result as valid_ipv4_neighbor)
from core.adapter_rsc_status import (RscReadResult, RscSnapshot, read_owned_rsc,
    valid_result as valid_rsc_status)
from core.prefix_precedence import (PrefixPrecedenceReadResult, PrefixPrecedenceSnapshot,
    read_owned_prefix_precedence, valid_result as valid_prefix_precedence)
from core.ncsi_probe_config import (NcsiProbeReadResult, NcsiProbeSnapshot, read_owned_ncsi_probe_config,
    session_blocked as ncsi_session_blocked, valid_result as valid_ncsi_probe)
from core.wlan_radio_status import (WlanRadioReadResult, WlanRadioSnapshot, read_owned_wlan_radio,
    session_blocked as wlan_radio_session_blocked, valid_guid as valid_wlan_guid, valid_result as valid_wlan_radio)
from core.wlan_phy_capability import (WlanPhyReadResult, WlanPhySnapshot, read_owned_wlan_phy,
    valid_result as valid_wlan_phy)
from core.wlan_autoconfig import (WlanAutoConfigReadResult, WlanAutoConfigSnapshot, read_owned_wlan_autoconfig,
    valid_result as valid_wlan_autoconfig)
from core.excluded_port_member_runner import (ExclusionReadResult, ExclusionSnapshot, read_for_ui as read_port_exclusion,
    seal_session as seal_port_exclusion_session, session_blocked as port_exclusion_session_blocked,
    valid_result as valid_port_exclusion)
from core.dhcp_client_service import (DhcpClientServiceReadResult, DhcpClientServiceSnapshot,
    read_owned_dhcp_client_service, valid_result as valid_dhcp_client_service)
from core.network_discovery_services import DiscoveryServiceSnapshot, DiscoveryReadResult, read_owned_discovery_services, valid_result as valid_discovery_services
from core.protocol_bindings import BindingSnapshot, BindingReadResult, read_owned_bindings, valid_result as valid_binding_snapshot
from core.ipv6_global_policy import IPv6PolicySnapshot, IPv6PolicyReadResult, read_owned_ipv6_policy, valid_result as valid_ipv6_policy
from core.firewall_profile_hint import FirewallPolicySnapshot, FirewallPolicyReadResult, read_owned_firewall_policy, valid_result as valid_firewall_snapshot
from core.wired_link_rates import WiredSnapshot, WiredReadResult, read_owned_wired_rates, valid_result as valid_wired_snapshot
from core.adapter_power_config import PowerSnapshot, PowerReadResult, read_owned_power_config, valid_result as valid_power_snapshot
from core.ipv6_default_neighbor import NeighborSnapshot, NeighborReadResult, read_owned_default_neighbor, valid_result as valid_neighbor_snapshot
from core.dns_client_service import DnsClientServiceSnapshot, DnsClientServiceReadResult, read_owned_dns_client_service, valid_result as valid_dns_client_snapshot
from core.mtu_store_observation import MtuStoreSnapshot, MtuStoreReadResult, read_owned_mtu_store, valid_result as valid_mtu_store_snapshot
from core.tcpip_conflict_history import ConflictSnapshot, ConflictReadResult, read_owned_conflict_history, valid_result as valid_conflict_snapshot
from core.proxy_autodetect import WpadSnapshot, WpadReadResult, read_owned_wpad_config, valid_result as valid_wpad_snapshot
from core.connection_cost import CostSnapshot, CostReadResult, read_owned_connection_cost, valid_result as valid_cost_snapshot
from core.doh_correlation import DohSnapshot, DohReadResult, read_owned_doh_correlation, valid_result as valid_doh_snapshot
from core.branding import NAME, NAME_ZH, VERSION
from core.backup import valid_rollback_fingerprint
from core.i18n import t
from core.scenarios import checks_for, get_scenario
from core.models import ActionState, DiagnosticReport
from core.repair import engine as repair_engine
from app.logging_setup import write_audit
from app.sysutil import WINDOW_TITLE
from app.ui.pages.backup import BackupPage
from app.ui.pages.dashboard import DashboardPage
from app.ui.pages.diagnose import DiagnosePage
from app.ui.pages.dns import DnsPage
from app.ui.pages.hosts import HostsPage
from app.ui.pages.repair import RepairPage, confirm_repair_actions, requires_recovery_ack, proxy_pause_warning
from core.action_ids import PROXY_PAUSED_IDS, NETBIOS_PAUSED_IDS
from app.ui.pages.report import ReportPage, read_export_policy, valid_export_request
from app.ui.pages.scenario import ScenarioPage
from core.rootcause import analyze, grade, health_score
from app.ui.pages.settings import SettingsPage
from app.ui.theme import QSS, T
from app.ui.widgets import Toast
from app.ui.worker import TaskRunner

log = logging.getLogger("netpulse.window")


def _scan_status_summary(report: DiagnosticReport) -> tuple[int, str, str]:
    """Use the same assessment coverage and score label in the UI and audit."""
    evaluated = report.evaluated_count
    unavailable = len(report.results) - evaluated
    coverage = t("dashboard.status_coverage", n=evaluated, k=unavailable)
    if not evaluated:
        score_label = t("dashboard.status_no_score")
    else:
        key = "dashboard.status_partial_score" if unavailable else "dashboard.status_score"
        score_label = t(key, score=report.score)
    return evaluated, coverage, score_label


class MainWindow(QMainWindow):
    """页码常量。顺序必须与 _nav_specs / stack.addWidget 严格一致。"""
    PAGE_SCENARIO = 0
    PAGE_OVERVIEW = 1
    PAGE_DNS = 2
    PAGE_HOSTS = 3
    PAGE_REPAIR = 4
    PAGE_BACKUP = 5
    PAGE_DIAGNOSE = 6
    PAGE_REPORT = 7
    SETTINGS_INDEX = 8

    def __init__(self, state, *, elevated: bool = False, settings=None,
                 instance_guard=None) -> None:
        super().__init__()
        self.state = state
        self.elevated = elevated
        self._instance_guard = instance_guard
        if settings is None:
            from core.settings import load_settings

            settings = load_settings()
        self.settings = settings
        # state 与设置页共享同一个 Settings 实例，避免两处各存一份导致
        # 「界面上改了、检测仍用旧值」这类难以察觉的不一致。
        if getattr(state, 'settings', None) is None:
            state.settings = settings
        self.setWindowTitle(WINDOW_TITLE)
        self.resize(1280, 820)
        self.setMinimumSize(1080, 700)

        self._runner = TaskRunner(self)
        self._runner.progress.connect(self._on_progress)
        self._runner.finished.connect(self._on_task_done)
        self._runner.failed.connect(self._on_task_failed)
        self._runner.cancelled.connect(self._on_task_cancelled)
        self._runner.sensitive_blocked.connect(self._on_port_exclusion_quarantined)
        self._closing = False
        self._dns_flush_confirming = False
        self._prune_pending = False
        self._scan_context = None
        self._destination_cancel = None
        self._observation_stop: Event | None = None
        self._resume_owner: object | None = None
        self._smb_owner: object | None = None
        self._listener_owner: object | None = None
        self._remote_tcp_owner: object | None = None
        self._udp_owner: object | None = None
        self._route_pref_owner: object | None = None
        self._dns_reg_owner: object | None = None
        self._dns_cache_owner: object | None = None
        self._dhcp_client_service_owner: object | None = None
        self._rsc_status_owner: object | None = None
        self._wlan_radio_owner: object | None = None
        self._wlan_phy_owner: object | None = None
        self._wlan_autoconfig_owner: object | None = None
        self._port_exclusion_lane = None
        self._peer_admission_depth = 0
        self._ipv4_neighbor_owner: object | None = None
        self._discovery_owner: object | None = None
        self._binding_owner: object | None = None
        self._ipv6_policy_owner: object | None = None
        self._prefix_precedence_owner: object | None = None
        self._ncsi_probe_owner: object | None = None
        self._firewall_owner: object | None = None
        self._wired_owner: object | None = None
        self._power_owner: object | None = None
        self._neighbor_owner: object | None = None
        self._dns_client_owner: object | None = None
        self._mtu_store_owner: object | None = None
        self._conflict_owner: object | None = None
        self._wpad_owner: object | None = None
        self._cost_owner: object | None = None
        self._doh_owner: object | None = None
        self._resume_stop: Event | None = None
        self._portal_hint_cancel: Event | None = None
        self._scan_scenario: str | None = None
        self._report_scenario: str | None = None

        self._pending_kind = ""
        self._pending_scenario = "full"
        # 本轮是否需要补一次更新检查。
        #
        # 更新检查由启动后 2.6s 的定时器触发，而默认开启的体检在 420ms 就起来、
        # 要跑好几秒——两者共用同一个 runner，所以定时器触发时几乎必然在忙。
        # 早先的做法是「忙就丢掉这一轮」，结果默认配置下更新检查永远不执行：
        # 用户在同意弹窗里选了开启、check_updates 记为 true，却再也不会收到提示。
        # 现在改为记下待补标志，体检（或其它任务）结束后立刻补一次。
        self._update_check_pending = False

        self._build_ui()
        self.setStyleSheet(QSS)
        self._wire()
        self.retranslate()

        # 启动后自动体检一次，让用户打开即见结果（可在设置里关闭）
        if self.settings.get_bool("auto_scan_on_start"):
            QTimer.singleShot(420, self.start_scan)

        # 更新检查放在体检之后、且延迟更久：体检才是这个软件的正文，
        # 更新提示不该抢占首屏。2.6 秒足够让体检先把界面填起来。
        QTimer.singleShot(2600, self._maybe_check_updates)

    # ------------------------------------------------------------------ #
    # 构建
    # ------------------------------------------------------------------ #
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ---------------- 侧栏 ----------------
        sidebar = QWidget()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(214)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 20, 16, 16)
        side.setSpacing(7)

        brand = QLabel(NAME.upper())
        brand.setObjectName("BrandMark")
        side.addWidget(brand)
        sub = QLabel(f"{NAME_ZH} · 网络体检与一键修复")
        sub.setObjectName("BrandSub")
        side.addWidget(sub)
        side.addSpacing(18)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self._nav_buttons: list[QPushButton] = []
        # (i18n key, 图标)。文案在 retranslate() 里填充，切换语言时整体刷新。
        self._nav_specs = [
            ("◎", "nav.scenario"),
            ("◉", "nav.overview"),
            ("◈", "nav.dns"),
            ("☰", "nav.hosts"),
            ("⚙", "nav.repair"),
            ("⏱", "nav.backup"),
            ("◧", "nav.diagnose"),
            ("⬒", "nav.report"),
        ]
        for idx, (icon, key) in enumerate(self._nav_specs):
            b = QPushButton(icon)
            b.setObjectName("NavButton")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=idx: self.switch_page(i))
            self.nav_group.addButton(b, idx)
            self._nav_buttons.append(b)
            side.addWidget(b)
        self._nav_buttons[0].setChecked(True)

        # ---- 分隔线 + 设置入口（放在导航组之外，视觉上与其他页面区分）----
        side.addSpacing(10)
        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet(f"background:{T.LINE_SOFT};")
        side.addWidget(divider)
        side.addSpacing(6)

        self.btn_settings = QPushButton("⚙")
        self.btn_settings.setObjectName("NavButton")
        self.btn_settings.setCheckable(True)
        self.btn_settings.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_settings.clicked.connect(lambda: self.switch_page(self.SETTINGS_INDEX))
        self.nav_group.addButton(self.btn_settings, self.SETTINGS_INDEX)
        self._nav_buttons.append(self.btn_settings)
        side.addWidget(self.btn_settings)

        side.addStretch(1)

        # 环境状态
        self.env_badge = QLabel("")
        self.env_badge.setWordWrap(True)
        self.env_badge.setStyleSheet(
            f"color:{T.ACCENT if self.elevated else T.WARN};font-size:8.5pt;"
            f"background:rgba(255,255,255,0.03);border:1px solid {T.LINE};"
            f"border-radius:7px;padding:7px 9px;"
        )
        self.env_badge.setText(
            "已获得管理员权限" if self.elevated else "普通权限运行\n部分修复不可用"
        )
        side.addWidget(self.env_badge)

        if not self.elevated:
            self.btn_elevate = QPushButton("以管理员身份重启")
            self.btn_elevate.setObjectName("Ghost")
            self.btn_elevate.clicked.connect(self._elevate)
            side.addWidget(self.btn_elevate)

        self.btn_env = QPushButton("环境自检")
        self.btn_env.setObjectName("Ghost")
        self.btn_env.clicked.connect(self._show_env_checks)
        side.addWidget(self.btn_env)

        ver = QLabel(f"v{VERSION}")
        ver.setStyleSheet(f"color:{T.TEXT_FAINT};font-size:8pt;")
        ver.setAlignment(Qt.AlignmentFlag.AlignCenter)
        side.addWidget(ver)

        outer.addWidget(sidebar)

        # ---------------- 主区 ----------------
        main = QWidget()
        main_lay = QVBoxLayout(main)
        main_lay.setContentsMargins(22, 18, 22, 14)
        main_lay.setSpacing(12)

        header = QHBoxLayout()
        self.page_title = QLabel("总览")
        self.page_title.setObjectName("H1")
        header.addWidget(self.page_title)
        header.addStretch(1)
        self.status_chip = QLabel("就绪")
        self.status_chip.setStyleSheet(
            f"color:{T.TEXT_DIM};font-size:9pt;border:1px solid {T.LINE};"
            f"border-radius:9px;padding:3px 11px;"
        )
        header.addWidget(self.status_chip)
        main_lay.addLayout(header)

        # 更新提示条：默认隐藏，查到新版本才出现。
        # 刻意做成"一条窄提示"而不是弹窗——这是诊断工具，弹窗打断体检流程
        # 且容易被当成广告，用户会直接关掉而不看内容。
        self.update_bar = QFrame()
        self.update_bar.setObjectName("UpdateBar")
        self.update_bar.setVisible(False)
        ub = QHBoxLayout(self.update_bar)
        ub.setContentsMargins(12, 7, 12, 7)
        ub.setSpacing(10)
        self.update_text = QLabel("")
        self.update_text.setWordWrap(True)
        ub.addWidget(self.update_text, 1)
        self.btn_update_view = QPushButton("")
        self.btn_update_view.setObjectName("Ghost")
        self.btn_update_view.clicked.connect(self._open_update_page)
        ub.addWidget(self.btn_update_view, 0)
        self.btn_update_dismiss = QPushButton("✕")
        self.btn_update_dismiss.setObjectName("Ghost")
        self.btn_update_dismiss.setFixedWidth(28)
        self.btn_update_dismiss.clicked.connect(self._dismiss_update)
        ub.addWidget(self.btn_update_dismiss, 0)
        main_lay.addWidget(self.update_bar)
        self._update_info: update_mod.UpdateInfo | None = None

        self.stack = QStackedWidget()
        self.scenario_page = ScenarioPage(self.state)
        self.dashboard = DashboardPage(self.state)
        self.dns_page = DnsPage(self.state)
        self.hosts_page = HostsPage(self.state)
        self.repair_page = RepairPage(self.state)
        self.backup_page = BackupPage(self.state)
        self.diagnose_page = DiagnosePage(self.state)
        self.report_page = ReportPage(self.state, export_settings=self.settings)
        self.settings_page = SettingsPage(self.state, self.settings)
        for w in (self.scenario_page, self.dashboard, self.dns_page, self.hosts_page,
                  self.repair_page, self.backup_page, self.diagnose_page,
                  self.report_page, self.settings_page):
            self.stack.addWidget(w)
        main_lay.addWidget(self.stack, 1)

        outer.addWidget(main, 1)
        self.toast = Toast(root)

        self.pt = QTimer(self)
        self.pt.setInterval(60)
        self.pt.timeout.connect(self._pulse_status)
        self._pulse_phase = 0.0

    # ------------------------------------------------------------------ #
    def _wire(self) -> None:
        self.dashboard.request_scan.connect(self.start_scan)
        self.dashboard.request_repair.connect(self._goto_repair)
        self.dashboard.goto_dns.connect(lambda: self.switch_page(self.PAGE_DNS))
        self.dashboard.goto_hosts.connect(lambda: self.switch_page(self.PAGE_HOSTS))
        self.dashboard.goto_backup.connect(lambda: self.switch_page(self.PAGE_BACKUP))
        self.dashboard.goto_report.connect(lambda: self.switch_page(self.PAGE_REPORT))

        self.dns_page.request_apply_plan.connect(self._apply_dns_plan)
        self.dns_page.request_flush_cache.connect(self._request_dns_flush)
        self.hosts_page.request_clean.connect(lambda: self._execute_ids(["hosts.clean_bad_lines"]))
        self.hosts_page.request_restore.connect(
            lambda: self._execute_ids(
                ["hosts.restore_default"],
                detail_note="该操作会用系统默认模板覆盖 HOSTS，现有自定义条目将被清空（覆盖前会自动备份）。",
            )
        )
        self.hosts_page.request_save_text.connect(self._save_hosts_text)

        self.repair_page.request_execute.connect(self._do_execute)
        self.repair_page.request_rescan.connect(self._rescan_previous_checkup)

        self.backup_page.request_rollback.connect(self._do_rollback)
        self.backup_page.request_create.connect(self._manual_backup)

        self.report_page.request_export.connect(self._export_report)

        self.settings_page.language_changed.connect(self._on_language_changed)
        self.settings_page.region_changed.connect(self._on_region_changed)
        self.settings_page.settings_changed.connect(self._on_setting_changed)
        self.settings_page.request_open_data_dir.connect(self._open_data_dir)

        self.scenario_page.scenario_chosen.connect(self._on_scenario_chosen)
        self.scenario_page.wlan_history_requested.connect(self._on_wlan_history_requested)
        self.scenario_page.dhcp_history_requested.connect(self._on_dhcp_history_requested)
        self.scenario_page.wifi_availability_requested.connect(self._on_wifi_availability_requested)
        self.scenario_page.net_device_codes_requested.connect(self._on_net_device_codes_requested)
        self.scenario_page.proxy_env_requested.connect(self._on_proxy_env_requested)
        self.scenario_page.dns_suffix_requested.connect(self._on_dns_suffix_requested)
        self.scenario_page.dns_policy_requested.connect(self._on_dns_policy_requested)
        self.scenario_page.ip_states_requested.connect(self._on_ip_states_requested)
        self.scenario_page.network_profiles_requested.connect(self._on_network_profiles_requested)
        self.scenario_page.network_profiles_stop_requested.connect(self._on_network_profiles_stop_requested)
        self.scenario_page.smb_policy_requested.connect(self._on_smb_policy_requested)
        self.scenario_page.smb_policy_stop_requested.connect(self._on_smb_policy_stop_requested)
        self.scenario_page.local_listener.requested.connect(self._on_listener_requested)
        self.scenario_page.local_listener.stop_requested.connect(self._on_listener_stop_requested)
        self.scenario_page.remote_tcp.requested.connect(self._on_remote_tcp_requested)
        self.scenario_page.remote_tcp.stop_requested.connect(self._on_remote_tcp_stop_requested)
        self.scenario_page.local_udp.requested.connect(self._on_udp_requested)
        self.scenario_page.local_udp.stop_requested.connect(self._on_udp_stop_requested)
        self.scenario_page.route_preferences.requested.connect(self._on_route_pref_requested)
        self.scenario_page.route_preferences.stop_requested.connect(self._on_route_pref_stop_requested)
        self.scenario_page.dns_registration.requested.connect(self._on_dns_reg_requested)
        self.scenario_page.dns_registration.stop_requested.connect(self._on_dns_reg_stop_requested)
        self.scenario_page.dns_cache.requested.connect(self._on_dns_cache_requested)
        self.scenario_page.dns_cache.stop_requested.connect(self._on_dns_cache_stop_requested)
        self.scenario_page.dhcp_client_service.requested.connect(self._on_dhcp_client_service_requested)
        self.scenario_page.dhcp_client_service.stop_requested.connect(self._on_dhcp_client_service_stop_requested)
        self.scenario_page.rsc_status.requested.connect(self._on_rsc_status_requested)
        self.scenario_page.rsc_status.stop_requested.connect(self._on_rsc_status_stop_requested)
        self.scenario_page.prefix_precedence.requested.connect(self._on_prefix_precedence_requested)
        self.scenario_page.prefix_precedence.stop_requested.connect(self._on_prefix_precedence_stop_requested)
        self.scenario_page.ncsi_probe.requested.connect(self._on_ncsi_probe_requested)
        self.scenario_page.ncsi_probe.stop_requested.connect(self._on_ncsi_probe_stop_requested)
        self.scenario_page.wlan_radio.requested.connect(self._on_wlan_radio_requested)
        self.scenario_page.wlan_radio.stop_requested.connect(self._on_wlan_radio_stop_requested)
        self.scenario_page.wlan_phy.requested.connect(self._on_wlan_phy_requested)
        self.scenario_page.wlan_phy.stop_requested.connect(self._on_wlan_phy_stop_requested)
        self.scenario_page.wlan_autoconfig.requested.connect(self._on_wlan_autoconfig_requested)
        self.scenario_page.wlan_autoconfig.stop_requested.connect(self._on_wlan_autoconfig_stop_requested)
        self.scenario_page.port_exclusion.requested.connect(self._on_port_exclusion_requested)
        self.scenario_page.port_exclusion.stop_requested.connect(self._on_port_exclusion_stop_requested)
        self.scenario_page.ipv4_neighbor.requested.connect(self._on_ipv4_neighbor_requested)
        self.scenario_page.ipv4_neighbor.stop_requested.connect(self._on_ipv4_neighbor_stop_requested)
        self.scenario_page.discovery_services_requested.connect(self._on_discovery_services_requested)
        self.scenario_page.discovery_services_stop_requested.connect(self._on_discovery_services_stop_requested)
        self.scenario_page.protocol_bindings_requested.connect(self._on_protocol_bindings_requested)
        self.scenario_page.protocol_bindings_stop_requested.connect(self._on_protocol_bindings_stop_requested)
        self.scenario_page.ipv6_global_policy_requested.connect(self._on_ipv6_global_policy_requested)
        self.scenario_page.ipv6_global_policy_stop_requested.connect(self._on_ipv6_global_policy_stop_requested)
        self.scenario_page.firewall_policy_requested.connect(self._on_firewall_policy_requested)
        self.scenario_page.firewall_policy_stop_requested.connect(self._on_firewall_policy_stop_requested)
        self.scenario_page.wired_rates_requested.connect(self._on_wired_rates_requested)
        self.scenario_page.wired_rates_stop_requested.connect(self._on_wired_rates_stop_requested)
        self.scenario_page.power_config_requested.connect(self._on_power_config_requested)
        self.scenario_page.power_config_stop_requested.connect(self._on_power_config_stop_requested)
        self.scenario_page.default_neighbor_requested.connect(self._on_default_neighbor_requested)
        self.scenario_page.default_neighbor_stop_requested.connect(self._on_default_neighbor_stop_requested)
        self.scenario_page.dns_client_service_requested.connect(self._on_dns_client_service_requested)
        self.scenario_page.dns_client_service_stop_requested.connect(self._on_dns_client_service_stop_requested)
        self.scenario_page.mtu_store_requested.connect(self._on_mtu_store_requested)
        self.scenario_page.mtu_store_stop_requested.connect(self._on_mtu_store_stop_requested)
        self.scenario_page.conflict_history_requested.connect(self._on_conflict_history_requested)
        self.scenario_page.conflict_history_stop_requested.connect(self._on_conflict_history_stop_requested)
        self.scenario_page.wpad_config_requested.connect(self._on_wpad_config_requested)
        self.scenario_page.wpad_config_stop_requested.connect(self._on_wpad_config_stop_requested)
        self.scenario_page.connection_cost_requested.connect(self._on_connection_cost_requested)
        self.scenario_page.connection_cost_stop_requested.connect(self._on_connection_cost_stop_requested)
        self.scenario_page.doh_correlation_requested.connect(self._on_doh_correlation_requested)
        self.scenario_page.doh_correlation_stop_requested.connect(self._on_doh_correlation_stop_requested)
        self.scenario_page.adapter_counter_requested.connect(self._on_adapter_counter_requested)
        self.scenario_page.adapter_counter_stop_requested.connect(self._on_adapter_counter_stop_requested)
        self.scenario_page.observation_requested.connect(self._on_observation_requested)
        self.scenario_page.observation_stop_requested.connect(self._on_observation_stop_requested)
        self.scenario_page.resume_requested.connect(self._on_resume_requested)
        self.scenario_page.resume_stop_requested.connect(self._on_resume_stop_requested)
        self.scenario_page.destination_requested.connect(self._on_destination_requested)
        self.scenario_page.lan_route_requested.connect(self._on_lan_route_requested)
        self.scenario_page.lan_route_cancel_requested.connect(self._on_lan_route_cancel_requested)
        self.scenario_page.portal_hint_requested.connect(self._on_portal_hint_requested)
        self.scenario_page.portal_hint_stop_requested.connect(self._on_portal_hint_stop_requested)
        self.scenario_page.set_destination_allowed(self.settings.get_bool("allow_network_probe"))
        self.scenario_page.diagnostics_requested.connect(
            lambda: self.switch_page(self.PAGE_DIAGNOSE)
        )

        self.state.report_changed.connect(self._on_report_set)
        self.state.report_invalidated.connect(self._on_report_invalidated)

    # ------------------------------------------------------------------ #
    # 导航
    # ------------------------------------------------------------------ #
    #: 页面标题的 i18n key，与 stack 索引一一对应
    TITLE_KEYS = [
        "nav.scenario", "nav.overview", "nav.dns", "nav.hosts", "nav.repair",
        "nav.backup", "nav.diagnose", "nav.report", "nav.settings",
    ]

    def switch_page(self, idx: int) -> None:
        self.stack.setCurrentIndex(idx)
        if 0 <= idx < len(self.TITLE_KEYS):
            self.page_title.setText(t(self.TITLE_KEYS[idx]))
        if idx < len(self._nav_buttons):
            self._nav_buttons[idx].setChecked(True)
        if idx == self.PAGE_BACKUP:
            self.backup_page.refresh()
        if idx == self.PAGE_REPORT:
            self.report_page.refresh_audit()
        if idx == self.SETTINGS_INDEX:
            # 区域识别结果来自最近一次体检的上下文。用户可能在体检前就进来过
            # 设置页（那时只有本地推断），体检后再进来应当看到更新的依据。
            self.settings_page.refresh_region_hint()

    # ------------------------------------------------------------------ #
    # 国际化
    # ------------------------------------------------------------------ #
    def retranslate(self) -> None:
        """语言切换后刷新所有静态文案，不重建页面。"""
        for i, (icon, key) in enumerate(self._nav_specs):
            if i < len(self._nav_buttons):
                label = t(key)
                self._nav_buttons[i].setText(f"{icon}   {label}")
                self._nav_buttons[i].setAccessibleName(label)
        settings_label = t("nav.settings")
        self.btn_settings.setText(f"⚙   {settings_label}")
        self.btn_settings.setAccessibleName(settings_label)
        self.btn_update_dismiss.setAccessibleName(t("update.dismiss"))
        self.page_title.setText(t(self.TITLE_KEYS[self.stack.currentIndex()]))
        self.env_badge.setText(
            t("env.admin_ok") if self.elevated else t("env.admin_limited")
        )
        self.btn_env.setText(t("btn.selfcheck"))
        if hasattr(self, "btn_elevate"):
            self.btn_elevate.setText(t("btn.elevate"))
        for page in (self.scenario_page, self.dashboard, self.dns_page, self.hosts_page,
                     self.repair_page, self.backup_page, self.diagnose_page,
                     self.report_page, self.settings_page):
            hook = getattr(page, "retranslate", None)
            if callable(hook):
                hook()
        # 更新提示条同理：体检发生在后台，用户可能中途切了语言
        if getattr(self, "_update_info", None) is not None:
            self.update_text.setText(t("update.available", version=self._update_info.version))
            self.btn_update_view.setText(t("update.view"))

        # 状态栏可能正显示上一次的体检结论，重算一次
        if self.state.report is not None:
            self._render_scan_status(self.state.report)

    # ------------------------------------------------------------------ #
    # 更新检查
    # ------------------------------------------------------------------ #
    def _maybe_check_updates(self) -> None:
        """启动后的更新检查入口：先问一次要不要开启，之后按 24 小时节流。"""
        # 用户关掉了联网探测 → 更新检查也必须跳过。
        # 这是同一条隐私边界，"允许联网探测"的语义是"允许本机发起网络请求"，
        # 不能因为这是另一个功能就绕过它。
        if self._closing or not self.settings.get_bool("allow_network_probe"):
            return

        if not self.settings.get_bool("update_prompt_seen"):
            self._ask_update_consent()
            return

        if not self.settings.get_bool("check_updates"):
            return

        last = self.settings.get_int("last_update_check")
        if last and 0 <= time.time() - last < update_mod.CHECK_INTERVAL:
            return
        self._run_update_check()

    def _ask_update_consent(self) -> None:
        """一次性询问：要不要检查更新。

        刻意做成"问一次，选了就记住"：
        这个产品对外的承诺是零上传，开启联网查版本必须由用户自己决定；
        但同时也不该每次启动都问一遍——那会变成骚扰。
        """
        box = QMessageBox(self)
        box.setWindowTitle(t("update.consent.title"))
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(t("update.consent.body"))
        box.setInformativeText(t("update.consent.detail"))
        yes = box.addButton(t("update.consent.yes"), QMessageBox.ButtonRole.AcceptRole)
        no = box.addButton(t("update.consent.no"), QMessageBox.ButtonRole.RejectRole)
        yes.setAutoDefault(False)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        box.exec()
        enabled = box.clickedButton() is yes
        try:
            self.settings.update({"check_updates": enabled, "update_prompt_seen": True})
        except OSError:
            self.settings.set("check_updates", False, save=False)
            self.settings_page.chk_update.setChecked(False)
            QMessageBox.warning(self, t("update.consent.title"), t("settings.save_failed"))
            return
        self.settings_page.chk_update.setChecked(enabled)
        write_audit(event="settings", target="update_check",
                    detail="on" if enabled else "off", ok=True)
        if enabled:
            self._run_update_check()

    def _run_update_check(self) -> None:
        """后台线程查版本。失败静默——这是诊断工具，不该因为自己联网
        失败而给用户弹错误。

        **必须先确认 runner 空闲再改写 _pending_kind**。这里曾经踩过一次：
        更新检查由启动后 2.6s 的定时器触发，而默认开启的体检在 420ms 就起来、
        且要跑好几秒网络探测，所以 2.6s 时 runner 几乎必然还在忙。
        `run()` 在忙时返回 False 且根本不执行，但 _pending_kind 已经被改成
        "update" —— 体检结束时 _on_task_done 就会把 DiagnosticReport 交给
        _on_update_found，读 .version 抛 AttributeError，同时跳过
        dashboard.set_busy(False) 与 state.set_report()，界面永久停在
        「正在体检…」，本次体检结果丢失。

        绝不能干扰体检；但也不能静默丢弃本轮检查——默认配置下体检 14.6s、
        定时器 2.6s，丢一次就等于每次都丢，用户开着「检查更新」却永远收不到提示。
        所以忙时只记待补标志，由 _flush_pending_update_check 在队列空出来时兑现。
        """
        if self._runner.busy:
            # last_update_check 此刻不写：写了会让补做的这次被 24 小时节流挡掉。
            log.debug("runner 忙，更新检查延后到本次任务结束后")
            self._update_check_pending = True
            return
        self._pending_kind = "update"
        if not self._runner.run(self._task_update_check):
            # 理论上到不了这里（上面已判 busy），但 run() 的返回契约是
            # "没执行就返回 False"。真出现了说明状态被别处改了，
            # 必须把 _pending_kind 复位，否则同样会污染体检的分派。
            self._pending_kind = ""
            log.debug("更新检查未启动，_pending_kind 已复位")
            return
        try:
            self.settings.set("last_update_check", int(time.time()))
        except OSError:
            log.warning("未能保存更新检查时间")

    def _flush_pending_update_check(self) -> None:
        """把延后的更新检查补上。

        在每次任务收尾（_on_task_done / _on_task_failed）之后调用，
        此时 runner 已空闲。延后一整轮比丢掉它更符合用户预期：
        用户开启「检查更新」时期待的是"会查"，不是"碰巧队列空闲时才会查"。
        """
        if self._closing:
            return
        if self._prune_pending and not self._runner.busy:
            self._prune_pending = False
            self._on_setting_changed("backup_keep")
        if not self._update_check_pending:
            return
        self._update_check_pending = False
        # 延后期间用户可能改了设置，重新走一遍完整入口做节流与开关判断。
        self._maybe_check_updates()

    def _task_update_check(self, progress=None):
        if self.settings.get_bool("allow_network_probe") and self.settings.get_bool("check_updates"):
            return update_mod.check_for_update(VERSION)
        return None

    def _on_update_found(self, info) -> None:
        # check_for_update 的契约是「没有更新、或任何失败都返回 None」，
        # 所以 None 是最常见的正常结果，直接返回即可 —— 不能记 WARNING，
        # 否则每次正常启动都会往 app.log 写一条误导性告警。
        if info is None:
            log.debug("没有可用更新")
            return
        # 类型守卫：万一 _pending_kind 被污染，这里宁可什么都不做，
        # 也不能在 UI 线程里抛异常——那会连带跳过调用方的收尾逻辑。
        if not isinstance(info, update_mod.UpdateInfo):
            log.warning("更新检查收到非预期结果，已忽略: %s", type(info).__name__)
            return
        self._update_info = info
        self.update_text.setText(t("update.available", version=info.version))
        self.btn_update_view.setText(t("update.view"))
        self.update_bar.setVisible(True)
        write_audit(event="update", target="check", detail=info.version, ok=True)

    def _open_update_page(self) -> None:
        """打开 Release 页面。

        只跳浏览器，不做内置下载与自动升级：当前没有代码签名，
        自动替换可执行文件等于给用户装一个来路不明的程序。
        """
        import webbrowser

        info = self._update_info
        if info is None or info.url != update_mod.RELEASE_URL:
            return
        url = update_mod.RELEASE_URL
        try:
            if webbrowser.open(url):
                return
        except Exception:  # noqa: BLE001 - 打不开浏览器不该崩
            pass
        log.warning("打开更新页面失败: %s", url)
        self.toast.show_message(t("update.open_failed"))

    def _dismiss_update(self) -> None:
        self.update_bar.setVisible(False)

    def _on_language_changed(self, lang: str) -> None:
        i18n.set_language(lang)
        self.retranslate()
        write_audit(event="settings", target="language", detail=lang, ok=True)

    def _on_region_changed(self, region: str) -> None:
        """换了区域后，旧报告只能作为历史记录，不再提供当前修复建议。"""
        self.state.mark_report_historical()
        self.toast.show_message(t("settings.region.saved"))
        write_audit(event="settings", target="region", detail=region, ok=True)
        self.toast.show_message(t("settings.region.rerun_hint"))

    def _on_setting_changed(self, key: str) -> None:
        if key in ("*", "report_format"):
            report_page = getattr(self, "report_page", None)
            if report_page is not None:
                report_page.refresh_export_format()
        if key == "*":
            # 恢复默认设置不清理备份，也不沿用旧的待处理保留数更改。
            self._prune_pending = False
        if key in ("*", "allow_network_probe", "check_updates"):
            probes_off = not self.settings.get_bool("allow_network_probe")
            if getattr(self, "scenario_page", None) is not None:
                self.scenario_page.set_destination_allowed(not probes_off)
            if probes_off and self._pending_kind == "destination":
                self._destination_cancel.set()
                self._runner.cancel()
            if probes_off or not self.settings.get_bool("check_updates"):
                self._update_check_pending = False
                self.update_bar.setVisible(False)
                self._update_info = None
                if self._pending_kind == "update" or (probes_off and self._pending_kind == "scan"):
                    self._runner.cancel()
        if key == "backup_keep":
            if self._runner.busy:
                self._prune_pending = True
                return
            # 只有单独更改备份保留数时才执行清理。
            try:
                removed = self.state.store.prune(keep=self.settings.get_int("backup_keep"))
            except OSError as exc:
                log.warning("清理旧备份失败: %s", exc)
                return
            if removed:
                self.backup_page.refresh()
                self.toast.show_message(t("settings.cleaned", n=len(removed)))

    def _open_data_dir(self) -> None:
        from core import platform_win as pw2

        try:
            os.startfile(pw2.app_data_dir())  # noqa: S606 - 用户显式点击
        except OSError as exc:
            QMessageBox.warning(self, t("err.open_failed"), str(exc))

    def _goto_repair(self) -> None:
        """从仪表盘点「一键修复」：按当前体检建议重建动作列表后再跳转。

        不能只做 switch_page——那会显示上一次遗留的勾选状态，
        用户可能对早已不存在的动作点下执行。
        正在修复或演练时只打开当前任务，不重建已锁定的计划。
        """
        if self._runner.busy and self._pending_kind in ("repair", "dryrun"):
            self.switch_page(self.PAGE_REPAIR)
            return
        if self.state.report is None:
            self.toast.show_message("请先完成一次网络体检")
            return
        ids, params = self._suggested_with_params()
        self.repair_page.show_actions(ids, params)
        self.switch_page(self.PAGE_REPAIR)

    def _suggested_with_params(self) -> tuple[list[str], dict]:
        """Use only report suggestions; exclude paused or explicit actions."""
        return [aid for aid in self.state.suggested_actions()
                if aid not in ("mtu.optimize", "hosts.clean_bad_lines", "netbios.disable_public",
                               "tcp.reset_stack", "adapter.reset_stack")
                and aid not in PROXY_PAUSED_IDS], {}

    # ------------------------------------------------------------------ #
    # 体检
    # ------------------------------------------------------------------ #
    def _rescan_previous_checkup(self) -> None:
        if (self._closing or self._runner.busy or not self.state.report_historical
                or self._report_scenario is None):
            return
        self.switch_page(self.PAGE_OVERVIEW)
        self._start_scan_for(self._report_scenario)

    def start_scan(self) -> None:
        self._start_scan_for(self._pending_scenario)

    def _start_scan_for(self, scenario_id: str) -> None:
        if self._closing or self._runner.busy:
            return
        self._scan_context = self.state.create_context()
        self._scan_scenario = scenario_id
        self._pending_kind = "scan"
        self.dashboard.set_busy(True)
        self._set_status("正在体检…")
        self.pt.start()
        if not self._runner.run(self.state.run_diagnosis, ctx=self._scan_context,
                                scenario_id=scenario_id):
            self._pending_kind = ""
            self._scan_context = None
            self._scan_scenario = None
            self.dashboard.set_busy(False)
            self.pt.stop()
            self._set_status("体检未启动")

    def _on_portal_hint_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("portal_hint.task_busy"))
            return
        cancel = Event()
        self._portal_hint_cancel = cancel
        self._pending_kind = "portal_hint"
        self.scenario_page.begin_portal_hint()
        if not self._runner.run(read_hint, cancel=cancel):
            self._pending_kind = ""
            self._portal_hint_cancel = None
            self.scenario_page.finish_portal_hint(PortalHint.UNAVAILABLE)

    def _on_portal_hint_stop_requested(self) -> None:
        if self._pending_kind == "portal_hint" and self._portal_hint_cancel is not None:
            self._portal_hint_cancel.set()
            self.scenario_page.stop_portal_hint()

    def _on_lan_route_requested(self, value: str) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("lan_route.busy"))
            return
        target = normalize_private_ipv4(value)
        if target is None:
            self.toast.show_message(t("lan_route.invalid"))
            return
        self._pending_kind = "lan_route"
        self.scenario_page.begin_lan_route(target)
        if not self._runner.run(read_lan_route, target=target):
            self._pending_kind = ""
            self.scenario_page.finish_lan_route(RouteHint())

    def _on_lan_route_cancel_requested(self) -> None:
        if not self._closing and self._pending_kind == "lan_route" and self._runner.busy:
            if self._runner.cancel():
                self.scenario_page.stop_lan_route()

    def _on_destination_requested(self, value: str) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("destination.task_busy"))
            return
        if not self.settings.get_bool("allow_network_probe"):
            self.toast.show_message(t("destination.disabled"))
            return
        host = normalize_hostname(value)
        if host is None:
            self.toast.show_message(t("destination.invalid"))
            return
        cancel = Event()
        self._destination_cancel = cancel
        self._pending_kind = "destination"
        self.scenario_page.begin_destination()
        if not self._runner.run(lookup_hostname, hostname=host, cancel=cancel):
            self._pending_kind = ""
            self._destination_cancel = None
            self.scenario_page.finish_destination(LookupResult.UNAVAILABLE)

    def _on_adapter_counter_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("adapter_counter.busy"))
            return
        self._pending_kind = "adapter_counter"
        self.scenario_page.begin_adapter_counter()
        if not self._runner.run(read_adapter_counter_hint):
            self._pending_kind = ""
            self.scenario_page.finish_adapter_counter(AdapterCounterHint())

    def _on_adapter_counter_stop_requested(self) -> None:
        if self._pending_kind == "adapter_counter" and self._runner.cancel():
            self.scenario_page.stop_adapter_counter()

    def _on_observation_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("observation.busy"))
            return
        stop = Event()
        self._observation_stop = stop
        self._pending_kind = "observation"
        self.scenario_page.begin_observation()
        if not self._runner.run(observe, stop=stop):
            self._pending_kind = ""
            self._observation_stop = None
            self.scenario_page.finish_observation(None, failed=True)

    def _on_observation_stop_requested(self) -> None:
        if self._pending_kind == "observation" and self._observation_stop is not None:
            self._observation_stop.set()
            self.scenario_page.stop_observation()

    def _on_resume_requested(self, kind: str) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("resume.busy"))
            return
        owner = object()
        if not self._peer_begin(self.scenario_page.begin_resume, kind, owner):
            return
        self._resume_owner, self._resume_stop = owner, Event()
        self._pending_kind = "resume"
        if not self._runner.run(capture_resume, owner=owner, stop=self._resume_stop):
            self._pending_kind = ""
            self._finish_resume(None, failed=True)

    def _on_resume_stop_requested(self) -> None:
        if self._pending_kind == "resume" and self._resume_stop is not None:
            self._resume_stop.set()
            self.scenario_page.stop_resume(self._resume_owner)

    def _finish_resume(self, value, *, failed: bool = False) -> None:
        owner, stop = self._resume_owner, self._resume_stop
        self._resume_owner = self._resume_stop = None
        if owner is None:
            return
        if self._closing or (stop is not None and stop.is_set()):
            self.scenario_page.finish_resume(owner, None, closing=self._closing)
            return
        valid = (type(value) is CaptureResult and value.owner is owner
                 and valid_resume_snapshot(value.snapshot))
        self.scenario_page.finish_resume(owner, value.snapshot if valid else None,
                                         failed=failed or not valid)

    def _on_listener_requested(self, port: str) -> None:
        if self._closing or self._runner.busy or self._pending_kind or self._listener_owner is not None:
            self.toast.show_message(t("local_listener.busy"))
            return
        if normalize_port(port) is None:
            return
        owner = object()
        if not self._peer_begin(self.scenario_page.local_listener.begin, owner, port):
            return
        self._listener_owner = owner
        self._pending_kind = "local_listener"
        if not self._runner.run(read_owned_listener, owner=owner, port=port):
            self._pending_kind = ""
            self._finish_listener(None, failed=True)

    def _on_listener_stop_requested(self) -> None:
        if not self._closing and self._pending_kind == "local_listener" and self._runner.cancel():
            self.scenario_page.local_listener.stop(self._listener_owner)

    def _finish_listener(self, value, *, failed: bool = False) -> None:
        owner, self._listener_owner = self._listener_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is ListenerReadResult and value.owner is owner and valid_listener(value.snapshot):
            result = value.snapshot
        elif failed or value is not None:
            result = ListenerSnapshot("malformed") if value is not None else ListenerSnapshot()
        else:
            result = None
        self.scenario_page.local_listener.finish(owner, result)

    def _on_udp_requested(self, port: str) -> None:
        runner, page = self._runner, self.scenario_page
        panel = page.local_udp
        pending, prior_owner = self._pending_kind, self._udp_owner
        if self._closing or runner.busy or pending or prior_owner is not None:
            self.toast.show_message(t("local_udp.busy"))
            return
        if normalize_port(port) is None:
            return
        owner = object()
        if not self._peer_begin(panel.begin, owner, port):
            return
        # A dialog can reject during render and synchronously admit another task.
        if (self._closing or self._runner is not runner or self.scenario_page is not page
                or page.local_udp is not panel or runner.busy or self._pending_kind != pending
                or self._udp_owner is not prior_owner or panel._owner is not owner
                or not panel._valid or panel._port != port or panel.port_input.toPlainText() != port):
            if panel._owner is owner:
                panel.finish(owner, None)
            return
        self._udp_owner = owner
        self._pending_kind = "local_udp"
        if not runner.run(read_owned_udp_endpoint, owner=owner, port=port):
            if self._udp_owner is owner and self._pending_kind == "local_udp":
                self._pending_kind = ""
                self._finish_udp(None, failed=True)

    def _on_udp_stop_requested(self) -> None:
        runner, panel, owner = self._runner, self.scenario_page.local_udp, self._udp_owner
        if (not self._closing and self._pending_kind == "local_udp"
                and owner is not None and panel._owner is owner and runner.cancel()):
            if self._runner is runner and self._pending_kind == "local_udp" and self._udp_owner is owner:
                panel.stop(owner)

    def _finish_udp(self, value, *, failed: bool = False) -> None:
        owner, self._udp_owner = self._udp_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is UdpEndpointReadResult and value.owner is owner and valid_udp_endpoint(value.snapshot):
            result = value.snapshot
        elif failed:
            result = UdpEndpointSnapshot()
        elif value is not None:
            result = UdpEndpointSnapshot("malformed")
        else:
            result = None
        self.scenario_page.local_udp.finish(owner, result)

    def _on_route_pref_requested(self, index: str, family: str) -> None:
        runner, page = self._runner, self.scenario_page
        panel = page.route_preferences
        pending, prior_owner = self._pending_kind, self._route_pref_owner
        if self._closing or runner.busy or pending or prior_owner is not None:
            self.toast.show_message(t("route_pref.busy"))
            return
        if normalize_index(index) is None or normalize_family(family) is None:
            return
        owner = object()
        if not self._peer_begin(panel.begin, owner, index, family):
            return
        # Rendering a dialog can reenter another admission. Recheck the owner and inputs.
        if (self._closing or self._runner is not runner or self.scenario_page is not page
                or page.route_preferences is not panel or runner.busy or self._pending_kind != pending
                or self._route_pref_owner is not prior_owner or panel._owner is not owner
                or not panel._valid or panel._index != index or panel._family != family
                or panel.index_input.toPlainText() != index or panel.selected_family() != family):
            if panel._owner is owner:
                panel.finish(owner, None)
            return
        self._route_pref_owner = owner
        self._pending_kind = "route_preferences"
        if not runner.run(read_owned_route_preferences, owner=owner, index=index, family=family):
            if self._route_pref_owner is owner and self._pending_kind == "route_preferences":
                self._pending_kind = ""
                self._finish_route_pref(None, failed=True)

    def _on_route_pref_stop_requested(self) -> None:
        runner, panel, owner = self._runner, self.scenario_page.route_preferences, self._route_pref_owner
        if (not self._closing and self._pending_kind == "route_preferences"
                and owner is not None and panel._owner is owner and runner.cancel()):
            if self._runner is runner and self._pending_kind == "route_preferences" and self._route_pref_owner is owner:
                panel.stop(owner)

    def _finish_route_pref(self, value, *, failed: bool = False) -> None:
        owner, self._route_pref_owner = self._route_pref_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is RoutePreferenceReadResult and value.owner is owner and valid_route_preferences(value.snapshot):
            result = value.snapshot
        elif failed:
            result = RoutePreferenceSnapshot()
        elif value is not None:
            result = RoutePreferenceSnapshot("malformed")
        else:
            result = None
        self.scenario_page.route_preferences.finish(owner, result)

    def _on_dns_reg_requested(self, index: str) -> None:
        runner, page = self._runner, self.scenario_page
        panel = page.dns_registration
        pending, prior_owner = self._pending_kind, self._dns_reg_owner
        if self._closing:
            return
        if runner.busy or pending or prior_owner is not None:
            self.toast.show_message(t("dns_reg.busy"))
            return
        if normalize_dns_reg_index(index) is None:
            return
        owner = object()
        if not self._peer_begin(panel.begin, owner, index):
            return
        # Rendering a dialog can reenter another admission. Recheck the owner and inputs.
        if (self._closing or self._runner is not runner or self.scenario_page is not page
                or page.dns_registration is not panel or runner.busy or self._pending_kind != pending
                or self._dns_reg_owner is not prior_owner or panel._owner is not owner
                or not panel._valid or panel._index != index or panel._invalid_paste
                or panel.index_input.toPlainText() != index):
            if panel._owner is owner:
                panel.finish(owner, None, render=not self._closing)
            return
        self._dns_reg_owner = owner
        self._pending_kind = "dns_registration"
        if not runner.run(read_owned_dns_registration, owner=owner, index=index):
            if self._dns_reg_owner is owner and self._pending_kind == "dns_registration":
                self._pending_kind = ""
                self._finish_dns_reg(None, failed=True)

    def _on_dns_reg_stop_requested(self) -> None:
        runner, panel, owner = self._runner, self.scenario_page.dns_registration, self._dns_reg_owner
        if (not self._closing and self._pending_kind == "dns_registration"
                and owner is not None and panel._owner is owner and runner.cancel()):
            if self._runner is runner and self._pending_kind == "dns_registration" and self._dns_reg_owner is owner:
                panel.stop(owner)

    def _finish_dns_reg(self, value, *, failed: bool = False) -> None:
        owner, self._dns_reg_owner = self._dns_reg_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is DnsRegistrationReadResult and value.owner is owner and valid_dns_registration(value.snapshot):
            result = value.snapshot
        elif failed:
            result = DnsRegistrationSnapshot()
        elif value is not None:
            result = DnsRegistrationSnapshot("malformed")
        else:
            result = None
        self.scenario_page.dns_registration.finish(owner, result, render=not self._closing)

    def _on_dns_cache_requested(self, entry: str) -> None:
        runner, page = self._runner, self.scenario_page
        panel = page.dns_cache
        pending, prior_owner = self._pending_kind, self._dns_cache_owner
        if self._closing:
            return
        if runner.busy or pending or prior_owner is not None:
            self.toast.show_message(t("dns_cache.busy"))
            return
        if normalize_cache_entry(entry) is None:
            return
        owner = object()
        if not self._peer_begin(panel.begin, owner, entry):
            return
        # Rendering a dialog can reenter another admission. Recheck the owner and inputs.
        if (self._closing or self._runner is not runner or self.scenario_page is not page
                or page.dns_cache is not panel or runner.busy or self._pending_kind != pending
                or self._dns_cache_owner is not prior_owner or panel._owner is not owner
                or not panel._valid or panel._entry != entry or panel._invalid_paste
                or panel.entry_input.toPlainText() != entry):
            if panel._owner is owner:
                panel.finish(owner, None, render=not self._closing)
            return
        self._dns_cache_owner = owner
        self._pending_kind = "dns_cache"
        if not runner.run(read_owned_dns_cache, owner=owner, entry=entry):
            if self._dns_cache_owner is owner and self._pending_kind == "dns_cache":
                self._pending_kind = ""
                self._finish_dns_cache(None, failed=True)

    def _on_dns_cache_stop_requested(self) -> None:
        runner, panel, owner = self._runner, self.scenario_page.dns_cache, self._dns_cache_owner
        if (not self._closing and self._pending_kind == "dns_cache"
                and owner is not None and panel._owner is owner and runner.cancel()):
            if self._runner is runner and self._pending_kind == "dns_cache" and self._dns_cache_owner is owner:
                panel.stop(owner)

    def _finish_dns_cache(self, value, *, failed: bool = False) -> None:
        owner, self._dns_cache_owner = self._dns_cache_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is DnsCacheReadResult and value.owner is owner and valid_dns_cache(value.snapshot):
            result = value.snapshot
        elif failed:
            result = DnsCacheSnapshot()
        elif value is not None:
            result = DnsCacheSnapshot("malformed")
        else:
            result = None
        self.scenario_page.dns_cache.finish(owner, result, render=not self._closing)

    def _on_ipv4_neighbor_requested(self, entry: str, index: str) -> None:
        runner, page = self._runner, self.scenario_page
        panel = page.ipv4_neighbor
        pending, prior_owner = self._pending_kind, self._ipv4_neighbor_owner
        if self._closing:
            return
        if runner.busy or pending or prior_owner is not None:
            self.toast.show_message(t("ipv4_neighbor.busy"))
            return
        if normalize_private_ipv4(entry) is None or normalize_neighbor_index(index) is None:
            return
        owner = object()
        if not self._peer_begin(panel.begin, owner, entry, index):
            return
        # Rendering a dialog can reenter another admission. Recheck the owner and inputs.
        if (self._closing or self._runner is not runner or self.scenario_page is not page
                or page.ipv4_neighbor is not panel or runner.busy or self._pending_kind != pending
                or self._ipv4_neighbor_owner is not prior_owner or panel._owner is not owner
                or not panel._valid or panel._entry != entry or panel._index != index
                or not panel._valid_inputs(entry, index) or panel.entry_input.toPlainText() != entry
                or panel.index_input.toPlainText() != index):
            if panel._owner is owner:
                panel.finish(owner, None, render=not self._closing)
            return
        self._ipv4_neighbor_owner = owner
        self._pending_kind = "ipv4_neighbor"
        if not runner.run(read_owned_ipv4_neighbor, owner=owner, target=entry, index=index):
            if self._ipv4_neighbor_owner is owner and self._pending_kind == "ipv4_neighbor":
                self._pending_kind = ""
                self._finish_ipv4_neighbor(None, failed=True)

    def _on_ipv4_neighbor_stop_requested(self) -> None:
        runner, panel, owner = self._runner, self.scenario_page.ipv4_neighbor, self._ipv4_neighbor_owner
        if (not self._closing and self._pending_kind == "ipv4_neighbor"
                and owner is not None and panel._owner is owner and runner.cancel()):
            if self._runner is runner and self._pending_kind == "ipv4_neighbor" and self._ipv4_neighbor_owner is owner:
                panel.stop(owner)

    def _finish_ipv4_neighbor(self, value, *, failed: bool = False) -> None:
        owner, self._ipv4_neighbor_owner = self._ipv4_neighbor_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is IPv4NeighborReadResult and value.owner is owner and valid_ipv4_neighbor(value.snapshot):
            result = value.snapshot
        elif failed:
            result = IPv4NeighborSnapshot()
        elif value is not None:
            result = IPv4NeighborSnapshot("malformed")
        else:
            result = None
        self.scenario_page.ipv4_neighbor.finish(owner, result, render=not self._closing)

    def _on_dhcp_client_service_requested(self) -> None:
        runner, page = self._runner, self.scenario_page
        panel = page.dhcp_client_service
        pending, prior_owner = self._pending_kind, self._dhcp_client_service_owner
        if self._closing:
            return
        if runner.busy or pending or prior_owner is not None:
            self.toast.show_message(t("dhcp_client_service.busy"))
            return
        owner = object()
        if not self._peer_begin(panel.begin, owner):
            return
        # Rendering can reenter another admission. Recheck owner and task.
        if (self._closing or self._runner is not runner or self.scenario_page is not page
                or page.dhcp_client_service is not panel or runner.busy or self._pending_kind != pending
                or self._dhcp_client_service_owner is not prior_owner or panel._owner is not owner
                or not panel._valid or panel._dialog is not None):
            if panel._owner is owner:
                panel.finish(owner, None, render=not self._closing)
            return
        self._dhcp_client_service_owner = owner
        self._pending_kind = "dhcp_client_service"
        if not runner.run(read_owned_dhcp_client_service, owner=owner):
            if self._dhcp_client_service_owner is owner and self._pending_kind == "dhcp_client_service":
                self._pending_kind = ""
                self._finish_dhcp_client_service(None, failed=True)

    def _on_dhcp_client_service_stop_requested(self) -> None:
        runner, panel, owner = self._runner, self.scenario_page.dhcp_client_service, self._dhcp_client_service_owner
        if (not self._closing and self._pending_kind == "dhcp_client_service"
                and owner is not None and panel._owner is owner and runner.cancel()):
            if self._runner is runner and self._pending_kind == "dhcp_client_service" and self._dhcp_client_service_owner is owner:
                panel.stop(owner)

    def _finish_dhcp_client_service(self, value, *, failed: bool = False) -> None:
        owner, self._dhcp_client_service_owner = self._dhcp_client_service_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is DhcpClientServiceReadResult and value.owner is owner and valid_dhcp_client_service(value.snapshot):
            result = value.snapshot
        elif failed:
            result = DhcpClientServiceSnapshot()
        elif value is not None:
            result = DhcpClientServiceSnapshot("malformed")
        else:
            result = None
        self.scenario_page.dhcp_client_service.finish(owner, result, render=not self._closing)

    def _on_remote_tcp_requested(self, entry: str, port: str) -> None:
        runner, page = self._runner, self.scenario_page
        panel = page.remote_tcp
        pending, prior_owner = self._pending_kind, self._remote_tcp_owner
        if self._closing:
            return
        if runner.busy or pending or prior_owner is not None:
            self.toast.show_message(t("remote_tcp.busy"))
            return
        if normalize_remote_ipv4(entry) is None or normalize_port(port) is None:
            return
        owner = object()
        if not self._peer_begin(panel.begin, owner, entry, port):
            return
        # Recheck exact input and provisional ownership after synchronous render.
        if (self._closing or self._runner is not runner or self.scenario_page is not page
                or page.remote_tcp is not panel or runner.busy or self._pending_kind != pending
                or self._remote_tcp_owner is not prior_owner or panel._owner is not owner
                or not panel._valid or panel._dialog is not None or panel._entry != entry or panel._port != port
                or not panel._valid_inputs(entry, port) or panel.entry_input.toPlainText() != entry
                or panel.port_input.toPlainText() != port):
            if panel._owner is owner:
                panel.finish(owner, None, render=not self._closing)
            return
        self._remote_tcp_owner = owner
        self._pending_kind = "remote_tcp"
        if not runner.run(read_owned_remote_tcp, owner=owner, target=entry, port=port):
            if self._remote_tcp_owner is owner and self._pending_kind == "remote_tcp":
                self._pending_kind = ""
                self._finish_remote_tcp(None, failed=True)

    def _on_remote_tcp_stop_requested(self) -> None:
        runner, panel, owner = self._runner, self.scenario_page.remote_tcp, self._remote_tcp_owner
        if self._closing:
            return
        if owner is None:
            # The Stop control can become enabled during begin's render,
            # before the main owner is published. Invalidate it immediately.
            provisional = panel._owner
            if provisional is not None and panel._state == "reading":
                panel.stop(provisional)
            return
        if (self._pending_kind == "remote_tcp"
                and panel._owner is owner and runner.cancel()):
            if self._runner is runner and self._pending_kind == "remote_tcp" and self._remote_tcp_owner is owner:
                panel.stop(owner)

    def _finish_remote_tcp(self, value, *, failed: bool = False) -> None:
        owner, self._remote_tcp_owner = self._remote_tcp_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is RemoteTcpReadResult and value.owner is owner and valid_remote_tcp(value.snapshot):
            result = value.snapshot
        elif failed:
            result = RemoteTcpSnapshot()
        elif value is not None:
            result = RemoteTcpSnapshot("malformed")
        else:
            result = None
        self.scenario_page.remote_tcp.finish(owner, result, render=not self._closing)

    def _on_wlan_radio_requested(self, entry: str) -> None:
        runner, page = self._runner, self.scenario_page
        panel = page.wlan_radio
        pending, prior_owner = self._pending_kind, self._wlan_radio_owner
        if self._closing:
            return
        if wlan_radio_session_blocked():
            panel._render()
            self._refresh_wlan_latch(page, panel)
            return
        if runner.busy or pending or prior_owner is not None:
            self.toast.show_message(t("wlan_radio.busy"))
            return
        if not valid_wlan_guid(entry):
            return
        owner = object()
        if not self._peer_begin(panel.begin, owner, entry):
            self._refresh_wlan_latch(page, panel)
            return
        # Recheck the exact input, owner, latch and task after synchronous rendering.
        if (self._closing or self._runner is not runner or self.scenario_page is not page
                or page.wlan_radio is not panel or runner.busy or self._pending_kind != pending
                or self._wlan_radio_owner is not prior_owner or panel._owner is not owner
                or not panel._valid or panel._entry != entry or panel._dialog is not None
                or wlan_radio_session_blocked() or not panel._valid_input(entry)
                or panel.entry_input.toPlainText() != entry):
            if panel._owner is owner:
                panel.finish(owner, None, render=not self._closing)
            self._refresh_wlan_latch(page, panel)
            return
        self._wlan_radio_owner = owner
        self._pending_kind = "wlan_radio"
        if not runner.run(read_owned_wlan_radio, owner=owner, interface_guid=entry):
            if self._wlan_radio_owner is owner and self._pending_kind == "wlan_radio":
                self._pending_kind = ""
                self._finish_wlan_radio(None, failed=True)

    def _on_wlan_radio_stop_requested(self) -> None:
        runner, panel, owner = self._runner, self.scenario_page.wlan_radio, self._wlan_radio_owner
        if self._closing:
            return
        if owner is None:
            # begin() can synchronously render an enabled Stop before main
            # publishes its owner/pending lane. Invalidate that provisional
            # owner; the post-begin guard then refuses to start the worker.
            provisional = panel._owner
            if provisional is not None and panel._state == "reading":
                panel.stop(provisional)
            return
        if (self._pending_kind == "wlan_radio"
                and panel._owner is owner and runner.cancel()):
            if self._runner is runner and self._pending_kind == "wlan_radio" and self._wlan_radio_owner is owner:
                panel.stop(owner)

    def _finish_wlan_radio(self, value, *, failed: bool = False) -> None:
        owner, self._wlan_radio_owner = self._wlan_radio_owner, None
        if owner is None:
            return
        page = self.scenario_page
        panel = page.wlan_radio
        if self._closing:
            result = None
        elif type(value) is WlanRadioReadResult and value.owner is owner and valid_wlan_radio(value.snapshot):
            result = value.snapshot
        elif failed:
            result = WlanRadioSnapshot()
        elif value is not None:
            result = WlanRadioSnapshot("malformed")
        else:
            result = None
        panel.finish(owner, result, render=not self._closing)
        self._refresh_wlan_latch(page, panel)

    def _on_wlan_phy_requested(self, entry: str) -> None:
        runner, page = self._runner, self.scenario_page
        panel = page.wlan_phy
        pending, prior_owner = self._pending_kind, self._wlan_phy_owner
        if self._closing:
            return
        if wlan_radio_session_blocked():
            panel._render()
            self._refresh_wlan_latch(page, panel)
            return
        if runner.busy or pending or prior_owner is not None:
            self.toast.show_message(t("wlan_phy.busy"))
            return
        if not valid_wlan_guid(entry):
            return
        owner = object()
        if not self._peer_begin(panel.begin, owner, entry):
            self._refresh_wlan_latch(page, panel)
            return
        # Recheck the exact input, owner, latch and task after synchronous rendering.
        if (self._closing or self._runner is not runner or self.scenario_page is not page
                or page.wlan_phy is not panel or runner.busy or self._pending_kind != pending
                or self._wlan_phy_owner is not prior_owner or panel._owner is not owner
                or not panel._valid or panel._entry != entry or panel._dialog is not None
                or wlan_radio_session_blocked() or not panel._valid_input(entry)
                or panel.entry_input.toPlainText() != entry):
            if panel._owner is owner:
                panel.finish(owner, None, render=not self._closing)
            self._refresh_wlan_latch(page, panel)
            return
        self._wlan_phy_owner = owner
        self._pending_kind = "wlan_phy"
        if not runner.run(read_owned_wlan_phy, owner=owner, interface_guid=entry):
            if self._wlan_phy_owner is owner and self._pending_kind == "wlan_phy":
                self._pending_kind = ""
                self._finish_wlan_phy(None, failed=True)

    def _on_wlan_phy_stop_requested(self) -> None:
        runner, panel, owner = self._runner, self.scenario_page.wlan_phy, self._wlan_phy_owner
        if self._closing:
            return
        if owner is None:
            # begin() can synchronously render an enabled Stop before main
            # publishes its owner/pending lane. Invalidate that provisional
            # owner; the post-begin guard then refuses to start the worker.
            provisional = panel._owner
            if provisional is not None and panel._state == "reading":
                panel.stop(provisional)
            return
        if (self._pending_kind == "wlan_phy"
                and panel._owner is owner and runner.cancel()):
            if self._runner is runner and self._pending_kind == "wlan_phy" and self._wlan_phy_owner is owner:
                panel.stop(owner)

    def _finish_wlan_phy(self, value, *, failed: bool = False) -> None:
        owner, self._wlan_phy_owner = self._wlan_phy_owner, None
        if owner is None:
            return
        page = self.scenario_page
        panel = page.wlan_phy
        if self._closing:
            result = None
        elif type(value) is WlanPhyReadResult and value.owner is owner and valid_wlan_phy(value.snapshot):
            result = value.snapshot
        elif failed:
            result = WlanPhySnapshot()
        elif value is not None:
            result = WlanPhySnapshot("malformed")
        else:
            result = None
        panel.finish(owner, result, render=not self._closing)
        self._refresh_wlan_latch(page, panel)

    def _on_wlan_autoconfig_requested(self, entry: str) -> None:
        runner, page = self._runner, self.scenario_page
        panel = page.wlan_autoconfig
        pending, prior_owner = self._pending_kind, self._wlan_autoconfig_owner
        if self._closing:
            return
        if wlan_radio_session_blocked():
            panel._render()
            self._refresh_wlan_latch(page, panel)
            return
        if runner.busy or pending or prior_owner is not None:
            self.toast.show_message(t("wlan_autoconfig.busy"))
            return
        if not valid_wlan_guid(entry):
            return
        owner = object()
        if not self._peer_begin(panel.begin, owner, entry):
            self._refresh_wlan_latch(page, panel)
            return
        # Recheck the exact input, owner, latch and task after synchronous rendering.
        if (self._closing or self._runner is not runner or self.scenario_page is not page
                or page.wlan_autoconfig is not panel or runner.busy or self._pending_kind != pending
                or self._wlan_autoconfig_owner is not prior_owner or panel._owner is not owner
                or not panel._valid or panel._entry != entry or panel._dialog is not None
                or wlan_radio_session_blocked() or not panel._valid_input(entry)
                or panel.entry_input.toPlainText() != entry):
            if panel._owner is owner:
                panel.finish(owner, None, render=not self._closing)
            self._refresh_wlan_latch(page, panel)
            return
        self._wlan_autoconfig_owner = owner
        self._pending_kind = "wlan_autoconfig"
        if not runner.run(read_owned_wlan_autoconfig, owner=owner, interface_guid=entry):
            if self._wlan_autoconfig_owner is owner and self._pending_kind == "wlan_autoconfig":
                self._pending_kind = ""
                self._finish_wlan_autoconfig(None, failed=True)

    def _on_wlan_autoconfig_stop_requested(self) -> None:
        runner, panel, owner = self._runner, self.scenario_page.wlan_autoconfig, self._wlan_autoconfig_owner
        if self._closing:
            return
        if owner is None:
            # begin() can synchronously render an enabled Stop before main
            # publishes its owner/pending lane. Invalidate that provisional
            # owner; the post-begin guard then refuses to start the worker.
            provisional = panel._owner
            if provisional is not None and panel._state == "reading":
                panel.stop(provisional)
            return
        if (self._pending_kind == "wlan_autoconfig"
                and panel._owner is owner and runner.cancel()):
            if self._runner is runner and self._pending_kind == "wlan_autoconfig" and self._wlan_autoconfig_owner is owner:
                panel.stop(owner)

    def _finish_wlan_autoconfig(self, value, *, failed: bool = False) -> None:
        owner, self._wlan_autoconfig_owner = self._wlan_autoconfig_owner, None
        if owner is None:
            return
        page = self.scenario_page
        panel = page.wlan_autoconfig
        if self._closing:
            result = None
        elif type(value) is WlanAutoConfigReadResult and value.owner is owner and valid_wlan_autoconfig(value.snapshot):
            result = value.snapshot
        elif failed:
            result = WlanAutoConfigSnapshot()
        elif value is not None:
            result = WlanAutoConfigSnapshot("malformed")
        else:
            result = None
        panel.finish(owner, result, render=not self._closing)
        self._refresh_wlan_latch(page, panel)

    def _peer_begin(self, begin, *args):
        """Reserve the synchronous pre-pending render of an existing peer."""
        self._peer_admission_depth += 1
        try:
            return begin(*args)
        finally:
            self._peer_admission_depth -= 1

    def _on_port_exclusion_requested(self, entry: str, generation: object) -> None:
        runner, page = self._runner, self.scenario_page
        panel = page.port_exclusion
        if self._closing or self.stack.currentIndex() != self.PAGE_SCENARIO or not panel.isVisible():
            return
        if not runner.sensitive_admissible:
            seal_port_exclusion_session()
        if QApplication.activeModalWidget() is not None or port_exclusion_session_blocked():
            panel._render()
            return
        if (runner.busy or self._pending_kind or self._port_exclusion_lane is not None
                or self._peer_admission_depth):
            self.toast.show_message(t("port_exclusion_member.busy"))
            return
        try:
            owner, cancel = object(), Event()
        except Exception:
            return
        if not panel.begin(owner, entry, generation):
            return
        # Synchronous render can reenter Stop, edits, navigation or task start.
        if (self._closing or self._runner is not runner or self.scenario_page is not page
                or page.port_exclusion is not panel or self.stack.currentIndex() != self.PAGE_SCENARIO
                or runner.busy or self._pending_kind or self._port_exclusion_lane is not None
                or self._peer_admission_depth or not runner.sensitive_admissible
                or port_exclusion_session_blocked() or not panel.current(owner, entry, generation)):
            if not runner.sensitive_admissible:
                seal_port_exclusion_session()
            panel.finish(owner, None, render=not self._closing, accept=False)
            return
        lane = (runner, page, panel, owner, entry, generation, cancel)
        self._port_exclusion_lane = lane
        self._pending_kind = "port_exclusion"
        disposition = runner.run_sensitive(read_port_exclusion, request_token=owner,
                                           owner=owner, port=entry, cancel=cancel)
        if self._port_exclusion_lane is not lane or self._pending_kind != "port_exclusion":
            return
        if disposition == "uncertain":
            self._on_port_exclusion_quarantined(owner)
        elif disposition != "started":
            # Refusal is before the sensitive pool.start call. No fallback.
            seal_port_exclusion_session()
            self._pending_kind = ""
            self._finish_port_exclusion(None, failed=True)

    def _on_port_exclusion_quarantined(self, owner: object) -> None:
        lane = self._port_exclusion_lane
        if (lane is None or lane[3] is not owner or lane[0] is not self._runner
                or self._pending_kind != "port_exclusion"):
            return
        runner, page, panel, current, entry, generation, cancel = lane
        seal_port_exclusion_session()
        cancel.set()
        runner.cancel()
        # Retain the exact lane/pending/busy gate; no fake task completion.
        panel.quarantine(owner)
        if self._closing:
            self._closing = False
            self.setEnabled(True)
        self._set_status(t("port_exclusion_member.quarantined"))

    def _on_port_exclusion_stop_requested(self, owner: object) -> None:
        if self._closing or owner is None:
            return
        lane = self._port_exclusion_lane
        if lane is None:
            # Provisional begin has not yet published a worker. A synchronous
            # Stop invalidates its generation; no native request is admitted.
            panel = self.scenario_page.port_exclusion
            if panel._owner is owner:
                panel.stop(owner)
            return
        runner, page, panel, current, entry, generation, cancel = lane
        if (owner is not current or panel._owner is not owner
                or self._runner is not runner or self._pending_kind != "port_exclusion"):
            return
        # TaskRunner.cancel owns a different Event; explicitly cancel this
        # exact native request before asking the runner to discard its result.
        panel.stop(owner, render=False)
        cancel.set()
        runner.cancel()
        if self._port_exclusion_lane is lane and not self._closing:
            if runner.sensitive_quarantined:
                panel.quarantine(owner)
            else:
                panel._render()

    def _finish_port_exclusion(self, value, *, failed: bool = False) -> None:
        lane, self._port_exclusion_lane = self._port_exclusion_lane, None
        if lane is None:
            return
        runner, page, panel, owner, entry, generation, cancel = lane
        if failed and self._runner is runner:
            # A sensitive scheduler/worker failure outside read_for_ui has
            # no verified native receipt. Seal this exact feature lane.
            seal_port_exclusion_session()
        same = (not self._closing and self._runner is runner and self.scenario_page is page
                and page.port_exclusion is panel and self.stack.currentIndex() == self.PAGE_SCENARIO)
        accepted = same and not cancel.is_set() and panel.current(owner, entry, generation)
        if (type(value) is ExclusionReadResult and value.owner is owner
                and valid_port_exclusion(value.snapshot)):
            result = value.snapshot
        elif failed:
            result = ExclusionSnapshot()
        elif value is not None:
            result = ExclusionSnapshot("malformed")
        else:
            result = None
        panel.finish(owner, result, render=same, accept=accepted)

    def _refresh_wlan_latch(self, page, source) -> None:
        """Reflect the shared permanent native latch in all independent peer panels."""
        if self._closing or self.scenario_page is not page or not wlan_radio_session_blocked():
            return
        peers = (("wlan_radio", page.wlan_radio), ("wlan_phy", page.wlan_phy),
                 ("wlan_autoconfig", page.wlan_autoconfig))
        if not any(source is panel for _, panel in peers):
            return
        for name, panel in peers:
            if (self._closing or self.scenario_page is not page or not wlan_radio_session_blocked()
                    or getattr(page, name, None) is not panel):
                return
            if panel is not source:
                # Rendering can reject a peer dialog or reenter another lane;
                # never touch a replacement page, only its latch presentation.
                panel._render()

    def _on_rsc_status_requested(self) -> None:
        runner, page = self._runner, self.scenario_page
        panel = page.rsc_status
        pending, prior_owner = self._pending_kind, self._rsc_status_owner
        if self._closing:
            return
        if runner.busy or pending or prior_owner is not None:
            self.toast.show_message(t("rsc_status.busy"))
            return
        owner = object()
        if not self._peer_begin(panel.begin, owner):
            return
        # Rendering can reenter another admission. Recheck owner and task.
        if (self._closing or self._runner is not runner or self.scenario_page is not page
                or page.rsc_status is not panel or runner.busy or self._pending_kind != pending
                or self._rsc_status_owner is not prior_owner or panel._owner is not owner
                or not panel._valid or panel._dialog is not None):
            if panel._owner is owner:
                panel.finish(owner, None, render=not self._closing)
            return
        self._rsc_status_owner = owner
        self._pending_kind = "rsc_status"
        if not runner.run(read_owned_rsc, owner=owner):
            if self._rsc_status_owner is owner and self._pending_kind == "rsc_status":
                self._pending_kind = ""
                self._finish_rsc_status(None, failed=True)

    def _on_rsc_status_stop_requested(self) -> None:
        runner, panel, owner = self._runner, self.scenario_page.rsc_status, self._rsc_status_owner
        if (not self._closing and self._pending_kind == "rsc_status"
                and owner is not None and panel._owner is owner and runner.cancel()):
            if self._runner is runner and self._pending_kind == "rsc_status" and self._rsc_status_owner is owner:
                panel.stop(owner)

    def _finish_rsc_status(self, value, *, failed: bool = False) -> None:
        owner, self._rsc_status_owner = self._rsc_status_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is RscReadResult and value.owner is owner and valid_rsc_status(value.snapshot):
            result = value.snapshot
        elif failed:
            result = RscSnapshot()
        elif value is not None:
            result = RscSnapshot("malformed")
        else:
            result = None
        self.scenario_page.rsc_status.finish(owner, result, render=not self._closing)

    def _on_prefix_precedence_requested(self) -> None:
        runner, page = self._runner, self.scenario_page
        panel = page.prefix_precedence
        pending, prior_owner = self._pending_kind, self._prefix_precedence_owner
        if self._closing:
            return
        if runner.busy or pending or prior_owner is not None:
            self.toast.show_message(t("prefix_precedence.busy"))
            return
        owner = object()
        if not self._peer_begin(panel.begin, owner):
            return
        # Rendering can synchronously stop, clear, close or admit another task.
        if (self._closing or self._runner is not runner or self.scenario_page is not page
                or page.prefix_precedence is not panel or runner.busy or self._pending_kind != pending
                or self._prefix_precedence_owner is not prior_owner or panel._owner is not owner
                or not panel._valid or panel._dialog is not None):
            if panel._owner is owner:
                panel.finish(owner, None, render=not self._closing)
            return
        self._prefix_precedence_owner = owner
        self._pending_kind = "prefix_precedence"
        if not runner.run(read_owned_prefix_precedence, owner=owner):
            if self._prefix_precedence_owner is owner and self._pending_kind == "prefix_precedence":
                self._pending_kind = ""
                self._finish_prefix_precedence(None, failed=True)

    def _on_prefix_precedence_stop_requested(self) -> None:
        runner, panel, owner = self._runner, self.scenario_page.prefix_precedence, self._prefix_precedence_owner
        if self._closing:
            return
        if owner is None:
            # Stop may become enabled before begin's render returns.
            provisional = panel._owner
            if provisional is not None and panel._state == "reading":
                panel.stop(provisional)
            return
        if (self._pending_kind == "prefix_precedence"
                and panel._owner is owner and runner.cancel()):
            if self._runner is runner and self._pending_kind == "prefix_precedence" and self._prefix_precedence_owner is owner:
                panel.stop(owner)

    def _finish_prefix_precedence(self, value, *, failed: bool = False) -> None:
        owner, self._prefix_precedence_owner = self._prefix_precedence_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is PrefixPrecedenceReadResult and value.owner is owner and valid_prefix_precedence(value.snapshot):
            result = value.snapshot
        elif failed:
            result = PrefixPrecedenceSnapshot()
        elif value is not None:
            result = PrefixPrecedenceSnapshot("malformed")
        else:
            result = None
        self.scenario_page.prefix_precedence.finish(owner, result, render=not self._closing)

    def _on_ncsi_probe_requested(self) -> None:
        runner, page = self._runner, self.scenario_page
        panel = page.ncsi_probe
        pending, prior_owner = self._pending_kind, self._ncsi_probe_owner
        if self._closing:
            return
        if ncsi_session_blocked():
            panel._render()
            return
        if runner.busy or pending or prior_owner is not None:
            self.toast.show_message(t("ncsi_probe.task_busy"))
            return
        owner = object()
        if not self._peer_begin(panel.begin, owner):
            return
        # Rendering can synchronously stop, clear, close or admit another task.
        if (self._closing or self._runner is not runner or self.scenario_page is not page
                or page.ncsi_probe is not panel or runner.busy or self._pending_kind != pending
                or self._ncsi_probe_owner is not prior_owner or panel._owner is not owner
                or not panel._valid or panel._dialog is not None or ncsi_session_blocked()):
            if panel._owner is owner:
                panel.finish(owner, None, render=not self._closing)
            return
        self._ncsi_probe_owner = owner
        self._pending_kind = "ncsi_probe"
        if not runner.run(read_owned_ncsi_probe_config, owner=owner):
            if self._ncsi_probe_owner is owner and self._pending_kind == "ncsi_probe":
                self._pending_kind = ""
                self._finish_ncsi_probe(None, failed=True)

    def _on_ncsi_probe_stop_requested(self) -> None:
        runner, panel, owner = self._runner, self.scenario_page.ncsi_probe, self._ncsi_probe_owner
        if self._closing:
            return
        if owner is None:
            # Stop may become enabled before begin's render returns.
            provisional = panel._owner
            if provisional is not None and panel._state == "reading":
                panel.stop(provisional)
            return
        if (self._pending_kind == "ncsi_probe"
                and panel._owner is owner and runner.cancel()):
            if self._runner is runner and self._pending_kind == "ncsi_probe" and self._ncsi_probe_owner is owner:
                panel.stop(owner)

    def _finish_ncsi_probe(self, value, *, failed: bool = False) -> None:
        owner, self._ncsi_probe_owner = self._ncsi_probe_owner, None
        if owner is None:
            return
        malformed = False
        if self._closing:
            result = None
        elif type(value) is NcsiProbeReadResult and value.owner is owner and valid_ncsi_probe(value.snapshot):
            result = value.snapshot
        elif failed:
            result = NcsiProbeSnapshot()
        elif value is not None:
            result = None
            malformed = True
        else:
            result = None
        self.scenario_page.ncsi_probe.finish(owner, result, malformed=malformed, render=not self._closing)

    def _on_smb_policy_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("smb_policy.busy"))
            return
        owner = object()
        if not self._peer_begin(self.scenario_page.begin_smb_policy, owner):
            return
        self._smb_owner = owner
        self._pending_kind = "smb_policy"
        if not self._runner.run(read_owned_policy, owner=owner):
            self._pending_kind = ""
            self._finish_smb_policy(None, failed=True)

    def _on_smb_policy_stop_requested(self) -> None:
        if self._pending_kind == "smb_policy" and self._runner.cancel():
            self.scenario_page.stop_smb_policy(self._smb_owner)

    def _finish_smb_policy(self, value, *, failed: bool = False) -> None:
        owner, self._smb_owner = self._smb_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is SmbReadResult and value.owner is owner and valid_smb_policy(value.policy):
            result = value.policy
        elif failed or value is not None:
            result = SmbClientPolicy()
        else:
            result = None
        self.scenario_page.finish_smb_policy(owner, result)

    def _on_discovery_services_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("discovery_services.busy"))
            return
        owner = object()
        if not self._peer_begin(self.scenario_page.begin_discovery_services, owner):
            return
        self._discovery_owner = owner
        self._pending_kind = "discovery_services"
        if not self._runner.run(read_owned_discovery_services, owner=owner):
            self._pending_kind = ""
            self._finish_discovery_services(None, failed=True)

    def _on_discovery_services_stop_requested(self) -> None:
        if self._pending_kind == "discovery_services" and self._runner.cancel():
            self.scenario_page.stop_discovery_services(self._discovery_owner)

    def _finish_discovery_services(self, value, *, failed: bool = False) -> None:
        owner, self._discovery_owner = self._discovery_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is DiscoveryReadResult and value.owner is owner and valid_discovery_services(value.snapshot):
            result = value.snapshot
        elif failed or value is not None:
            result = DiscoveryServiceSnapshot()
        else:
            result = None
        self.scenario_page.finish_discovery_services(owner, result)

    def _on_protocol_bindings_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("protocol_bindings.busy"))
            return
        owner = object()
        if not self._peer_begin(self.scenario_page.begin_protocol_bindings, owner):
            return
        self._binding_owner = owner
        self._pending_kind = "protocol_bindings"
        if not self._runner.run(read_owned_bindings, owner=owner):
            self._pending_kind = ""
            self._finish_protocol_bindings(None, failed=True)

    def _on_protocol_bindings_stop_requested(self) -> None:
        if self._pending_kind == "protocol_bindings" and self._runner.cancel():
            self.scenario_page.stop_protocol_bindings(self._binding_owner)

    def _finish_protocol_bindings(self, value, *, failed: bool = False) -> None:
        owner, self._binding_owner = self._binding_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is BindingReadResult and value.owner is owner and valid_binding_snapshot(value.snapshot):
            result = value.snapshot
        elif failed:
            result = BindingSnapshot()
        elif value is not None:
            result = BindingSnapshot("malformed")
        else:
            result = None
        self.scenario_page.finish_protocol_bindings(owner, result)

    def _on_ipv6_global_policy_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("ipv6_global_policy.busy"))
            return
        owner = object()
        if not self._peer_begin(self.scenario_page.begin_ipv6_global_policy, owner):
            return
        self._ipv6_policy_owner = owner
        self._pending_kind = "ipv6_global_policy"
        if not self._runner.run(read_owned_ipv6_policy, owner=owner):
            self._pending_kind = ""
            self._finish_ipv6_global_policy(None, failed=True)

    def _on_ipv6_global_policy_stop_requested(self) -> None:
        if self._pending_kind == "ipv6_global_policy" and self._runner.cancel():
            self.scenario_page.stop_ipv6_global_policy(self._ipv6_policy_owner)

    def _finish_ipv6_global_policy(self, value, *, failed: bool = False) -> None:
        owner, self._ipv6_policy_owner = self._ipv6_policy_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is IPv6PolicyReadResult and value.owner is owner and valid_ipv6_policy(value.snapshot):
            result = value.snapshot
        elif failed:
            result = IPv6PolicySnapshot()
        elif value is not None:
            result = IPv6PolicySnapshot("malformed")
        else:
            result = None
        self.scenario_page.finish_ipv6_global_policy(owner, result)

    def _on_firewall_policy_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("firewall_profile.busy"))
            return
        owner = object()
        if not self._peer_begin(self.scenario_page.begin_firewall_policy, owner):
            return
        self._firewall_owner = owner
        self._pending_kind = "firewall_policy"
        if not self._runner.run(read_owned_firewall_policy, owner=owner):
            self._pending_kind = ""
            self._finish_firewall_policy(None, failed=True)

    def _on_firewall_policy_stop_requested(self) -> None:
        if self._pending_kind == "firewall_policy" and self._runner.cancel():
            self.scenario_page.stop_firewall_policy(self._firewall_owner)

    def _finish_firewall_policy(self, value, *, failed: bool = False) -> None:
        owner, self._firewall_owner = self._firewall_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is FirewallPolicyReadResult and value.owner is owner and valid_firewall_snapshot(value.snapshot):
            result = value.snapshot
        elif failed:
            result = FirewallPolicySnapshot()
        elif value is not None:
            result = FirewallPolicySnapshot("malformed")
        else:
            result = None
        self.scenario_page.finish_firewall_policy(owner, result)

    def _on_wired_rates_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("wired_rates.busy"))
            return
        owner = object()
        if not self._peer_begin(self.scenario_page.begin_wired_rates, owner):
            return
        self._wired_owner = owner
        self._pending_kind = "wired_rates"
        if not self._runner.run(read_owned_wired_rates, owner=owner):
            self._pending_kind = ""
            self._finish_wired_rates(None, failed=True)

    def _on_wired_rates_stop_requested(self) -> None:
        if self._pending_kind == "wired_rates" and self._runner.cancel():
            self.scenario_page.stop_wired_rates(self._wired_owner)

    def _finish_wired_rates(self, value, *, failed: bool = False) -> None:
        owner, self._wired_owner = self._wired_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is WiredReadResult and value.owner is owner and valid_wired_snapshot(value.snapshot):
            result = value.snapshot
        elif failed:
            result = WiredSnapshot()
        elif value is not None:
            result = WiredSnapshot("malformed")
        else:
            result = None
        self.scenario_page.finish_wired_rates(owner, result)


    def _on_power_config_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("power_config.busy"))
            return
        owner = object()
        if not self._peer_begin(self.scenario_page.begin_power_config, owner):
            return
        self._power_owner = owner
        self._pending_kind = "power_config"
        if not self._runner.run(read_owned_power_config, owner=owner):
            self._pending_kind = ""
            self._finish_power_config(None, failed=True)

    def _on_power_config_stop_requested(self) -> None:
        if self._pending_kind == "power_config" and self._runner.cancel():
            self.scenario_page.stop_power_config(self._power_owner)

    def _finish_power_config(self, value, *, failed: bool = False) -> None:
        owner, self._power_owner = self._power_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is PowerReadResult and value.owner is owner and valid_power_snapshot(value.snapshot):
            result = value.snapshot
        elif failed:
            result = PowerSnapshot()
        elif value is not None:
            result = PowerSnapshot("malformed")
        else:
            result = None
        self.scenario_page.finish_power_config(owner, result)

    def _on_default_neighbor_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("default_neighbor.busy"))
            return
        owner = object()
        if not self._peer_begin(self.scenario_page.begin_default_neighbor, owner):
            return
        self._neighbor_owner = owner
        self._pending_kind = "default_neighbor"
        if not self._runner.run(read_owned_default_neighbor, owner=owner):
            self._pending_kind = ""
            self._finish_default_neighbor(None, failed=True)

    def _on_default_neighbor_stop_requested(self) -> None:
        if self._pending_kind == "default_neighbor" and self._runner.cancel():
            self.scenario_page.stop_default_neighbor(self._neighbor_owner)

    def _finish_default_neighbor(self, value, *, failed: bool = False) -> None:
        owner, self._neighbor_owner = self._neighbor_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is NeighborReadResult and value.owner is owner and valid_neighbor_snapshot(value.snapshot):
            result = value.snapshot
        elif failed:
            result = NeighborSnapshot()
        elif value is not None:
            result = NeighborSnapshot("malformed")
        else:
            result = None
        self.scenario_page.finish_default_neighbor(owner, result)

    def _on_dns_client_service_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("dns_client_service.busy"))
            return
        owner = object()
        if not self._peer_begin(self.scenario_page.begin_dns_client_service, owner):
            return
        self._dns_client_owner = owner
        self._pending_kind = "dns_client_service"
        if not self._runner.run(read_owned_dns_client_service, owner=owner):
            self._pending_kind = ""
            self._finish_dns_client_service(None, failed=True)

    def _on_dns_client_service_stop_requested(self) -> None:
        if self._pending_kind == "dns_client_service" and self._runner.cancel():
            self.scenario_page.stop_dns_client_service(self._dns_client_owner)

    def _finish_dns_client_service(self, value, *, failed: bool = False) -> None:
        owner, self._dns_client_owner = self._dns_client_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is DnsClientServiceReadResult and value.owner is owner and valid_dns_client_snapshot(value.snapshot):
            result = value.snapshot
        elif failed:
            result = DnsClientServiceSnapshot()
        elif value is not None:
            result = DnsClientServiceSnapshot("malformed")
        else:
            result = None
        self.scenario_page.finish_dns_client_service(owner, result)

    def _on_mtu_store_requested(self) -> None:
        runner, page = self._runner, self.scenario_page
        pending, prior_owner = self._pending_kind, self._mtu_store_owner
        if self._closing or runner.busy or pending or prior_owner is not None:
            self.toast.show_message(t("mtu_store.busy"))
            return
        owner = object()
        if not self._peer_begin(page.begin_mtu_store, owner):
            return
        # Rendering can reject a modal and synchronously reenter another
        # admission or close callback. Do not overwrite the new task owner.
        if (self._closing or self._runner is not runner or self.scenario_page is not page
                or runner.busy or self._pending_kind != pending or self._mtu_store_owner is not prior_owner
                or page._mtu_store_owner is not owner):
            if page._mtu_store_owner is owner:
                page.finish_mtu_store(owner, None)
            return
        self._mtu_store_owner = owner
        self._pending_kind = "mtu_store"
        if not runner.run(read_owned_mtu_store, owner=owner):
            if self._mtu_store_owner is owner and self._pending_kind == "mtu_store":
                self._pending_kind = ""
                self._finish_mtu_store(None, failed=True)

    def _on_mtu_store_stop_requested(self) -> None:
        if self._pending_kind == "mtu_store" and self._runner.cancel():
            self.scenario_page.stop_mtu_store(self._mtu_store_owner)

    def _finish_mtu_store(self, value, *, failed: bool = False) -> None:
        owner, self._mtu_store_owner = self._mtu_store_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is MtuStoreReadResult and value.owner is owner and valid_mtu_store_snapshot(value.snapshot):
            result = value.snapshot
        elif failed:
            result = MtuStoreSnapshot()
        elif value is not None:
            result = MtuStoreSnapshot("malformed")
        else:
            result = None
        self.scenario_page.finish_mtu_store(owner, result)

    def _on_conflict_history_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("conflict_history.busy"))
            return
        owner = object()
        if not self._peer_begin(self.scenario_page.begin_conflict_history, owner):
            return
        self._conflict_owner = owner
        self._pending_kind = "conflict_history"
        if not self._runner.run(read_owned_conflict_history, owner=owner):
            self._pending_kind = ""
            self._finish_conflict_history(None, failed=True)

    def _on_conflict_history_stop_requested(self) -> None:
        if self._pending_kind == "conflict_history" and self._runner.cancel():
            self.scenario_page.stop_conflict_history(self._conflict_owner)

    def _finish_conflict_history(self, value, *, failed: bool = False) -> None:
        owner, self._conflict_owner = self._conflict_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is ConflictReadResult and value.owner is owner and valid_conflict_snapshot(value.snapshot):
            result = value.snapshot
        elif failed:
            result = ConflictSnapshot()
        elif value is not None:
            result = ConflictSnapshot("malformed")
        else:
            result = None
        self.scenario_page.finish_conflict_history(owner, result)

    def _on_wpad_config_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("wpad_config.busy"))
            return
        owner = object()
        if not self._peer_begin(self.scenario_page.begin_wpad_config, owner):
            return
        self._wpad_owner = owner
        self._pending_kind = "wpad_config"
        if not self._runner.run(read_owned_wpad_config, owner=owner):
            self._pending_kind = ""
            self._finish_wpad_config(None, failed=True)

    def _on_wpad_config_stop_requested(self) -> None:
        if self._pending_kind == "wpad_config" and self._runner.cancel():
            self.scenario_page.stop_wpad_config(self._wpad_owner)

    def _finish_wpad_config(self, value, *, failed: bool = False) -> None:
        owner, self._wpad_owner = self._wpad_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is WpadReadResult and value.owner is owner and valid_wpad_snapshot(value.snapshot):
            result = value.snapshot
        elif failed:
            result = WpadSnapshot()
        elif value is not None:
            result = WpadSnapshot("malformed")
        else:
            result = None
        self.scenario_page.finish_wpad_config(owner, result)

    def _on_connection_cost_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("connection_cost.busy"))
            return
        owner = object()
        if not self._peer_begin(self.scenario_page.begin_connection_cost, owner):
            return
        self._cost_owner = owner
        self._pending_kind = "connection_cost"
        if not self._runner.run(read_owned_connection_cost, owner=owner):
            self._pending_kind = ""
            self._finish_connection_cost(None, failed=True)

    def _on_connection_cost_stop_requested(self) -> None:
        if self._pending_kind == "connection_cost" and self._runner.cancel():
            self.scenario_page.stop_connection_cost(self._cost_owner)

    def _finish_connection_cost(self, value, *, failed: bool = False) -> None:
        owner, self._cost_owner = self._cost_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is CostReadResult and value.owner is owner and valid_cost_snapshot(value.snapshot):
            result = value.snapshot
        elif failed:
            result = CostSnapshot()
        elif value is not None:
            result = CostSnapshot("malformed")
        else:
            result = None
        self.scenario_page.finish_connection_cost(owner, result)

    def _on_doh_correlation_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("doh_correlation.busy"))
            return
        owner = object()
        if not self._peer_begin(self.scenario_page.begin_doh_correlation, owner):
            return
        self._doh_owner = owner
        self._pending_kind = "doh_correlation"
        if not self._runner.run(read_owned_doh_correlation, owner=owner):
            self._pending_kind = ""
            self._finish_doh_correlation(None, failed=True)

    def _on_doh_correlation_stop_requested(self) -> None:
        if self._pending_kind == "doh_correlation" and self._runner.cancel():
            self.scenario_page.stop_doh_correlation(self._doh_owner)

    def _finish_doh_correlation(self, value, *, failed: bool = False) -> None:
        owner, self._doh_owner = self._doh_owner, None
        if owner is None:
            return
        if self._closing:
            result = None
        elif type(value) is DohReadResult and value.owner is owner and valid_doh_snapshot(value.snapshot):
            result = value.snapshot
        elif failed:
            result = DohSnapshot()
        elif value is not None:
            result = DohSnapshot("malformed")
        else:
            result = None
        self.scenario_page.finish_doh_correlation(owner, result)

    def _on_network_profiles_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("network_profiles.busy"))
            return
        self._pending_kind = "network_profiles"
        self.scenario_page.begin_network_profiles()
        if not self._runner.run(read_profiles):
            self._pending_kind = ""
            self.scenario_page.finish_network_profiles(ProfileSnapshot(ProfileStatus.UNAVAILABLE))

    def _on_network_profiles_stop_requested(self) -> None:
        if self._pending_kind == "network_profiles" and self._runner.cancel():
            self.scenario_page.stop_network_profiles()

    def _on_dns_suffix_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("dns_suffix.busy"))
            return
        self._pending_kind = "dns_suffix"
        self.scenario_page.begin_dns_suffix()
        if not self._runner.run(read_dns_suffix_hint):
            self._pending_kind = ""
            self.scenario_page.finish_dns_suffix(DnsSuffixHint())

    def _on_dns_policy_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("dns_policy.busy"))
            return
        self._pending_kind = "dns_policy"
        self.scenario_page.begin_dns_policy()
        if not self._runner.run(read_dns_policy_hint):
            self._pending_kind = ""
            self.scenario_page.finish_dns_policy(DnsPolicyHint())

    def _on_ip_states_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("ip_states.busy"))
            return
        self._pending_kind = "ip_states"
        self.scenario_page.begin_ip_states()
        if not self._runner.run(read_address_states):
            self._pending_kind = ""
            self.scenario_page.finish_ip_states(AddressStates())

    def _on_proxy_env_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("proxy_env.busy"))
            return
        self._pending_kind = "proxy_env"
        self.scenario_page.begin_proxy_env()
        if not self._runner.run(read_proxy_environment):
            self._pending_kind = ""
            self.scenario_page.finish_proxy_env(ProxyEnvironment())

    def _on_net_device_codes_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("net_device_codes.busy"))
            return
        self._pending_kind = "net_device_codes"
        self.scenario_page.begin_net_device_codes()
        if not self._runner.run(read_net_device_codes):
            self._pending_kind = ""
            self.scenario_page.finish_net_device_codes(NetDeviceCodes())

    def _on_wifi_availability_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("wifi_availability.busy"))
            return
        self._pending_kind = "wifi_availability"
        self.scenario_page.begin_wifi_availability()
        if not self._runner.run(read_wifi_availability):
            self._pending_kind = ""
            self.scenario_page.finish_wifi_availability(WifiAvailability())

    def _on_dhcp_history_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("dhcp_history.busy"))
            return
        self._pending_kind = "dhcp_history"
        self.scenario_page.begin_dhcp_history()
        if not self._runner.run(read_dhcp_history):
            self._pending_kind = ""
            self.scenario_page.finish_dhcp_history(DhcpHistory())

    def _on_wlan_history_requested(self) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message(t("wlan_history.busy"))
            return
        self._pending_kind = "wlan_history"
        self.scenario_page.begin_wlan_history()
        if not self._runner.run(read_wlan_history):
            self._pending_kind = ""
            self.scenario_page.finish_wlan_history({"state": "unavailable"})

    def _on_scenario_chosen(self, scenario_id: str) -> None:
        """已提交的体检和场景绑定，不接受运行中改写场景。"""
        if self._closing or self._runner.busy:
            self.toast.show_message("请等待当前任务结束后再选择场景")
            return
        self.state.scenario_id = scenario_id
        self._pending_scenario = scenario_id
        self.switch_page(self.PAGE_OVERVIEW)
        self.start_scan()

    def _render_scan_status(self, report) -> None:
        if self.state.report_historical:
            self._set_status(t("report.historical_short"))
            self.status_chip.setStyleSheet(
                f"color:{T.WARN};font-size:9pt;border:1px solid {T.WARN};border-radius:9px;padding:3px 11px;"
            )
            return
        evaluated, coverage, score_label = _scan_status_summary(report)
        if not evaluated:
            c = T.TEXT_DIM
        else:
            c = T.ACCENT if report.score >= 85 else (T.WARN if report.score >= 60 else T.DANGER)
        self._set_status(score_label)
        self.status_chip.setToolTip(coverage)
        self.status_chip.setAccessibleDescription(coverage)
        self.status_chip.setStyleSheet(
            f"color:{c};font-size:9pt;border:1px solid {c};border-radius:9px;padding:3px 11px;"
        )

    def _on_report_invalidated(self) -> None:
        report = self.state.report
        self.dashboard.on_report(report)
        self.report_page.on_report(report)
        self.diagnose_page.retranslate()
        self.dns_page.retranslate()
        self.repair_page.refresh_plan_availability()
        self._render_scan_status(report)

    def _on_report_set(self, report) -> None:
        self._render_scan_status(report)
        evaluated, coverage, score_label = _scan_status_summary(report)
        write_audit(event="scan", target="网络体检",
                    detail=f"{coverage} · {score_label}", ok=True if evaluated else None)

    # ------------------------------------------------------------------ #
    # 修复
    # ------------------------------------------------------------------ #
    def _request_dns_flush(self) -> None:
        """Explicit report-independent fixed action; never use a selected DNS plan."""
        if (self._closing or self._runner.busy or self._dns_flush_confirming
                or self.stack.currentIndex() != self.PAGE_DNS):
            self.toast.show_message(t("dns.flush_busy"))
            return
        # Manual cache clearance is permitted with no/current/historical report.
        # The nested dialog must not accidentally admit a changed UI/report.
        report = self.state.report
        historical = self.state.report_historical
        self._dns_flush_confirming = True
        try:
            accepted = confirm_repair_actions(
                self, ["dns.flush_cache"],
                backup_root=str(self.state.store.root),
                extra_confirm_high_risk=self.settings.get_bool("extra_confirm_high_risk"),
            )
        finally:
            self._dns_flush_confirming = False
        if not accepted:
            return
        if (self._closing or self._runner.busy or self.stack.currentIndex() != self.PAGE_DNS
                or self.state.report is not report or self.state.report_historical != historical):
            self.toast.show_message(t("dns.flush_changed"))
            return
        # Replace stale or parameterized checkup rows before displaying progress.
        self.repair_page.show_dns_flush_receipt()
        if not self._do_execute(["dns.flush_cache"], dry_run=False, params=None, servers=None):
            self.repair_page.set_running(False, t("dns.flush_not_started"))
            self.toast.show_message(t("dns.flush_not_started"))

    def _apply_dns_plan(self, plan_id: str, servers: list) -> None:
        if plan_id == "dhcp":
            self._execute_ids(
                ["dns.restore_dhcp"],
                servers=None,
                detail_note="将把当前上网网卡的 DNS 恢复为自动获取（DHCP）。",
            )
        else:
            self._execute_ids(
                ["dns.set_public"],
                servers=list(servers),
                detail_note=f"将把当前上网网卡的 DNS 设置为：{' / '.join(servers)}",
            )

    def _execute_ids(
        self,
        ids: list[str],
        servers: list | None = None,
        *,
        confirm: bool = True,
        detail_note: str = "",
    ) -> None:
        """供页面直接调用（HOSTS 清理、DNS 方案）——同样走统一执行通道。"""
        if not ids:
            return
        if not (PROXY_PAUSED_IDS | NETBIOS_PAUSED_IDS).isdisjoint(ids):
            self.toast.show_message(proxy_pause_warning(ids))
            return
        if self._runner.busy:
            self.toast.show_message("正在执行其它任务，请稍候")
            return
        if not self.elevated and any(_needs_elevation(i) for i in ids):
            self.toast.show_message("该操作需要管理员权限，请先点「以管理员身份重启」")
            return
        reviewed = None
        if "hosts.clean_bad_lines" in ids:
            reviewed = self.hosts_page.reviewed_cleanup()
            if ids != ["hosts.clean_bad_lines"] or not confirm or reviewed is None:
                self.switch_page(self.PAGE_HOSTS)
                self.toast.show_message(t("hosts.cleanup.review_required"))
                return
            lines = ", ".join(str(n) for n in reviewed[1][:20])
            if len(reviewed[1]) > 20:
                lines += " …"
            detail_note = t("hosts.cleanup.confirm_reviewed", n=len(reviewed[1]), lines=lines)
        if (confirm or requires_recovery_ack(ids)) and not confirm_repair_actions(
            self,
            ids,
            backup_root=str(self.state.store.root),
            extra_confirm_high_risk=self.settings.get_bool("extra_confirm_high_risk"),
            detail_note=detail_note,
        ):
            return
        if reviewed is not None and self.hosts_page.reviewed_cleanup() != reviewed:
            self.toast.show_message(t("hosts.cleanup.changed"))
            return
        params = {"hosts.clean_bad_lines": {"reviewed_sha256": reviewed[0]}} if reviewed else None
        self._do_execute(ids, dry_run=False, params=params, servers=servers)

    def _do_execute(
        self,
        ids: list[str],
        dry_run: bool = False,
        params: dict | None = None,
        servers: list | None = None,
    ) -> bool:
        if not ids or self._closing:
            return False
        if not (PROXY_PAUSED_IDS | NETBIOS_PAUSED_IDS).isdisjoint(ids):
            self.toast.show_message(proxy_pause_warning(ids))
            return False
        if self._runner.busy:
            self.toast.show_message("正在执行其它任务，请稍候")
            return False
        if not self.elevated and any(_needs_elevation(i) for i in ids):
            self.toast.show_message("该操作需要管理员权限，请先点「以管理员身份重启」")
            return False
        if "hosts.clean_bad_lines" in ids:
            reviewed = self.hosts_page.reviewed_cleanup()
            supplied = (params or {}).get("hosts.clean_bad_lines", {}).get("reviewed_sha256")
            if ids != ["hosts.clean_bad_lines"] or reviewed is None or supplied != reviewed[0]:
                self.switch_page(self.PAGE_HOSTS)
                self.toast.show_message(t("hosts.cleanup.review_required"))
                return False
        ctx = self.state.create_context()
        self._pending_kind = "dryrun" if dry_run else "repair"
        self.repair_page.set_running(True, "正在创建备份…")
        self.switch_page(self.PAGE_REPAIR)
        self.pt.start()

        hosts_mutation = not dry_run and any(
            aid in ("hosts.clean_bad_lines", "hosts.restore_default") for aid in ids)
        if hosts_mutation:
            self.hosts_page.begin_lookup_mutation()
        ok = self._runner.run(
            self._task_repair, cancellable=False,
            ids=list(ids),
            dry_run=dry_run,
            ctx=ctx,
            servers=list(servers) if servers is not None else None,
            params=dict(params) if params else None,
        )
        if not ok:
            if hosts_mutation:
                self.hosts_page.finish_lookup_mutation()
            self._pending_kind = ""
            self.repair_page.set_running(False)
            self.pt.stop()
        return ok

    def _task_repair(self, ids, dry_run, ctx, servers, params=None, progress=None):
        eng = repair_engine.RepairEngine(store=self.state.store, dry_run=dry_run)
        refs = [
            (aid, params[aid]) if (params and aid in params) else aid
            for aid in ids
        ]
        plan = eng.plan(refs, ctx, servers=servers)

        def _cb(index: int, total: int, action_id: str, phase: str) -> None:
            label = {"backup": "备份", "apply": "执行", "verify": "校验"}.get(phase, phase)
            if progress:
                progress(index, total, f"{label}：{action_id}")

        return eng.execute(plan, ctx, progress=_cb)

    # ------------------------------------------------------------------ #
    def _do_rollback(self, session_id: str, fingerprint: str) -> None:
        if self._closing or self._runner.busy:
            self.toast.show_message("正在执行其它任务，请稍候")
            return
        if not valid_rollback_fingerprint(fingerprint):
            self.toast.show_message(t("backup.confirm_changed"))
            return
        ctx = self.state.create_context()
        self._pending_kind = "rollback"
        self.pt.start()
        self._set_status("正在回滚…")
        self._submit_write(self._task_rollback, session_id=session_id, ctx=ctx, expected_fingerprint=fingerprint)

    def _task_rollback(self, session_id, ctx, expected_fingerprint, progress=None):
        eng = repair_engine.RepairEngine(store=self.state.store)
        return eng.rollback(session_id, ctx, expected_fingerprint=expected_fingerprint)

    def _manual_backup(self) -> None:
        if self._runner.busy:
            return
        self._pending_kind = "backup"
        self.pt.start()
        self._submit_write(self._task_manual_backup, ctx=self.state.create_context())

    def _submit_write(self, task, **kwargs) -> None:
        hosts_mutation = self._pending_kind in ("rollback", "hosts_save")
        if hosts_mutation:
            self.hosts_page.begin_lookup_mutation()
        if not self._runner.run(task, cancellable=False, **kwargs):
            if hosts_mutation:
                self.hosts_page.finish_lookup_mutation()
            self._pending_kind = ""
            self.pt.stop()
            self._set_status("任务未启动")
            self.toast.show_message("任务未启动，未修改系统设置")

    def _task_manual_backup(self, ctx, progress=None):
        return repair_engine.create_manual_backup(self.state.store, ctx)

    def _save_hosts_text(self, text: str) -> None:
        if not self.elevated:
            self.toast.show_message(t("msg.need_admin_hosts"))
            return
        box = QMessageBox(self)
        box.setWindowTitle(t("msg.hosts_save_title"))
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(t("msg.hosts_save_body"))
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.button(QMessageBox.StandardButton.Yes).setText(t("btn.confirm_save"))
        box.button(QMessageBox.StandardButton.No).setText(t("btn.no"))
        box.setDefaultButton(QMessageBox.StandardButton.No)
        if box.exec() != QMessageBox.StandardButton.Yes:
            return
        if self._runner.busy:
            return
        self._pending_kind = "hosts_save"
        self.pt.start()
        self._submit_write(self._task_save_hosts, text=text)

    def _task_save_hosts(self, text: str, progress=None):
        from core.repair.hosts_actions import save_hosts_text

        session, result = save_hosts_text(self.state.store, text)
        return {"session": session, "result": result}

    # ------------------------------------------------------------------ #
    # 报告导出
    # ------------------------------------------------------------------ #
    def _export_report(self, request: object) -> None:
        if not valid_export_request(request) or not self.report_page.consume_export_request(request):
            return
        # Consume once, then independently verify live ownership and policy.
        # Drift (even toward omission) requires a new explicit confirmation.
        report = request.report
        historical = request.historical
        fmt = request.fmt
        if (self.state.report is not report
                or getattr(self.state, "report_historical", None) is not historical):
            QMessageBox.information(self, t("report.export_title"),
                                    t("report.export_confirm.changed"))
            return
        if (self.settings is not request.settings
                or self.report_page._export_settings is not request.settings):
            QMessageBox.information(self, t("report.export_title"),
                                    t("report.export_confirm.evidence_changed"))
            return
        policy = read_export_policy(self.settings)
        if policy is not request.policy:
            QMessageBox.information(self, t("report.export_title"),
                                    t("report.export_confirm.evidence_changed"))
            return
        from app.report import ReportExporter

        try:
            if not (policy and request.decision == "include"):
                # 导出时只省略原始证据，不修改内存中的诊断结果或 JSON 结构。
                report = replace(report, results=[replace(result, evidence={})
                                                  for result in report.results])
            exporter = ReportExporter()
            if historical and fmt in ("html", "text"):
                path = exporter.export(report, fmt, historical=True)
            else:
                path = exporter.export(report, fmt)
        except Exception as exc:  # noqa: BLE001 - 导出失败要让用户看到原因
            log.exception("报告导出失败")
            QMessageBox.warning(self, "导出失败", f"无法生成报告：\n{exc}")
            return
        audit_failed = False
        try:
            write_audit(event="export", target=f"{fmt.upper()} 报告", detail=path, ok=True)
        except OSError:
            audit_failed = True
        else:
            self.report_page.refresh_audit()
        box = QMessageBox(self)
        box.setWindowTitle("导出成功")
        box.setText(f"报告已保存到：\n{path}")
        if audit_failed:
            box.setInformativeText(t("report.export.audit_write_failed"))
        box.setStandardButtons(QMessageBox.StandardButton.Open | QMessageBox.StandardButton.Ok)
        box.setDefaultButton(QMessageBox.StandardButton.Ok)
        box.setEscapeButton(QMessageBox.StandardButton.Ok)
        if box.exec() == QMessageBox.StandardButton.Open:
            pw.run_cmd(["explorer", "/select,", path], timeout=5)

    # ------------------------------------------------------------------ #
    # 任务回调
    # ------------------------------------------------------------------ #
    def _on_progress(self, done: int, total: int, text: str) -> None:
        self._set_status(text)
        if self._pending_kind in ("repair", "dryrun"):
            self.repair_page.set_progress(done, total, text)

    def _on_task_done(self, value) -> None:
        self.pt.stop()
        try:
            self._dispatch_task_done(value)
        finally:
            # 无论落到哪个分支（每条都 return），都要在收尾后兑现延后的更新检查。
            # 放 finally 是为了避免将来新增分支漏掉这一步。
            self._flush_pending_update_check()

    def _dispatch_task_done(self, value) -> None:
        kind, self._pending_kind = self._pending_kind, ""
        if kind == "local_listener":
            self._finish_listener(value)
            return
        if kind == "local_udp":
            self._finish_udp(value)
            return
        if kind == "remote_tcp":
            self._finish_remote_tcp(value)
            return
        if kind == "route_preferences":
            self._finish_route_pref(value)
            return
        if kind == "dns_registration":
            self._finish_dns_reg(value)
            return
        if kind == "dns_cache":
            self._finish_dns_cache(value)
            return
        if kind == "ipv4_neighbor":
            self._finish_ipv4_neighbor(value)
            return
        if kind == "dhcp_client_service":
            self._finish_dhcp_client_service(value)
            return
        if kind == "rsc_status":
            self._finish_rsc_status(value)
            return
        if kind == "prefix_precedence":
            self._finish_prefix_precedence(value)
            return
        if kind == "ncsi_probe":
            self._finish_ncsi_probe(value)
            return
        if kind == "wlan_radio":
            self._finish_wlan_radio(value)
            return
        if kind == "wlan_phy":
            self._finish_wlan_phy(value)
            return
        if kind == "wlan_autoconfig":
            self._finish_wlan_autoconfig(value)
            return
        if kind == "port_exclusion":
            self._finish_port_exclusion(value)
            return
        if kind == "smb_policy":
            self._finish_smb_policy(value)
            return
        if kind == "discovery_services":
            self._finish_discovery_services(value)
            return
        if kind == "protocol_bindings":
            self._finish_protocol_bindings(value)
            return
        if kind == "ipv6_global_policy":
            self._finish_ipv6_global_policy(value)
            return
        if kind == "firewall_policy":
            self._finish_firewall_policy(value)
            return
        if kind == "wired_rates":
            self._finish_wired_rates(value)
            return
        if kind == "power_config":
            self._finish_power_config(value)
            return
        if kind == "default_neighbor":
            self._finish_default_neighbor(value)
            return
        if kind == "dns_client_service":
            self._finish_dns_client_service(value)
            return
        if kind == "mtu_store":
            self._finish_mtu_store(value)
            return
        if kind == "conflict_history":
            self._finish_conflict_history(value)
            return
        if kind == "wpad_config":
            self._finish_wpad_config(value)
            return
        if kind == "connection_cost":
            self._finish_connection_cost(value)
            return
        if kind == "doh_correlation":
            self._finish_doh_correlation(value)
            return
        if kind == "resume":
            self._finish_resume(value)
            return
        if kind == "network_profiles":
            self.scenario_page.finish_network_profiles(None if self._closing else value)
            return
        if kind in ("repair", "rollback", "hosts_save"):
            self.hosts_page.finish_lookup_mutation()
        if kind == "portal_hint":
            cancel, self._portal_hint_cancel = self._portal_hint_cancel, None
            result = value if isinstance(value, PortalHint) else PortalHint.UNAVAILABLE
            if self._closing or cancel is None:
                result = None
            elif cancel.is_set():
                result = PortalHint.CANCELLED
            self.scenario_page.finish_portal_hint(result)
            return
        if kind == "lan_route":
            self.scenario_page.finish_lan_route(None if self._closing else value if valid_lan_route(value) else RouteHint())
            return
        if kind == "destination":
            cancel, self._destination_cancel = self._destination_cancel, None
            allowed = (cancel is not None and not cancel.is_set() and not self._closing
                       and self.settings.get_bool("allow_network_probe"))
            result = value if isinstance(value, LookupResult) else LookupResult.UNAVAILABLE
            self.scenario_page.finish_destination(
                result if allowed and result is not LookupResult.CANCELLED else None)
            return
        if kind == "observation":
            self._observation_stop = None
            if self._closing:
                self.scenario_page.finish_observation(None)
            else:
                valid = valid_observation(value)
                self.scenario_page.finish_observation(value if valid else None, failed=not valid)
            return
        if kind == "adapter_counter":
            self.scenario_page.finish_adapter_counter(None if self._closing else value if valid_adapter_counter(value) else AdapterCounterHint())
            return
        if kind == "dns_suffix":
            self.scenario_page.finish_dns_suffix(None if self._closing else value if valid_dns_suffix(value) else DnsSuffixHint())
            return
        if kind == "dns_policy":
            self.scenario_page.finish_dns_policy(None if self._closing else value if valid_dns_policy(value) else DnsPolicyHint())
            return
        if kind == "ip_states":
            self.scenario_page.finish_ip_states(None if self._closing else value if valid_ip_states(value) else AddressStates())
            return
        if kind == "proxy_env":
            self.scenario_page.finish_proxy_env(None if self._closing else value if valid_proxy_env(value) else ProxyEnvironment())
            return
        if kind == "net_device_codes":
            self.scenario_page.finish_net_device_codes(None if self._closing else value if valid_net_device_codes(value) else NetDeviceCodes())
            return
        if kind == "wifi_availability":
            if self._closing:
                self.scenario_page.finish_wifi_availability(None)
            else:
                self.scenario_page.finish_wifi_availability(value if valid_wifi_availability(value)
                                                            else WifiAvailability())
            return
        if kind == "dhcp_history":
            self.scenario_page.finish_dhcp_history(None if self._closing else value if valid_dhcp_history(value) else DhcpHistory())
            return
        if kind == "wlan_history":
            self.scenario_page.finish_wlan_history(value)
            return

        if kind == "scan":
            self.dashboard.set_busy(False)
            ctx, self._scan_context = self._scan_context, None
            scenario_id, self._scan_scenario = self._scan_scenario, None
            # 比较启动时选择的配置区域，而不是自动识别出的实际区域。
            if ctx is not None and ctx.region_override != str(self.settings.get("region", "auto")):
                self.state.mark_report_historical()
                self._set_status(t("settings.region.rerun_hint"))
                return
            self.state.context = ctx
            self._report_scenario = scenario_id
            self.state.set_report(value)
            return

        if kind in ("repair", "dryrun"):
            self._render_repair_report(value, dry_run=(kind == "dryrun"))
            return

        if kind == "rollback":
            self._render_rollback(value)
            return

        if kind == "backup":
            self.state.set_last_backup(value)
            self.backup_page.refresh()
            has_items = bool(value.items)
            if not has_items:
                box = QMessageBox(QMessageBox.Icon.Warning, t("msg.backup_empty_title"),
                                  t("msg.backup_empty_body"), QMessageBox.StandardButton.Ok, self)
                box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
                box.open()
            write_audit(event="backup", target="手动备份",
                        detail=value.session_id, ok=has_items, session_id=value.session_id)
            if has_items:
                self.toast.show_message("已创建备份快照")
            return

        if kind == "update":
            self._on_update_found(value)
            return

        if kind == "hosts_save":
            payload = value or {}
            session = payload.get("session")
            result = payload.get("result")
            if getattr(result, "state", None) is ActionState.APPLIED:
                self.state.mark_report_historical()
            self.hosts_page.reload()
            self.backup_page.refresh()
            write_audit(event="hosts_edit", target="HOSTS 手工编辑",
                        detail=f"已保存并备份，会话 {getattr(session, 'session_id', '')}",
                        ok=True, session_id=getattr(session, "session_id", ""))
            self.toast.show_message("HOSTS 已保存，原始文件已备份")
            return

    def _on_task_cancelled(self) -> None:
        kind, self._pending_kind = self._pending_kind, ""
        if kind in ("repair", "rollback", "hosts_save"):
            self.hosts_page.finish_lookup_mutation()
        self.pt.stop()
        if kind == "portal_hint":
            if self._portal_hint_cancel is not None:
                self._portal_hint_cancel.set()
            self._portal_hint_cancel = None
            self.scenario_page.finish_portal_hint(None)
        if kind == "lan_route":
            self.scenario_page.finish_lan_route(None)
        if kind == "destination":
            self._destination_cancel = None
            self.scenario_page.finish_destination(None)
        if kind == "observation":
            self._observation_stop = None
            self.scenario_page.finish_observation(None)
        if kind == "local_listener":
            self._finish_listener(None)

        if kind == "local_udp":
            self._finish_udp(None)
        if kind == "remote_tcp":
            self._finish_remote_tcp(None)
        if kind == "route_preferences":
            self._finish_route_pref(None)
        if kind == "dns_registration":
            self._finish_dns_reg(None)
        if kind == "dns_cache":
            self._finish_dns_cache(None)
        if kind == "ipv4_neighbor":
            self._finish_ipv4_neighbor(None)
        if kind == "dhcp_client_service":
            self._finish_dhcp_client_service(None)
        if kind == "rsc_status":
            self._finish_rsc_status(None)
        if kind == "prefix_precedence":
            self._finish_prefix_precedence(None)
        if kind == "ncsi_probe":
            self._finish_ncsi_probe(None)
        if kind == "wlan_radio":
            self._finish_wlan_radio(None)
        if kind == "wlan_phy":
            self._finish_wlan_phy(None)
        if kind == "wlan_autoconfig":
            self._finish_wlan_autoconfig(None)
        if kind == "port_exclusion":
            self._finish_port_exclusion(None)
        if kind == "smb_policy":
            self._finish_smb_policy(None)

        if kind == "discovery_services":
            self._finish_discovery_services(None)

        if kind == "protocol_bindings":
            self._finish_protocol_bindings(None)
        if kind == "ipv6_global_policy":
            self._finish_ipv6_global_policy(None)

        if kind == "firewall_policy":
            self._finish_firewall_policy(None)
        if kind == "wired_rates":
            self._finish_wired_rates(None)

        if kind == "power_config":
            self._finish_power_config(None)
        if kind == "default_neighbor":
            self._finish_default_neighbor(None)
        if kind == "dns_client_service":
            self._finish_dns_client_service(None)
        if kind == "mtu_store":
            self._finish_mtu_store(None)
        if kind == "conflict_history":
            self._finish_conflict_history(None)
        if kind == "wpad_config":
            self._finish_wpad_config(None)
        if kind == "connection_cost":
            self._finish_connection_cost(None)
        if kind == "doh_correlation":
            self._finish_doh_correlation(None)
        if kind == "resume":
            if self._resume_stop is not None:
                self._resume_stop.set()
            self._finish_resume(None)
        if kind == "network_profiles":
            self.scenario_page.finish_network_profiles(None)
        if kind == "adapter_counter":
            self.scenario_page.finish_adapter_counter(None)
        if kind == "dns_suffix":
            self.scenario_page.finish_dns_suffix(None)
        if kind == "dns_policy":
            self.scenario_page.finish_dns_policy(None)
        if kind == "ip_states":
            self.scenario_page.finish_ip_states(None)
        if kind == "proxy_env":
            self.scenario_page.finish_proxy_env(None)
        if kind == "net_device_codes":
            self.scenario_page.finish_net_device_codes(None)
        if kind == "wifi_availability":
            self.scenario_page.finish_wifi_availability(None)
        if kind == "dhcp_history":
            self.scenario_page.finish_dhcp_history(None)
        if kind == "wlan_history":
            self.scenario_page.finish_wlan_history(None)
        if kind == "scan":
            self._scan_context = None
            self._scan_scenario = None
            self.dashboard.set_busy(False)
            self._set_status("体检已取消")
        if self._closing:
            self.close()
        else:
            self._flush_pending_update_check()

    def _on_task_failed(self, msg: str) -> None:
        self.pt.stop()
        try:
            self._dispatch_task_failed(msg)
        finally:
            # 任务失败同样意味着 runner 空出来了，延后的更新检查要兑现，
            # 否则一次失败的体检会让更新提示永久延后。
            self._flush_pending_update_check()

    def _dispatch_task_failed(self, msg: str) -> None:
        kind, self._pending_kind = self._pending_kind, ""
        if kind == "local_listener":
            self._finish_listener(None, failed=True)
            return
        if kind == "local_udp":
            self._finish_udp(None, failed=True)
            return
        if kind == "remote_tcp":
            self._finish_remote_tcp(None, failed=True)
            return
        if kind == "route_preferences":
            self._finish_route_pref(None, failed=True)
            return
        if kind == "dns_registration":
            self._finish_dns_reg(None, failed=True)
            return
        if kind == "dns_cache":
            self._finish_dns_cache(None, failed=True)
            return
        if kind == "ipv4_neighbor":
            self._finish_ipv4_neighbor(None, failed=True)
            return
        if kind == "dhcp_client_service":
            self._finish_dhcp_client_service(None, failed=True)
            return
        if kind == "rsc_status":
            self._finish_rsc_status(None, failed=True)
            return
        if kind == "prefix_precedence":
            self._finish_prefix_precedence(None, failed=True)
            return
        if kind == "ncsi_probe":
            self._finish_ncsi_probe(None, failed=True)
            return
        if kind == "wlan_radio":
            self._finish_wlan_radio(None, failed=True)
            return
        if kind == "wlan_phy":
            self._finish_wlan_phy(None, failed=True)
            return
        if kind == "wlan_autoconfig":
            self._finish_wlan_autoconfig(None, failed=True)
            return
        if kind == "port_exclusion":
            self._finish_port_exclusion(None, failed=True)
            # This fixed failure arrives only after the exact sensitive
            # terminal/pool drain. A prior confirmed close must not hang.
            if self._closing:
                self.close()
            return
        if kind == "smb_policy":
            self._finish_smb_policy(None, failed=True)
            return
        if kind == "discovery_services":
            self._finish_discovery_services(None, failed=True)
            return
        if kind == "protocol_bindings":
            self._finish_protocol_bindings(None, failed=True)
            return
        if kind == "ipv6_global_policy":
            self._finish_ipv6_global_policy(None, failed=True)
            return
        if kind == "firewall_policy":
            self._finish_firewall_policy(None, failed=True)
            return
        if kind == "wired_rates":
            self._finish_wired_rates(None, failed=True)
            return
        if kind == "power_config":
            self._finish_power_config(None, failed=True)
            return
        if kind == "default_neighbor":
            self._finish_default_neighbor(None, failed=True)
            return
        if kind == "dns_client_service":
            self._finish_dns_client_service(None, failed=True)
            return
        if kind == "mtu_store":
            self._finish_mtu_store(None, failed=True)
            return
        if kind == "conflict_history":
            self._finish_conflict_history(None, failed=True)
            return
        if kind == "wpad_config":
            self._finish_wpad_config(None, failed=True)
            return
        if kind == "connection_cost":
            self._finish_connection_cost(None, failed=True)
            return
        if kind == "doh_correlation":
            self._finish_doh_correlation(None, failed=True)
            return
        if kind == "resume":
            self._finish_resume(None, failed=True)
            return
        if kind == "network_profiles":
            self.scenario_page.finish_network_profiles(None if self._closing else ProfileSnapshot(ProfileStatus.UNAVAILABLE))
            return
        if kind in ("repair", "rollback", "hosts_save"):
            self.hosts_page.finish_lookup_mutation()
        if kind == "portal_hint":
            cancel, self._portal_hint_cancel = self._portal_hint_cancel, None
            result = None if self._closing or cancel is None else (
                PortalHint.CANCELLED if cancel.is_set() else PortalHint.UNAVAILABLE)
            self.scenario_page.finish_portal_hint(result)
            return
        if kind == "lan_route":
            self.scenario_page.finish_lan_route(None if self._closing else RouteHint())
            return
        if kind == "destination":
            cancel, self._destination_cancel = self._destination_cancel, None
            allowed = (cancel is not None and not cancel.is_set() and not self._closing
                       and self.settings.get_bool("allow_network_probe"))
            self.scenario_page.finish_destination(LookupResult.UNAVAILABLE if allowed else None)
            return
        if kind == "observation":
            self._observation_stop = None
            self.scenario_page.finish_observation(None, failed=not self._closing)
            return
        if kind == "adapter_counter":
            self.scenario_page.finish_adapter_counter(None if self._closing else AdapterCounterHint())
            return
        if kind == "dns_suffix":
            self.scenario_page.finish_dns_suffix(None if self._closing else DnsSuffixHint())
            return
        if kind == "dns_policy":
            self.scenario_page.finish_dns_policy(None if self._closing else DnsPolicyHint())
            return
        if kind == "ip_states":
            self.scenario_page.finish_ip_states(None if self._closing else AddressStates())
            return
        if kind == "proxy_env":
            self.scenario_page.finish_proxy_env(None if self._closing else ProxyEnvironment())
            return
        if kind == "net_device_codes":
            self.scenario_page.finish_net_device_codes(None if self._closing else NetDeviceCodes())
            return
        if kind == "wifi_availability":
            self.scenario_page.finish_wifi_availability(None if self._closing else WifiAvailability())
            return
        if kind == "dhcp_history":
            self.scenario_page.finish_dhcp_history(None if self._closing else DhcpHistory())
            return
        if kind == "wlan_history":
            self.scenario_page.finish_wlan_history({"state": "unavailable"})
            return
        # 更新检查失败一律静默：诊断工具不该因为自己连不上更新服务器
        # 而给用户报错，那既无意义又制造焦虑。
        if kind == "update":
            log.debug("更新检查失败（已忽略）: %s", msg)
            return
        if kind in ("repair", "rollback", "hosts_save"):
            # Worker errors do not establish whether a write already took place.
            self.state.mark_report_historical()
        if kind == "scan":
            self._scan_context = None
            self._scan_scenario = None
            self.dashboard.set_busy(False)
        if kind in ("repair", "dryrun"):
            self.repair_page.set_running(False)
        self._set_status(t("report.historical_short") if self.state.report_historical else "任务失败")
        log.error("任务失败[%s]: %s", kind, msg)
        QMessageBox.critical(
            self, "任务失败",
            f"操作未能完成：\n\n{msg}\n\n若反复出现，请到「报告与日志」导出诊断报告。"
        )

    def _render_repair_report(self, report, dry_run: bool) -> None:
        aborted = bool(getattr(report, "aborted", False))
        if not dry_run and not aborted and (report.ok_count or report.fail_count):
            self.state.mark_report_historical()
        self.repair_page.set_running(False, "")
        for r in getattr(report, "results", []):
            self.repair_page.update_result(r)
        if dry_run:
            self.backup_page.refresh()
            if aborted:
                QMessageBox.warning(
                    self, "演练中止",
                    f"备份阶段失败，未修改任何系统设置。\n\n"
                    f"{getattr(report, 'abort_reason', '') or '未知错误'}"
                )
            else:
                planned = getattr(report, "planned_action_count", None)
                title = t("repair.dry_result.title")
                lines = [t("repair.dry_result.unchanged")]
                if planned == 0:
                    title = t("repair.dry_result.empty_title")
                    lines.append(t("repair.dry_result.empty"))
                elif planned is None:
                    lines.append(t("repair.dry_result.unknown"))
                else:
                    lines.append(t("repair.dry_result.planned", n=planned))
                if report.skipped_count:
                    lines.append(t("repair.dry_result.skipped", n=report.skipped_count))
                if report.session_id:
                    lines.append(t("repair.dry_result.session", id=report.session_id))
                QMessageBox.information(self, title, "\n\n".join(lines))
            return

        ok = report.ok_count
        pending = report.pending_restart_count
        fail = report.fail_count
        skipped = report.skipped_count
        self.backup_page.refresh()
        # 汇总文字由 engine 组装（可单测），UI 不再自己拼"成功 N 项"——
        # 那样会让"全部跳过"看起来像什么都没发生。
        lines = repair_engine.repair_summary_lines(report)
        write_audit(event="repair", target="一键修复",
                    detail=(f"中止：{getattr(report, 'abort_reason', '')}" if aborted
                            else t("repair.stack.audit", completed=report.completed_count,
                                   pending=pending, failed=fail, skipped=skipped) if pending
                            else f"成功 {ok}，失败 {fail}，跳过 {skipped}"),
                    ok=(None if pending and not aborted and fail == 0
                        else not aborted and ok > 0 and fail == skipped == 0),
                    session_id=report.session_id)
        if aborted:
            QMessageBox.warning(self, "修复已中止", "\n".join(lines))
        elif pending:
            QMessageBox.warning(self, t("repair.stack.pending_title"), "\n".join(lines))
        else:
            QMessageBox.information(self, "修复完成", "\n".join(lines))

    def _render_rollback(self, report) -> None:
        ok = report.ok_count
        fail = report.fail_count
        skipped = report.skipped_count
        if ok or fail:
            self.state.mark_report_historical()
        self.backup_page.refresh()
        # 逐项原因由 engine 组装，UI 不重复这套判断逻辑（也便于单元测试）
        msg = "\n".join(repair_engine.rollback_summary_lines(report))
        write_audit(event="rollback", target="回滚备份",
                    detail=f"成功 {ok}，失败 {fail}，未还原 {skipped}",
                    ok=not report.error and ok > 0 and fail == skipped == 0,
                    session_id=report.session_id)
        QMessageBox.information(self, "回滚结果", msg)

    # ------------------------------------------------------------------ #
    # 杂项
    # ------------------------------------------------------------------ #
    def _set_status(self, text: str) -> None:
        self.status_chip.setText(text[:46])
        self.status_chip.setToolTip("")
        self.status_chip.setAccessibleDescription("")

    def _pulse_status(self) -> None:
        self._pulse_phase += 0.35
        dots = "." * (int(self._pulse_phase) % 4)
        base = self.status_chip.text().rstrip(".")
        self.status_chip.setText(base + dots)

    def _elevate(self) -> None:
        if self._runner.busy:
            self.toast.show_message("当前有任务正在运行，请完成后再以管理员身份重启")
            return
        try:
            from app.sysutil import relaunch_as_admin
        except ImportError as exc:
            QMessageBox.warning(self, "不可用", f"提权模块不可用：{exc}")
            return
        # 先释放单实例互斥体，再拉起提权进程，避免新进程抢在旧进程退出前检测到互斥体而直接退出
        if self._instance_guard is not None:
            self._instance_guard.release()
        try:
            launched = relaunch_as_admin()
        except OSError:
            log.exception("启动管理员进程失败")
            launched = False
        if launched:
            self.close()
        else:
            if self._instance_guard is not None and not self._instance_guard.acquire():
                QMessageBox.warning(self, "已有实例", "另一个实例已启动，当前窗口将关闭。")
                self.close()
                return
            QMessageBox.information(
                self, "已取消",
                "未获得管理员权限，软件将以只读模式继续运行。\n"
                "体检、报告导出、备份查看仍然可用。"
            )

    def _show_env_checks(self) -> None:
        try:
            from app.sysutil import run_env_checks
        except ImportError as exc:
            QMessageBox.warning(self, "不可用", f"环境自检模块不可用：{exc}")
            return
        try:
            checks = run_env_checks()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "自检失败", str(exc))
            return
        dlg = _EnvDialog(checks, self)
        dlg.exec()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._runner.busy and self._pending_kind in ("repair", "rollback", "hosts_save", "backup", "dryrun"):
            event.ignore()
            self.toast.show_message(t("msg.exit_guarded_wait"))
            return
        if self._runner.busy:
            event.ignore()
            if self._closing:
                return
            # 对话框有嵌套事件循环，任务可能在用户选择前自然结束。
            box = QMessageBox(self)
            box.setWindowTitle(t("msg.exit_title"))
            box.setText(t("msg.exit_body"))
            box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            box.button(QMessageBox.StandardButton.Yes).setText(t("msg.exit_cancel_task"))
            box.button(QMessageBox.StandardButton.No).setText(t("msg.exit_keep_running"))
            box.setDefaultButton(QMessageBox.StandardButton.No)
            prior_exclusion = self._port_exclusion_lane if self._pending_kind == "port_exclusion" else None
            if box.exec() != QMessageBox.StandardButton.Yes:
                return
            if self._runner.busy:
                # Confirmation for a finished exclusion must not cancel a
                # replacement task that began in the nested modal loop.
                if prior_exclusion is not None and self._port_exclusion_lane is not prior_exclusion:
                    return
                if self._pending_kind == "port_exclusion":
                    lane = self._port_exclusion_lane
                    if lane is None or lane is not prior_exclusion or lane[0] is not self._runner:
                        return
                    lane[6].set()
                    if self._runner.sensitive_quarantined:
                        self._on_port_exclusion_quarantined(lane[3])
                        self.toast.show_message(t("port_exclusion_member.quarantine_close"))
                        return
                    lane[2].stop(lane[3], render=False)
                if self._pending_kind == "resume" and self._resume_stop is not None:
                    self._resume_stop.set()
                if self._pending_kind == "observation" and self._observation_stop is not None:
                    self._observation_stop.set()
                if self._pending_kind == "destination":
                    self._destination_cancel.set()
                if self._pending_kind == "portal_hint" and self._portal_hint_cancel is not None:
                    self._portal_hint_cancel.set()
                if self._runner.cancel():
                    self._closing = True
                    self._update_check_pending = False
                    self.setEnabled(False)
                    self._set_status(t("msg.exit_wait_status"))
                return
        self._closing = True
        self.pt.stop()
        super().closeEvent(event)


class _EnvDialog(QDialog):
    def __init__(self, checks, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("环境自检")
        self.setMinimumWidth(620)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(9)
        title = QLabel("运行环境自检")
        title.setObjectName("H2")
        lay.addWidget(title)

        colors = {"ok": T.ACCENT, "warn": T.WARN, "critical": T.DANGER}
        status_labels = {severity: t(f"sev.{severity}") for severity in colors}
        unknown = t("common.unknown")
        for c in checks:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 3, 0, 3)
            status = QLabel(status_labels.get(c.severity, unknown))
            status.setFixedWidth(max(status.fontMetrics().horizontalAdvance(label) for label in (*status_labels.values(), unknown)))
            status.setStyleSheet(f"color:{colors.get(c.severity, T.TEXT_FAINT)};")
            h.addWidget(status)
            name = QLabel(c.name)
            name.setFixedWidth(130)
            name.setStyleSheet(f"color:{T.TEXT};")
            h.addWidget(name)
            det = QLabel(c.detail)
            det.setWordWrap(True)
            det.setObjectName("Caption")
            h.addWidget(det, 1)
            lay.addWidget(row)
            if c.ok is False and c.fix_hint:
                hint = QLabel(f"    → {c.fix_hint}")
                hint.setStyleSheet(f"color:{T.TEXT_FAINT};font-size:8.5pt;")
                hint.setWordWrap(True)
                lay.addWidget(hint)

        lay.addStretch(1)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        btns.rejected.connect(self.reject)
        btns.accepted.connect(self.accept)
        lay.addWidget(btns)


def _needs_elevation(action_id: str) -> bool:
    """查动作元数据判断是否需要提权。未登记的动作按需要提权处理（保守）。"""
    from core.action_ids import ACTIONS

    meta = ACTIONS.get(action_id)
    return True if meta is None else meta.requires_elevation


__all__ = ["MainWindow", "WINDOW_TITLE"]
