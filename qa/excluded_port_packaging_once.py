"""One isolated archive-discovery QA: build only, never launch LanPulse/provider."""
import os
import platform
import struct
import subprocess
import sys
from pathlib import Path

_MODULES = (
    "core.excluded_port_member_parser",
    "core.excluded_port_member_runner",
    "app.ui.pages.port_exclusion_membership",
)


def _accept():
    if (os.name != "nt" or platform.machine().upper() != "AMD64"
            or struct.calcsize("P") != 8 or sys.version_info[:2] != (3, 12)):
        return "HOLD_HOST"
    from importlib.metadata import version
    if version("pyinstaller") != "6.22.3":
        return "HOLD_DEPENDENCIES"
    root = Path(__file__).resolve().parent.parent
    if Path.cwd().resolve() != root or not (root / "build.spec").is_file():
        return "HOLD_SCOPE"
    if (root / "build").exists() or (root / "dist").exists():
        return "HOLD_SCOPE"
    # Same executable build invocation as the existing official release.
    # This builds only; there is no invocation of dist/LanPulse/LanPulse.exe.
    result = subprocess.run(
        [sys.executable, "-m", "PyInstaller", "build.spec", "--noconfirm", "--clean"],
        cwd=root, shell=False, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=420,
        check=False,
    )
    if result.returncode != 0:
        return "HOLD_BUILD"
    exe = root / "dist" / "LanPulse" / "LanPulse.exe"
    if not exe.is_file() or exe.stat().st_size <= 0:
        return "HOLD_ARCHIVE"
    # Exact v6.22.3 APIs from the project's archive reader. No module is
    # imported from the package: only enumerate its embedded archive TOC
    # and read the raw zlib-decoded bytes of three exact compiled entries.
    from PyInstaller.archive.readers import CArchiveReader, PKG_ITEM_PYZ
    from PyInstaller.loader.pyimod01_archive import PYZ_ITEM_MODULE
    archive = CArchiveReader(str(exe))
    entries = [name for name, row in archive.toc.items()
               if row[-1] == PKG_ITEM_PYZ]
    if len(entries) != 1:
        return "HOLD_ARCHIVE"
    pyz = archive.open_embedded_archive(entries[0])
    spans = set()
    for name in _MODULES:
        row = pyz.toc.get(name)
        if (type(row) is not tuple or len(row) != 3
                or row[0] != PYZ_ITEM_MODULE
                or type(row[1]) is not int or row[1] <= 0
                or type(row[2]) is not int or row[2] <= 0
                or (row[1], row[2]) in spans):
            return "HOLD_MODULE"
        spans.add((row[1], row[2]))
        raw = pyz.extract(name, raw=True)
        if type(raw) is not bytes or not raw:
            return "HOLD_MODULE"
        del raw
    return "PASS_ARCHIVE"


def main():
    # No build output or archive rows/paths/error details in the receipt.
    receipt = None
    attempted = False
    try:
        receipt = os.dup(1)
        os.set_inheritable(receipt, False)
        sink = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(sink, 1)
            os.dup2(sink, 2)
        finally:
            os.close(sink)
        try:
            state = _accept()
        except subprocess.TimeoutExpired:
            state = "HOLD_BUILD_TIMEOUT"
        except BaseException:
            state = "HOLD_UNEXPECTED"
        if state not in {"PASS_ARCHIVE", "HOLD_HOST", "HOLD_DEPENDENCIES",
                         "HOLD_SCOPE", "HOLD_BUILD", "HOLD_BUILD_TIMEOUT",
                         "HOLD_ARCHIVE", "HOLD_MODULE", "HOLD_UNEXPECTED"}:
            state = "HOLD_UNEXPECTED"
        attempted = True
        os.write(receipt, ("excluded_port_packaging_v1:" + state + "\n").encode("ascii"))
        fd, receipt = receipt, None
        os.close(fd)
        return 0 if state == "PASS_ARCHIVE" else 1
    except BaseException:
        if receipt is not None and not attempted:
            try:
                os.write(receipt, b"excluded_port_packaging_v1:HOLD_UNEXPECTED\n")
                os.close(receipt)
            except BaseException:
                pass
        os._exit(1)


if __name__ == "__main__":
    raise SystemExit(main())
