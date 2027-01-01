"""场景选择页 —— 用户旅程的起点。

设计动机：普通用户不知道"我该跑哪几项检测"。他们只知道症状。
这一页把症状翻译成检测计划，是参考项目里最有价值的一个设计。

交互：
  * 7 张卡片，每张一个场景（图标 + 场景名 + 一句话描述 + 检测项数）
  * 点击卡片立即开始对应体检
  * 底部保留"完整体检"作为兜底
"""
from __future__ import annotations

import weakref

from PySide6.QtCore import QEvent, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QTextOption
from PySide6.QtWidgets import (
    QApplication, QDialog, QGridLayout, QHBoxLayout, QLabel, QLayout, QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QStyle, QStyleOptionButton, QStylePainter, QVBoxLayout, QWidget, QWidgetItem,
)
from shiboken6 import delete as _delete_layout_item, isValid as _valid_layout_item

from core.i18n import t
from core.destination_lookup import LookupResult
from core.lan_route_hint import (
    RouteHint, comparable_hint as comparable_lan_route, comparison_lines as lan_route_comparison_lines,
    display_lines as lan_route_lines, normalize_private_ipv4, valid_hint as valid_lan_route,
)
from core.portal_hint import PortalHint
from core.adapter_counter_hint import AdapterCounterHint, valid_result as valid_adapter_counter, display_lines as adapter_counter_lines
from core.connection_observation import Observation, display_lines as observation_lines, valid_observation
from core.resume_comparison import ResumeSnapshot, has_evidence as resume_has_evidence, valid_snapshot as valid_resume_snapshot, display_lines as resume_lines
from core.wlan_history import display_lines, validate_result
from core.dhcp_history import DhcpHistory, display_lines as dhcp_history_lines, valid_result as valid_dhcp_history
from core.dns_suffix_hint import DnsSuffixHint, display_lines as dns_suffix_lines, valid_result as valid_dns_suffix
from core.dns_policy_hint import DnsPolicyHint, display_lines as dns_policy_lines, valid_result as valid_dns_policy
from core.ip_address_states import AddressStates, display_lines as ip_states_lines, valid_result as valid_ip_states
from core.proxy_environment import ProxyEnvironment, display_lines as proxy_env_lines, valid_result as valid_proxy_env
from core.net_device_codes import NetDeviceCodes, display_lines as net_device_code_lines, valid_result as valid_net_device_codes
from core.wifi_availability import WifiAvailability, display_lines as wifi_availability_lines, valid_result as valid_wifi_availability
from core.scenarios import all_scenarios, get_scenario
from core.network_profile_hint import ProfileSnapshot, ProfileCategory, validate_profile_snapshot
from core.smb_client_policy import SmbClientPolicy, valid_result as valid_smb_policy, display_lines as smb_policy_lines
from core.network_discovery_services import DiscoveryServiceSnapshot, valid_result as valid_discovery_services, display_lines as discovery_services_lines
from core.protocol_bindings import BindingSnapshot, valid_result as valid_binding_snapshot, display_lines as binding_lines, status_key as binding_status_key
from core.ipv6_global_policy import IPv6PolicySnapshot, valid_result as valid_ipv6_policy, display_lines as ipv6_policy_lines, status_key as ipv6_policy_status_key
from core.wired_link_rates import WiredSnapshot, valid_result as valid_wired_snapshot, display_lines as wired_lines, status_key as wired_status_key
from core.adapter_power_config import PowerSnapshot, valid_result as valid_power_snapshot, display_lines as power_lines, status_key as power_status_key
from core.ipv6_default_neighbor import NeighborSnapshot, valid_result as valid_neighbor_snapshot, display_lines as neighbor_lines, status_key as neighbor_status_key
from core.dns_client_service import DnsClientServiceSnapshot, valid_result as valid_dns_client_snapshot, display_lines as dns_client_lines, status_key as dns_client_status_key
from core.mtu_store_observation import MtuStoreSnapshot, valid_result as valid_mtu_store_snapshot, display_lines as mtu_store_lines, status_key as mtu_store_status_key
from core.tcpip_conflict_history import ConflictSnapshot, valid_result as valid_conflict_snapshot, display_lines as conflict_lines, status_key as conflict_status_key
from core.proxy_autodetect import WpadSnapshot, valid_result as valid_wpad_snapshot, display_lines as wpad_lines, status_key as wpad_status_key
from core.connection_cost import CostSnapshot, valid_result as valid_cost_snapshot, display_lines as cost_lines, status_key as cost_status_key
from core.doh_correlation import DohSnapshot, valid_result as valid_doh_snapshot, display_lines as doh_lines, status_key as doh_status_key
from core.firewall_profile_hint import FirewallPolicySnapshot, valid_result as valid_firewall_snapshot, display_lines as firewall_lines, status_key as firewall_status_key
from app.ui.theme import T, ui_font
from app.ui.widgets import Panel
from app.ui.diagnostic_index_model import INDEX_IDS, index_entries
from app.ui.pages.diagnostic_index import DiagnosticIndexDialog
from app.ui.pages.local_tcp_listener import LocalListenerPanel
from app.ui.pages.local_udp_endpoint import LocalUdpEndpointPanel
from app.ui.pages.remote_tcp_states import RemoteTcpPanel
from app.ui.pages.ip_interface_route_preferences import RoutePreferencePanel
from app.ui.pages.dns_registration_config import DnsRegistrationPanel
from app.ui.pages.dns_cache_observation import DnsCachePanel
from app.ui.pages.dhcp_client_service import DhcpClientServicePanel
from app.ui.pages.adapter_rsc_status import RscPanel
from app.ui.pages.prefix_precedence import PrefixPrecedencePanel
from app.ui.pages.ncsi_probe_config import NcsiProbePanel
from app.ui.pages.wlan_radio_status import WlanRadioPanel
from app.ui.pages.wlan_phy_capability import WlanPhyPanel
from app.ui.pages.wlan_autoconfig import WlanAutoConfigPanel
from app.ui.pages.ipv4_neighbor_cache import IPv4NeighborPanel
from app.ui.pages.port_bind_guide import PortBindGuidePanel
from app.ui.pages.port_exclusion_membership import PortExclusionMembership
from app.ui.pages.wifi_manual_guide import WifiManualGuideButton
from app.ui.pages.wifi_saved_networks import WifiSavedNetworksButton
from app.ui.pages.printer_manual_guide import PrinterManualGuideButton


def _dispose_button_items(items, delete_item=_delete_layout_item, valid_item=_valid_layout_item) -> None:
    # QLayout owns the transferred items, not their QWidget instances.
    # Drain just the Python list; this can run after the layout's native
    # object is invalid, so do not call any QObject or widget methods here.
    while items:
        item = items.pop()
        if valid_item(item):
            delete_item(item)


class _ResponsiveButtonRow(QLayout):
    """A small button-only row that stacks at its real content width.

    Keep the widgets and their focus/signal identities unchanged. Qt owns
    their layout items; no visibility, font, or parent changes are needed.
    """

    def __init__(self, spacing: int) -> None:
        super().__init__()
        self._items = []
        # A plain QWidgetItem has a non-owning widget pointer and no widget
        # cache cleanup in its destructor (Qt 6.12). The destroyed callback
        # retains only the item list, never the layout or its buttons.
        self.destroyed.connect(lambda _object=None, items=self._items: _dispose_button_items(items))
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(spacing)

    def __del__(self, dispose=_dispose_button_items):
        # Fallback for Python-owned/uninstalled layouts; idempotent with
        # the native destroyed signal and safe on an invalid layout wrapper.
        dispose(getattr(self, "_items", []))

    def addWidget(self, widget) -> None:  # noqa: N802
        self.addChildWidget(widget)
        self.addItem(QWidgetItem(widget))

    def addItem(self, item) -> None:  # noqa: N802
        self._items.append(item)
        self.invalidate()

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index):  # noqa: N802
        return self._items[index] if 0 <= index < self.count() else None

    def takeAt(self, index):  # noqa: N802
        if 0 <= index < self.count():
            # Qt/caller now owns this item; parent/children are untouched.
            item = self._items.pop(index)
            if _valid_layout_item(self):
                self.invalidate()
            return item
        return None

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientation.Horizontal

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def _natural(self):
        # Recompute after text/style/font/size-policy changes, rather than
        # keeping measurements from a previous locale or geometry.
        return [(item, item.minimumSize().expandedTo(item.sizeHint()))
                for item in self._items if not item.isEmpty()]

    def minimumSize(self) -> QSize:  # noqa: N802
        natural = self._natural()
        m = self.contentsMargins()
        return QSize(max((s.width() for _, s in natural), default=0) + m.left() + m.right(),
                     max((s.height() for _, s in natural), default=0) + m.top() + m.bottom())

    def sizeHint(self) -> QSize:  # noqa: N802
        natural = self._natural()
        m = self.contentsMargins()
        width = sum(s.width() for _, s in natural) + max(0, len(natural) - 1) * self.spacing()
        return QSize(width + m.left() + m.right(),
                     max((s.height() for _, s in natural), default=0) + m.top() + m.bottom())

    def _placement(self, width: int):
        natural = self._natural()
        m = self.contentsMargins()
        available = max(0, width - m.left() - m.right())
        gap = self.spacing()
        if not natural:
            return [], m.top() + m.bottom()
        required = sum(s.width() for _, s in natural) + (len(natural) - 1) * gap
        placements = []
        if available >= required:
            # Preserve equal distribution of surplus in the horizontal row.
            extra, remainder = divmod(available - required, len(natural))
            height = max(s.height() for _, s in natural)
            x = m.left()
            for index, (item, size) in enumerate(natural):
                item_width = size.width() + extra + int(index < remainder)
                y = m.top() + (height - size.height()) // 2
                placements.append((item, QRect(x, y, item_width, size.height())))
                x += item_width + gap
        else:
            height = sum(s.height() for _, s in natural) + (len(natural) - 1) * gap
            y = m.top()
            for item, size in natural:
                # The declared minimum width normally prevents a narrower
                # assignment. Do not squeeze a button below its natural size.
                placements.append((item, QRect(m.left(), y, max(available, size.width()), size.height())))
                y += size.height() + gap
        return placements, height + m.top() + m.bottom()

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._placement(width)[1]

    def minimumHeightForWidth(self, width: int) -> int:  # noqa: N802
        return self.heightForWidth(width)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802
        super().setGeometry(rect)
        placements, _ = self._placement(rect.width())
        for item, target in placements:
            item.setGeometry(target.translated(rect.topLeft()))


class _AdapterCounterStartButton(QPushButton):
    """Preserve the canonical action label; wrap only if one line cannot fit.

    Use Qt's native button style with an explicit two-line option, not
    elision, a smaller font, or an undersized maximum width. At a normal
    width/font the native QPushButton measurement and paint are unchanged.
    """

    _ENGLISH = "Observe adapter error and discard counters"
    _WRAPPED = "Observe adapter error\nand discard counters"

    def __init__(self, scroll: QScrollArea) -> None:
        super().__init__("")
        self._scroll_ref = weakref.ref(scroll)
        self._last_available = None

    def _available_width(self) -> int | None:
        scroll = self._scroll_ref()
        panel = self.parentWidget()
        if scroll is None or not isinstance(panel, Panel):
            return None
        inner_layout = scroll.widget().layout()
        if inner_layout is None:
            return None
        inner = inner_layout.contentsMargins()
        body = panel.body.contentsMargins()
        return max(0, scroll.viewport().width() - inner.left() - inner.right()
                   - body.left() - body.right() - 2 * panel.frameWidth())

    def _display_text(self) -> str:
        text = self.text()
        available = self._available_width()
        if (text == self._ENGLISH and available is not None
                and super().sizeHint().width() > available):
            return self._WRAPPED
        return text

    def _display_option(self) -> QStyleOptionButton:
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = self._display_text()
        return option

    def sizeHint(self) -> QSize:  # noqa: N802
        native = super().sizeHint()
        text = self._display_text()
        if text == self.text():
            return native
        option = self._display_option()
        size = self.fontMetrics().size(Qt.TextFlag.TextShowMnemonic.value, text)
        option.rect = QRect(0, 0, size.width(), size.height())
        return self.style().sizeFromContents(QStyle.ContentsType.CT_PushButton, option, size, self)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def paintEvent(self, event) -> None:  # noqa: N802
        if self._display_text() == self.text():
            super().paintEvent(event)
            return
        option = self._display_option()
        painter = QStylePainter(self)
        painter.drawControl(QStyle.ControlElement.CE_PushButton, option)
        painter.end()

    def refresh_viewport(self) -> None:
        available = self._available_width()
        if available != self._last_available:
            self._last_available = available
            self.updateGeometry()
            self.update()


class _ScenarioWrappedReadButton(_AdapterCounterStartButton):
    """Reuse native, non-eliding two-line paint for one exact read label."""

    def __init__(self, scroll: QScrollArea, english: str, wrapped: str) -> None:
        self._ENGLISH = english
        self._WRAPPED = wrapped
        super().__init__(scroll)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        # The native minimum is authoritative when no display wrapping is
        # needed. Use the inherited measured two-line minimum otherwise.
        if self._display_text() == self.text():
            return super(_AdapterCounterStartButton, self).minimumSizeHint()
        return self.sizeHint()


class _ScenarioWifiManualGuideButton(WifiManualGuideButton):
    """Keep the shared manual-guide label and dialog behavior unchanged.

    Only this scenario viewport uses native two-line display if required.
    """

    _ENGLISH = "Can't find Wi-Fi networks? Manual guide"
    _WRAPPED = "Can't find Wi-Fi networks?\nManual guide"

    def __init__(self, scroll: QScrollArea) -> None:
        super().__init__()
        self._scroll_ref = weakref.ref(scroll)
        self._last_available = None

    def _available_width(self) -> int | None:
        scroll_ref = getattr(self, "_scroll_ref", None)
        scroll = scroll_ref() if scroll_ref is not None else None
        panel = self.parentWidget()
        if scroll is None or not isinstance(panel, Panel):
            return None
        inner_widget = scroll.widget()
        inner_layout = inner_widget.layout() if inner_widget is not None else None
        if inner_layout is None:
            return None
        inner = inner_layout.contentsMargins()
        body = panel.body.contentsMargins()
        return max(0, scroll.viewport().width() - inner.left() - inner.right()
                   - body.left() - body.right() - 2 * panel.frameWidth())

    def _display_text(self) -> str:
        text = self.text()
        available = self._available_width()
        if (text == self._ENGLISH and available is not None
                and super().sizeHint().width() > available):
            return self._WRAPPED
        return text

    def _display_option(self) -> QStyleOptionButton:
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = self._display_text()
        return option

    def sizeHint(self) -> QSize:  # noqa: N802
        native = super().sizeHint()
        text = self._display_text()
        if text == self.text():
            return native
        option = self._display_option()
        size = self.fontMetrics().size(Qt.TextFlag.TextShowMnemonic.value, text)
        option.rect = QRect(0, 0, size.width(), size.height())
        return self.style().sizeFromContents(QStyle.ContentsType.CT_PushButton, option, size, self)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def paintEvent(self, event) -> None:  # noqa: N802
        if self._display_text() == self.text():
            super().paintEvent(event)
            return
        option = self._display_option()
        painter = QStylePainter(self)
        painter.drawControl(QStyle.ControlElement.CE_PushButton, option)
        painter.end()

    def refresh_viewport(self) -> None:
        available = self._available_width()
        if available != self._last_available:
            self._last_available = available
            self.updateGeometry()
            self.update()


class _SmbHintLabel(QLabel):
    """Keep full wrapped guidance visible at the assigned width.

    Originally used for SMB; also used for the power-configuration panel.
    """

    def __init__(self) -> None:
        super().__init__("")
        self._height_update = QTimer(self)
        self._height_update.setSingleShot(True)
        self._height_update.timeout.connect(self._fit_text_height)
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.PlainText)

    def _fit_text_height(self) -> None:
        # The scroll content can be wider than the bounded, left-aligned
        # panel. Use the label's actual width, not the outer layout's hint.
        if self.width() > 0:
            required = self.heightForWidth(self.width())
            if required > 0 and self.minimumHeight() != required:
                self.setMinimumHeight(required)

    def setText(self, text: str) -> None:  # noqa: N802
        super().setText(text)
        self._height_update.start(0)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            # Defer geometry changes outside resizeEvent; the owned timer
            # coalesces changes and is destroyed with the label.
            self._height_update.start(0)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._height_update.start(0)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if (event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange)
                and hasattr(self, "_height_update")):
            self._height_update.start(0)


class _WlanHistoryResultLabel(_SmbHintLabel):
    """Measure wrapped guidance without retaining the previous owned minimum.

    Originally WLAN; also used by selected read-only observation panels.
    """

    def __init__(self) -> None:
        self._fit_revision = 0
        self._last_fit = None
        self._owned_minimum = 0
        super().__init__()

    def changeEvent(self, event) -> None:  # noqa: N802
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._fit_revision += 1
        super().changeEvent(event)

    def _fit_text_height(self) -> None:
        width = self.width()
        previous = self.minimumHeight()
        if width <= 0 or previous != self._owned_minimum:
            return
        signature = (width, self.text(), self._fit_revision)
        if self._last_fit == signature:
            return
        # QLabel::heightForWidth expands its result to minimumSize().
        # Drop only our own old height synchronously; no event processing
        # occurs between clearing it, measuring, and setting the new height.
        required = -1
        try:
            if previous:
                self.setMinimumHeight(0)
                # Invalidate QLabel's cached size/minimum hints as well;
                # setting the same wrap flag keeps text/layout semantics.
                self.setWordWrap(self.wordWrap())
            required = self.heightForWidth(width)
        finally:
            self.setMinimumHeight(required if required > 0 else previous)
        if required > 0:
            self._owned_minimum = required
            self._last_fit = signature


