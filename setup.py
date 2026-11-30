# -*- coding: utf-8 -*-

"""
    python setup.py py2app
"""

import sqlite3
import tempfile
import zipfile
from pathlib import Path

from cfg import Static

import os
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from setuptools import setup

from cfg import Static

# ****************** DON'T CHANGE IT ******************


def remove_trash():
    trash = ("build", ".eggs", "dist")
    for i in trash:
        try:
            shutil.rmtree(i)
        except Exception as e:
            continue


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

def include_files(source_dir: Path):
    data_files = []
    for root, dirs, files in os.walk(source_dir):
        if files:
            clean_files = [os.path.join(root, f) for f in files if f != '.DS_Store']
            if clean_files:
                data_files.append((root, clean_files))
    return data_files




def _clean_db_copy(src_db: Path, tmp_dir: Path) -> Path:
    DB_TABLE = "properties"

    """Копия БД с очищенной таблицей properties. Оригинал не меняется."""
    copy_db = tmp_dir / src_db.name

    src = sqlite3.connect(f"file:{src_db}?mode=ro", uri=True)
    dst = sqlite3.connect(copy_db)
    try:
        src.backup(dst)  # согласованная копия, в том числе при WAL
    finally:
        src.close()

    try:
        dst.execute(f"DELETE FROM {DB_TABLE}")
        dst.commit()
        dst.execute("VACUUM")
    finally:
        dst.close()

    return copy_db


def pack_files() -> Path:
    root = Static.APP_DATA_DIR
    db_file = Static.DB_FILE
    dest = Path("./files/miuz.zip")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest.unlink()

    # служебные файлы SQLite не нужны: в архиве только сама БД
    db_side_files = {db_file.name, f"{db_file.name}-wal", f"{db_file.name}-shm", f"{db_file.name}-journal"}

    with tempfile.TemporaryDirectory() as tmp:
        clean_db = _clean_db_copy(db_file, Path(tmp))

        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
            for path in sorted(root.rglob("*")):
                if not path.is_file() or path.name == ".DS_Store":
                    continue
                if path.parent == root and path.name in db_side_files and path.name != db_file.name:
                    continue

                rel = path.relative_to(root).as_posix()
                if path.resolve() == db_file.resolve():
                    zf.write(clean_db, rel)
                else:
                    zf.write(path, rel)

    return dest


# ****************** YOUR DATA ******************

AUTHOR = "Evgeny Loshkarev"  # "Evgeny Loshkarev"
SHORT_AUTHOR_NAME = "Evlosh" # "Evlosh"
COMPANY = "MIUZ Diamonds" # "MIUZ Diamonds"
APP_NAME = Static.APP_NAME
APP_VER = str(Static.APP_VERSION)
ICON_PATH = Static.APP_ICONS / "icon.icns"
MAIN_FILES = ["start.py"] # SINGLE OR MULTIPLE PYTHON FILES

if not ICON_PATH.exists():
    raise Exception ("setup py, icon icns not exists")


DATA_FILES = [
    *include_files(Static.ICONS),
    *include_files(Static.SCRIPTS),
    *include_files(Static.THEMES),
    *include_files(Static.FILES),
    ]

if Static.MIUZ_ZIP.exists():
    DATA_FILES.append(str(Static.MIUZ_ZIP))


# ****************** DON'T CHANGE IT ******************

YEAR = datetime.now().year # CURRENT YEAR
BUNDLE_ID = f"com.{SHORT_AUTHOR_NAME}.{APP_NAME}" # DON'T CHANGE IT
PY2APP = "py2app" # DON'T CHANGE IT

OPTIONS = {
    "iconfile": str(ICON_PATH),
    "excludes": ["setuptools"],
    'includes': ['numpy', 'cv2'],
    "packages": ['numpy', 'cv2'],
    "plist": {
        "CFBundleName": APP_NAME,
        "CFBundleShortVersionString": APP_VER,
        "CFBundleVersion": APP_VER,
        "CFBundleIdentifier": BUNDLE_ID,
        "NSHumanReadableCopyright": (
            f"Created by {AUTHOR}"
            f"\nCopyright © {YEAR} {COMPANY}."
            f"\nAll rights reserved.")
            }
            }


sys.argv.append(PY2APP)

try:
    remove_trash()

    setup(
        app=MAIN_FILES,
        name=APP_NAME,
        data_files=DATA_FILES,
        options={PY2APP: OPTIONS},
        setup_requires=[PY2APP],
        )

    move_app_to_desktop(APP_NAME)
    remove_trash()

except Exception as e:
    print(e)
    remove_trash()
