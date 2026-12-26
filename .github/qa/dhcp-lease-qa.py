"""Isolated DHCP source boundary QA. No actual WMI provider call is admitted."""
from __future__ import annotations
import ast
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import pytest
from core import dhcp_lease_observation as lease


class Receipt:
    def __init__(self):
        self.collected = 0
        self.passed = []
        self.bad = []

    def pytest_collection_finish(self, session):
        self.collected = len(session.items)

    def pytest_runtest_logreport(self, report):
        if report.failed or report.skipped:
            self.bad.append(report.nodeid)
        elif report.when == "call" and report.passed:
            self.passed.append(report.nodeid)


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("RUNNER_OS") != "Windows" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        raise SystemExit(2)
    if os.environ.get("PYTEST_DISABLE_PLUGIN_AUTOLOAD") != "1":
        raise SystemExit(2)
    source = ROOT / "core/dhcp_lease_observation.py"
    ast.parse(source.read_text(encoding="utf-8"))
    ast.parse((ROOT / "tests/test_dhcp_lease_observation.py").read_text(encoding="utf-8"))
    print("QA_DHCP_LEASE_PYTHON_AST=PASS", flush=True)
    receipt = Receipt()
    guarded = Mock(side_effect=AssertionError("unmocked provider path"))
    with patch.multiple(lease.pw, run_ps=guarded, run_cmd=guarded, run_ps_json=guarded):
        code = pytest.main(["-q", "-p", "no:cacheprovider", str(ROOT / "tests/test_dhcp_lease_observation.py")],
                           plugins=[receipt])
    if code != 0 or guarded.call_count or receipt.bad or receipt.collected != 46 or len(set(receipt.passed)) != 46 or len(receipt.passed) != 46:
        raise SystemExit(2)
    print("QA_DHCP_LEASE_MOCKED_PYTHON=PASS;COUNT=46;SKIPS=0;UNMOCKED_CALLS=0", flush=True)
    # Materialize reviewed strings only in a runner-owned temporary directory.
    # The production script is passed as data to ParseInput, never executed.
    temp_root = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    exe = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    if not exe.is_file():
        raise SystemExit(2)
    fixture = ROOT / ".github/qa/dhcp-lease-synthetic.ps1"
    guard = ROOT / ".github/qa/dhcp-lease-ast-guard.ps1"
    with tempfile.TemporaryDirectory(prefix="lan-dhcp-lease-", dir=temp_root) as tmp:
        work = Path(tmp).resolve(strict=True)
        if work.parent != temp_root:
            raise SystemExit(2)
        files = {
            "production.txt": lease._READ_PS.replace("__INDEX__", "123"),
            "projector.txt": lease._PROJECT_PS,
            "fixture.txt": fixture.read_text(encoding="utf-8"),
        }
        for name, body in files.items():
            with (work / name).open("x", encoding="utf-8", newline="\n") as dst:
                dst.write(body)
        result = subprocess.run([str(exe), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                 "-File", str(guard), str(work)],
                                capture_output=True, timeout=60, check=False)
        expected = [
            "QA_DHCP_LEASE_PRODUCTION_AST_ONLY=PASS",
            "QA_DHCP_LEASE_SYNTHETIC_AST_NO_PROVIDER=PASS",
            "QA_DHCP_LEASE_SYNTHETIC_TIME_AND_PLAIN_WRONG_TYPE=PASS",
        ]
        if result.returncode != 0 or result.stderr or result.stdout.decode("utf-8",errors="strict").splitlines() != expected:
            # Do not emit raw native output or script diagnostics.
            raise SystemExit(2)
        for marker in expected:
            print(marker, flush=True)
    if work.exists():
        raise SystemExit(2)
    print("QA_DHCP_LEASE_TEMP_CLEANUP=PASS", flush=True)
    print("QA_DHCP_LEASE_ISOLATED_GATE=PASS;NATIVE_PROVIDER=UNEXERCISED", flush=True)


if __name__ == "__main__":
    main()
