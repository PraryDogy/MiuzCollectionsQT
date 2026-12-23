import json
import os
import sys
from datetime import datetime
from pathlib import Path


import os
import sys
from pathlib import Path


def _resources_root() -> Path:
    """Папка ресурсов.

    В собранном .app модули лежат в Contents/Resources/lib/python311.zip,
    поэтому ищем папку Resources среди родителей файла модуля.
    При запуске из исходников возвращаем папку проекта.
    """
    here = Path(os.path.abspath(__file__))
    for parent in here.parents:
        if parent.name == "Resources" and parent.parent.name == "Contents":
            return parent

    exe = Path(os.path.abspath(sys.executable))
    if exe.parent.name == "MacOS" and exe.parent.parent.name == "Contents":
        return exe.parent.parent / "Resources"

    return here.parent


RES = _resources_root()


class Themes:
    theme_auto = "auto"
    theme_dark = "dark"
    theme_light = "light"


class Static:
    APP_VERSION = 7.15
    APP_NAME = "Collections"
    THUMBS_LOAD_LIMIT = 100
    
    # 1. Базовая папка приложения (сразу делаем объектом Path)
    APP_DATA_DIR = Path(os.path.expanduser("~")) / "Library" / "Application Support" / APP_NAME

    # 2. Файлы и папки внутри APP_DATA_DIR (используем оператор /)
    CFG_JSON = APP_DATA_DIR / "cfg.json"
    DB_FILE = APP_DATA_DIR / "db.db"
    HASHDIR = APP_DATA_DIR / "hashdir"
    MF_JSON = APP_DATA_DIR / "mf.json"
    FILTERS_JSON = APP_DATA_DIR / "filters.json"
    SERVERS_JSON = APP_DATA_DIR / "servers.json"

    # 3. Ресурсы самого приложения (относительные пути)
    SCRIPTS = RES / "scripts"
    SCRIPTS_REVEAL_FILES = SCRIPTS / "reveal_files.scpt"

    ICONS = RES / "icons"

    THEMES = RES / "themes"
    THEME_DARK_QSS = THEMES / "dark.qss"
    THEME_LIGHT_QSS = THEMES / "light.qss"

    # Подпапки для иконок (красиво собираются от базовой папки icons)
    APP_ICONS = ICONS / "app_icons"
    JPEG_ICONS = ICONS / "jpeg_icons"
    GRAY_ICONS = ICONS / "gray"
    COLOR_ICONS = ICONS / "color"

    FILES = RES / "files"

    # максимально возможный размер миниатюры в HASHDIR
    THUMB_MAX_SIZE = 350
    # Фиксированный размер Thumb
    THUMB_WIDTHS = (65, 80, 135, 180)
    # дополнительная широта для разной размерности сетки
    # при очень маленьких thumbs текста мало, для этого доп пространство
    THUMB_OFFSETS = (20, 10, 0, 0)
    GRID_SPACINGS = (1, 2, 5, 5)

    IMAGE_APPS = [
        "preview",
        "photos",
        "photoshop",
        "lightroom",
        "affinity photo",
        "pixelmator",
        "gimp",
        "capture one",
        "dxo photolab",
        "luminar neo",
        "sketch",
        "graphicconverter",
        "imageoptim",
        "snapheal",
        "photoscape",
        "preview",
        "просмотр"
    ]
    DEFAULT_FILTERS = [
        ".jpg",
        ".jpeg",
        ".png",
        ".tiff",
        ".tif",
        ".psd",
        ".psb"
    ]

    DPR = 2


class Dynamic:
    py_date_start: datetime = None
    py_date_end: datetime = None
    loaded_thumbs: int = 0
    current_pixmap_size_index: int = 2
    current_dir: str = os.sep
    sort_by_mod_enabled: bool = True
    word_tags_list: list[str] = []
    favs_tag_enabled: bool = False
    no_subfolders_tag_enabled: bool = False
    img_search_thumb_paths: set[str] = set()
    search_words_list: list[str] = []
    show_together = []

    @classmethod
    def reset_filters(cls):
        cls.py_date_start = None
        cls.py_date_end = None
        cls.word_tags_list = []
        cls.favs_tag_enabled = False
        cls.no_subfolders_tag_enabled = False
        cls.img_search_thumb_paths = set()
        cls.search_words_list = []
        cls.show_together = []

class JsonData:
    app_ver = Static.APP_VERSION
    lng_index = 0
    theme = Themes.theme_auto
    scaner_minutes = 20
    hide_digits_mf_lst = []
    square_thumbs = False
    root_folder_name = False

    @classmethod
    def get_data(cls):
        return {
            "app_ver": cls.app_ver,
            "lng_index": cls.lng_index,
            "theme": cls.theme,
            "scaner_minutes": cls.scaner_minutes,
            "hide_digits_mf_lst": cls.hide_digits_mf_lst,
            "square_thumbs": cls.square_thumbs,
            "root_folder_name": cls.root_folder_name,
        }
    
    @classmethod
    def json_to_app(cls):
        try:
            with open(Static.CFG_JSON, "r", encoding="utf-8") as file:
                data: dict = json.load(file)
            for k, v in data.items():
                setattr(cls, k, v) if hasattr(cls, k) else None
            if JsonData.theme not in (Themes.theme_auto, Themes.theme_dark, Themes.theme_light):
                JsonData.theme = Themes.theme_auto
        except Exception as e:
            print("Cfg json to app error",e)
    
    @classmethod
    def write_json_data(cls):
        with open(Static.CFG_JSON, "w", encoding="utf-8") as file:
            json.dump(cls.get_data(), file, ensure_ascii=False, indent=4)
