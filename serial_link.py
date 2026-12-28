import serial
from serial.tools import list_ports
from registers import parse_hex


def ports():
    return [(p.device, f"{p.device}  ·  {p.description}") for p in sorted(list_ports.comports())]


def connect(name, baud, bits, parity, stop):
    if not 1 <= baud <= 12000000:
        raise ValueError("波特率超出范围")
    return serial.serial_for_url(name, baudrate=baud, bytesize=bits, parity=parity,
                                 stopbits=stop, timeout=0, write_timeout=0.3)


def encode(text, hex_mode, encoding, crlf):
    data = parse_hex(text) if hex_mode else text.encode(encoding)
    if crlf:
        data += b"\r\n"
    if not data or len(data) > 4096:
        raise ValueError("请发送 1–4096 字节")
    return data
