"""DNS 优化中心 —— 独立的功能入口页。

普通用户最常遇到的“网页打不开但 QQ 能上”几乎都是 DNS 问题，所以 DNS 单独成页：
  * 上半区：当前 DNS 服务器列表（含归属识别）
  * 下半区：推荐方案卡片（公共 DNS / 自动获取），每张卡显示适用场景与风险
  * 底部：执行按钮（走统一的备份-修改-验证-回滚通道）
"""
from __future__ import annotations

import ipaddress

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QGridLayout, QHBoxLayout, QLabel, QRadioButton, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from core import platform_win as pw
from core.models import DiagnosticReport
from core.i18n import t
from core.checks.dns_server_check import DNS_CATALOG_METRIC, DNS_CATALOG_NOTE, dns_catalog_label_key
from app.ui.theme import T, mono_font
from app.ui.widgets import Card, Panel, SeverityBadge, kv_row
from app.ui.i18n_ui import tr_result_advice, tr_result_summary

# 已知公共 DNS 归属表。用于把裸 IP 变成普通用户能理解的“这是谁的服务器”。
DNS_VENDORS = {
    "223.5.5.5": "阿里云公共 DNS",
    "223.6.6.6": "阿里云公共 DNS",
    "119.29.29.29": "腾讯 DNSPod",
    "182.254.116.116": "腾讯 DNSPod",
    "114.114.114.114": "114DNS",
    "114.114.115.115": "114DNS",
    "180.76.76.76": "百度 DNS",
    "8.8.8.8": "Google Public DNS",
    "8.8.4.4": "Google Public DNS",
    "1.1.1.1": "Cloudflare",
    "1.0.0.1": "Cloudflare",
    "9.9.9.9": "Quad9",
    "208.67.222.222": "OpenDNS",
    "101.226.4.6": "中国电信 DNS",
    "180.184.1.1": "字节跳动 DNS",
    "210.2.4.8": "中国移动 DNS",
}

DNS_PLANS = [
    {
        "id": "ali_tencent",
        "name": "阿里 + 腾讯",
        "servers": ["223.5.5.5", "119.29.29.29"],
        "tag": "推荐 · 国内最快",
        "desc": "国内 CDN 解析最准，延迟低，不会被解析到海外节点。适合绝大多数家庭宽带。",
        "accent": T.ACCENT,
    },
    {
        "id": "dns114",
        "name": "114 DNS",
        "servers": ["114.114.114.114", "114.114.115.115"],
        "tag": "稳定 · 老牌",
        "desc": "运营商级 DNS，覆盖广、可用性非常稳定，抗污染能力一般。",
        "accent": T.INFO,
    },
    {
        "id": "overseas",
        "name": "Cloudflare + Google",
        "servers": ["1.1.1.1", "8.8.8.8"],
        "tag": "境外 · 需谨慎",
        "desc": "隐私保护最好，但国内解析可能被调度到海外节点，实际访问反而变慢。",
        "accent": T.WARN,
    },
    {
        "id": "dhcp",
        "name": "自动获取（路由器下发）",
        "servers": [],
        "tag": "回退方案",
        "desc": "恢复为由路由器 / DHCP 自动分配。接入公司、校园网或使用运营商 DNS 时选这个。",
        "accent": T.TEXT_DIM,
    },
]


