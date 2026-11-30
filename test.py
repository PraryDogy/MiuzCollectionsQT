# -*- coding: utf-8 -*-

"""
    python setup.py py2app
"""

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


def pack_files() -> Path:
    dest = Path("./files/miuz.zip")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest.unlink()

    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(Static.APP_DATA_DIR.rglob("*")):
            rel = path.relative_to(Static.APP_DATA_DIR)
            if path.is_file() and path.name != ".DS_Store":
                zf.write(path, rel.as_posix())

    return dest

dest = pack_files()
print(dest)