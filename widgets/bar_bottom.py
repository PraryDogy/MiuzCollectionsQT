import os

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QSizePolicy

from cfg import Dynamic, JsonData, Static
from system.icon_cache import gray, register, unregister
from system.image_reader import ImageReader
from system.lang import Lng
from system.scaner import ScanProgress

from ._base_widgets import (TransparentLabel, TransparentWidget,
							USep, USlider)

# =============================================================================
# ПУТЬ (бывший bar_path.py)
# =============================================================================

class PathItem(TransparentWidget):
	new_history_item = pyqtSignal(str)
	load_st_grid = pyqtSignal()
	arrow_right = " \U0000203A"  # ›
	info_win = pyqtSignal(list)
	add_fav = pyqtSignal(str)
	del_fav = pyqtSignal(str)
	type_to_pixmap: dict = {}

	def __init__(self, dir: str, name: str):
		super().__init__()
		self.item_dir = dir

		item_layout = QHBoxLayout(self)
		item_layout.setContentsMargins(0, 0, 0, 0)
		item_layout.setSpacing(5)

		self.img_wid = QSvgWidget(gray("folder.svg"))
		self.img_wid.setFixedSize(12, 12)
		item_layout.addWidget(self.img_wid)

		register(self.img_wid, "folder.svg")

		self.text_wid = TransparentLabel(text=name)
		self.text_wid.set_style("gray", "small", "regular")
		self.collapse()
		item_layout.addWidget(self.text_wid)

	def add_arrow(self):
		t = self.text_wid.text() + " " + PathItem.arrow_right
		self.text_wid.setText(t)

	def del_arrow(self):
		t = self.text_wid.text().replace(PathItem.arrow_right, "")
		self.text_wid.setText(t)

	def expand(self):
		self.text_wid.setFixedWidth(self.text_wid.sizeHint().width())

	def collapse(self, min_w=5):
		if not self.text_wid.underMouse():
			self.text_wid.setMinimumWidth(min_w)


class PathBar(TransparentWidget):
	new_history_item = pyqtSignal(str)
	load_st_grid = pyqtSignal()
	info_win = pyqtSignal(list)
	add_fav = pyqtSignal(str)
	del_fav = pyqtSignal(str)

	def __init__(self):
		super().__init__()
		self.current_path: str = None

		self.h_layout = QHBoxLayout(self)
		self.h_layout.setSpacing(5)
		self.h_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)

	def _clear_items(self):
		"""Синхронно убирает элементы из layout: иначе старые и новые будут видны вместе."""
		while self.h_layout.count():
			layout_item = self.h_layout.takeAt(0)
			widget = layout_item.widget()
			if widget is None:
				continue
			if isinstance(widget, PathItem):
				unregister(widget.img_wid)
			widget.hide()
			widget.setParent(None)
			widget.deleteLater()

	def update_path(self, dir: str, last_item_limit=40):
		"""Отобразить новый путь сетки / папки / файла."""
		if dir == self.current_path:
			return
		self._clear_items()
		self.current_path = dir
		root = dir.strip(os.sep).split(os.sep)
		path_items: dict[int, PathItem] = {}

		for x, name in enumerate(root, start=1):
			item_dir = os.path.join(os.sep, *root[:x])
			path_item = PathItem(item_dir, name)
			path_item.new_history_item.connect(self.new_history_item.emit)
			path_item.load_st_grid.connect(self.load_st_grid.emit)
			path_item.info_win.connect(lambda lst: self.info_win.emit(lst))
			path_item.add_fav.connect(self.add_fav.emit)
			path_item.del_fav.connect(self.del_fav.emit)
			path_item.add_arrow()
			path_items[x] = path_item
			self.h_layout.addWidget(path_item)

		path_items[1].img_wid.load(gray("home.svg"))
		register(path_items[1].img_wid, "home.svg")

		last_item = path_items.get(len(root))
		if dir.endswith(ImageReader.ext_all):
			last_item.img_wid.load(gray("image.svg"))
			register(last_item.img_wid, "image.svg")

		text_ = last_item.text_wid.text()
		if len(text_) > last_item_limit:
			last_item.setFixedWidth(400)
			last_item.text_wid.set_elide(True)

		if len(root) != 1:
			last_item.del_arrow()

# =============================================================================
# ПРОГРЕСС (ProgressWidget)
# =============================================================================

