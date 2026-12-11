import os
from pathlib import Path


def collect_file_names(folder: str) -> list[str]:
    """Рекурсивно собирает имена всех файлов в папке и подпапках."""
    names = []
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.is_dir(follow_symlinks=False):
                names.extend(collect_file_names(entry.path))
            elif entry.is_file(follow_symlinks=False):
                names.append(entry.name)
    return names


def read_sources(folder: str, patterns: tuple[str, ...]) -> str:
    """Склеивает текст всех файлов по шаблонам в папке и подпапках."""
    chunks = []
    for pattern in patterns:
        for path in Path(folder).rglob(pattern):
            chunks.append(path.read_text(encoding="utf-8", errors="ignore"))
    return "\n".join(chunks)


def find_unused_icons(
    icons_dir: str = "./icons",
    widgets_dir: str = "./widgets",
    themes_dir: str = "./themes",
) -> list[str]:
    icon_names = sorted(set(collect_file_names(icons_dir)))
    sources = read_sources(widgets_dir, ("*.py",))
    sources += "\n" + read_sources(themes_dir, ("*.qss",))
    return [name for name in icon_names if name not in sources]


if __name__ == "__main__":
    unused = find_unused_icons()
    print(f"Неиспользуемых иконок: {len(unused)}")
    for name in unused:
        print(name)