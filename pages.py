import json
from collections import deque
from datetime import datetime
from functools import partial
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import (QLineEdit, QCheckBox, QWidget, QVBoxLayout,
                               QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView)
from adapters import FtdiBus, WchBus, scan_devices
from registers import MemoryBus, Register, parse_hex, parse_address
import jtag
from widgets import Page, field, label, combo, row, button, number, card


class Registers(Page):
    def __init__(self):
        super().__init__()
        self.memory = MemoryBus()
        self.settings = QSettings("KYStudio", "Registers")
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.tick)
        self.repeat = None
        self.pending = None
        self.bus = None
        self.scanned = None
        self.records = deque(maxlen=3000)
        self.location = ""
        self.model = combo([])
        self.model.addItem("模拟设备", ("模拟设备", 0))
        self.model.setMinimumWidth(169)
        self.speed = combo([100, 400])
        self.address = QLineEdit("0xB0")
        self.offset = QLineEdit("FF09")
        self.order = combo(["高字节在前", "低字节在前"])
        self.count = number(1, 256, 1)
        self.data = QLineEdit()
        self.data.setPlaceholderText("写入 HEX，例如 A4")
        self.period = number(50, 3600000, 1000)
        self.period.setSuffix(" ms")
        self.stop_btn = button("停止定时", self.stop, "primary")
        self.stop_btn.hide()
        self.detect = button("扫描设备", self.scan)
        self.toggle = button("连接", self.switch, "primary")
        self.panel.addLayout(row(label("I²C 寄存器", "title"), self.status, None, self.stop_btn,
                                 self.model, self.detect, self.toggle))
        self.editor = QWidget()
        form = QVBoxLayout(self.editor)
        form.setContentsMargins(0, 0, 0, 0)
        form.addLayout(row(field("速率 kHz", self.speed), field("8 位写地址 HEX", self.address),
                           field("寄存器 HEX", self.offset), field("地址字节序", self.order),
                           field("读取字节", self.count)))
        form.addLayout(row(self.data, button("收藏到列表", lambda: self.run(True, save=True)), button("写入", lambda: self.run(True)),
                           button("读取", lambda: self.run(False), "primary"),
                           label("间隔"), self.period,
                           button("定时写", lambda: self.run(True, True)),
                           button("定时读", lambda: self.run(False, True))))
        self.panel.addWidget(self.editor)
        self.lower = QWidget()
        lower = QVBoxLayout(self.lower)
        lower.setContentsMargins(0, 0, 0, 0)
        box = card(lower)
        box.setSpacing(6)
        box.addLayout(row(label("最近 10 条", "title"), label("点击参数行回填"), None))
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["从机 / 寄存器", "写入 HEX", "写", "读"])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(39)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        for i, width in [(0, 119), (2, 58), (3, 58)]:
            self.table.setColumnWidth(i, width)
        self.table.setStyleSheet("QTableWidget{background:white;border:none;gridline-color:#e4ebef} QPushButton{padding:3px}")
        self.table.cellClicked.connect(lambda i, col: self.fill(i))
        box.addWidget(self.table)
        self.lower.setMinimumWidth(385)
        self.columns = [QCheckBox(name) for name in ("时间戳", "适配器", "地址/寄存器")]
        area = self.console("通信记录")
        area.insertLayout(1, row(*self.columns, None))
        for i, check in enumerate(self.columns):
            check.setChecked(self.settings.value(f"columns/{i}", "1") != "0")
            check.toggled.connect(self.refresh_log)
        log_card = self.stack.takeAt(1).widget()
        self.stack.addLayout(row(self.lower, log_card), 1)
        self.stack.itemAt(1).layout().setStretch(1, 1)
        self.model.currentIndexChanged.connect(self.changed)
        self.changed()

    def scan(self):
        def work():
            self.scanned = scan_devices()
            return f"发现 {len(self.scanned)} 个可用 USB 接口" if self.scanned else "未发现可用适配器，请检查驱动和占用"
        self.execute(work)
        self.lock()

    def switch(self):
        if self.repeat:
            self.stop()
        model, idx = self.model.currentData()
        speed = int(self.speed.currentText())
        def change_connection():
            if self.bus:
                self.release()
                return "已断开"
            bus = WchBus(model, idx, speed) if model.startswith("CH") else FtdiBus(model[-1], idx, speed)
            bus.connect()
            self.bus = bus
            return "已连接"
        self.execute(change_connection)
        self.lock()

    def release(self):
        if self.bus:
            bus, self.bus = self.bus, None
            bus.close()

    def changed(self):
        if self.model.currentIndex() < 0:
            return
        model, idx = self.model.currentData()
        self.speed.setEnabled(bool(self.model.currentIndex()))
        self.data.clear()
        self.lock()
        self.key = f"history/{model}/{idx}"
        try:
            entries = json.loads(self.settings.value(self.key, "[]"))
            self.history = [x for x in entries if isinstance(x, list) and len(x)==6
                            and all(type(v) is int for v in x[:5]) and x[2] in (0,1)
                            and self.speed.findText(str(x[4])) >= 0 and isinstance(x[5], str)][:10]
        except (ValueError, TypeError):
            self.history = []
        self.render()

    def render(self):
        self.table.setRowCount(0)
        for i, (addr, reg, order, size, speed, data) in enumerate(self.history):
            self.table.insertRow(i)
            for col, text in enumerate((f"{addr*2:02X} / {reg:04X} "+("低" if order else "高"), data or "—")):
                item = QTableWidgetItem(text)
                item.setToolTip(f"{speed} kHz · 读 {size} 字节 · {data}")
                self.table.setItem(i, col, item)
            for col, write in [(2, True), (3, False)]:
                b = button("写" if write else f"读 {size}", partial(self.replay, i, write))
                b.setEnabled(not write or bool(data))
                self.table.setCellWidget(i, col, b)

    def fill(self, i):
        addr, reg, order, size, speed, data = self.history[i]
        self.address.setText(f"0x{addr*2:02X}")
        self.offset.setText(f"{reg:04X}")
        self.order.setCurrentIndex(order)
        self.count.setValue(size)
        self.speed.setCurrentText(str(speed))
        self.data.setText(data)

    def replay(self, i, write):
        self.fill(i)
        self.run(write, replay=True)

    def stop(self):
        self.timer.stop()
        self.repeat = None
        if not self.job:
            self.location = ""
        self.stop_btn.hide()
        self.status.setText("停止中…" if self.job else "已停止")
        self.lock()

    def lock(self):
        enabled = not self.job and not self.repeat
        self.editor.setEnabled(enabled)
        self.table.setEnabled(enabled)
        self.model.setEnabled(enabled and not self.bus)
        self.detect.setEnabled(enabled and not self.bus)
        self.toggle.setEnabled(bool(self.model.currentIndex()) and not self.job)
        self.toggle.setText("断开" if self.bus else "连接")
        if enabled:
            self.status.setText("已连接" if self.bus else ("未连接" if self.model.currentIndex() else "模拟模式"))

    def clear_log(self):
        self.records.clear()
        super().clear_log()

    def format_record(self, record):
        prefix = [value for check, value in zip(self.columns, record) if check.isChecked() and value]
        return "  ".join(prefix + [record[-1]])

    def refresh_log(self):
        for i, check in enumerate(self.columns):
            self.settings.setValue(f"columns/{i}", "1" if check.isChecked() else "0")
        self.log.setPlainText("\n".join(map(self.format_record, self.records)))
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

    def tick(self):
        if self.repeat and not self.job:
            self.execute(self.repeat)
            self.lock()
            self.panel.parentWidget().setEnabled(True)

    def report(self, ok, msg):
        stamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        source = self.model.currentText() if self.scanned is None else ""
        record = (stamp, source, self.location, msg if ok else "错误  " + msg)
        self.records.append(record)
        self.log.appendPlainText(self.format_record(record))
        if not self.repeat or not ok:
            self.location = ""
        if not ok:
            self.stop()
            self.status.setText("失败 · 已停止")
        elif self.pending:
            entry = self.pending
            if entry not in self.history:
                self.history = [entry] + self.history[:9]
                self.render()
            self.settings.setValue(self.key, json.dumps(self.history))
        self.pending = None

    def done(self):
        super().done()
        if self.scanned is not None:
            previous = self.model.currentData()
            self.model.blockSignals(True)
            self.model.clear()
            self.model.addItem("模拟设备", ("模拟设备", 0))
            for model, idx in self.scanned:
                self.model.addItem(f"{model} #{idx}", (model, idx))
            self.model.setCurrentIndex(self.scanned.index(previous)+1 if previous in self.scanned else int(bool(self.scanned)))
            self.model.blockSignals(False)
            self.scanned = None
            self.changed()
        if not self.repeat:
            self.location = ""
        self.lock()
        if self.repeat:
            self.status.setText(self.mode)
            self.timer.start(self.period.value())

    def run(self, write, timed=False, replay=False, save=False):
        if self.job or self.repeat:
            return
        model, _ = self.model.currentData()
        speed = int(self.speed.currentText())
        order, size = self.order.currentIndex(), self.count.value()
        try:
            reg = Register(parse_address(self.address.text()), int(self.offset.text(), 16),
                           ["big", "little"][order])
            if save:
                write = bool(self.data.text().strip())
            data = parse_hex(self.data.text()) if write else None
            reg.validate(size, data)
        except ValueError as exc:
            self.report(False, "请输入有效的十六进制地址" if "invalid literal" in str(exc) else str(exc))
            return
        bus = self.bus if self.model.currentIndex() else self.memory
        self.location = f"{reg.device*2:02X}/{reg.offset:04X}"
        self.address.setText(f"0x{reg.device*2:02X}")
        payload = data.hex(" ").upper() if data else ""
        key = [reg.device, reg.offset, order, size, speed]
        if save:
            self.pending = key + [payload]
            self.report(True, "已加入列表，未发送")
            return
        if not bus:
            self.report(False, "请先连接适配器")
            return
        if bus is not self.memory:
            bus.khz = speed

        def transfer():
            tx, rx = reg.run(bus, size, data)
            result = "已发送" if write else f"Sr {reg.device*2+1:02X}  RX  {rx.hex(' ').upper()}"
            note = "（长包未逐字节检查 ACK）" if model == "CH341" and (len(tx)>12 or len(rx)>28) else ""
            return f"TX {reg.device*2:02X} {tx.hex(' ').upper()}  {result}{note}"

        if not replay and not (not write and any(x[:5]==key for x in self.history)):
            self.pending = key + [payload]
        if timed:
            self.mode = ("定时写" if write else "定时读") + f" · {self.period.value()} ms"
            self.repeat = transfer
            self.stop_btn.show()
            self.tick()
        else:
            self.execute(transfer)
            self.lock()