class DnsPage(QWidget):
    request_apply_plan = Signal(str, list)   # plan_id, servers
    request_flush_cache = Signal()

    def __init__(self, state, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self._config_report: DiagnosticReport | None = None
        self._selected_plan = "ali_tencent"
        self._plan_cards: dict[str, QWidget] = {}
        self._plan_controls: dict[str, QRadioButton] = {}
        self._plan_group = QButtonGroup(self)
        self._build()
        self.state.report_changed.connect(self.on_report)
        if self.state.report is not None:
            self.on_report(self.state.report)

    # ------------------------------------------------------------------ #
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        head = QHBoxLayout()
        sub = QLabel(t("dns.subtitle"))
        sub.setObjectName("Caption")
        sub.setWordWrap(True)
        head.addWidget(sub, 1)
        root.addLayout(head)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        inner = QWidget()
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(2, 2, 10, 10)
        lay.setSpacing(13)

        # ---------------- 当前配置 ----------------
        self.cur_card = Card(t("dns.current_title"), t("dns.current_desc"))
        self.cur_body = self.cur_card.body
        self.cur_body.addWidget(self._hint(t("page.dns.current_hint")))
        lay.addWidget(self.cur_card)

        # ---------------- 独立缓存清理（不依赖体检或 DNS 方案） ----------------
        flush = Panel()
        self.flush_hint = self._hint(t("dns.flush_hint"))
        flush.body.addWidget(self.flush_hint)
        self.btn_flush_cache = QPushButton(t("dns.flush_button"))
        self.btn_flush_cache.setObjectName("Ghost")
        self.btn_flush_cache.setAutoDefault(False)
        self.btn_flush_cache.clicked.connect(self.request_flush_cache.emit)
        flush.body.addWidget(self.btn_flush_cache)
        lay.addWidget(flush)

        # ---------------- 推荐方案 ----------------
        plan_label = QLabel(t("dns.choose_plan"))
        plan_label.setObjectName("SectionLabel")
        lay.addWidget(plan_label)

        grid = QGridLayout()
        grid.setSpacing(11)
        for i, plan in enumerate(DNS_PLANS):
            card = self._make_plan_card(plan)
            self._plan_cards[plan["id"]] = card
            grid.addWidget(card, i // 2, i % 2)
        lay.addLayout(grid)

        # ---------------- 执行条 ----------------
        action_bar = Panel()
        row = QHBoxLayout()
        row.setSpacing(12)
        self.plan_hint = QLabel("")
        self.plan_hint.setObjectName("Caption")
        self.plan_hint.setWordWrap(True)
        row.addWidget(self.plan_hint, 1)
        self.btn_apply = QPushButton(t("btn.apply_plan"))
        self.btn_apply.setObjectName("Primary")
        self.btn_apply.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply.clicked.connect(self._emit_apply)
        row.addWidget(self.btn_apply)
        action_bar.body.addLayout(row)
        lay.addWidget(action_bar)
        lay.addStretch(1)

        self._mark_selection()
        self._refresh_plan_hint()

    def _hint(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setTextFormat(Qt.TextFormat.PlainText)
        lbl.setObjectName("Caption")
        lbl.setWordWrap(True)
        return lbl

    def _make_plan_card(self, plan: dict) -> QWidget:
        card = Card()
        card.setCursor(Qt.CursorShape.PointingHandCursor)
        plan_id = plan["id"]
        choice = QRadioButton()
        choice.setStyleSheet(
            f"QRadioButton {{ border: 1px solid transparent; font-weight: 600; }}"
            f"QRadioButton:focus {{ border: 1px dashed {T.ACCENT}; }}"
        )
        self._plan_group.addButton(choice)
        self._plan_controls[plan_id] = choice
        choice.clicked.connect(lambda _checked: self._select_plan(plan_id))
        card.body.addWidget(choice)
        self._set_plan_label(plan)
        card.body.addWidget(self._hint(plan["desc"]))
        if plan["servers"]:
            srv = QLabel("  ".join(plan["servers"]))
            srv.setFont(mono_font(9))
            srv.setStyleSheet(f"color:{plan['accent']};")
            card.body.addWidget(srv)
        else:
            lbl = self._hint("由路由器 / DHCP 服务器自动下发")
            lbl.setStyleSheet(f"color:{plan['accent']};")
            card.body.addWidget(lbl)
        def choose_from_card(event):
            if event.button() == Qt.MouseButton.LeftButton:
                self._select_plan(plan_id)

        card.mouseReleaseEvent = choose_from_card  # type: ignore[method-assign]
        return card

    def _set_plan_label(self, plan: dict) -> None:
        plan_id = plan["id"]
        key = "global_public" if plan_id == "overseas" else plan_id
        label = t(f"dns.plan.{key}.name")
        choice = self._plan_controls[plan_id]
        choice.setText(f"{label}    {plan['tag']}")
        choice.setAccessibleName(label)

    def _select_plan(self, plan_id: str) -> None:
        if self._selected_plan == plan_id:
            return
        self._selected_plan = plan_id
        self._mark_selection()
        self._refresh_plan_hint()

    def _mark_selection(self) -> None:
        self._plan_controls[self._selected_plan].setChecked(True)
        for pid, card in self._plan_cards.items():
            sel = pid == self._selected_plan
            color = T.ACCENT if sel else T.LINE
            card.setStyleSheet(
                f"#Card{{background: rgba(18,26,42,0.9);"
                f"border:1px solid {color};border-radius:10px;}}"
            )

    def _refresh_plan_hint(self) -> None:
        plan = next(p for p in DNS_PLANS if p["id"] == self._selected_plan)
        if plan["servers"]:
            self.plan_hint.setText(t("dns.plan_apply_hint", servers=" / ".join(plan["servers"])))
            self.btn_apply.setText(t("btn.apply_plan"))
        else:
            self.plan_hint.setText(t("dns.plan_dhcp_hint"))
            self.btn_apply.setText(t("btn.restore_dhcp"))

    def _emit_apply(self) -> None:
        plan = next(p for p in DNS_PLANS if p["id"] == self._selected_plan)
        self.request_apply_plan.emit(plan["id"], list(plan["servers"]))

    # ------------------------------------------------------------------ #
    def on_report(self, report: DiagnosticReport) -> None:
        self._config_report = report
        self.retranslate()

    def retranslate(self) -> None:
        self.flush_hint.setText(t("dns.flush_hint"))
        self.btn_flush_cache.setText(t("dns.flush_button"))
        historical = getattr(self.state, "report_historical", False)
        self.cur_card.set_title(t("dns.historical_title" if historical else "dns.current_title"))
        if self.cur_card.subtitle_label is not None:
            self.cur_card.subtitle_label.setText(t("report.historical_hint" if historical else "dns.current_desc"))
        self._render_configuration()
        for plan in DNS_PLANS:
            self._set_plan_label(plan)
        self._refresh_plan_hint()

    def _render_configuration(self) -> None:
        while self.cur_body.count():
            item = self.cur_body.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        report = self._config_report
        if report is None:
            self.cur_body.addWidget(self._hint(t("page.dns.current_hint")))
            return
        result = next((r for r in report.results if r.check_id == "dns_server"), None)
        if result is None:
            self.cur_body.addWidget(self._hint(t("page.dns.not_included")))
            return

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(SeverityBadge("failed" if result.failed else result.severity.value))
        msg = self._hint(tr_result_summary(result))
        msg.setStyleSheet(f"color:{T.TEXT};")
        row.addWidget(msg, 1)
        holder = QWidget()
        holder.setLayout(row)
        self.cur_body.addWidget(holder)

        evidence = {} if result.failed else (result.evidence or {})
        raw_v4 = evidence.get("servers")
        servers = [s for s in raw_v4
                   if isinstance(s, str) and pw.is_valid_ipv4(s)] if isinstance(raw_v4, list) else []
        if servers:
            # New reports use static catalog labels; keep the legacy display for
            # old stored observations rather than reinterpreting their evidence.
            catalog_report = any(m.name == DNS_CATALOG_METRIC for m in result.metrics)
            for ip in servers:
                vendor = (t(dns_catalog_label_key(ip)) if catalog_report
                          else DNS_VENDORS.get(ip, t("dns.owner.custom")))
                self.cur_body.addWidget(kv_row(ip, vendor, plain_text=True))
            if catalog_report:
                self.cur_body.addWidget(self._hint(t(DNS_CATALOG_NOTE)))
        else:
            empty = evidence.get("ipv4_confirmed_empty") is True
            key = ("status.not_configured" if empty
                   else "check.dns_server.value_configuration_unknown")
            self.cur_body.addWidget(kv_row(t("page.dns.ipv4_servers"), t(key)))

        observed_v6 = evidence.get("ipv6_configured")
        for configured in observed_v6 if isinstance(observed_v6, list) else ():
            if not isinstance(configured, dict) or not isinstance(configured.get("servers"), list):
                continue
            v6 = []
            for raw in configured["servers"]:
                if not isinstance(raw, str):
                    continue
                try:
                    ipaddress.IPv6Address(raw)
                except ValueError:
                    continue
                v6.append(raw)
            if v6:
                self.cur_body.addWidget(kv_row(t("metric.dns_servers_ipv6"), ", ".join(v6), plain_text=True))

        iface = evidence.get("interface") or evidence.get("interface_alias")
        if isinstance(iface, str) and iface and evidence.get("primary_identified") is not False:
            self.cur_body.addWidget(kv_row(t("page.dns.iface"), iface, plain_text=True))
        for advice in tr_result_advice(result)[:3]:
            self.cur_body.addWidget(self._hint(t("page.dns.advice", text=advice)))


__all__ = ["DnsPage", "DNS_VENDORS", "DNS_PLANS"]
