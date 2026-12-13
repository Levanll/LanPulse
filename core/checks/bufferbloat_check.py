"""检测单元：Bufferbloat（缓冲膨胀）评级。

现象：空闲时 ping 很快，但一下载东西延迟就飙到几百毫秒——打游戏卡、
视频会议卡顿。原因是路由器/光猫的缓冲区太大，队列积压。

这是"网速够快但体验差"的最常见原因，而传统测速完全测不出来
（测速只看带宽，不看延迟随负载的变化）。

测量方法：
  1. 空闲基线：无负载时 ping 若干次，取平均
  2. 负载中：启动下载（只读不落盘），同时 ping
  3. 差值 = 负载延迟 - 空闲延迟，据此评级
"""
from __future__ import annotations

import ssl
import threading
import time
import urllib.error
import urllib.request

from ..context import DiagnosticContext
from ..i18n import t
from ..models import CheckResult, Metric, Severity

#: 每组 ping 次数
PING_COUNT = 6
#: 单次 ping 超时（秒）
PING_TIMEOUT = 1.2
#: 负载持续时长（秒）
LOAD_SECONDS = 6.0
#: 沿用原来三个源合计的流量上限，跨源共用预算。
LOAD_MAX_BYTES = 24 * 1024 * 1024
#: 单源起速等待上限（秒）。源迟迟不给出首批字节时不能一直占着预算，
#: 否则一个被墙的域名就能吃掉整个负载阶段。
READY_TIMEOUT = 3.5
#: 负载阶段总预算（秒）。跨源共享：任何来源都从这里扣时间，
#: 用完即停止尝试，绝不能让"换源重试"把体检拖成几十秒。
TOTAL_LOAD_BUDGET = 14.0

#: 评级阈值（增量毫秒）。参考行业通用的 bufferbloat 分级。
GRADE_BOUNDS = (
    (30.0, "A"),    # 几乎无膨胀
    (60.0, "B"),
    (120.0, "C"),
    (250.0, "D"),
    (float("inf"), "F"),
)


def _ping_rtt(host: str, domain: str, timeout: float = PING_TIMEOUT) -> float | None:
    """用一次 DNS 查询的往返时间作为延迟样本。

    为什么不用 ICMP 或 TCP 握手（实测依据）：

    * ICMP：普通用户环境下常被防火墙拦截，且需要额外进程；
    * TCP 握手：实测样本在 0.3ms 与 26ms 之间剧烈跳动（标准差 8.6ms），
      因为握手可能命中本地代理或连接复用路径，反映的不是真实往返延迟。
      这种抖动比要测的缓冲膨胀本身还大，无法用于判断。

    DNS 查询同机实测标准差仅 2.1ms，且每次都是真实的请求-响应往返，
    能如实反映链路延迟随负载的变化。
    """
    from .dns_hijack_check import query_dns

    ips, ms = query_dns(host, domain, timeout=timeout)
    return ms if ips else None


def _sample_rtts(host: str, domain: str, count: int = PING_COUNT,
                 loader: _Loader | None = None) -> list[float]:
    out: list[float] = []
    for _ in range(count):
        if loader is not None:
            if not loader.is_alive():
                break
            before = loader.bytes_read
        rtt = _ping_rtt(host, domain)
        # 覆盖一个采样窗口。只接受在此期间确有数据流入的样本。
        time.sleep(0.08)
        if loader is not None and loader.bytes_read <= before:
            continue
        if rtt is not None:
            out.append(rtt)
    return out


class _Loader(threading.Thread):
    """后台下载线程：制造排队但只读不落盘。"""

    #: 单轮负载最多重连多少次。
    #: 为什么必须封顶：Captive Portal / 错误页会以 HTTP 200 返回 2KB 左右的内容，
    #: read1 立刻读到 EOF → 外层 while 立刻重连。6 秒预算内可以发出上百次请求，
    #: 既是明显的异常流量，也让"负载样本"失去意义。
    MAX_REQUESTS = 8

    def __init__(self, url: str, seconds: float, limit: int) -> None:
        super().__init__(daemon=True)
        self.url = url
        self.seconds = seconds
        self.limit = limit
        self.ready = threading.Event()
        self.bytes_read = 0
        self.error = ""
        self._stop_event = threading.Event()

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        deadline = time.perf_counter() + self.seconds
        requests = 0
        try:
            req = urllib.request.Request(
                self.url, headers={"User-Agent": "LanPulse/1.1"}
            )
            while not self._stop_event.is_set() and time.perf_counter() < deadline:
                if requests >= self.MAX_REQUESTS:
                    return
                requests += 1
                start_bytes = self.bytes_read
                # 超时不能写死 2 秒：预算只剩 0.3 秒时还等 2 秒，
                # 线程会拖过整个负载窗口，采样随之失效。
                wait = min(2.0, max(0.2, deadline - time.perf_counter()))
                with urllib.request.urlopen(req, timeout=wait) as resp:
                    while not self._stop_event.is_set() and time.perf_counter() < deadline:
                        chunk = resp.read1(min(65536, self.limit - self.bytes_read))
                        if not chunk:
                            break
                        self.bytes_read += len(chunk)
                        if self.bytes_read >= MIN_LOAD_BYTES:
                            self.ready.set()
                        if self.bytes_read >= self.limit:
                            return
                if self.bytes_read == start_bytes:
                    return
        except (urllib.error.URLError, ssl.SSLError, OSError, ValueError) as exc:
            self.error = f"{type(exc).__name__}: {exc}"
        finally:
            self.ready.set()


