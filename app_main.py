# app_main.py
import os
import sys
import traceback

from PyQt6.QtCore import QEvent
from PyQt6.QtWidgets import (QApplication, QDialog, QPushButton, QTextEdit,
                             QVBoxLayout)

from cfg import JsonData, Static
from system import icon_cache
from system.database import Dbase
from system.items import Filters, Mf, Servers
from system.lang import Lng
from system.runnable import UThreadPool
from system.themes import DarkTreeTheme, LightTreeTheme, ThemeChanger
from widgets._base_widgets import UMainWindow
from widgets.win_new_mf import FirstLoadWin
from widgets.win_img_search import WinImgSearch
from widgets.win_main import WinMain


class System_:

    @classmethod
    def catch_error_in_app(cls, exctype, value, tb) -> None:

        if exctype == RuntimeError:
            # в приложении мы игнорируем эту ошибку
            return

        ERROR = "".join(traceback.format_exception(exctype, value, tb))
        ABOUT = [
            "Отправьте это сообщение в telegram @evlosh",
            "или на почту loshkarev@miuz.ru"
        ]
        ABOUT = " ".join(ABOUT)
        STARS = "*" * 40
        SUMMARY_MSG = "\n".join([ERROR, STARS, ABOUT])

        d = QDialog()
        d.setWindowTitle("Ошибка")
        l = QVBoxLayout(d)

        txt = QTextEdit()
        txt.setReadOnly(True)
        txt.setPlainText(SUMMARY_MSG)
        l.addWidget(txt)

        l.addWidget(QPushButton("Закрыть", clicked=d.close))
        d.resize(500, 400)
        d.exec()

    def catch_error_in_proj(exctype, value, tb):
        if exctype == RuntimeError:
            try:
                frame = traceback.extract_tb(tb)[0]
                frame = f"{frame.filename}, line {frame.lineno}"
            except Exception:
                frame = ""
            print("Обработан RuntimeError:", frame)
        else:
            sys.__excepthook__(exctype, value, tb)

    @classmethod
    def set_plugin_path(cls) -> bool:
        # lib folder appears when we pack this project to .app with py2app
        if os.path.exists("lib"):
            ver = f"{sys.version_info.major}.{sys.version_info.minor}"
            plugin_path = f"lib/python{ver}/PyQt6/Qt6/plugins"
            os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = plugin_path
            return True
        else:
            return False

    @classmethod
    def show_prints(cls):
        """показывает откуда принты"""
        import builtins
        import inspect
        _original_print = print

        def debug_print(*args, **kwargs):
            frame = inspect.currentframe().f_back
            filename = frame.f_code.co_filename
            lineno = frame.f_lineno
            _original_print(f"[{filename}:{lineno}]", *args, **kwargs)
        builtins.print = debug_print


class App(QApplication):
    def __init__(self, argv: list) -> None:
        super().__init__(argv)
        self.argv = argv
        self.validate()

    def validate(self):
        if os.path.exists(Static.MIUZ_ZIP):
            print("===== miuz.zip ЕСТЬ =====")

        # валидация путей
        Static.APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
        Static.HASHDIR.mkdir(parents=True, exist_ok=True)
        Static.DB_FILE.touch(exist_ok=True)

        print(Static.APP_DATA_DIR)

        # перекрашенные иконки до ThemeChanger.init, чтобы QSS увидел готовые файлы
        icon_cache.init(
            default_color=DarkTreeTheme.icon_color,
            theme_colors={DarkTreeTheme.icon_color, LightTreeTheme.icon_color},
        )

        # конфиг
        if not Static.CFG_JSON.exists():
            JsonData.write_json_data()
        # валидация cfg
        # data = JsonData.validate()
        # if data:
        #     JsonData.json_to_app(data)
        JsonData.json_to_app()

        # язык
        Lng.init_lang(JsonData.lng_index)

        # фильтры
        Static.FILTERS_JSON.touch(exist_ok=True)
        data = Filters.validate_json()
        if data:
            Filters.json_to_app(data)
        else:
            Filters.json_to_app(Static.DEFAULT_FILTERS)

        # сервера
        Static.SERVERS_JSON.touch(exist_ok=True)
        data = Servers.validate_json()
        if data:
            Servers.json_to_app(data)

        # mf, самое важное
        Static.MF_JSON.touch(exist_ok=True)
        data = Mf.validate_json()
        if data is not None:
            Mf.json_to_app(data)
            Mf.current_mf = Mf.items[0]
            # инициация приложения
            Dbase.init()
            # Dbase.vacuum()
            # mark("vacuum")
            ThemeChanger.init()
            UThreadPool.init()
            self.create_app()
        else:
            ThemeChanger.init()
            self.first_load_win = FirstLoadWin()
            self.first_load_win.show()

    def create_app(self):
        # System_.show_prints()
        self.win_main = WinMain(self.argv)
        self.win_main.center_screen()
        self.win_main.show()

    def event(self, e: QEvent) -> bool:
        if e.type() == QEvent.Type.ApplicationActivate:
            for win in UMainWindow.win_list:
                if isinstance(win, WinImgSearch):
                    continue
                win.raise_()
                win.show()
        return super().event(e)


def run(argv: list) -> int:
    if "print" in argv:
        print("Включено отслеживание print")
        System_.show_prints()

    # plugin path должен быть задан до создания QApplication
    if System_.set_plugin_path():
        sys.excepthook = System_.catch_error_in_app

    app = App(argv=argv)
    return app.exec()