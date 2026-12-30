from functools import partial

from PyQt6.QtCore import QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import QVBoxLayout

from cfg import Dynamic, Static
from system.items import DataItem
from system.qrunnable import (BlurImgBgTask, HddListLoader, ThumbnailsLoader,
                              UThreadPool)

from ._base_widgets import TransparentWidget, UListWidget, UListWidgetItem
from ._grid_controls import GridToolBar


class _ListWidget(UListWidget):
	PREFETCH_PAGES = 1.0  # за сколько страниц до низа начинать подгрузку
	ITEM_PADDING = 10      # отступ сверху и снизу у каждого элемента, px
	PLACEHOLDER_GRAY = QColor(128, 128, 128)
	PLACEHOLDER_SRC_SIZE = 256  # исходный серый квадрат, создаётся один раз на класс

	_src_placeholder: QImage | None = None  # общий серый QImage

	def __init__(self, *args):

		# HddListLoader.THUMB_RADIUS = 0

		super().__init__()
		self._generation = 0     # увеличивается при сбросе списка из БД
		self._icon_gen = 0       # увеличивается при сбросе или смене размера иконок
		self._loading = False    # запрошена порция текстовых элементов
		self._exhausted = False  # в БД больше нет записей

		self._data_items: list[DataItem] = []   # данные по строкам, порядок = порядок строк
		self._sources: dict[int, QPixmap] = {}  # исходные загруженные иконки по строке

		self._placeholder_icons: dict[int, QIcon] = {}  # готовая заглушка по размеру
		self._placeholder_pending: set[int] = set()     # размеры, для которых идёт расчёт

		self.apply_icon_size()   # до загрузки первых элементов
		self._ensure_placeholder()
		self.verticalScrollBar().valueChanged.connect(self.checkScrollValue)
		self.load_db_items()

	# ---------- размер иконок и строк ----------

	def thumb_size(self) -> int:
		return Static.THUMB_WIDTHS[Dynamic.current_pixmap_size_index] // 2

	def item_height(self) -> int:
		return self.thumb_size() + self.ITEM_PADDING * 2

	def apply_icon_size(self):
		size = self.thumb_size()
		self.setIconSize(QSize(size, size))

	def resize_thumbnails(self):
		"""
		Вызывать после смены Dynamic.current_pixmap_size_index.
		Текущие иконки масштабируются сразу, затем грузятся настоящие для нового размера.
		"""
		self.apply_icon_size()
		self._icon_gen += 1  # ответы старого размера больше не применяются
		self._ensure_placeholder()
		self._rescale_loaded_icons()
		self._reload_all_icons()

	# ---------- заглушка ----------

	@classmethod
	def _source_placeholder(cls) -> QImage:
		"""Серый QImage создаётся один раз на весь класс."""
		if cls._src_placeholder is None:
			img = QImage(cls.PLACEHOLDER_SRC_SIZE, cls.PLACEHOLDER_SRC_SIZE,
						 QImage.Format.Format_ARGB32_Premultiplied)
			img.fill(cls.PLACEHOLDER_GRAY)
			cls._src_placeholder = img
		return cls._src_placeholder

	def _ensure_placeholder(self):
		"""Если заглушка для текущего размера готова, раздаём её; иначе запускаем расчёт."""
		size = self.thumb_size()
		if size in self._placeholder_icons:
			self._apply_placeholders()
		elif size not in self._placeholder_pending:
			self._placeholder_pending.add(size)
			task = BlurImgBgTask(
				self._source_placeholder(),
				size=(size, size),
				radius=HddListLoader.THUMB_RADIUS,
			)
			task.sigs.finished_.connect(partial(self._on_placeholder_ready, size))
			UThreadPool.start(task)

	def _on_placeholder_ready(self, size: int, qimg: QImage):
		self._placeholder_pending.discard(size)
		self._placeholder_icons[size] = QIcon(QPixmap.fromImage(qimg))
		if size == self.thumb_size():
			self._apply_placeholders()

	def _placeholder_icon(self) -> QIcon:
		return self._placeholder_icons.get(self.thumb_size(), QIcon())

	def _apply_placeholders(self):
		"""Ставит заглушку всем строкам, у которых ещё нет настоящей иконки."""
		icon = self._placeholder_icon()
		for row in range(self.count()):
			if row not in self._sources:
				self.item(row).setIcon(icon)

	def _make_item(self, filename: str) -> UListWidgetItem:
		item = UListWidgetItem(self, filename)
		item.setSizeHint(QSize(self.iconSize().width(), self.item_height()))
		item.setIcon(self._placeholder_icon())
		return item

	def _rescale_loaded_icons(self):
		size = self.thumb_size()
		height = self.item_height()
		for row in range(self.count()):
			item = self.item(row)
			item.setSizeHint(QSize(size, height))
			src = self._sources.get(row)
			if src is not None:
				scaled = src.scaled(
					size, size,
					Qt.AspectRatioMode.KeepAspectRatio,
					Qt.TransformationMode.SmoothTransformation,
				)
				item.setIcon(QIcon(scaled))
			else:
				item.setIcon(self._placeholder_icon())

	def _reload_all_icons(self):
		step = Static.THUMBS_LOAD_LIMIT
		for start in range(0, len(self._data_items), step):
			self._load_icons(start, self._data_items[start:start + step])

	# ---------- скролл и подгрузка ----------

	def checkScrollValue(self, value: int):
		self._update_up_btn(value)
		self._maybe_load_more()

	def _maybe_load_more(self):
		if self._loading or self._exhausted:
			return
		bar = self.verticalScrollBar()
		# maximum() == 0 означает, что всё помещается в окно: тогда тоже грузим,
		# пока окно не заполнится или записи не закончатся
		distance_to_bottom = bar.maximum() - bar.value()
		if distance_to_bottom <= bar.pageStep() * self.PREFETCH_PAGES:
			self.load_more_db_items()

	# ---------- публичные методы загрузки ----------

	def load_db_items(self):
		"""Полный сброс и загрузка первой порции."""
		self._generation += 1
		self._icon_gen += 1
		self._loading = False
		self._exhausted = False
		self.clear()
		self._data_items.clear()
		self._sources.clear()
		self._request_page()

	def load_more_db_items(self):
		if self._loading or self._exhausted:
			return
		Dynamic.loaded_thumbs += Static.THUMBS_LOAD_LIMIT
		self._request_page()

	# ---------- внутренняя логика ----------

	def _request_page(self):
		self._loading = True
		task = ThumbnailsLoader()
		task.sigs.finished_.connect(partial(self._on_page_ready, self._generation))
		UThreadPool.start(task)

	def _on_page_ready(self, generation: int, data_items: list[DataItem]):
		if generation != self._generation:
			return  # ответ от предыдущего сброса
		self._loading = False

		if not data_items:
			self._exhausted = True
			return

		start_row = self.count()
		for data_item in data_items:
			self.addItem(self._make_item(data_item.filename))
		self._data_items.extend(data_items)

		self._load_icons(start_row, data_items)
		# maximum() обновляется только после layout, поэтому проверяем с задержкой
		QTimer.singleShot(0, self._maybe_load_more)

	def _load_icons(self, start_row: int, data_items: list[DataItem]):
		rows_items = [(start_row + i, item) for i, item in enumerate(data_items)]
		task = HddListLoader(self._icon_gen, rows_items)
		task.sigs.finished.connect(self._on_icons_ready)
		UThreadPool.start(task)

	def _on_icons_ready(self, generation: int, icons: list):
		if generation != self._icon_gen:
			return  # ответ для старого размера или старого списка
		for row, qimage in icons:
			if row < self.count():
				pix = QPixmap.fromImage(qimage)
				self._sources[row] = pix
				self.item(row).setIcon(QIcon(pix))

	def _update_up_btn(self, value: int | None = None):
		return


