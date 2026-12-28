import unittest
import time
from unittest.mock import Mock, patch
from contextlib import nullcontext
from adapters import FtdiBus, WchBus, STOP
import jtag
import serial_link
from registers import MemoryBus, Register, parse_hex, parse_address
from main import Window, QApplication, STYLE


class Tests(unittest.TestCase):
    def test_ch341_ack_and_write(self):
        with patch("adapters.wch") as bridge:
            api = bridge.return_value.__enter__.return_value
            stream = Mock()
            api.side_effect = lambda name, *args: stream if name == "WriteRead" else Mock()
            def reply(*args):
                args[5]._obj.value = len(raw)
                args[6].raw = raw
                return 1
            stream.side_effect = reply
            bus = WchBus("CH341", 0, 100)
            reg = Register(0x58, 0xff09)
            raw = bytes.fromhex("ef ef ef ef ff")
            with self.assertRaisesRegex(IOError, "NACK.*B0"):
                reg.run(bus, 1)
            raw = bytes.fromhex("6f 6f 6f 6f ff")
            self.assertEqual(reg.run(bus, 1)[1], bytes([255]))
            raw = bytes.fromhex("6f 6f 6f 6f")
            reg.run(bus, data=bytes([164]))
            self.assertEqual(stream.call_args.args[2].hex(), "aa7480b080ff800980a47500")

    def test_wch_packets(self):
        for name in ("CH341", "CH347"):
            def respond(*args):
                if name == "CH341":
                    args[5]._obj.value = 5
                    args[6].raw = bytes([0x6f]*4+[0x24])
                else:
                    args[5]._obj.value = 4
                    args[4].raw = b"\x24"
                return 1
            io = Mock(side_effect=respond)
            funcs = {"SetStream": Mock(), "I2C_Set": Mock(), "WriteRead": io, "StreamI2C_RetACK": io}
            def api(key, *args):
                return funcs[key]
            with patch("adapters.wch", return_value=nullcontext(api)):
                _, rx = Register(0x58, 0xff09).run(WchBus(name, 0, 100), 1)
                self.assertEqual(rx, b"\x24")
                packet = io.call_args.args[2]
                self.assertEqual(packet.hex(), "aa7480b080ff80097480b1c07500" if name == "CH341" else "b0ff09")

    def test_ftdi_nack_releases_bus(self):
        dev = Mock()
        dev.write.side_effect = len
        dev.read.side_effect = [b"\x01", b"\x00"]
        with patch("adapters.mpsse", return_value=nullcontext(dev)):
            with self.assertRaisesRegex(IOError, "NACK"):
                Register(0x50, 0x1234).run(FtdiBus("A", 0, 100))
            dev.write.assert_any_call(STOP + b"\x87")

    def test_write_address(self):
        for value in ("0xB0", "b0"):
            self.assertEqual(parse_address(value), 0x58)
        for value in ("0xB1", "0", "GG", "0x100"):
            self.assertRaises(ValueError, parse_address, value)

    def test_bytes(self):
        bus = Mock()
        bus.transfer.return_value = b"\xaa\xbb"
        Register(0x50, 0x1234).run(bus)
        bus.transfer.assert_called_with(0x50, b"\x12\x34", 2)
        bus.transfer.return_value = b""
        Register(0x50, 0x1234, "little").run(bus, data=parse_hex("0xAB, 0xcd"))
        bus.transfer.assert_called_with(0x50, b"\x34\x12\xab\xcd", 0)

    def test_bad_input(self):
        for s in ("", "A", "01 XX"):
            self.assertRaises(ValueError, parse_hex, s)
        for addr, reg in [(0, 0), (0xa0, 1), (8, -1), (8, 65535)]:
            self.assertRaises(ValueError, Register(addr, reg).run, MemoryBus())
        self.assertRaises(IOError, Register(8, 10).run, Mock(transfer=lambda *args: b""))

    def test_jtag(self):
        good = "Info : JTAG tap: auto0.tap tap/device found: 0x12345477"
        self.assertIn("0x12345477", jtag.parse_scan(good, 0))
        for output in ["", good + "\nError: failed", good.replace("12345477", "ffffffff")]:
            self.assertRaises(IOError, jtag.parse_scan, output, 0)
        self.assertRaises(IOError, jtag.parse_scan, good, 1)

    def test_codec(self):
        self.assertEqual(serial_link.encode("中", False, "gbk", True), b"\xd6\xd0\r\n")
        self.assertEqual(serial_link.encode("AA 00", True, "ascii", False), b"\xaa\x00")

    def test_window(self):
        app = QApplication.instance() or QApplication([])
        app.setStyle("Fusion")
        app.setStyleSheet(STYLE)
        with patch("pages.QSettings") as settings:
            settings.return_value.value.return_value = "[]"
            w = Window()

        def wait(fn):
            end = time.monotonic()+4
            while not fn() and time.monotonic() < end:
                app.processEvents()
                time.sleep(0.01)
            self.assertTrue(fn())

        p = w.i2c
        p.count.setValue(2)
        p.data.setText("AB CD")
        p.run(True)
        wait(lambda: not p.job)
        p.run(False)
        wait(lambda: not p.job)
        self.assertIn("RX  AB CD", p.log.toPlainText())
        for n in range(11):
            p.data.setText(f"{n:02X}")
            p.run(True)
            wait(lambda: not p.job)
        self.assertEqual(len(p.history), 10)
        p.table.cellWidget(1, 2).click()
        wait(lambda: not p.job)
        self.assertEqual(p.data.text(), "09")
        p.period.setValue(50)
        for write in (True, False):
            before = p.log.blockCount()
            p.run(write, True)
            wait(lambda: p.log.blockCount() >= before+2)
            p.stop()
            wait(lambda: not p.job)
            self.assertFalse(p.timer.isActive())
        self.assertEqual(p.address.text(), "0xB0")
        self.assertIn("B0/FF09", p.log.toPlainText())
        for col in p.columns:
            col.setChecked(False)
        self.assertNotIn("B0/FF09", p.log.toPlainText())
        self.assertTrue(p.log.toPlainText().startswith("TX"))
        for col in p.columns:
            col.setChecked(True)
        p.clear_log()
        self.assertFalse(p.records)
        with patch("pages.scan_devices", return_value=[("CH341", 0)]), patch("pages.WchBus") as make:
            p.detect.click()
            wait(lambda: not p.job)
            self.assertEqual(p.model.currentText(), "CH341 #0")
            p.toggle.click()
            wait(lambda: not p.job)
            make.return_value.connect.assert_called_once()
            make.return_value.transfer.return_value = b""
            p.data.setText("A4")
            p.run(True)
            wait(lambda: not p.job)
            make.return_value.transfer.assert_called_once_with(0x58, bytes.fromhex("ff09a4"), 0)
            self.assertIn("CH341 #0  B0/FF09", p.log.toPlainText())
            p.toggle.click()
            wait(lambda: not p.job)
            make.return_value.close.assert_called_once()
        s = w.serial
        w.group.button(1).click()
        s.port.setCurrentIndex(s.port.findData("loop://"))
        s.toggle.click()
        try:
            wait(s.go.isEnabled)
            s.hex_rx.setChecked(True)
            s.hex_tx.setChecked(True)
            s.entry.setPlainText("AA 55")
            s.go.click()
            wait(lambda: s.rx == 2)
            self.assertIn("RX  AA 55", s.log.toPlainText())
            s.period.setValue(50)
            s.repeat.setChecked(True)
            wait(lambda: s.rx >= 6)
        finally:
            s.switch()
            wait(lambda: s.worker is None)
            self.assertFalse(s.timer.isActive())
            w.close()
