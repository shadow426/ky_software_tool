"""The bus accepts unshifted 7-bit addresses, combined reads and raw writes."""
from dataclasses import dataclass
from typing import Protocol
import re


class Bus(Protocol):
    def transfer(self, address: int, tx: bytes, rx_len: int) -> bytes: ...


def parse_address(text):
    """Convert an 8-bit write address to the 7-bit bus representation."""
    try:
        value = int(text, 16)
    except ValueError:
        value = -1
    if not 0x10 <= value <= 0xEE or value & 1:
        raise ValueError("请输入 8 位偶数写地址 0x10–0xEE，例如 0xB0（读地址自动使用 0xB1）")
    return value >> 1


def parse_hex(s):
    clean = re.sub(r"(?i)(?<!\w)0x", "", s.strip())
    try:
        data = bytes.fromhex(clean.replace(",", " "))
    except ValueError:
        raise ValueError("请按完整字节输入 HEX，例如 12 34 或 1234") from None
    if not data:
        raise ValueError("请输入数据")
    return data


@dataclass(frozen=True)
class Register:
    device: int
    offset: int
    order: str = "big"

    def validate(self, size, data):
        if not 8 <= self.device <= 0x77:
            raise ValueError("从机写地址范围为 0x10–0xEE")
        if not 0 <= self.offset <= 65535:
            raise ValueError("寄存器地址范围为 0000–FFFF")
        n = size if data is None else len(data)
        if not 1 <= n <= 256 or self.offset + n > 65536:
            raise ValueError("请传输 1–256 字节，且不要跨越 FFFF")

    def run(self, bus: Bus, size=2, data=None):
        self.validate(size, data)
        tx = self.offset.to_bytes(2, self.order) + (data or b"")
        count = size if data is None else 0
        rx = bus.transfer(self.device, tx, count)
        if len(rx) != count:
            raise IOError(f"响应长度错误，应为 {count}，实际为 {len(rx)}")
        return tx, rx


class MemoryBus:
    def __init__(self):
        self.memory = {}

    def transfer(self, address, tx, rx_len):
        bank = self.memory.setdefault(address, bytearray(65536))
        offset = int.from_bytes(tx[:2], "big")
        if rx_len:
            return bytes(bank[(offset+i) % 65536] for i in range(rx_len))
        for i, value in enumerate(tx[2:]):
            bank[(offset+i) % 65536] = value
        return b""