# 只读不落盘。优先使用 HTTPS，禁止以无负载的空闲样本评级。
#
# 为什么要按区域给不同候选：
# 国内到 Cloudflare / 境外 CDN 的路径常年抖动（实测经常整段 20-40% 丢包），
# 单源失败会让整项误报 SKIP。CN 剖面下先用国内多 CA 镜像（华为云用
# GlobalSign、清华 TUNA 用 Let's Encrypt、腾讯 dldir1 用 DigiCert），
# 任一条可用即可测出真实排队延迟；Cloudflare 仍留在末位兜底跨境场景。
#
# 证书校验一律保持标准 HTTPS 验证：关闭校验等于让中间人决定测量结果。
CN_LOAD_URLS = (
    "https://mirrors.huaweicloud.com/ubuntu/dists/noble/universe/binary-amd64/Packages.gz",
    "https://mirrors.tuna.tsinghua.edu.cn/ubuntu/dists/noble/universe/binary-amd64/Packages.gz",
    "https://dldir1.qq.com/weixin/Windows/WeChatSetup.exe",
    "https://speed.cloudflare.com/__down?bytes=20000000",
)

# 非 CN 区域的默认顺序：Cloudflare anycast 就近，国内镜像反而跨洋。
LOAD_URLS = (
    "https://speed.cloudflare.com/__down?bytes=20000000",
    "https://mirrors.huaweicloud.com/ubuntu/dists/noble/universe/binary-amd64/Packages.gz",
    "https://dldir1.qq.com/weixin/Windows/WeChatSetup.exe",
)


def _load_urls(profile) -> tuple[str, ...]:
    """按区域剖面挑选负载源顺序。

    保持 LOAD_URLS 这个模块常量名不变：外部脚本与非 CN 剖面仍按它取候选，
    区域差异只通过这一个入口体现。
    """
    return CN_LOAD_URLS if getattr(profile, "key", "") == "cn" else LOAD_URLS

#: 负载至少要读到的字节数。低于这个量说明下载没真跑起来，
#: 此时测得的"低延迟"毫无意义，必须报 SKIP 而不是给评级。
MIN_LOAD_BYTES = 512 * 1024


def _grade_key(delta: float) -> str:
    for bound, letter in GRADE_BOUNDS:
        if delta < bound:
            return letter
    return "F"


