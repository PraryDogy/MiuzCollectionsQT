import sys
import traceback
from datetime import datetime

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import (QDialog, QPushButton, QTextEdit,
                             QVBoxLayout)

from cfg import Static

ABOUT_TEXT = "Отправьте это сообщение в telegram @evlosh или на почту loshkarev@miuz.ru"


class ErrorReporter(QObject):
    """Единая точка ошибок. Из фоновых потоков вызывать только через error.emit()."""
    error = pyqtSignal(str)

    _instance = None

    def __init__(self):
        super().__init__()
        self.error.connect(self._show_dialog, Qt.ConnectionType.QueuedConnection)
        self._dialog_open = False

    @classmethod
    def instance(cls) -> "ErrorReporter":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @staticmethod
    def log(text: str) -> None:
        try:
            Static.APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with open(Static.APP_DATA_DIR / "errors.log", "a", encoding="utf-8") as f:
                f.write(f"[{stamp}]\n{text}\n")
        except OSError:
            pass

    def report(self, text: str) -> None:
        self.log(text)
        print(text)
        self.error.emit(text)

    def _show_dialog(self, text: str) -> None:
        # не открываем стопку диалогов: пока один открыт, новые ошибки только в лог
        if self._dialog_open:
            return
        self._dialog_open = True
        try:
            pass
            # d = QDialog()
            # d.setWindowTitle("Ошибка")
            # lay = QVBoxLayout(d)
            # txt = QTextEdit()
            # txt.setReadOnly(True)
            # txt.setPlainText(f"{text}\n{'*' * 40}\n{ABOUT_TEXT}")
            # lay.addWidget(txt)
            # lay.addWidget(QPushButton("Закрыть", clicked=d.close))
            # d.resize(600, 400)
            # d.exec()
        finally:
            self._dialog_open = False


def install_excepthook() -> None:
    """Перехват необработанных исключений в главном потоке и в слотах Qt."""

    def hook(exctype, value, tb):
        text = "".join(traceback.format_exception(exctype, value, tb))
        if exctype is RuntimeError and "deleted" in str(value):
            # виджет уже удалён: пишем в лог, пользователя не беспокоим
            ErrorReporter.log(text)
            print(text)
            return
        ErrorReporter.instance().report(text)

    sys.excepthook = hook