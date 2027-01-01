import os
from functools import partial

from PyQt6.QtCore import QEvent, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (QAction, QColor, QIcon, QImage, QPainter,
                         QPainterPath, QPixmap)
from PyQt6.QtWidgets import QVBoxLayout

from cfg import Dynamic, Static
from system.items import DataItem, Mf
from system.lang import Lng
from system.multiprocess import ProcessWorker, UpdateThumb
from system.qrunnable import (BlurImgBgTask, HddListLoader, ThumbnailsLoader,
                              UThreadPool)
from system.utils import Utils

from ._base_widgets import (TransparentWidget, UListWidget, UListWidgetItem,
                            UMenu)
from ._grid_controls import GridToolBar
from .actions import (CopyFiles, CopyPath, GoToThumbnail, OpenInView,
                      PasteFiles, RemoveFiles, RevealInFinder, Save, SetFav,
                      UpdateThumbAction, WinInfoAction)
from .view_base import ViewContract, bind_toolbar

STAR = "\u2605"


class CustomItem(UListWidgetItem):
	def __init__(self, parent, data_item: DataItem):
		rows = [
			data_item.filename,
			f"{Lng.changed_short} {data_item.day_month_year}",
			f"{Lng.type_} {data_item.ext}"
		]
		text = "\n".join(rows)
		super().__init__(parent, text)
		self.data_item = data_item


