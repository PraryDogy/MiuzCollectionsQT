import os
from functools import partial

from PyQt6.QtCore import (QEvent, QItemSelectionModel, QRectF, QSize, Qt,
                          QTimer, pyqtSignal)
from PyQt6.QtGui import (QAction, QColor, QIcon, QImage, QPainter,
                         QPainterPath, QPixmap)
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (QAbstractItemView, QHeaderView, QTableWidgetItem,
                             QVBoxLayout)

from cfg import Dynamic, Static
from system.icon_cache import gray
from system.items import DataItem, Mf
from system.lang import Lng
from system.multiprocess import ProcessWorker, UpdateThumb
from system.qrunnable import (BlurImgBgTask, CancelToken, HddListLoader,
                              ThumbnailsLoader, ThumbStyle, UThreadPool)
from system.utils import Utils

from ._base_widgets import (TransparentLabel, TransparentWidget, UListWidget,
                            UListWidgetItem, UMenu, UTableWidget)
from ._grid_controls import GridToolBar, NewBanner, UpBtn
from ._view_base import ViewContract, bind_toolbar
from .actions import (CopyFiles, CopyPath, GoToThumbnail, OpenInView,
                      PasteFiles, RemoveFiles, RevealInFinder, Save, SetFav,
                      UpdateThumbAction, WinInfoAction)

STAR = "\u2605"


