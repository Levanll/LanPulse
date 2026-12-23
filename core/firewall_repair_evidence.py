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
