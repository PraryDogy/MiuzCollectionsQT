import json
import os
import re
import shutil
import sqlite3
import traceback
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from multiprocessing import shared_memory
from pathlib import Path
from queue import Empty
from typing import Literal

import cv2
import numpy as np
import sqlalchemy
from PyQt6.QtCore import (QObject, QRectF, QRunnable, QSize, Qt, QThreadPool,
                          pyqtSignal)
from PyQt6.QtGui import (QBrush, QColor, QImage, QLinearGradient, QPainter,
                         QPainterPath, QPixmap)
from sqlalchemy import literal

from cfg import Dynamic, JsonData, Static
from system.errors import ErrorReporter

from .database import (DB_SCHEMA_VERSION, HIST_BINS, METADATA, Dbase, Dirs,
                       Properties, Thumbs)
from .identity import CatalogIdentity
from .items import (DataItem, ImageArrayItem, Mf, ReadableDateItem, RootProbe,
                    Strings)
from .relink import find_relinked_root_with_sample
from .stop_list import StopList
from .utils import Utils

_BAD_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
_FOLDER_RE = re.compile(r"^(?P<alias>.+)-(?P<h>[0-9a-f]{2})$")
_THUMB_RE = re.compile(r"^[0-9a-f]{32}\.jpg$")
BLUR_DOWNSCALE = QSize(15, 15)   # размер, до которого ужимается фон перед размытием
BLUR_DIM_ALPHA = 60        # затемнение размытого фона, 0..255
GRADIENT_DIM_ALPHA = 10    # затемнение градиента, 0..255
THUMB_SQUARE_RADIUS = 9   # совпадает с border-radius у ThumbImgWidget в QSS


class ThumbStyle:
	PLAIN = "plain"           # картинка вписана в квадрат на прозрачном фоне
	BLUR_SQUARE = "blur"      # размытый фон, затемнение, картинка по центру
	GRADIENT = "gradient"     # фон градиентом, картинка по центру
	COVER = "cover"           # картинка заполняет квадрат с обрезкой по центру


class CatalogImportError(Exception):
	"""Ожидаемая ошибка импорта. Текст наружу не уходит, причина только в консоли."""


def _blur_background(src: QImage, phys: QSize) -> QImage:
	"""Размытый фон: сразу в 15x15 и обратно, без промежуточного масштаба в полный размер."""
	tiny = src.scaled(BLUR_DOWNSCALE, Qt.AspectRatioMode.IgnoreAspectRatio,
					  Qt.TransformationMode.SmoothTransformation)
	return tiny.scaled(phys, Qt.AspectRatioMode.IgnoreAspectRatio,
					   Qt.TransformationMode.SmoothTransformation)