class _ListWidget(UListWidget):
	open_img_view = pyqtSignal()
	page_loaded = pyqtSignal()                 # после каждой порции из БД
	context_requested = pyqtSignal(object, object)   # (QContextMenuEvent, DataItem | None)
	copy_requested = pyqtSignal(list)   # список abs_path для Ctrl+C
	paste_requested = pyqtSignal()      # Ctrl+V, решение принимает ListWidget
	path_bar_update = pyqtSignal(str)

	PREFETCH_PAGES = 1.0
	ITEM_PADDING = 10
	PLACEHOLDER_GRAY = QColor(128, 128, 128)
	PLACEHOLDER_SRC_SIZE = 256

	_src_placeholder: QImage | None = None

	def __init__(self, *args):
		super().__init__()
		self._generation = 0     # сброс списка из БД
		self._icon_gen = 0       # сброс списка или смена размера иконок
		self._loading = False
		self._exhausted = False

		self._data_items: list[DataItem] = []   # порядок = порядок строк
		self._rows: dict[str, int] = {}         # rel_path -> строка
		self._sources: dict[int, QImage] = {}   # квадратный композит по строке

		self._placeholder_icons: dict[int, QIcon] = {}
		self._placeholder_pending: set[int] = set()

		self.itemSelectionChanged.connect(self.on_selection_changed)
		self.apply_icon_size()
		self._ensure_placeholder()
		self.verticalScrollBar().valueChanged.connect(self.checkScrollValue)
		self.load_db_items()
		self.setAlternatingRowColors(True)

	# ---------- путь и выделение ----------

	def _dir_path(self) -> str:
		return Mf.current_mf.create_abs_path(Dynamic.current_dir)

	def on_selection_changed(self, *args):
		# клавиатура и программные изменения выделения
		current_item = self.currentItem()
		if isinstance(current_item, CustomItem):
			self.path_bar_update.emit(current_item.data_item.abs_path)
		else:
			self.path_bar_update.emit(self._dir_path())

	def clear_all_selection(self):
		"""Снимает выделение и текущий элемент, путь текущей папки испускается один раз."""
		self.blockSignals(True)
		try:
			self.clearSelection()
			self.setCurrentRow(-1)
		finally:
			self.blockSignals(False)
		self.path_bar_update.emit(self._dir_path())

	def mousePressEvent(self, e):
		# элемент под курсором определяем до базовой обработки
		item = self.itemAt(e.pos())

		# базовая обработка меняет выделение; сигналы глушим, чтобы не было лишних путей
		self.blockSignals(True)
		try:
			super().mousePressEvent(e)
		finally:
			self.blockSignals(False)

		# путь испускаем только для левой кнопки:
		# правую обрабатывает contextMenuEvent
		if e.button() != Qt.MouseButton.LeftButton:
			return

		if isinstance(item, CustomItem):
			self.path_bar_update.emit(item.data_item.abs_path)
		else:
			self.path_bar_update.emit(self._dir_path())

	# ---------- размер ----------

	def thumb_size(self) -> int:
		return Static.THUMB_WIDTHS[Dynamic.current_pixmap_size_index] // 2

	def item_height(self) -> int:
		return self.thumb_size() + self.ITEM_PADDING * 2

	def apply_icon_size(self):
		size = self.thumb_size()
		self.setIconSize(QSize(size, size))

	def resize_thumbnails(self):
		"""Текущие иконки сразу перерисовываются в новый размер, затем грузятся настоящие."""
		self.apply_icon_size()
		self._icon_gen += 1
		self._ensure_placeholder()
		self._rescale_loaded_icons()
		self._reload_all_icons()

	# ---------- скругление ----------

	@staticmethod
	def _round_icon(src: QImage, size: int) -> QIcon:
		"""Вписывает квадратный композит в size x size и обрезает скруглением."""
		dpr = Static.DPR
		phys = int(size * dpr)

		out = QImage(phys, phys, QImage.Format.Format_ARGB32_Premultiplied)
		out.fill(Qt.GlobalColor.transparent)

		painter = QPainter(out)
		painter.setRenderHint(QPainter.RenderHint.Antialiasing)
		painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
		r = HddListLoader.THUMB_RADIUS * dpr
		path = QPainterPath()
		path.addRoundedRect(QRectF(0, 0, phys, phys), r, r)
		painter.setClipPath(path)
		painter.drawImage(QRectF(0, 0, phys, phys), src)
		painter.end()

		out.setDevicePixelRatio(dpr)
		return QIcon(QPixmap.fromImage(out))

	# ---------- заглушка ----------

	@classmethod
	def _source_placeholder(cls) -> QImage:
		if cls._src_placeholder is None:
			img = QImage(cls.PLACEHOLDER_SRC_SIZE, cls.PLACEHOLDER_SRC_SIZE,
						 QImage.Format.Format_ARGB32_Premultiplied)
			img.fill(cls.PLACEHOLDER_GRAY)
			cls._src_placeholder = img
		return cls._src_placeholder

	def _ensure_placeholder(self):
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
		icon = self._placeholder_icon()
		for row in range(self.count()):
			if row not in self._sources:
				self.item(row).setIcon(icon)

	# ---------- элементы ----------

	def _make_item(self, data_item: DataItem) -> CustomItem:
		item = CustomItem(self, data_item)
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
				item.setIcon(self._round_icon(src, size))
			else:
				item.setIcon(self._placeholder_icon())

	def _reload_all_icons(self):
		step = Static.THUMBS_LOAD_LIMIT
		for start in range(0, len(self._data_items), step):
			self._load_icons(start, self._data_items[start:start + step])

	def _item_by_rel(self, rel_path: str) -> CustomItem | None:
		row = self._rows.get(rel_path)
		return None if row is None else self.item(row)

	# ---------- скролл и подгрузка ----------

	def checkScrollValue(self, value: int):
		self._maybe_load_more()

	def _maybe_load_more(self):
		if self._loading or self._exhausted:
			return
		bar = self.verticalScrollBar()
		distance_to_bottom = bar.maximum() - bar.value()
		if distance_to_bottom <= bar.pageStep() * self.PREFETCH_PAGES:
			self.load_more_db_items()

	# ---------- загрузка из БД ----------

	def load_db_items(self):
		"""Полный сброс и загрузка первой порции."""
		self._generation += 1
		self._icon_gen += 1
		self._loading = False
		self._exhausted = False
		self.clear()
		self._data_items.clear()
		self._rows.clear()
		self._sources.clear()
		self._request_page()

	def load_more_db_items(self):
		if self._loading or self._exhausted:
			return
		Dynamic.loaded_thumbs += Static.THUMBS_LOAD_LIMIT
		self._request_page()

	def _request_page(self):
		self._loading = True
		task = ThumbnailsLoader()
		task.sigs.finished_.connect(partial(self._on_page_ready, self._generation))
		UThreadPool.start(task)

	def _on_page_ready(self, generation: int, data_items: list[DataItem]):
		if generation != self._generation:
			return
		self._loading = False

		if not data_items:
			self._exhausted = True
			self.page_loaded.emit()
			return

		start_row = self.count()
		for data_item in data_items:
			self._rows[data_item.rel_path] = self.count()
			self.addItem(self._make_item(data_item))
		self._data_items.extend(data_items)

		self._load_icons(start_row, data_items)
		self.page_loaded.emit()
		QTimer.singleShot(0, self._maybe_load_more)

	def _load_icons(self, start_row: int, data_items: list[DataItem]):
		rows_items = [(start_row + i, item) for i, item in enumerate(data_items)]
		task = HddListLoader(self._icon_gen, rows_items)
		task.sigs.finished.connect(self._on_icons_ready)
		UThreadPool.start(task)

	def _on_icons_ready(self, generation: int, icons: list):
		if generation != self._icon_gen:
			return
		size = self.thumb_size()
		for row, qimage in icons:
			if row < self.count():
				self._sources[row] = qimage
				self.item(row).setIcon(self._round_icon(qimage, size))

	# ---------- выделение и меню ----------

	def contextMenuEvent(self, e):
		"""Выделение как у миниатюр: правый клик по невыделенному заменяет выделение."""
		item = self.itemAt(e.pos())
		clicked = item.data_item if isinstance(item, CustomItem) else None

		if clicked is not None:
			if not item.isSelected():
				self.clearSelection()
				self.setCurrentItem(item)
				item.setSelected(True)
		else:
			self.clear_all_selection()

		self.context_requested.emit(e, clicked)

	# ---------- контракт ----------

	def all_data_items(self) -> list[DataItem]:
		return list(self._data_items)

	def selected_data_items(self) -> list[DataItem]:
		items = self.selectedItems()
		if not items and self.currentItem() is not None:
			items = [self.currentItem()]
		return [i.data_item for i in items if isinstance(i, CustomItem)]

	def has_item(self, rel_path: str) -> bool:
		return rel_path in self._rows

	def scroll_value(self) -> int:
		return self.verticalScrollBar().value()

	def select_by_url(self, rel_path: str):
		self.select_by_urls([rel_path])

	def select_by_urls(self, rel_paths: list[str]):
		items = [i for i in (self._item_by_rel(r) for r in rel_paths) if i is not None]
		if not items:
			self.clearSelection()
			return
		# setCurrentItem сбрасывает выделение, поэтому сначала он, потом остальные
		self.setCurrentItem(items[0])
		for item in items:
			item.setSelected(True)

	def reveal_url(self, rel_path: str):
		item = self._item_by_rel(rel_path)
		if item is not None:
			self.scrollToItem(item)

	def restore_view(self, urls: list[str], scroll: int):
		present = [u for u in urls if u in self._rows]
		if not present:
			self.verticalScrollBar().setValue(scroll)
			return
		self.select_by_urls(present)
		QTimer.singleShot(0, lambda: self.reveal_url(present[0]))

	def apply_fav(self, rel_path: str, value: int):
		item = self._item_by_rel(rel_path)
		if item is None:
			return
		data = item.data_item
		data.fav = 1 if value else 0
		base = os.path.basename(rel_path)
		item.setText(f"{STAR} {base}" if value else base)

	def mark_updating(self, rel_paths: list[str]):
		"""Выбранные строки становятся серыми, пока не придёт новая миниатюра."""
		icon = self._placeholder_icon()
		for rel in rel_paths:
			row = self._rows.get(rel)
			if row is None:
				continue
			self._sources.pop(row, None)   # старый композит больше не нужен
			self.item(row).setIcon(icon)

	def apply_thumb_array(self, rel_path: str, array):
		row = self._rows.get(rel_path)
		if row is None:
			return
		if array is None:
			# обновление не удалось: вернуть иконку из файла
			self._load_icons(row, [self._data_items[row]])
			return
		size = self.thumb_size()
		base = Utils.display_qimage(array)
		src = HddListLoader.make_blur_bg_qimage(base, size, radius=0.0)
		self._sources[row] = src
		self.item(row).setIcon(self._round_icon(src, size))

	def keyPressEvent(self, e):
		ctrl = e.modifiers() == Qt.KeyboardModifier.ControlModifier

		if ctrl and e.key() == Qt.Key.Key_C:
			paths = [d.abs_path for d in self.selected_data_items()]
			if paths:
				self.copy_requested.emit(paths)
			return

		if ctrl and e.key() == Qt.Key.Key_V:
			self.paste_requested.emit()
			return

		if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
			if not e.isAutoRepeat() and self.currentItem() is not None:
				self.open_img_view.emit()
				return

		super().keyPressEvent(e)

	def mouseDoubleClickEvent(self, e):
		# открываем только если двойной клик пришёлся на элемент, а не на пустое место
		if self.itemAt(e.pos()) is not None:
			self.open_img_view.emit()
		return super().mouseDoubleClickEvent(e)


