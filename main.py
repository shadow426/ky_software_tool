import sys
from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout, QStackedWidget, QButtonGroup
from PySide6.QtCore import QTimer
from pages import Registers, Jtag
from terminal import Terminal
from widgets import STYLE, row, label, button


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("window")
        self.setWindowTitle("KY Studio  ·  芯片调试助手")
        self.resize(1080, 696)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 22)
        layout.setSpacing(18)
        header = row(label("KY", "logo"), label("KY Studio", "brand"), None)
        self.tabs = QStackedWidget()
        self.group = QButtonGroup(self)
        self.serial = Terminal()
        self.i2c = Registers()
        self.jtag = Jtag()
        for i, (name, page) in enumerate([("I²C 寄存器", self.i2c), ("串口助手", self.serial),
                                          ("JTAG 检测", self.jtag)]):
            self.tabs.addWidget(page)
            b = button(name, lambda checked, n=i: self.tabs.setCurrentIndex(n), "nav")
            b.setCheckable(True)
            self.group.addButton(b, i)
            b.setChecked(i == 0)
            header.addWidget(b)
        layout.addLayout(header)
        layout.addWidget(self.tabs)
        self.tabs.currentChanged.connect(self.sync_busy)
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.sync_busy)
        self.poll.start(100)

    def sync_busy(self):
        if self.tabs.currentWidget() != self.i2c and self.i2c.repeat:
            self.i2c.stop()
        self.i2c.setEnabled(self.jtag.job is None)
        self.jtag.setEnabled(self.i2c.job is None)

    def closeEvent(self, event):
        self.i2c.stop()
        if self.serial.worker:
            self.serial.repeat.setChecked(False)
            self.serial.worker.requestInterruption()
        if self.serial.worker or self.i2c.job or self.jtag.job:
            self.setEnabled(False)
            event.ignore()
            QTimer.singleShot(100, self.close)
        else:
            self.i2c.release()
            event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    window = Window()
    if "--self-test" in sys.argv:
        from diagnostics import check
        sys.exit(check(window, app))
    window.show()
    sys.exit(app.exec())