class ScenarioCard(QPushButton):
    """一张场景卡。"""

    chosen = Signal(str)

    def __init__(self, scenario, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.scenario = scenario
        self.setObjectName("Card")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(104)
        # QPushButton's default horizontal Minimum policy prevents the grid
        # shrinking to the scroll viewport when wrapped labels have wide hints.
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAutoDefault(False)
        self.clicked.connect(lambda _checked: self.chosen.emit(self.scenario.scenario_id))

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(14)

        icon = QLabel(scenario.icon)
        icon.setFixedSize(42, 42)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setStyleSheet(
            f"font-size:19pt; color:{T.ACCENT};"
            f"background:rgba(0,229,160,0.07); border:1px solid {T.LINE};"
            f"border-radius:11px;"
        )
        lay.addWidget(icon)

        texts = QVBoxLayout()
        texts.setSpacing(3)
        self.title = QLabel(t(scenario.name_key))
        self.title.setWordWrap(True)
        self.title.setFont(ui_font(11, QFont.Weight.DemiBold))
        self.title.setStyleSheet(f"color:{T.TEXT};")
        self.desc = QLabel(t(scenario.desc_key))
        self.desc.setObjectName("Caption")
        self.desc.setWordWrap(True)
        self.count = QLabel(t("scenario.checks_count", n=len(scenario.checks)))
        self.count.setStyleSheet(f"color:{T.TEXT_FAINT}; font-size:8.5pt;")
        texts.addWidget(self.title)
        texts.addWidget(self.desc)
        texts.addWidget(self.count)
        lay.addLayout(texts, 1)

        arrow = QLabel("›")
        arrow.setStyleSheet(f"color:{T.TEXT_FAINT}; font-size:15pt;")
        lay.addWidget(arrow)

        for label in (icon, self.title, self.desc, self.count, arrow):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.retranslate()

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.layout().totalSizeHint()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.layout().totalMinimumSize()

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return max(self.minimumHeight(), self.layout().totalHeightForWidth(width))

    def retranslate(self) -> None:
        self.title.setText(t(self.scenario.name_key))
        self.desc.setText(t(self.scenario.desc_key))
        self.count.setText(t("scenario.checks_count", n=len(self.scenario.checks)))
        self.setAccessibleName(self.title.text())
        self.setAccessibleDescription(self.desc.text())


class ScenarioPage(QWidget):
    """场景选择页。"""

    scenario_chosen = Signal(str)
    diagnostics_requested = Signal()
    wlan_history_requested = Signal()
    dhcp_history_requested = Signal()
    wifi_availability_requested = Signal()
    net_device_codes_requested = Signal()
    proxy_env_requested = Signal()
    dns_suffix_requested = Signal()
    dns_policy_requested = Signal()
    ip_states_requested = Signal()
    destination_requested = Signal(str)
    lan_route_requested = Signal(str)
    lan_route_cancel_requested = Signal()
    adapter_counter_requested = Signal()
    adapter_counter_stop_requested = Signal()
    observation_requested = Signal()
    observation_stop_requested = Signal()
    resume_requested = Signal(str)
    resume_stop_requested = Signal()
    portal_hint_requested = Signal()
    portal_hint_stop_requested = Signal()
    network_profiles_requested = Signal()
    network_profiles_stop_requested = Signal()
    smb_policy_requested = Signal()
    smb_policy_stop_requested = Signal()
    discovery_services_requested = Signal()
    discovery_services_stop_requested = Signal()
    protocol_bindings_requested = Signal()
    protocol_bindings_stop_requested = Signal()
    ipv6_global_policy_requested = Signal()
    ipv6_global_policy_stop_requested = Signal()
    firewall_policy_requested = Signal()
    firewall_policy_stop_requested = Signal()
    wired_rates_requested = Signal()
    wired_rates_stop_requested = Signal()
    power_config_requested = Signal()
    power_config_stop_requested = Signal()
    default_neighbor_requested = Signal()
    default_neighbor_stop_requested = Signal()
    dns_client_service_requested = Signal()
    dns_client_service_stop_requested = Signal()
    mtu_store_requested = Signal()
    mtu_store_stop_requested = Signal()
    conflict_history_requested = Signal()
    conflict_history_stop_requested = Signal()
    wpad_config_requested = Signal()
    wpad_config_stop_requested = Signal()
    connection_cost_requested = Signal()
    connection_cost_stop_requested = Signal()
    doh_correlation_requested = Signal()
    doh_correlation_stop_requested = Signal()

    def __init__(self, state, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self._cards: list[ScenarioCard] = []
        self._diagnostic_index_dialog: DiagnosticIndexDialog | None = None
        self._diagnostic_index_epoch = 0
        self._diagnostic_index_opening = False
        self._wlan_history = None
        self._wlan_history_loading = False
        self._dhcp_history = None
        self._dhcp_history_loading = False
        self._wifi_availability: WifiAvailability | None = None
        self._wifi_availability_loading = False
        self._net_device_codes: NetDeviceCodes | None = None
        self._net_device_codes_loading = False
        self._proxy_env: ProxyEnvironment | None = None
        self._proxy_env_loading = False
        self._dns_suffix: DnsSuffixHint | None = None
        self._dns_suffix_loading = False
        self._dns_policy: DnsPolicyHint | None = None
        self._dns_policy_loading = False
        self._ip_states: AddressStates | None = None
        self._ip_states_loading = False
        self._destination_result = None
        self._destination_loading = False
        self._destination_owner = None
        self._destination_allowed = True
        self._lan_route_owner = None
        self._lan_route_result: RouteHint | None = None
        # One ephemeral, finite baseline. The existing input owns its scope:
        # every edit (including edit then return) clears it; no second target copy.
        self._lan_route_baseline: RouteHint | None = None
        self._lan_route_has_after = False
        self._lan_route_state = "idle"
        self._adapter_counter = None
        self._adapter_counter_state = "idle"
        self._observation_result = None
        self._observation_state = 'idle'
        self._resume_before = None
        self._resume_after = None
        self._resume_owner = None
        self._resume_kind = None
        self._resume_state = 'idle'
        self._resume_dialog: QDialog | None = None
        self._portal_hint_result = None
        self._portal_hint_state = 'idle'
        self._network_profiles: ProfileSnapshot | None = None
        self._network_profiles_state = 'idle'
        self._smb_policy = None
        self._smb_owner = None
        self._smb_state = 'idle'
        self._smb_dialog: QDialog | None = None
        self._discovery_services = None
        self._discovery_owner = None
        self._discovery_state = 'idle'
        self._discovery_dialog: QDialog | None = None
        self._bindings = None
        self._binding_owner = None
        self._binding_state = "idle"
        self._binding_dialog: QDialog | None = None
        self._ipv6_policy = None
        self._ipv6_policy_owner = None
        self._ipv6_policy_state = "idle"
        self._ipv6_policy_dialog: QDialog | None = None
        self._firewall_policy = None
        self._firewall_owner = None
        self._firewall_state = "idle"
        self._firewall_dialog: QDialog | None = None
        self._wired_rates = None
        self._wired_owner = None
        self._wired_state = "idle"
        self._wired_dialog: QDialog | None = None
        self._power_config = None
        self._power_owner = None
        self._power_state = "idle"
        self._power_dialog: QDialog | None = None
        self._default_neighbor = None
        self._neighbor_owner = None
        self._neighbor_state = "idle"
        self._neighbor_dialog: QDialog | None = None
        self._dns_client_service = None
        self._dns_client_owner = None
        self._dns_client_state = "idle"
        self._dns_client_dialog: QDialog | None = None
        self._mtu_store = None
        self._mtu_store_owner = None
        self._mtu_store_state = "idle"
        self._mtu_store_dialog: QDialog | None = None
        self._conflict_history = None
        self._conflict_owner = None
        self._conflict_state = "idle"
        self._conflict_dialog: QDialog | None = None
        self._wpad_config = None
        self._wpad_owner = None
        self._wpad_state = "idle"
        self._wpad_dialog: QDialog | None = None
        self._connection_cost = None
        self._cost_owner = None
        self._cost_state = "idle"
        self._cost_dialog: QDialog | None = None
        self._doh_correlation = None
        self._doh_owner = None
        self._doh_state = "idle"
        self._doh_dialog: QDialog | None = None
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        jump_nav = QWidget()
        jump_layout = QVBoxLayout(jump_nav)
        jump_layout.setContentsMargins(0, 0, 0, 0)
        jump_layout.setSpacing(4)
        self.jump_hint = QLabel("")
        self.jump_hint.setWordWrap(True)
        self.jump_hint.setTextFormat(Qt.TextFormat.PlainText)
        jump_layout.addWidget(self.jump_hint)
        jump_row = _ResponsiveButtonRow(6)
        self.btn_jump_proxy = QPushButton("")
        self.btn_jump_lan = QPushButton("")
        self.btn_jump_dns = QPushButton("")
        self.btn_jump_index = QPushButton("")
        for button in (self.btn_jump_proxy, self.btn_jump_lan, self.btn_jump_dns):
            button.setObjectName("Ghost")
            button.setAutoDefault(False)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            jump_row.addWidget(button)
        self.btn_jump_proxy.clicked.connect(
            lambda: self._jump_to(self.btn_jump_proxy, self.proxy_env_hint, self.btn_proxy_env))
        self.btn_jump_lan.clicked.connect(
            lambda: self._jump_to(self.btn_jump_lan, self.lan_route_hint, self.lan_route_input))
        self.btn_jump_dns.clicked.connect(
            lambda: self._jump_to(self.btn_jump_dns, self.dns_policy_hint, self.btn_dns_policy))
        self.btn_jump_index.setObjectName("Ghost")
        self.btn_jump_index.setAutoDefault(False)
        self.btn_jump_index.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.btn_jump_index.clicked.connect(self._open_diagnostic_index)
        jump_layout.addLayout(jump_row)
        jump_layout.addWidget(self.btn_jump_index, 0, Qt.AlignmentFlag.AlignLeft)
        root.addWidget(jump_nav)

        scroll = QScrollArea()
        self._scenario_scroll = scroll
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        inner = QWidget()
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)

        lay = QVBoxLayout(inner)
        lay.setContentsMargins(2, 2, 10, 10)
        lay.setSpacing(13)

        # 引导语
        self.intro = QLabel("")
        self.intro.setWordWrap(True)
        self.intro.setStyleSheet(
            f"color:{T.TEXT_DIM}; font-size:10pt; padding:2px 0 6px 0;"
        )
        lay.addWidget(self.intro)

        # 场景网格（前 6 个，最后一个是"完整体检"单独放底部）
        grid = QGridLayout()
        grid.setSpacing(11)
        regular = [s for s in all_scenarios() if s.scenario_id != "full"]
        for i, sc in enumerate(regular):
            card = ScenarioCard(sc)
            card.chosen.connect(self.scenario_chosen)
            self._cards.append(card)
            grid.addWidget(card, i // 2, i % 2)
        lay.addLayout(grid)
        self._scenario_grid = grid
        self._scenario_grid_cards = tuple(self._cards)
        self._scenario_grid_columns = 2
        self._scenario_grid_reflowing = False
        self._scenario_grid_timer = QTimer(self)
        self._scenario_grid_timer.setSingleShot(True)
        self._scenario_grid_timer.timeout.connect(self._fit_scenario_grid)
        inner.installEventFilter(self)

        history = Panel()
        self.wlan_history_hint = QLabel("")
        self.wlan_history_hint.setWordWrap(True)
        history.body.addWidget(self.wlan_history_hint)
        self.btn_wlan_history = QPushButton("")
        self.btn_wlan_history.setObjectName("Ghost")
        self.btn_wlan_history.clicked.connect(self.wlan_history_requested.emit)
        history.body.addWidget(self.btn_wlan_history)
        self.wlan_history_result = _WlanHistoryResultLabel()
        history.body.addWidget(self.wlan_history_result)
        self.dhcp_history_hint = QLabel("")
        self.dhcp_history_hint.setWordWrap(True)
        history.body.addWidget(self.dhcp_history_hint)
        self.btn_dhcp_history = QPushButton("")
        self.btn_dhcp_history.setObjectName("Ghost")
        self.btn_dhcp_history.setAutoDefault(False)
        self.btn_dhcp_history.clicked.connect(self.dhcp_history_requested.emit)
        history.body.addWidget(self.btn_dhcp_history)
        self.dhcp_history_result = QLabel("")
        self.dhcp_history_result.setWordWrap(True)
        self.dhcp_history_result.setTextFormat(Qt.TextFormat.PlainText)
        history.body.addWidget(self.dhcp_history_result)
        self.wifi_availability_hint = QLabel("")
        self.wifi_availability_hint.setWordWrap(True)
        history.body.addWidget(self.wifi_availability_hint)
        self.btn_wifi_availability = QPushButton("")
        self.btn_wifi_availability.setObjectName("Ghost")
        self.btn_wifi_availability.setAutoDefault(False)
        self.btn_wifi_availability.clicked.connect(self.wifi_availability_requested.emit)
        history.body.addWidget(self.btn_wifi_availability)
        self.wifi_availability_result = QLabel("")
        self.wifi_availability_result.setWordWrap(True)
        self.wifi_availability_result.setTextFormat(Qt.TextFormat.PlainText)
        history.body.addWidget(self.wifi_availability_result)
        # Sharing-host guidance is separate from the PC's Wi-Fi client observations.
        self.hotspot_host_hint = _WlanHistoryResultLabel()
        self.hotspot_host_hint.setObjectName("hotspot_host_hint")
        self.hotspot_host_hint.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.hotspot_host_hint.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.hotspot_host_hint.setOpenExternalLinks(False)
        self.hotspot_host_hint.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        history.body.addWidget(self.hotspot_host_hint)
        self.wifi_manual_guide = _ScenarioWifiManualGuideButton(scroll)
        history.body.addWidget(self.wifi_manual_guide, 0, Qt.AlignmentFlag.AlignLeft)
        self.wifi_saved_networks = WifiSavedNetworksButton()
        history.body.addWidget(self.wifi_saved_networks, 0, Qt.AlignmentFlag.AlignLeft)
        self.net_device_codes_hint = QLabel("")
        self.net_device_codes_hint.setWordWrap(True)
        history.body.addWidget(self.net_device_codes_hint)
        self.btn_net_device_codes = QPushButton("")
        self.btn_net_device_codes.setObjectName("Ghost")
        self.btn_net_device_codes.setAutoDefault(False)
        self.btn_net_device_codes.clicked.connect(self.net_device_codes_requested.emit)
        history.body.addWidget(self.btn_net_device_codes)
        self.net_device_codes_result = QLabel("")
        self.net_device_codes_result.setWordWrap(True)
        self.net_device_codes_result.setTextFormat(Qt.TextFormat.PlainText)
        history.body.addWidget(self.net_device_codes_result)
        lay.addWidget(history)
        self.wlan_radio = WlanRadioPanel()
        lay.addWidget(self.wlan_radio, 0, Qt.AlignmentFlag.AlignLeft)
        self.wlan_phy = WlanPhyPanel()
        lay.addWidget(self.wlan_phy, 0, Qt.AlignmentFlag.AlignLeft)
        self.wlan_autoconfig = WlanAutoConfigPanel()
        lay.addWidget(self.wlan_autoconfig, 0, Qt.AlignmentFlag.AlignLeft)

        conflict = Panel()
        self.conflict_history_hint = QLabel("")
        self.conflict_history_hint.setWordWrap(True)
        self.conflict_history_hint.setTextFormat(Qt.TextFormat.PlainText)
        conflict.body.addWidget(self.conflict_history_hint)
        self.btn_conflict_history = QPushButton("")
        self.btn_conflict_stop = QPushButton("")
        self.btn_conflict_details = QPushButton("")
        self.btn_conflict_clear = QPushButton("")
        for button in (self.btn_conflict_history, self.btn_conflict_stop, self.btn_conflict_details, self.btn_conflict_clear):
            button.setObjectName("Ghost")
            button.setAutoDefault(False)
            conflict.body.addWidget(button)
        self.btn_conflict_history.clicked.connect(self.conflict_history_requested.emit)
        self.btn_conflict_stop.clicked.connect(self.conflict_history_stop_requested.emit)
        self.btn_conflict_details.clicked.connect(self._view_conflict_history)
        self.btn_conflict_clear.clicked.connect(self.clear_conflict_history)
        self.conflict_history_status = QLabel("")
        self.conflict_history_status.setWordWrap(True)
        self.conflict_history_status.setTextFormat(Qt.TextFormat.PlainText)
        conflict.body.addWidget(self.conflict_history_status)
        self._conflict_panel = conflict
        lay.addWidget(conflict, 0, Qt.AlignmentFlag.AlignLeft)

        observation = Panel()
        self.observation_hint = QLabel("")
        self.observation_hint.setWordWrap(True)
        observation.body.addWidget(self.observation_hint)
        buttons = _ResponsiveButtonRow(12)
        self.btn_observation = QPushButton("")
        self.btn_observation.setObjectName("Ghost")
        self.btn_observation.setAutoDefault(False)
        self.btn_observation.clicked.connect(self.observation_requested.emit)
        buttons.addWidget(self.btn_observation)
        self.btn_observation_stop = QPushButton("")
        self.btn_observation_stop.setObjectName("Ghost")
        self.btn_observation_stop.setAutoDefault(False)
        self.btn_observation_stop.clicked.connect(self.observation_stop_requested.emit)
        buttons.addWidget(self.btn_observation_stop)
        observation.body.addLayout(buttons)
        self.observation_result = QLabel("")
        self.observation_result.setWordWrap(True)
        self.observation_result.setTextFormat(Qt.TextFormat.PlainText)
        observation.body.addWidget(self.observation_result)
        self.adapter_counter_hint = QLabel("")
        self.adapter_counter_hint.setWordWrap(True)
        observation.body.addWidget(self.adapter_counter_hint)
        counter_buttons = _ResponsiveButtonRow(12)
        self.btn_adapter_counter = _AdapterCounterStartButton(scroll)
        self.btn_adapter_counter.setObjectName("Ghost")
        self.btn_adapter_counter.setAutoDefault(False)
        self.btn_adapter_counter.clicked.connect(self.adapter_counter_requested.emit)
        counter_buttons.addWidget(self.btn_adapter_counter)
        self.btn_adapter_counter_stop = QPushButton("")
        self.btn_adapter_counter_stop.setObjectName("Ghost")
        self.btn_adapter_counter_stop.setAutoDefault(False)
        self.btn_adapter_counter_stop.clicked.connect(self.adapter_counter_stop_requested.emit)
        counter_buttons.addWidget(self.btn_adapter_counter_stop)
        observation.body.addLayout(counter_buttons)
        self.adapter_counter_result = QLabel("")
        self.adapter_counter_result.setWordWrap(True)
        self.adapter_counter_result.setTextFormat(Qt.TextFormat.PlainText)
        observation.body.addWidget(self.adapter_counter_result)
        lay.addWidget(observation)

        cost = Panel()
        self.connection_cost_hint = QLabel("")
        self.connection_cost_hint.setWordWrap(True)
        self.connection_cost_hint.setTextFormat(Qt.TextFormat.PlainText)
        cost.body.addWidget(self.connection_cost_hint)
        self.btn_connection_cost = QPushButton("")
        self.btn_cost_stop = QPushButton("")
        self.btn_cost_details = QPushButton("")
        self.btn_cost_clear = QPushButton("")
        for button in (self.btn_connection_cost, self.btn_cost_stop, self.btn_cost_details, self.btn_cost_clear):
            button.setObjectName("Ghost")
            button.setAutoDefault(False)
            cost.body.addWidget(button)
        self.btn_connection_cost.clicked.connect(self.connection_cost_requested.emit)
        self.btn_cost_stop.clicked.connect(self.connection_cost_stop_requested.emit)
        self.btn_cost_details.clicked.connect(self._view_connection_cost)
        self.btn_cost_clear.clicked.connect(self.clear_connection_cost)
        self.connection_cost_status = QLabel("")
        self.connection_cost_status.setWordWrap(True)
        self.connection_cost_status.setTextFormat(Qt.TextFormat.PlainText)
        cost.body.addWidget(self.connection_cost_status)
        self._cost_panel = cost
        lay.addWidget(cost, 0, Qt.AlignmentFlag.AlignLeft)

        resume = Panel()
        self.resume_hint = QLabel("")
        self.resume_hint.setWordWrap(True)
        self.resume_hint.setTextFormat(Qt.TextFormat.PlainText)
        resume.body.addWidget(self.resume_hint)
        self.resume_history_hint = QLabel("")
        self.resume_history_hint.setWordWrap(True)
        self.resume_history_hint.setTextFormat(Qt.TextFormat.PlainText)
        resume.body.addWidget(self.resume_history_hint)
        self.btn_resume_history = QPushButton("")
        self.btn_resume_history.setObjectName("Ghost")
        self.btn_resume_history.setAutoDefault(False)
        self.btn_resume_history.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.btn_resume_history.clicked.connect(
            lambda: self._jump_to(self.btn_resume_history, self.wlan_history_hint, self.btn_wlan_history))
        resume.body.addWidget(self.btn_resume_history)
        row = QVBoxLayout()
        self.btn_resume_baseline = QPushButton("")
        self.btn_resume_after = QPushButton("")
        for button in (self.btn_resume_baseline, self.btn_resume_after):
            button.setObjectName("Ghost")
            button.setAutoDefault(False)
            row.addWidget(button)
        self.btn_resume_baseline.clicked.connect(lambda: self.resume_requested.emit("baseline"))
        self.btn_resume_after.clicked.connect(lambda: self.resume_requested.emit("after"))
        resume.body.addLayout(row)
        row = QVBoxLayout()
        self.btn_resume_stop = QPushButton("")
        self.btn_resume_clear = QPushButton("")
        for button in (self.btn_resume_stop, self.btn_resume_clear):
            button.setObjectName("Ghost")
            button.setAutoDefault(False)
            row.addWidget(button)
        self.btn_resume_stop.clicked.connect(self.resume_stop_requested.emit)
        self.btn_resume_clear.clicked.connect(self.clear_resume)
        resume.body.addLayout(row)
        self.resume_status = QLabel("")
        self.resume_status.setWordWrap(True)
        self.resume_status.setTextFormat(Qt.TextFormat.PlainText)
        resume.body.addWidget(self.resume_status)
        self.btn_resume_details = QPushButton("")
        self.btn_resume_details.setObjectName("Ghost")
        self.btn_resume_details.setAutoDefault(False)
        self.btn_resume_details.clicked.connect(self._view_resume)
        resume.body.addWidget(self.btn_resume_details)
        self._resume_panel = resume
        # The scenario scroll container can be wider than its viewport on
        # some styles. Keep these controls and wrapped instructions inside
        # the actual viewport, with the details in a bounded modal.
        lay.addWidget(resume, 0, Qt.AlignmentFlag.AlignLeft)
        scroll.viewport().installEventFilter(self)
        self._fit_bounded_panels()

        power = Panel()
        self.power_config_hint = _SmbHintLabel()
        power.body.addWidget(self.power_config_hint)
        self.btn_power_config = QPushButton("")
        self.btn_power_stop = QPushButton("")
        self.btn_power_details = QPushButton("")
        self.btn_power_clear = QPushButton("")
        for button in (self.btn_power_config, self.btn_power_stop, self.btn_power_details, self.btn_power_clear):
            button.setObjectName("Ghost")
            button.setAutoDefault(False)
            power.body.addWidget(button)
        self.btn_power_config.clicked.connect(self.power_config_requested.emit)
        self.btn_power_stop.clicked.connect(self.power_config_stop_requested.emit)
        self.btn_power_details.clicked.connect(self._view_power_config)
        self.btn_power_clear.clicked.connect(self.clear_power_config)
        self.power_config_status = _SmbHintLabel()
        power.body.addWidget(self.power_config_status)
        self._power_panel = power
        lay.addWidget(power, 0, Qt.AlignmentFlag.AlignLeft)
        self.rsc_status = RscPanel()
        lay.addWidget(self.rsc_status, 0, Qt.AlignmentFlag.AlignLeft)
        self._fit_bounded_panels()

        portal = Panel()
        self.portal_hint = QLabel("")
        self.portal_hint.setWordWrap(True)
        portal.body.addWidget(self.portal_hint)
        buttons = _ResponsiveButtonRow(12)
        self.btn_portal_hint = _ScenarioWrappedReadButton(
            scroll, "Read Windows connectivity hint", "Read Windows\nconnectivity hint")
        self.btn_portal_hint.setObjectName("Ghost")
        self.btn_portal_hint.setAutoDefault(False)
        self.btn_portal_hint.clicked.connect(self.portal_hint_requested.emit)
        buttons.addWidget(self.btn_portal_hint)
        self.btn_portal_hint_stop = QPushButton("")
        self.btn_portal_hint_stop.setObjectName("Ghost")
        self.btn_portal_hint_stop.setAutoDefault(False)
        self.btn_portal_hint_stop.clicked.connect(self.portal_hint_stop_requested.emit)
        buttons.addWidget(self.btn_portal_hint_stop)
        portal.body.addLayout(buttons)
        self.portal_hint_result = QLabel("")
        self.portal_hint_result.setWordWrap(True)
        self.portal_hint_result.setTextFormat(Qt.TextFormat.PlainText)
        portal.body.addWidget(self.portal_hint_result)
        lay.addWidget(portal)
        proxy_env = Panel()
        self.proxy_env_hint = QLabel("")
        self.proxy_env_hint.setWordWrap(True)
        self.proxy_env_hint.setTextFormat(Qt.TextFormat.PlainText)
        proxy_env.body.addWidget(self.proxy_env_hint)
        self.btn_proxy_env = _ScenarioWrappedReadButton(
            scroll, "Check proxy variable sources", "Check proxy variable\nsources")
        self.btn_proxy_env.setObjectName("Ghost")
        self.btn_proxy_env.setAutoDefault(False)
        self.btn_proxy_env.clicked.connect(self.proxy_env_requested.emit)
        proxy_env.body.addWidget(self.btn_proxy_env)
        self.proxy_env_result = QLabel("")
        self.proxy_env_result.setWordWrap(True)
        self.proxy_env_result.setTextFormat(Qt.TextFormat.PlainText)
        proxy_env.body.addWidget(self.proxy_env_result)
        # Host-side proxy observations do not describe a WSL2 guest.
        self.wsl_guest_hint = _WlanHistoryResultLabel()
        self.wsl_guest_hint.setObjectName("wsl_guest_hint")
        self.wsl_guest_hint.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.wsl_guest_hint.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.wsl_guest_hint.setOpenExternalLinks(False)
        proxy_env.body.addWidget(self.wsl_guest_hint)
        lay.addWidget(proxy_env)

        wpad = Panel()
        # Reuse the existing owned natural-height measurement (including
        # release of the old minimum); ordinary wrapping clipped this panel.
        self.wpad_config_hint = _WlanHistoryResultLabel()
        self.wpad_config_hint.setWordWrap(True)
        self.wpad_config_hint.setTextFormat(Qt.TextFormat.PlainText)
        wpad.body.addWidget(self.wpad_config_hint)
        self.btn_wpad_config = QPushButton("")
        self.btn_wpad_stop = QPushButton("")
        self.btn_wpad_details = QPushButton("")
        self.btn_wpad_clear = QPushButton("")
        for button in (self.btn_wpad_config, self.btn_wpad_stop, self.btn_wpad_details, self.btn_wpad_clear):
            button.setObjectName("Ghost")
            button.setAutoDefault(False)
            wpad.body.addWidget(button)
        self.btn_wpad_config.clicked.connect(self.wpad_config_requested.emit)
        self.btn_wpad_stop.clicked.connect(self.wpad_config_stop_requested.emit)
        self.btn_wpad_details.clicked.connect(self._view_wpad_config)
        self.btn_wpad_clear.clicked.connect(self.clear_wpad_config)
        self.wpad_config_status = _WlanHistoryResultLabel()
        self.wpad_config_status.setWordWrap(True)
        self.wpad_config_status.setTextFormat(Qt.TextFormat.PlainText)
        wpad.body.addWidget(self.wpad_config_status)
        self._wpad_panel = wpad
        lay.addWidget(wpad, 0, Qt.AlignmentFlag.AlignLeft)

        destination = Panel()
        self.destination_hint = QLabel("")
        self.destination_hint.setWordWrap(True)
        destination.body.addWidget(self.destination_hint)
        self.destination_input = QLineEdit()
        self.destination_input.textChanged.connect(self._clear_destination)
        destination.body.addWidget(self.destination_input)
        self.btn_destination = _ScenarioWrappedReadButton(
            scroll, "Check Windows name resolution", "Check Windows\nname resolution")
        self.btn_destination.setObjectName("Ghost")
        self.btn_destination.setAutoDefault(False)
        self.btn_destination.clicked.connect(
            lambda: self.destination_requested.emit(self.destination_input.text()))
        destination.body.addWidget(self.btn_destination)
        self.destination_result = QLabel("")
        self.destination_result.setWordWrap(True)
        self.destination_result.setTextFormat(Qt.TextFormat.PlainText)
        destination.body.addWidget(self.destination_result)
        self.lan_route_hint = QLabel("")
        self.lan_route_hint.setWordWrap(True)
        destination.body.addWidget(self.lan_route_hint)
        self.lan_route_input = QLineEdit()
        self.lan_route_input.textChanged.connect(self._clear_lan_route)
        destination.body.addWidget(self.lan_route_input)
        route_buttons = _ResponsiveButtonRow(12)
        self.btn_lan_route = _ScenarioWrappedReadButton(
            scroll, "Check Windows route selection", "Check Windows\nroute selection")
        self.btn_lan_route.setObjectName("Ghost")
        self.btn_lan_route.setAutoDefault(False)
        self.btn_lan_route.clicked.connect(lambda: self.lan_route_requested.emit(self.lan_route_input.text()))
        route_buttons.addWidget(self.btn_lan_route)
        self.btn_lan_route_cancel = QPushButton("")
        self.btn_lan_route_cancel.setObjectName("Ghost")
        self.btn_lan_route_cancel.setAutoDefault(False)
        self.btn_lan_route_cancel.clicked.connect(self.lan_route_cancel_requested.emit)
        route_buttons.addWidget(self.btn_lan_route_cancel)
        destination.body.addLayout(route_buttons)
        self.lan_route_result = QLabel("")
        self.lan_route_result.setWordWrap(True)
        self.lan_route_result.setTextFormat(Qt.TextFormat.PlainText)
        destination.body.addWidget(self.lan_route_result)
        self.lan_printer_guide = PrinterManualGuideButton()
        destination.body.addWidget(self.lan_printer_guide, 0, Qt.AlignmentFlag.AlignLeft)
        self.lan_route_compare_hint = _WlanHistoryResultLabel()
        self.lan_route_compare_hint.setWordWrap(True)
        self.lan_route_compare_hint.setTextFormat(Qt.TextFormat.PlainText)
        self.lan_route_compare_hint.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.lan_route_compare_hint.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.lan_route_compare_hint.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        destination.body.addWidget(self.lan_route_compare_hint)
        compare_buttons = _ResponsiveButtonRow(12)
        self.btn_lan_route_pin = QPushButton("")
        self.btn_lan_route_clear_baseline = QPushButton("")
        for button, slot in ((self.btn_lan_route_pin, self._pin_lan_route),
                             (self.btn_lan_route_clear_baseline, self._clear_lan_route_baseline)):
            button.setObjectName("Ghost")
            button.setAutoDefault(False)
            button.clicked.connect(slot)
            compare_buttons.addWidget(button)
        destination.body.addLayout(compare_buttons)
        self.lan_route_comparison_labels = tuple(_WlanHistoryResultLabel() for _ in range(4))
        for label in self.lan_route_comparison_labels:
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
            label.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
            label.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            destination.body.addWidget(label)
        self.dns_policy_hint = QLabel("")
        self.dns_policy_hint.setWordWrap(True)
        self.dns_policy_hint.setTextFormat(Qt.TextFormat.PlainText)
        destination.body.addWidget(self.dns_policy_hint)
        self.btn_dns_policy = _ScenarioWrappedReadButton(
            scroll, "Check name-resolution policy", "Check name-resolution\npolicy")
        self.btn_dns_policy.setObjectName("Ghost")
        self.btn_dns_policy.setAutoDefault(False)
        self.btn_dns_policy.clicked.connect(self.dns_policy_requested.emit)
        destination.body.addWidget(self.btn_dns_policy)
        self.dns_policy_result = QLabel("")
        self.dns_policy_result.setWordWrap(True)
        self.dns_policy_result.setTextFormat(Qt.TextFormat.PlainText)
        destination.body.addWidget(self.dns_policy_result)
        self.dns_suffix_hint = QLabel("")
        self.dns_suffix_hint.setWordWrap(True)
        self.dns_suffix_hint.setTextFormat(Qt.TextFormat.PlainText)
        destination.body.addWidget(self.dns_suffix_hint)
        self.btn_dns_suffix = _ScenarioWrappedReadButton(
            scroll, "Check global DNS suffix settings", "Check global DNS\nsuffix settings")
        self.btn_dns_suffix.setObjectName("Ghost")
        self.btn_dns_suffix.setAutoDefault(False)
        self.btn_dns_suffix.clicked.connect(self.dns_suffix_requested.emit)
        destination.body.addWidget(self.btn_dns_suffix)
        self.dns_suffix_result = QLabel("")
        self.dns_suffix_result.setWordWrap(True)
        self.dns_suffix_result.setTextFormat(Qt.TextFormat.PlainText)
        destination.body.addWidget(self.dns_suffix_result)
        lay.addWidget(destination)
        self._wrapped_read_buttons = (
            self.btn_portal_hint, self.btn_proxy_env, self.btn_destination,
            self.btn_lan_route, self.btn_dns_policy, self.btn_dns_suffix,
        )
        self.route_preferences = RoutePreferencePanel()
        lay.addWidget(self.route_preferences, 0, Qt.AlignmentFlag.AlignLeft)
        self.dns_registration = DnsRegistrationPanel()
        lay.addWidget(self.dns_registration, 0, Qt.AlignmentFlag.AlignLeft)
        self.dns_cache = DnsCachePanel()
        lay.addWidget(self.dns_cache, 0, Qt.AlignmentFlag.AlignLeft)
        dns_client = Panel()
        self.dns_client_service_hint = _SmbHintLabel()
        dns_client.body.addWidget(self.dns_client_service_hint)
        self.btn_dns_client_service = QPushButton("")
        self.btn_dns_client_stop = QPushButton("")
        self.btn_dns_client_details = QPushButton("")
        self.btn_dns_client_clear = QPushButton("")
        for button in (self.btn_dns_client_service, self.btn_dns_client_stop, self.btn_dns_client_details, self.btn_dns_client_clear):
            button.setObjectName("Ghost")
            button.setAutoDefault(False)
            dns_client.body.addWidget(button)
        self.btn_dns_client_service.clicked.connect(self.dns_client_service_requested.emit)
        self.btn_dns_client_stop.clicked.connect(self.dns_client_service_stop_requested.emit)
        self.btn_dns_client_details.clicked.connect(self._view_dns_client_service)
        self.btn_dns_client_clear.clicked.connect(self.clear_dns_client_service)
        self.dns_client_service_status = _SmbHintLabel()
        dns_client.body.addWidget(self.dns_client_service_status)
        self._dns_client_panel = dns_client
        lay.addWidget(dns_client, 0, Qt.AlignmentFlag.AlignLeft)
        self.dhcp_client_service = DhcpClientServicePanel()
        lay.addWidget(self.dhcp_client_service, 0, Qt.AlignmentFlag.AlignLeft)
        self.ipv4_neighbor = IPv4NeighborPanel()
        lay.addWidget(self.ipv4_neighbor, 0, Qt.AlignmentFlag.AlignLeft)
        self._fit_bounded_panels()

        doh = Panel()
        self.doh_correlation_hint = QLabel("")
        self.doh_correlation_hint.setWordWrap(True)
        self.doh_correlation_hint.setTextFormat(Qt.TextFormat.PlainText)
        doh.body.addWidget(self.doh_correlation_hint)
        self.btn_doh_correlation = QPushButton("")
        self.btn_doh_stop = QPushButton("")
        self.btn_doh_details = QPushButton("")
        self.btn_doh_clear = QPushButton("")
        for button in (self.btn_doh_correlation, self.btn_doh_stop, self.btn_doh_details, self.btn_doh_clear):
            button.setObjectName("Ghost")
            button.setAutoDefault(False)
            doh.body.addWidget(button)
        self.btn_doh_correlation.clicked.connect(self.doh_correlation_requested.emit)
        self.btn_doh_stop.clicked.connect(self.doh_correlation_stop_requested.emit)
        self.btn_doh_details.clicked.connect(self._view_doh_correlation)
        self.btn_doh_clear.clicked.connect(self.clear_doh_correlation)
        self.doh_correlation_status = QLabel("")
        self.doh_correlation_status.setWordWrap(True)
        self.doh_correlation_status.setTextFormat(Qt.TextFormat.PlainText)
        doh.body.addWidget(self.doh_correlation_status)
        self._doh_panel = doh
        lay.addWidget(doh, 0, Qt.AlignmentFlag.AlignLeft)
        self._fit_bounded_panels()

        ip_states = Panel()
        self.ip_states_hint = QLabel("")
        self.ip_states_hint.setWordWrap(True)
        self.ip_states_hint.setTextFormat(Qt.TextFormat.PlainText)
        ip_states.body.addWidget(self.ip_states_hint)
        self.btn_ip_states = QPushButton("")
        self.btn_ip_states.setObjectName("Ghost")
        self.btn_ip_states.setAutoDefault(False)
        self.btn_ip_states.clicked.connect(self.ip_states_requested.emit)
        ip_states.body.addWidget(self.btn_ip_states)
        # Reuse the existing natural-height measurement, without changing WLAN.
        self.ip_states_result = _WlanHistoryResultLabel()
        self.ip_states_result.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.ip_states_result.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        ip_policy = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        ip_policy.setHeightForWidth(True)
        self.ip_states_result.setSizePolicy(ip_policy)
        ip_states.body.addWidget(self.ip_states_result)
        self._ip_states_panel = ip_states
        lay.addWidget(ip_states, 0, Qt.AlignmentFlag.AlignLeft)

        bindings = Panel()
        self.protocol_bindings_hint = QLabel("")
        self.protocol_bindings_hint.setWordWrap(True)
        self.protocol_bindings_hint.setTextFormat(Qt.TextFormat.PlainText)
        bindings.body.addWidget(self.protocol_bindings_hint)
        self.btn_protocol_bindings = QPushButton("")
        self.btn_binding_stop = QPushButton("")
        self.btn_binding_details = QPushButton("")
        self.btn_binding_clear = QPushButton("")
        for button in (self.btn_protocol_bindings, self.btn_binding_stop, self.btn_binding_details, self.btn_binding_clear):
            button.setObjectName("Ghost")
            button.setAutoDefault(False)
            bindings.body.addWidget(button)
        self.btn_protocol_bindings.clicked.connect(self.protocol_bindings_requested.emit)
        self.btn_binding_stop.clicked.connect(self.protocol_bindings_stop_requested.emit)
        self.btn_binding_details.clicked.connect(self._view_protocol_bindings)
        self.btn_binding_clear.clicked.connect(self.clear_protocol_bindings)
        self.protocol_bindings_status = QLabel("")
        self.protocol_bindings_status.setWordWrap(True)
        self.protocol_bindings_status.setTextFormat(Qt.TextFormat.PlainText)
        bindings.body.addWidget(self.protocol_bindings_status)
        self._binding_panel = bindings
        lay.addWidget(bindings, 0, Qt.AlignmentFlag.AlignLeft)
        self._fit_bounded_panels()

        ipv6_policy = Panel()
        self.ipv6_global_policy_hint = QLabel("")
        self.ipv6_global_policy_hint.setWordWrap(True)
        self.ipv6_global_policy_hint.setTextFormat(Qt.TextFormat.PlainText)
        ipv6_policy.body.addWidget(self.ipv6_global_policy_hint)
        self.btn_ipv6_global_policy = QPushButton("")
        self.btn_ipv6_policy_stop = QPushButton("")
        self.btn_ipv6_policy_details = QPushButton("")
        self.btn_ipv6_policy_clear = QPushButton("")
        for button in (self.btn_ipv6_global_policy, self.btn_ipv6_policy_stop, self.btn_ipv6_policy_details, self.btn_ipv6_policy_clear):
            button.setObjectName("Ghost")
            button.setAutoDefault(False)
            ipv6_policy.body.addWidget(button)
        self.btn_ipv6_global_policy.clicked.connect(self.ipv6_global_policy_requested.emit)
        self.btn_ipv6_policy_stop.clicked.connect(self.ipv6_global_policy_stop_requested.emit)
        self.btn_ipv6_policy_details.clicked.connect(self._view_ipv6_global_policy)
        self.btn_ipv6_policy_clear.clicked.connect(self.clear_ipv6_global_policy)
        self.ipv6_global_policy_status = QLabel("")
        self.ipv6_global_policy_status.setWordWrap(True)
        self.ipv6_global_policy_status.setTextFormat(Qt.TextFormat.PlainText)
        ipv6_policy.body.addWidget(self.ipv6_global_policy_status)
        self._ipv6_policy_panel = ipv6_policy
        lay.addWidget(ipv6_policy, 0, Qt.AlignmentFlag.AlignLeft)
        self.prefix_precedence = PrefixPrecedencePanel()
        lay.addWidget(self.prefix_precedence, 0, Qt.AlignmentFlag.AlignLeft)
        self._fit_bounded_panels()

        neighbor = Panel()
        self.default_neighbor_hint = _SmbHintLabel()
        neighbor.body.addWidget(self.default_neighbor_hint)
        self.btn_default_neighbor = QPushButton("")
        self.btn_neighbor_stop = QPushButton("")
        self.btn_neighbor_details = QPushButton("")
        self.btn_neighbor_clear = QPushButton("")
        for button in (self.btn_default_neighbor, self.btn_neighbor_stop, self.btn_neighbor_details, self.btn_neighbor_clear):
            button.setObjectName("Ghost")
            button.setAutoDefault(False)
            neighbor.body.addWidget(button)
        self.btn_default_neighbor.clicked.connect(self.default_neighbor_requested.emit)
        self.btn_neighbor_stop.clicked.connect(self.default_neighbor_stop_requested.emit)
        self.btn_neighbor_details.clicked.connect(self._view_default_neighbor)
        self.btn_neighbor_clear.clicked.connect(self.clear_default_neighbor)
        self.default_neighbor_status = _SmbHintLabel()
        neighbor.body.addWidget(self.default_neighbor_status)
        self._neighbor_panel = neighbor
        lay.addWidget(neighbor, 0, Qt.AlignmentFlag.AlignLeft)
        self._fit_bounded_panels()

        mtu_store = Panel()
        self.mtu_store_hint = _WlanHistoryResultLabel()
        mtu_store.body.addWidget(self.mtu_store_hint)
        self.btn_mtu_store = QPushButton("")
        self.btn_mtu_store_stop = QPushButton("")
        self.btn_mtu_store_details = QPushButton("")
        self.btn_mtu_store_clear = QPushButton("")
        for button in (self.btn_mtu_store, self.btn_mtu_store_stop, self.btn_mtu_store_details, self.btn_mtu_store_clear):
            button.setObjectName("Ghost")
            button.setAutoDefault(False)
            mtu_store.body.addWidget(button)
        self.btn_mtu_store.clicked.connect(self.mtu_store_requested.emit)
        self.btn_mtu_store_stop.clicked.connect(self.mtu_store_stop_requested.emit)
        self.btn_mtu_store_details.clicked.connect(self._view_mtu_store)
        self.btn_mtu_store_clear.clicked.connect(self.clear_mtu_store)
        self.mtu_store_status = _WlanHistoryResultLabel()
        mtu_store.body.addWidget(self.mtu_store_status)
        self._mtu_store_panel = mtu_store
        lay.addWidget(mtu_store, 0, Qt.AlignmentFlag.AlignLeft)
        self._fit_bounded_panels()

        wired = Panel()
        self.wired_rates_hint = QLabel("")
        self.wired_rates_hint.setWordWrap(True)
        self.wired_rates_hint.setTextFormat(Qt.TextFormat.PlainText)
        wired.body.addWidget(self.wired_rates_hint)
        self.btn_wired_rates = QPushButton("")
        self.btn_wired_stop = QPushButton("")
        self.btn_wired_details = QPushButton("")
        self.btn_wired_clear = QPushButton("")
        for button in (self.btn_wired_rates, self.btn_wired_stop, self.btn_wired_details, self.btn_wired_clear):
            button.setObjectName("Ghost")
            button.setAutoDefault(False)
            wired.body.addWidget(button)
        self.btn_wired_rates.clicked.connect(self.wired_rates_requested.emit)
        self.btn_wired_stop.clicked.connect(self.wired_rates_stop_requested.emit)
        self.btn_wired_details.clicked.connect(self._view_wired_rates)
        self.btn_wired_clear.clicked.connect(self.clear_wired_rates)
        self.wired_rates_status = QLabel("")
        self.wired_rates_status.setWordWrap(True)
        self.wired_rates_status.setTextFormat(Qt.TextFormat.PlainText)
        wired.body.addWidget(self.wired_rates_status)
        self._wired_panel = wired
        lay.addWidget(wired, 0, Qt.AlignmentFlag.AlignLeft)
        self._fit_bounded_panels()

        profiles = Panel()
        self.network_profiles_hint = QLabel("")
        self.network_profiles_hint.setWordWrap(True)
        self.network_profiles_hint.setTextFormat(Qt.TextFormat.PlainText)
        profiles.body.addWidget(self.network_profiles_hint)
        buttons = _ResponsiveButtonRow(12)
        self.btn_network_profiles = QPushButton("")
        self.btn_network_profiles_stop = QPushButton("")
        self.btn_network_profiles_clear = QPushButton("")
        for button in (self.btn_network_profiles, self.btn_network_profiles_stop, self.btn_network_profiles_clear):
            button.setObjectName("Ghost")
            button.setAutoDefault(False)
            buttons.addWidget(button)
        self.btn_network_profiles.clicked.connect(self.network_profiles_requested.emit)
        self.btn_network_profiles_stop.clicked.connect(self.network_profiles_stop_requested.emit)
        self.btn_network_profiles_clear.clicked.connect(self.clear_network_profiles)
        profiles.body.addLayout(buttons)
        self.network_profiles_result = QLabel("")
        self.network_profiles_result.setTextFormat(Qt.TextFormat.PlainText)
        self.network_profiles_result.setWordWrap(True)
        profiles.body.addWidget(self.network_profiles_result)
        self.network_profiles_advice = QLabel("")
        self.network_profiles_advice.setTextFormat(Qt.TextFormat.PlainText)
        self.network_profiles_advice.setWordWrap(True)
        profiles.body.addWidget(self.network_profiles_advice)
        lay.addWidget(profiles)
        self.ncsi_probe = NcsiProbePanel()
        lay.addWidget(self.ncsi_probe, 0, Qt.AlignmentFlag.AlignLeft)
        self._fit_bounded_panels()

        firewall = Panel()
        self.firewall_policy_hint = QLabel("")
        self.firewall_policy_hint.setWordWrap(True)
        self.firewall_policy_hint.setTextFormat(Qt.TextFormat.PlainText)
        firewall.body.addWidget(self.firewall_policy_hint)
        self.btn_firewall_policy = QPushButton("")
        self.btn_firewall_stop = QPushButton("")
        self.btn_firewall_details = QPushButton("")
        self.btn_firewall_clear = QPushButton("")
        for button in (self.btn_firewall_policy, self.btn_firewall_stop, self.btn_firewall_details, self.btn_firewall_clear):
            button.setObjectName("Ghost")
            button.setAutoDefault(False)
            firewall.body.addWidget(button)
        self.btn_firewall_policy.clicked.connect(self.firewall_policy_requested.emit)
        self.btn_firewall_stop.clicked.connect(self.firewall_policy_stop_requested.emit)
        self.btn_firewall_details.clicked.connect(self._view_firewall_policy)
        self.btn_firewall_clear.clicked.connect(self.clear_firewall_policy)
        self.firewall_policy_status = QLabel("")
        self.firewall_policy_status.setWordWrap(True)
        self.firewall_policy_status.setTextFormat(Qt.TextFormat.PlainText)
        firewall.body.addWidget(self.firewall_policy_status)
        self._firewall_panel = firewall
        lay.addWidget(firewall, 0, Qt.AlignmentFlag.AlignLeft)
        self._fit_bounded_panels()

        smb = Panel()
        self.smb_policy_hint = _WlanHistoryResultLabel()
        smb.body.addWidget(self.smb_policy_hint)
        self.smb_policy_ntlm_hint = _WlanHistoryResultLabel()
        self.smb_policy_ntlm_boundary = _WlanHistoryResultLabel()
        self.smb_policy_ntlm_safety = _WlanHistoryResultLabel()
        for guide in (self.smb_policy_ntlm_hint, self.smb_policy_ntlm_boundary, self.smb_policy_ntlm_safety):
            guide.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
            guide.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
            smb.body.addWidget(guide)
        self.btn_smb_policy = QPushButton("")
        self.btn_smb_stop = QPushButton("")
        self.btn_smb_details = QPushButton("")
        self.btn_smb_clear = QPushButton("")
        for button in (self.btn_smb_policy, self.btn_smb_stop, self.btn_smb_details, self.btn_smb_clear):
            button.setObjectName("Ghost")
            button.setAutoDefault(False)
            smb.body.addWidget(button)
        self.btn_smb_policy.clicked.connect(self.smb_policy_requested.emit)
        self.btn_smb_stop.clicked.connect(self.smb_policy_stop_requested.emit)
        self.btn_smb_details.clicked.connect(self._view_smb_policy)
        self.btn_smb_clear.clicked.connect(self.clear_smb_policy)
        self.smb_policy_status = QLabel("")
        self.smb_policy_status.setWordWrap(True)
        self.smb_policy_status.setTextFormat(Qt.TextFormat.PlainText)
        smb.body.addWidget(self.smb_policy_status)
        self._smb_panel = smb
        lay.addWidget(smb, 0, Qt.AlignmentFlag.AlignLeft)
        self._fit_bounded_panels()

        self.local_listener = LocalListenerPanel()
        lay.addWidget(self.local_listener, 0, Qt.AlignmentFlag.AlignLeft)
        self.local_udp = LocalUdpEndpointPanel()
        lay.addWidget(self.local_udp, 0, Qt.AlignmentFlag.AlignLeft)
        self.remote_tcp = RemoteTcpPanel()
        lay.addWidget(self.remote_tcp, 0, Qt.AlignmentFlag.AlignLeft)
        self.port_bind_guide = PortBindGuidePanel()
        self.port_exclusion = PortExclusionMembership()
        self.port_bind_guide.body.addWidget(self.port_exclusion)
        lay.addWidget(self.port_bind_guide, 0, Qt.AlignmentFlag.AlignLeft)
        self._fit_bounded_panels()

        discovery = Panel()
        self.discovery_services_hint = QLabel("")
        self.discovery_services_hint.setWordWrap(True)
        self.discovery_services_hint.setTextFormat(Qt.TextFormat.PlainText)
        discovery.body.addWidget(self.discovery_services_hint)
        self.btn_discovery_services = QPushButton("")
        self.btn_discovery_stop = QPushButton("")
        self.btn_discovery_details = QPushButton("")
        self.btn_discovery_clear = QPushButton("")
        for button in (self.btn_discovery_services, self.btn_discovery_stop, self.btn_discovery_details, self.btn_discovery_clear):
            button.setObjectName("Ghost")
            button.setAutoDefault(False)
            discovery.body.addWidget(button)
        self.btn_discovery_services.clicked.connect(self.discovery_services_requested.emit)
        self.btn_discovery_stop.clicked.connect(self.discovery_services_stop_requested.emit)
        self.btn_discovery_details.clicked.connect(self._view_discovery_services)
        self.btn_discovery_clear.clicked.connect(self.clear_discovery_services)
        self.discovery_services_status = QLabel("")
        self.discovery_services_status.setWordWrap(True)
        self.discovery_services_status.setTextFormat(Qt.TextFormat.PlainText)
        discovery.body.addWidget(self.discovery_services_status)
        self._discovery_panel = discovery
        lay.addWidget(discovery, 0, Qt.AlignmentFlag.AlignLeft)
        self._fit_bounded_panels()

        # 完整体检单独一条，视觉上区分
        full = get_scenario("full")
        full_card = ScenarioCard(full)
        full_card.chosen.connect(self.scenario_chosen)
        self._cards.append(full_card)
        lay.addWidget(full_card)

        # 高级入口：直接看全部检测项
        adv = Panel()
        row = QHBoxLayout()
        row.setSpacing(10)
        self.adv_label = QLabel("")
        self.adv_label.setObjectName("Caption")
        self.adv_label.setWordWrap(True)
        row.addWidget(self.adv_label, 1)
        self.btn_diagnostics = QPushButton("")
        self.btn_diagnostics.setObjectName("Ghost")
        self.btn_diagnostics.clicked.connect(self.diagnostics_requested.emit)
        row.addWidget(self.btn_diagnostics)
        adv.body.addLayout(row)
        lay.addWidget(adv)
        lay.addStretch(1)

        self.retranslate()

    def begin_dhcp_history(self) -> None:
        self._dhcp_history = None
        self._dhcp_history_loading = True
        self._render_dhcp_history()

    def finish_dhcp_history(self, result: DhcpHistory | None) -> None:
        self._dhcp_history = (None if result is None else result
                              if valid_dhcp_history(result) else DhcpHistory())
        self._dhcp_history_loading = False
        self._render_dhcp_history()

    def _render_dhcp_history(self) -> None:
        self.btn_dhcp_history.setEnabled(not self._dhcp_history_loading)
        if self._dhcp_history_loading:
            text = t("dhcp_history.reading")
        elif self._dhcp_history is not None:
            text = "\n".join(dhcp_history_lines(self._dhcp_history))
        else:
            text = ""
        self.dhcp_history_result.setText(text)
        self.dhcp_history_result.setVisible(bool(text))

    def begin_wlan_history(self) -> None:
        self._wlan_history = None
        self._wlan_history_loading = True
        self.btn_wlan_history.setEnabled(False)
        self._render_wlan_history()

    def finish_wlan_history(self, result) -> None:
        self._wlan_history = validate_result(result) if result is not None else None
        self._wlan_history_loading = False
        self.btn_wlan_history.setEnabled(True)
        self._render_wlan_history()

    def _render_wlan_history(self) -> None:
        if self._wlan_history_loading:
            text = t("wlan_history.reading")
        elif self._wlan_history is None:
            text = ""
        else:
            text = "\n".join(display_lines(self._wlan_history))
        self.wlan_history_result.setText(text)
        self.wlan_history_result.setVisible(bool(text))

    def _diagnostic_index_targets(self) -> dict[str, tuple[QWidget, QWidget]]:
        """Closed existing navigation targets; never a command or read dispatch."""
        return {
            "ncsi": (self.ncsi_probe.hint, self.ncsi_probe.btn_read),
            "connection_cost": (self.connection_cost_hint, self.btn_connection_cost),
            "profiles": (self.network_profiles_hint, self.btn_network_profiles),
            "wifi_guide": (self.wifi_manual_guide, self.wifi_manual_guide),
            "wifi_saved": (self.wifi_saved_networks, self.wifi_saved_networks),
            "wlan_history": (self.wlan_history_hint, self.btn_wlan_history),
            "wlan_radio": (self.wlan_radio.hint, self.wlan_radio.entry_input),
            "wlan_phy": (self.wlan_phy.hint, self.wlan_phy.entry_input),
            "wlan_autoconfig": (self.wlan_autoconfig.hint, self.wlan_autoconfig.entry_input),
            "counters": (self.adapter_counter_hint, self.btn_adapter_counter),
            "resume": (self.resume_hint, self.btn_resume_baseline),
            "proxy_env": (self.proxy_env_hint, self.btn_proxy_env),
            "wpad": (self.wpad_config_hint, self.btn_wpad_config),
            "dns_suffix": (self.dns_suffix_hint, self.btn_dns_suffix),
            "dns_policy": (self.dns_policy_hint, self.btn_dns_policy),
            "dns_cache": (self.dns_cache.hint, self.dns_cache.entry_input),
            "doh_correlation": (self.doh_correlation_hint, self.btn_doh_correlation),
            "lan_route": (self.lan_route_hint, self.lan_route_input),
            "neighbor": (self.ipv4_neighbor.hint, self.ipv4_neighbor.entry_input),
            "local_tcp": (self.local_listener.hint, self.local_listener.port_input),
            "local_udp": (self.local_udp.hint, self.local_udp.port_input),
            "remote_tcp": (self.remote_tcp.hint, self.remote_tcp.entry_input),
            "bind_guide": (self.port_bind_guide.hint, self.port_bind_guide.btn_guide),
            "mtu": (self.mtu_store_hint, self.btn_mtu_store),
            "wired": (self.wired_rates_hint, self.btn_wired_rates),
            "rsc": (self.rsc_status.hint, self.rsc_status.btn_read),
            "dhcp_history": (self.dhcp_history_hint, self.btn_dhcp_history),
        }

    def _invalidate_diagnostic_index(self) -> None:
        if not hasattr(self, "_diagnostic_index_epoch"):
            return
        self._diagnostic_index_epoch += 1
        dialog = self._diagnostic_index_dialog
        if dialog is not None and _valid_layout_item(dialog):
            # Keep ownership until exec() actually returns. Rejected slots
            # cannot open a competing index or navigate from an old choice.
            dialog.reject()

    def _open_diagnostic_index(self) -> None:
        if (self._diagnostic_index_opening or self._diagnostic_index_dialog is not None
                or not self.isVisible() or QApplication.activeModalWidget() is not None):
            return
        self._diagnostic_index_epoch += 1
        epoch = self._diagnostic_index_epoch
        self._diagnostic_index_opening = True
        dialog = None
        chosen = None
        try:
            entries = index_entries()
            targets = self._diagnostic_index_targets()
            if tuple(targets) != INDEX_IDS or tuple(entry.item_id for entry in entries) != INDEX_IDS:
                return
            try:
                dialog = DiagnosticIndexDialog(entries, self)
                self._diagnostic_index_dialog = dialog
                if (_valid_layout_item(self) and _valid_layout_item(dialog)
                        and self._diagnostic_index_epoch == epoch and self.isVisible()
                        and dialog.exec() == QDialog.DialogCode.Accepted):
                    chosen = dialog.chosen_id
            finally:
                if _valid_layout_item(self) and self._diagnostic_index_dialog is dialog:
                    self._diagnostic_index_dialog = None
                if dialog is not None and _valid_layout_item(dialog):
                    dialog.deleteLater()
            if (not _valid_layout_item(self) or self._diagnostic_index_epoch != epoch
                    or self._diagnostic_index_dialog is not None or not self.isVisible()
                    or QApplication.activeModalWidget() is not None
                    or type(chosen) is not str or chosen not in targets):
                return
            current = self._diagnostic_index_targets().get(chosen)
            hint, target = targets[chosen]
            if (current is None or current[0] is not hint or current[1] is not target
                    or not _valid_layout_item(hint) or not _valid_layout_item(target)
                    or not _valid_layout_item(self.btn_jump_index) or not hint.isVisible()
                    or not target.isVisible() or not self.btn_jump_index.isVisible()):
                return
            # Navigation only. Retain ownership through synchronous Qt
            # callbacks; unlike the legacy shortcuts, revalidate each stage.
            self._jump_index_to(epoch, chosen, self.btn_jump_index, hint, target)
        finally:
            if _valid_layout_item(self):
                self._diagnostic_index_opening = False

    def _jump_index_to(self, epoch: int, chosen: str, source: QPushButton,
                       hint: QWidget, target: QWidget) -> None:
        """Stop stale index navigation between synchronous Qt operations."""
        scroll = self._scenario_scroll
        if not _valid_layout_item(scroll):
            return
        anchor = scroll.widget()
        if anchor is None or not _valid_layout_item(anchor):
            return

        def current() -> bool:
            if (not _valid_layout_item(self) or not self._diagnostic_index_opening
                    or self._diagnostic_index_epoch != epoch
                    or self._diagnostic_index_dialog is not None or not self.isVisible()
                    or QApplication.activeModalWidget() is not None
                    or self.btn_jump_index is not source or self._scenario_scroll is not scroll
                    or any(not _valid_layout_item(w) for w in (scroll, anchor, source, hint, target))
                    or scroll.widget() is not anchor or not scroll.isVisible()
                    or not anchor.isVisible() or not source.isVisible()
                    or not hint.isVisible() or not target.isVisible()
                    or not anchor.isAncestorOf(hint) or not anchor.isAncestorOf(target)
                    or not self.isAncestorOf(scroll) or not self.isAncestorOf(source)):
                return False
            pair = self._diagnostic_index_targets().get(chosen)
            return pair is not None and pair[0] is hint and pair[1] is target

        if not current():
            return
        focus = target if target.isEnabled() else source
        focus.setFocus(Qt.FocusReason.OtherFocusReason)
        if not current():
            return
        bar = scroll.verticalScrollBar()
        if not _valid_layout_item(bar):
            return
        bar.setValue(max(0, hint.mapTo(anchor, hint.rect().topLeft()).y() - 12))
        if not current():
            return
        scroll.ensureWidgetVisible(target, 12, 80)

    def _jump_to(self, source: QPushButton, hint: QWidget, target: QWidget) -> None:
        """Navigate to an existing control without invoking its action."""
        scroll = self._scenario_scroll
        focus = target if target.isEnabled() and target.isVisible() else source
        focus.setFocus(Qt.FocusReason.OtherFocusReason)
        scroll.verticalScrollBar().setValue(max(0, hint.mapTo(scroll.widget(), hint.rect().topLeft()).y() - 12))
        scroll.ensureWidgetVisible(target, 12, 80)

    def begin_dns_suffix(self) -> None:
        self._dns_suffix = None
        self._dns_suffix_loading = True
        self._render_dns_suffix()

    def finish_dns_suffix(self, result: DnsSuffixHint | None) -> None:
        self._dns_suffix = (None if result is None else result if valid_dns_suffix(result) else DnsSuffixHint())
        self._dns_suffix_loading = False
        self._render_dns_suffix()

    def _render_dns_suffix(self) -> None:
        self.btn_dns_suffix.setEnabled(not self._dns_suffix_loading)
        if self._dns_suffix_loading:
            text = t("dns_suffix.reading")
        elif self._dns_suffix is not None:
            text = "\n".join(dns_suffix_lines(self._dns_suffix))
        else:
            text = ""
        self.dns_suffix_result.setText(text)
        self.dns_suffix_result.setVisible(bool(text))

    def begin_dns_policy(self) -> None:
        self._dns_policy = None
        self._dns_policy_loading = True
        self._render_dns_policy()

    def finish_dns_policy(self, result: DnsPolicyHint | None) -> None:
        self._dns_policy = (None if result is None else result if valid_dns_policy(result) else DnsPolicyHint())
        self._dns_policy_loading = False
        self._render_dns_policy()

    def _render_dns_policy(self) -> None:
        self.btn_dns_policy.setEnabled(not self._dns_policy_loading)
        if self._dns_policy_loading:
            text = t("dns_policy.reading")
        elif self._dns_policy is not None:
            text = "\n".join(dns_policy_lines(self._dns_policy))
        else:
            text = ""
        self.dns_policy_result.setText(text)
        self.dns_policy_result.setVisible(bool(text))

    def begin_ip_states(self) -> None:
        self._ip_states = None
        self._ip_states_loading = True
        self._render_ip_states()

    def finish_ip_states(self, result: AddressStates | None) -> None:
        self._ip_states = (None if result is None else result if valid_ip_states(result) else AddressStates())
        self._ip_states_loading = False
        self._render_ip_states()

    def _render_ip_states(self) -> None:
        self.btn_ip_states.setEnabled(not self._ip_states_loading)
        if self._ip_states_loading:
            text=t("ip_states.reading")
        elif self._ip_states is not None:
            text="\n".join(ip_states_lines(self._ip_states))
        else:
            text=""
        self.ip_states_result.setText(text)
        self.ip_states_result.setVisible(bool(text))

    def begin_proxy_env(self) -> None:
        self._proxy_env = None
        self._proxy_env_loading = True
        self._render_proxy_env()

    def finish_proxy_env(self, result: ProxyEnvironment | None) -> None:
        self._proxy_env = (None if result is None else result if valid_proxy_env(result) else ProxyEnvironment())
        self._proxy_env_loading = False
        self._render_proxy_env()

    def _render_proxy_env(self) -> None:
        self.btn_proxy_env.setEnabled(not self._proxy_env_loading)
        if self._proxy_env_loading:
            text=t("proxy_env.reading")
        elif self._proxy_env is not None:
            text="\n".join(proxy_env_lines(self._proxy_env))
        else:
            text=""
        self.proxy_env_result.setText(text)
        self.proxy_env_result.setVisible(bool(text))

    def begin_net_device_codes(self) -> None:
        self._net_device_codes = None
        self._net_device_codes_loading = True
        self._render_net_device_codes()

    def finish_net_device_codes(self, result: NetDeviceCodes | None) -> None:
        self._net_device_codes = (None if result is None else
                                  result if valid_net_device_codes(result) else NetDeviceCodes())
        self._net_device_codes_loading = False
        self._render_net_device_codes()

    def _render_net_device_codes(self) -> None:
        self.btn_net_device_codes.setEnabled(not self._net_device_codes_loading)
        if self._net_device_codes_loading:
            text = t("net_device_codes.reading")
        elif self._net_device_codes is not None:
            text = "\n".join(net_device_code_lines(self._net_device_codes))
        else:
            text = ""
        self.net_device_codes_result.setText(text)
        self.net_device_codes_result.setVisible(bool(text))

    def begin_wifi_availability(self) -> None:
        self._wifi_availability = None
        self._wifi_availability_loading = True
        self._render_wifi_availability()

    def finish_wifi_availability(self, result: WifiAvailability | None) -> None:
        self._wifi_availability = (None if result is None else
                                   result if valid_wifi_availability(result) else WifiAvailability())
        self._wifi_availability_loading = False
        self._render_wifi_availability()

    def _render_wifi_availability(self) -> None:
        self.btn_wifi_availability.setEnabled(not self._wifi_availability_loading)
        if self._wifi_availability_loading:
            text = t("wifi_availability.reading")
        elif self._wifi_availability is not None:
            text = "\n".join(wifi_availability_lines(self._wifi_availability))
        else:
            text = ""
        self.wifi_availability_result.setText(text)
        self.wifi_availability_result.setVisible(bool(text))

    def begin_adapter_counter(self) -> None:
        self._adapter_counter = None
        self._adapter_counter_state = "running"
        self._render_adapter_counter()

    def stop_adapter_counter(self) -> None:
        self._adapter_counter_state = "stopping"
        self._render_adapter_counter()

    def finish_adapter_counter(self, result: AdapterCounterHint | None) -> None:
        self._adapter_counter = (None if result is None else result
                                 if valid_adapter_counter(result) else AdapterCounterHint())
        self._adapter_counter_state = "idle"
        self._render_adapter_counter()

    def _render_adapter_counter(self) -> None:
        state = self._adapter_counter_state
        self.btn_adapter_counter.setEnabled(state == "idle")
        self.btn_adapter_counter_stop.setEnabled(state == "running")
        if state != "idle":
            text = t("adapter_counter." + state)
        elif self._adapter_counter is not None:
            text = "\n".join(adapter_counter_lines(self._adapter_counter))
        else:
            text = ""
        self.adapter_counter_result.setText(text)
        self.adapter_counter_result.setVisible(bool(text))

    def begin_observation(self) -> None:
        self._observation_result = None
        self._observation_state = "running"
        self._render_observation()

    def stop_observation(self) -> None:
        self._observation_state = "stopping"
        self._render_observation()

    def finish_observation(self, result: Observation | None, *, failed: bool = False) -> None:
        valid = valid_observation(result)
        self._observation_result = result if valid else None
        self._observation_state = "failed" if failed or (result is not None and not valid) else "idle"
        self._render_observation()

    def _render_observation(self) -> None:
        state = self._observation_state
        self.btn_observation.setEnabled(state not in ("running", "stopping"))
        self.btn_observation_stop.setEnabled(state == "running")
        if state != "idle":
            text = t("observation." + state)
        elif self._observation_result is not None:
            text = "\n".join(observation_lines(self._observation_result))
        else:
            text = ""
        self.observation_result.setText(text)
        self.observation_result.setVisible(bool(text))

    def begin_resume(self, kind: str, owner: object) -> bool:
        if (self._resume_owner is not None or owner is None or kind not in ("baseline", "after")
                or (kind == "after" and not resume_has_evidence(self._resume_before))):
            return False
        if kind == "baseline":
            self._resume_before = None
        self._resume_after = None
        self._resume_owner = owner
        self._resume_kind = kind
        self._resume_state = "reading"
        self._render_resume()
        return True

    def stop_resume(self, owner: object) -> None:
        if owner is self._resume_owner and owner is not None:
            self._resume_state = "stopping"
            self._render_resume()

    def finish_resume(self, owner: object, value: ResumeSnapshot | None, *,
                      failed: bool = False, closing: bool = False) -> None:
        if owner is not self._resume_owner or owner is None:
            return
        kind = self._resume_kind
        cancelled = self._resume_state == "stopping" or (value is None and not failed)
        self._resume_owner = self._resume_kind = None
        self._resume_state = "idle"
        if closing:
            self._resume_before = self._resume_after = None
        elif cancelled:
            self._resume_state = "cancelled"
        elif kind == "baseline":
            if resume_has_evidence(value):
                self._resume_before = value
            else:
                self._resume_state = "failed"
        elif kind == "after":
            self._resume_after = value if valid_resume_snapshot(value) else ResumeSnapshot()
            if not resume_has_evidence(value):
                self._resume_state = "after_unavailable"
        self._render_resume()

    def clear_resume(self) -> None:
        if self._resume_owner is not None:
            return
        self._resume_before = self._resume_after = None
        self._resume_state = "idle"
        self._render_resume()

    def _fit_scenario_grid(self) -> None:
        # Measure the two-column requirement independent of the current
        # arrangement. A one-column layout must not make itself look like
        # two columns fit on the next layout pass.
        if self._scenario_grid_reflowing:
            return
        grid = self._scenario_grid
        cards = self._scenario_grid_cards
        inner = self._scenario_scroll.widget().layout()
        outer = inner.contentsMargins()
        margins = grid.contentsMargins()
        available = max(0, self._scenario_scroll.viewport().width() - outer.left() - outer.right())
        minima = [0, 0]
        for index, card in enumerate(cards):
            minimum = card.minimumSize().expandedTo(card.minimumSizeHint()).width()
            minima[index % 2] = max(minima[index % 2], minimum)
        two_columns = sum(minima) + grid.horizontalSpacing() + margins.left() + margins.right()
        columns = 2 if available >= two_columns else 1
        if columns == self._scenario_grid_columns:
            return
        # Reuse the same live card widgets; never reconstruct, hide, change
        # focus ownership or connect another chosen signal.
        self._scenario_grid_reflowing = True
        try:
            for card in cards:
                grid.removeWidget(card)
            for index, card in enumerate(cards):
                grid.addWidget(card, index // columns, index % columns)
            self._scenario_grid_columns = columns
            grid.invalidate()
        finally:
            self._scenario_grid_reflowing = False

    def _fit_bounded_panels(self) -> None:
        # Inner scenario layout's horizontal margins are 2+10.
        width = max(160, self._scenario_scroll.viewport().width() - 12)
        self._resume_panel.setMaximumWidth(width)
        if hasattr(self, "_smb_panel"):
            self._smb_panel.setMaximumWidth(width)
        if hasattr(self, "local_listener"):
            self.local_listener.setMaximumWidth(width)
        if hasattr(self, "local_udp"):
            self.local_udp.setMaximumWidth(width)
        if hasattr(self, "remote_tcp"):
            self.remote_tcp.setMaximumWidth(width)
        if hasattr(self, "route_preferences"):
            self.route_preferences.setMaximumWidth(width)
        if hasattr(self, "dns_registration"):
            self.dns_registration.setMaximumWidth(width)
        if hasattr(self, "dns_cache"):
            self.dns_cache.setMaximumWidth(width)
        if hasattr(self, "dhcp_client_service"):
            self.dhcp_client_service.setMaximumWidth(width)
        if hasattr(self, "ipv4_neighbor"):
            self.ipv4_neighbor.setMaximumWidth(width)
        if hasattr(self, "_ip_states_panel"):
            self._ip_states_panel.setMaximumWidth(width)
        if hasattr(self, "port_bind_guide"):
            self.port_bind_guide.setMaximumWidth(width)
        if hasattr(self, "_discovery_panel"):
            self._discovery_panel.setMaximumWidth(width)
        if hasattr(self, "_binding_panel"):
            self._binding_panel.setMaximumWidth(width)
        if hasattr(self, "_ipv6_policy_panel"):
            self._ipv6_policy_panel.setMaximumWidth(width)
        if hasattr(self, "prefix_precedence"):
            self.prefix_precedence.setMaximumWidth(width)
        if hasattr(self, "ncsi_probe"):
            self.ncsi_probe.setMaximumWidth(width)
        if hasattr(self, "_firewall_panel"):
            self._firewall_panel.setMaximumWidth(width)
        if hasattr(self, "_wired_panel"):
            self._wired_panel.setMaximumWidth(width)
        if hasattr(self, "_power_panel"):
            self._power_panel.setMaximumWidth(width)
        if hasattr(self, "rsc_status"):
            self.rsc_status.setMaximumWidth(width)
        if hasattr(self, "wlan_radio"):
            self.wlan_radio.setMaximumWidth(width)
        if hasattr(self, "wlan_phy"):
            self.wlan_phy.setMaximumWidth(width)
        if hasattr(self, "wlan_autoconfig"):
            self.wlan_autoconfig.setMaximumWidth(width)
        if hasattr(self, "_neighbor_panel"):
            self._neighbor_panel.setMaximumWidth(width)
        if hasattr(self, "_dns_client_panel"):
            self._dns_client_panel.setMaximumWidth(width)
        if hasattr(self, "_mtu_store_panel"):
            self._mtu_store_panel.setMaximumWidth(width)
        if hasattr(self, "_conflict_panel"):
            self._conflict_panel.setMaximumWidth(width)
        if hasattr(self, "_wpad_panel"):
            self._wpad_panel.setMaximumWidth(width)
        if hasattr(self, "_cost_panel"):
            self._cost_panel.setMaximumWidth(width)
        if hasattr(self, "_doh_panel"):
            self._doh_panel.setMaximumWidth(width)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if (hasattr(self, "_resume_panel") and watched is self._scenario_scroll.viewport()
                and event.type() == QEvent.Type.Resize):
            self._fit_bounded_panels()
            if hasattr(self, "btn_adapter_counter"):
                self.btn_adapter_counter.refresh_viewport()
            if hasattr(self, "wifi_manual_guide"):
                self.wifi_manual_guide.refresh_viewport()
            for button in getattr(self, "_wrapped_read_buttons", ()):
                button.refresh_viewport()
            self._fit_scenario_grid()
        # Font/style/translated-label changes can invalidate the grid even
        # when viewport width is unchanged. Coalesce outside layout events.
        if (hasattr(self, "_scenario_grid_timer") and watched is self._scenario_scroll.widget()
                and event.type() == QEvent.Type.LayoutRequest):
            self._scenario_grid_timer.start(0)
        return super().eventFilter(watched, event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._invalidate_diagnostic_index()
        if hasattr(self, "port_exclusion"):
            self.port_exclusion.drop()
        if hasattr(self, "lan_route_comparison_labels"):
            self._clear_lan_route_baseline()
        super().hideEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if hasattr(self, "port_exclusion"):
            self.port_exclusion._render()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._invalidate_diagnostic_index()
        if hasattr(self, "port_exclusion"):
            self.port_exclusion.drop()
        if hasattr(self, "lan_route_comparison_labels"):
            self._clear_lan_route_baseline()
        super().closeEvent(event)

    def _close_resume_dialog(self) -> None:
        if self._resume_dialog is not None:
            self._resume_dialog.reject()

    def _view_resume(self) -> None:
        if (self._resume_dialog is not None or self._resume_owner is not None
                or not resume_has_evidence(self._resume_before)):
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t("resume.result_name"))
        layout = QVBoxLayout(dialog)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        details.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        details.setAccessibleName(t("resume.result_name"))
        details.setPlainText("\n".join(resume_lines(self._resume_before, self._resume_after)))
        layout.addWidget(details, 1)
        close = QPushButton(t("btn.close"))
        close.setAutoDefault(False)
        close.clicked.connect(dialog.reject)
        layout.addWidget(close)
        dialog.resize(570, 400)
        self._resume_dialog = dialog
        try:
            dialog.exec()
        finally:
            if self._resume_dialog is dialog:
                self._resume_dialog = None
            dialog.deleteLater()

    def _render_resume(self) -> None:
        self._close_resume_dialog()
        self._fit_bounded_panels()
        busy = self._resume_owner is not None
        baseline = resume_has_evidence(self._resume_before)
        self.btn_resume_baseline.setEnabled(not busy)
        self.btn_resume_after.setEnabled(not busy and baseline)
        self.btn_resume_stop.setEnabled(self._resume_state == "reading")
        self.btn_resume_clear.setEnabled(not busy and (baseline or self._resume_state != "idle"))
        self.btn_resume_details.setEnabled(not busy and baseline)
        status = (t("resume.compared") if self._resume_after is not None else t("resume.baseline_ready")
                  ) if self._resume_state == "idle" and baseline else (
                      "" if self._resume_state == "idle" else t("resume." + self._resume_state))
        self.resume_status.setText(status)
        self.resume_status.setVisible(bool(status))

    def _clear_lan_route(self) -> None:
        self._lan_route_owner = None
        self._lan_route_result = None
        self._clear_lan_route_baseline()

    def _clear_lan_route_baseline(self) -> None:
        self._lan_route_baseline = None
        self._lan_route_has_after = False
        self._render_lan_route()

    def _pin_lan_route(self) -> None:
        if (self._lan_route_state != "idle" or self._lan_route_baseline is not None
                or normalize_private_ipv4(self.lan_route_input.text()) is None
                or not comparable_lan_route(self._lan_route_result)):
            return
        self._lan_route_baseline = self._lan_route_result
        self._lan_route_has_after = False
        self._render_lan_route()

    def begin_lan_route(self, target: str) -> None:
        if target != self.lan_route_input.text() or normalize_private_ipv4(target) is None:
            self._lan_route_baseline = None
        self._lan_route_has_after = False
        self._lan_route_owner = target
        self._lan_route_result = None
        self._lan_route_state = "running"
        self._render_lan_route()

    def stop_lan_route(self) -> None:
        self._lan_route_owner = None
        self._lan_route_has_after = False
        self._lan_route_state = "stopping"
        self._render_lan_route()

    def finish_lan_route(self, result: RouteHint | None) -> None:
        owned = (self._lan_route_owner is not None and self._lan_route_owner == self.lan_route_input.text())
        self._lan_route_result = ((result if valid_lan_route(result) else RouteHint())
                                  if owned and result is not None else None)
        self._lan_route_has_after = (self._lan_route_baseline is not None
                                     and owned and comparable_lan_route(self._lan_route_result))
        self._lan_route_owner = None
        self._lan_route_state = "idle"
        self._render_lan_route()

    def _render_lan_route(self) -> None:
        state = self._lan_route_state
        self.lan_route_input.setEnabled(state == "idle")
        self.btn_lan_route.setEnabled(state == "idle")
        self.btn_lan_route_cancel.setEnabled(state == "running")
        if state != "idle":
            text = t("lan_route." + state)
        elif self._lan_route_result is not None:
            text = "\n".join(lan_route_lines(self._lan_route_result))
        else:
            text = ""
        self.lan_route_result.setText(text)
        self.lan_route_result.setVisible(bool(text))
        baseline = self._lan_route_baseline
        self.btn_lan_route_pin.setEnabled(state == "idle" and baseline is None
                                         and normalize_private_ipv4(self.lan_route_input.text()) is not None
                                         and comparable_lan_route(self._lan_route_result))
        self.btn_lan_route_clear_baseline.setEnabled(baseline is not None)
        lines = ()
        if state == "idle" and baseline is not None:
            if self._lan_route_has_after:
                lines = lan_route_comparison_lines(baseline, self._lan_route_result)
            else:
                lines = (t("lan_route.compare.waiting"),)
        for index, label in enumerate(self.lan_route_comparison_labels):
            value = lines[index] if index < len(lines) else ""
            label.setText(value)
            label.setVisible(bool(value))

    def _clear_destination(self) -> None:
        self._destination_owner = None
        self._destination_result = None
        self._render_destination()

    def set_destination_allowed(self, allowed: bool) -> None:
        self._destination_allowed = allowed
        if not allowed:
            self._destination_owner = None
            self._destination_result = None
        self.btn_destination.setEnabled(allowed and not self._destination_loading)
        self._render_destination()

    def begin_portal_hint(self) -> None:
        self._portal_hint_result = None
        self._portal_hint_state = "running"
        self._render_portal_hint()

    def stop_portal_hint(self) -> None:
        self._portal_hint_state = "stopping"
        self._render_portal_hint()

    def finish_portal_hint(self, result: PortalHint | None) -> None:
        self._portal_hint_result = result if isinstance(result, PortalHint) else None
        self._portal_hint_state = "idle"
        self._render_portal_hint()

    def _render_portal_hint(self) -> None:
        state = self._portal_hint_state
        self.btn_portal_hint.setEnabled(state == "idle")
        self.btn_portal_hint_stop.setEnabled(state == "running")
        if state != "idle":
            text = t("portal_hint." + state)
        elif self._portal_hint_result is not None:
            text = t("portal_hint." + self._portal_hint_result.value)
        else:
            text = ""
        self.portal_hint_result.setText(text)
        self.portal_hint_result.setVisible(bool(text))

    def begin_destination(self) -> None:
        self._destination_owner = self.destination_input.text()
        self._destination_loading = True
        self._destination_result = None
        self.destination_input.setEnabled(False)
        self.btn_destination.setEnabled(False)
        self._render_destination()

    def finish_destination(self, result: LookupResult | None) -> None:
        self._destination_loading = False
        self._destination_result = (result if self._destination_owner == self.destination_input.text()
                                    and isinstance(result, LookupResult) else None)
        self._destination_owner = None
        self.destination_input.setEnabled(True)
        self.btn_destination.setEnabled(self._destination_allowed)
        self._render_destination()

    def _render_destination(self) -> None:
        if not self._destination_allowed:
            text = t("destination.disabled")
        elif self._destination_loading:
            text = t("destination.reading")
        elif self._destination_result is not None:
            text = t("destination." + self._destination_result.value)
        else:
            text = ""
        self.destination_result.setText(text)
        self.destination_result.setVisible(bool(text))

    def begin_smb_policy(self, owner: object) -> bool:
        if owner is None or self._smb_owner is not None:
            return False
        self._smb_owner = owner
        self._smb_policy = None
        self._smb_state = "reading"
        self._render_smb_policy()
        return True

    def stop_smb_policy(self, owner: object) -> None:
        if owner is self._smb_owner and owner is not None:
            self._smb_state = "stopping"
            self._render_smb_policy()

    def finish_smb_policy(self, owner: object, result: SmbClientPolicy | None) -> None:
        if owner is not self._smb_owner or owner is None:
            return
        self._smb_owner = None
        if self._smb_state == "stopping" or result is None:
            self._smb_policy = None
            self._smb_state = "cancelled"
        else:
            self._smb_policy = result if valid_smb_policy(result) else SmbClientPolicy()
            self._smb_state = "result"
        self._render_smb_policy()

    def clear_smb_policy(self) -> None:
        if self._smb_owner is not None:
            return
        self._smb_policy = None
        self._smb_state = "idle"
        self._render_smb_policy()

    def _view_smb_policy(self) -> None:
        if self._smb_dialog is not None or self._smb_owner is not None or self._smb_policy is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t("smb_policy.details"))
        layout = QVBoxLayout(dialog)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        details.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        details.setAccessibleName(t("smb_policy.details"))
        details.setPlainText("\n".join(smb_policy_lines(self._smb_policy)))
        layout.addWidget(details, 1)
        close = QPushButton(t("btn.close"))
        close.setAutoDefault(False)
        close.clicked.connect(dialog.reject)
        layout.addWidget(close)
        dialog.resize(570, 400)
        self._smb_dialog = dialog
        try:
            dialog.exec()
        finally:
            if self._smb_dialog is dialog:
                self._smb_dialog = None
            dialog.deleteLater()

    def _render_smb_policy(self) -> None:
        if self._smb_dialog is not None:
            self._smb_dialog.reject()
        self._fit_bounded_panels()
        busy = self._smb_owner is not None
        self.btn_smb_policy.setEnabled(not busy)
        self.btn_smb_stop.setEnabled(self._smb_state == "reading")
        self.btn_smb_details.setEnabled(not busy and self._smb_policy is not None)
        self.btn_smb_clear.setEnabled(not busy and self._smb_state != "idle")
        key = self._smb_state
        if key == "result":
            key = ("unavailable" if self._smb_policy.signing is None and self._smb_policy.guest is None
                   else "partial" if self._smb_policy.signing is None or self._smb_policy.guest is None
                   else "result")
        text = "" if key == "idle" else t("smb_policy." + key)
        self.smb_policy_status.setText(text)
        self.smb_policy_status.setVisible(bool(text))

    def begin_discovery_services(self, owner: object) -> bool:
        if owner is None or self._discovery_owner is not None:
            return False
        self._discovery_owner = owner
        self._discovery_services = None
        self._discovery_state = "reading"
        self._render_discovery_services()
        return True

    def stop_discovery_services(self, owner: object) -> None:
        if owner is self._discovery_owner and owner is not None:
            self._discovery_state = "stopping"
            self._render_discovery_services()

    def finish_discovery_services(self, owner: object, result: DiscoveryServiceSnapshot | None) -> None:
        if owner is not self._discovery_owner or owner is None:
            return
        self._discovery_owner = None
        if self._discovery_state == "stopping" or result is None:
            self._discovery_services = None
            self._discovery_state = "cancelled"
        else:
            self._discovery_services = result if valid_discovery_services(result) else DiscoveryServiceSnapshot()
            self._discovery_state = "result"
        self._render_discovery_services()

    def clear_discovery_services(self) -> None:
        if self._discovery_owner is not None:
            return
        self._discovery_services = None
        self._discovery_state = "idle"
        self._render_discovery_services()

    def _view_discovery_services(self) -> None:
        if self._discovery_dialog is not None or self._discovery_owner is not None or self._discovery_services is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t("discovery_services.details"))
        layout = QVBoxLayout(dialog)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        details.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        details.setAccessibleName(t("discovery_services.details"))
        details.setPlainText("\n".join(discovery_services_lines(self._discovery_services)))
        layout.addWidget(details, 1)
        close = QPushButton(t("btn.close"))
        close.setAutoDefault(False)
        close.clicked.connect(dialog.reject)
        layout.addWidget(close)
        dialog.resize(570, 400)
        self._discovery_dialog = dialog
        try:
            dialog.exec()
        finally:
            if self._discovery_dialog is dialog:
                self._discovery_dialog = None
            dialog.deleteLater()

    def _render_discovery_services(self) -> None:
        if self._discovery_dialog is not None:
            self._discovery_dialog.reject()
        self._fit_bounded_panels()
        busy = self._discovery_owner is not None
        self.btn_discovery_services.setEnabled(not busy)
        self.btn_discovery_stop.setEnabled(self._discovery_state == "reading")
        self.btn_discovery_details.setEnabled(not busy and self._discovery_services is not None)
        self.btn_discovery_clear.setEnabled(not busy and self._discovery_state != "idle")
        key = self._discovery_state
        if key == "result":
            key = ("unavailable" if self._discovery_services.host is None and self._discovery_services.publication is None
                   else "partial" if self._discovery_services.host is None or self._discovery_services.publication is None
                   else "result")
        text = "" if key == "idle" else t("discovery_services." + key)
        self.discovery_services_status.setText(text)
        self.discovery_services_status.setVisible(bool(text))

    def begin_protocol_bindings(self, owner: object) -> bool:
        if owner is None or self._binding_owner is not None:
            return False
        self._binding_owner = owner
        self._bindings = None
        self._binding_state = "reading"
        self._render_protocol_bindings()
        return True

    def stop_protocol_bindings(self, owner: object) -> None:
        if owner is self._binding_owner and owner is not None:
            self._binding_state = "stopping"
            self._render_protocol_bindings()

    def finish_protocol_bindings(self, owner: object, result: BindingSnapshot | None) -> None:
        if owner is not self._binding_owner or owner is None:
            return
        self._binding_owner = None
        if self._binding_state == "stopping" or result is None:
            self._bindings = None
            self._binding_state = "cancelled"
        else:
            self._bindings = result if valid_binding_snapshot(result) else BindingSnapshot("malformed")
            self._binding_state = "result"
        self._render_protocol_bindings()

    def clear_protocol_bindings(self) -> None:
        if self._binding_owner is not None:
            return
        self._bindings = None
        self._binding_state = "idle"
        self._render_protocol_bindings()

    def _view_protocol_bindings(self) -> None:
        if self._binding_dialog is not None or self._binding_owner is not None or self._bindings is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t("protocol_bindings.details"))
        layout = QVBoxLayout(dialog)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        details.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        details.setAccessibleName(t("protocol_bindings.details"))
        details.setPlainText("\n".join(binding_lines(self._bindings)))
        layout.addWidget(details, 1)
        close = QPushButton(t("btn.close"))
        close.setAutoDefault(False)
        close.clicked.connect(dialog.reject)
        layout.addWidget(close)
        dialog.resize(570, 400)
        self._binding_dialog = dialog
        try:
            dialog.exec()
        finally:
            if self._binding_dialog is dialog:
                self._binding_dialog = None
            dialog.deleteLater()

    def _render_protocol_bindings(self) -> None:
        if self._binding_dialog is not None:
            self._binding_dialog.reject()
        self._fit_bounded_panels()
        busy = self._binding_owner is not None
        self.btn_protocol_bindings.setEnabled(not busy)
        self.btn_binding_stop.setEnabled(self._binding_state == "reading")
        self.btn_binding_details.setEnabled(not busy and self._bindings is not None)
        self.btn_binding_clear.setEnabled(not busy and self._binding_state != "idle")
        key = self._binding_state
        if key == "result":
            key = binding_status_key(self._bindings)
        text = "" if key == "idle" else t("protocol_bindings." + key)
        self.protocol_bindings_status.setText(text)
        self.protocol_bindings_status.setVisible(bool(text))

    def begin_ipv6_global_policy(self, owner: object) -> bool:
        if owner is None or self._ipv6_policy_owner is not None:
            return False
        self._ipv6_policy_owner = owner
        self._ipv6_policy = None
        self._ipv6_policy_state = "reading"
        self._render_ipv6_global_policy()
        return True

    def stop_ipv6_global_policy(self, owner: object) -> None:
        if owner is self._ipv6_policy_owner and owner is not None:
            self._ipv6_policy_state = "stopping"
            self._render_ipv6_global_policy()

    def finish_ipv6_global_policy(self, owner: object, result: IPv6PolicySnapshot | None) -> None:
        if owner is not self._ipv6_policy_owner or owner is None:
            return
        self._ipv6_policy_owner = None
        if self._ipv6_policy_state == "stopping" or result is None:
            self._ipv6_policy = None
            self._ipv6_policy_state = "cancelled"
        else:
            self._ipv6_policy = result if valid_ipv6_policy(result) else IPv6PolicySnapshot("malformed")
            self._ipv6_policy_state = "result"
        self._render_ipv6_global_policy()

    def clear_ipv6_global_policy(self) -> None:
        if self._ipv6_policy_owner is not None:
            return
        self._ipv6_policy = None
        self._ipv6_policy_state = "idle"
        self._render_ipv6_global_policy()

    def _view_ipv6_global_policy(self) -> None:
        if self._ipv6_policy_dialog is not None or self._ipv6_policy_owner is not None or self._ipv6_policy is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t("ipv6_global_policy.details"))
        layout = QVBoxLayout(dialog)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        details.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        details.setAccessibleName(t("ipv6_global_policy.details"))
        details.setPlainText("\n".join(ipv6_policy_lines(self._ipv6_policy)))
        layout.addWidget(details, 1)
        close = QPushButton(t("btn.close"))
        close.setAutoDefault(False)
        close.clicked.connect(dialog.reject)
        layout.addWidget(close)
        dialog.resize(570, 400)
        self._ipv6_policy_dialog = dialog
        try:
            dialog.exec()
        finally:
            if self._ipv6_policy_dialog is dialog:
                self._ipv6_policy_dialog = None
            dialog.deleteLater()

    def _render_ipv6_global_policy(self) -> None:
        if self._ipv6_policy_dialog is not None:
            self._ipv6_policy_dialog.reject()
        self._fit_bounded_panels()
        busy = self._ipv6_policy_owner is not None
        self.btn_ipv6_global_policy.setEnabled(not busy)
        self.btn_ipv6_policy_stop.setEnabled(self._ipv6_policy_state == "reading")
        self.btn_ipv6_policy_details.setEnabled(not busy and self._ipv6_policy is not None)
        self.btn_ipv6_policy_clear.setEnabled(not busy and self._ipv6_policy_state != "idle")
        key = self._ipv6_policy_state
        if key == "result":
            key = ipv6_policy_status_key(self._ipv6_policy)
        text = "" if key == "idle" else t("ipv6_global_policy." + key)
        self.ipv6_global_policy_status.setText(text)
        self.ipv6_global_policy_status.setVisible(bool(text))

    def begin_firewall_policy(self, owner: object) -> bool:
        if owner is None or self._firewall_owner is not None:
            return False
        self._firewall_owner = owner
        self._firewall_policy = None
        self._firewall_state = "reading"
        self._render_firewall_policy()
        return True

    def stop_firewall_policy(self, owner: object) -> None:
        if owner is self._firewall_owner and owner is not None:
            self._firewall_state = "stopping"
            self._render_firewall_policy()

    def finish_firewall_policy(self, owner: object, result: FirewallPolicySnapshot | None) -> None:
        if owner is not self._firewall_owner or owner is None:
            return
        self._firewall_owner = None
        if self._firewall_state == "stopping" or result is None:
            self._firewall_policy = None
            self._firewall_state = "cancelled"
        else:
            self._firewall_policy = result if valid_firewall_snapshot(result) else FirewallPolicySnapshot("malformed")
            self._firewall_state = "result"
        self._render_firewall_policy()

    def clear_firewall_policy(self) -> None:
        if self._firewall_owner is not None:
            return
        self._firewall_policy = None
        self._firewall_state = "idle"
        self._render_firewall_policy()

    def _view_firewall_policy(self) -> None:
        if self._firewall_dialog is not None or self._firewall_owner is not None or self._firewall_policy is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t("firewall_profile.details"))
        layout = QVBoxLayout(dialog)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        details.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        details.setAccessibleName(t("firewall_profile.details"))
        details.setPlainText("\n".join(firewall_lines(self._firewall_policy)))
        layout.addWidget(details, 1)
        close = QPushButton(t("btn.close"))
        close.setAutoDefault(False)
        close.clicked.connect(dialog.reject)
        layout.addWidget(close)
        dialog.resize(570, 400)
        self._firewall_dialog = dialog
        try:
            dialog.exec()
        finally:
            if self._firewall_dialog is dialog:
                self._firewall_dialog = None
            dialog.deleteLater()

    def _render_firewall_policy(self) -> None:
        if self._firewall_dialog is not None:
            self._firewall_dialog.reject()
        self._fit_bounded_panels()
        busy = self._firewall_owner is not None
        self.btn_firewall_policy.setEnabled(not busy)
        self.btn_firewall_stop.setEnabled(self._firewall_state == "reading")
        self.btn_firewall_details.setEnabled(not busy and self._firewall_policy is not None)
        self.btn_firewall_clear.setEnabled(not busy and self._firewall_state != "idle")
        key = self._firewall_state
        if key == "result":
            key = firewall_status_key(self._firewall_policy)
        text = "" if key == "idle" else t("firewall_profile." + key)
        self.firewall_policy_status.setText(text)
        self.firewall_policy_status.setVisible(bool(text))

    def begin_wired_rates(self, owner: object) -> bool:
        if owner is None or self._wired_owner is not None:
            return False
        self._wired_owner = owner
        self._wired_rates = None
        self._wired_state = "reading"
        self._render_wired_rates()
        return True

    def stop_wired_rates(self, owner: object) -> None:
        if owner is self._wired_owner and owner is not None:
            self._wired_state = "stopping"
            self._render_wired_rates()

    def finish_wired_rates(self, owner: object, result: WiredSnapshot | None) -> None:
        if owner is not self._wired_owner or owner is None:
            return
        self._wired_owner = None
        if self._wired_state == "stopping" or result is None:
            self._wired_rates = None
            self._wired_state = "cancelled"
        else:
            self._wired_rates = result if valid_wired_snapshot(result) else WiredSnapshot("malformed")
            self._wired_state = "result"
        self._render_wired_rates()

    def clear_wired_rates(self) -> None:
        if self._wired_owner is not None:
            return
        self._wired_rates = None
        self._wired_state = "idle"
        self._render_wired_rates()

    def _view_wired_rates(self) -> None:
        if self._wired_dialog is not None or self._wired_owner is not None or self._wired_rates is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t("wired_rates.details"))
        layout = QVBoxLayout(dialog)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        details.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        details.setAccessibleName(t("wired_rates.details"))
        details.setPlainText("\n".join(wired_lines(self._wired_rates)))
        layout.addWidget(details, 1)
        close = QPushButton(t("btn.close"))
        close.setAutoDefault(False)
        close.clicked.connect(dialog.reject)
        layout.addWidget(close)
        dialog.resize(570, 400)
        self._wired_dialog = dialog
        try:
            dialog.exec()
        finally:
            if self._wired_dialog is dialog:
                self._wired_dialog = None
            dialog.deleteLater()

    def _render_wired_rates(self) -> None:
        if self._wired_dialog is not None:
            self._wired_dialog.reject()
        self._fit_bounded_panels()
        busy = self._wired_owner is not None
        self.btn_wired_rates.setEnabled(not busy)
        self.btn_wired_stop.setEnabled(self._wired_state == "reading")
        self.btn_wired_details.setEnabled(not busy and self._wired_rates is not None)
        self.btn_wired_clear.setEnabled(not busy and self._wired_state != "idle")
        key = self._wired_state
        if key == "result":
            key = wired_status_key(self._wired_rates)
        text = "" if key == "idle" else t("wired_rates." + key)
        self.wired_rates_status.setText(text)
        self.wired_rates_status.setVisible(bool(text))

    def begin_power_config(self, owner: object) -> bool:
        if owner is None or self._power_owner is not None:
            return False
        self._power_owner = owner
        self._power_config = None
        self._power_state = "reading"
        self._render_power_config()
        return True

    def stop_power_config(self, owner: object) -> None:
        if owner is self._power_owner and owner is not None:
            self._power_state = "stopping"
            self._render_power_config()

    def finish_power_config(self, owner: object, result: PowerSnapshot | None) -> None:
        if owner is not self._power_owner or owner is None:
            return
        self._power_owner = None
        if self._power_state == "stopping" or result is None:
            self._power_config = None
            self._power_state = "cancelled"
        else:
            self._power_config = result if valid_power_snapshot(result) else PowerSnapshot("malformed")
            self._power_state = "result"
        self._render_power_config()

    def clear_power_config(self) -> None:
        if self._power_owner is not None:
            return
        self._power_config = None
        self._power_state = "idle"
        self._render_power_config()

    def _view_power_config(self) -> None:
        if self._power_dialog is not None or self._power_owner is not None or self._power_config is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t("power_config.details"))
        layout = QVBoxLayout(dialog)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        details.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        details.setAccessibleName(t("power_config.details"))
        details.setPlainText("\n".join(power_lines(self._power_config)))
        layout.addWidget(details, 1)
        close = QPushButton(t("btn.close"))
        close.setAutoDefault(False)
        close.clicked.connect(dialog.reject)
        layout.addWidget(close)
        dialog.resize(570, 400)
        self._power_dialog = dialog
        try:
            dialog.exec()
        finally:
            if self._power_dialog is dialog:
                self._power_dialog = None
            dialog.deleteLater()

    def _render_power_config(self) -> None:
        if self._power_dialog is not None:
            self._power_dialog.reject()
        self._fit_bounded_panels()
        busy = self._power_owner is not None
        self.btn_power_config.setEnabled(not busy)
        self.btn_power_stop.setEnabled(self._power_state == "reading")
        self.btn_power_details.setEnabled(not busy and self._power_config is not None)
        self.btn_power_clear.setEnabled(not busy and self._power_state != "idle")
        key = self._power_state
        if key == "result":
            key = power_status_key(self._power_config)
        text = "" if key == "idle" else t("power_config." + key)
        self.power_config_status.setText(text)
        self.power_config_status.setVisible(bool(text))

    def begin_default_neighbor(self, owner: object) -> bool:
        if owner is None or self._neighbor_owner is not None:
            return False
        self._neighbor_owner = owner
        self._default_neighbor = None
        self._neighbor_state = "reading"
        self._render_default_neighbor()
        return True

    def stop_default_neighbor(self, owner: object) -> None:
        if owner is self._neighbor_owner and owner is not None:
            self._neighbor_state = "stopping"
            self._render_default_neighbor()

    def finish_default_neighbor(self, owner: object, result: NeighborSnapshot | None) -> None:
        if owner is not self._neighbor_owner or owner is None:
            return
        self._neighbor_owner = None
        if self._neighbor_state == "stopping" or result is None:
            self._default_neighbor = None
            self._neighbor_state = "cancelled"
        else:
            self._default_neighbor = result if valid_neighbor_snapshot(result) else NeighborSnapshot("malformed")
            self._neighbor_state = "result"
        self._render_default_neighbor()

    def clear_default_neighbor(self) -> None:
        if self._neighbor_owner is not None:
            return
        self._default_neighbor = None
        self._neighbor_state = "idle"
        self._render_default_neighbor()

    def _view_default_neighbor(self) -> None:
        if self._neighbor_dialog is not None or self._neighbor_owner is not None or self._default_neighbor is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t("default_neighbor.details"))
        layout = QVBoxLayout(dialog)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        details.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        details.setAccessibleName(t("default_neighbor.details"))
        details.setPlainText("\n".join(neighbor_lines(self._default_neighbor)))
        layout.addWidget(details, 1)
        close = QPushButton(t("btn.close"))
        close.setAutoDefault(False)
        close.clicked.connect(dialog.reject)
        layout.addWidget(close)
        dialog.resize(570, 400)
        self._neighbor_dialog = dialog
        try:
            dialog.exec()
        finally:
            if self._neighbor_dialog is dialog:
                self._neighbor_dialog = None
            dialog.deleteLater()

    def _render_default_neighbor(self) -> None:
        if self._neighbor_dialog is not None:
            self._neighbor_dialog.reject()
        self._fit_bounded_panels()
        busy = self._neighbor_owner is not None
        self.btn_default_neighbor.setEnabled(not busy)
        self.btn_neighbor_stop.setEnabled(self._neighbor_state == "reading")
        self.btn_neighbor_details.setEnabled(not busy and self._default_neighbor is not None)
        self.btn_neighbor_clear.setEnabled(not busy and self._neighbor_state != "idle")
        key = self._neighbor_state
        if key == "result":
            key = neighbor_status_key(self._default_neighbor)
        text = "" if key == "idle" else t("default_neighbor." + key)
        self.default_neighbor_status.setText(text)
        self.default_neighbor_status.setVisible(bool(text))

    def begin_dns_client_service(self, owner: object) -> bool:
        if owner is None or self._dns_client_owner is not None:
            return False
        self._dns_client_owner = owner
        self._dns_client_service = None
        self._dns_client_state = "reading"
        self._render_dns_client_service()
        return True

    def stop_dns_client_service(self, owner: object) -> None:
        if owner is self._dns_client_owner and owner is not None:
            self._dns_client_state = "stopping"
            self._render_dns_client_service()

    def finish_dns_client_service(self, owner: object, result: DnsClientServiceSnapshot | None) -> None:
        if owner is not self._dns_client_owner or owner is None:
            return
        self._dns_client_owner = None
        if self._dns_client_state == "stopping" or result is None:
            self._dns_client_service = None
            self._dns_client_state = "cancelled"
        else:
            self._dns_client_service = result if valid_dns_client_snapshot(result) else DnsClientServiceSnapshot("malformed")
            self._dns_client_state = "result"
        self._render_dns_client_service()

    def clear_dns_client_service(self) -> None:
        if self._dns_client_owner is not None:
            return
        self._dns_client_service = None
        self._dns_client_state = "idle"
        self._render_dns_client_service()

    def _view_dns_client_service(self) -> None:
        if self._dns_client_dialog is not None or self._dns_client_owner is not None or self._dns_client_service is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t("dns_client_service.details"))
        layout = QVBoxLayout(dialog)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        details.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        details.setAccessibleName(t("dns_client_service.details"))
        details.setPlainText("\n".join(dns_client_lines(self._dns_client_service)))
        layout.addWidget(details, 1)
        close = QPushButton(t("btn.close"))
        close.setAutoDefault(False)
        close.clicked.connect(dialog.reject)
        layout.addWidget(close)
        dialog.resize(570, 400)
        self._dns_client_dialog = dialog
        try:
            dialog.exec()
        finally:
            if self._dns_client_dialog is dialog:
                self._dns_client_dialog = None
            dialog.deleteLater()

    def _render_dns_client_service(self) -> None:
        if self._dns_client_dialog is not None:
            self._dns_client_dialog.reject()
        self._fit_bounded_panels()
        busy = self._dns_client_owner is not None
        self.btn_dns_client_service.setEnabled(not busy)
        self.btn_dns_client_stop.setEnabled(self._dns_client_state == "reading")
        self.btn_dns_client_details.setEnabled(not busy and self._dns_client_service is not None)
        self.btn_dns_client_clear.setEnabled(not busy and self._dns_client_state != "idle")
        key = self._dns_client_state
        if key == "result":
            key = dns_client_status_key(self._dns_client_service)
        text = "" if key == "idle" else t("dns_client_service." + key)
        self.dns_client_service_status.setText(text)
        self.dns_client_service_status.setVisible(bool(text))

    def begin_mtu_store(self, owner: object) -> bool:
        if owner is None or self._mtu_store_owner is not None:
            return False
        self._mtu_store_owner = owner
        self._mtu_store = None
        self._mtu_store_state = "reading"
        self._render_mtu_store()
        return True

    def stop_mtu_store(self, owner: object) -> None:
        if owner is self._mtu_store_owner and owner is not None:
            self._mtu_store_state = "stopping"
            self._render_mtu_store()

    def finish_mtu_store(self, owner: object, result: MtuStoreSnapshot | None) -> None:
        if owner is not self._mtu_store_owner or owner is None:
            return
        self._mtu_store_owner = None
        if self._mtu_store_state == "stopping" or result is None:
            self._mtu_store = None
            self._mtu_store_state = "cancelled"
        else:
            self._mtu_store = result if valid_mtu_store_snapshot(result) else MtuStoreSnapshot("malformed")
            self._mtu_store_state = "result"
        self._render_mtu_store()

    def clear_mtu_store(self) -> None:
        if self._mtu_store_owner is not None:
            return
        self._mtu_store = None
        self._mtu_store_state = "idle"
        self._render_mtu_store()

    def _view_mtu_store(self) -> None:
        if self._mtu_store_dialog is not None or self._mtu_store_owner is not None or self._mtu_store is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t("mtu_store.details"))
        layout = QVBoxLayout(dialog)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setTabChangesFocus(True)
        details.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        details.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        details.setAccessibleName(t("mtu_store.details"))
        details.setPlainText("\n".join(mtu_store_lines(self._mtu_store)))
        layout.addWidget(details, 1)
        close = QPushButton(t("btn.close"))
        close.setAutoDefault(False)
        close.clicked.connect(dialog.reject)
        layout.addWidget(close)
        dialog.resize(570, 400)
        self._mtu_store_dialog = dialog
        try:
            dialog.exec()
        finally:
            if self._mtu_store_dialog is dialog:
                self._mtu_store_dialog = None
            dialog.deleteLater()

    def _render_mtu_store(self) -> None:
        if self._mtu_store_dialog is not None:
            self._mtu_store_dialog.reject()
        self._fit_bounded_panels()
        busy = self._mtu_store_owner is not None
        self.btn_mtu_store.setEnabled(not busy)
        self.btn_mtu_store_stop.setEnabled(self._mtu_store_state == "reading")
        self.btn_mtu_store_details.setEnabled(not busy and self._mtu_store is not None)
        self.btn_mtu_store_clear.setEnabled(not busy and self._mtu_store_state != "idle")
        key = self._mtu_store_state
        if key == "result":
            key = mtu_store_status_key(self._mtu_store)
        text = "" if key == "idle" else t("mtu_store." + key)
        self.mtu_store_status.setText(text)
        self.mtu_store_status.setVisible(bool(text))

    def begin_conflict_history(self, owner: object) -> bool:
        if owner is None or self._conflict_owner is not None:
            return False
        self._conflict_owner = owner
        self._conflict_history = None
        self._conflict_state = "reading"
        self._render_conflict_history()
        return True

    def stop_conflict_history(self, owner: object) -> None:
        if owner is self._conflict_owner and owner is not None:
            self._conflict_state = "stopping"
            self._render_conflict_history()

    def finish_conflict_history(self, owner: object, result: ConflictSnapshot | None) -> None:
        if owner is not self._conflict_owner or owner is None:
            return
        self._conflict_owner = None
        if self._conflict_state == "stopping" or result is None:
            self._conflict_history = None
            self._conflict_state = "cancelled"
        else:
            self._conflict_history = result if valid_conflict_snapshot(result) else ConflictSnapshot("malformed")
            self._conflict_state = "result"
        self._render_conflict_history()

    def clear_conflict_history(self) -> None:
        if self._conflict_owner is not None:
            return
        self._conflict_history = None
        self._conflict_state = "idle"
        self._render_conflict_history()

    def _view_conflict_history(self) -> None:
        if self._conflict_dialog is not None or self._conflict_owner is not None or self._conflict_history is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t("conflict_history.details"))
        layout = QVBoxLayout(dialog)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setTabChangesFocus(True)
        details.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        details.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        details.setAccessibleName(t("conflict_history.details"))
        details.setPlainText("\n".join(conflict_lines(self._conflict_history)))
        layout.addWidget(details, 1)
        close = QPushButton(t("btn.close"))
        close.setAutoDefault(False)
        close.clicked.connect(dialog.reject)
        layout.addWidget(close)
        dialog.resize(570, 400)
        self._conflict_dialog = dialog
        try:
            dialog.exec()
        finally:
            if self._conflict_dialog is dialog:
                self._conflict_dialog = None
            dialog.deleteLater()

    def _render_conflict_history(self) -> None:
        if self._conflict_dialog is not None:
            self._conflict_dialog.reject()
        self._fit_bounded_panels()
        busy = self._conflict_owner is not None
        self.btn_conflict_history.setEnabled(not busy)
        self.btn_conflict_stop.setEnabled(self._conflict_state == "reading")
        self.btn_conflict_details.setEnabled(not busy and self._conflict_history is not None)
        self.btn_conflict_clear.setEnabled(not busy and self._conflict_state != "idle")
        key = self._conflict_state
        if key == "result":
            key = conflict_status_key(self._conflict_history)
        text = "" if key == "idle" else t("conflict_history." + key)
        self.conflict_history_status.setText(text)
        self.conflict_history_status.setVisible(bool(text))

    def begin_wpad_config(self, owner: object) -> bool:
        if owner is None or self._wpad_owner is not None:
            return False
        self._wpad_owner = owner
        self._wpad_config = None
        self._wpad_state = "reading"
        self._render_wpad_config()
        return True

    def stop_wpad_config(self, owner: object) -> None:
        if owner is self._wpad_owner and owner is not None:
            self._wpad_state = "stopping"
            self._render_wpad_config()

    def finish_wpad_config(self, owner: object, result: WpadSnapshot | None) -> None:
        if owner is not self._wpad_owner or owner is None:
            return
        self._wpad_owner = None
        if self._wpad_state == "stopping" or result is None:
            self._wpad_config = None
            self._wpad_state = "cancelled"
        else:
            self._wpad_config = result if valid_wpad_snapshot(result) else WpadSnapshot("malformed")
            self._wpad_state = "result"
        self._render_wpad_config()

    def clear_wpad_config(self) -> None:
        if self._wpad_owner is not None:
            return
        self._wpad_config = None
        self._wpad_state = "idle"
        self._render_wpad_config()

    def _view_wpad_config(self) -> None:
        if self._wpad_dialog is not None or self._wpad_owner is not None or self._wpad_config is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t("wpad_config.details"))
        layout = QVBoxLayout(dialog)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setTabChangesFocus(True)
        details.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        details.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        details.setAccessibleName(t("wpad_config.details"))
        details.setPlainText("\n".join(wpad_lines(self._wpad_config)))
        layout.addWidget(details, 1)
        close = QPushButton(t("btn.close"))
        close.setAutoDefault(False)
        close.clicked.connect(dialog.reject)
        layout.addWidget(close)
        dialog.resize(570, 400)
        self._wpad_dialog = dialog
        try:
            dialog.exec()
        finally:
            if self._wpad_dialog is dialog:
                self._wpad_dialog = None
            dialog.deleteLater()

    def _render_wpad_config(self) -> None:
        if self._wpad_dialog is not None:
            self._wpad_dialog.reject()
        self._fit_bounded_panels()
        busy = self._wpad_owner is not None
        self.btn_wpad_config.setEnabled(not busy)
        self.btn_wpad_stop.setEnabled(self._wpad_state == "reading")
        self.btn_wpad_details.setEnabled(not busy and self._wpad_config is not None)
        self.btn_wpad_clear.setEnabled(not busy and self._wpad_state != "idle")
        key = self._wpad_state
        if key == "result":
            key = wpad_status_key(self._wpad_config)
        text = "" if key == "idle" else t("wpad_config." + key)
        self.wpad_config_status.setText(text)
        self.wpad_config_status.setVisible(bool(text))

    def begin_connection_cost(self, owner: object) -> bool:
        if owner is None or self._cost_owner is not None:
            return False
        self._cost_owner = owner
        self._connection_cost = None
        self._cost_state = "reading"
        self._render_connection_cost()
        return True

    def stop_connection_cost(self, owner: object) -> None:
        if owner is self._cost_owner and owner is not None:
            self._cost_state = "stopping"
            self._render_connection_cost()

    def finish_connection_cost(self, owner: object, result: CostSnapshot | None) -> None:
        if owner is not self._cost_owner or owner is None:
            return
        self._cost_owner = None
        if self._cost_state == "stopping" or result is None:
            self._connection_cost = None
            self._cost_state = "cancelled"
        else:
            self._connection_cost = result if valid_cost_snapshot(result) else CostSnapshot("malformed")
            self._cost_state = "result"
        self._render_connection_cost()

    def clear_connection_cost(self) -> None:
        if self._cost_owner is not None:
            return
        self._connection_cost = None
        self._cost_state = "idle"
        self._render_connection_cost()

    def _view_connection_cost(self) -> None:
        if self._cost_dialog is not None or self._cost_owner is not None or self._connection_cost is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t("connection_cost.details"))
        layout = QVBoxLayout(dialog)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setTabChangesFocus(True)
        details.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        details.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        details.setAccessibleName(t("connection_cost.details"))
        details.setPlainText("\n".join(cost_lines(self._connection_cost)))
        layout.addWidget(details, 1)
        close = QPushButton(t("btn.close"))
        close.setAutoDefault(False)
        close.clicked.connect(dialog.reject)
        layout.addWidget(close)
        dialog.resize(570, 400)
        self._cost_dialog = dialog
        try:
            dialog.exec()
        finally:
            if self._cost_dialog is dialog:
                self._cost_dialog = None
            dialog.deleteLater()

    def _render_connection_cost(self) -> None:
        if self._cost_dialog is not None:
            self._cost_dialog.reject()
        self._fit_bounded_panels()
        busy = self._cost_owner is not None
        self.btn_connection_cost.setEnabled(not busy)
        self.btn_cost_stop.setEnabled(self._cost_state == "reading")
        self.btn_cost_details.setEnabled(not busy and self._connection_cost is not None)
        self.btn_cost_clear.setEnabled(not busy and self._cost_state != "idle")
        key = self._cost_state
        if key == "result":
            key = cost_status_key(self._connection_cost)
        text = "" if key == "idle" else t("connection_cost." + key)
        self.connection_cost_status.setText(text)
        self.connection_cost_status.setVisible(bool(text))

    def begin_doh_correlation(self, owner: object) -> bool:
        if owner is None or self._doh_owner is not None:
            return False
        self._doh_owner = owner
        self._doh_correlation = None
        self._doh_state = "reading"
        self._render_doh_correlation()
        return True

    def stop_doh_correlation(self, owner: object) -> None:
        if owner is self._doh_owner and owner is not None:
            self._doh_state = "stopping"
            self._render_doh_correlation()

    def finish_doh_correlation(self, owner: object, result: DohSnapshot | None) -> None:
        if owner is not self._doh_owner or owner is None:
            return
        self._doh_owner = None
        if self._doh_state == "stopping" or result is None:
            self._doh_correlation = None
            self._doh_state = "cancelled"
        else:
            self._doh_correlation = result if valid_doh_snapshot(result) else DohSnapshot("malformed")
            self._doh_state = "result"
        self._render_doh_correlation()

    def clear_doh_correlation(self) -> None:
        if self._doh_owner is not None:
            return
        self._doh_correlation = None
        self._doh_state = "idle"
        self._render_doh_correlation()

    def _view_doh_correlation(self) -> None:
        if self._doh_dialog is not None or self._doh_owner is not None or self._doh_correlation is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t("doh_correlation.details"))
        layout = QVBoxLayout(dialog)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        details.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        details.setAccessibleName(t("doh_correlation.details"))
        details.setPlainText("\n".join(doh_lines(self._doh_correlation)))
        layout.addWidget(details, 1)
        close = QPushButton(t("btn.close"))
        close.setAutoDefault(False)
        close.clicked.connect(dialog.reject)
        layout.addWidget(close)
        dialog.resize(570, 400)
        self._doh_dialog = dialog
        try:
            dialog.exec()
        finally:
            if self._doh_dialog is dialog:
                self._doh_dialog = None
            dialog.deleteLater()

    def _render_doh_correlation(self) -> None:
        if self._doh_dialog is not None:
            self._doh_dialog.reject()
        self._fit_bounded_panels()
        busy = self._doh_owner is not None
        self.btn_doh_correlation.setEnabled(not busy)
        self.btn_doh_stop.setEnabled(self._doh_state == "reading")
        self.btn_doh_details.setEnabled(not busy and self._doh_correlation is not None)
        self.btn_doh_clear.setEnabled(not busy and self._doh_state != "idle")
        key = self._doh_state
        if key == "result":
            key = doh_status_key(self._doh_correlation)
        text = "" if key == "idle" else t("doh_correlation." + key)
        self.doh_correlation_status.setText(text)
        self.doh_correlation_status.setVisible(bool(text))

    def begin_network_profiles(self) -> None:
        self._network_profiles = None
        self._network_profiles_state = "reading"
        self._render_network_profiles()

    def stop_network_profiles(self) -> None:
        if self._network_profiles_state == "reading":
            self._network_profiles_state = "stopping"
            self._render_network_profiles()

    def finish_network_profiles(self, result: ProfileSnapshot | None) -> None:
        # A late result cannot reopen a cleared/cancelled state.
        if self._network_profiles_state not in ("reading", "stopping"):
            return
        if result is None or self._network_profiles_state == "stopping":
            self._network_profiles = None
            self._network_profiles_state = "cancelled"
        else:
            self._network_profiles = validate_profile_snapshot(result)
            self._network_profiles_state = "result"
        self._render_network_profiles()

    def clear_network_profiles(self) -> None:
        if self._network_profiles_state in ("reading", "stopping"):
            return
        self._network_profiles = None
        self._network_profiles_state = "idle"
        self._render_network_profiles()

    def _render_network_profiles(self) -> None:
        state = self._network_profiles_state
        busy = state in ("reading", "stopping")
        self.btn_network_profiles.setEnabled(not busy)
        self.btn_network_profiles_stop.setEnabled(state == "reading")
        self.btn_network_profiles_clear.setEnabled(not busy and state != "idle")
        result = self._network_profiles
        lines = []
        if state in ("reading", "stopping", "cancelled"):
            lines.append(t("network_profiles." + state))
        elif state == "result" and result is not None:
            lines.append(t("network_profiles.status." + result.status.value, n=len(result.rows)))
            for row in result.rows:
                lines.append(t("network_profiles.row", index=row.index,
                               category=t("network_profiles.category." + row.category.value)))
            if result.invalid:
                lines.append(t("network_profiles.invalid_rows", n=result.invalid))
            if result.omitted:
                lines.append(t("network_profiles.omitted_rows", n=result.omitted))
            if result.unknown:
                lines.append(t("network_profiles.unknown_rows", n=result.unknown))
            categories = {row.category for row in result.rows}
            if ProfileCategory.PUBLIC in categories:
                lines.append(t("network_profiles.public_help"))
            if ProfileCategory.PRIVATE in categories:
                lines.append(t("network_profiles.private_help"))
            if ProfileCategory.DOMAIN in categories:
                lines.append(t("network_profiles.domain_help"))
        self.network_profiles_result.setText("\n".join(lines))
        self.network_profiles_result.setVisible(bool(lines))

    def retranslate(self) -> None:
        self._invalidate_diagnostic_index()
        self.network_profiles_hint.setText(t("network_profiles.hint"))
        self.network_profiles_advice.setText(t("network_profiles.advice"))
        self.btn_network_profiles.setText(t("network_profiles.start"))
        self.btn_network_profiles_stop.setText(t("network_profiles.stop"))
        self.btn_network_profiles_clear.setText(t("network_profiles.clear"))
        self._render_network_profiles()
        self.smb_policy_hint.setText(t("smb_policy.hint"))
        self.smb_policy_ntlm_hint.setText(t("smb_policy.ntlm_hint"))
        self.smb_policy_ntlm_boundary.setText(t("smb_policy.ntlm_boundary"))
        self.smb_policy_ntlm_safety.setText(t("smb_policy.ntlm_safety"))
        self.btn_smb_policy.setText(t("smb_policy.read"))
        self.btn_smb_stop.setText(t("smb_policy.stop"))
        self.btn_smb_details.setText(t("smb_policy.details"))
        self.btn_smb_clear.setText(t("smb_policy.clear"))
        self._render_smb_policy()
        self.local_listener.retranslate()
        self.local_udp.retranslate()
        self.remote_tcp.retranslate()
        self.route_preferences.retranslate()
        self.dns_registration.retranslate()
        self.dns_cache.retranslate()
        self.dhcp_client_service.retranslate()
        self.rsc_status.retranslate()
        self.prefix_precedence.retranslate()
        self.ncsi_probe.retranslate()
        self.wlan_radio.retranslate()
        self.wlan_phy.retranslate()
        self.wlan_autoconfig.retranslate()
        self.ipv4_neighbor.retranslate()
        self.port_bind_guide.retranslate()
        self.port_exclusion.retranslate()
        self.discovery_services_hint.setText(t("discovery_services.hint"))
        self.btn_discovery_services.setText(t("discovery_services.read"))
        self.btn_discovery_stop.setText(t("discovery_services.stop"))
        self.btn_discovery_details.setText(t("discovery_services.details"))
        self.btn_discovery_clear.setText(t("discovery_services.clear"))
        self._render_discovery_services()
        self.protocol_bindings_hint.setText(t("protocol_bindings.hint"))
        self.btn_protocol_bindings.setText(t("protocol_bindings.read"))
        self.btn_binding_stop.setText(t("protocol_bindings.stop"))
        self.btn_binding_details.setText(t("protocol_bindings.details"))
        self.btn_binding_clear.setText(t("protocol_bindings.clear"))
        self._render_protocol_bindings()
        self.ipv6_global_policy_hint.setText(t("ipv6_global_policy.hint"))
        self.btn_ipv6_global_policy.setText(t("ipv6_global_policy.read"))
        self.btn_ipv6_policy_stop.setText(t("ipv6_global_policy.stop"))
        self.btn_ipv6_policy_details.setText(t("ipv6_global_policy.details"))
        self.btn_ipv6_policy_clear.setText(t("ipv6_global_policy.clear"))
        self._render_ipv6_global_policy()
        self.firewall_policy_hint.setText(t("firewall_profile.hint"))
        self.btn_firewall_policy.setText(t("firewall_profile.read"))
        self.btn_firewall_stop.setText(t("firewall_profile.stop"))
        self.btn_firewall_details.setText(t("firewall_profile.details"))
        self.btn_firewall_clear.setText(t("firewall_profile.clear"))
        self._render_firewall_policy()
        self.wired_rates_hint.setText(t("wired_rates.hint"))
        self.btn_wired_rates.setText(t("wired_rates.read"))
        self.btn_wired_stop.setText(t("wired_rates.stop"))
        self.btn_wired_details.setText(t("wired_rates.details"))
        self.btn_wired_clear.setText(t("wired_rates.clear"))
        self._render_wired_rates()
        self.power_config_hint.setText(t("power_config.hint"))
        self.btn_power_config.setText(t("power_config.read"))
        self.btn_power_stop.setText(t("power_config.stop"))
        self.btn_power_details.setText(t("power_config.details"))
        self.btn_power_clear.setText(t("power_config.clear"))
        self._render_power_config()
        self.default_neighbor_hint.setText(t("default_neighbor.hint"))
        self.btn_default_neighbor.setText(t("default_neighbor.read"))
        self.btn_neighbor_stop.setText(t("default_neighbor.stop"))
        self.btn_neighbor_details.setText(t("default_neighbor.details"))
        self.btn_neighbor_clear.setText(t("default_neighbor.clear"))
        self._render_default_neighbor()
        self.dns_client_service_hint.setText(t("dns_client_service.hint"))
        self.btn_dns_client_service.setText(t("dns_client_service.read"))
        self.btn_dns_client_stop.setText(t("dns_client_service.stop"))
        self.btn_dns_client_details.setText(t("dns_client_service.details"))
        self.btn_dns_client_clear.setText(t("dns_client_service.clear"))
        self._render_dns_client_service()
        self.mtu_store_hint.setText(t("mtu_store.hint"))
        self.btn_mtu_store.setText(t("mtu_store.read"))
        self.btn_mtu_store_stop.setText(t("mtu_store.stop"))
        self.btn_mtu_store_details.setText(t("mtu_store.details"))
        self.btn_mtu_store_clear.setText(t("mtu_store.clear"))
        self._render_mtu_store()
        self.conflict_history_hint.setText(t("conflict_history.hint"))
        self.btn_conflict_history.setText(t("conflict_history.read"))
        self.btn_conflict_stop.setText(t("conflict_history.stop"))
        self.btn_conflict_details.setText(t("conflict_history.details"))
        self.btn_conflict_clear.setText(t("conflict_history.clear"))
        self._render_conflict_history()
        self.wpad_config_hint.setText(t("wpad_config.hint"))
        self.btn_wpad_config.setText(t("wpad_config.read"))
        self.btn_wpad_stop.setText(t("wpad_config.stop"))
        self.btn_wpad_details.setText(t("wpad_config.details"))
        self.btn_wpad_clear.setText(t("wpad_config.clear"))
        self._render_wpad_config()
        self.connection_cost_hint.setText(t("connection_cost.hint"))
        self.btn_connection_cost.setText(t("connection_cost.read"))
        self.btn_cost_stop.setText(t("connection_cost.stop"))
        self.btn_cost_details.setText(t("connection_cost.details"))
        self.btn_cost_clear.setText(t("connection_cost.clear"))
        self._render_connection_cost()
        self.doh_correlation_hint.setText(t("doh_correlation.hint"))
        self.btn_doh_correlation.setText(t("doh_correlation.read"))
        self.btn_doh_stop.setText(t("doh_correlation.stop"))
        self.btn_doh_details.setText(t("doh_correlation.details"))
        self.btn_doh_clear.setText(t("doh_correlation.clear"))
        self._render_doh_correlation()
        self.adapter_counter_hint.setText(t("adapter_counter.hint"))
        self.btn_adapter_counter.setText(t("adapter_counter.start"))
        self.btn_adapter_counter_stop.setText(t("adapter_counter.stop"))
        self._render_adapter_counter()
        self.observation_hint.setText(t("observation.hint"))
        self.btn_observation.setText(t("observation.start"))
        self.btn_observation_stop.setText(t("observation.stop"))
        self._render_observation()
        self.resume_hint.setText(t("resume.hint"))
        self.resume_history_hint.setText(t("resume.history_hint"))
        self.btn_resume_history.setText(t("resume.history_jump"))
        self.btn_resume_history.setAccessibleName(t("resume.history_jump"))
        self.btn_resume_history.setAccessibleDescription(t("resume.history_jump_description"))
        self.btn_resume_baseline.setText(t("resume.capture_before"))
        self.btn_resume_after.setText(t("resume.capture_after"))
        self.btn_resume_stop.setText(t("resume.stop"))
        self.btn_resume_clear.setText(t("resume.clear"))
        self.btn_resume_details.setText(t("resume.details"))
        self._render_resume()
        self.portal_hint.setText(t("portal_hint.hint") + "\n" + t("portal_hint.caution"))
        self.btn_portal_hint.setText(t("portal_hint.start"))
        self.btn_portal_hint_stop.setText(t("portal_hint.stop"))
        self._render_portal_hint()
        self.destination_hint.setText(t("destination.hint"))
        self.destination_input.setAccessibleName(t("destination.input"))
        self.destination_input.setPlaceholderText(t("destination.input"))
        self.btn_destination.setText(t("destination.button"))
        self._render_destination()
        self.lan_route_hint.setText(t("lan_route.hint"))
        self.lan_printer_guide.retranslate()
        self.lan_route_input.setAccessibleName(t("lan_route.input"))
        self.lan_route_input.setPlaceholderText(t("lan_route.input"))
        self.btn_lan_route.setText(t("lan_route.button"))
        self.btn_lan_route_cancel.setText(t("lan_route.cancel"))
        self.lan_route_compare_hint.setText(t("lan_route.compare.hint"))
        self.btn_lan_route_pin.setText(t("lan_route.compare.pin"))
        self.btn_lan_route_clear_baseline.setText(t("lan_route.compare.clear"))
        for button in (self.btn_lan_route_pin, self.btn_lan_route_clear_baseline):
            button.setAccessibleName(button.text())
        self._render_lan_route()
        self.dhcp_history_hint.setText(t("dhcp_history.hint"))
        self.btn_dhcp_history.setText(t("dhcp_history.button"))
        self._render_dhcp_history()
        self.wlan_history_hint.setText(t("wlan_history.hint"))
        self.btn_wlan_history.setText(t("wlan_history.button"))
        self._render_wlan_history()
        self.wifi_availability_hint.setText(t("wifi_availability.hint"))
        self.btn_wifi_availability.setText(t("wifi_availability.button"))
        self._render_wifi_availability()
        self.hotspot_host_hint.setText(t("wifi_availability.hotspot_host_hint"))
        self.wifi_manual_guide.retranslate()
        self.wifi_saved_networks.retranslate()
        self.net_device_codes_hint.setText(t("net_device_codes.hint"))
        self.btn_net_device_codes.setText(t("net_device_codes.button"))
        self._render_net_device_codes()
        self.jump_hint.setText(t("scenario.jump_hint"))
        for button, text, description in (
            (self.btn_jump_proxy, t("scenario.jump_proxy"), t("scenario.jump_proxy_description")),
            (self.btn_jump_lan, t("scenario.jump_lan"), t("scenario.jump_lan_description")),
            (self.btn_jump_dns, t("scenario.jump_dns"), t("scenario.jump_dns_description")),
            (self.btn_jump_index, t("diagnostic_index.open"), t("diagnostic_index.open_description")),
        ):
            button.setText(text)
            button.setAccessibleName(text)
            button.setAccessibleDescription(description)
        self.proxy_env_hint.setText(t("proxy_env.hint"))
        self.wsl_guest_hint.setText(t("proxy_env.wsl_guest_hint"))
        self.btn_proxy_env.setText(t("proxy_env.button"))
        self._render_proxy_env()
        self.dns_suffix_hint.setText(t("dns_suffix.hint"))
        self.btn_dns_suffix.setText(t("dns_suffix.button"))
        self._render_dns_suffix()
        self.dns_policy_hint.setText(t("dns_policy.hint"))
        self.btn_dns_policy.setText(t("dns_policy.button"))
        self._render_dns_policy()
        self.ip_states_hint.setText(t("ip_states.hint"))
        self.btn_ip_states.setText(t("ip_states.button"))
        self._render_ip_states()
        self.intro.setText(t("scenario.intro"))
        self.adv_label.setText(t("scenario.advanced_hint"))
        self.btn_diagnostics.setText(t("nav.diagnose"))
        for card in self._cards:
            card.retranslate()
        self._fit_scenario_grid()


__all__ = ["ScenarioPage", "ScenarioCard"]
