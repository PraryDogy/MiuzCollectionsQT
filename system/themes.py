# system/themes.py
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QTreeWidget

from cfg import JsonData, Static, Themes
from system import icon_cache


# system/themes.py
class TreeTheme:
    """Параметры темы: выделение дерева и списков, цвета иконок.

    Значения выделения должны совпадать с UListWidget::item:selected в QSS.
    Цвета иконок используются при перекраске SVG в коде.
    """
    sel_color = "#000000"
    sel_text = "#ffffff"
    sel_radius = 9
    h_margin = 4
    v_margin = 1

    # цвет всех серых иконок темы, одна заливка без состояний
    icon_color = "#c9d1da"

    @classmethod
    def open_dark_qss(cls):
        with open(Static.THEME_DARK_QSS, "r", encoding="utf-8") as file:
            return file.read()

    @classmethod
    def open_light_qss(cls):
        with open(Static.THEME_LIGHT_QSS, "r", encoding="utf-8") as file:
            return file.read()


class DarkTreeTheme(TreeTheme):
    sel_color = "#22303f"         # UListWidget::item:selected в dark.qss
    sel_text = "#c9d1da"
    sel_radius = 9
    h_margin = 4
    v_margin = 1

    icon_color = "#c9d1da"


class LightTreeTheme(TreeTheme):
    sel_color = "#e3ebf4"         # UListWidget::item:selected в light.qss
    sel_text = "#1f2933"
    sel_radius = 9
    h_margin = 4
    v_margin = 1

    icon_color = "#1c3352"


class ThemeChanger:
    tree_theme: type[TreeTheme] = DarkTreeTheme

    @classmethod
    def init(cls):
        app: QApplication = QApplication.instance()

        try:
            app.styleHints().colorSchemeChanged.disconnect(cls._on_system_theme_changed)
        except TypeError:
            pass

        if JsonData.theme == Themes.theme_auto:
            app.styleHints().colorSchemeChanged.connect(cls._on_system_theme_changed)
            cls._apply_system_theme()

        elif JsonData.theme == Themes.theme_dark:
            cls._apply_theme(Static.THEME_DARK_QSS, DarkTreeTheme)

        elif JsonData.theme == Themes.theme_light:
            cls._apply_theme(Static.THEME_LIGHT_QSS, LightTreeTheme)

    @classmethod
    def _on_system_theme_changed(cls):
        cls._apply_system_theme()

    @classmethod
    def _apply_system_theme(cls):
        app: QApplication = QApplication.instance()

        if app.styleHints().colorScheme() == Qt.ColorScheme.Dark:
            cls._apply_theme(Static.THEME_DARK_QSS, DarkTreeTheme)
        else:
            cls._apply_theme(Static.THEME_LIGHT_QSS, LightTreeTheme)

    @classmethod
    def _apply_theme(cls, qss_path, tree_theme):
        app: QApplication = QApplication.instance()

        with open(qss_path, "r", encoding="utf-8") as f:
            qss = icon_cache.resolve_qss(f.read(), tree_theme.icon_color)
        app.setStyleSheet(qss)

        icon_cache.set_current_color(tree_theme.icon_color)
        cls.tree_theme = tree_theme
        cls._repaint_trees()

    @classmethod
    def _repaint_trees(cls):
        app: QApplication = QApplication.instance()
        for w in app.allWidgets():
            if isinstance(w, QTreeWidget):
                w.viewport().update()

    @classmethod
    def current_theme(cls) -> str:
        """'light' или 'dark' для текущей темы."""
        return "light" if cls.tree_theme is LightTreeTheme else "dark"