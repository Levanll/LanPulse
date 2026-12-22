"""纯逻辑单元测试。

只测“不碰系统状态”的部分：模型派生、hosts 解析、备份存储、报告渲染。
凡是会修改网络配置的路径都不在此测试——它们在真实环境用 dry-run 验证，
测试里绝不调用 apply 类方法。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.models import (  # noqa: E402
    ActionResult, ActionState, CheckResult, DiagnosticReport, Metric, Severity,
)


# --------------------------------------------------------------------------- #
# 模型
# --------------------------------------------------------------------------- #
class TestSeverity:
    def test_ordering(self):
        assert Severity.CRITICAL.rank > Severity.WARN.rank > Severity.OK.rank
        assert Severity.SKIP.rank < Severity.OK.rank

    def test_worst(self):
        assert Severity.worst([Severity.OK, Severity.WARN]) is Severity.WARN
        assert Severity.worst([Severity.OK, Severity.CRITICAL, Severity.WARN]) is Severity.CRITICAL
        assert Severity.worst([]) is Severity.SKIP

    def test_worst_ignores_skip_when_others_present(self):
        assert Severity.worst([Severity.SKIP, Severity.INFO]) is Severity.INFO


class TestDiagnosticReport:
    def _mk(self, severities):
        rep = DiagnosticReport(host="TEST", os_name="Windows")
        for i, s in enumerate(severities):
            rep.results.append(CheckResult(
                check_id=f"c{i}", title=f"item{i}", category="test",
                severity=s, summary="sum",
            ))
        return rep

    def test_overall_and_score(self):
        rep = self._mk([Severity.OK, Severity.OK, Severity.OK])
        assert rep.overall is Severity.OK
        assert rep.score == 100

    def test_score_drops_with_problems(self):
        rep = self._mk([Severity.OK, Severity.CRITICAL])
        assert rep.overall is Severity.CRITICAL
        assert rep.score < 60

    def test_problems_excludes_ok_and_skip_including_unverified_firewall(self):
        rep = self._mk([Severity.OK, Severity.SKIP, Severity.WARN, Severity.CRITICAL])
        ids = [r.check_id for r in rep.problems()]
        assert ids == ["c2", "c3"]
        from core.checks.firewall_check import FirewallCheck

        class Context:
            def __init__(self, text, code=0, elevated=False):
                self.text = text
                self.code = code
                self.elevated = elevated

            def cmd(self, argv, timeout):
                assert argv == ("netsh", "advfirewall", "show", "allprofiles")
                assert timeout == 20
                return self.code, self.text

        for states, severity, expected_actions, summary in (
            ((None, None, "OFF"), Severity.INFO, [], "summary_partial_observed_off"),
            ((None, "ON", None), Severity.SKIP, [], "summary_partial_without_off"),
            (("UNRECOGNIZED", None, None), Severity.SKIP, [], "summary_no_state"),
            (("启用", "打开", "ON"), Severity.OK, [], "summary_ok"),
            (("关闭", "OFF", "Disabled"), Severity.WARN,
             ["firewall.ensure_enabled"], "summary_all_off"),
            (("Enabled", "ON", "关闭"), Severity.INFO, [], "summary_part_off"),
        ):
            output = "".join(f"{name} Profile Settings:\nState : {value}\n"
                             for name, value in zip(("Domain", "Private", "Public"), states)
                             if value is not None)
            result = FirewallCheck().run(Context(output))
            assert result.severity is severity
            assert result.action_ids == expected_actions
            assert result.summary_key == f"check.firewall.{summary}"
            assert DiagnosticReport(results=[result]).problems() == (
                [result] if severity is Severity.WARN else [])

        baseline = "Domain Profile Settings:\nState : OFF\nPrivate Profile Settings:\nState : OFF\n"
        for before, after, repeated_heading in (
            ("ON", "OFF", ""), ("OFF", "ON", "Public Profile Settings:\n"),
            ("OFF", "UNKNOWN", ""), ("UNKNOWN", "OFF", ""),
        ):
            output = baseline + f"Public Profile Settings:\nState : {before}\n"
            output += repeated_heading + f"State : {after}\nState : OFF\n"
            result = FirewallCheck().run(Context(output))
            assert result.severity is Severity.INFO
            assert result.action_ids == []
            assert result.evidence["unverified_profile_count"] == 1
            assert result.evidence["profiles"]["public"]["state_conflict"] == "true"
            assert result.evidence["profiles"]["public"]["state"] == before
        duplicate = baseline + "Public Profile Settings:\nState : OFF\nState : Disabled\n"
        result = FirewallCheck().run(Context(duplicate))
        assert result.evidence["unverified_profile_count"] == 0
        assert result.action_ids == ["firewall.ensure_enabled"]

        from core.i18n import get_language, set_language

        previous = get_language()
        try:
            for lang in ("en", "zh"):
                set_language(lang)
                outcomes = {}
                for code, output, suffix in (
                    (-1, "[超时] 模拟超时", "timeout"),
                    (-2, "[无法执行] Access is denied", "unavailable"),
                    (5, "", "failed"),
                    (1, "Error: insufficient memory", "failed"),
                    (0, duplicate + "Error: system error", "failed"),
                    (0, "   ", "empty"),
                    (0, "Unexpected formatted text", "unparsed"),
                    (5, "Error: Access is denied.", "denied"),
                    (1, "The requested operation requires elevation (Run as administrator).", "denied"),
                    (0, "错误：拒绝访问。", "denied"),
                ):
                    for elevated in (False, True):
                        skipped = FirewallCheck().run(Context(output, code, elevated))
                        assert skipped.severity is Severity.SKIP
                        assert skipped.summary_key == f"check.firewall.summary_{suffix}"
                        assert "⟦" not in skipped.summary
                        assert skipped.evidence["returncode"] == code
                        assert skipped.action_ids == [] and skipped.advice == []
                        assert DiagnosticReport(results=[skipped]).problems() == []
                        control = self._mk([Severity.OK])
                        score = control.score
                        control.results.append(skipped)
                        assert control.score == score
                        outcomes.setdefault(suffix, skipped.summary)
                assert len(set(outcomes.values())) == len(outcomes)
        finally:
            set_language(previous)

    def test_skip_not_graded_in_score_and_displayed_coverage(self):
        only_ok = self._mk([Severity.OK])
        with_skip = self._mk([Severity.OK, Severity.SKIP])
        assert only_ok.score == with_skip.score
        _assert_dashboard_coverage()
        _assert_status_score_coverage()

    def test_serialization_roundtrip(self):
        rep = self._mk([Severity.WARN])
        rep.results[0].metrics.append(Metric("m", "v", "n", False))
        data = json.loads(rep.to_json())
        assert data["overall"] == "warn"
        assert data["results"][0]["severity"] == "warn"
        assert data["results"][0]["metrics"][0]["name"] == "m"
        restored = CheckResult.from_dict(data["results"][0])
        assert restored.severity is Severity.WARN
        assert restored.metrics[0].ok is False
        from core.checkup_comparison import CheckupComparison, ScopeMismatch, compare_checkups

        scope = ("full", False, "auto", 1.0, "tw")
        def check(cid, severity, error=""):
            return CheckResult(check_id=cid, title=cid, category="synthetic",
                               severity=severity, error=error)

        before = DiagnosticReport(checkup_scope=scope, results=[
            check("adapter", Severity.WARN), check("ip", Severity.OK), check("gateway", Severity.INFO),
            check("dns_server", Severity.SKIP), check("dns_resolve", Severity.WARN, "synthetic error"),
            check("hosts", Severity.OK), check("hosts", Severity.WARN), check("proxy", Severity.INFO),
        ])
        after = DiagnosticReport(checkup_scope=scope, results=[
            check("adapter", Severity.OK), check("ip", Severity.WARN), check("gateway", Severity.INFO),
            check("dns_server", Severity.OK), check("dns_resolve", Severity.OK), check("hosts", Severity.OK),
            check("tcp", Severity.OK),
        ])
        comparison = compare_checkups(before, after)
        assert (comparison.lower, comparison.higher, comparison.same, comparison.excluded) == (1, 1, 1, 5)
        assert len(comparison.rows) == 8 and comparison.unknown_records == 0
        assert "checkup_scope" not in json.loads(before.to_json())
        mismatch = ScopeMismatch
        for other, reasons in (
            (None, (mismatch.MISSING_SCOPE,)),
            (("web", False, "auto", 1.0, "tw"), (mismatch.SCENARIO,)),
            (("full", True, "auto", 1.0, "tw"), (mismatch.PROBE_PERMISSION,)),
            (("full", False, "hk", 1.0, "hk"), (mismatch.REGION_SETTING, mismatch.EFFECTIVE_REGION)),
            (("full", False, "auto", 1.2, "tw"), (mismatch.TIMEOUT,)),
            (("full", False, "auto", 1.0, "hk"), (mismatch.EFFECTIVE_REGION,)),
        ):
            after.checkup_scope = other
            assert compare_checkups(before, after) == CheckupComparison(False, mismatches=reasons)
        after.checkup_scope = scope
        after.elevated = not before.elevated
        assert compare_checkups(before, after) == CheckupComparison(False, mismatches=(mismatch.PRIVILEGES,))
        after.checkup_scope = ("web", True, "hk", 1.2, "hk")
        assert compare_checkups(before, after).mismatches == (
            mismatch.SCENARIO, mismatch.PROBE_PERMISSION, mismatch.REGION_SETTING,
            mismatch.TIMEOUT, mismatch.EFFECTIVE_REGION, mismatch.PRIVILEGES,
        )
        after.checkup_scope = None
        assert compare_checkups(before, after).mismatches == (mismatch.MISSING_SCOPE, mismatch.PRIVILEGES)
        assert compare_checkups(after, before).mismatches == (mismatch.MISSING_SCOPE, mismatch.PRIVILEGES)
        assert compare_checkups(DiagnosticReport(), DiagnosticReport()).mismatches == (mismatch.MISSING_SCOPE,)
        assert compare_checkups(before, DiagnosticReport(checkup_scope=scope)).excluded == 7

    def test_empty_report_safe(self):
        rep = DiagnosticReport()
        assert rep.overall is Severity.SKIP
        assert rep.score == 0
        assert rep.problems() == []


class TestActionResult:
    def test_defaults(self):
        r = ActionResult(action_id="dns.flush_cache")
        assert r.state is ActionState.PENDING
        assert r.to_dict()["state"] == "pending"


# --------------------------------------------------------------------------- #
# HOSTS 解析（核心安全逻辑：清理动作完全依赖它判定删哪几行）
# --------------------------------------------------------------------------- #
class TestHostsParsing:
    @pytest.fixture
    def parse(self):
        from core.checks.hosts_check import parse_hosts

        return parse_hosts

    def test_ignores_comments_and_blanks(self, parse):
        text = "# comment\n\n   \n127.0.0.1 localhost\n"
        a = parse(text)
        assert a.total_lines == 4
        assert len(a.entries) == 1

    def test_detects_blocked(self, parse):
        text = "0.0.0.0 ads.example.com\n127.0.0.1 localhost\n"
        a = parse(text)
        assert len(a.blocked) >= 1
        assert a.entries[1].ip == "127.0.0.1"

    def test_localhost_not_blocked(self, parse):
        text = "127.0.0.1 localhost\n::1 localhost\n"
        a = parse(text)
        assert len(a.blocked) == 0

    def test_detects_hijack_of_critical_domain(self, parse):
        text = "6.6.6.6 www.baidu.com\n"
        a = parse(text)
        assert len(a.hijacked) == 1

    def test_normal_mapping_not_flagged(self, parse):
        text = "192.168.1.10 nas.local\n"
        a = parse(text)
        assert len(a.blocked) == 0
        assert len(a.suspicious) == 0

    def test_inline_comment_stripped(self, parse):
        text = "0.0.0.0 tracker.com  # blocked\n"
        a = parse(text)
        assert a.entries[0].hostnames == ["tracker.com"]

    def test_empty_input(self, parse):
        a = parse("")
        assert a.total_lines == 0
        assert len(a.entries) == 0


# --------------------------------------------------------------------------- #
# 备份存储（这是回滚能力的唯一依赖，必须严格测）
# --------------------------------------------------------------------------- #
class TestBackupStore:
    @pytest.fixture
    def store(self, tmp_path):
        from core.backup import BackupStore

        return BackupStore(root=str(tmp_path))

    def test_begin_creates_dirs(self, store):
        s = store.begin(kind="test")
        assert os.path.isdir(s.path)
        for sub in ("files", "reg", "state"):
            assert os.path.isdir(os.path.join(s.path, sub))

    def test_capture_file_writes_hash(self, store, tmp_path):
        src = tmp_path / "hosts.txt"
        src.write_text("127.0.0.1 localhost\n", encoding="utf-8")
        s = store.begin(kind="test")
        item = store.capture_file(s, str(src), key="hosts", label="HOSTS")
        assert item.payload["size"] > 0
        assert len(item.payload["sha256"]) == 64
        assert os.path.isfile(os.path.join(s.path, item.file_name))

    def test_capture_missing_file_raises(self, store, tmp_path):
        s = store.begin(kind="test")
        with pytest.raises(FileNotFoundError):
            store.capture_file(s, str(tmp_path / "nope"), key="x", label="x")

    def test_capture_state_roundtrip(self, store):
        s = store.begin(kind="test")
        store.capture_state(s, key="dns:1", kind="dns", label="DNS",
                            payload={"servers": ["1.1.1.1"], "was_dhcp": False})
        loaded = store.load(s.session_id)
        assert loaded.items[0].payload["servers"] == ["1.1.1.1"]

    def test_list_sessions_sorted_desc(self, store, monkeypatch):
        a = store.begin(kind="A")
        b = store.begin(kind="B")
        b.created_at = a.created_at + 10
        store.save(b)
        sessions = store.list_sessions()
        assert [x.session_id for x in sessions][0] == b.session_id
        _assert_rollback_confirmation_distinguishes_same_second_sessions(monkeypatch)

    def test_corrupt_manifest_skipped_not_crash(self, store):
        s = store.begin(kind="broken")
        store.save(s)
        Path(os.path.join(s.path, "manifest.json")).write_text("{broken", encoding="utf-8")
        assert store.list_sessions() == []

    def test_mark_restored(self, store):
        s = store.begin(kind="test")
        store.save(s)
        store.mark_restored(s)
        assert store.load(s.session_id).restored_at is not None

    def test_prune_keeps_newest(self, store):
        for i in range(5):
            s = store.begin(kind=f"k{i}")
            s.created_at = 1000 + i
            store.save(s)
        removed = store.prune(keep=2)
        assert len(removed) == 3
        assert len(store.list_sessions()) == 2

    # ---- 回归测试：key 中的冒号在 Windows 上会被当成 NTFS 交替数据流 ----
    def test_colon_in_key_does_not_create_ads(self, store, tmp_path):
        """真机缺陷复现：'reg:tcpip.reg' 会变成文件 'reg' 的隐藏流。

        症状极隐蔽：os.path.isfile 返回 True、getsize 也对，但目录里只看到
        一个 0 字节的 'reg'，reg.exe 导入时报"访问注册表时出错"，
        回滚在"备份看起来成功"的情况下彻底失效。
        """
        s = store.begin(kind="test")
        item = store.capture_state(
            s, key="dns:{38AEE8CA-0A51-49DA-9558-01E2D8846CFA}",
            kind="dns", label="DNS", payload={"servers": ["1.1.1.1"]},
        )
        name = os.path.basename(item.file_name)
        assert ":" not in name, f"文件名含冒号，会产生 ADS: {name}"
        full = os.path.join(s.path, item.file_name)
        assert os.path.isfile(full)
        # 内容必须落在普通文件里，而不是长度为 0 的空壳
        assert os.path.getsize(full) > 0, "备份文件为 0 字节，内容可能进了 ADS"

    def test_all_written_files_are_real_files(self, store, tmp_path):
        src = tmp_path / "hosts.txt"
        src.write_text("127.0.0.1 localhost\n", encoding="utf-8")
        s = store.begin(kind="test")
        store.capture_file(s, str(src), key="hosts", label="HOSTS")
        store.capture_state(s, key="tcp:autotuning", kind="tcp", label="TCP",
                            payload={"level": "normal"})
        store.capture_state(s, key="mtu:{GUID}", kind="mtu", label="MTU",
                            payload={"mtu": 1500})
        # 遍历备份目录下所有普通文件，确认没有 0 字节的文件名（即 ADS 空壳）
        for sub in ("files", "state"):
            d = os.path.join(s.path, sub)
            for name in os.listdir(d):
                full = os.path.join(d, name)
                assert os.path.isfile(full)
                assert os.path.getsize(full) > 0, f"{sub}/{name} 为空"
                assert ":" not in name


class TestSafeName:
    def test_strips_colon(self):
        from core.backup import safe_name

        assert safe_name("reg:tcpip") == "reg_tcpip"
        assert ":" not in safe_name("dns:{GUID}")

    def test_strips_path_separators(self):
        from core.backup import safe_name

        for bad in ("a/b", "a\\b", 'a*b', 'a?b', 'a"b', "a<b", "a>b", "a|b"):
            assert "/" not in safe_name(bad)
            assert "\\" not in safe_name(bad)

    def test_reserved_device_names(self):
        from core.backup import safe_name

        for name in ("CON", "PRN", "NUL", "COM1", "LPT9"):
            assert safe_name(name).upper().split(".")[0] not in {
                "CON", "PRN", "AUX", "NUL"
            }, name

    def test_empty_falls_back(self):
        from core.backup import safe_name

        assert safe_name("") == "item"
        assert safe_name("   ") == "item"

    def test_normal_key_unchanged(self):
        from core.backup import safe_name

        assert safe_name("hosts") == "hosts"
        assert safe_name("tcp-autotuning") == "tcp-autotuning"


# --------------------------------------------------------------------------- #
# 报告渲染（转义是真实风险：hosts 内容不可信）
# --------------------------------------------------------------------------- #
class TestReportEscape:
    def test_html_escapes_untrusted_hosts_content(self, tmp_path, monkeypatch):
        from app.report import ReportExporter

        rep = DiagnosticReport(host="PC", os_name="Win", elevated=True)
        rep.results.append(CheckResult(
            check_id="hosts", title="HOSTS", category="parse", severity=Severity.WARN,
            summary="suspicious", evidence={"line": "<script>alert(1)</script>"},
        ))
        out = ReportExporter(out_dir=str(tmp_path)).export_html(
            rep, os.path.join(str(tmp_path), "r.html")
        )
        html = Path(out).read_text(encoding="utf-8")
        assert "<script>alert(1)</script>" not in html
        assert "&lt;script&gt;" in html

        exporter = ReportExporter(out_dir=str(tmp_path))
        skipped = CheckResult(check_id="lab-skip", title="Skipped", category="Lab",
                              severity=Severity.SKIP, error="mock timeout")
        for tag, results, evaluated, score in [
            ("none", [], 0, 0),
            ("failed", [skipped], 0, 0),
            ("partial", [rep.results[0], skipped], 1, 82),
            ("full", rep.results, 1, 82),
        ]:
            report = DiagnosticReport(results=results)
            html_out = exporter.export_html(report, str(tmp_path / f"{tag}.html"))
            text_out = exporter.export_text(report, str(tmp_path / f"{tag}.txt"))
            json_out = exporter.export_json(report, str(tmp_path / f"{tag}.json"))
            coverage = f"已评估 {evaluated} 项 · 未评估 {len(results) - evaluated} 项"
            for path in (html_out, text_out):
                body = Path(path).read_text(encoding="utf-8")
                assert coverage in body
                assert ("暂无健康分" in body) == (not evaluated)
                assert ("仅基于已评估检查项" in body) == (bool(evaluated) and len(results) > evaluated)
            assert f'<div class="score">{score if evaluated else "—"}' in Path(html_out).read_text(encoding="utf-8")
            assert json.loads(Path(json_out).read_text(encoding="utf-8")) == report.to_dict()

        from app import report as report_module
        from time import gmtime, strftime
        from types import SimpleNamespace

        snapshot = DiagnosticReport(host="synthetic", started_at=1704067170, finished_at=1704067200)
        original_json = snapshot.to_json(indent=2)
        output = {}
        monkeypatch.setattr(report_module, "time", SimpleNamespace(
            time=lambda: 1704153600, localtime=gmtime, strftime=strftime,
        ))
        monkeypatch.setattr(exporter, "_resolve", lambda ext, _path: ext)
        monkeypatch.setattr(report_module.pw, "atomic_write", output.__setitem__)
        for fmt in ("html", "text", "json"):
            exporter.export(snapshot, fmt)
        for fmt in ("html", "txt"):
            assert "2024-01-01 00:00:00" in output[fmt]
            assert "2024-01-02 00:00:00" in output[fmt]
            assert "本报告记录体检期间观察到的结果，不代表导出时的网络状态。" in output[fmt]
            assert "报告内容是导出时刻的状态快照" not in output[fmt]
        assert output["json"] == original_json == snapshot.to_json(indent=2)

        self._assert_failed_checks_reported_separately(exporter, monkeypatch)
        self._assert_human_metric_labels_preserve_raw_fields(tmp_path, monkeypatch)
        self._assert_default_report_paths_do_not_overwrite(monkeypatch)

    def _assert_failed_checks_reported_separately(self, exporter, monkeypatch):
        from types import SimpleNamespace

        from app import report as export_module
        from core import registry

        def raise_synthetic(_context):
            raise RuntimeError("fixture check did not complete")

        synthetic_ok = CheckResult(
            check_id="fixture-ok", title="Evaluated sample", category="Fixture", severity=Severity.OK,
        )
        wall_steps = iter((100, 90, 90, 135))
        monotonic_steps = iter((1_000_000_000, 1_125_500_000, 2_000_000_000, 2_019_900_000))
        with monkeypatch.context() as clock:
            clock.setattr(registry, "time", SimpleNamespace(
                time=lambda: next(wall_steps), monotonic_ns=lambda: next(monotonic_steps),
            ))
            failed = registry.run_check(SimpleNamespace(
                check_id="fixture-failed", title="Failed sample", category="Fixture", run=raise_synthetic,
            ), None)
            ok = registry.run_check(SimpleNamespace(
                check_id="fixture-ok", title="Evaluated sample", category="Fixture",
                run=lambda _context: synthetic_ok,
            ), None)
            assert failed.duration_ms == 125 and type(failed.duration_ms) is int
            assert ok is synthetic_ok and ok.duration_ms == 19 and type(ok.duration_ms) is int
            assert next(wall_steps) == 100
        assert failed.severity is Severity.SKIP and failed.failed
        assert "RuntimeError: fixture check did not complete" in failed.error
        results = [
            failed,
            CheckResult(check_id="fixture-skipped", title="Skipped sample", category="Fixture",
                        severity=Severity.SKIP),
            ok,
            CheckResult(check_id="fixture-ungraded", title="Unavailable sample", category="Fixture",
                        severity=Severity.WARN, error="fixture grade unavailable"),
        ]
        report = DiagnosticReport(results=results)
        original = report.to_json(indent=2)
        out = {}
        monkeypatch.setattr(export_module.pw, "atomic_write", out.__setitem__)
        for fmt in ("html", "text", "json"):
            exporter.export(report, fmt)

        html_body, text_body = out["html"], out["txt"]
        assert "fixture-failed · 125 ms" in html_body and "fixture-ok · 19 ms" in html_body
        assert "已评估 1 项 · 未评估 3 项" in html_body and "已评估 1 项 · 未评估 3 项" in text_body
        assert "100 / 100（仅基于已评估检查项）" in text_body
        assert "<b>1</b><span>跳过</span>" in html_body
        assert "<b>2</b><span>执行失败</span>" in html_body
        assert "<b>0</b><span>异常</span>" in html_body
        assert "异常 0 | 严重 0 | 跳过 1 | 执行失败 2" in text_body
        assert "[1] 执行失败 | Failed sample" in text_body
        assert "[2] 跳过 | Skipped sample" in text_body
        assert "[4] 执行失败 | Unavailable sample" in text_body
        assert '执行失败</span>' in html_body and "fixture check did not complete" in html_body
        assert "fixture check did not complete" in text_body
        assert out["json"] == original == report.to_json(indent=2)

    def _assert_default_report_paths_do_not_overwrite(self, monkeypatch):
        import ntpath
        import time
        from types import SimpleNamespace
        from app import report as mod

        folder = r"C:\Synthetic\Reports"
        stem = ntpath.join(folder, "LanPulse报告_20260101_120000")
        occupied = {stem + "_2.html": "existing two", stem + "_3.html": "existing three"}
        output = dict(occupied)
        mkdir = []
        checked = []

        def exists(path):
            checked.append(path)
            return path in output

        fake_path = SimpleNamespace(abspath=ntpath.abspath, expanduser=ntpath.expanduser,
                                    dirname=ntpath.dirname, join=ntpath.join, lexists=exists)
        epoch = 1767268800
        with monkeypatch.context() as patch:
            patch.setattr(mod, "os", SimpleNamespace(path=fake_path,
                                                     makedirs=lambda path, exist_ok: mkdir.append((path, exist_ok))))
            patch.setattr(mod, "time", SimpleNamespace(
                time=lambda: epoch, localtime=time.gmtime,
                strftime=lambda fmt, *args: time.strftime(fmt, *(args or (time.gmtime(epoch),))),
            ))
            patch.setattr(mod.pw, "atomic_write", output.__setitem__)
            exporter = mod.ReportExporter(out_dir=folder)
            one = DiagnosticReport(host="synthetic-first")
            two = DiagnosticReport(host="synthetic-second")
            assert exporter.export(one, "html") == stem + ".html"
            assert exporter.export(two, "html") == stem + "_4.html"
            assert "synthetic-first" in output[stem + ".html"]
            assert "synthetic-second" in output[stem + "_4.html"]
            assert all(output[path] == body for path, body in occupied.items())

            target = ntpath.join(folder, "chosen.json")
            output[target] = "intentionally replace this explicit file"
            assert exporter.export_json(two, target) == target
            assert output[target] == two.to_json(indent=2)
            assert target not in checked
            assert mkdir == [(folder, True)] * 3

            checked.clear()
            before = dict(output)
            fake_path.lexists = lambda path: checked.append(path) or True
            with pytest.raises(FileExistsError, match="报告文件过多"):
                exporter.export(two, "html")
            assert 1 < len(checked) <= 1000
            assert output == before and mkdir == [(folder, True)] * 3

    def _assert_human_metric_labels_preserve_raw_fields(self, tmp_path, monkeypatch):
        from app import report as mod
        from core.i18n import get_language, set_language

        report = DiagnosticReport(results=[CheckResult(
            check_id="synthetic", title="Synthetic", category="Test",
            metrics=[
                Metric("metric.current_adapter", "metric.link_speed", "btn.refresh"),
                Metric("btn.refresh", "<literal>", "metric.current_adapter"),
                Metric("metric.not_a_real_catalog_key", "raw", "original note"),
            ],
        )])
        expected_json = report.to_json(indent=2)
        exporter = mod.ReportExporter(out_dir=str(tmp_path))
        out = {}
        monkeypatch.setattr(exporter, "_resolve", lambda ext, _path: ext)
        monkeypatch.setattr(mod.pw, "atomic_write", out.__setitem__)
        original = get_language()
        try:
            for lang, label in (("en", "Current adapter"), ("zh", "当前网卡")):
                set_language(lang)
                for fmt in ("html", "text", "json"):
                    exporter.export(report, fmt)
                assert f'<th scope="row">{label}</th>' in out["html"]
                assert label in out["txt"]
                for raw in ("metric.link_speed", "btn.refresh", "metric.current_adapter",
                            "metric.not_a_real_catalog_key", "original note"):
                    assert raw in out["html"] and raw in out["txt"]
                assert '<th scope="row">metric.current_adapter</th>' not in out["html"]
                assert '<th scope="row">btn.refresh</th>' in out["html"]
                assert "&lt;literal&gt;" in out["html"] and "<literal>" not in out["html"]
                assert "<literal>" in out["txt"]
                assert out["json"] == expected_json == report.to_json(indent=2)
        finally:
            set_language(original)

    def test_html_has_no_external_resources(self, tmp_path, monkeypatch):
        from app.report import ReportExporter

        rep = DiagnosticReport(host="PC", os_name="Win")
        rep.results.append(CheckResult(check_id="x", title="X", category="Y"))
        out = ReportExporter(out_dir=str(tmp_path)).export_html(
            rep, os.path.join(str(tmp_path), "r2.html")
        )
        html = Path(out).read_text(encoding="utf-8")
        for bad in ("<script src=", '<link rel="stylesheet"', "@import"):
            assert bad not in html

        # The JSON PowerShell snapshot can contain arbitrary local identifiers.
        # Reports and UI diagnostics should retain the failure type, not stdout.
        from core import platform_win as pw
        from core.checks.adapter_check import AdapterCheck
        from core.registry import run_check

        class Context:
            @property
            def adapters(self):
                return pw.collect_adapters()

        marker = "LAB-PRIVATE-SNAPSHOT-SENTINEL"
        for rc, diagnostic in ((0, "line=1, column=1"), (7, "rc=7"), (-1, "rc=-1")):
            monkeypatch.setattr(pw, "run_ps", lambda *args, **kwargs: (rc, marker))
            result = run_check(AdapterCheck(), Context())
            assert result.failed and result.severity is Severity.SKIP
            assert diagnostic in result.error
            assert marker not in result.detail and marker not in result.error

            failed_report = DiagnosticReport(host="synthetic", os_name="Windows", results=[result])
            for fmt, export in (("json", ReportExporter(out_dir=str(tmp_path)).export_json),
                                ("html", ReportExporter(out_dir=str(tmp_path)).export_html)):
                path = export(failed_report, str(tmp_path / f"snapshot-error-{rc}.{fmt}"))
                assert marker not in Path(path).read_text(encoding="utf-8")

        monkeypatch.setattr(pw, "run_ps", lambda *a, **kw: (0, '{"status":"synthetic-ok"}'))
        assert pw.run_ps_json("fake script") == {"status": "synthetic-ok"}

        # Missing/malformed inventory is a check failure, not evidence of no adapters.
        for unobserved in ("", "  ", "null", "{}", '{"Name":" "}', '[null, {"Name":"synthetic"}]'):
            monkeypatch.setattr(pw, "run_ps", lambda *a, **kw: (0, unobserved))
            skipped = run_check(AdapterCheck(), Context())
            assert skipped.failed and skipped.severity is Severity.SKIP
            assert skipped.action_ids == []
        monkeypatch.setattr(pw, "run_ps", lambda *a, **kw: (0, ""))
        assert pw.run_ps_json("fake script") == []  # Non-adapter callers retain their contract.

        monkeypatch.setattr(pw, "run_ps", lambda *a, **kw: (0, "[]"))
        observed_empty = run_check(AdapterCheck(), Context())
        assert not observed_empty.failed and observed_empty.severity is Severity.CRITICAL
        assert observed_empty.summary_key == "check.adapter.summary_none"
        monkeypatch.setattr(pw, "run_ps", lambda *a, **kw: (0, '{"Name":"synthetic"}'))
        assert pw.collect_adapters()[0].name == "synthetic"


# --------------------------------------------------------------------------- #
# 动作元数据一致性（防止 action_ids 与实现脱节，这是最易腐化的地方）
# --------------------------------------------------------------------------- #
class TestActionRegistry:
    def test_all_metadata_ids_match_keys(self):
        from core.action_ids import ACTIONS

        for key, meta in ACTIONS.items():
            assert meta.action_id == key

    def test_high_risk_not_default_selected(self):
        from core.action_ids import ACTIONS
        from core.models import RiskLevel

        for key, meta in ACTIONS.items():
            if meta.risk is RiskLevel.HIGH:
                assert meta.default_selected is False, f"{key} high-risk must not default"

# --------------------------------------------------------------------------- #
# 更新检测
# --------------------------------------------------------------------------- #
class TestUpdateVersionCompare:
    """版本比较必须按数字分段，不能按字符串。

    字符串比较下 "1.10.0" < "1.9.0" —— 那会让新版本判成旧版本，
    用户永远收不到更新提醒，而且不会有任何报错。这类缺陷只能靠测试锁住。
    """

    def test_dotted_compare(self):
        from core.update import is_newer

        assert is_newer("1.10.0", "1.9.0") is True
        assert is_newer("1.2.10", "1.2.9") is True
        assert is_newer("2.0.0", "1.99.99") is True

    def test_equal_and_older(self):
        from core.update import is_newer

        assert is_newer("1.2.2", "1.2.2") is False
        assert is_newer("1.2.1", "1.2.2") is False

    def test_v_prefix_and_garbage(self):
        from core.update import is_newer, version_tuple

        assert version_tuple("v1.2.3") == (1, 2, 3)
        # 非法输入宁可漏报，不可误报
        assert is_newer("abc", "1.2.2") is False
        assert is_newer("1.2.3", "not-a-version") is False


class TestUpdateManifest:
    def test_valid(self):
        from core.update import parse_manifest

        info = parse_manifest(json.dumps({
            "version": "1.3.0", "url": "https://github.com/Levanll/LanPulse/releases/latest",
            "notes_zh": "中文", "notes_en": "English", "mandatory": False,
        }))
        assert info is not None
        assert info.version == "1.3.0"
        assert info.notes("zh") == "中文"
        assert info.notes("en") == "English"

    def test_notes_fallback(self):
        from core.update import parse_manifest

        info = parse_manifest('{"version":"1.3.0","url":"https://github.com/Levanll/LanPulse/releases/latest","notes_zh":"只中文"}')
        assert info is not None
        # 英文缺失时回退中文，而不是显示空白
        assert info.notes("en") == "只中文"

    def test_rejects_http_url(self):
        """更新提示会把用户带去下载页，http 等于允许中间人替换页面。"""
        from core.update import parse_manifest

        assert parse_manifest('{"version":"1.3.0","url":"http://e.com"}') is None

    def test_rejects_malformed(self):
        from core.update import parse_manifest

        for bad in ("", "not json", "[]", '{"version":"1.3.0"}',
                    '{"url":"https://github.com/Levanll/LanPulse/releases/latest"}', '{"version":"x.y","url":"https://github.com/Levanll/LanPulse/releases/latest"}'):
            assert parse_manifest(bad) is None, bad


class TestUpdateFailureIsSilent:
    """更新检测的任何失败都必须返回 None，绝不抛异常。

    这是网络诊断工具：它自己联网失败时弹错误框是荒谬的，而且会打断体检。
    """

    def test_network_error_returns_none(self):
        from core.update import check_for_update

        def boom(url, *, timeout, current_version):
            raise OSError("network down")

        assert check_for_update("1.2.2", fetch=boom) is None

    def test_bad_payload_returns_none(self):
        from core.update import check_for_update

        assert check_for_update("1.2.2", fetch=lambda u, **k: "<html>404</html>") is None
        assert check_for_update("1.2.2", fetch=lambda u, **k: "") is None

    def test_same_version_is_not_an_update(self):
        from core.update import check_for_update

        payload = '{"version":"1.2.2","url":"https://github.com/Levanll/LanPulse/releases/latest"}'
        assert check_for_update("1.2.2", fetch=lambda u, **k: payload) is None

    def test_newer_version_detected(self):
        from core.update import check_for_update

        payload = '{"version":"1.2.3","url":"https://github.com/Levanll/LanPulse/releases/latest"}'
        info = check_for_update("1.2.2", fetch=lambda u, **k: payload)
        assert info is not None and info.version == "1.2.3"


class TestUpdatePrivacyBoundary:
    """更新检查的请求形态是被写进文档的承诺，这里锁住它。"""

    def test_request_has_no_query_or_identity(self):
        import inspect

        from core import update

        src = inspect.getsource(update._http_get)
        # 必须剥掉注释与 docstring 再断言：函数文档里正写着
        # "不要加主机名/用户名/GUID" 这类禁止性说明，直接搜源码会命中说明本身。
        # （门禁里"注释被当成一节"、测试里"注释被当成代码"，是同一类错误。）
        code_lines = []
        in_doc = False
        for line in src.splitlines():
            stripped = line.strip()
            if stripped.count('"""') % 2 == 1:
                in_doc = not in_doc
                continue
            if in_doc or stripped.startswith("#"):
                continue
            code_lines.append(line.split("#", 1)[0])
        code = "\n".join(code_lines)

        # 不接受调用方拼查询串
        assert "url +" not in code and "?" not in code
        # 请求头里不得出现身份字段
        for banned in ("hostname", "username", "machine", "guid", "token", "email"):
            assert banned not in code.lower(), banned

    def test_updater_url_is_https(self):
        from core.update import UPDATER_URL

        assert UPDATER_URL.startswith("https://")
        assert UPDATER_URL.endswith("latest.json")

    def test_default_is_off(self):
        """默认关闭是产品承诺的一部分，不能被悄悄改成默认开启。"""
        from core.settings import DEFAULTS

        assert DEFAULTS["check_updates"] is False
        assert DEFAULTS["update_prompt_seen"] is False


