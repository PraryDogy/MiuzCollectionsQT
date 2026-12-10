# -*- coding: utf-8 -*-

"""
    python setup.py py2app
"""

import os
import shutil
import subprocess
import sys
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

    data_files = [
        *include_files(Static.ICONS),
        *include_files(Static.SCRIPTS),
        *include_files(Static.THEMES),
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