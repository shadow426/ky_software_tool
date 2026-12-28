"""Non-invasive package check. Never opens a physical adapter."""
import ctypes
import subprocess
import traceback
from pathlib import Path
from tempfile import gettempdir
import serial_link
import jtag


def check(window, app):
    report = []
    def test(name, fn):
        try:
            result = fn()
            if not result:
                raise RuntimeError("check failed")
            report.append("OK " + name)
        except Exception:
            report.append("FAIL " + name + "\n" + traceback.format_exc())

    def loop():
        with serial_link.connect("loop://", 115200, 8, "N", 1) as port:
            port.write(b"KY")
            return port.read(2) == b"KY"

    def drivers():
        out = subprocess.check_output([str(jtag.EXE), "-c", "adapter list", "-c", "shutdown"],
                                      stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW,
                                      timeout=6)
        return b"ftdi " in out and b"ch347 " in out

    test("GUI", lambda: window.tabs.count() == 3 and not window.grab().isNull())
    test("UART loop", loop)
    test("OpenOCD", drivers)
    for model in ["CH341", "CH347"]:
        test(model, lambda: getattr(ctypes.WinDLL(model+"DLLA64.DLL", winmode=0x800), model+"StreamI2C"))
    test("FTDI", lambda: __import__("ftd2xx").createDeviceInfoList() >= 0)
    (Path(gettempdir()) / "KYStudio-check.txt").write_text("\n".join(report), encoding="utf8")
    return int(any(s.startswith("FAIL") for s in report))
