"""Closed firewall repair evidence; no command execution or policy inference."""
from __future__ import annotations

import re

FIREWALL_SNAPSHOT_KEY = "firewall:profiles"
PROFILE_IDS = ("domain", "private", "public")
_HEADINGS = {
    "domain": ("Domain Profile Settings", "域配置文件设置", "域配置文件 设置"),
    "private": ("Private Profile Settings", "专用配置文件设置", "专用配置文件 设置"),
    "public": ("Public Profile Settings", "公用配置文件设置", "公用配置文件 设置"),
}
_HEADING = re.compile(
    r"(?:" + "|".join(re.escape(h) for forms in _HEADINGS.values() for h in forms)
    + r")[ \t]*[:：]?", re.I | re.ASCII
)
_HEADING_NEAR = re.compile(r"\b(?:domain|private|public)\s+profile|\bprofile\b.*\bsettings\b|(?:域|专用|公用)配置|配置文件", re.I)
_STATE = re.compile(r"(?:State|状态)(?:[ \t]*[:：][ \t]*|[ \t]{2,}|\t+)([^\s]+)", re.I | re.ASCII)
_STATE_NEAR = re.compile(r"^(?:state|状态)", re.I)
_ERROR = re.compile(
    r"^(?:error\b|(?:an|the following) error occurred\b|错误|access (?:is )?denied\b|拒绝访问|访问被拒绝|权限不足|"
    r"(?:the )?requested operation requires elevation\b|请求的操作需要提升)", re.I
)
_ON = frozenset(("on", "启用", "开启", "打开"))
_OFF = frozenset(("off", "关闭", "禁用"))


def canonical_profile_state(value: object) -> str | None:
    """Only a supported literal netsh state, not a localized inference."""
    if type(value) is not str:
        return None
    token = value.lower() if value.isascii() else value
    if token in _ON:
        return "ON"
    if token in _OFF:
        return "OFF"
    return None


_POLICY = re.compile(r"(?:Firewall Policy|防火墙策略)(?:[ \t]*[:：][ \t]*|[ \t]+)(.+)", re.I | re.ASCII)
# Only these documented settings/logging field names are inert diagnostic rows.
# They do not create a profile, provide State evidence or prove an effective rule.
_DIAGNOSTIC_STATE_ROW = re.compile(r"(?:State|状态)(?:[ \t]*[:：][ \t]*|[ \t]{2,}|\t+).*", re.I | re.ASCII)
_SECTION = re.compile(r"(?:Settings|Logging|设置|日志记录|日志)[ \t]*[:：]", re.I | re.ASCII)
_INFORMATIONAL = re.compile(
    r"(?:LocalFirewallRules|LocalConSecRules|InboundUserNotification|RemoteManagement|"
    r"UnicastResponseToMulticast|LogAllowedConnections|LogDroppedConnections|FileName|MaxFileSize|"
    r"本地防火墙规则|本地连接安全规则|入站用户通知|远程管理|"
    r"对多播的单播响应|单播响应多播|记录允许的连接|记录丢弃的连接|"
    r"日志允许的连接|日志丢弃的连接|文件名|最大文件大小)"
    r"(?:[ \t]*[:：][ \t]*|[ \t]+)(.+)", re.I | re.ASCII
)
_SEPARATOR = re.compile(r"-{3,}")
_FOOTER = re.compile(r"(?:Ok\.|确定[。.]?)", re.I | re.ASCII)