class ProgressWidget(TransparentLabel):
	set_warning = pyqtSignal()
	set_green_checkmark = pyqtSignal()
	set_arrow_terminal = pyqtSignal()
	set_info = pyqtSignal()
	path_visible_changed = pyqtSignal(bool)

	def __init__(self):
		super().__init__("")

		self.set_elide(True)

		self._last_text: str | None = None
		self._last_progress: ScanProgress | None = None
		self._active = False
		self._path_visible = False
		self._status = ""

		self.total_seconds = JsonData.scaner_minutes * 60

		self.timer = QTimer(self)
		self.timer.timeout.connect(self._on_tick)

		self.reset()

		Lng._register_callback(self.update_langs)

	# --- Публичный интерфейс для WinMain ---

	def show_status(self, progress: ScanProgress):
		"""Прогресс сканера. Таймер останавливается, чтобы не перебивать текст."""
		self.timer.stop()
		self._last_progress = progress

		alias, text = self.scan_progress_parts(progress)
		if progress.kind == "indexing":
			self._show(alias, text, active=True, status="ok")
			self.set_green_checkmark.emit()
		else:
			self._show(alias, text, active=True, status="")
			self.set_arrow_terminal.emit()

	def show_loading(self):
		"""Запуск сканера до первого прогресса."""
		self.timer.stop()
		self._last_progress = None

		self._show("", Lng.loading, active=False, status="loading")
		self.set_info.emit()

	def show_timer(self):
		"""Обратный отсчёт до следующего сканирования."""
		self._last_progress = None
		self.total_seconds = JsonData.scaner_minutes * 60

		self._show("", self._timer_text(), active=False, status="")
		self.set_arrow_terminal.emit()
		self.timer.start(1000)

	def reset(self):
		"""Пустое состояние без таймера."""
		self.timer.stop()
		self._last_progress = None

		self._show("", "", active=False, status="")
		self.set_arrow_terminal.emit()

	# --- Локализация ---

	def update_langs(self):
		if self._last_progress is not None:
			alias, text = self.scan_progress_parts(self._last_progress)
			status = "ok" if self._last_progress.kind == "indexing" else ""
			self._show(alias, text, active=True, status=status)

		elif self.timer.isActive():
			self._show("", self._timer_text(), active=False, status="")

		elif self._last_text == Lng.loading:
			self._show("", Lng.loading, active=False, status="loading")

	# --- Внутреннее ---

	def _show(self, alias: str, text: str, active: bool, status: str = ""):
		full = f"{alias}{text}"

		if full == self._last_text and active == self._active and status == self._status:
			return

		self._last_text = full
		self._active = active
		self._status = status

		self.setProperty("status", status)
		self.set_style(
			"regular" if active else "gray",
			"small",
			"regular"
		)
		self.setText(full)

		path_visible = bool(alias)
		if path_visible != self._path_visible:
			self._path_visible = path_visible
			self.path_visible_changed.emit(path_visible)

	def _on_tick(self):
		self.total_seconds -= 1

		if self.total_seconds <= 0:
			self.timer.stop()
			return

		self._show("", self._timer_text(), active=False, status="")

	def _timer_text(self) -> str:
		minutes = self.total_seconds // 60
		seconds = self.total_seconds % 60
		return f"{Lng.next_search} {minutes:02d}:{seconds:02d}"

	def scan_progress_parts(self, progress: ScanProgress) -> tuple[str, str]:
		"""Подпись слева и текст статуса отдельно."""
		if progress.kind == "search_dirs":
			return (
				f"{progress.mf_alias}: ",
				Lng.search_in_catalog.lower()
			)

		return (
			f"{self._short_dir(progress.dir_path)}: ",
			f"{Lng.indexing_files.lower().format(current=progress.current, total=progress.total)} "
		)

	# --- Отладка ---

	def run_demo(self, step_ms: int = 3000):
		"""Отладка: короткий, средний и длинный текст по кругу."""
		texts = [
			"ок",
			"индексация файлов 12 из 340",
			"/Users/evlosh/Library/Application Support/AddressBook/Sources/78F2B3EB-422E-4261-A7D8-75B254689072: индексация 9 из 10000",
		]

		self._demo_index = 0
		self._demo_texts = texts

		if not hasattr(self, "_demo_timer"):
			self._demo_timer = QTimer(self)
			self._demo_timer.timeout.connect(self._demo_step)

		self._demo_timer.start(step_ms)
		self._demo_step()

	def _demo_step(self):
		text = self._demo_texts[self._demo_index]
		self.setText(text)
		self._demo_index = (self._demo_index + 1) % len(self._demo_texts)

	@staticmethod
	def _short_dir(path: str, max_parts: int = 15) -> str:
		"""/Users/me/Downloads/Folder 1/images folder -> /…/Folder 1/images folder"""
		parts = [p for p in path.split(os.sep) if p]

		if len(parts) <= max_parts:
			return os.sep + os.sep.join(parts)

		return os.sep + "…" + os.sep + os.sep.join(parts[-max_parts:])