def _result(severity, *, error=""):
    return CheckResult(check_id="test", title="Synthetic", category="Lab",
                       summary="", severity=severity, error=error)


def _assert_dashboard_shortcut_keyboard(page, app):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QAccessible
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import QLabel
    from app.ui.theme import QSS
    from app.ui.widgets import ModuleCard
    from core.i18n import get_language, set_language, t

    names = ("dns", "hosts", "backup", "report")
    cards = page.findChildren(ModuleCard)
    assert len(cards) == len(names)
    spies = [QSignalSpy(getattr(page, f"goto_{name}")) for name in names]
    scan_spy = QSignalSpy(page.request_scan)
    repair_spy = QSignalSpy(page.request_repair)
    page.setStyleSheet(QSS)
    page.resize(1000, 750)
    page.show()
    page.activateWindow()
    app.processEvents()
    language = get_language()
    try:
        cards[0].setFocus()
        interfaces = [QAccessible.queryAccessibleInterface(card) for card in cards]
        for target in ("en" if language == "zh" else "zh", language):
            set_language(target)
            page.retranslate()
            app.processEvents()
            assert page.findChildren(ModuleCard) == cards
            assert app.focusWidget() is cards[0]
            assert [spy.count() for spy in spies] == [0, 0, 0, 0]
            for name, card, accessible in zip(names, cards, interfaces):
                title = t(f"dashboard.entry_{name}")
                desc = t(f"dashboard.entry_{name}_desc")
                visible_labels = {label.text() for label in card.findChildren(QLabel)
                                  if label.isVisible()}
                assert {title, desc} <= visible_labels
                assert accessible.role() == QAccessible.Role.Button
                assert accessible.text(QAccessible.Text.Name) == title
                assert accessible.text(QAccessible.Text.Description) == desc

        page.btn_scan.setFocus()
        assert app.focusWidget() is page.btn_scan
        for i, (name, card) in enumerate(zip(names, cards)):
            QTest.keyClick(app.focusWidget(), Qt.Key.Key_Tab)
            assert app.focusWidget() is card
            assert [spy.count() for spy in spies] == [int(j < i) for j in range(len(names))]
            assert QAccessible.queryAccessibleInterface(card).role() == QAccessible.Role.Button
            assert card.accessibleName() == t(f"dashboard.entry_{name}")
            assert card.accessibleDescription() == t(f"dashboard.entry_{name}_desc")
            QTest.keyClick(card, Qt.Key.Key_Space)
            assert [spy.count() for spy in spies] == [int(j <= i) for j in range(len(names))]
        QTest.keyClick(cards[-1], Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        assert app.focusWidget() is cards[-2]
        QTest.mouseClick(cards[-2], Qt.MouseButton.RightButton)
        assert [spy.count() for spy in spies] == [1, 1, 1, 1]
        QTest.mouseClick(cards[-2], Qt.MouseButton.LeftButton)
        assert [spy.count() for spy in spies] == [1, 1, 2, 1]
        assert scan_spy.count() == repair_spy.count() == 0
    finally:
        set_language(language)
        page.retranslate()
        page.hide()


def _assert_dashboard_coverage():
    from PySide6.QtCore import QObject, Qt, Signal
    from PySide6.QtGui import QAccessible
    from PySide6.QtWidgets import QApplication, QLabel
    from app.ui.pages.dashboard import DashboardPage
    from core.i18n import get_language, set_language, t
    from core.models import Metric

    class _State(QObject):
        report_changed = Signal(object)

        def __init__(self):
            super().__init__()
            self.action_reads = 0
            self.action_ids = []
            self.report_historical = False

        def suggested_actions(self):
            self.action_reads += 1
            return [] if self.report_historical else self.action_ids

    app = QApplication.instance() or QApplication(["dashboard-coverage", "-platform", "offscreen"])
    language = get_language()
    state = _State()
    page = DashboardPage(state)
    try:
        gauge_interface = QAccessible.queryAccessibleInterface(page.gauge)
        assert gauge_interface is not None
        assert gauge_interface.text(QAccessible.Text.Name) == t("gauge.accessible_name")
        assert gauge_interface.text(QAccessible.Text.Description) == t("page.dashboard.gauge.waiting")
        assert page.gauge.focusPolicy() == Qt.FocusPolicy.NoFocus
        set_language("en" if language == "zh" else "zh")
        page.retranslate()
        assert gauge_interface.text(QAccessible.Text.Name) == t("gauge.accessible_name")
        assert gauge_interface.text(QAccessible.Text.Description) == t("page.dashboard.gauge.waiting")
        set_language(language)
        page.retranslate()
        _assert_dashboard_shortcut_keyboard(page, app)
        host = "<b>Synthetic Lab</b> &amp; zone"
        interface = "<b>Office</b> &amp; lab"
        report = DiagnosticReport(host=host, results=[CheckResult(
            check_id="dns_server", title="Synthetic", category="Lab", summary="",
            severity=Severity.OK, metrics=[Metric("metric.interface", interface)],
        )])
        state.report_changed.emit(report)
        for index, literal in ((0, host), (2, interface)):
            labels = page.metrics_body.itemAt(index).widget().findChildren(QLabel)
            assert len(labels) == 2
            assert all(label.textFormat() == Qt.TextFormat.PlainText for label in labels)
            value = labels[1]
            value.setSelection(0, len(literal))
            assert value.selectedText() == literal

        for results, assessed, problems, score in [
            ([], 0, 0, 0),
            ([_result(Severity.SKIP), _result(Severity.SKIP, error="mock timeout")], 0, 0, 0),
            ([_result(Severity.OK), _result(Severity.SKIP)], 1, 0, 100),
            ([_result(Severity.CRITICAL), _result(Severity.SKIP)], 1, 1, 55),
            ([_result(Severity.INFO)], 1, 0, 96),
        ]:
            report = DiagnosticReport(results=results)
            set_language("en")
            state.report_changed.emit(report)
            reads = state.action_reads
            for locale in ("en", "zh"):
                set_language(locale)
                page.retranslate()
                unavailable = len(results) - assessed
                if not assessed:
                    expected = t("dashboard.coverage_unavailable", n=unavailable)
                    assert page.gauge._sev == "skip"
                elif unavailable:
                    expected = t("dashboard.coverage_partial", n=assessed, k=unavailable, m=problems)
                    assert page.gauge._caption == t("dashboard.assessed_score")
                else:
                    expected = t("dashboard.coverage_full", n=assessed)
                assert page.headline.text() == expected
                score_key = ("dashboard.status_no_score" if not assessed else
                             "dashboard.status_partial_score" if unavailable else "dashboard.status_score")
                expected_description = t(score_key, score=score)
                assert gauge_interface.text(QAccessible.Text.Name) == t("gauge.accessible_name")
                assert gauge_interface.text(QAccessible.Text.Description) == expected_description
                state.report_historical = True
                page.retranslate()
                assert gauge_interface.text(QAccessible.Text.Description) == t("report.historical_short") + "\n" + expected_description
                state.report_historical = False
                page.retranslate()
                assert page.btn_fix.isEnabled() is False
            assert state.action_reads == reads
            assert report.evaluated_count == assessed
            assert report.score == score
        _assert_dashboard_scan_buttons(page, state, report)
    finally:
        page.close()
        page.deleteLater()
        app.processEvents()
        set_language(language)


def _assert_dashboard_scan_buttons(page, state, report):
    from types import SimpleNamespace

    from app.ui.main_window import MainWindow
    from core.i18n import t

    def unexpected_worker(*args, **kwargs):
        raise AssertionError("the synthetic runner must not run a diagnosis")

    state.action_ids = ["synthetic-suggestion"]
    state.create_context = object
    state.run_diagnosis = unexpected_worker
    state.report_changed.emit(report)
    assert page.btn_scan.isEnabled() and page.btn_fix.isEnabled()

    def reject(*args, **kwargs):
        assert not page.btn_scan.isEnabled() and not page.btn_fix.isEnabled()
        assert page.btn_scan.text() == t("dashboard.scanning")
        return False

    host = SimpleNamespace(
        dashboard=page, state=state, _closing=False,
        _runner=SimpleNamespace(busy=False, run=reject),
        _set_status=lambda *_: None, pt=SimpleNamespace(start=lambda: None, stop=lambda: None),
        _flush_pending_update_check=lambda: None,
    )
    MainWindow._start_scan_for(host, "synthetic")
    assert host._pending_kind == ""
    assert page.btn_scan.isEnabled() and page.btn_fix.isEnabled()
    assert page.btn_scan.text() == t("btn.scan")

    page.set_busy(True)
    host._pending_kind = "scan"
    state.report_changed.emit(report)
    assert not page.btn_scan.isEnabled() and not page.btn_fix.isEnabled()
    assert page.btn_scan.text() == t("dashboard.scanning")
    MainWindow._on_task_cancelled(host)
    assert host._pending_kind == ""
    assert page.btn_scan.isEnabled() and page.btn_fix.isEnabled()
    assert page.btn_scan.text() == t("btn.scan")

    page.set_busy(True)
    state.report_historical = True
    page.set_busy(False)
    assert page.btn_scan.isEnabled() and not page.btn_fix.isEnabled()
    state.report_historical = False
    state.action_ids = []
    page.set_busy(True)
    page.set_busy(False)
    assert page.btn_scan.isEnabled() and not page.btn_fix.isEnabled()


def _assert_status_score_coverage():
    from types import SimpleNamespace
    from unittest.mock import Mock, patch

    from app.ui import main_window as ui
    from app.ui.theme import T
    from core.i18n import get_language, set_language, t

    class Surface:
        _set_status = ui.MainWindow._set_status
        _render_scan_status = ui.MainWindow._render_scan_status

        def __init__(self):
            self.status_chip = self
            self.state = SimpleNamespace(report_historical=False)

        def setText(self, text):
            self.label = text

        def setToolTip(self, text):
            self.tooltip = text

        def setAccessibleDescription(self, text):
            self.description = text

        def setStyleSheet(self, stylesheet):
            self.stylesheet = stylesheet

    previous = get_language()
    try:
        for language in ("en", "zh"):
            set_language(language)
            for results, key, color in [
                ([], "dashboard.status_no_score", T.TEXT_DIM),
                ([_result(Severity.SKIP)], "dashboard.status_no_score", T.TEXT_DIM),
                ([_result(Severity.SKIP, error="mock timeout")], "dashboard.status_no_score", T.TEXT_DIM),
                ([_result(Severity.INFO), _result(Severity.SKIP)], "dashboard.status_partial_score", T.ACCENT),
                ([_result(Severity.OK)], "dashboard.status_score", T.ACCENT),
                ([_result(Severity.WARN)], "dashboard.status_score", T.WARN),
                ([_result(Severity.CRITICAL)], "dashboard.status_score", T.DANGER),
            ]:
                report = DiagnosticReport(results=results)
                target = Surface()
                audit = Mock()
                with patch.object(ui, "write_audit", audit):
                    ui.MainWindow._on_report_set(target, report)
                assert target.label == t(key, score=report.score)
                coverage = t("dashboard.status_coverage", n=report.evaluated_count,
                             k=len(results) - report.evaluated_count)
                assert target.tooltip == target.description == coverage
                audit.assert_called_once_with(
                    event="scan", target="网络体检", detail=f"{coverage} · {target.label}",
                    ok=True if report.evaluated_count else None,
                )
                score_style = target.stylesheet
                assert f"color:{color};" in score_style and f"border:1px solid {color};" in score_style

                target._pending_kind = "scan"
                ui.MainWindow._on_progress(target, 1, 2, "Synthetic progress")
                assert target.label == "Synthetic progress"
                assert target.tooltip == target.description == ""
                assert target.stylesheet == score_style

                ui.MainWindow._render_scan_status(target, report)
                target.state.report_historical = True
                ui.MainWindow._render_scan_status(target, report)
                assert target.label == t("report.historical_short")
                assert target.tooltip == target.description == ""
                assert f"color:{T.WARN};" in target.stylesheet

                target.state.report_historical = False
                ui.MainWindow._render_scan_status(target, report)
                target._pending_kind = "scan"
                target.dashboard = SimpleNamespace(set_busy=lambda _: None)
                with patch.object(ui, "QMessageBox", SimpleNamespace(critical=lambda *_: None)):
                    ui.MainWindow._dispatch_task_failed(target, "Synthetic failure")
                assert target.label == "任务失败"
                assert target.tooltip == target.description == ""
                assert target.stylesheet == score_style
    finally:
        set_language(previous)


def _assert_rollback_confirmation_distinguishes_same_second_sessions(monkeypatch):
    from types import SimpleNamespace
    from app.ui.pages import backup
    from core.i18n import get_language, set_language, t

    boxes = []
    emitted = []
    response = None

    class FakeBox:
        Icon = SimpleNamespace(Warning=4)
        StandardButton = SimpleNamespace(Yes=1, No=2)

        def __init__(self, parent):
            self.controls = {}
            boxes.append(self.controls)

        def __getattr__(self, name):
            return lambda value: self.controls.update({name: value})

        def button(self, choice):
            return SimpleNamespace(setText=lambda label: None)

        def exec(self):
            return response

    monkeypatch.setattr(backup, "QMessageBox", FakeBox)
    previous = get_language()
    stamp = 1_797_765_033  # both fakes were created in one second
    sessions = [
        SimpleNamespace(
            session_id=f"20261220-111033_{index:06x}",
            created_at=stamp + index / 10,
            items=[SimpleNamespace(label="Synthetic configuration", payload={})],
        )
        for index in range(2)
    ]
    try:
        for locale in ("en", "zh"):
            set_language(locale)
            response = FakeBox.StandardButton.No
            emitted.clear()
            for session in sessions:
                backup.BackupPage._do_rollback(SimpleNamespace(
                    _current_session=lambda: session,
                    request_rollback=SimpleNamespace(emit=emitted.append),
                ))
            first, second = boxes[-2:]
            assert first["setText"] != second["setText"]
            for box, session in zip((first, second), sessions):
                time_text = backup.time.strftime(
                    "%Y-%m-%d %H:%M:%S", backup.time.localtime(session.created_at)
                )
                assert f"{time_text} ({session.session_id})" in box["setText"]
                assert "Synthetic configuration" in box["setText"]
                assert t("backup.confirm_tail") in box["setText"]
                assert box["setTextFormat"] == backup.Qt.TextFormat.PlainText
                assert box["setDefaultButton"] == FakeBox.StandardButton.No
            assert not emitted

            # Pure signal capture: no actual QMessageBox or rollback handler.
            response = FakeBox.StandardButton.Yes
            backup.BackupPage._do_rollback(SimpleNamespace(
                _current_session=lambda: sessions[1],
                request_rollback=SimpleNamespace(emit=emitted.append),
            ))
            assert emitted == [sessions[1].session_id]
    finally:
        set_language(previous)
