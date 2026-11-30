# -*- coding: utf-8 -*-

"""
    python setup.py py2app
"""

import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from setuptools import setup

from cfg import Static

PROJECT_DIR = Path(__file__).resolve().parent

# ****************** DON'T CHANGE IT ******************


def remove_trash():
    for i in ("build", ".eggs", "dist"):
        shutil.rmtree(i, ignore_errors=True)


def move_app_to_desktop(appname: str):
    desktop = Path.home() / "Desktop"
    dest = desktop / f"{appname}.app"
    src = Path("dist") / f"{appname}.app"
    try:
        if dest.exists():
            shutil.rmtree(dest)
    except Exception as e:
        print(e)
    try:
        shutil.move(src, dest)
    except Exception as e:
        print(e)
    try:
        subprocess.Popen(["open", "-R", dest])
    except Exception as e:
        print(e)


def include_files(source_dir: Path, exclude_dirs: frozenset[str] = frozenset()):
    """Список (папка_в_Resources, [файлы]). Пути относительны папки проекта."""
    data_files = []
    source_dir = Path(source_dir).resolve()
    for root, dirs, files in os.walk(source_dir):
        dirs[:] = [d for d in dirs if d not in exclude_dirs]
        root_path = Path(root)
        clean = [str(root_path / f) for f in files if f != ".DS_Store"]
        if clean:
            target = root_path.relative_to(PROJECT_DIR).as_posix()
            data_files.append((target, clean))
    return data_files


def _clean_db_copy(src_db: Path, tmp_dir: Path) -> Path:
    """Копия БД с очищенной таблицей properties. Оригинал не меняется."""
    db_table = "properties"
    copy_db = tmp_dir / src_db.name

    src = sqlite3.connect(f"{src_db.resolve().as_uri()}?mode=ro", uri=True)
    dst = sqlite3.connect(copy_db)
    try:
        src.backup(dst)  # согласованная копия, в том числе при WAL
    finally:
        src.close()

    try:
        dst.execute(f"DELETE FROM {db_table}")
        dst.commit()
        dst.execute("VACUUM")
    finally:
        dst.close()

    return copy_db


# кэш перекрашенных иконок создаётся при запуске, в сборку не нужен
PACK_EXCLUDE_DIRS = frozenset({"icon_cache"})


def pack_files() -> Path:
    root = Static.APP_DATA_DIR
    db_file = Static.DB_FILE
    dest = Static.MIUZ_ZIP
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest.unlink()

    # служебные файлы SQLite не нужны: в архиве только сама БД
    db_side_files = {db_file.name, f"{db_file.name}-wal", f"{db_file.name}-shm", f"{db_file.name}-journal"}

    with tempfile.TemporaryDirectory() as tmp:
        clean_db = _clean_db_copy(db_file, Path(tmp))

        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
            for path in sorted(root.rglob("*")):
                rel = path.relative_to(root)
                if any(part in PACK_EXCLUDE_DIRS for part in rel.parts):
                    continue
                if not path.is_file() or path.name == ".DS_Store":
                    continue
                if path.parent == root and path.name in db_side_files and path.name != db_file.name:
                    continue

                arcname = rel.as_posix()
                if path.resolve() == db_file.resolve():
                    zf.write(clean_db, arcname)
                else:
                    zf.write(path, arcname)

    return dest


# ****************** YOUR DATA ******************

AUTHOR = "Evgeny Loshkarev"
SHORT_AUTHOR_NAME = "Evlosh"
COMPANY = "MIUZ Diamonds"
APP_NAME = Static.APP_NAME
APP_VER = str(Static.APP_VERSION)
ICON_PATH = Static.APP_ICONS / "icon.icns"
MAIN_FILES = ["start.py"]  # SINGLE OR MULTIPLE PYTHON FILES

if not ICON_PATH.exists():
    raise Exception("setup py, icon icns not exists")


# ****************** DON'T CHANGE IT ******************

YEAR = datetime.now().year
BUNDLE_ID = f"com.{SHORT_AUTHOR_NAME}.{APP_NAME}"
PY2APP = "py2app"

OPTIONS = {
    "iconfile": str(ICON_PATH),
    "excludes": ["setuptools"],
    "includes": ["numpy", "cv2"],
    "packages": ["numpy", "cv2"],
    "plist": {
        "CFBundleName": APP_NAME,
        "CFBundleShortVersionString": APP_VER,
        "CFBundleVersion": APP_VER,
        "CFBundleIdentifier": BUNDLE_ID,
        "NSHumanReadableCopyright": (
            f"Created by {AUTHOR}"
            f"\nCopyright © {YEAR} {COMPANY}."
            f"\nAll rights reserved."
        ),
    },
}


sys.argv.append(PY2APP)

try:
    remove_trash()
    answer = input("1 - обновить и добавить miuz.zip: ")
    if answer == "1":
        pack_files()

    # список собираем после упаковки, чтобы свежий miuz.zip попал в сборку
    data_files = [
        *include_files(Static.ICONS),
        *include_files(Static.SCRIPTS),
        *include_files(Static.THEMES),
        *include_files(Static.FILES, exclude_dirs=frozenset()),
    ]

    setup(
        app=MAIN_FILES,
        name=APP_NAME,
        data_files=data_files,
        options={PY2APP: OPTIONS},
        setup_requires=[PY2APP],
    )

    move_app_to_desktop(APP_NAME)
    remove_trash()

except Exception as e:
    print(e)
    remove_trash()