class ListViewParent(UTableWidget):
	open_img_view = pyqtSignal()
	page_loaded = pyqtSignal()
	context_requested = pyqtSignal(object, object)   # (QContextMenuEvent, DataItem | None)
	copy_requested = pyqtSignal(list)                # список abs_path для Ctrl+C
	paste_requested = pyqtSignal()                   # Ctrl+V, решение принимает ListWidget
	path_bar_update = pyqtSignal(str)
	empty_changed = pyqtSignal(bool, bool)           # (пусто ли, папка в стоп-листе)
	open_info_win = pyqtSignal(DataItem)
	remove_requested = pyqtSignal(list)   # abs_path выделенных, Ctrl+Backspace

	PREFETCH_PAGES = 1.0
	ITEM_PADDING = 10
	PLACEHOLDER_GRAY = QColor(128, 128, 128)
	PLACEHOLDER_SRC_SIZE = 256
	COL_NAME, COL_DATE, COL_SIZE, COL_TYPE = 0, 1, 2, 3
	COL_WIDTHS = {COL_DATE: 150, COL_SIZE: 90, COL_TYPE: 70}
	COL_ALIGN = {
		COL_NAME: Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
		COL_DATE: Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter,
		COL_SIZE: Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter,
		COL_TYPE: Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter,
	}

	_src_placeholder: QImage | None = None

	def __init__(self, *args):
		super().__init__()
		self.thumb_style = ThumbStyle.COVER

		self._generation = 0     # сброс списка из БД
		self._icon_gen = 0       # сброс иконок: смена каталога, вставка, размер, стиль
		self._loading = False
		self._exhausted = False

		self._data_items: list[DataItem] = []   # порядок = порядок строк
		self._rows: dict[str, int] = {}         # rel_path -> строка
		self._sources: dict[int, QImage] = {}   # готовая иконка строки (уже со скруглением)

		self._icon_pending: set[int] = set()              # строки, которым ещё нужна иконка
		self._icon_cancel: CancelToken | None = None      # токен текущей задачи иконок

		self._pending_new: dict[str, DataItem] = {}       # новые файлы, ждут баннера

		self._placeholder_icons: dict[int, QIcon] = {}
		self._placeholder_pending: set[int] = set()

		# --- таблица ---
		self.setColumnCount(4)
		self.setHorizontalHeaderLabels([
			Lng.file_name,   # COL_NAME = 0
			Lng.changed,     # COL_DATE = 1
			Lng.file_size,   # COL_SIZE = 2
			Lng.type_,       # COL_TYPE = 3
		])
		for col, align in self.COL_ALIGN.items():
			self.horizontalHeaderItem(col).setTextAlignment(align)
		self.horizontalHeaderItem(0).setTextAlignment(Qt.AlignmentFlag.AlignCenter)

		self.verticalHeader().setVisible(False)
		self.setShowGrid(False)
		self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
		self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
		self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
		self.setAlternatingRowColors(True)
		self.setWordWrap(False)
		self.verticalScrollBar().setSingleStep(14)

		header = self.horizontalHeader()
		header.setStretchLastSection(False)
		header.setSectionResizeMode(self.COL_NAME, QHeaderView.ResizeMode.Stretch)
		# фиксированная ширина: ResizeToContents по всем строкам тормозит на больших каталогах
		for col, width in self.COL_WIDTHS.items():
			header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
			self.setColumnWidth(col, width)

		self.itemSelectionChanged.connect(self.on_selection_changed)
		self.apply_icon_size()
		self._ensure_placeholder()

		# кнопка на самом виджете, а не на viewport: viewport сдвигает дочерние виджеты при прокрутке
		self.up_btn = UpBtn(self)
		self.up_btn.scroll_to_top.connect(self.show_pending)
		self.up_btn.hide()

		# баннер плавает поверх строк, ниже шапки (позиция считается от viewport)
		self.new_banner = NewBanner()
		self.new_banner.setParent(self)
		self.new_banner.clicked.connect(self.show_pending)
		self.new_banner.hide()

		self.verticalScrollBar().valueChanged.connect(self.checkScrollValue)
		self.load_db_items()

	# ---------- иконки: одна задача на все строки ----------

	def _cancel_icons(self):
		if self._icon_cancel is not None:
			self._icon_cancel.cancel()
			self._icon_cancel = None

	def _reset_icons(self):
		"""Отменяет задачу и забывает очередь: смена каталога, вставка, размер, стиль."""
		self._cancel_icons()
		self._icon_pending.clear()
		self._icon_gen += 1

	def _request_icons(self, rows):
		"""Ставит строки в очередь. Задача одна: новые строки перезапускают её с общим списком."""
		count = self.rowCount()
		self._icon_pending.update(r for r in rows if 0 <= r < count and r not in self._sources)
		self._kick_icons()

	def _kick_icons(self):
		self._cancel_icons()

		rows = sorted(r for r in self._icon_pending
					  if r not in self._sources and r < len(self._data_items))
		self._icon_pending = set(rows)
		if not rows:
			return

		cancel = CancelToken()
		self._icon_cancel = cancel
		task = HddListLoader(
			self._icon_gen,
			[(r, self._data_items[r]) for r in rows],
			self.thumb_style,
			cancel,
		)
		task.sigs.chunk.connect(self._on_icons_chunk)
		UThreadPool.start(task)

	def _on_icons_chunk(self, generation: int, icons: list):
		if generation != self._icon_gen:
			return
		for row, qimg in icons:
			if row >= self.rowCount():
				continue
			self._sources[row] = qimg
			self._icon_pending.discard(row)
			self._name_item(row).setIcon(self._to_icon(qimg))

	@staticmethod
	def _to_icon(qimg: QImage) -> QIcon:
		"""Скругление уже сделано в HddListLoader, здесь только упаковка в QIcon."""
		return QIcon(QPixmap.fromImage(qimg))

	def set_thumb_style(self, style: str):
		"""Переключает режим миниатюр: обычные или блюр-квадрат. Иконки грузятся заново."""
		if style == self.thumb_style:
			return
		self.thumb_style = style
		self._reset_icons()
		self._sources.clear()
		self._apply_placeholders()
		self._request_icons(range(self.rowCount()))

	# ---------- строки и ячейки ----------

	def _name_item(self, row: int) -> QTableWidgetItem:
		return self.item(row, self.COL_NAME)

	def _data_at(self, row: int) -> DataItem | None:
		return self._data_items[row] if 0 <= row < len(self._data_items) else None

	def _row_at(self, pos) -> int:
		idx = self.indexAt(pos)
		return idx.row() if idx.isValid() else -1

	def _selected_rows(self) -> list[int]:
		return sorted({i.row() for i in self.selectedIndexes()})

	def _fill_row(self, row: int, data_item: DataItem):
		tooltip = self.get_tooltip_text(data_item)

		texts = {
			self.COL_NAME: data_item.filename,
			self.COL_DATE: data_item.day_month_year,
			self.COL_SIZE: data_item.f_size,
			self.COL_TYPE: data_item.ext,
		}
		for col, text in texts.items():
			cell = QTableWidgetItem(text)
			cell.setTextAlignment(self.COL_ALIGN[col])
			cell.setToolTip(tooltip)
			if col == self.COL_NAME:
				cell.setIcon(self._placeholder_icon())
			self.setItem(row, col, cell)

		self.setRowHeight(row, self.item_height())
		self._rows[data_item.rel_path] = row

	def get_tooltip_text(self, data_item: DataItem):
		ext = f"{Lng.type_}: {data_item.ext}"
		filename = f"{Lng.file_name}: {data_item.filename}"
		location = f"{Lng.location}: {data_item.abs_path}"
		modified = f"{Lng.changed}: {data_item.day_month_year} {data_item.hour_min_sec}"
		return "\n".join([ext, filename, location, modified])

	def _select_rows(self, rows: list[int], current: int | None = None):
		"""Выделяет строки целиком. Сигналы глушит вызывающий код."""
		sm = self.selectionModel()
		sm.clearSelection()
		if not rows:
			sm.clearCurrentIndex()
			return
		model = self.model()
		flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
		for r in rows:
			sm.select(model.index(r, 0), flags)
		cur = rows[0] if current is None else current
		sm.setCurrentIndex(model.index(cur, 0), QItemSelectionModel.SelectionFlag.NoUpdate)

	# ---------- путь и выделение ----------

	def _dir_path(self) -> str:
		return Mf.current_mf.create_abs_path(Dynamic.current_dir)

	def on_selection_changed(self, *args):
		# клавиатура и программные изменения выделения
		data = self._data_at(self.currentRow())
		self.path_bar_update.emit(data.abs_path if data else self._dir_path())

	def clear_all_selection(self):
		"""Снимает выделение и текущую строку, путь текущей папки испускается один раз."""
		self.blockSignals(True)
		try:
			self._select_rows([])
		finally:
			self.blockSignals(False)
		self.path_bar_update.emit(self._dir_path())

	def mousePressEvent(self, e):
		row = self._row_at(e.pos())

		# базовая обработка меняет выделение; сигналы глушим, чтобы не было лишних путей
		self.blockSignals(True)
		try:
			super().mousePressEvent(e)
			if row < 0:
				self.selectionModel().clearCurrentIndex()
		finally:
			self.blockSignals(False)

		if e.button() != Qt.MouseButton.LeftButton:
			return

		data = self._data_at(row)
		self.path_bar_update.emit(data.abs_path if data else self._dir_path())

	# ---------- кнопка «наверх», баннер и новые файлы ----------

	def _update_up_btn(self, value: int | None = None):
		if value is None:
			value = self.verticalScrollBar().value()
		at_top = value == 0

		# баннер показывается всегда, когда есть очередь;
		# кнопка «наверх» нужна только когда список прокручен вниз
		pending = len(self._pending_new)
		self.new_banner.set_count(pending)
		self._place_banner()
		self.up_btn.set_pending(pending)
		self.up_btn.setVisible(not at_top)

	def _place_banner(self):
		# viewport лежит под шапкой, поэтому баннер не закрывает заголовки колонок
		self.new_banner.place_over(self.viewport().geometry())

	def _position_up_btn(self):
		vp = self.viewport().geometry()
		self.up_btn.move(
			vp.right() - self.up_btn.width() - 10,
			vp.bottom() - self.up_btn.height() - 20,
		)
		self.up_btn.raise_()
		self.new_banner.raise_()

	def resizeEvent(self, e):
		super().resizeEvent(e)
		QTimer.singleShot(0, self._position_up_btn)
		QTimer.singleShot(0, self._place_banner)

	def add_thumbs(self, items: list[DataItem], immediate: bool = False):
		if not items:
			return
		# пустой список и загрузка файлов вставляют сразу, остальное ждёт баннера
		if immediate or not self._data_items:
			self.insert_items_top(items)
			return
		for item in items:
			self._pending_new[item.rel_path] = item
		self._update_up_btn()

	def show_pending(self):
		items = list(self._pending_new.values())
		self._pending_new.clear()
		self.verticalScrollBar().setValue(0)
		self._update_up_btn(0)
		if items:
			self.insert_items_top(items)

	def insert_items_top(self, items: list[DataItem]):
		"""Вставка в начало с сохранением выделения и уже загруженных иконок."""
		self.empty_changed.emit(False, False)

		selected = [d.rel_path for d in self.selected_data_items()]
		new_paths = {i.rel_path for i in items}
		cached = {
			self._data_items[row].rel_path: self._sources[row]
			for row in self._sources if row < len(self._data_items)
		}
		rest = [d for d in self._data_items if d.rel_path not in new_paths]

		self._data_items = list(items) + rest
		self._reset_icons()            # старые задачи и очередь больше не действуют
		self._sources.clear()
		self._rows.clear()

		self.blockSignals(True)
		try:
			self.setRowCount(0)
			self.setRowCount(len(self._data_items))
			for row, data_item in enumerate(self._data_items):
				self._fill_row(row, data_item)
				src = cached.get(data_item.rel_path)
				if src is not None:
					self._sources[row] = src
					self._name_item(row).setIcon(self._to_icon(src))
			if selected:
				self.select_by_urls(selected)
		finally:
			self.blockSignals(False)

		self._request_icons(r for r in range(self.rowCount()) if r not in self._sources)

	def checkScrollValue(self, value: int):
		self._update_up_btn(value)
		self._maybe_load_more()

	# ---------- заглушка пустого списка ----------

	def _update_empty_state(self):
		# вызывается только после ответа из БД: до него пустой список ещё не значит «нет фото»
		self.empty_changed.emit(not self._data_items, False)

	# ---------- размер ----------

	def thumb_size(self) -> int:
		return Static.THUMB_WIDTHS[Dynamic.current_pixmap_size_index] // 2

	def item_height(self) -> int:
		return self.thumb_size() + self.ITEM_PADDING * 2

	def apply_icon_size(self):
		size = self.thumb_size()
		self.setIconSize(QSize(size, size))

	def resize_thumbnails(self):
		"""Новый размер: иконки заменяются заглушкой и грузятся заново одной задачей."""
		self.apply_icon_size()
		self._ensure_placeholder()
		self._reset_icons()
		self._sources.clear()
		self._apply_row_heights()
		self._apply_placeholders()
		self._request_icons(range(self.rowCount()))

	def _apply_row_heights(self):
		height = self.item_height()
		for row in range(self.rowCount()):
			self.setRowHeight(row, height)

	# ---------- заглушка миниатюр ----------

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
		for row in range(self.rowCount()):
			if row not in self._sources:
				self._name_item(row).setIcon(icon)

	# ---------- скролл и подгрузка ----------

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
		self._reset_icons()
		self._loading = False
		self._exhausted = False
		self.setRowCount(0)
		self._data_items.clear()
		self._rows.clear()
		self._sources.clear()
		self._pending_new.clear()
		self._update_up_btn(0)

		# папка в списке игнорирования: грузить нечего, сразу сообщаем об этом
		if ThumbnailsLoader.is_stopped_path(Dynamic.current_dir):
			self._exhausted = True
			self.empty_changed.emit(True, True)
			return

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
			self._update_empty_state()
			return

		start_row = self.rowCount()
		self.setRowCount(start_row + len(data_items))
		for i, data_item in enumerate(data_items):
			self._fill_row(start_row + i, data_item)
		self._data_items.extend(data_items)

		self._request_icons(range(start_row, self.rowCount()))
		self._update_empty_state()
		self.page_loaded.emit()
		QTimer.singleShot(0, self._maybe_load_more)

	# ---------- меню ----------

	def contextMenuEvent(self, e):
		"""Выделение как у миниатюр: правый клик по невыделенному заменяет выделение."""
		row = self._row_at(e.pos())
		data = self._data_at(row)

		if data is not None:
			if row not in self._selected_rows():
				self._select_rows([row])
		else:
			self.clear_all_selection()

		self.context_requested.emit(e, data)

	# ---------- контракт ----------

	def all_data_items(self) -> list[DataItem]:
		return list(self._data_items)

	def selected_data_items(self) -> list[DataItem]:
		return [self._data_items[r] for r in self._selected_rows()
				if r < len(self._data_items)]

	def has_item(self, rel_path: str) -> bool:
		return rel_path in self._rows

	def scroll_value(self) -> int:
		return self.verticalScrollBar().value()

	def select_by_url(self, rel_path: str):
		self.select_by_urls([rel_path])

	def select_by_urls(self, rel_paths: list[str]):
		rows = [self._rows[r] for r in rel_paths if r in self._rows]
		if not rows:
			self._select_rows([])
			return
		self._select_rows(rows, current=rows[0])

	def reveal_url(self, rel_path: str):
		row = self._rows.get(rel_path)
		if row is not None:
			self.scrollToItem(self._name_item(row))

	def restore_view(self, urls: list[str], scroll: int):
		present = [u for u in urls if u in self._rows]
		if not present:
			self.verticalScrollBar().setValue(scroll)
			return
		self.select_by_urls(present)
		QTimer.singleShot(0, lambda: self.reveal_url(present[0]))

	def apply_fav(self, rel_path: str, value: int):
		row = self._rows.get(rel_path)
		if row is None:
			return
		data = self._data_items[row]
		data.fav = 1 if value else 0
		base = os.path.basename(rel_path)
		name = self._name_item(row)
		name.setText(f"{STAR} {base}" if value else base)
		name.setToolTip(self.get_tooltip_text(data))

	def mark_updating(self, rel_paths: list[str]):
		"""Выбранные строки становятся серыми, пока не придёт новая миниатюра."""
		icon = self._placeholder_icon()
		for rel in rel_paths:
			row = self._rows.get(rel)
			if row is None:
				continue
			self._sources.pop(row, None)   # старая иконка больше не нужна
			self._name_item(row).setIcon(icon)

	def apply_thumb_array(self, rel_path: str, array):
		row = self._rows.get(rel_path)
		if row is None:
			return
		if array is None:
			# обновление не удалось: вернуть иконку из файла
			self._sources.pop(row, None)
			self._request_icons([row])
			return
		size = self.thumb_size()
		base = Utils.display_qimage(array)
		# радиус по умолчанию: обновлённая миниатюра должна выглядеть как остальные
		src = HddListLoader.make_thumb_qimage(base, size, self.thumb_style)
		self._sources[row] = src
		self._icon_pending.discard(row)
		self._name_item(row).setIcon(self._to_icon(src))

	# ---------- клавиатура и мышь ----------

	def keyPressEvent(self, e):
		ctrl = e.modifiers() == Qt.KeyboardModifier.ControlModifier
		key = e.key()

		if ctrl and key == Qt.Key.Key_C:
			paths = [d.abs_path for d in self.selected_data_items()]
			if paths:
				self.copy_requested.emit(paths)
			return

		if ctrl and key == Qt.Key.Key_V:
			self.paste_requested.emit()
			return

		if ctrl and key == Qt.Key.Key_I:
			data = self._data_at(self.currentRow())
			if data is not None:
				self.open_info_win.emit(data)
			return

		if ctrl and key == Qt.Key.Key_Backspace:
			paths = [d.abs_path for d in self.selected_data_items()]
			if paths:
				self.remove_requested.emit(paths)
			return

		if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
			if not e.isAutoRepeat() and self.currentRow() >= 0:
				self.open_img_view.emit()
				return

		super().keyPressEvent(e)

	def mouseDoubleClickEvent(self, e):
		# открываем только если двойной клик пришёлся на строку, а не на пустое место
		if self._row_at(e.pos()) >= 0:
			self.open_img_view.emit()
		return super().mouseDoubleClickEvent(e)


