import re
import subprocess
import ctypes as c
from pathlib import Path
from adapters import wch

EXE = Path(__file__).resolve().parent / "tools/openocd/bin/openocd.exe"
NATIVE = "CH347 · 沁恒 DLL"
PROBES = [NATIVE, "CH347 · OpenOCD", "FT4232H · A", "FT4232H · B"]


def valid_id(number):
    return number & 1 and (number >> 1) & 0x7ff not in (0, 0x7ff)


def native_scan(index):
    with wch("CH347", index) as func:
        if not func("Jtag_INIT", c.c_ubyte)(index, 0):
            raise OSError("初始化失败，请检查 CH347 的 JTAG 模式")
        ids = []
        for _ in range(2):
            if not func("Jtag_SwitchTapStateEx", c.c_ubyte)(index, 0):
                raise OSError("TAP 复位失败")
            length, data = c.c_uint(4), c.create_string_buffer(64)
            read = func("Jtag_ByteReadDR", c.POINTER(c.c_uint), c.c_void_p)
            if not read(index, c.byref(length), data) or length.value != 4:
                raise IOError("读取 DR 失败")
            ids.append(int.from_bytes(data.raw[:4], "little"))
        if ids[0] != ids[1] or not valid_id(ids[0]):
            raise IOError(f"没有稳定有效的 IDCODE，收到 {ids[0]:08X} / {ids[1]:08X}")
        return f"两次读取一致 · IDCODE  0x{ids[0]:08X}"


def parse_scan(output, code):
    ids = re.findall(r"tap/device found:\s*(0x[\da-f]{8})", output, re.I)
    if (code or not ids or not all(valid_id(int(x, 16)) for x in ids)
            or re.search(r"Error:|scan chain interrogation failed|IR capture error|unexpected idcode", output, re.I)):
        raise IOError("未确认有效通路，请检查驱动、接线及目标供电\n" + output)
    return "IDCODE  " + ", ".join(ids) + "\n" + output


def scan(probe, index, speed):
    if probe == NATIVE:
        return native_scan(index)
    driver = "adapter driver ch347"
    if probe.startswith("FT"):
        driver = ("adapter driver ftdi; ftdi vid_pid 0x0403 0x6011; "
                  f"ftdi channel {int(probe.endswith('B'))}; ftdi layout_init 0x0008 0x000b")
    cmd = (f"gdb port disabled; tcl port disabled; telnet port disabled; {driver}; "
           f"transport select jtag; adapter speed {int(speed)}; reset_config none; "
           "init; scan_chain; shutdown")
    result = subprocess.run([str(EXE), "-c", cmd], cwd=EXE.parent, timeout=12,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    return parse_scan(result.stdout.decode(errors="replace"), result.returncode)