def _edge_colors(src: QImage) -> tuple[QColor, QColor, QColor]:
	"""Средние цвета верхней, средней и нижней строки. Считаются по миниатюре 3x3."""
	tiny = src.scaled(3, 3, Qt.AspectRatioMode.IgnoreAspectRatio,
					  Qt.TransformationMode.SmoothTransformation)

	def row_color(y: int) -> QColor:
		r = g = b = 0
		for x in range(3):
			c = QColor(tiny.pixel(x, y))
			r += c.red()
			g += c.green()
			b += c.blue()
		return QColor(r // 3, g // 3, b // 3)

	return row_color(0), row_color(1), row_color(2)


def _gradient_background(src: QImage, phys: QSize) -> QBrush:
	"""Вертикальный градиент: верх, середина, низ картинки."""
	top, mid, bottom = _edge_colors(src)
	grad = QLinearGradient(0, 0, 0, phys.height())
	grad.setColorAt(0.0, top)
	grad.setColorAt(0.5, mid)
	grad.setColorAt(1.0, bottom)
	return QBrush(grad)


def _draw_cover(painter: QPainter, src: QImage, phys: QSize):
	"""Заполнить квадрат с обрезкой по центру, без промежуточных копий."""
	sw, sh = src.width(), src.height()
	# коэффициент, при котором меньшая сторона картинки совпадает с квадратом
	k = max(phys.width() / sw, phys.height() / sh)
	crop_w = phys.width() / k
	crop_h = phys.height() / k
	src_rect = QRectF((sw - crop_w) / 2, (sh - crop_h) / 2, crop_w, crop_h)
	painter.drawImage(QRectF(0, 0, phys.width(), phys.height()), src, src_rect)


def compose_thumb(src: QImage, logic_size: tuple[int, int],
				  radius: float = 0.0, style: str = ThumbStyle.BLUR_SQUARE) -> QImage:
	"""
	Готовит миниатюру логического размера logic_size с учётом DPR.
	Скругление: для PLAIN по прямоугольнику картинки, для остальных по холсту.
	"""
	dpr = Static.DPR
	logic_w, logic_h = logic_size
	phys = QSize(int(logic_w * dpr), int(logic_h * dpr))
	r = radius * dpr

	canvas = QImage(phys, QImage.Format.Format_ARGB32_Premultiplied)
	canvas.fill(Qt.GlobalColor.transparent)

	painter = QPainter(canvas)
	painter.setRenderHint(QPainter.RenderHint.Antialiasing)
	painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

	def rounded(rect: QRectF) -> QPainterPath:
		path = QPainterPath()
		path.addRoundedRect(rect, r, r)
		return path

	canvas_rect = QRectF(canvas.rect())

	if style == ThumbStyle.COVER:
		if r > 0:
			painter.setClipPath(rounded(canvas_rect))
		_draw_cover(painter, src, phys)

	elif style == ThumbStyle.PLAIN:
		fg = src.scaled(phys, Qt.AspectRatioMode.KeepAspectRatio,
						Qt.TransformationMode.SmoothTransformation)
		x = (phys.width() - fg.width()) // 2
		y = (phys.height() - fg.height()) // 2
		img_rect = QRectF(x, y, fg.width(), fg.height())
		if r > 0:
			painter.setClipPath(rounded(img_rect))
		painter.drawImage(x, y, fg)

	else:
		if r > 0:
			painter.setClipPath(rounded(canvas_rect))
		if style == ThumbStyle.BLUR_SQUARE:
			painter.drawImage(0, 0, _blur_background(src, phys))
			painter.fillRect(canvas.rect(), QColor(8, 11, 15, BLUR_DIM_ALPHA))
		elif style == ThumbStyle.GRADIENT:
			painter.fillRect(canvas.rect(), _gradient_background(src, phys))
			painter.fillRect(canvas.rect(), QColor(8, 11, 15, GRADIENT_DIM_ALPHA))

		fg = src.scaled(phys, Qt.AspectRatioMode.KeepAspectRatio,
						Qt.TransformationMode.SmoothTransformation)
		x = (phys.width() - fg.width()) // 2
		y = (phys.height() - fg.height()) // 2
		painter.drawImage(x, y, fg)

	painter.end()
	canvas.setDevicePixelRatio(dpr)
	return canvas


def thumb_for_style(base: QImage, idx: int, style: str) -> QImage:
	"""Миниатюра сетки для режима style. Размер берётся из THUMB_WIDTHS[idx]."""
	logic = Static.THUMB_WIDTHS[idx]
	return compose_thumb(base, (logic, logic), THUMB_SQUARE_RADIUS, style)


def build_data_items(res: list[tuple], readable_date: ReadableDateItem) -> list[DataItem]:
	items = []
	for rel_img_path, rel_thumb_path, mod, fav, size in res:
		q_date = readable_date.qdate_from_timestamp(mod)
		items.append(DataItem(
			rel_thumb_path=rel_thumb_path,
			rel_path=rel_img_path,
			abs_path=Mf.current_mf.create_abs_path(rel_img_path),
			fav=fav,
			day_month_year=readable_date.get_readable_date(q_date),
			hour_min_sec=str(datetime.fromtimestamp(mod).time()),
			filename=os.path.basename(rel_img_path),
			ext=os.path.splitext(rel_img_path)[1].lstrip(".").upper(),
			f_size=Utils.get_f_size(size)
		))
	return items


class URunnable(QRunnable):
	def __init__(self):
		super().__init__()

	def run(self):
		try:
			self.task()
		except Exception:
			text = traceback.format_exc()
			ErrorReporter.log(text)
			# сигнал уйдёт в GUI-поток через очередь, виджеты из пула не создаём
			ErrorReporter.instance().error.emit(text)

	def task(self):
		raise NotImplementedError("Переопредели метод task() в подклассе.")


class UThreadPool:
	pool: QThreadPool = None

	@classmethod
	def init(cls):
		cls.pool = QThreadPool.globalInstance()

	@classmethod
	def start(cls, runnable: QRunnable):
		cls.pool.start(runnable)


# ==========================================
# Избранное
# ==========================================

class SetFavSignals(QObject):
	finished_ = pyqtSignal(int)


class SetFav(URunnable):
	"""
	Менеджер избранного для изображений.
	Сигналы:
	- finished_(int): возвращает новое значение избранного после обновления.
	"""

	def __init__(self, rel_path: str, value: int):
		super().__init__()
		self.sigs = SetFavSignals()
		self.rel_path = rel_path
		self.value = value

	def task(self):
		with Dbase.main_engine.begin() as conn:
			stmt = (
				sqlalchemy.update(Thumbs.table)
				.where(Thumbs.rel_img_path == self.rel_path)
				.where(Thumbs.mf_alias == Mf.current_mf.mf_alias)
				.values({
					Thumbs.fav.name: self.value
				})
			)
			conn.execute(stmt)

		self.sigs.finished_.emit(self.value)


# ==========================================
# Поиск приложений для «Открыть в…»
# ==========================================

APP_ROOTS = [
	Path("/Applications"),
	Path.home() / "Applications",
	Path("/System/Applications"),
	Path("/System/Applications/Utilities"),
]
APP_MAX_DEPTH = 3


def find_image_apps(app_names: list[str]) -> dict[str, str]:
	"""Возвращает {путь к приложению: имя приложения, ...}."""
	names = [k.lower() for k in app_names]
	result: dict[str, str] = {}

	def walk(directory: str, depth: int):
		try:
			with os.scandir(directory) as it:
				for entry in it:
					if not entry.is_dir(follow_symlinks=False):
						continue
					if entry.name.endswith(".app"):
						if any(k in entry.name.lower() for k in names):
							result[entry.path] = entry.name
					elif depth < APP_MAX_DEPTH and not entry.name.startswith("."):
						walk(entry.path, depth + 1)
		except OSError:
			pass

	for root in APP_ROOTS:
		if root.is_dir():
			walk(str(root), 1)
	return result


class AppsScannerSignals(QObject):
	finished_ = pyqtSignal(dict)


class AppsScanner(URunnable):
	"""
	Ищет приложения для просмотра изображений в фоне.
	Сигналы:
	- finished_(dict): {путь к приложению: имя приложения, ...}
	"""

	def __init__(self, app_names: list[str]):
		super().__init__()
		self.sigs = AppsScannerSignals()
		self.app_names = list(app_names)  # копия, чтобы поток не трогал чужие объекты

	def task(self):
		self.sigs.finished_.emit(find_image_apps(self.app_names))


# ==========================================
# Загрузка списка миниатюр из БД
# ==========================================

class ThumbnailsLoaderSignals(QObject):
	finished_ = pyqtSignal(list)
	not_found = pyqtSignal(list)


class ThumbnailsLoader(URunnable):
	"""
	Загружает изображения из БД и формирует список DataItem для UI.
	Сигнал finished_ возвращает список DataItem.
	"""
	MIN_REVERSE_KEY_LEN = 6

	def __init__(self):
		super().__init__()
		self.sigs = ThumbnailsLoaderSignals()
		self.readable_date = ReadableDateItem()

	def task(self):
		try:
			with Dbase.main_engine.connect() as conn:
				res = conn.execute(self.get_stmt()).fetchall()

			if Dynamic.search_words_list and Dynamic.loaded_thumbs == 0:
				self.sigs.not_found.emit(self.find_not_found(res))

			self.sigs.finished_.emit(self.create_dict(res) if res else [])
		except Exception:
			print(traceback.format_exc())
			self.sigs.finished_.emit([])

	def find_not_found(self, res: list[tuple]) -> list[str]:
		found_names = [Utils.make_name_key(row[0]) for row in res]
		missing = []
		for word in Dynamic.search_words_list:
			key = Utils.search_key(word.strip().strip("\"'«»“”‘’"))
			if not key:
				continue
			matched = any(
				key in name or (len(name) >= self.MIN_REVERSE_KEY_LEN and name in key)
				for name in found_names
			)
			if not matched:
				missing.append(word)
		return missing

	def create_dict(self, res: list[tuple]):
		return build_data_items(res, self.readable_date)

	@staticmethod
	def stop_list_patterns() -> list[str]:
		"""
		LIKE-шаблоны для стоп-папок и всего их поддерева: '/Downloads/%'.
		rel_img_path имеет вид '/папка/файл.jpg', поэтому шаблон начинается с разделителя.
		"""
		patterns = []
		for path in Mf.current_mf.mf_stop_list:
			clean = path.strip(os.sep)
			if clean:
				patterns.append(f"{os.sep}{Utils.escape_like(clean)}{os.sep}%")
		return patterns

	@staticmethod
	def is_stopped_path(rel_path: str) -> bool:
		"""True, если rel_path или любой его предок есть в стоп-листе."""
		stop = StopList(Mf.current_mf.mf_stop_list)
		return stop.contains(rel_path)

	def get_stmt(self):
		rel_path = Dynamic.current_dir
		if rel_path == os.sep:
			rel_path = ""

		stmt = (
			sqlalchemy.select(
				Thumbs.rel_img_path,
				Thumbs.rel_thumb_path,
				Thumbs.mod,
				Thumbs.fav,
				Thumbs.size
			)
			.where(Thumbs.mf_alias == Mf.current_mf.mf_alias)
			.where(Thumbs.rel_img_path.ilike(f"{Utils.escape_like(rel_path)}/%", escape="\\"))
			.order_by(-Thumbs.mod if Dynamic.sort_by_mod_enabled else -Thumbs.id)
		)

		# стоп-папки и их поддерево не показываем, даже если миниатюры ещё не удалены сканером
		for pattern in self.stop_list_patterns():
			stmt = stmt.where(Thumbs.rel_img_path.not_ilike(pattern, escape="\\"))

		if Dynamic.favs_tag_enabled:
			stmt = stmt.where(Thumbs.fav == 1)

		if Dynamic.no_subfolders_tag_enabled:
			two_slash = f"{Utils.escape_like(rel_path)}/%/%"
			stmt = stmt.where(Thumbs.rel_img_path.not_ilike(two_slash, escape="\\"))

		if Dynamic.word_tags_list:
			filters = [
				Thumbs.rel_img_path.ilike(f"%{filter}%")
				for filter in Dynamic.word_tags_list
			]
			stmt = stmt.where(sqlalchemy.or_(*filters))

		if Dynamic.search_words_list:
			search_conditions = []
			for word in Dynamic.search_words_list:
				# путь или имя файла превращается в тот же ключ, что и name_key
				word = word.strip().strip("\"'«»“”‘’")
				key = Utils.search_key(word)
				if not key:
					continue

				# ключ из БД содержится в запросе: "folder2301" находит "2301folder"
				forward = Thumbs.name_key.like(
					f"%{Utils.escape_like(key)}%", escape="\\"
				)

				# запрос содержит ключ из БД: вставленный путь находит свой файл
				backward = sqlalchemy.and_(
					sqlalchemy.func.length(Thumbs.name_key) >= self.MIN_REVERSE_KEY_LEN,
					literal(key).contains(Thumbs.name_key),
				)

				search_conditions.append(sqlalchemy.or_(forward, backward))

			if search_conditions:
				stmt = stmt.where(sqlalchemy.or_(*search_conditions))

		if any((Dynamic.py_date_start, Dynamic.py_date_end)):
			start, end = self.combine_dates(
				Dynamic.py_date_start,
				Dynamic.py_date_end
			)
			stmt = stmt.where(Thumbs.mod > start, Thumbs.mod < end)

		if Dynamic.img_search_thumb_paths:
			stmt = stmt.where(Thumbs.rel_thumb_path.in_(Dynamic.img_search_thumb_paths))

		if Dynamic.show_together:
			# режим «показать вместе»: только выбранные файлы, без пагинации
			stmt = stmt.where(Thumbs.rel_img_path.in_(list(Dynamic.show_together)))
		else:
			stmt = stmt.limit(Static.THUMBS_LOAD_LIMIT).offset(Dynamic.loaded_thumbs)

		return stmt

	def combine_dates(self, date_start, date_end):
		"""
		Преобразует даты в timestamp для фильтрации:
		- Если нет date_start -> 01.01.1970 00:00:00
		- Если нет date_end -> Сегодня 23:59:59
		Возвращает кортеж (start_timestamp, end_timestamp).
		"""
		if date_start is None:
			date_start = date(1970, 1, 1)

		if date_end is None:
			date_end = date.today()

		start = datetime.combine(
			date_start,
			datetime.min.time()
		)
		end = datetime.combine(
			date_end,
			datetime.max.time().replace(microsecond=0)
		)

		return start.timestamp(), end.timestamp()


# ==========================================
# Очистка каталога
# ==========================================

class MfCleanerSignals(QObject):
	progress_ = pyqtSignal(int)
	finished_ = pyqtSignal(bool)


class MfCleaner(URunnable):

	def __init__(self, mf: Mf, clean_type: Literal["remove_mf", "simple_repair", "full_repair"]):
		super().__init__()

		if clean_type not in ["remove_mf", "simple_repair", "full_repair"]:
			raise Exception("mf cleaner wrong clean type")

		self.sigs = MfCleanerSignals()
		self.mf = mf
		self.clean_type = clean_type

	def task(self):
		success = False
		try:
			self._task()
			success = True
		except Exception:
			print(traceback.format_exc())
		self.sigs.progress_.emit(100)
		self.sigs.finished_.emit(success)

	def _task(self):
		rel_paths: list[str] = []

		with Dbase.main_engine.begin() as conn:
			if self.clean_type == "simple_repair":
				self.clean_dir_table(conn)

			if self.clean_type == "full_repair":
				rel_paths = self.get_rel_thumb_paths(conn)
				if rel_paths:
					self.clean_thumbs_table(conn)

			if self.clean_type == "remove_mf":
				self.clean_dir_table(conn)
				rel_paths = self.get_rel_thumb_paths(conn)
				self.clean_thumbs_table(conn)

		self.sigs.progress_.emit(10)

		# файлы удаляем только после коммита: если БД откатилась, миниатюры остаются
		if rel_paths:
			self.remove_thumb_images(rel_paths)

		# список каталогов меняем только после успешной очистки
		if self.clean_type == "remove_mf":
			Mf.items[:] = [m for m in Mf.items if m.mf_alias != self.mf.mf_alias]
			Mf.write_json_data()

			if self.mf.mf_alias in JsonData.hide_digits_mf_lst:
				JsonData.hide_digits_mf_lst.remove(self.mf.mf_alias)
				JsonData.write_json_data()

	def clean_dir_table(self, conn: sqlalchemy.Connection):
		stmt = sqlalchemy.delete(Dirs.table).where(Dirs.mf_alias == self.mf.mf_alias)
		conn.execute(stmt)

	def clean_thumbs_table(self, conn: sqlalchemy.Connection):
		thumb_ids = (
			sqlalchemy.select(Thumbs.id)
			.where(Thumbs.mf_alias == self.mf.mf_alias)
		)
		conn.execute(
			sqlalchemy.delete(Properties.table)
			.where(Properties.thumb_id.in_(thumb_ids))
		)
		conn.execute(
			sqlalchemy.delete(Thumbs.table)
			.where(Thumbs.mf_alias == self.mf.mf_alias)
		)

	def get_rel_thumb_paths(self, conn: sqlalchemy.Connection) -> list[str]:
		stmt = (
			sqlalchemy.select(Thumbs.rel_thumb_path)
			.where(Thumbs.mf_alias == self.mf.mf_alias)
		)
		return [p for p in conn.execute(stmt).scalars().all() if p]

	def remove_thumb_images(self, rel_paths: list[str]):
		hashdir = Static.HASHDIR.resolve()
		parents = set()
		total = len(rel_paths)
		last_pct = 10

		for i, rel_path in enumerate(rel_paths, 1):
			abs_thumb = Path(Mf.get_abs_thumb_path(rel_path)).resolve()
			# удаляем только файлы строго внутри HASHDIR
			if hashdir in abs_thumb.parents:
				try:
					abs_thumb.unlink(missing_ok=True)
				except OSError as e:
					print(f"Mf data cleaner error: {abs_thumb}: {e}")
				parents.add(abs_thumb.parent)
			else:
				print(f"Mf data cleaner: путь вне HASHDIR пропущен: {abs_thumb}")

			pct = 10 + int(90 * i / total)
			if pct != last_pct:
				last_pct = pct
				self.sigs.progress_.emit(pct)

		# чистим подпапки hashdir, но не сам hashdir
		for parent in parents:
			if parent != hashdir and hashdir in parent.parents:
				shutil.rmtree(parent, ignore_errors=True)


# ==========================================
# Списки каталогов и размеры
# ==========================================

class DbDirsLoaderSignals(QObject):
	finished_ = pyqtSignal(list)


class DbDirsLoader(URunnable):

	def __init__(self, mf: Mf):
		super().__init__()
		self.sigs = DbDirsLoaderSignals()
		self.mf = mf

	def task(self):
		try:
			res = self._task()
		except Exception:
			print(traceback.format_exc())
			res = []
		self.sigs.finished_.emit(res)

	def _task(self):
		# Dirs содержит все папки, включая пустые и стоп-папки (mod = 0)
		with Dbase.main_engine.begin() as conn:
			stmt = (
				sqlalchemy.select(Dirs.rel_dir_path)
				.where(Dirs.mf_alias == self.mf.mf_alias)
			)
			res = conn.execute(stmt).scalars().all()
		return self.normalize_paths(res)

	@staticmethod
	def normalize_paths(paths: list[str]) -> list[str]:
		"""Приводит пути к виду /папка/подпапка и убирает корень: он добавляется в дереве отдельно."""
		result = set()
		for p in paths:
			clean = p.strip(os.sep)
			if clean:
				result.add(os.sep + clean)
		return sorted(result)


@dataclass(slots=True)
class HashDirSizeItem:
	mf: Mf
	size: int
	total_images: int


class HashDirSizeSignals(QObject):
	finished_ = pyqtSignal(list)


class HashDirSize(URunnable):

	def __init__(self):
		super().__init__()
		self.sigs = HashDirSizeSignals()

	def task(self):
		try:
			self.sigs.finished_.emit(
				self._task()
			)
		except Exception as e:
			print("HashDirSize error", e)

	def _task(self):
		items: list[HashDirSizeItem] = []
		with Dbase.main_engine.begin() as conn:
			for mf in Mf.items:
				stmt = (
					sqlalchemy.select(Thumbs.rel_thumb_path)
					.where(Thumbs.mf_alias == mf.mf_alias)
				)
				rel_thumb_paths = conn.execute(stmt).scalars().all()
				size = sum([
					os.path.getsize(Mf.get_abs_thumb_path(x))
					for x in rel_thumb_paths
					if os.path.exists(Mf.get_abs_thumb_path(x))
				])
				item = HashDirSizeItem(
					mf=mf,
					size=size,
					total_images=len(rel_thumb_paths)
				)
				items.append(item)
		return items


class OrphanThumbsSizeSignals(QObject):
	finished_ = pyqtSignal(int)


class OrphanThumbsSize(URunnable):
	"""Суммарный размер файлов миниатюр в HASHDIR, для которых нет записи в Thumbs."""

	def __init__(self):
		super().__init__()
		self.sigs = OrphanThumbsSizeSignals()

	def task(self):
		try:
			self.sigs.finished_.emit(self._task())
		except Exception:
			print(traceback.format_exc())
			self.sigs.finished_.emit(0)

	def _task(self) -> int:
		# 1. Все файлы миниатюр на диске в формате rel_thumb_path
		real_thumbs: dict[str, str] = {}
		for root, _, files in os.walk(str(Static.HASHDIR)):
			for name in files:
				abs_path = os.path.join(root, name)
				rel_path = Mf.get_rel_thumb_path(abs_path)
				real_thumbs[rel_path] = abs_path

		# 2. Все rel_thumb_path из БД с mf_alias, по всем каталогам
		with Dbase.main_engine.connect() as conn:
			stmt = sqlalchemy.select(Thumbs.rel_thumb_path, Thumbs.mf_alias)
			db_rows = conn.execute(stmt).all()

		db_thumb_paths = {row[0] for row in db_rows}
		known_aliases = {mf.mf_alias for mf in Mf.items}

		# 3. Файлы на диске, которых нет в БД: сироты
		orphan_paths = set(real_thumbs) - db_thumb_paths

		# 4. Миниатюры из БД, у которых каталога уже нет в Mf.items.
		#    Файл на диске при этом ещё занимает место, поэтому тоже считаем.
		#    Пути из шага 3 сюда не попадают, поэтому двойного учёта нет.
		foreign_paths = {
			rel_thumb_path
			for rel_thumb_path, mf_alias in db_rows
			if mf_alias not in known_aliases
		} & set(real_thumbs)

		total = 0
		for rel_path in orphan_paths | foreign_paths:
			try:
				total += os.path.getsize(real_thumbs[rel_path])
			except OSError:
				# файл пропал между обходом и расчётом
				continue

		return total


# ==========================================
# Очистка сирот
# ==========================================

class OrphanCleanerSignals(QObject):
	finished_ = pyqtSignal(int)


class OrphanCleaner(URunnable):
	"""
	Очистка данных, которых нет в Mf.items:
	- файлы миниатюр в HASHDIR без записи в Thumbs;
	- записи Thumbs и Properties для mf_alias, которых нет в Mf.items;
	- файлы миниатюр таких каталогов в HASHDIR.
	Сигнал возвращает количество удалённых файлов.
	"""

	def __init__(self):
		super().__init__()
		self.sigs = OrphanCleanerSignals()
		# копия списка каталогов: поток не должен читать Mf.items напрямую во время изменений
		self.known_aliases = {mf.mf_alias for mf in Mf.items}

	def task(self):
		try:
			removed = self._task()
		except Exception:
			print(traceback.format_exc())
			removed = 0
		self.sigs.finished_.emit(removed)

	def _task(self) -> int:
		# 1. Все файлы миниатюр на диске в формате rel_thumb_path
		disk_thumbs: dict[str, str] = {}
		for root, _, files in os.walk(str(Static.HASHDIR)):
			for name in files:
				abs_path = os.path.join(root, name)
				disk_thumbs[Mf.get_rel_thumb_path(abs_path)] = abs_path

		# 2. Записи БД: id, путь миниатюры, alias каталога
		with Dbase.main_engine.connect() as conn:
			db_rows = conn.execute(
				sqlalchemy.select(Thumbs.id, Thumbs.rel_thumb_path, Thumbs.mf_alias)
			).all()

		db_thumb_paths = {rel_thumb_path for _, rel_thumb_path, _ in db_rows}

		# 3. Сироты на диске: файла нет в БД
		orphan_files = set(disk_thumbs) - db_thumb_paths

		# 4. Записи чужих каталогов: alias нет в Mf.items
		foreign_rows = [
			(thumb_id, rel_thumb_path)
			for thumb_id, rel_thumb_path, mf_alias in db_rows
			if mf_alias not in self.known_aliases
		]
		foreign_thumb_paths = {rel_thumb_path for _, rel_thumb_path in foreign_rows}
		foreign_ids = [thumb_id for thumb_id, _ in foreign_rows]

		# 5. Удаляем файлы: сироты и миниатюры чужих каталогов, которые есть на диске
		removed = 0
		hashdir = Static.HASHDIR.resolve()
		for rel_path in orphan_files | (foreign_thumb_paths & set(disk_thumbs)):
			abs_path = Path(disk_thumbs[rel_path]).resolve()
			# защита: удаляем только файлы строго внутри HASHDIR
			if hashdir not in abs_path.parents:
				continue
			try:
				abs_path.unlink(missing_ok=True)
				removed += 1
			except OSError as e:
				print(f"OrphanCleaner: не удалось удалить {abs_path}: {e}")
				continue
			# пустую папку hashdir убираем, но не сам hashdir
			parent = abs_path.parent
			if parent != hashdir and hashdir in parent.parents:
				try:
					parent.rmdir()
				except OSError:
					pass

		# 6. Чистим БД одной транзакцией: Properties, затем Thumbs
		if foreign_ids:
			with Dbase.main_engine.begin() as conn:
				for i in range(0, len(foreign_ids), 500):
					chunk = foreign_ids[i:i + 500]
					conn.execute(
						sqlalchemy.delete(Properties.table)
						.where(Properties.thumb_id.in_(chunk))
					)
					conn.execute(
						sqlalchemy.delete(Thumbs.table)
						.where(Thumbs.id.in_(chunk))
					)
			# записи Dirs чужих каталогов тоже не нужны
			with Dbase.main_engine.begin() as conn:
				conn.execute(
					sqlalchemy.delete(Dirs.table)
					.where(Dirs.mf_alias.not_in(self.known_aliases))
				)

		return removed


# ==========================================
# Фон для просмотра
# ==========================================

class BlurImgBgTaskSignals(QObject):
	finished_ = pyqtSignal(QImage)


class BlurImgBgTask(URunnable):

	def __init__(self, img: np.ndarray | QImage, size: tuple = None, radius: float = 16.0):
		super().__init__()
		self.sigs = BlurImgBgTaskSignals()
		self.size_ = size      # Логический размер виджета: tuple(width, height)
		self.radius = radius   # Логический радиус скругления углов
		self.img = img

	def task(self):
		if isinstance(self.img, np.ndarray):
			orig_qimg = Utils.qimage_from_array(self.img)
		else:
			orig_qimg = self.img

		if not self.size_:
			orig_qimg.setDevicePixelRatio(Static.DPR)
			self.sigs.finished_.emit(orig_qimg)
			return

		final_qimg = compose_thumb(orig_qimg, self.size_, self.radius, ThumbStyle.BLUR_SQUARE)
		self.sigs.finished_.emit(final_qimg)


# ==========================================
# Поиск похожих по гистограмме
# ==========================================

def hist_to_bytes(hist: np.ndarray) -> bytes:
	"""float32 в диапазоне 0..1 -> uint8. Ошибка округления не больше 1/255."""
	return np.clip(hist * 255, 0, 255).astype(np.uint8).tobytes()


def bytes_to_hist(bytes_hist: bytes) -> np.ndarray:
	"""uint8 -> float32 в диапазоне 0..1 в исходной форме гистограммы."""
	flat = np.frombuffer(bytes_hist, dtype=np.uint8)
	return flat.reshape(HIST_BINS).astype(np.float32) / 255.0


class ImageSearcherSignals(QObject):
	finished_ = pyqtSignal()
	found_image = pyqtSignal(str)


class ImageSearcher(URunnable):

	def __init__(self, src_img: np.ndarray, similarity_value: int, mf: Mf):
		super().__init__()
		self.sigs = ImageSearcherSignals()
		self.src_img = src_img
		self.similarity_value = similarity_value / 100
		self.mf = mf
		self.current_count = 0
		self.total_count = 0
		self.stop_flag = False
		self.chunk_size = 500

		self.thumbs_with_hist = []
		self.thumbs_no_hist = []

		hsv1 = cv2.cvtColor(src_img, cv2.COLOR_BGR2HSV)
		self.hist1 = cv2.calcHist([hsv1], [0, 1], None, list(HIST_BINS), [0, 180, 0, 256])
		cv2.normalize(self.hist1, self.hist1, alpha=0, beta=1, norm_type=cv2.NORM_MINMAX)

	def stop_task(self):
		self.stop_flag = True

	def task(self):
		self.start()
		if not self.stop_flag:
			self.sigs.finished_.emit()

	def start(self):
		self.split_by_histogram()
		self.set_total_count()
		self.manage_thumbs_no_hist()
		self.manage_thumbs_with_hist()

	def split_by_histogram(self):
		select_hist = (
			sqlalchemy.select(Thumbs.id, Thumbs.rel_thumb_path, Properties.bytes_hist)
			.join(Properties.table, Thumbs.id == Properties.thumb_id, isouter=True)
			.where(Thumbs.mf_alias == self.mf.mf_alias)
		)
		with Dbase.main_engine.connect() as conn:
			hist_result = conn.execute(select_hist)

		for id_, rel_thumb_path, bytes_hist in hist_result:
			if bytes_hist is None:
				self.thumbs_no_hist.append((id_, rel_thumb_path, bytes_hist))
			else:
				decoded_hist = bytes_to_hist(bytes_hist)
				new_data = (id_, rel_thumb_path, decoded_hist)
				self.thumbs_with_hist.append(new_data)

	def set_total_count(self):
		self.total_count = len(self.thumbs_no_hist)

	def manage_thumbs_no_hist(self):
		db_data = []

		for x, (id_, rel_thumb_path, no_hist) in enumerate(self.thumbs_no_hist):
			if self.stop_flag:
				print("индексация гистограмм остановлена")
				return
			self.current_count += 1
			abs_thumb_path = Mf.get_abs_thumb_path(rel_thumb_path)
			hist = self.calc_hist(abs_thumb_path)
			bytes_hist = hist_to_bytes(hist)
			self.thumbs_with_hist.append((id_, rel_thumb_path, hist))
			db_data.append((id_, rel_thumb_path, bytes_hist))
			if x % self.chunk_size == 0:
				self.write_to_db(db_data)
				db_data.clear()
		if db_data:
			self.write_to_db(db_data)
			db_data.clear()

	def calc_hist(self, abs_thumb_path: str) -> np.ndarray:
		array_item = ImageArrayItem(abs_thumb_path)
		array_item.load()
		hsv = cv2.cvtColor(array_item.image_array, cv2.COLOR_BGR2HSV)
		hist = cv2.calcHist([hsv], [0, 1], None, list(HIST_BINS), [0, 180, 0, 256])
		cv2.normalize(hist, hist, alpha=0, beta=1, norm_type=cv2.NORM_MINMAX)
		return hist.astype(np.float32)

	def write_to_db(self, db_data: list):
		values = [
			{
				Properties.thumb_id.name: id_,
				Properties.bytes_hist.name: bytes_hist,
			}
			for id_, rel_thumb_path, bytes_hist in db_data
		]
		stmt = (
			sqlalchemy.insert(Properties.table)
			.values(values)
		)
		with Dbase.main_engine.connect() as conn:
			conn.execute(stmt)
			conn.commit()

	def manage_thumbs_with_hist(self):
		for id_, rel_thumb_path, hist in self.thumbs_with_hist:
			result = self.compare_hist(hist)
			if result > self.similarity_value:
				self.sigs.found_image.emit(rel_thumb_path)

	def compare_hist(self, hist2):
		similarity = cv2.compareHist(self.hist1, hist2, cv2.HISTCMP_CORREL)
		return similarity


# ==========================================
# Загрузка миниатюр для сетки
# ==========================================

class ThumbSignals(QObject):
	"""Живёт в GUI-потоке. done приходит из пула через очередь сигналов."""
	done = pyqtSignal(str, int, int, object)   # rel_path, req_id, idx, QImage


class ThumbHddLoader(URunnable):
	"""Читает миниатюры с диска. Стиль приходит с каждой задачей, батч может быть смешанным."""

	def __init__(self, jobs: list[tuple[str, int, str, int, str]], signals: ThumbSignals):
		super().__init__()
		self.jobs = jobs          # [(rel_path, req_id, abs_thumb_path, idx, style), ...]
		self.sigs = signals

	def task(self):
		for rel_path, req_id, abs_thumb, idx, style in self.jobs:
			nd_array = Utils.load_thumbnail(abs_thumb)
			if nd_array is None:
				continue
			base = Utils.display_qimage(nd_array)
			qimg = thumb_for_style(base, idx, style)
			self.sigs.done.emit(rel_path, req_id, idx, qimg)


class ThumbArrayTask(URunnable):
	"""Масштабирует массив из UpdateThumb до размера сетки в нужном стиле. Массив RGB."""

	def __init__(self, rel_path: str, req_id: int, array: np.ndarray, idx: int,
				 signals: ThumbSignals, style: str = ThumbStyle.PLAIN):
		super().__init__()
		self.rel_path = rel_path
		self.req_id = req_id
		self.array = array
		self.idx = idx
		self.sigs = signals
		self.style = style

	def task(self):
		base = Utils.display_qimage(self.array)
		qimg = thumb_for_style(base, self.idx, self.style)
		self.sigs.done.emit(self.rel_path, self.req_id, self.idx, qimg)


class NewThumbnailsLoaderSignals(QObject):
	finished = pyqtSignal(list)


class NewThumbnailsLoader(URunnable):
	def __init__(self, mf: Mf, rel_paths: list[str]):
		super().__init__()
		self.sigs = NewThumbnailsLoaderSignals()
		self.mf = mf
		self.rel_paths = list(rel_paths)
		self.readable_date = ReadableDateItem()

	def task(self):
		self.load_thumbnails()

	def load_thumbnails(self):
		with Dbase.main_engine.connect() as conn:
			stmt = (
				sqlalchemy.select(Thumbs.rel_img_path, Thumbs.rel_thumb_path, Thumbs.mod, Thumbs.fav, Thumbs.size)
				.where(Thumbs.mf_alias == self.mf.mf_alias)
				.where(Thumbs.rel_img_path.in_(self.rel_paths))
				.order_by(-Thumbs.mod if Dynamic.sort_by_mod_enabled else -Thumbs.id)
			)
			result = conn.execute(stmt).all()

		self.sigs.finished.emit(self.create_dict(result))

	def create_dict(self, res: list[tuple]):
		return build_data_items(res, self.readable_date)


# ==========================================
# Импорт каталога: этап 1 (подготовка) и этап 2 (слияние)
# ==========================================

@dataclass
class ImportSession:
	"""Распакованный и проверенный архив. Ждёт выбора имени и слияния."""
	zip_path: Path
	temp_folder: Path
	remote_data: dict

	@property
	def alias(self) -> str:
		return self.remote_data[Strings.mf_alias]

	def cleanup(self):
		shutil.rmtree(self.temp_folder, ignore_errors=True)


class CatalogPreparerSignals(QObject):
	progress_ = pyqtSignal(int)
	prepared = pyqtSignal(object)   # ImportSession
	error_ = pyqtSignal()


class CatalogPreparer(URunnable):
	"""
	Этап 1: распаковка и проверки. В приложении ничего не меняет.
	Прогресс в общей шкале: 0..PREP_SHARE%.
	"""

	PREP_SHARE = 30   # подготовка занимает 0..30% общей шкалы

	def __init__(self, zip_path: Path):
		super().__init__()
		self.sigs = CatalogPreparerSignals()
		self.zip_path = Path(zip_path)
		self.temp_folder = Static.APP_DATA_DIR / "_IMPORT_TEMP"
		self.remote_data: dict = {}
		self.zip_names: set[str] = set()

	def _progress(self, local_pct: int):
		"""local_pct: прогресс внутри подготовки, 0..100."""
		self.sigs.progress_.emit(int(self.PREP_SHARE * local_pct / 100))

	def task(self):
		try:
			self.prepare()
			self.extract_zip()
			self.read_remote_mf_json()
			self.verify_db_and_thumbs()
		except CatalogImportError as e:
			print(f"CatalogPreparer: {e}")
			self._fail()
			return
		except Exception:
			print(traceback.format_exc())
			self._fail()
			return
		# подготовка закончена, слияние продолжит шкалу с 30%
		self._progress(100)
		self.sigs.prepared.emit(ImportSession(self.zip_path, self.temp_folder, self.remote_data))

	def _fail(self):
		shutil.rmtree(self.temp_folder, ignore_errors=True)
		self.sigs.error_.emit()

	def prepare(self):
		if self.temp_folder.exists():
			shutil.rmtree(self.temp_folder)
		self.temp_folder.mkdir(parents=True)

	def extract_zip(self):
		try:
			zf = zipfile.ZipFile(self.zip_path, "r")
		except zipfile.BadZipFile:
			raise CatalogImportError("not a zip archive")

		with zf:
			self.zip_names = set(zf.namelist())
			required = {Static.MF_JSON.name, Static.DB_FILE.name}
			missing = required - self.zip_names
			if missing:
				raise CatalogImportError(f"missing files: {sorted(missing)}")

			target = self.temp_folder.resolve()
			hashdir_prefix = Static.HASHDIR.name + os.sep
			members = zf.infolist()
			total = len(members) or 1
			last_pct = -1

			for i, member in enumerate(members, 1):
				name = member.filename.strip(os.sep)
				dest = (target / name).resolve()
				if target not in dest.parents and dest != target:
					raise CatalogImportError(f"unsafe path: {member.filename}")

				# миниатюры остаются в архиве, их читаем напрямую при слиянии
				if not name.startswith(hashdir_prefix):
					zf.extract(member, target)

				pct = int(50 * i / total)
				if pct != last_pct:
					last_pct = pct
					self._progress(pct)

	def read_remote_mf_json(self):
		mf_json = self.temp_folder / Static.MF_JSON.name
		try:
			with open(mf_json, encoding="utf-8") as file:
				data = json.load(file)
		except (OSError, ValueError) as e:
			raise CatalogImportError(f"mf.json unreadable: {e}")

		cleaned, error = Mf._check_item(data)
		if error:
			raise CatalogImportError(f"invalid mf.json: {error}")
		self.remote_data = cleaned
		self._progress(55)

	def verify_db_and_thumbs(self):
		db_path = self.temp_folder / Static.DB_FILE.name
		alias = self.remote_data[Strings.mf_alias]

		try:
			con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
		except sqlite3.Error as e:
			raise CatalogImportError(f"db not opened: {e}")

		try:
			if con.execute("PRAGMA quick_check").fetchone()[0] != "ok":
				raise CatalogImportError("db quick_check failed")

			tables = {r[0] for r in con.execute(
				"SELECT name FROM sqlite_master WHERE type='table'"
			)}
			if not {"thumbs", "dirs"} <= tables:
				raise CatalogImportError(f"db tables missing, found: {sorted(tables)}")

			brands = {r[0] for r in con.execute(
				"SELECT brand FROM thumbs UNION SELECT brand FROM dirs"
			)}
			if brands - {alias}:
				raise CatalogImportError(f"foreign brands in db: {sorted(brands - {alias})}")

			thumb_paths = [r[0] for r in con.execute(
				"SELECT short_hash FROM thumbs WHERE short_hash IS NOT NULL AND short_hash != ''"
			)]
		finally:
			con.close()

		hashdir_name = Static.HASHDIR.name
		missing_files = []
		total = len(thumb_paths) or 1
		last_pct = -1

		for i, rel in enumerate(thumb_paths, 1):
			clean = rel.strip(os.sep)
			# проверка по списку архива, без обращения к диску
			if not clean.startswith(hashdir_name + os.sep) or clean not in self.zip_names:
				missing_files.append(clean)

			pct = 55 + int(45 * i / total)
			if pct != last_pct:
				last_pct = pct
				self._progress(pct)

		if missing_files:
			raise CatalogImportError(
				f"thumbs missing in archive: {len(missing_files)}, "
				f"first: {missing_files[:5]}"
			)


class CatalogImporterSignals(QObject):
	progress_ = pyqtSignal(int)
	finished_ = pyqtSignal(object)   # Mf
	error_ = pyqtSignal()


class CatalogImporter(URunnable):
	"""
	Этап 2: слияние под уже выбранным именем.
	Прогресс в общей шкале: MERGE_START..100%.
	Mf.items здесь не меняется: готовый Mf отдаётся через finished_,
	а добавляется в список в GUI-потоке.
	"""

	MERGE_START = 30   # слияние занимает 30..100% общей шкалы

	def __init__(self, session: ImportSession, alias: str):
		super().__init__()
		self.sigs = CatalogImporterSignals()
		self.session = session
		self.alias = alias.strip()
		self.temp_folder = session.temp_folder
		self.remote_data = session.remote_data
		self.mf: Mf | None = None
		self.created_files: list[Path] = []

	def _progress(self, local_pct: int):
		"""local_pct: прогресс внутри слияния, 0..100."""
		self.sigs.progress_.emit(
			self.MERGE_START + int((100 - self.MERGE_START) * local_pct / 100)
		)

	def task(self):
		mf = None
		try:
			mf = self._import()
		except CatalogImportError as e:
			print(f"CatalogImporter: {e}")
			self._rollback_files()
			self.sigs.error_.emit()
		except Exception:
			print(traceback.format_exc())
			self._rollback_files()
			self.sigs.error_.emit()
		finally:
			self.session.cleanup()
		if mf is not None:
			self.sigs.progress_.emit(100)   # 100 только когда всё готово
			self.sigs.finished_.emit(mf)

	def _import(self) -> Mf:
		self.resolve_mf()
		self.merge_db()
		self.write_stop_list()
		return self.mf

	def resolve_mf(self):
		if Mf.is_alias_taken(self.alias):
			raise CatalogImportError(f"alias already taken: {self.alias}")

		paths = list(self.remote_data[Strings.mf_paths])
		if not paths:
			raise CatalogImportError("catalog has no paths")

		self.mf = Mf(
			mf_alias=self.alias,
			mf_paths=paths,
			mf_stop_list=[s for s in self.remote_data[Strings.mf_stop_list] if s],
			mf_current_path=None,
			auto_update=bool(self.remote_data.get(Strings.mf_auto_update, False)),
		)

	def merge_db(self):
		remote_engine = sqlalchemy.create_engine(
			f"sqlite:///{self.temp_folder / Static.DB_FILE.name}"
		)
		try:
			with remote_engine.connect() as remote:
				thumb_rows = [dict(r) for r in remote.execute(
					sqlalchemy.select(Thumbs.table)
				).mappings().all()]
				dir_rows = [dict(r) for r in remote.execute(
					sqlalchemy.select(Dirs.table)
				).mappings().all()]
		finally:
			remote_engine.dispose()

		total = len(thumb_rows) or 1
		last_pct = -1
		new_thumbs = []

		with zipfile.ZipFile(self.session.zip_path, "r") as zf:
			for i, row in enumerate(thumb_rows, 1):
				row = {k: v for k, v in row.items() if k != "id"}
				row["brand"] = self.alias
				row["short_hash"] = self._import_thumb(
					zf, row["short_hash"], row["short_src"]
				)
				new_thumbs.append(row)

				pct = int(90 * i / total)
				if pct != last_pct:
					last_pct = pct
					self._progress(pct)

		new_dirs = []
		for row in dir_rows:
			row = {k: v for k, v in row.items() if k != "id"}
			row["brand"] = self.alias
			new_dirs.append(row)

		with Dbase.main_engine.begin() as local:
			if new_thumbs:
				local.execute(sqlalchemy.insert(Thumbs.table), new_thumbs)
			if new_dirs:
				local.execute(sqlalchemy.insert(Dirs.table), new_dirs)

	def _import_thumb(self, zf: zipfile.ZipFile, remote_rel: str, rel_img_path: str) -> str:
		"""Пишет миниатюру из архива сразу в HASHDIR нового каталога."""
		name = remote_rel.strip(os.sep)
		dst = Path(self.mf.create_abs_thumb_path(rel_img_path))
		if not dst.exists():
			self.created_files.append(dst)   # до записи: частичный файл тоже откатится
			with zf.open(name) as src, open(dst, "wb") as out:
				shutil.copyfileobj(src, out, 1024 * 1024)
		return Mf.get_rel_thumb_path(str(dst))

	def write_stop_list(self):
		self.mf.mf_stop_list = [s for s in self.mf.mf_stop_list if s]

	def _rollback_files(self):
		"""Удаляет только файлы, которые скопировал этот импорт."""
		for path in self.created_files:
			try:
				path.unlink(missing_ok=True)
			except OSError as e:
				print(f"CatalogImporter: откат {path} не удался: {e}")
		self.created_files.clear()


# ==========================================
# Переименование alias архива
# ==========================================

class MfRenamerSignals(QObject):
	progress_ = pyqtSignal(int)        # прогресс в процентах
	finished = pyqtSignal(bool, str)   # ok, сообщение


class MfRenamer(URunnable):
	"""
	Переименование alias архива. Меняет только диск и БД.
	Mf в памяти и mf.json обновляет GUI-поток по сигналу finished.

	Порядок:
	  1. собрать папки миниатюр: из БД (родители short_hash) + по имени (строгий шаблон)  0-10%
	  2. переименовать папки на диске                                                    10-80%
	  3. обновить thumbs.short_hash и brand, dirs.brand в одной транзакции              80-100%

	Если шаг 3 падает, откатываются шаги 2.
	"""

	def __init__(self, old_alias: str, new_alias: str):
		super().__init__()
		self.old_alias = old_alias
		self.new_alias = new_alias.strip()
		self.signals = MfRenamerSignals()
		self.setAutoDelete(True)

	def task(self):
		try:
			ok, msg = self._rename()
		except Exception as e:
			print(traceback.format_exc())
			ok, msg = False, f"неожиданная ошибка: {e}"
		self.signals.progress_.emit(100)
		self.signals.finished.emit(ok, msg)

	def _validate(self, mf: Mf) -> str | None:
		new = self.new_alias
		if not new:
			return "новый alias пустой"
		if _BAD_CHARS.search(new):
			return "alias содержит недопустимые символы"
		if new == self.old_alias:
			return "alias не изменился"
		if Mf.is_alias_taken(new, exclude=mf):
			return f"alias {new!r} уже занят другим архивом"
		return None

	@staticmethod
	def _folder_alias_ok(folder_name: str, alias: str) -> bool:
		m = _FOLDER_RE.match(folder_name)
		return m is not None and m.group("alias") == alias

	def _db_rows(self) -> list[tuple[int, str]]:
		"""(id, short_hash) всех миниатюр архива. Пустые hash пропускаются."""
		with Dbase.main_engine.connect() as conn:
			stmt = sqlalchemy.select(Thumbs.id, Thumbs.rel_thumb_path).where(
				Thumbs.mf_alias == self.old_alias,
				Thumbs.rel_thumb_path.is_not(None),
			)
			return [(r[0], r[1]) for r in conn.execute(stmt).all()]

	def _collect_folders(self, rows: list[tuple[int, str]]) -> tuple[set[str], list[str]]:
		"""
		Возвращает (папки из БД, папки только по имени).
		Папки по имени берутся только если все файлы в них похожи на миниатюры.
		"""
		db_folders: set[str] = set()
		for _, short_hash in rows:
			parts = short_hash.split("/")
			if len(parts) >= 2 and self._folder_alias_ok(parts[-2], self.old_alias):
				db_folders.add(parts[-2])
			else:
				print(f"rename: короткий путь миниатюры не разобран: {short_hash}")

		name_only: list[str] = []
		hashdir = Static.HASHDIR
		if hashdir.exists():
			for p in hashdir.iterdir():
				if not p.is_dir() or not self._folder_alias_ok(p.name, self.old_alias):
					continue
				if p.name in db_folders:
					continue
				bad = [f.name for f in p.iterdir() if not _THUMB_RE.match(f.name)]
				if bad:
					print(f"rename: папка {p.name} пропущена, чужие файлы: {bad[:5]}")
					continue
				name_only.append(p.name)
				print(f"rename: папка {p.name} найдена только по имени")

		return db_folders, name_only

	def _new_folder_name(self, old_folder: str) -> str:
		return f"{self.new_alias}-{old_folder[-2:]}"

	def _swap_hash(self, short_hash: str) -> str:
		"""'/HASHDIR/old-ab/<md5>.jpg' -> '/HASHDIR/new-ab/<md5>.jpg'."""
		parts = short_hash.split("/")
		parts[-2] = self._new_folder_name(parts[-2])
		return "/".join(parts)

	def _write_hashes(self, pairs: list[tuple[int, str]], alias_to: str):
		"""Одна транзакция: новые short_hash, brand в thumbs и dirs."""
		source = self.old_alias if alias_to == self.new_alias else self.new_alias
		with Dbase.main_engine.begin() as conn:
			if pairs:
				conn.execute(
					sqlalchemy.update(Thumbs.table)
					.where(Thumbs.id == sqlalchemy.bindparam("b_id"))
					.values({Thumbs.rel_thumb_path.name: sqlalchemy.bindparam("b_hash")}),
					[{"b_id": tid, "b_hash": h} for tid, h in pairs],
				)
			conn.execute(
				sqlalchemy.update(Thumbs.table)
				.where(Thumbs.mf_alias == source)
				.values({Thumbs.mf_alias.name: alias_to})
			)
			conn.execute(
				sqlalchemy.update(Dirs.table)
				.where(Dirs.mf_alias == source)
				.values({Dirs.mf_alias.name: alias_to})
			)

	@staticmethod
	def _is_case_only(a: Path, b: Path) -> bool:
		return a.name != b.name and a.name.lower() == b.name.lower()

	def _rename(self) -> tuple[bool, str]:
		self.signals.progress_.emit(0)

		mf = next((m for m in Mf.items if m.mf_alias == self.old_alias), None)
		if mf is None:
			return False, f"архив {self.old_alias!r} не найден"

		err = self._validate(mf)
		if err:
			return False, err

		rows = self._db_rows()
		db_folders, name_only = self._collect_folders(rows)
		folders = sorted(db_folders | set(name_only))

		plan: list[tuple[Path, Path]] = []
		for name in folders:
			src = Static.HASHDIR / name
			dst = Static.HASHDIR / self._new_folder_name(name)
			# на регистронезависимой ФС dst.exists() для смены регистра всегда True
			if not self._is_case_only(src, dst) and dst.exists():
				return False, f"папка миниатюр уже существует: {dst.name}"
			plan.append((src, dst))

		self.signals.progress_.emit(10)

		old_pairs = list(rows)
		new_pairs = [(tid, self._swap_hash(h)) for tid, h in rows]

		steps: list[tuple[Path, Path]] = []   # каждый os.rename, нужен для отката
		db_done = False

		def move(a: Path, b: Path):
			os.rename(a, b)
			steps.append((a, b))

		total = len(plan) or 1
		last_pct = 10
		try:
			for i, (src, dst) in enumerate(plan, 1):
				if self._is_case_only(src, dst):
					# смена регистра через временное имя: так ФС точно фиксирует изменение
					tmp = src.with_name(f"{src.name}.~rename")
					if tmp.exists():
						raise OSError(f"временное имя занято: {tmp.name}")
					move(src, tmp)
					move(tmp, dst)
				else:
					move(src, dst)

				pct = 10 + int(70 * i / total)
				if pct != last_pct:
					last_pct = pct
					self.signals.progress_.emit(pct)

			self.signals.progress_.emit(80)
			self._write_hashes(new_pairs, self.new_alias)
			db_done = True

		except Exception:
			if db_done:
				try:
					self._write_hashes(old_pairs, self.old_alias)
				except Exception as e:
					print("rename: откат БД не удался:", e)
			self._undo(steps)
			raise

		return True, (
			f"{self.old_alias!r} -> {self.new_alias!r}: "
			f"папок {len(plan)} (из БД {len(db_folders)}, по имени {len(name_only)}), "
			f"строк thumbs {len(new_pairs)}"
		)

	@staticmethod
	def _undo(steps: list[tuple[Path, Path]]):
		# откатываем в обратном порядке каждый реальный rename, включая временные шаги
		for a, b in reversed(steps):
			try:
				os.rename(b, a)
			except OSError as e:
				print(f"rename: откат {b} -> {a} не удался:", e)


# ==========================================
# Экспорт каталога
# ==========================================

class CatalogExporterSignals(QObject):
	progress_ = pyqtSignal(int)
	finished_ = pyqtSignal(Path)
	error_ = pyqtSignal()


class CatalogExporter(URunnable):
	"""Экспорт каталога в zip в фоне. Сигнал finished_(Path) или error_()."""

	def __init__(self, mf: Mf, auto_update: bool):
		super().__init__()
		self.sigs = CatalogExporterSignals()
		self.mf = mf
		self.auto_update = auto_update   # выбор пользователя при экспорте
		self.temp_folder = Static.APP_DATA_DIR / "_EXPORT_TEMP"
		self.thumbnails: list[tuple[Path, str]] = []

	def task(self):
		try:
			self.prepare()
			self.export_mf_json()
			self.sigs.progress_.emit(5)
			self.export_db()
			self.sigs.progress_.emit(15)
			self.crate_thumbnails()
			zip_path = self.export_zip()          # здесь архив уже закрыт и temp удалён
		except Exception:
			print(traceback.format_exc())
			shutil.rmtree(self.temp_folder, ignore_errors=True)
			self.sigs.error_.emit()
			return
		self.sigs.progress_.emit(100)             # 100 только после полной готовности
		self.sigs.finished_.emit(zip_path)

	def export_zip(self) -> Path:
		db_path = self.temp_folder / Static.DB_FILE.name
		zip_path = Path.home() / "Downloads" / f"{Static.APP_NAME}-{self.mf.mf_alias}.zip"

		total = len(self.thumbnails) or 1
		last_pct = 15

		with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
			zf.write(self.temp_folder / Static.MF_JSON.name, arcname=Static.MF_JSON.name)
			zf.write(db_path, arcname=Static.DB_FILE.name)

			for i, (abs_path, arcname) in enumerate(self.thumbnails, 1):
				if abs_path.exists():
					# JPEG уже сжат, deflate только тратит CPU
					zf.write(abs_path, arcname=arcname, compress_type=zipfile.ZIP_STORED)
				# прогресс идёт до 95, остальное оставляем на закрытие архива и очистку
				pct = 15 + int(80 * i / total)
				if pct != last_pct:
					last_pct = pct
					self.sigs.progress_.emit(pct)

		shutil.rmtree(self.temp_folder, ignore_errors=True)
		return zip_path

	def export_db(self):
		db_path = self.temp_folder / Static.DB_FILE.name
		if db_path.exists():
			db_path.unlink()

		src_engine = Dbase.main_engine
		dst_engine = sqlalchemy.create_engine(f"sqlite:///{db_path}")

		try:
			METADATA.create_all(dst_engine)

			with src_engine.connect() as src:
				thumb_rows = src.execute(
					sqlalchemy.select(Thumbs.table).where(Thumbs.mf_alias == self.mf.mf_alias)
				).mappings().all()

				dir_rows = src.execute(
					sqlalchemy.select(Dirs.table).where(Dirs.mf_alias == self.mf.mf_alias)
				).mappings().all()

			with dst_engine.begin() as dst:
				if thumb_rows:
					dst.execute(sqlalchemy.insert(Thumbs.table), [dict(r) for r in thumb_rows])
				if dir_rows:
					dst.execute(sqlalchemy.insert(Dirs.table), [dict(r) for r in dir_rows])
				dst.execute(sqlalchemy.text(f"PRAGMA user_version = {DB_SCHEMA_VERSION}"))
		finally:
			dst_engine.dispose()

	def prepare(self):
		if self.temp_folder.exists():
			shutil.rmtree(self.temp_folder)
		self.temp_folder.mkdir(exist_ok=True)

	def export_mf_json(self):
		mf_file = self.temp_folder / Static.MF_JSON.name
		data = self.mf.get_data()
		data[Strings.mf_paths] = [self.mf.mf_path]   # без old_mf_path
		data[Strings.mf_auto_update] = self.auto_update   # флаг из галочки экспорта
		with open(mf_file, "w", encoding="utf-8") as file:
			json.dump(data, file, ensure_ascii=False, indent=4)

	def crate_thumbnails(self):
		db_path = self.temp_folder / Static.DB_FILE.name
		engine = sqlalchemy.create_engine(f"sqlite:///{db_path}")
		try:
			with engine.connect() as conn:
				rel_thumb_paths = conn.execute(
					sqlalchemy.select(Thumbs.rel_thumb_path)
				).scalars().all()
		finally:
			engine.dispose()

		self.thumbnails = []
		for rel in rel_thumb_paths:
			if not rel:
				continue
			rel_clean = rel.strip(os.sep)
			self.thumbnails.append((Static.APP_DATA_DIR / rel_clean, rel_clean))


# ==========================================
# Миниатюры и полные изображения для просмотра
# ==========================================

class ThumbShowSignals(QObject):
	ready = pyqtSignal(int, str, object)   # req_id, rel_path, QImage


class ThumbShowTask(URunnable):
	"""Миниатюра из локального HASHDIR: читаем в пуле потоков, результат через свои сигналы."""

	def __init__(self, req_id: int, rel_path: str, abs_thumb: str):
		super().__init__()
		self.req_id = req_id
		self.rel_path = rel_path
		self.abs_thumb = abs_thumb
		self.sigs = ThumbShowSignals()

	def task(self):
		nd_array = Utils.load_thumbnail(self.abs_thumb)
		if nd_array is None:
			return
		qimg = Utils.display_qimage(nd_array)
		self.sigs.ready.emit(self.req_id, self.rel_path, qimg)


class FullSignals(QObject):
	ready = pyqtSignal(int, str, object)   # req_id, rel_path, QImage


class FullToQImageTask(URunnable):
	"""Полный массив из процесса превращаем в QImage в пуле потоков.
	Конвертация в профиль экрана уже выполнена в ImageArrayItemLoader, здесь её нет."""

	def __init__(self, req_id: int, rel_path: str, array: np.ndarray):
		super().__init__()
		self.req_id = req_id
		self.rel_path = rel_path
		self.array = array
		self.sigs = FullSignals()

	def task(self):
		qimg = Utils.qimage_from_array(self.array)
		self.sigs.ready.emit(self.req_id, self.rel_path, qimg)


# ==========================================
# Поиск нового корня каталога
# ==========================================

class MfRelinkerSignals(QObject):
	finished_ = pyqtSignal(list)


class MfRelinker(URunnable):
	"""
	Фоновый поиск нового корня для каталогов с недоступным путём. Mf не меняет.
	finished_(list): [(alias, старый путь, новый путь, процент), ...]
	"""

	def __init__(self, targets: list[tuple[str, str]]):
		super().__init__()
		self.sigs = MfRelinkerSignals()
		self.targets = list(targets)   # копия: поток не читает Mf.items

	def task(self):
		found = []
		try:
			for alias, path in self.targets:
				if os.path.isdir(path):
					continue
				sample = CatalogIdentity.sample_db_images(Dbase.main_engine, alias)
				result = find_relinked_root_with_sample(alias, path, sample)
				if result is not None:
					new_path, percent = result
					found.append((alias, path, new_path, percent))
		except Exception:
			print(traceback.format_exc())
		self.sigs.finished_.emit(found)


# ==========================================
# Проверка доступности каталога (SMB и медленные диски)
# ==========================================

class PathProbeSignals(QObject):
	done = pyqtSignal(str, bool)   # path, доступен ли


class PathProbe(URunnable):
	"""
	Проверка доступности пути в фоне: stat на SMB может блокироваться секундами,
	поэтому в GUI-потоке её не делаем. Результат сверяется с путём на стороне окна.
	"""

	def __init__(self, path: str):
		super().__init__()
		self.path = path
		self.sigs = PathProbeSignals()

	def task(self):
		try:
			ok = RootProbe.is_available(self.path)
		except Exception:
			ok = False
		self.sigs.done.emit(self.path, ok)



def release_shm(item: ImageArrayItem):
	"""Удаляет shared memory, которую процесс создал, но которую никто не забрал."""
	try:
		shm = shared_memory.SharedMemory(name=item.shm_name)
		shm.close()
		shm.unlink()
	except FileNotFoundError:
		pass


class ShmToQImageSignals(QObject):
	ready = pyqtSignal(int, str, object)   # req_id, rel_path, QImage


class ShmToQImageTask(URunnable):
	"""Копирует массив из shared memory в QImage и освобождает сегмент."""

	def __init__(self, req_id: int, rel_path: str, item: ImageArrayItem):
		super().__init__()
		self.req_id = req_id
		self.rel_path = rel_path
		self.item = item
		self.sigs = ShmToQImageSignals()

	def task(self):
		# предположение: ImageArrayItem хранит shape и dtype массива
		shm = shared_memory.SharedMemory(name=self.item.shm_name)
		try:
			# copy обязателен: после close() буфер shm недоступен
			array = np.ndarray(
				self.item.shape, dtype=self.item.dtype, buffer=shm.buf
			).copy()
		finally:
			shm.close()
			shm.unlink()

		qimg = Utils.qimage_from_array(array)
		self.sigs.ready.emit(self.req_id, self.rel_path, qimg)


class ReapTaskSignals(QObject):
	pass   # сигналов нет, задача только завершает процесс и чистит ресурсы


class ReapTask(URunnable):
	"""
	Дожидается завершения процесса загрузки (или принудительно останавливает его)
	и освобождает результаты, которые никто не забрал.
	"""

	JOIN_TIMEOUT_S = 5

	def __init__(self, worker):
		super().__init__()
		self.worker = worker   # ProcessWorker

	def task(self):
		# предположение: ProcessWorker наследует multiprocessing.Process
		self.worker.join(self.JOIN_TIMEOUT_S)
		if self.worker.is_alive():
			self.worker.terminate()
			self.worker.join()

		queue = self.worker.process_queue
		while True:
			try:
				item = queue.get_nowait()
			except Empty:
				break
			if isinstance(item, ImageArrayItem):
				release_shm(item)


class CancelToken:
	"""Флаг отмены для задачи в пуле. Пишется из GUI-потока, читается в задаче."""

	def __init__(self):
		self.cancelled = False

	def cancel(self):
		self.cancelled = True


class HddListLoaderSigs(QObject):
	chunk = pyqtSignal(int, list)   # generation, [(row, QImage), ...]


class HddListLoader(URunnable):
	"""
	Одна задача на все переданные строки. Результат отдаёт порциями CHUNK_ROWS.
	Если cancel.cancelled стал True, задача завершается без эмита.
	"""
	THUMB_RADIUS = 6     # логический радиус скругления, px
	CHUNK_ROWS = 32      # сколько иконок уходит в GUI одним сигналом

	def __init__(self, generation: int, rows_items: list[tuple[int, DataItem]],
				 style: str = ThumbStyle.BLUR_SQUARE, cancel: CancelToken | None = None):
		super().__init__()
		self.generation = generation
		self.rows_items = list(rows_items)
		self.size = Static.THUMB_WIDTHS[Dynamic.current_pixmap_size_index] // 2
		self.style = style
		self.cancel = cancel if cancel is not None else CancelToken()
		self.sigs = HddListLoaderSigs()

	@classmethod
	def make_thumb_qimage(cls, src: QImage, logic_size: int,
						  style: str = ThumbStyle.BLUR_SQUARE,
						  radius: float | None = None) -> QImage:
		r = cls.THUMB_RADIUS if radius is None else radius
		return compose_thumb(src, (logic_size, logic_size), r, style)

	def _emit(self, chunk: list[tuple[int, QImage]]):
		if chunk and not self.cancel.cancelled:
			self.sigs.chunk.emit(self.generation, chunk)

	def task(self):
		chunk: list[tuple[int, QImage]] = []
		for row, data_item in self.rows_items:
			if self.cancel.cancelled:
				return
			try:
				abs_path = Mf.get_abs_thumb_path(data_item.rel_thumb_path)
				nd_array = Utils.load_thumbnail(abs_path)
				base = Utils.display_qimage(nd_array)
				chunk.append((row, self.make_thumb_qimage(base, self.size, self.style)))
			except Exception:
				continue   # одна битая миниатюра не должна ронять остальные

			if len(chunk) >= self.CHUNK_ROWS:
				self._emit(chunk)
				chunk = []
		self._emit(chunk)