def parse_firewall_profile_observations(raw: object) -> dict[str, dict[str, str]]:
    """Diagnostic-only partial observations, never a substitute for strict repair evidence.

    An exact unique block with exactly one recognized State row may be observed.
    A duplicate block/State is unconfirmed even if values agree. A malformed
    heading, orphan State or error invalidates scope rather than moving a row
    into the previous block. Only known inert settings/logging rows, separators
    and a terminal success footer are ignored; this grammar is intentionally
    narrower than repair evidence. Preserve the first raw State for local review.
    """
    if (type(raw) is not str or not raw.strip() or len(raw) > 32768
            or "\r" in raw.replace("\r\n", "")
            or any((ord(c) < 32 and c not in "\r\n\t")
                   or 127 <= ord(c) <= 159 or c in "\u2028\u2029" for c in raw)):
        return {}
    profiles: dict[str, dict[str, str]] = {}
    current: str | None = None
    in_subsection = False
    ended = False
    for original in raw.splitlines():
        line = original.strip()
        if not line:
            continue
        if ended or _ERROR.match(line):
            return {}
        if _HEADING.fullmatch(line):
            heading = line.rstrip(":：").rstrip().casefold()
            current = next(key for key, formats in _HEADINGS.items()
                           if heading in (h.casefold() for h in formats))
            if current in profiles:
                profiles[current]["state_conflict"] = "true"
            else:
                profiles[current] = {}
            in_subsection = False
            continue
        if _FOOTER.fullmatch(line):
            if current is None:
                return {}
            ended = True
            continue
        if _SEPARATOR.fullmatch(line):
            if current is None:
                return {}
            continue
        if _SECTION.fullmatch(line):
            if current is None:
                return {}
            in_subsection = True
            continue
        state = _STATE.fullmatch(line)
        if state:
            if current is None or in_subsection:
                return {}
            info = profiles[current]
            value = state.group(1)
            if "state" in info:
                info["state_conflict"] = "true"
            else:
                info["state"] = value
            if canonical_profile_state(value) is None:
                info["state_conflict"] = "true"
        elif _DIAGNOSTIC_STATE_ROW.fullmatch(line):
            if current is None or in_subsection:
                return {}
            profiles[current]["state_conflict"] = "true"
        else:
            policy = _POLICY.fullmatch(line)
            if current is not None and not in_subsection and policy:
                info = profiles[current]
                if "policy" in info:
                    info["policy_conflict"] = "true"
                else:
                    info["policy"] = policy.group(1)
            elif current is not None and in_subsection and _INFORMATIONAL.fullmatch(line):
                continue
            else:
                # An unknown line could be a foreign profile boundary. Never
                # borrow a later State for this preceding profile.
                return {}
    return profiles


def validate_profile_map(raw: object) -> dict[str, str]:
    if (type(raw) is not dict or len(raw) != 3
            or any(type(k) is not str for k in raw)
            or set(raw) != set(PROFILE_IDS)
            or any(type(v) is not str or v not in ("ON", "OFF") for v in raw.values())):
        raise ValueError("Unconfirmed firewall profile snapshot")
    return dict(raw)


def snapshot_profiles(kind: object, key: object, payload: object) -> dict[str, str]:
    if (type(kind) is not str or kind != "firewall" or type(key) is not str
            or key != FIREWALL_SNAPSHOT_KEY or type(payload) is not dict
            or set(payload) != {"profiles"}):
        raise ValueError("Unconfirmed firewall profile snapshot")
    return validate_profile_map(payload["profiles"])


def parse_firewall_profiles_strict(raw: object) -> dict[str, str]:
    """Only recognized complete English/Chinese headings/states are evidence."""
    if type(raw) is not str or not raw.strip() or len(raw) > 32768:
        raise ValueError("Unconfirmed firewall profiles")
    seen: set[str] = set()
    result: dict[str, str] = {}
    current = None
    for original in raw.splitlines():
        line = original.strip()
        if _ERROR.match(line):
            raise ValueError("Unconfirmed firewall profiles")
        if _HEADING.fullmatch(line):
            heading = line.rstrip(":：").rstrip().casefold()
            current = next(key for key, formats in _HEADINGS.items()
                           if heading in (h.casefold() for h in formats))
            if current in seen:
                raise ValueError("Unconfirmed firewall profiles")
            seen.add(current)
            continue
        if _HEADING_NEAR.search(line):
            raise ValueError("Unconfirmed firewall profiles")
        state = _STATE.fullmatch(line)
        if state:
            raw_token = state.group(1)
            token = raw_token.lower() if raw_token.isascii() else raw_token
            if current is None or current in result or token not in _ON | _OFF:
                raise ValueError("Unconfirmed firewall profiles")
            result[current] = "ON" if token in _ON else "OFF"
        elif _STATE_NEAR.match(line):
            raise ValueError("Unconfirmed firewall profiles")
    if seen != set(PROFILE_IDS):
        raise ValueError("Unconfirmed firewall profiles")
    return validate_profile_map(result)
