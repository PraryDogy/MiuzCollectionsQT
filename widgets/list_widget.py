import os
from contextlib import contextmanager
from functools import partial

from PyQt6.QtCore import (QEvent, QMimeData, QPoint, QRect, QRectF, QSize, Qt,
                          QTimer, QUrl, pyqtSignal)
from PyQt6.QtGui import (QAction, QColor, QContextMenuEvent, QDrag, QFont,
                         QFontMetrics, QHelpEvent, QIcon, QImage, QKeyEvent,
                         QMouseEvent, QPainter, QPixmap, QResizeEvent)
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (QApplication, QHBoxLayout, QRubberBand, QToolTip,
                             QVBoxLayout)

from cfg import Dynamic, JsonData, Static
from system.icon_cache import gray
from system.items import DataItem, Mf
from system.lang import Lng
from system.qrunnable import (AppsScanner, HddListLoader, ThumbArrayTask,
                              ThumbHddLoader, ThumbnailsLoader, ThumbSignals,
                              UThreadPool)
from system.utils import Utils

from ._base_widgets import (TransparentFrame, TransparentLabel,
                            TransparentWidget, UListWidget, UListWidgetItem,
                            UMenu, UScrollVerticalArea, USep, WrapLabel)
from ._grid_controls import GridControlsWidget, NewBanner, TagsWidget, UpBtn
from .actions import (CopyFiles, CopyPath, GoToThumbnail, OpenInView,
                      PasteFiles, RemoveFiles, RevealInFinder, Save, SetFav,
                      ShowTogetherAction, UpdateThumbAction, WinInfoAction)


class _ListWidget(UListWidget):
	PREFETCH_PAGES = 1.0  # за сколько страниц до низа начинать подгрузку
	ITEM_PADDING = 10      # отступ сверху и снизу у каждого элемента, px

	def __init__(self, *args):
		super().__init__()
		self._generation = 0     # увеличивается при сбросе; устаревшие ответы отбрасываются
		self._loading = False    # запрошена порция текстовых элементов
		self._exhausted = False  # в БД больше нет записей
		self.apply_icon_size()   # до загрузки первых элементов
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
		"""Вызывать после смены Dynamic.current_pixmap_size_index: меняет iconSize и перезагружает список."""
		self.apply_icon_size()
		self.load_db_items()

	def _make_item(self, filename: str) -> UListWidgetItem:
		item = UListWidgetItem(self, filename)
		item.setSizeHint(QSize(self.iconSize().width(), self.item_height()))
		return item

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
		self._loading = False
		self._exhausted = False
		self.clear()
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

		self._load_icons(generation, start_row, data_items)
		# maximum() обновляется только после layout, поэтому проверяем с задержкой
		QTimer.singleShot(0, self._maybe_load_more)

	def _load_icons(self, generation: int, start_row: int, data_items: list[DataItem]):
		rows_items = [(start_row + i, item) for i, item in enumerate(data_items)]
		task = HddListLoader(generation, rows_items)
		task.sigs.finished.connect(self._on_icons_ready)
		UThreadPool.start(task)

	def _on_icons_ready(self, generation: int, icons: list):
		if generation != self._generation:
			return
		for row, qimage in icons:
			if row < self.count():
				self.item(row).setIcon(QIcon(QPixmap.fromImage(qimage)))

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

		self.grid_controls = GridControlsWidget()
		self.content_layout.addWidget(self.grid_controls)

		self.list_widget = _ListWidget()
		self.content_layout.addWidget(self.list_widget)