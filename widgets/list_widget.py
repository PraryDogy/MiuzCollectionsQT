from functools import partial

from PyQt6.QtCore import QSize, QTimer
from PyQt6.QtGui import QIcon, QPixmap

from cfg import Dynamic, Static
from system.items import DataItem
from system.qrunnable import HddListLoader, ThumbnailsLoader, UThreadPool

from ._base_widgets import UListWidget, UListWidgetItem


class ListWidget(UListWidget):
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