class BufferbloatCheck:
    check_id = "bufferbloat"
    title = "check.bufferbloat.title"
    category = "check.bufferbloat.category"

    def run(self, ctx: DiagnosticContext) -> CheckResult:
        if not ctx.allow_probe:
            return CheckResult(
                check_id=self.check_id, title=self.title, category=self.category,
                severity=Severity.SKIP,
                summary=t("check.bufferbloat.summary_skipped"),
                summary_key="check.bufferbloat.summary_skipped",
            )

        # 延迟测量目标：用区域剖面里的 ping 目标（TCP 53 端口不一定开放，
        # 所以改用能连通的公共 DNS 的 53 端口）
        profile = ctx.profile
        targets = [ip for ip, _ in profile.ping_targets[:2]]
        target = targets[0] if targets else "1.1.1.1"

        # ---- 1. 空闲基线 ----
        domain = profile.resolve_domains[0]
        # 首个目标可能禁 UDP:53（部分公共 DNS 屏蔽明文查询）。逐个回退，
        # 不要在第一个目标无应答时就整项 SKIP——那会把可用环境误判成不可测。
        idle: list[float] = []
        for candidate in (targets or ["1.1.1.1"]):
            idle = _sample_rtts(candidate, domain)
            if len(idle) >= 2:
                target = candidate
                break
        if len(idle) < 2:
            return CheckResult(
                check_id=self.check_id, title=self.title, category=self.category,
                severity=Severity.SKIP,
                summary=f"无法测量到 {target} 的延迟，跳过缓冲膨胀测试",
                summary_key="check.bufferbloat.summary_unmeasurable",
                detail="目标未返回足够的 DNS 响应。这是环境限制，不代表网络有问题。",
            )
        idle_avg = sum(idle) / len(idle)

        # ---- 2. 负载下测量 ----
        # 依次尝试各负载源：任一能真跑起来即可。
        # 全部失败时必须报 SKIP——没有负载就测不出队列积压，
        # 那样得到的"A 级"是虚假结论，比不测更糟。
        loaded: list[float] = []
        loader: _Loader | None = None
        used_url = ""
        tried_urls = []
        remaining = LOAD_MAX_BYTES
        # 预算与逐源错误都只在这里记账：SKIP 时要把"试过谁、为什么失败"
        # 原样交出去，否则用户只看到"不可用"，无从判断是环境限制还是源失效。
        load_deadline = time.perf_counter() + TOTAL_LOAD_BUDGET
        load_errors: dict[str, str] = {}
        for url in _load_urls(profile):
            budget_left = load_deadline - time.perf_counter()
            if budget_left < 1.5:
                break
            if remaining < MIN_LOAD_BYTES:
                break
            tried_urls.append(url)
            trial = _Loader(url, min(LOAD_SECONDS, budget_left), remaining)
            trial.start()
            samples = []
            try:
                if (trial.ready.wait(timeout=min(READY_TIMEOUT, budget_left))
                        and trial.bytes_read >= MIN_LOAD_BYTES):
                    samples = _sample_rtts(target, domain, count=3, loader=trial)
            finally:
                trial.stop()
                trial.join(timeout=2.5)
            if trial.error:
                load_errors[url] = trial.error
            if trial.is_alive():
                break  # 旧连接未退出时不能启动第二个负载
            remaining -= trial.bytes_read
            if len(samples) >= 2:
                loader = trial
                loaded = samples
                used_url = url
                break

        if loader is None or not loaded:
            return CheckResult(
                check_id=self.check_id, title=self.title, category=self.category,
                severity=Severity.SKIP,
                summary="无法产生有效下载负载，本次不给出缓冲膨胀评级",
                summary_key="check.bufferbloat.summary_no_load",
                detail=(
                    "缓冲膨胀必须在真实下载负载下才能测出。\n"
                    "下载流量不足，或有效延迟样本未与负载重叠。\n"
                    "这不是网络故障，只是该测试在当前环境不可用——\n"
                    "为避免给出虚假的「A 级」，本项标记为跳过。"
                ),
                evidence={"tried_urls": tried_urls, "load_errors": load_errors},
            )

        loaded_avg = sum(loaded) / len(loaded)
        delta = max(0.0, loaded_avg - idle_avg)
        letter = _grade_key(delta)

        metrics = [
            Metric("metric.bufferbloat_idle", f"{idle_avg:.0f}ms",
                   f"{len(idle)} 次采样", ok=True),
            Metric("metric.bufferbloat_loaded", f"{loaded_avg:.0f}ms",
                   f"{len(loaded)} 次采样"),
            Metric("metric.bufferbloat_delta", f"+{delta:.0f}ms",
                   f"{letter} 级", ok=delta < 60),
            Metric("metric.bufferbloat_grade", letter,
                   "A 最好 / F 最差", ok=letter in ("A", "B")),
        ]

        if letter in ("A", "B"):
            severity = Severity.OK
            summary = f"缓冲膨胀轻微（{letter} 级）：空闲 {idle_avg:.0f}ms → 负载 {loaded_avg:.0f}ms"
            advice: list[str] = []
        elif letter == "C":
            severity = Severity.INFO
            summary = f"缓冲膨胀中等（C 级）：延迟增加 {delta:.0f}ms"
            advice = ["下载时延迟升高属常见现象；若影响视频会议可考虑限制并发下载"]
        else:
            severity = Severity.WARN
            summary = (f"缓冲膨胀严重（{letter} 级）：空闲 {idle_avg:.0f}ms "
                       f"→ 负载 {loaded_avg:.0f}ms（+{delta:.0f}ms）")
            advice = [
                "这是「网速够快但游戏/视频卡顿」的典型原因",
                "在路由器上启用 SQM / QoS（智能队列）通常能显著改善",
                "或降低上行带宽占用：限制后台上传与云盘同步",
            ]

        detail = (
            f"• 测量目标：{target}（DNS 查询往返）\n"
            f"• 空闲基线：{idle_avg:.0f}ms\n"
            f"• 负载期间：{loaded_avg:.0f}ms\n"
            f"• 增量：+{delta:.0f}ms → {letter} 级\n"
            f"• 负载源：{used_url}\n"
            f"• 负载读取：{loader.bytes_read / 1024 / 1024:.1f} MiB（只读不落盘）"
        )

        return CheckResult(
            check_id=self.check_id,
            title=self.title,
            category=self.category,
            severity=severity,
            summary=summary,
            detail=detail,
            metrics=metrics,
            advice=advice,
            action_ids=[],  # 下载时延不能直接证明本机 TCP 参数异常
            evidence={
                "target": target,
                "idle_samples_ms": [round(x, 1) for x in idle],
                "loaded_samples_ms": [round(x, 1) for x in loaded],
                "idle_avg_ms": round(idle_avg, 1),
                "loaded_avg_ms": round(loaded_avg, 1),
                "delta_ms": round(delta, 1),
                "grade": letter,
                "load_bytes": loader.bytes_read,
                "load_url": used_url,
                "load_error": loader.error,
            },
        )


__all__ = [
    "BufferbloatCheck", "_grade_key", "GRADE_BOUNDS",
    "CN_LOAD_URLS", "LOAD_URLS", "_load_urls",
    "READY_TIMEOUT", "TOTAL_LOAD_BUDGET",
]
