from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QHBoxLayout

from system.icon_cache import gray
from system.items import Mf, Servers
from system.lang import Lng
from system.qrunnable import PathProbe, UThreadPool

from ._base_widgets import (ActiveButton, DarkGroupBox, MfPathWidget,
                            QVBoxLayout, TransparentLabel,
                            TransparentWidget, UMainWindow, UPushButton)
from .win_servers import ServersWin


class WinSmb(UMainWindow):
    applied = pyqtSignal()
    CHECK_MS = 1500
    AUTOCLOSE = True
    CLOSE_DELAY_MS = 1000   # пауза, чтобы пользователь увидел смену статуса перед закрытием

    def __init__(self, mf: Mf):
        super().__init__()
        self.mf = mf
        self._user_control = False  # пользователь выбрал путь (обзор или drop)
        self._dialog_open = False   # диалог обзора открыт прямо сейчас
        self._closing = False       # закрытие запланировано
        self._finished = False      # _finish уже выполнен
        self._probe_busy = False    # в фоне уже идёт проверка
        self._apply_requested = False  # нажата «Применить», ждём результат

        self.set_close_only()
        self.set_always_on_top()
        self.setWindowTitle(Lng.attention)

        content_box = DarkGroupBox()
        content_lay = QVBoxLayout(content_box)
        content_lay.setContentsMargins(5, 5, 5, 5)
        content_lay.setSpacing(7)
        self.central_layout.addWidget(content_box)

        self.title_widget = TransparentLabel(mf.mf_alias)
        self.title_widget.set_style("regular", "big", "bold")
        self.title_widget.setContentsMargins(5, 0, 5, 0)
        content_lay.addWidget(self.title_widget)

        self.path_widget = MfPathWidget(mf)
        content_lay.addWidget(self.path_widget)

        btns_wid = TransparentWidget()
        self.central_layout.addWidget(btns_wid)
        btns_lay = QHBoxLayout(btns_wid)
        btns_lay.setContentsMargins(0, 0, 0, 0)
        btns_lay.setSpacing(5)

        if Servers.items:
            self.servers_btn = UPushButton(Lng.connections)
            self.servers_btn.setIcon(QIcon(str(gray("connections.svg"))))
            self.servers_btn.clicked.connect(self.open_servers)
            btns_lay.addWidget(self.servers_btn)

        else:
            search_btn = UPushButton(Lng.find_catalog)
            search_btn.setIcon(QIcon(str(gray("magnifier.svg"))))
            search_btn.clicked.connect(lambda: self.path_widget.dialog_dir())
            btns_lay.addWidget(search_btn)

        btns_lay.addStretch()

        cancel_btn = UPushButton(Lng.cancel)
        cancel_btn.clicked.connect(lambda: self._finish(restart=False))
        btns_lay.addWidget(cancel_btn)

        self.ok_btn = ActiveButton(Lng.apply)
        self.ok_btn.clicked.connect(self.ok_cmd)
        btns_lay.addWidget(self.ok_btn)

        self.path_widget.user_busy.connect(self._on_user_busy)
        self.path_widget.changed.connect(self._on_user_changed)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(self.CHECK_MS)

        self.path_widget.relink_silently()
        self.adjustSize()
        self.setFixedWidth(390)
        self.set_fixed_height_wraps()

    # --- Фоновая проверка доступности ---

    def _current_path(self) -> str | None:
        return self.path_widget.draft_mf_path or self.mf.mf_path

    def _probe(self, path: str | None):
        if not path or self._probe_busy:
            return
        self._probe_busy = True
        task = PathProbe(path)
        task.sigs.done.connect(self._on_probe_done)
        UThreadPool.start(task)

    def _on_probe_done(self, path: str, ok: bool):
        self._probe_busy = False

        # путь изменился, пока шла проверка: результат устарел, проверяем текущий
        current = self._current_path()
        if path != current:
            self._probe(current)
            return

        self.path_widget.set_availability(path, ok)

        if self._apply_requested:
            self._apply_requested = False
            self.ok_btn.setEnabled(True)
            if ok:
                MfPathWidget.apply_path(self.mf, path)
                self.path_widget.show_found_alert()
                self._finish(restart=True)
            else:
                # _path_exists уже берёт результат из кэша
                self.path_widget.validate_and_show_win()
            return

        # автозакрытие: каталог появился сам
        if ok and not (self._user_control or self._dialog_open or self._closing):
            self._closing = True
            self._timer.stop()
            if self.AUTOCLOSE:
                QTimer.singleShot(self.CLOSE_DELAY_MS, lambda: self._finish(restart=True))

    # --- Обработчики ---

    def _on_user_busy(self, busy: bool):
        self._dialog_open = busy

    def _on_user_changed(self):
        # пользователь выбрал путь через обзор или drop: авто-закрытие больше не нужно
        self._user_control = True
        self._probe(self.path_widget.draft_mf_path)

    def _tick(self):
        if self._user_control or self._dialog_open or self._closing:
            return
        self._probe(self._current_path())

    def _finish(self, restart: bool):
        if self._finished:
            return
        self._finished = True
        self._timer.stop()
        if restart:
            self.applied.emit()
        self.deleteLater()

    def closeEvent(self, a0):
        self._finish(restart=False)
        super().closeEvent(a0)

    def open_servers(self):
        self.servers_win = ServersWin()
        self.servers_win.center_to_parent(self)
        self.servers_win.show()

    def ok_cmd(self):
        self._apply_requested = True
        self.ok_btn.setEnabled(False)   # защита от повторного нажатия, пока идёт проверка
        self._probe(self._current_path())

    def keyPressEvent(self, a0):
        if a0.key() == Qt.Key.Key_Escape:
            self._finish(restart=False)
            return
        super().keyPressEvent(a0)