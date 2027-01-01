# system/icon_cache.py
"""Перекраска серых SVG-иконок в цвет темы и кэш в Application Support.

Исходники из Static.GRAY_ICONS не меняются. При запуске для каждого цвета тем
создаются перекрашенные копии в Static.APP_DATA_DIR / "icon_cache".

Имя файла содержит хэш исходника и цвета. Если исходник или цвет меняются,
имя тоже меняется, поэтому перезапись не нужна и Qt не отдаёт старую картинку.
"""
from __future__ import annotations

import hashlib
import os
import re
import weakref
from pathlib import Path

from PyQt6 import sip
from PyQt6.QtGui import QIcon
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import QAbstractButton, QListWidgetItem, QTabBar

from cfg import Static

SRC_COLOR = "#AAAAAA"
CACHE_DIR = Static.APP_DATA_DIR / "icon_cache"

_SRC_COLOR_RE = re.compile(re.escape(SRC_COLOR), re.IGNORECASE)
_QSS_URL_RE = re.compile(r"url\(\s*['\"]?(?:\./)?icons/gray/([^'\")\s]+)['\"]?\s*\)")

_current_color = "#c9d1da"
_warned: set[str] = set()
_items: dict[int, tuple[weakref.ref, str]] = {}


def register(widget, name: str):
	"""Запоминает виджет и имя серой иконки, которую он показывает. Возвращает виджет."""
	_items[id(widget)] = (weakref.ref(widget), name)
	return widget


def unregister(widget):
	"""Виджет показывает цветную иконку, и refresh() его не трогает."""
	_items.pop(id(widget), None)


def refresh():
	"""Обновляет зарегистрированные иконки под текущий цвет и удаляет мёртвые записи."""
	for key, (ref, name) in list(_items.items()):
		w = ref()
		if w is None or sip.isdeleted(w):
			del _items[key]
			continue
		if isinstance(w, QSvgWidget):
			w.load(gray(name))
		elif isinstance(w, QAbstractButton):
			w.setIcon(QIcon(gray(name)))
		elif isinstance(w, QListWidgetItem):
			w.setIcon(QIcon(gray(name)))
		elif isinstance(w, QTabBar):
			# для tab bar мы всегда регистрируем список кортежей
			# индекс вкладки и имя иконки: (1, "icon.svg")
			icon_cache_data = name
			for index, tab_icon in icon_cache_data:
				w.setTabIcon(index, QIcon(gray(tab_icon)))


def set_current_color(color: str) -> None:
	global _current_color
	_current_color = color


def tinted_path(src: Path, color: str) -> Path:
	"""Путь к перекрашенной копии. Файл записывается только если его ещё нет."""
	data = src.read_bytes()
	key = hashlib.sha1(data + color.encode("utf-8")).hexdigest()[:10]
	out = CACHE_DIR / f"{src.stem}_{key}.svg"
	if out.exists():
		return out

	text = data.decode("utf-8")
	if not _SRC_COLOR_RE.search(text):
		if str(src) not in _warned:
			_warned.add(str(src))
			# print(f"icon_cache: в {src} нет {SRC_COLOR}, используется исходник")
		return src

	CACHE_DIR.mkdir(parents=True, exist_ok=True)
	# пишем во временный файл и переименовываем: при параллельном запуске не будет битого файла
	tmp = out.with_name(f"{out.name}.{os.getpid()}.tmp")
	tmp.write_text(_SRC_COLOR_RE.sub(lambda _: color, text), encoding="utf-8")
	os.replace(tmp, out)
	return out


def gray(name: str) -> str:
	"""Путь к иконке из GRAY_ICONS в цвете текущей темы.

	Использовать вместо Static.GRAY_ICONS / name.
	"""
	return str(tinted_path(Static.GRAY_ICONS / name, _current_color))


def resolve_qss(qss: str, color: str | None = None) -> str:
	"""Заменяет ссылки ./icons/gray/... в QSS на перекрашенные копии."""
	color = color or _current_color

	def repl(m: re.Match) -> str:
		path = tinted_path(Static.GRAY_ICONS / m.group(1), color)
		return f'url("{path}")'

	return _QSS_URL_RE.sub(repl, qss)


def init(default_color: str, theme_colors: set[str]) -> None:
	"""Создаёт копии всех серых иконок для всех цветов тем и удаляет устаревшие файлы."""
	set_current_color(default_color)
	CACHE_DIR.mkdir(parents=True, exist_ok=True)

	keep: set[str] = set()
	for src in Static.GRAY_ICONS.glob("*.svg"):
		for color in theme_colors:
			keep.add(tinted_path(src, color).name)

	# копии для удалённых исходников и старых цветов больше не нужны
	for old in CACHE_DIR.glob("*.svg"):
		if old.name not in keep:
			old.unlink(missing_ok=True)