# =============================================================================
# СЛАЙДЕР
# =============================================================================

class BarBottomSlider(USlider):
	def __init__(self):
		super().__init__()

	def _on_value_changed(self, value):
		Dynamic.current_pixmap_size_index = value
		super()._on_value_changed(value)


# =============================================================================
# ЕДИНЫЙ НИЖНИЙ БЛОК: путь сверху, прогресс и слайдер снизу
# =============================================================================

class BarBottom(TransparentWidget):
	resize_thumbnails = pyqtSignal()

	FOOTER_MARGINS = 5
	GAP = 50

	def __init__(self):
		super().__init__()

		self.v_layout = QVBoxLayout(self)
		self.v_layout.setContentsMargins(self.FOOTER_MARGINS, 0, self.FOOTER_MARGINS, 0)
		self.v_layout.setSpacing(0)

		self.bar_path = PathBar()
		self.bar_path.h_layout.setContentsMargins(0, 0, 0, 0)
		self.v_layout.addWidget(self.bar_path)

		self.v_layout.addSpacing(5)
		self.v_layout.addWidget(USep())

		bottom = TransparentWidget()
		self.h_layout = QHBoxLayout(bottom)
		self.h_layout.setContentsMargins(0, 0, 0, 0)
		self.h_layout.setSpacing(0)
		self.h_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)
		self.v_layout.addWidget(bottom)

		# --- Левая зона: иконка и прогресс ---
		self.progress_block = TransparentWidget()
		progress_layout = QHBoxLayout(self.progress_block)
		progress_layout.setContentsMargins(0, 0, 0, 0)
		progress_layout.setSpacing(0)

		self.progress_svg = QSvgWidget()
		self.progress_svg.setFixedSize(12, 12)
		progress_layout.addWidget(self.progress_svg)
		progress_layout.addSpacing(5)

		self.progress_widget = ProgressWidget()
		self.progress_widget.set_arrow_terminal.connect(self._show_arrow)
		self.progress_widget.set_warning.connect(
			lambda: self._show_color_icon("yellow_warning.svg")
		)
		self.progress_widget.set_green_checkmark.connect(
			lambda: self._show_color_icon("green_checkmark.svg")
		)
		self.progress_widget.set_info.connect(
			lambda: self._show_color_icon("info.svg")
		)
		progress_layout.addWidget(self.progress_widget)

		self.h_layout.addWidget(self.progress_block, stretch=1)

		# --- Отступ слева от подписи (виден только при выделении) ---
		self.left_gap = TransparentWidget()
		self.left_gap.setFixedWidth(self.GAP)
		self.h_layout.addWidget(self.left_gap)

		# --- Подпись выделения по центру ---
		self.chosen_label = TransparentLabel()
		self.chosen_label.set_style("gray", "small", "regular")
		self.chosen_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
		self.h_layout.addWidget(self.chosen_label, stretch=0)

		# --- Отступ справа от подписи (виден только при выделении) ---
		self.right_gap = TransparentWidget()
		self.right_gap.setFixedWidth(self.GAP)
		self.h_layout.addWidget(self.right_gap)

		# --- Симметричная зона справа ---
		self.right_spacer = TransparentWidget()
		self.right_spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
		self.h_layout.addWidget(self.right_spacer, stretch=1)

		# --- Слайдер справа ---
		self.slider = BarBottomSlider()
		self.slider.setOrientation(Qt.Orientation.Horizontal)
		self.slider.setMinimum(0)
		self.slider.setMaximum(len(Static.THUMB_WIDTHS) - 1)
		self.slider.setValue(Dynamic.current_pixmap_size_index)
		self.slider.setFixedWidth(80)
		self.slider.clicked.connect(self.resize_thumbnails)
		self.h_layout.addWidget(self.slider)

		self._show_arrow()
		self.set_selection_count(0)

	def set_selection_count(self, selected: int, total: int = 0):
		show = selected > 0
		self.chosen_label.setVisible(show)
		self.right_spacer.setVisible(show)
		if show:
			self.chosen_label.setText(f"{Lng.selected}: {selected}")

		# self.progress_widget.run_demo()

	def _show_arrow(self):
		"""Серая стрелка: перекрашивается при смене темы."""
		register(self.progress_svg, "arrow_terminal.svg")
		self.progress_svg.load(gray("arrow_terminal.svg"))

	def _show_color_icon(self, name: str):
		"""Цветная иконка из COLOR_ICONS: тема её не меняет, поэтому снимаем регистрацию."""
		unregister(self.progress_svg)
		self.progress_svg.load(str(Static.COLOR_ICONS / name))