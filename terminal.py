import codecs
from queue import Queue, Empty, Full
from datetime import datetime

from PySide6.QtCore import QThread, QTimer, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QCheckBox, QPlainTextEdit
from widgets import Page, field, label, combo, row, button, number
import serial_link


class PortWorker(QThread):
    opened = Signal()
    traffic = Signal(bool, bytes)
    error = Signal(str)

    def __init__(self, params):
        super().__init__()
        self.params = params
        self.outbox = Queue(16)

    def run(self):
        try:
            with serial_link.connect(*self.params) as port:
                self.opened.emit()
                while not self.isInterruptionRequested():
                    try:
                        data = self.outbox.get(timeout=0.02)
                    except Empty:
                        pass
                    else:
                        if port.write(data) != len(data):
                            raise IOError("串口写入不完整")
                        self.traffic.emit(True, data)
                    if n := port.in_waiting:
                        data = port.read(min(n, 32768))
                        if data:
                            self.traffic.emit(False, data)
        except Exception as exc:
            self.error.emit(str(exc))


class Terminal(Page):
    def __init__(self):
        super().__init__()
        self.worker = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.send)
        self.port = combo([])
        self.port.setMinimumWidth(230)
        self.refresh = button("刷新", self.populate)
        self.toggle = button("打开串口", self.switch, "primary")
        self.baud = combo([115200, 9600, 19200, 38400, 57600, 230400, 460800, 921600])
        self.baud.setEditable(True)
        self.bits = combo([8, 7, 6, 5])
        self.stop = combo([1, 1.5, 2])
        self.parity = combo(["无", "奇", "偶", "标记", "空格"])
        self.encoding = combo(["UTF-8", "GBK", "ASCII"])
        self.encoding.currentIndexChanged.connect(self.reset_decoder)
        self.inputs = [self.port, self.baud, self.bits, self.stop, self.parity, self.refresh]
        self.panel.addLayout(row(label("串口调试", "title"), self.status, None, self.port,
                                 self.refresh, self.toggle))
        self.panel.addLayout(row(field("波特率", self.baud), field("数据位", self.bits),
                                 field("校验", self.parity), field("停止位", self.stop),
                                 field("文本编码", self.encoding)))
        self.hex_rx = QCheckBox("HEX 接收")
        self.hex_rx.toggled.connect(self.reset_decoder)
        self.time = QCheckBox("时间戳")
        self.echo = QCheckBox("显示发送")
        self.echo.setChecked(True)
        self.stats = label("")
        area = self.console("收发记录", self.hex_rx, self.time, self.echo, self.stats)
        self.log.setPlaceholderText("选择实际 COM 口，或使用本地回环测试收发")
        self.entry = QPlainTextEdit()
        self.entry.setFixedHeight(66)
        self.entry.setPlaceholderText("输入文本，或开启 HEX 发送后输入 AA 55 01")
        self.hex_tx = QCheckBox("HEX 发送")
        self.crlf = QCheckBox("追加 CRLF")
        self.repeat = QCheckBox("定时发送")
        self.period = number(20, 3600000, 1000)
        self.period.setSuffix(" ms")
        self.period.valueChanged.connect(self.timer.setInterval)
        self.repeat.toggled.connect(self.schedule)
        self.go = button("发送", self.send, "primary")
        area.addWidget(self.entry)
        area.addLayout(row(self.hex_tx, self.crlf, self.repeat, self.period, None,
                           button("计数清零", self.reset), self.go))
        self.populate()
        self.reset()
        self.closed()

    def populate(self):
        last = self.port.currentData()
        self.port.clear()
        for name, desc in serial_link.ports():
            self.port.addItem(desc, name)
        self.port.addItem("本地回环 · 模拟", "loop://")
        self.port.setCurrentIndex(max(0, self.port.findData(last)))

    def reset_decoder(self):
        self.decoder = codecs.getincrementaldecoder(self.encoding.currentText())("replace")

    def reset(self):
        self.tx = self.rx = 0
        self.update_stats()

    def update_stats(self):
        self.stats.setText(f"TX {self.tx}   RX {self.rx}")

    def switch(self):
        if self.worker:
            self.repeat.setChecked(False)
            self.worker.requestInterruption()
            self.toggle.setEnabled(False)
            self.go.setEnabled(False)
            return
        try:
            params = (self.port.currentData(), int(self.baud.currentText()), int(self.bits.currentText()),
                      "NOEMS"[self.parity.currentIndex()], float(self.stop.currentText()))
        except ValueError:
            self.log.appendPlainText("请填写数字波特率")
            return
        for widget in self.inputs:
            widget.setEnabled(False)
        self.reset_decoder()
        self.toggle.setEnabled(False)
        self.status.setText("打开中…")
        self.worker = PortWorker(params)
        self.worker.opened.connect(self.opened)
        self.worker.traffic.connect(self.display)
        self.worker.error.connect(self.error)
        self.worker.finished.connect(self.closed)
        self.worker.start()

    def opened(self):
        self.toggle.setText("关闭串口")
        self.status.setText("模拟回环" if self.port.currentData() == "loop://" else "已打开")
        for widget in self.toggle, self.go, self.repeat:
            widget.setEnabled(True)

    def closed(self):
        self.repeat.setChecked(False)
        self.go.setEnabled(False)
        self.repeat.setEnabled(False)
        for widget in self.inputs + [self.toggle]:
            widget.setEnabled(True)
        self.toggle.setText("打开串口")
        self.status.setText("未打开")
        if self.worker:
            self.worker.deleteLater()
            self.worker = None

    def display(self, sent, data):
        if sent:
            self.tx += len(data)
        else:
            self.rx += len(data)
        self.update_stats()
        if sent and not self.echo.isChecked():
            return
        is_hex = (self.hex_tx if sent else self.hex_rx).isChecked()
        if is_hex:
            text = data.hex(" ").upper()
        elif sent:
            text = data.decode(self.encoding.currentText(), "replace")
        else:
            text = self.decoder.decode(data)
        if not text:
            return
        if sent or is_hex or self.time.isChecked():
            stamp = datetime.now().strftime("%H:%M:%S.%f")[:-3] + "  " if self.time.isChecked() else ""
            self.log.appendPlainText(stamp + ("TX  " if sent else "RX  ") + text.rstrip("\r\n"))
        else:
            self.log.moveCursor(QTextCursor.End)
            if self.log.document().lastBlock().text().startswith("TX  "):
                self.log.insertPlainText("\n")
            self.log.insertPlainText(text)
            if self.log.document().lastBlock().length() > 32768:
                self.log.insertPlainText("\n")

    def error(self, msg):
        self.repeat.setChecked(False)
        self.log.appendPlainText("错误  " + msg)

    def schedule(self, enabled):
        if enabled:
            self.timer.start(self.period.value())
        else:
            self.timer.stop()

    def send(self):
        if self.worker:
            try:
                data = serial_link.encode(self.entry.toPlainText(), self.hex_tx.isChecked(),
                                          self.encoding.currentText(), self.crlf.isChecked())
                self.worker.outbox.put_nowait(data)
            except Full:
                self.error("发送队列已满，请延长发送间隔")
            except ValueError as exc:
                self.error(str(exc))
