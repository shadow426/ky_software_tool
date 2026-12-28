"""Windows USB bridges. Sessions own handles until disconnection."""
import ctypes as c
from contextlib import contextmanager, ExitStack, nullcontext
from pathlib import Path
import os
import sys

ROOT = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent


@contextmanager
def wch(model, index):
    name = model + "DLLA64.DLL"
    path = ROOT / "libs" / name
    if not path.exists():
        path = Path(os.environ["SystemRoot"]) / "System32" / name
    if not path.exists():
        raise FileNotFoundError(f"缺少 {name}，请安装沁恒 CH341PAR 驱动")
    dll = c.WinDLL(str(path))
    def func(suffix, *types, result=c.c_int):
        f = getattr(dll, model + suffix)
        f.argtypes = [c.c_uint, *types]
        f.restype = result
        return f
    handle = func("OpenDevice", result=c.c_void_p)(index)
    if handle in (None, c.c_void_p(-1).value):
        raise OSError(f"无法打开 {model} #{index}，请用「扫描设备」核对型号、模式和设备编号")
    try:
        func("SetTimeout", c.c_uint, c.c_uint)(index, 1500, 1500)
        yield func
    finally:
        func("CloseDevice", result=None)(index)


class Adapter:
    handle = None

    def connect(self):
        if self.handle is None:
            self.stack = ExitStack()
            self.handle = self.stack.enter_context(self.open_device())

    def close(self):
        if self.handle is not None:
            self.handle = None
            self.stack.close()

    def device(self):
        return nullcontext(self.handle) if self.handle is not None else self.open_device()


class WchBus(Adapter):
    def open_device(self):
        return wch(self.model, self.index)

    def __init__(self, model, index, khz):
        self.model, self.index, self.khz = model, index, khz

    def transfer(self, address, tx, rx_len):
        with self.device() as func:
            setup = "SetStream" if self.model == "CH341" else "I2C_Set"
            if not func(setup, c.c_uint)(self.index, {100: 1, 400: 2}[self.khz]):
                raise OSError("I²C 速率配置失败")
            packet = bytes([address << 1]) + tx
            if self.model == "CH341" and len(packet) <= 13 and rx_len <= 28:
                return self.checked_stream(func, packet, rx_len)
            rx = c.create_string_buffer(max(rx_len, 1))
            if self.model == "CH347":
                ack = c.c_uint()
                stream = func("StreamI2C_RetACK", c.c_uint, c.c_void_p, c.c_uint,
                              c.c_void_p, c.POINTER(c.c_uint))
                if not stream(self.index, len(packet), packet, rx_len, rx, c.byref(ack)):
                    raise OSError("CH347 I²C 传输失败，请检查接线和地址")
                if ack.value < len(packet):
                    raise OSError(f"CH347 NACK，仅收到 {ack.value} 个应答")
                return rx.raw[:rx_len]
            stream = func("StreamI2C", c.c_uint, c.c_void_p, c.c_uint, c.c_void_p)
            if not stream(self.index, len(packet), packet, rx_len, rx):
                raise OSError("I²C 传输失败，请检查地址、上拉和应答")
            return rx.raw[:rx_len]

    def checked_stream(self, func, packet, rx_len):
        # CH341A single 32-byte USB packet. OUT with zero length samples
        # ACK in bit 7. IN with zero length terminates the read with NACK.
        cmd = bytearray([0xAA, 0x74])
        sent = list(packet)
        for b in packet:
            cmd.extend((0x80, b))
        if rx_len:
            sent.append(packet[0] | 1)
            cmd.extend((0x74, 0x80, sent[-1]))
            if rx_len > 1:
                cmd.append(0xC0 | (rx_len - 1))
            cmd.append(0xC0)
        cmd.extend((0x75, 0))
        result, count = c.create_string_buffer(32), c.c_uint()
        execute = func("WriteRead", c.c_uint, c.c_void_p, c.c_uint, c.c_uint,
                       c.POINTER(c.c_uint), c.c_void_p)
        if not execute(self.index, len(cmd), bytes(cmd), 32, 1, c.byref(count), result):
            raise IOError("CH341 命令传输失败")
        if count.value != len(sent) + rx_len:
            raise IOError(f"CH341 应答长度异常，收到 {count.value} 字节")
        for i, b in enumerate(sent):
            if result.raw[i] & 0x80:
                raise IOError(f"CH341 NACK 第 {i+1} 字节 {b:02X}，从机 0x{packet[0]:02X} 未应答")
        return result.raw[len(sent):count.value]