class Jtag(Page):
    def __init__(self):
        super().__init__()
        self.probe = combo(jtag.PROBES)
        self.index = number(0, 15, 0)
        self.speed = combo([100, 500, 1000])
        self.panel.addLayout(row(label("JTAG 通路检测", "title"), None, self.status))
        self.panel.addLayout(row(field("适配器 / 驱动", self.probe), field("沁恒设备编号", self.index),
                                 field("OpenOCD 时钟 · kHz", self.speed)))
        self.info = label("")
        self.panel.addWidget(self.info)
        self.panel.addLayout(row(label("请连接 TCK、TMS、TDI、TDO 和 GND，并给目标板供电。"),
                                 None, button("扫描 IDCODE", self.run, "primary")))
        self.console("扫描结果")
        self.log.setPlaceholderText("扫描会复位 TAP 并读取 IDCODE，不执行擦除或烧录。")
        self.probe.currentIndexChanged.connect(self.changed)
        self.changed()

    def changed(self):
        native = self.probe.currentText() == jtag.NATIVE
        self.index.setEnabled(native)
        self.speed.setEnabled(not native)
        self.status.setText("待扫描")
        self.info.setText("使用沁恒官方驱动，最低时钟档位。CH347T 请切到模式 3。" if native else
                          "OpenOCD 使用 libusb，请仅连接一个匹配的探针，并检查该接口的驱动绑定。")

    def run(self):
        args = self.probe.currentText(), self.index.value(), self.speed.currentText()
        self.log.appendPlainText(f"正在扫描   {args[0]}")
        self.execute(lambda: jtag.scan(*args))

    def report(self, ok, msg):
        super().report(ok, msg)
        self.status.setText("读到 IDCODE" if ok else "未确认通路")
