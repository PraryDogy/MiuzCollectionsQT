import sqlite3
import tempfile
import zipfile
from pathlib import Path

from cfg import Static

DB_TABLE = "properties"


def _clean_db_copy(src_db: Path, tmp_dir: Path) -> Path:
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


dest = pack_files()