def scan_devices():
    """Discover USB adapters only. Do not send transactions to target ICs."""
    found = []
    for model in ("CH341", "CH347"):
        for i in range(16):
            try:
                with wch(model, i):
                    found.append((model, i))
            except FileNotFoundError:
                break
            except (OSError, AttributeError):
                continue
    try:
        for channel in "AB":
            for i, info in enumerate(ftdi_channels(channel)):
                if not info["flags"] & 1:
                    found.append((f"FT4232H · {channel}", i))
    except (ImportError, OSError, RuntimeError):
        pass
    return found


def ftdi_channels(channel):
    import ftd2xx as ft
    for i in range(ft.createDeviceInfoList()):
        info = ft.getDeviceInfoDetail(i, update=False)
        if info["type"] == 7 and (info["serial"].endswith(channel.encode())
                                  or info["description"].endswith(b" " + channel.encode())):
            yield info


@contextmanager
def mpsse(channel, index):
    import ftd2xx as ft
    matches = list(ftdi_channels(channel))
    if index >= len(matches):
        raise OSError(f"未找到 FT4232H #{index} 通道 {channel}，请检查 D2XX 驱动")
    info = matches[index]
    if info["flags"] & 1:
        raise OSError("通道已被占用，请关闭对应 COM 口")
    dev = ft.openEx(info["serial"]) if info["serial"] else ft.open(info["index"])
    try:
        dev.setTimeouts(1000, 1000)
        dev.setLatencyTimer(2)
        dev.setBitMode(0, 0)
        dev.setBitMode(0, 2)
        dev.purge(3)
        dev.write(b"\xaa\x87")
        if dev.read(2) != b"\xfa\xaa":
            raise OSError("MPSSE 同步失败")
        yield dev
    finally:
        try:
            dev.setBitMode(0, 0)
        finally:
            dev.close()


# Low byte pin 0 = SCL, 1 = SDA out, 2 = SDA in. Release SDA for ACK/reads.
def pins(value, direction=3):
    return bytes([0x80, value, direction])


IDLE = pins(3) * 8
START = IDLE + pins(1) * 8 + pins(0)
STOP = pins(0) * 8 + pins(1) * 8 + IDLE + pins(0, 0)


class FtdiBus(Adapter):
    def open_device(self):
        return mpsse(self.channel, self.index)

    def __init__(self, channel, index, khz):
        self.channel, self.index, self.khz = channel, index, khz

    def transfer(self, address, tx, rx_len):
        with self.device() as dev:
            def exchange(cmd, n):
                if dev.write(cmd + b"\x87") != len(cmd)+1:
                    raise IOError("MPSSE 写入不完整")
                data = dev.read(n)
                if len(data) != n:
                    raise IOError("MPSSE 接收超时")
                return data

            def send(value):
                cmd = pins(0) + bytes([0x11, 0, 0, value]) + pins(0, 1) + b"\x22\x00"
                if exchange(cmd, 1)[0] & 1:
                    raise IOError(f"I²C NACK，发送字节 {value:02X}")

            divisor = 20000 // self.khz - 1
            dev.write(b"\x8a\x97\x8c\x85\x86" + divisor.to_bytes(2, "little") + START)
            try:
                send(address << 1)
                for value in tx:
                    send(value)
                if not rx_len:
                    return b""
                dev.write(pins(2) + START)
                send((address << 1) | 1)
                cmd = bytearray()
                for i in range(rx_len):
                    cmd += pins(0, 1) + b"\x20\x00\x00"
                    cmd += pins(0) + bytes([0x13, 0, 0xFF if i+1 == rx_len else 0])
                return exchange(bytes(cmd), rx_len)
            finally:
                dev.write(STOP + b"\x87")
                # Wait for STOP before resetting the engine.
                dev.write(b"\x81\x87")
                dev.read(1)