class ListWidget(TransparentWidget):
	load_st_grid = pyqtSignal()
	scan_all_forced = pyqtSignal()
	scan_current_forced = pyqtSignal()
	remove_files = pyqtSignal(list)
	save_files = pyqtSignal(list)
	path_bar_update = pyqtSignal(str)
	open_img_view = pyqtSignal()
	open_info_win = pyqtSignal(DataItem)
	copy_path = pyqtSignal(list)
	reveal_in_finder = pyqtSignal(list)
	set_fav = pyqtSignal(tuple)
	open_in_app = pyqtSignal(tuple)
	paste_files = pyqtSignal()
	set_files_to_copy = pyqtSignal(list)
	update_thumb = pyqtSignal(list)
	go_to_thumbnail = pyqtSignal(str)
	finished_ = pyqtSignal()
	open_filters_win = pyqtSignal()
	selection_count_changed = pyqtSignal(int)
	clear_word_search = pyqtSignal()
	open_word_search = pyqtSignal()
	clear_img_search = pyqtSignal()
	open_img_search = pyqtSignal()
	reset_all_filters = pyqtSignal()
	open_not_found = pyqtSignal()
	not_found_list = pyqtSignal(list)

	def __init__(self):
		super().__init__()

		self.content_layout = QVBoxLayout(self)
		self.content_layout.setContentsMargins(0, 0, 0, 0)
		self.content_layout.setSpacing(5)

		self.grid_toolbar = GridToolBar()

		self.grid_toolbar.open_filters_win.connect(self.open_filters_win.emit)
		self.grid_toolbar.load_st_grid.connect(self.load_st_grid.emit)
		self.grid_toolbar.open_img_search.connect(self.open_img_search.emit)
		self.grid_toolbar.open_word_search.connect(self.open_word_search.emit)
		self.grid_toolbar.clear_img_search.connect(self.clear_img_search.emit)
		self.grid_toolbar.clear_word_search.connect(self.clear_word_search.emit)
		self.grid_toolbar.reset_all_filters.connect(self.reset_all_filters.emit)
		self.grid_toolbar.open_not_found.connect(self.open_not_found.emit)
		# self.grid_toolbar.show_pending.connect(self._show_pending)

		self.content_layout.addWidget(self.grid_toolbar)

		self.list_widget = _ListWidget()
		self.content_layout.addWidget(self.list_widget)

	def resize_thumbnails(self):
		self.list_widget.resize_thumbnails()