"""Explicit before/after local aggregate evidence, without a sleep detector."""
from __future__ import annotations

from dataclasses import dataclass
from threading import Event
from typing import Callable

from . import connection_observation as co, net_device_codes as nd
from .i18n import t


@dataclass(frozen=True)
class ResumeSnapshot:
    interfaces: tuple[tuple[int, int, int], ...] | None = None
    profile: str = "unknown"
    devices: tuple[int, ...] | None = None


@dataclass(frozen=True)
class CaptureResult:
    owner: object
    snapshot: ResumeSnapshot | None


def valid_snapshot(value: object) -> bool:
    return (type(value) is ResumeSnapshot
            and co._valid_sample(co.Sample(value.interfaces, value.profile))
            and nd.valid_result(nd.NetDeviceCodes(value.devices)))


def has_evidence(value: object) -> bool:
    return valid_snapshot(value) and (
        value.interfaces is not None or value.profile != "unknown" or value.devices is not None)


def capture(*, owner: object, stop: Event,
            connection_reader: Callable[[], co.Sample] | None = None,
            device_reader: Callable[[], nd.NetDeviceCodes] | None = None) -> CaptureResult:
    """At most two existing local subprocesses in sequence; 5s each.
    Stop discards the result and prevents the second read if noticed in time.
    """
    if stop.is_set():
        return CaptureResult(owner, None)
    try:
        sample = (connection_reader or co.read_basic_sample)()
        if not co._valid_sample(sample):
            sample = co.Sample()
    except Exception:
        sample = co.Sample()
    if stop.is_set():
        return CaptureResult(owner, None)
    try:
        devices = (device_reader or nd.read_net_device_codes)()
        if not nd.valid_result(devices):
            devices = nd.NetDeviceCodes()
    except Exception:
        devices = nd.NetDeviceCodes()
    if stop.is_set():
        return CaptureResult(owner, None)
    # Drop signal fields even if an injected reader returned them.
    return CaptureResult(owner, ResumeSnapshot(sample.interfaces, sample.profile, devices.counts))


def _state(values: tuple | str | None, other: tuple | str | None) -> str:
    return t("resume.excluded" if values is None or other is None else
             "resume.same" if values == other else "resume.changed")


def display_lines(before: ResumeSnapshot, after: ResumeSnapshot | None = None) -> list[str]:
    if not has_evidence(before):
        return [t("resume.failed")]
    if after is not None and not valid_snapshot(after):
        after = ResumeSnapshot()
    out = [t("resume.baseline_ready")] if after is None else [t("resume.compared")]
    unavailable = t("resume.unavailable")
    for idx, name in enumerate(co._GROUPS):
        def group(s: ResumeSnapshot) -> str:
            row = s.interfaces[idx] if s.interfaces is not None else None
            return t("resume.interface_counts", up=row[0], down=row[1], unknown=row[2]) if row is not None else unavailable
        bv = before.interfaces[idx] if before.interfaces is not None else None
        if after is None:
            out.append(t("resume.baseline_row", label=t("observation." + name), before=group(before)))
        else:
            av = after.interfaces[idx] if after.interfaces is not None else None
            out.append(t("resume.comparison_row", label=t("observation." + name),
                         before=group(before), after=group(after), state=_state(bv, av)))
    def profile(s: ResumeSnapshot) -> str:
        return t("observation.profile." + s.profile)
    def device_counts(s: ResumeSnapshot) -> str:
        return t("resume.device_counts", total=s.devices[0], c0=s.devices[1], c10=s.devices[2],
                 c22=s.devices[3], c28=s.devices[4], c43=s.devices[5], other=s.devices[6],
                 unknown=s.devices[7]) if s.devices is not None else unavailable
    for key, getter, bv, av in (
        ("resume.profile_label", profile, before.profile if before.profile != "unknown" else None,
         after.profile if after is not None and after.profile != "unknown" else None),
        ("resume.devices_label", device_counts, before.devices, after.devices if after is not None else None),
    ):
        if after is None:
            out.append(t("resume.baseline_row", label=t(key), before=getter(before)))
        else:
            out.append(t("resume.comparison_row", label=t(key), before=getter(before),
                         after=getter(after), state=_state(bv, av)))
    out.append(t("resume.caution"))
    return out
