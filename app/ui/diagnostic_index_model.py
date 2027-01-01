"""Fixed diagnostic navigation metadata and literal local filtering only."""
from __future__ import annotations

from dataclasses import dataclass
import unicodedata

from core.i18n import t

QUERY_LIMIT = 120
INDEX_IDS = ("ncsi", "connection_cost", "profiles", "wifi_guide", "wifi_saved", "wlan_history", "wlan_radio", "wlan_phy", "wlan_autoconfig", "counters", "resume", "proxy_env", "wpad", "dns_suffix", "dns_policy", "dns_cache", "doh_correlation", "lan_route", "neighbor", "local_tcp", "local_udp", "remote_tcp", "bind_guide", "mtu", "wired", "rsc", "dhcp_history")


@dataclass(frozen=True)
class IndexEntry:
    item_id: str
    title: str
    description: str
    aliases: tuple[str, ...]


def index_entries() -> tuple[IndexEntry, ...]:
    """Only these curated existing destinations; no system observation."""
    return (
        IndexEntry("ncsi", t("diagnostic_index.ncsi.title"), t("diagnostic_index.ncsi.description"), ("ncsi", "offline", "internet", "未联网")),
        IndexEntry("connection_cost", t("diagnostic_index.connection_cost.title"), t("diagnostic_index.connection_cost.description"), ("metered", "metered connection", "onedrive", "store download", "windows update", "background sync", "按流量计费", "流量限制", "后台同步", "商店下载", "系统更新")),
        IndexEntry("profiles", t("diagnostic_index.profiles.title"), t("diagnostic_index.profiles.description"), ("profile", "nas", "sharing", "共享")),
        IndexEntry("wifi_guide", t("diagnostic_index.wifi_guide.title"), t("diagnostic_index.wifi_guide.description"), ("wifi", "wi-fi", "wlan", "无线")),
        IndexEntry("wifi_saved", t("diagnostic_index.wifi_saved.title"), t("diagnostic_index.wifi_saved.description"), ("wifi", "wi-fi", "wlan", "saved", "known network", "reconnect", "forget", "已保存", "重连", "忘记网络")),
        IndexEntry("wlan_history", t("diagnostic_index.wlan_history.title"), t("diagnostic_index.wlan_history.description"), ("wifi", "wi-fi", "wlan", "disconnect", "掉线")),
        IndexEntry("wlan_radio", t("diagnostic_index.wlan_radio.title"), t("diagnostic_index.wlan_radio.description"), ("wifi", "wi-fi", "wlan", "radio", "无线")),
        IndexEntry("wlan_phy", t("diagnostic_index.wlan_phy.title"), t("diagnostic_index.wlan_phy.description"), ("wifi", "wi-fi", "wlan", "phy", "6ghz", "无线")),
        IndexEntry("wlan_autoconfig", t("diagnostic_index.wlan_autoconfig.title"), t("diagnostic_index.wlan_autoconfig.description"), ("wifi", "wi-fi", "wlan", "autoconfig", "auto-connect", "reconnect", "自动配置", "自动连接", "重连")),
        IndexEntry("counters", t("diagnostic_index.counters.title"), t("diagnostic_index.counters.description"), ("adapter", "counter", "lag", "packet", "断流", "卡顿")),
        IndexEntry("resume", t("diagnostic_index.resume.title"), t("diagnostic_index.resume.description"), ("sleep", "resume", "wake", "休眠", "唤醒")),
        IndexEntry("proxy_env", t("diagnostic_index.proxy_env.title"), t("diagnostic_index.proxy_env.description"), ("proxy", "407", "代理")),
        IndexEntry("wpad", t("diagnostic_index.wpad.title"), t("diagnostic_index.wpad.description"), ("proxy", "wpad", "pac", "代理")),
        IndexEntry("dns_suffix", t("diagnostic_index.dns_suffix.title"), t("diagnostic_index.dns_suffix.description"), ("dns", "suffix", "hostname", "短名")),
        IndexEntry("dns_policy", t("diagnostic_index.dns_policy.title"), t("diagnostic_index.dns_policy.description"), ("dns", "nrpt", "vpn", "内网")),
        IndexEntry("dns_cache", t("diagnostic_index.dns_cache.title"), t("diagnostic_index.dns_cache.description"), ("dns", "cache", "hostname", "缓存")),
        IndexEntry("doh_correlation", t("diagnostic_index.doh_correlation.title"), t("diagnostic_index.doh_correlation.description"), ("doh", "dns over https", "secure dns", "encrypted dns", "browser dns", "加密dns", "安全dns", "浏览器dns")),
        IndexEntry("lan_route", t("diagnostic_index.lan_route.title"), t("diagnostic_index.lan_route.description"), ("lan", "route", "nas", "printer", "私网", "打印机", "printer offline", "print queue", "ipp", "wsd", "打印机脱机", "打印队列")),
        IndexEntry("neighbor", t("diagnostic_index.neighbor.title"), t("diagnostic_index.neighbor.description"), ("ipv4", "arp", "neighbor", "lan", "邻居")),
        IndexEntry("local_tcp", t("diagnostic_index.local_tcp.title"), t("diagnostic_index.local_tcp.description"), ("tcp", "port", "listener", "端口", "监听")),
        IndexEntry("local_udp", t("diagnostic_index.local_udp.title"), t("diagnostic_index.local_udp.description"), ("udp", "port", "endpoint", "端口")),
        IndexEntry("remote_tcp", t("diagnostic_index.remote_tcp.title"), t("diagnostic_index.remote_tcp.description"), ("tcp", "remote", "port", "syn", "连接", "端口", "10055", "wsaenobufs", "4227", "4231", "ephemeral", "port exhaustion", "端口耗尽", "临时端口", "rdp", "remote desktop", "3389", "远程桌面")),
        IndexEntry("bind_guide", t("diagnostic_index.bind_guide.title"), t("diagnostic_index.bind_guide.description"), ("port", "bind", "10013", "10048", "10049", "端口", "绑定")),
        IndexEntry("mtu", t("diagnostic_index.mtu.title"), t("diagnostic_index.mtu.description"), ("mtu", "vpn", "packet", "报文")),
        IndexEntry("wired", t("diagnostic_index.wired.title"), t("diagnostic_index.wired.description"), ("ethernet", "wired", "rate", "speed", "有线", "网速")),
        IndexEntry("rsc", t("diagnostic_index.rsc.title"), t("diagnostic_index.rsc.description"), ("adapter", "rsc", "coalescing", "网卡")),
        IndexEntry("dhcp_history", t("diagnostic_index.dhcp_history.title"), t("diagnostic_index.dhcp_history.description"), ("dhcp", "dhcp client", "apipa", "169.254", "unable to contact your dhcp server", "ip configuration", "valid ip configuration", "dhcp客户端", "无法获取ip地址", "无法联系dhcp服务器", "无有效ip配置", "地址续租")),
    )


def _normal(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def filter_entries(entries: tuple[IndexEntry, ...], query: str) -> tuple[IndexEntry, ...]:
    """Stable local literal all-term match; never interpret commands or paths."""
    if type(query) is not str or len(query) > QUERY_LIMIT:
        return ()
    tokens = _normal(query).split()
    if not tokens:
        return entries
    return tuple(entry for entry in entries
                 if all(term in _normal(" ".join((entry.title, entry.description, *entry.aliases)))
                        for term in tokens))
