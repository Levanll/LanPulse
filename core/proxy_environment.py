"""Explicit Windows proxy environment presence, never values or other processes."""
from __future__ import annotations
from dataclasses import dataclass
from enum import Enum
import os
from queue import Empty, Queue
import sys
from threading import Lock, Thread
from .i18n import t

_NAMES = ("HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY")
_USER_KEY = "Environment"
_SYSTEM_KEY = r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"
_WAIT_SECONDS = 2.0
_SLOT = Lock()


class VariableState(Enum):
    UNSET = "unset"
    EMPTY = "empty"
    CONFIGURED = "configured"
    UNAVAILABLE = "unavailable"


_UNKNOWN = (VariableState.UNAVAILABLE,)*len(_NAMES)
_ABSENT = (VariableState.UNSET,)*len(_NAMES)


@dataclass(frozen=True)
class ProxyEnvironment:
    process: tuple[VariableState,...] = _UNKNOWN
    user: tuple[VariableState,...] = _UNKNOWN
    system: tuple[VariableState,...] = _UNKNOWN


def valid_result(value: object) -> bool:
    return (type(value) is ProxyEnvironment and all(
        type(row) is tuple and len(row)==len(_NAMES) and
        all(type(state) is VariableState for state in row)
        for row in (value.process,value.user,value.system)))


def _text_state(value: object) -> VariableState:
    if type(value) is not str:
        return VariableState.UNAVAILABLE
    return VariableState.CONFIGURED if value else VariableState.EMPTY


def _missing(exc: OSError) -> bool:
    return isinstance(exc,FileNotFoundError) or getattr(exc,"winerror",None)==2


def _process_states(environ) -> tuple[VariableState,...]:
    out=[]
    for name in _NAMES:
        try:
            value=environ.get(name)
            out.append(VariableState.UNSET if value is None else _text_state(value))
        except Exception:
            out.append(VariableState.UNAVAILABLE)
    return tuple(out)


def _registry_states(reg, root, path: str) -> tuple[VariableState,...]:
    try:
        handle=reg.OpenKey(root,path,0,reg.KEY_QUERY_VALUE)
    except OSError as exc:
        return _ABSENT if _missing(exc) else _UNKNOWN
    except Exception:
        return _UNKNOWN
    try:
        out=[]
        with handle as key:
            for name in _NAMES:
                try:
                    value,kind=reg.QueryValueEx(key,name)
                    state=(_text_state(value) if type(kind) is int and kind in (reg.REG_SZ,reg.REG_EXPAND_SZ)
                           else VariableState.UNAVAILABLE)
                except OSError as exc:
                    state=VariableState.UNSET if _missing(exc) else VariableState.UNAVAILABLE
                except Exception:
                    state=VariableState.UNAVAILABLE
                out.append(state)
        return tuple(out)
    except Exception:
        return _UNKNOWN


def _read_local() -> ProxyEnvironment:
    if sys.platform!="win32":
        return ProxyEnvironment()
    process=_process_states(os.environ)
    try:
        import winreg
    except ImportError:
        return ProxyEnvironment(process=process)
    return ProxyEnvironment(process,
        _registry_states(winreg,winreg.HKEY_CURRENT_USER,_USER_KEY),
        _registry_states(winreg,winreg.HKEY_LOCAL_MACHINE,_SYSTEM_KEY))


def read_proxy_environment() -> ProxyEnvironment:
    # Wait is bounded; a local registry read may outlive this wait.
    if sys.platform!="win32" or not _SLOT.acquire(blocking=False):
        return ProxyEnvironment()
    try:
        output=Queue(maxsize=1)
        def worker() -> None:
            result=ProxyEnvironment()
            try:
                observed=_read_local()
                if valid_result(observed):
                    result=observed
            except Exception:
                pass
            finally:
                _SLOT.release()
                output.put_nowait(result)
        Thread(target=worker,daemon=True,name="lanpulse-proxy-environment").start()
    except Exception:
        _SLOT.release()
        return ProxyEnvironment()
    try:
        return output.get(timeout=_WAIT_SECONDS)
    except Empty:
        return ProxyEnvironment()
    except Exception:
        return ProxyEnvironment()


def display_lines(result: ProxyEnvironment) -> list[str]:
    result=result if valid_result(result) else ProxyEnvironment()
    rows=[]
    for i,name in enumerate(_NAMES):
        rows.append(t("proxy_env.row",name=name,
            process=t("proxy_env.state."+result.process[i].value),
            user=t("proxy_env.state."+result.user[i].value),
            system=t("proxy_env.state."+result.system[i].value)))
    rows.append(t("proxy_env.caution"))
    return rows