class ListWidget(ViewContract, TransparentWidget):
	load_st_grid = pyqtSignal()
	reload_requested = pyqtSignal()   # добавили или удалили файлы: WinMain пересоздаёт вид
	finished_ = pyqtSignal()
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
	selection_count_changed = pyqtSignal(int)
	open_filters_win = pyqtSignal()
	clear_word_search = pyqtSignal()
	open_word_search = pyqtSignal()
	clear_img_search = pyqtSignal()
	open_img_search = pyqtSignal()
	reset_all_filters = pyqtSignal()
	open_not_found = pyqtSignal()
	not_found_list = pyqtSignal(list)

	def __init__(self):
		super().__init__()
		self.files_to_copy = set()
		self._image_apps: dict[str, str] = {}
		self._update_tasks: set = set()

		self.content_layout = QVBoxLayout(self)
		self.content_layout.setContentsMargins(0, 0, 0, 0)
		self.content_layout.setSpacing(5)

		self.grid_toolbar = GridToolBar()
		bind_toolbar(self, self.grid_toolbar)
		self.content_layout.addWidget(self.grid_toolbar)

		self.list_widget = _ListWidget()
		self.list_widget.path_bar_update.connect(self.on_path_bar_update)
		self.list_widget.copy_requested.connect(self.set_files_to_copy.emit)
		self.list_widget.paste_requested.connect(self._on_paste_requested)
		self.grid_toolbar.empty_clicked.connect(self.list_widget.clear_all_selection)
		self.list_widget.page_loaded.connect(self.finished_.emit)
		self.list_widget.open_img_view.connect(self.open_img_view.emit)
		self.list_widget.context_requested.connect(self._on_context_requested)
		self.grid_toolbar.context_requested.connect(self._on_toolbar_context)
		self.content_layout.addWidget(self.list_widget)

		self.setFocusProxy(self.list_widget)

	# ---------- контекстное меню ----------

	def on_path_bar_update(self, path):
		self.path_bar_update.emit(path)

	def _on_toolbar_context(self, event):
		# как клик по пустому месту списка: снимаем выделение и показываем меню пустой области
		self.list_widget.clear_all_selection()
		self._on_context_requested(event, None)

	def _on_context_requested(self, event, clicked: DataItem | None):
		self.menu_ = UMenu(parent=self)
		if clicked is None:
			self._menu_empty()
		else:
			self._menu_item(clicked)
		self.menu_.show_menu_under_cursor(event)

	def _menu_empty(self):
		if self.files_to_copy:
			self.menu_.addSeparator()
			paste = PasteFiles(self.menu_)
			paste.triggered.connect(lambda: self.paste_files.emit())
			self.menu_.addAction(paste)
			self.menu_.addSeparator()

		update_grid = QAction(Lng.update_grid, self.menu_)
		update_grid.triggered.connect(lambda: self.load_st_grid.emit())
		self.menu_.addAction(update_grid)

		scan_current = QAction(Lng.scan_current_catalog, self.menu_)
		scan_current.triggered.connect(lambda: self.scan_current_forced.emit())
		self.menu_.addAction(scan_current)

		self.menu_.addSeparator()

		scan_all = QAction(Lng.scan_all_catalogs, self.menu_)
		scan_all.triggered.connect(lambda: self.scan_all_forced.emit())
		self.menu_.addAction(scan_all)

	def _menu_item(self, clicked: DataItem):
		data_items = self.selected_data_items()
		if clicked not in data_items:
			data_items = [clicked]

		rel_paths = [d.rel_path for d in data_items]
		abs_paths = [d.abs_path for d in data_items]

		act = OpenInView(self.menu_)
		act.triggered.connect(lambda: self.open_img_view.emit())
		self.menu_.addAction(act)

		if len(rel_paths) == 1:
			open_menu = UMenu(title=f"{Lng.open_in_app}", parent=self.menu_)
			act = QAction(Lng.open_default, open_menu)
			act.triggered.connect(lambda: self.open_in_app.emit((abs_paths, None)))
			open_menu.addAction(act)
			open_menu.addSeparator()

			for app_path, basename in self._image_apps.items():
				act = QAction(basename, open_menu)
				act.triggered.connect(
					lambda _, x=app_path: self.open_in_app.emit((abs_paths, x))
				)
				open_menu.addAction(act)

			self.menu_.addMenu(open_menu)
			self.menu_.addSeparator()

			fav = SetFav(self.menu_, clicked.fav)
			fav.triggered.connect(
				lambda: self.set_fav.emit((clicked.rel_path, not clicked.fav))
			)
			self.menu_.addAction(fav)

			go_to_thumb = GoToThumbnail(self.menu_)
			go_to_thumb.triggered.connect(
				lambda: self.go_to_thumbnail.emit(clicked.rel_path)
			)
			self.menu_.addAction(go_to_thumb)

			act = WinInfoAction(self.menu_)
			act.triggered.connect(lambda: self.open_info_win.emit(clicked))
			self.menu_.addAction(act)

		self.menu_.addSeparator()

		act = RevealInFinder(self.menu_, len(abs_paths))
		act.triggered.connect(lambda: self.reveal_in_finder.emit(abs_paths))
		self.menu_.addAction(act)

		update_thumb = UpdateThumbAction(self.menu_, rel_paths)
		update_thumb.triggered.connect(lambda: self.update_thumbs(rel_paths))
		self.menu_.addAction(update_thumb)

		self.menu_.addSeparator()

		act = CopyFiles(self.menu_, abs_paths)
		act.triggered.connect(lambda: self.set_files_to_copy.emit(abs_paths))
		self.menu_.addAction(act)

		act = CopyPath(self.menu_, len(abs_paths))
		act.triggered.connect(lambda: self.copy_path.emit(abs_paths))
		self.menu_.addAction(act)

		self.menu_.addSeparator()

		act = Save(self.menu_, len(abs_paths))
		act.triggered.connect(lambda: self.save_files.emit(abs_paths))
		self.menu_.addAction(act)

		act = RemoveFiles(self.menu_, len(data_items))
		act.triggered.connect(lambda: self.remove_files.emit(abs_paths))
		self.menu_.addAction(act)

		self.menu_.addSeparator()

	def update_thumbs(self, rel_paths: list[str]):
		"""Перегенерация миниатюр выбранных файлов: серый квадрат, затем новые иконки."""
		if not rel_paths:
			return
		self.list_widget.mark_updating(rel_paths)
		task = ProcessWorker(target=UpdateThumb.start, args=(Mf.current_mf, rel_paths))
		self._update_tasks.add(task)
		task.start()
		QTimer.singleShot(300, lambda: self._poll_update(task))

	def _poll_update(self, task):
		alive = task.is_alive()
		queue = task.process_queue
		while not queue.empty():
			rel_img_path, array = queue.get()
			self.list_widget.apply_thumb_array(rel_img_path, array)
		if alive:
			QTimer.singleShot(700, lambda: self._poll_update(task))
		else:
			task.terminate_join()
			self._update_tasks.discard(task)

	def set_image_apps(self, apps: dict[str, str]):
		self._image_apps = apps

	# ---------- контракт ----------

	def all_data_items(self):
		return self.list_widget.all_data_items()

	def selected_data_items(self):
		return self.list_widget.selected_data_items()

	def has_item(self, rel_path):
		return self.list_widget.has_item(rel_path)

	def scroll_value(self):
		return self.list_widget.scroll_value()

	def select_by_url(self, rel_path):
		self.list_widget.select_by_url(rel_path)

	def select_by_urls(self, rel_paths):
		self.list_widget.select_by_urls(rel_paths)

	def reveal_url(self, rel_path):
		self.list_widget.reveal_url(rel_path)

	def restore_view(self, urls, scroll):
		self.list_widget.restore_view(urls, scroll)

	def add_thumbs(self, items, immediate=False):
		# список не вставляет строки на месте: просим WinMain пересоздать вид
		self.reload_requested.emit()

	def remove_thumbs(self, rel_paths):
		self.reload_requested.emit()

	def apply_thumb_array(self, rel_path, array):
		self.list_widget.apply_thumb_array(rel_path, array)

	def mark_updating(self, rel_paths):
		self.list_widget.mark_updating(rel_paths)

	def apply_fav(self, rel_path, value):
		self.list_widget.apply_fav(rel_path, value)

	def resize_thumbnails(self):
		self.list_widget.resize_thumbnails()

	def _on_paste_requested(self):
		# как в WinMain: вставка только при наличии буфера
		if self.files_to_copy:
			self.paste_files.emit()

	def eventFilter(self, obj, event):
		# левый клик по пустому месту тулбара снимает выделение, как клик по пустой области списка
		if (obj is self.grid_toolbar
				and event.type() == QEvent.Type.MouseButtonPress
				and event.button() == Qt.MouseButton.LeftButton):
			self.list_widget.clear_all_selection()
		return super().eventFilter(obj, event)