class ListViewWidget(ViewContract, TransparentWidget):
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

		self.list_widget = ListViewParent()
		self.list_widget.path_bar_update.connect(self.on_path_bar_update)
		self.list_widget.copy_requested.connect(self.set_files_to_copy.emit)
		self.list_widget.paste_requested.connect(self._on_paste_requested)
		self.list_widget.empty_changed.connect(self._on_empty_changed)
		self.list_widget.remove_requested.connect(self.remove_files.emit)
		self.list_widget.open_info_win.connect(self.open_info_win.emit)
		self.grid_toolbar.empty_clicked.connect(self.list_widget.clear_all_selection)
		self.list_widget.page_loaded.connect(self.finished_.emit)
		self.list_widget.open_img_view.connect(self.open_img_view.emit)
		self.list_widget.context_requested.connect(self._on_context_requested)
		self.grid_toolbar.context_requested.connect(self._on_toolbar_context)
		self.content_layout.addWidget(self.list_widget, stretch=1)

		# заглушка занимает место списка и центрируется layout'ом
		self.empty_state = TransparentWidget()
		empty_layout = QVBoxLayout(self.empty_state)
		empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
		empty_layout.setSpacing(10)

		self.empty_icon = QSvgWidget()
		self.empty_icon.setFixedSize(25, 25)
		self.empty_icon.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
		self.empty_label = TransparentLabel("")
		self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

		empty_layout.addWidget(self.empty_icon, alignment=Qt.AlignmentFlag.AlignCenter)
		empty_layout.addWidget(self.empty_label, alignment=Qt.AlignmentFlag.AlignCenter)

		self.empty_state.hide()
		self.content_layout.addWidget(self.empty_state, stretch=1)

		self.setFocusProxy(self.list_widget)

	# ---------- заглушка пустого списка ----------

	def _on_empty_changed(self, empty: bool, stopped: bool):
		if not empty:
			self._set_empty(False)
			return
		if stopped:
			self.empty_icon.load(str(Static.COLOR_ICONS / "stop 2.svg"))
			self.empty_label.setText(Lng.folder_in_ignore_list)
		else:
			self.empty_icon.load(str(gray("image_icon.svg")))
			self.empty_label.setText(Lng.no_photo)
		self._set_empty(True)

	def _set_empty(self, empty: bool):
		"""Показывает заглушку вместо списка или возвращает список."""
		self.list_widget.setVisible(not empty)
		self.empty_state.setVisible(empty)

	# ---------- путь и контекстное меню ----------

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
		rel_path = clicked.rel_path
		abs_path = clicked.abs_path

		act = OpenInView(self.menu_)
		act.triggered.connect(lambda: self.open_img_view.emit())
		self.menu_.addAction(act)

		open_menu = UMenu(title=f"{Lng.open_in_app}", parent=self.menu_)
		act = QAction(Lng.open_default, open_menu)
		act.triggered.connect(lambda: self.open_in_app.emit(([abs_path], None)))
		open_menu.addAction(act)
		open_menu.addSeparator()

		for app_path, basename in self._image_apps.items():
			act = QAction(basename, open_menu)
			act.triggered.connect(
				lambda _, x=app_path: self.open_in_app.emit(([abs_path], x))
			)
			open_menu.addAction(act)

		self.menu_.addMenu(open_menu)
		self.menu_.addSeparator()

		fav = SetFav(self.menu_, clicked.fav)
		fav.triggered.connect(
			lambda: self.set_fav.emit((rel_path, not clicked.fav))
		)
		self.menu_.addAction(fav)

		go_to_thumb = GoToThumbnail(self.menu_)
		go_to_thumb.triggered.connect(lambda: self.go_to_thumbnail.emit(rel_path))
		self.menu_.addAction(go_to_thumb)

		act = WinInfoAction(self.menu_)
		act.triggered.connect(lambda: self.open_info_win.emit(clicked))
		self.menu_.addAction(act)

		self.menu_.addSeparator()

		act = RevealInFinder(self.menu_, 1)
		act.triggered.connect(lambda: self.reveal_in_finder.emit([abs_path]))
		self.menu_.addAction(act)

		update_thumb = UpdateThumbAction(self.menu_, [rel_path])
		update_thumb.triggered.connect(lambda: self.update_thumbs([rel_path]))
		self.menu_.addAction(update_thumb)

		self.menu_.addSeparator()

		act = CopyFiles(self.menu_, [abs_path])
		act.triggered.connect(lambda: self.set_files_to_copy.emit([abs_path]))
		self.menu_.addAction(act)

		act = CopyPath(self.menu_, 1)
		act.triggered.connect(lambda: self.copy_path.emit([abs_path]))
		self.menu_.addAction(act)

		self.menu_.addSeparator()

		act = Save(self.menu_, 1)
		act.triggered.connect(lambda: self.save_files.emit([abs_path]))
		self.menu_.addAction(act)

		act = RemoveFiles(self.menu_, 1)
		act.triggered.connect(lambda: self.remove_files.emit([abs_path]))
		self.menu_.addAction(act)

		self.menu_.addSeparator()

	def update_thumbs(self, rel_paths: list[str]):
		"""Перегенерация миниатюры выбранного файла: серый квадрат, затем новая иконка."""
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
		self.list_widget.add_thumbs(items, immediate)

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
