# app_main.py
import os
import sys

from PyQt6.QtCore import QEvent
from PyQt6.QtWidgets import QApplication

from cfg import JsonData, Static
from system import icon_cache
from system.database import Dbase
from system.errors import install_excepthook
from system.items import Filters, Mf, Servers
from system.lang import Lng
from system.runnable import UThreadPool
from system.themes import DarkTreeTheme, LightTreeTheme, ThemeChanger
from widgets._base_widgets import UMainWindow
from widgets.win_img_search import WinImgSearch
from widgets.win_main import WinMain
from widgets.win_mf_edit import FirstLoadWin


class System_:

    @classmethod
    def set_plugin_path(cls) -> bool:
        # папка lib появляется при сборке в .app через py2app
        if os.path.exists("lib"):
            ver = f"{sys.version_info.major}.{sys.version_info.minor}"
            plugin_path = f"lib/python{ver}/PyQt6/Qt6/plugins"
            os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = plugin_path
            return True
        return False

    @classmethod
    def show_prints(cls):
        """Показывает, откуда вызван print."""
        import builtins
        import inspect
        _original_print = print

        def debug_print(*args, **kwargs):
            frame = inspect.currentframe().f_back
            _original_print(f"[{frame.f_code.co_filename}:{frame.f_lineno}]", *args, **kwargs)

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

        # перекрашенные иконки до ThemeChanger.init, чтобы QSS увидел готовые файлы
        icon_cache.init(
            default_color=DarkTreeTheme.icon_color,
            theme_colors={DarkTreeTheme.icon_color, LightTreeTheme.icon_color},
        )

        # конфиг
        if not Static.CFG_JSON.exists():
            JsonData.write_json_data()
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
            Dbase.init()
            ThemeChanger.init()
            UThreadPool.init()
            self.create_app()
        else:
            ThemeChanger.init()
            self.first_load_win = FirstLoadWin()
            self.first_load_win.show()

    def create_app(self):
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
    System_.set_plugin_path()
    # глобальный перехват ошибок ставим до создания App, чтобы поймать и ошибки инициализации
    install_excepthook()

    app = App(argv=argv)
    return app.exec()