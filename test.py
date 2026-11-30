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


from cfg import Static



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