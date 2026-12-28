from datetime import datetime
from pathlib import Path
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame,
                               QComboBox, QPushButton, QPlainTextEdit, QFileDialog,
                               QSpinBox, QMessageBox)

STYLE = """
QWidget {color:#192f48; font:14px 'Microsoft YaHei UI';}
#window {background:#f2f5f9}
#card {background:white;border:1px solid #dae2ed;border-radius:12px}
#brand {font:bold 19px 'Segoe UI';color:#132f4c}
#logo {background:#12675f;color:white;font:bold 16px 'Segoe UI';border-radius:9px;padding:8px}
#title {font-weight:bold;font-size:16px}
#muted {color:#536980;font-size:13px}
#badge {background:#d8f1eb;color:#086355;border-radius:7px;padding:6px 12px;font-weight:bold}
QLineEdit,QComboBox,QPlainTextEdit {background:white;border:1px solid #cdd8e3;border-radius:6px;padding:7px;selection-background-color:#087c70}
QComboBox,QLineEdit {min-height:21px}
QLineEdit,QPlainTextEdit {font:15px Consolas,'Microsoft YaHei UI'}
QLineEdit:focus,QComboBox:focus,QPlainTextEdit:focus {border:1px solid #098779}
QComboBox QAbstractItemView {background:white;selection-background-color:#d8f1eb;selection-color:#105e54}
QPushButton {border:1px solid #ccd7e2;border-radius:7px;background:white;padding:8px 15px;font-weight:bold}
QPushButton:hover {background:#e5f3f1;color:#106960}
QPushButton#primary {background:#08796c;border:1px solid #08796c;color:white}
QPushButton#primary:hover {background:#06665b}
QPushButton#nav {border:0;background:transparent;color:#526781;padding:10px 18px}
QPushButton#nav:checked {color:#08665c;background:#d9eee9}
QPushButton#nav:hover {background:#e5eeef}
QPushButton:disabled,QPushButton#primary:disabled,QComboBox:disabled,QSpinBox:disabled {color:#93a0af;background:#f3f6fa;border-color:#e2e8ef}
QPlainTextEdit#log {background:#132638;color:#d5eee9;padding:12px;border:none;border-radius:8px;font:14px Consolas,'Microsoft YaHei UI'}
QCheckBox {spacing:6px}
"""


def label(text, style="muted"):
    w = QLabel(text)
    w.setObjectName(style)
    return w


def combo(items):
    w = QComboBox()
    w.addItems(list(map(str, items)))
    return w


def number(lo, hi, default):
    w = QSpinBox()
    w.setMinimumHeight(37)
    w.setRange(lo, hi)
    w.setValue(default)
    return w


def button(text, fn, style=""):
    b = QPushButton(text)
    b.setObjectName(style)
    b.clicked.connect(fn)
    return b


def row(*parts):
    box = QHBoxLayout()
    box.setSpacing(12)
    for p in parts:
        if p is None:
            box.addStretch()
        elif isinstance(p, QVBoxLayout):
            box.addLayout(p, 1)
        else:
            box.addWidget(p)
    return box


def field(name, widget):
    box = QVBoxLayout()
    box.setSpacing(6)
    box.addWidget(label(name))
    box.addWidget(widget)
    return box


def card(parent):
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(20, 16, 20, 18)
    layout.setSpacing(14)
    parent.addWidget(frame)
    return layout


class Job(QThread):
    result = Signal(bool, str)

    def __init__(self, work):
        super().__init__()
        self.work = work

    def run(self):
        try:
            self.result.emit(True, self.work())
        except Exception as exc:
            self.result.emit(False, str(exc) or type(exc).__name__)


class Page(QWidget):
    job = None

    def __init__(self):
        super().__init__()
        self.stack = QVBoxLayout(self)
        self.stack.setContentsMargins(0, 0, 0, 0)
        self.stack.setSpacing(14)
        self.panel = card(self.stack)
        self.status = label("就绪", "badge")

    def console(self, title, *extras):
        area = card(self.stack)
        self.stack.setStretch(self.stack.count()-1, 1)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(3000)
        self.log.setObjectName("log")
        area.addLayout(row(label(title, "title"), *extras, None,
                           button("清空", self.clear_log), button("保存", self.save)))
        area.addWidget(self.log, 1)
        return area

    def clear_log(self):
        self.log.clear()

    def save(self):
        path, _ = QFileDialog.getSaveFileName(self, "保存当前记录", "ky.log", "日志 (*.log *.txt)")
        if path:
            try:
                Path(path).write_text(self.log.toPlainText(), encoding="utf-8-sig")
            except OSError as exc:
                QMessageBox.warning(self, "保存失败", str(exc))

    def report(self, ok, msg):
        stamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        self.log.appendPlainText(f"{stamp}   {'  ' if ok else '错误'}  {msg}")
        self.status.setText("完成" if ok else "未完成")

    def execute(self, work):
        self.panel.parentWidget().setEnabled(False)
        self.status.setText("处理中…")
        self.job = Job(work)
        self.job.result.connect(self.report)
        self.job.finished.connect(self.done)
        self.job.start()

    def done(self):
        self.panel.parentWidget().setEnabled(True)
        self.job.deleteLater()
        self.job = None
