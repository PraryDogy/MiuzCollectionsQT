import os
import shutil
import subprocess
import sys
from functools import partial
from pathlib import Path

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QContextMenuEvent, QIcon, QImage, QPixmap
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (QAbstractItemView, QGridLayout, QHBoxLayout,
                             QLineEdit, QSizePolicy, QSpacerItem, QSplitter,
                             QVBoxLayout)

from cfg import JsonData, Static, Themes
from system.icon_cache import gray, refresh, register
from system.items import Mf
from system.lang import Lng
from system.multiprocess import ProcessWorker
from system.runnable import (CatalogExporter, HashDirSize, HashDirSizeItem,
                             MfCleaner, OrphanCleaner, OrphanThumbsSize,
                             UThreadPool)
from system.themes import ThemeChanger
from system.utils import Utils

from ._base_widgets import (ActiveButton, AllertWin, ArrowActionWidget,
                            ConfirmWin, DarkGroupBox, LightGroupBox,
                            LightHoverGroupBox, MfPathWidget, PleaseWaitWin,
                            TitleWidget, TransparentFrame, TransparentLabel,
                            TransparentWidget, UCheckBox, UListWidget,
                            UListWidgetItem, UMainWindow, UMenu, UPushButton,
                            UScrollVerticalArea, USep, USpinBox)
from .win_mf_edit import EditMfAliasWin, NewMfWin


def restart_app():
	ProcessWorker.stop_all()
	os.execl(sys.executable, sys.executable, *sys.argv)


def show_files_cmd(*args):
	try:
		subprocess.Popen(["open", str(Static.APP_DATA_DIR)])
	except Exception as e:
		print(e)


class DebouncedAction(QObject):
	"""Откладывает вызов: серия быстрых срабатываний превращается в одну запись."""

	def __init__(self, callback, delay_ms: int = 500, parent=None):
		super().__init__(parent)
		self._callback = callback
		self._timer = QTimer(self)
		self._timer.setSingleShot(True)
		self._timer.setInterval(delay_ms)
		self._timer.timeout.connect(self._callback)

	def trigger(self):
		self._timer.start()

	def flush(self):
		"""Выполняет отложенный вызов немедленно, если он ещё не выполнен."""
		if self._timer.isActive():
			self._timer.stop()
			self._callback()


class RowArrowWidget(TransparentFrame):
	clicked = pyqtSignal()

	def __init__(
		self,
		text: str,
		icon: Path | str,
		right_widget: TransparentWidget | None = None,
		arrow: bool = True,
		hoverable: bool = True,
	):
		super().__init__()
		self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
		self.setProperty("hovered", "false")
		self.setFixedHeight(35)
		self._hoverable = hoverable
		self._clickable = arrow or right_widget is None  # строка с правым виджетом не кликабельна

		layout = QHBoxLayout(self)
		layout.setContentsMargins(5, 0, 5, 0)
		layout.setSpacing(10)

		self.left_icon = QSvgWidget(str(icon))
		self.left_icon.setFixedSize(21, 21)
		layout.addWidget(self.left_icon)

		self.text_widget = TransparentLabel(text)
		layout.addWidget(self.text_widget)
		layout.addStretch()

		self.arrow_wid = None
		if right_widget is not None:
			layout.addWidget(right_widget)
		elif arrow:
			self.arrow_wid = QSvgWidget(str(gray("arrow_right.svg")))
			self.arrow_wid.setFixedSize(12, 12)
			layout.addWidget(self.arrow_wid)
			register(self.arrow_wid, "arrow_right.svg")

		if self._clickable and self.arrow_wid is not None:
			self.setCursor(Qt.CursorShape.PointingHandCursor)

		self.adjustSize()

	def _set_hovered(self, value: bool):
		if not self._hoverable:
			return
		new_value = "true" if value else "false"
		if self.property("hovered") == new_value:
			return
		self.setProperty("hovered", new_value)
		self.style().unpolish(self)
		self.style().polish(self)

	def enterEvent(self, event):
		self._set_hovered(True)
		return super().enterEvent(event)

	def leaveEvent(self, event):
		self._set_hovered(False)
		return super().leaveEvent(event)

	def mouseReleaseEvent(self, a0):
		if self._clickable and a0.button() == Qt.MouseButton.LeftButton:
			self.clicked.emit()
		return super().mouseReleaseEvent(a0)


class PageWrapper(DarkGroupBox):

	def __init__(self, title: str):
		super().__init__()

		self.content_layout = QVBoxLayout(self)
		self.content_layout.setSpacing(10)
		self.content_layout.setContentsMargins(10, 10, 10, 10)

		self.title_wrapper = TransparentWidget()
		self.content_layout.addWidget(self.title_wrapper)

		self.title_layout = QHBoxLayout(self.title_wrapper)
		self.title_layout.setContentsMargins(5, 0, 5, 0)
		self.title_layout.setSpacing(10)

		self.title_wid = TransparentLabel(text=title)
		self.title_wid.set_style("regular", "big", "bold")
		self.title_wid.set_elide(True, ignore_width=False)
		self.title_wid.setFixedHeight(30)
		self.title_layout.addWidget(self.title_wid)


class RebootableSettings(LightGroupBox):
	update_root_thumbnails = pyqtSignal(bool)
	scan_interval_changed = pyqtSignal()   # интервал записан, WinMain пересчитает таймер

	SPIN_MAX = 60
	SPIN_MIN = 0
	SAVE_DELAY_MS = 500   # только для интервала сканера

	def __init__(self):
		super().__init__()

		self.rus_flag_icon = QIcon(str(Static.COLOR_ICONS / "rus_flag_offset.svg"))
		self.eng_flag_icon = QIcon(str(Static.COLOR_ICONS / "eng_flag_offset.svg"))

		# интервал сканера пишем с задержкой, корневая папка применяется сразу
		self._scan_saver = DebouncedAction(self._save_scan_time, self.SAVE_DELAY_MS, self)

		main_layout = QVBoxLayout(self)
		main_layout.setContentsMargins(8, 5, 8, 5)
		main_layout.setSpacing(5)

		self._create_language_widget(main_layout)
		main_layout.addWidget(USep())

		self._create_scanner_widget(main_layout)
		main_layout.addWidget(USep())

		self._create_root_folder_widget(main_layout)

		Lng._register_callback(self.update_langs)

	def _create_language_widget(self, layout):
		self.lng_btn = UPushButton("")
		self.lng_btn.setIconSize(QSize(17, 17))
		self.lng_btn.setFixedWidth(50)

		self.lng_row = RowArrowWidget(
			Lng.change_language,
			Static.COLOR_ICONS / "language.svg",
			right_widget=self.lng_btn,
			arrow=False,
			hoverable=False,
		)

		menu = UMenu()
		self.lang_actions = []

		languages = (
			(Lng.lng_menu_rus, self.rus_flag_icon, 0),
			(Lng.lng_menu_eng, self.eng_flag_icon, 1),
		)

		for title, icon, index in languages:
			action = QAction(title, menu)
			action.setIcon(icon)
			action.setIconVisibleInMenu(True)
			action.triggered.connect(
				lambda checked=False, i=index: self.set_language(i)
			)
			menu.addAction(action)
			self.lang_actions.append(action)

		self.lng_btn.setMenu(menu)
		layout.addWidget(self.lng_row)

		self._update_language_icon()

	def _create_scanner_widget(self, layout):
		self.spin = USpinBox(self)
		self.spin.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
		self.spin.setRange(self.SPIN_MIN, self.SPIN_MAX)
		self.spin.findChild(QLineEdit).setTextMargins(3, 0, 3, 0)
		self.spin.setSuffix(f" {Lng.minutes}")
		self.spin.setValue(JsonData.scaner_minutes)
		self.spin.valueChanged.connect(self.change_scan_time)

		self.scanner_row = RowArrowWidget(
			Lng.search_interval,
			Static.COLOR_ICONS / "clock.svg",
			right_widget=self.spin,
			arrow=False,
			hoverable=False,
		)
		layout.addWidget(self.scanner_row)

	def _create_root_folder_widget(self, layout):
		self.root_folder_btn = UPushButton("")
		self.root_folder_btn.setFixedWidth(50)

		menu = UMenu(parent=self)
		self.root_folder_actions = []

		options = (
			(Lng.on, True),
			(Lng.off, False),
		)

		for title, value in options:
			action = QAction(title, menu)
			action.triggered.connect(
				lambda checked=False, v=value: self._on_root_folder_chosen(v)
			)
			menu.addAction(action)
			self.root_folder_actions.append(action)

		self.root_folder_btn.setMenu(menu)

		self.root_folder_row = RowArrowWidget(
			Lng.show_root_name,
			Static.COLOR_ICONS / "info 2.svg",
			right_widget=self.root_folder_btn,
			arrow=False,
			hoverable=False,
		)
		layout.addWidget(self.root_folder_row)
		self.set_root_btn_text()

	def set_root_btn_text(self):
		self.root_folder_btn.setText(Lng.yes if JsonData.root_folder_name else Lng.no)

	def update_langs(self):
		self.lng_row.text_widget.setText(Lng.change_language)
		self.scanner_row.text_widget.setText(Lng.search_interval)
		self.root_folder_row.text_widget.setText(Lng.show_root_name)
		self.set_root_btn_text()

		self.spin.setSuffix(f" {Lng.minutes}")

		for action, text in zip(self.lang_actions, (Lng.lng_menu_rus, Lng.lng_menu_eng)):
			action.setText(text)

		for action, text in zip(self.root_folder_actions, (Lng.yes, Lng.no)):
			action.setText(text)

		self._update_language_icon()

	def set_language(self, index):
		if JsonData.lng_index == index:
			return

		JsonData.lng_index = index
		Lng.init_lang(index)
		JsonData.write_json_data()

	def _update_language_icon(self):
		icon = self.rus_flag_icon if JsonData.lng_index == 0 else self.eng_flag_icon
		self.lng_btn.setIcon(icon)

	# --- корневая папка: применяется сразу ---------------------------------

	def _on_root_folder_chosen(self, value: bool):
		if value == bool(JsonData.root_folder_name):
			return

		JsonData.root_folder_name = value
		JsonData.write_json_data()
		self.set_root_btn_text()
		self.update_root_thumbnails.emit(value)

	# --- интервал сканера: с задержкой -------------------------------------

	def change_scan_time(self, value: int):
		# при переходе через границу спин «заворачивается»; сохраняем то, что показано
		if value == self.SPIN_MAX:
			self._set_spin_silently(self.SPIN_MIN + 1)
		elif value == self.SPIN_MIN:
			self._set_spin_silently(self.SPIN_MAX - 1)

		self._scan_saver.trigger()

	def _set_spin_silently(self, value: int):
		self.spin.blockSignals(True)
		self.spin.setValue(value)
		self.spin.blockSignals(False)

	def _save_scan_time(self):
		value = self.spin.value()
		if value == JsonData.scaner_minutes:
			return
		JsonData.scaner_minutes = value
		JsonData.write_json_data()
		self.scan_interval_changed.emit()

	# --- ------------------------------------------------------------------

	def flush(self):
		"""Записывает отложенный интервал сканера. Вызывать при уходе со страницы и закрытии окна."""
		self._scan_saver.flush()


class StatRow(TransparentWidget):
	def __init__(self, title: str):
		super().__init__()
		lay = QHBoxLayout(self)
		lay.setContentsMargins(5, 0, 5, 0)
		lay.setSpacing(5)

		self.title_label = TransparentLabel(title)
		self.title_label.set_style("gray", "regular", "regular")
		lay.addWidget(self.title_label)

		self.value_label = TransparentLabel("...")
		self.value_label.set_style("regular", "regular", "bold")
		lay.addWidget(self.value_label)

		lay.addStretch()

	def set_value(self, value: str):
		self.value_label.setText(value)


class SizesWin(UMainWindow):
	def __init__(self, parent=None):
		super().__init__(parent)
		self.set_always_on_top()
		self.set_close_only()
		self.setWindowTitle(Static.APP_NAME)
		self.resize(500, 330)
		self.central_layout.setSpacing(10)

		self._reclaimable_bytes = 0

		bg = DarkGroupBox()
		self.central_layout.addWidget(bg)
		bg_lay = QVBoxLayout(bg)
		bg_lay.setSpacing(5)
		bg_lay.setContentsMargins(5, 5, 5, 5)

		title = TitleWidget(
			title=Lng.data_storage_title,
			descr=Lng.data_storage_descr,
			sep=True
		)
		title.set_margins(5, 0, 5, 0)
		bg_lay.addWidget(title)

		# занятое место считается в фоне, пока показываем «...»
		self.used_row = StatRow(Lng.data_size)
		bg_lay.addWidget(self.used_row)

		# свободное место известно сразу
		self.free_row = StatRow(Lng.free_space)
		free_value = Utils.get_f_size(shutil.disk_usage(str(Static.APP_DATA_DIR)).free)
		self.free_row.set_value(free_value)
		bg_lay.addWidget(self.free_row)

		self.reclaim_row = StatRow(Lng.reclaimable_space)
		bg_lay.addWidget(self.reclaim_row)

		bg_lay.addSpacing(5)

		grid_widget = LightGroupBox()
		grid_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
		self.grid = QGridLayout(grid_widget)
		self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
		self.grid.setContentsMargins(5, 5, 5, 5)
		self.grid.setHorizontalSpacing(12)
		self.grid.setVerticalSpacing(12)

		for col, text in enumerate((Lng.catalog, Lng.file_size, Lng.images)):
			label = TransparentLabel(text)
			label.setStyleSheet("font-weight: bold;")
			self.grid.addWidget(label, 0, col)

		# строки создаём по каталогам сразу, значения досчитаем позже
		# ключ — alias каталога, так результат задачи находит свои ячейки
		self._value_labels: dict[str, tuple[TransparentLabel, TransparentLabel]] = {}
		for row, mf in enumerate(Mf.items, 1):
			alias_label = TransparentLabel(mf.mf_alias)
			alias_label.set_elide(True)
			alias_label.setToolTip(mf.mf_alias)

			size_label = TransparentLabel("...")
			count_label = TransparentLabel("...")

			self.grid.addWidget(alias_label, row, 0)
			self.grid.addWidget(size_label, row, 1)
			self.grid.addWidget(count_label, row, 2)
			self._value_labels[mf.mf_alias] = (size_label, count_label)

		self.grid.setColumnStretch(0, 1)
		bg_lay.addWidget(grid_widget)

		btn_wid = TransparentWidget()
		self.central_layout.addWidget(btn_wid)
		btn_lay = QHBoxLayout(btn_wid)
		btn_lay.setContentsMargins(0, 0, 0, 0)
		btn_lay.setSpacing(5)

		self.clean_btn = UPushButton(Lng.clean_space)
		self.clean_btn.clicked.connect(self.start_clear_task)
		btn_lay.addWidget(self.clean_btn)

		btn_lay.addStretch()

		show_btn = UPushButton(Lng.reveal_in_finder)
		show_btn.clicked.connect(show_files_cmd)
		btn_lay.addWidget(show_btn)

		close_btn = ActiveButton(Lng.close)
		close_btn.clicked.connect(self.deleteLater)
		btn_lay.addWidget(close_btn)

		# высота считается один раз: строки уже есть, текст «...» по высоте не отличается от значений
		self.setFixedWidth(410)
		self.set_fixed_height_wraps()

		self._start_size_task()

	def start_clear_task(self):
		size_text = Utils.get_f_size(self._reclaimable_bytes)
		text = Lng.clean_space_confirm.format(size=size_text)

		self.confirm = ConfirmWin(text, "blue", "yellow")
		self.confirm.confirm_btn.setText(Lng.clean_space)
		self.confirm.ok_clicked.connect(self._run_clear)
		self.confirm.center_to_parent(self)
		self.confirm.show()

	def _run_clear(self):
		if sip.isdeleted(self):
			return
		self.clean_btn.setEnabled(False)
		self.reclaim_row.set_value("...")

		self.clear_task = OrphanCleaner()
		self.clear_task.sigs.finished_.connect(self._on_clear_finished)
		UThreadPool.start(self.clear_task)

	def _on_clear_finished(self, removed: int):
		if sip.isdeleted(self):
			return
		self.clean_btn.setEnabled(True)

		self.allert = AllertWin(Lng.done, "blue", "green")
		self.allert.ok_clicked.connect(self.allert.deleteLater)
		self.allert.center_to_parent(self)
		self.allert.show()

		# пересчитываем занятое место и сколько ещё можно очистить
		self._start_size_task()

	def _start_size_task(self):
		# ссылку держим на окне, иначе задача может быть удалена до завершения
		self.hashdir_size = HashDirSize()
		self.hashdir_size.sigs.finished_.connect(self._on_sizes_ready)
		UThreadPool.start(self.hashdir_size)

		self.orphan_task = OrphanThumbsSize()
		self.orphan_task.sigs.finished_.connect(self._on_orphans_ready)
		UThreadPool.start(self.orphan_task)

	def _on_orphans_ready(self, size: int):
		if sip.isdeleted(self):
			return
		self._reclaimable_bytes = size
		self.reclaim_row.set_value(Utils.get_f_size(size))

	def _on_sizes_ready(self, size_items: list[HashDirSizeItem]):
		# окно могли закрыть, пока считался размер
		if sip.isdeleted(self):
			return

		total = Utils.get_f_size(sum(item.size for item in size_items))
		self.used_row.set_value(total)

		for item in size_items:
			labels = self._value_labels.get(item.mf.mf_alias)
			if labels is None:
				continue
			size_label, count_label = labels
			size_label.setText(Utils.get_f_size(item.size))
			count_label.setText(str(item.total_images))

	def keyPressEvent(self, a0):
		if a0.key() == Qt.Key.Key_Escape:
			self.deleteLater()
		return super().keyPressEvent(a0)


class CatalogOrderWin(UMainWindow):
	order_saved = pyqtSignal()

	def __init__(self, parent=None):
		super().__init__(parent)
		self.set_always_on_top()
		self.set_close_only()
		self.setWindowTitle(Lng.sort)
		self.central_layout.setSpacing(10)

		card = DarkGroupBox()
		self.central_layout.addWidget(card)
		card_lay = QVBoxLayout(card)
		card_lay.setContentsMargins(5, 5, 5, 5)
		card_lay.setSpacing(5)

		title = TitleWidget(
			title=Lng.sort,
			descr=Lng.drag_to_change_order,
			sep=True
		)
		title.set_margins(5, 0, 5, 0)
		card_lay.addWidget(title)
		card_lay.addSpacing(5)

		self.list_widget = UListWidget()
		self.list_widget.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
		self.list_widget.setDragEnabled(True)
		self.list_widget.setAcceptDrops(True)
		self.list_widget.setDropIndicatorShown(True)
		self.list_widget.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
		self.list_widget.setDefaultDropAction(Qt.DropAction.MoveAction)
		self.list_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
		self.list_widget.setMinimumHeight(100)
		card_lay.addWidget(self.list_widget)

		# черновик порядка: alias в порядке отображения, Mf.items не трогаем до «Сохранить»
		self._fill_list([mf.mf_alias for mf in Mf.items])

		btn_wid = TransparentWidget()
		self.central_layout.addWidget(btn_wid)
		btn_lay = QHBoxLayout(btn_wid)
		btn_lay.setContentsMargins(0, 0, 0, 0)
		btn_lay.setSpacing(5)

		autosort_btn = UPushButton(Lng.sort_alphabetically)
		autosort_btn.clicked.connect(self._sort_alphabetically)
		btn_lay.addWidget(autosort_btn)

		btn_lay.addStretch()

		cancel_btn = UPushButton(Lng.cancel)
		cancel_btn.clicked.connect(self.close)
		btn_lay.addWidget(cancel_btn)

		save_btn = ActiveButton(Lng.save)
		save_btn.clicked.connect(self._save)
		btn_lay.addWidget(save_btn)

		self.setFixedWidth(350)
		self.set_fixed_height_wraps()

	def _fill_list(self, aliases: list[str]):
		self.list_widget.clear()
		for alias in aliases:
			item = UListWidgetItem(parent=self.list_widget, text=alias)
			item.setData(Qt.ItemDataRole.UserRole, alias)
			item.setIcon(QIcon(str(Static.COLOR_ICONS / "folder_pictogram.svg")))
			self.list_widget.addItem(item)

		self.list_widget.setCurrentRow(0)

	def _current_aliases(self) -> list[str]:
		return [
			self.list_widget.item(i).data(Qt.ItemDataRole.UserRole)
			for i in range(self.list_widget.count())
		]

	def _sort_alphabetically(self):
		self._fill_list(sorted(self._current_aliases(), key=str.lower))

	def _save(self):
		# окно закрываем, поэтому алерт центрируем относительно родителя
		host = self.parentWidget() or self

		new_order = self._current_aliases()
		by_alias = {mf.mf_alias: mf for mf in Mf.items}
		Mf.items[:] = [by_alias[alias] for alias in new_order if alias in by_alias]
		Mf.write_json_data()

		self.order_saved.emit()
		self.close()

		self.allert = AllertWin(Lng.changes_saved, "blue", "green")
		self.allert.ok_clicked.connect(self.allert.deleteLater)
		self.allert.center_to_parent(host)
		self.allert.show()

	def keyPressEvent(self, a0):
		if a0.key() == Qt.Key.Key_Escape:
			self.close()
			return
		return super().keyPressEvent(a0)


class NonRebootableSettings(LightGroupBox):
	catalog_order_changed = pyqtSignal()

	def __init__(self):
		super().__init__()
		main_layout = QVBoxLayout(self)
		main_layout.setContentsMargins(8, 5, 8, 5)
		main_layout.setSpacing(5)

		self.storage_row = RowArrowWidget(Lng.data_storage_title, Static.COLOR_ICONS / "storage.svg")
		self.storage_row.clicked.connect(self.show_sizes_win)
		main_layout.addWidget(self.storage_row)

		main_layout.addWidget(USep())

		self.order_row = RowArrowWidget(Lng.catalog_sort, Static.COLOR_ICONS / "sort.svg")
		self.order_row.clicked.connect(self.show_order_win)
		main_layout.addWidget(self.order_row)

		main_layout.addWidget(USep())

		self.finder_row = RowArrowWidget(Lng.show_system_files, Static.COLOR_ICONS / "reveal.svg")
		self.finder_row.clicked.connect(show_files_cmd)
		main_layout.addWidget(self.finder_row)

		main_layout.addWidget(USep())

		self.erase_row = RowArrowWidget(Lng.erase_all_data, Static.COLOR_ICONS / "trash.svg")
		self.erase_row.clicked.connect(self.erase_all_data)
		main_layout.addWidget(self.erase_row)

		Lng._register_callback(self.update_langs)

	def show_order_win(self, *args):
		self.order_win = CatalogOrderWin()
		self.order_win.order_saved.connect(self.catalog_order_changed.emit)
		self.order_win.center_to_parent(self.window())
		self.order_win.show()

	def erase_all_data(self, *args):
		def fin():
			self.hide()
			shutil.rmtree(Static.APP_DATA_DIR, ignore_errors=True)
			restart_app()

		self.confirm = ConfirmWin(Lng.reset_all_description, "red", "yellow")
		self.confirm.confirm_btn.setText(Lng.erase_all_data)
		self.confirm.ok_clicked.connect(fin)
		self.confirm.center_to_parent(self.window())
		self.confirm.show()

	def show_sizes_win(self, *args):
		self.sizes_win = SizesWin()
		self.sizes_win.center_to_parent(self.window())
		self.sizes_win.show()

	def update_langs(self):
		self.storage_row.text_widget.setText(Lng.data_storage_title)
		self.order_row.text_widget.setText(Lng.catalog_sort)
		self.finder_row.text_widget.setText(Lng.show_system_files)
		self.erase_row.text_widget.setText(Lng.erase_all_data)


class ThemeBtn(TransparentFrame):
	clicked = pyqtSignal()

	def __init__(self, text: str, icon: Path | str):
		super().__init__()
		self.setCursor(Qt.CursorShape.PointingHandCursor)
		self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
		self.setProperty("selected", False)
		self.setProperty("hovered", "false")

		self.h_lay = QHBoxLayout(self)
		self.h_lay.setContentsMargins(10, 5, 10, 5)
		self.h_lay.setSpacing(5)
		self.h_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

		self.svg_widget = QSvgWidget(str(icon))
		self.svg_widget.setFixedSize(20, 20)
		self.h_lay.addWidget(self.svg_widget)

		self.text_widget = TransparentLabel(text)
		self.h_lay.addWidget(self.text_widget)

		self.setFixedWidth(110)

	def select(self):
		self._set_state(True)

	def clear_selection(self):
		self._set_state(False)

	def _set_state(self, selected: bool):
		self.setProperty("selected", selected)
		self._repolish()

	def _set_hovered(self, value: bool):
		new_value = "true" if value else "false"
		if self.property("hovered") == new_value:
			return
		self.setProperty("hovered", new_value)
		self._repolish()

	def _repolish(self):
		# без unpolish/polish QSS не применит новое состояние
		self.style().unpolish(self)
		self.style().polish(self)

	def enterEvent(self, event):
		self._set_hovered(True)
		return super().enterEvent(event)

	def leaveEvent(self, event):
		self._set_hovered(False)
		return super().leaveEvent(event)

	def mouseReleaseEvent(self, a0):
		if a0.button() == Qt.MouseButton.LeftButton:
			self.clicked.emit()
		super().mouseReleaseEvent(a0)


class ThemesWidget(LightGroupBox):
    def __init__(self):
        super().__init__()

        main_lay = QVBoxLayout(self)
        main_lay.setContentsMargins(10, 5, 10, 10)
        main_lay.setSpacing(5)

        self.title_wid = RowArrowWidget(
            Lng.theme,
            Static.COLOR_ICONS / "theme.svg",
            arrow=False,
            hoverable=False,
        )
        main_lay.addWidget(self.title_wid)

        main_lay.addWidget(USep())
        main_lay.addSpacing(5)

        themes_wid = TransparentWidget()
        themes_layout = QHBoxLayout(themes_wid)
        themes_layout.setContentsMargins(0, 0, 0, 0)
        themes_layout.setSpacing(20)
        themes_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        main_lay.addWidget(themes_wid)

        themes_mappings = (
            (Themes.theme_auto, gray("day_night.svg"), "day_night.svg"),
            (Themes.theme_light, gray("day.svg"), "day.svg"),
            (Themes.theme_dark, gray("night.svg"), "night.svg"),
        )

        self.selected_theme = JsonData.theme
        self.theme_btns = []

        for theme_type, icon, text in themes_mappings:
            btn = ThemeBtn("", icon)

            btn.clicked.connect(
                partial(self.on_btn_clicked, theme_type, btn)
            )

            themes_layout.addWidget(btn)
            self.theme_btns.append((theme_type, btn, text))

            register(btn.svg_widget, text)

        self.update_langs()
        self._refresh_selection()

        Lng._register_callback(self.update_langs)

    def update_langs(self):
        self.title_wid.text_widget.setText(Lng.theme)

        theme_names = (
            Lng.theme_auto,
            Lng.theme_light,
            Lng.theme_dark,
        )

        for (_, btn, _), name in zip(self.theme_btns, theme_names):
            btn.text_widget.setText(name)

    def _refresh_selection(self):
        for theme_type, btn, _ in self.theme_btns:
            if theme_type == self.selected_theme:
                btn.select()
            else:
                btn.clear_selection()

    def on_btn_clicked(self, theme_type: str, btn: ThemeBtn):
        if theme_type == self.selected_theme:
            return

        self.selected_theme = theme_type
        self._refresh_selection()

        JsonData.theme = theme_type
        JsonData.write_json_data()
        ThemeChanger.init()

        refresh()


class AboutWidLabel(TransparentLabel):
	txt = "\n".join([
		f"Version {Static.APP_VERSION}",
		"Developed by Evlosh",
		"email: evlosh@gmail.com",
		"telegram: evlosh",
		])

	def __init__(self, parent):
		super().__init__(parent=parent)
		self.setMinimumWidth(30)
		self.setText(self.txt)
		self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
		self.setCursor(Qt.CursorShape.IBeamCursor)

	def contextMenuEvent(self, ev: QContextMenuEvent | None) -> None:
		context_menu = UMenu(parent=self)

		copy_text = QAction(parent=context_menu, text=Lng.copy)
		copy_text.triggered.connect(self.copy_text_md)
		context_menu.addAction(copy_text)

		context_menu.addSeparator()

		select_all = QAction(parent=context_menu, text=Lng.copy_all)
		select_all.triggered.connect(lambda: Utils.pyqt_copy_text(self.text()))
		context_menu.addAction(select_all)

		context_menu.show_menu_under_cursor(ev)

	def copy_text_md(self):
		Utils.pyqt_copy_text(self.selectedText())


class AboutWid(LightGroupBox):
	def __init__(self):
		super().__init__()
		h_lay = QHBoxLayout(self)
		h_lay.setContentsMargins(0, 0, 0, 0)
		h_lay.setSpacing(0)

		icon = TransparentLabel()
		qimage = QImage(str(Static.APP_ICONS / "icon.png"))
		qimage_scaled = Utils.scale_qimage_dpr(qimage, 85)
		pixmap = QPixmap.fromImage(qimage_scaled)
		icon.setPixmap(pixmap)
		h_lay.addWidget(icon)

		h_lay.addSpacerItem(QSpacerItem(0, 20))

		lbl = AboutWidLabel(self)
		h_lay.addWidget(lbl)

		h_lay.addStretch()


class GeneralSettings(PageWrapper):
	catalogs_reordered = pyqtSignal()
	update_root_thumbnails = pyqtSignal(bool)
	scan_interval_changed = pyqtSignal()

	def __init__(self):
		super().__init__(Lng.general_settings)

		self.rebootable_settings = RebootableSettings()
		self.rebootable_settings.update_root_thumbnails.connect(
			self.update_root_thumbnails.emit
		)
		self.rebootable_settings.scan_interval_changed.connect(
			self.scan_interval_changed.emit
		)
		self.content_layout.addWidget(self.rebootable_settings)

		non_rebootable = NonRebootableSettings()
		non_rebootable.catalog_order_changed.connect(self.catalogs_reordered.emit)
		self.content_layout.addWidget(non_rebootable)

		self.themes = ThemesWidget()
		self.content_layout.addWidget(self.themes)

		self.content_layout.addWidget(AboutWid())

		Lng._register_callback(self.update_langs)

	def update_langs(self):
		self.title_wid.setText(Lng.general_settings)

	def flush(self):
		self.rebootable_settings.flush()


class MfRepairGroup(LightHoverGroupBox):
	def __init__(self, title, description):
		super().__init__()
		self.setCursor(Qt.CursorShape.PointingHandCursor)
		self.v_lay = QVBoxLayout(self)
		self.v_lay.setContentsMargins(10, 10, 10, 10)
		self.v_lay.setSpacing(10)

		title_widget = TitleWidget(title, description, sep=False)
		self.v_lay.addWidget(title_widget)

	def mouseReleaseEvent(self, event):
		if event.button() == Qt.MouseButton.LeftButton:
			self.clicked.emit()
		return super().mouseReleaseEvent(event)


class MfRepairWin(UMainWindow):
	simple_repair_clicked = pyqtSignal()
	full_repair_clicked = pyqtSignal()

	def __init__(self):
		super().__init__()
		self.set_always_on_top()
		self.set_close_only()
		self.setWindowTitle(Lng.repair_errors)

		h_wrapper = TransparentWidget()
		self.central_layout.addWidget(h_wrapper)
		self.h_lay = QVBoxLayout(h_wrapper)
		self.h_lay.setContentsMargins(0, 0, 0, 0)
		self.h_lay.setSpacing(10)

		small_repair = MfRepairGroup(Lng.partial_reset_title, Lng.rescan_folder_description)
		small_repair.clicked.connect(self.simple_repair_clicked.emit)
		self.h_lay.addWidget(small_repair)

		big_repair = MfRepairGroup(Lng.reset_cache_title, Lng.reset_cache_description)
		big_repair.clicked.connect(self.full_repair_clicked.emit)
		self.h_lay.addWidget(big_repair)

		self.central_layout.setSpacing(5)

		close_wrapper = TransparentWidget()
		close_layout = QHBoxLayout(close_wrapper)
		close_layout.setContentsMargins(0, 0, 0, 0)
		close_layout.setSpacing(0)

		close_btn = ActiveButton(Lng.close)
		close_btn.clicked.connect(self.deleteLater)
		close_layout.addWidget(close_btn)

		self.central_layout.addWidget(close_wrapper)

		self.setFixedWidth(300)
		self.set_fixed_height_wraps()

	def keyPressEvent(self, a0):
		if a0.key() == Qt.Key.Key_Escape:
			self.deleteLater()
		return super().keyPressEvent(a0)


class MfRepairWidget(ArrowActionWidget):
	def __init__(self):
		super().__init__(
			Lng.repair_errors,
			Lng.catalog_reindex_warning,
			Static.COLOR_ICONS / "repair.svg",
		)


class MfRemoveWidget(ArrowActionWidget):
	def __init__(self):
		super().__init__(
			Lng.delete_catalog,
			Lng.catalog_delete_warning,
			Static.COLOR_ICONS / "trash.svg",
		)


class IgnoreListWin(UMainWindow):
	ok_clicked = pyqtSignal(list)

	def __init__(self, mf: Mf, parent=None):
		super().__init__(parent)
		self.set_always_on_top()
		self.set_close_only()
		self.setWindowTitle(Lng.ignore_list)

		self.mf = mf
		# черновик: изменения применяются только после нажатия «Сохранить»
		self.draft_stop_list = list(self.mf.mf_stop_list)

		self.group_box = DarkGroupBox()
		self.group_lay = QVBoxLayout(self.group_box)
		self.group_lay.setContentsMargins(10, 5, 10, 10)
		self.group_lay.setSpacing(10)

		self.title_widget = TitleWidget(
			Lng.ignore_list,
			Lng.ignore_list_descr_short,
			sep=True
		)
		self.title_widget.set_margins(5, 0, 5, 0)
		self.group_lay.addWidget(self.title_widget)

		self.v_list_widget = UListWidget()
		self.v_list_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
		self.v_list_widget.customContextMenuRequested.connect(self._show_item_menu)
		self.group_lay.addWidget(self.v_list_widget)
		self.v_list_widget.installEventFilter(self)

		# заглушка внутри списка
		self.empty_lbl = TransparentLabel(Lng.list_empty, parent=self.v_list_widget)
		self.empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
		self.empty_lbl.hide()

		self._refresh_list()

		self.central_layout.addWidget(self.group_box)

		btns_wrapper = TransparentWidget()
		self.central_layout.addWidget(btns_wrapper)

		btns_lay = QHBoxLayout(btns_wrapper)
		btns_lay.setContentsMargins(0, 0, 0, 0)
		btns_lay.setSpacing(5)

		remove_btn = UPushButton(Lng.remove)
		remove_btn.clicked.connect(self.btn_cmd)
		btns_lay.addWidget(remove_btn)

		btns_lay.addStretch()

		close_btn = UPushButton(Lng.close)
		close_btn.clicked.connect(self._try_close)
		btns_lay.addWidget(close_btn)

		save_btn = ActiveButton(Lng.save)
		save_btn.clicked.connect(self.save_changes)
		btns_lay.addWidget(save_btn)

		self.resize(380, 100)
		self.setMinimumWidth(380)
		self.set_fixed_height_wraps()

	def btn_cmd(self):
		item = self.v_list_widget.currentItem()
		if item is None:
			self.allert = AllertWin(Lng.select_item_to_remove, "blue", "blue")
			self.allert.center_to_parent(self)
			self.allert.show()
			return

		self.remove_from_stop_list(item.rel_path)

	def _refresh_list(self):
		"""Перерисовывает список по черновику."""
		self.v_list_widget.clear()

		for path in self.draft_stop_list:
			p = self.mf.create_abs_path(path)
			item = UListWidgetItem(parent=self.v_list_widget, text=p)
			item.setToolTip(p)
			item.rel_path = path

		self.empty_lbl.setVisible(not self.draft_stop_list)
		self._place_empty_lbl()

		if len(self.draft_stop_list) > 0:
			self.v_list_widget.setCurrentRow(0)

	def _place_empty_lbl(self):
		"""Центрирует заглушку в области списка."""
		lw = self.v_list_widget
		self.empty_lbl.setGeometry(0, 0, lw.width(), lw.height())

	def eventFilter(self, obj, event):
		if obj is self.v_list_widget and event.type() == QEvent.Type.Resize:
			self._place_empty_lbl()

		return super().eventFilter(obj, event)

	def _show_item_menu(self, pos):
		item = self.v_list_widget.itemAt(pos)
		if item is None:
			return

		menu = UMenu(parent=self)
		act = QAction(Lng.remove_from_ignore_list, menu)
		act.triggered.connect(lambda: self.remove_from_stop_list(item.rel_path))
		menu.addAction(act)
		menu.exec(self.v_list_widget.mapToGlobal(pos))

	def remove_from_stop_list(self, path: str):
		"""Удаляет элемент только из черновика."""
		if path not in self.draft_stop_list:
			return

		self.draft_stop_list.remove(path)
		self._refresh_list()

	def save_changes(self):
		"""Применяет изменения и закрывает окно."""
		self.ok_clicked.emit(list(self.draft_stop_list))
		self.deleteLater()

	def _try_close(self):
		"""Закрывает окно без сохранения изменений."""
		self.deleteLater()

	def keyPressEvent(self, a0):
		if a0.key() == Qt.Key.Key_Escape:
			self._try_close()
			return

		super().keyPressEvent(a0)


class MfStopListWidget(LightHoverGroupBox):
	applied = pyqtSignal()   # список применён и записан, сканер нужно перезапустить

	def __init__(self, mf: Mf):
		super().__init__()
		self.mf = mf
		self.ignore_win = None
		self.alert = None

		self.setCursor(Qt.CursorShape.PointingHandCursor)
		self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)

		main_lay = QHBoxLayout(self)
		main_lay.setContentsMargins(10, 10, 10, 5)
		main_lay.setSpacing(10)

		content = TransparentWidget()
		content_lay = QVBoxLayout(content)
		content_lay.setContentsMargins(0, 0, 0, 0)
		content_lay.setSpacing(5)

		title_label = TitleWidget(
			Lng.ignore_list,
			Lng.ignore_list_descr_short,
			Static.COLOR_ICONS / "stop.svg",
			sep=False
		)
		title_label.set_margins(2, 0, 2, 0)
		content_lay.addWidget(title_label)

		self.add_button = QSvgWidget(str(gray("arrow_right.svg")))
		self.add_button.setFixedSize(15, 15)

		main_lay.addWidget(content)
		main_lay.addWidget(self.add_button)

	def mouseReleaseEvent(self, event):
		if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
			self.open_ignore_list_win()
		super().mouseReleaseEvent(event)

	def open_ignore_list_win(self):
		self.ignore_win = IgnoreListWin(self.mf)
		self.ignore_win.ok_clicked.connect(self.apply_stop_list)
		self.ignore_win.center_to_parent(self.window())
		self.ignore_win.show()

	def apply_stop_list(self, stop_list: list[str]):
		if stop_list == self.mf.mf_stop_list:
			return

		self.mf.mf_stop_list = list(stop_list)
		Mf.write_json_data()

		alert = AllertWin(Lng.stop_list_updated, "blue", "green")
		alert.ok_clicked.connect(alert.deleteLater)
		alert.center_to_parent(self.window())
		alert.show()
		self.alert = alert  # держим ссылку, чтобы окно не удалилось

		if self.ignore_win is not None:
			self.ignore_win.hide()

		self.applied.emit()


class ExportMf(ArrowActionWidget):
	def __init__(self, mf: Mf):
		super().__init__(
			title=Lng.export_catalog,
			description=Lng.export_descr,
			icon=Static.COLOR_ICONS / "save.svg"
		)
		self.mf = mf
		self.progress_win = None
		self.min_time_passed = False
		self.export_result = None
		self._progress_id = 0
		self.clicked.connect(self.cmd)

	def cmd(self):
		self.confirm = ConfirmWin(
			text=Lng.export_confirm,
			confirm_btn="blue",
			icon="blue"
		)
		self.confirm.ok_clicked.connect(self.export_cmd)
		self.confirm.center_to_parent(self.window())
		self.confirm.show()

	def export_cmd(self):
		self._start_progress()

		self.worker = CatalogExporter(self.mf)
		self.worker.sigs.progress_.connect(self._on_progress)
		self.worker.sigs.finished_.connect(self._on_worker_finished)
		self.worker.sigs.error_.connect(self._on_worker_error)
		UThreadPool.start(self.worker)

	def _start_progress(self):
		self._progress_id += 1
		pid = self._progress_id

		self.progress_win = PleaseWaitWin(text=self._progress_text(0))
		self.progress_win.center_to_parent(self.window())
		self.progress_win.show()

		self.min_time_passed = False
		self.export_result = None
		QTimer.singleShot(1000, lambda: self._on_min_time_passed(pid))

	def _progress_text(self, pct: int) -> str:
		return f"{Lng.please_wait}\n{Lng.export} {pct}%"

	def _on_progress(self, pct: int):
		if self.progress_win is None:
			return
		self.progress_win.set_text(self._progress_text(pct))

	def _on_min_time_passed(self, pid: int):
		if pid != self._progress_id:
			return
		self.min_time_passed = True
		self._try_finish()

	def _on_worker_finished(self, zip_path: Path):
		self.export_result = ("ok", zip_path)
		self._try_finish()

	def _on_worker_error(self):
		self.export_result = ("error", None)
		self._try_finish()

	def _try_finish(self):
		# окно ожидания закрываем и показываем результат только когда прошла секунда и работа завершена
		if not (self.min_time_passed and self.export_result):
			return

		if self.progress_win is not None:
			self.progress_win.close_now()
			self.progress_win = None

		kind, value = self.export_result
		if kind == "ok":
			self._show_done(value)
		else:
			self._show_error()

	def _show_done(self, zip_path: Path):
		self.confirm = ConfirmWin(Lng.done, "blue", "green")
		self.confirm.confirm_btn.setText(Lng.reveal_in_finder)
		self.confirm.cancel_btn.setText(Lng.close)
		self.confirm.ok_clicked.connect(lambda: self.reveal_zip(zip_path))
		self.confirm.center_to_parent(self.window())
		self.confirm.show()

	def _show_error(self):
		self.allert = AllertWin(Lng.error, "blue", "red")
		self.allert.confirm_btn.setText(Lng.close)
		self.allert.center_to_parent(self.window())
		self.allert.show()

	def reveal_zip(self, zip_path: Path):
		subprocess.Popen(["open", "-R", str(zip_path)])


class AutoUpdateMf(LightHoverGroupBox):
	def __init__(self, mf: Mf):
		super().__init__()
		self.mf = mf

		self.setCursor(Qt.CursorShape.PointingHandCursor)
		self.content_layout = QHBoxLayout(self)
		
		self.title_widget = TitleWidget(
			title=Lng.auto_updates_on if mf.auto_update else Lng.auto_updates_off,
			descr=Lng.auto_updates_descr,
			title_svg=Static.COLOR_ICONS / "updates_on.svg" if mf.auto_update else Static.COLOR_ICONS / "updates_off.svg",
			sep=False,
		)
		self.content_layout.addWidget(self.title_widget)

		self.checkbox = UCheckBox()
		self.checkbox.setChecked(True if mf.auto_update else False)
		self.checkbox.clicked.connect(self.cmd)
		self.content_layout.addWidget(self.checkbox)

	def cmd(self):
		print("cmd")
		if self.mf.auto_update:
			self.checkbox.setChecked(False)
			self.mf.auto_update = False
			self.title_widget.set_text(Lng.auto_updates_off)
			self.title_widget.svg_widget.load(str(Static.COLOR_ICONS / "updates_off.svg"))
		else:
			self.checkbox.setChecked(True)
			self.mf.auto_update = True
			self.title_widget.set_text(Lng.auto_updates_on)
			self.title_widget.svg_widget.load(str(Static.COLOR_ICONS / "updates_on.svg"))

		Mf.write_json_data()

	def mouseReleaseEvent(self, event):
		if event.button() == Qt.MouseButton.LeftButton:
			self.cmd()
		return super().mouseReleaseEvent(event)


class MfSettings(PageWrapper):
	mf_removed = pyqtSignal()
	repair_done = pyqtSignal(str)   # clean_type: "simple_repair" или "full_repair"
	restart_scaner = pyqtSignal()   # путь применён, сканер нужно перезапустить
	renamed = pyqtSignal(str)

	def __init__(self, mf: Mf):
		super().__init__(mf.mf_alias)

		self.mf = mf

		# состояние окон и задач, которое создаётся позже
		self.repair_win = None
		self.edit_mf_alias = None
		self.cleaner_win = None
		self.cleaner_result = None
		self.cleaner_min_time = False
		self._cleaner_pid = 0

		self.title_layout.addStretch()
		self.title_layout.addSpacing(15)

		renamer = UPushButton(Lng.rename)
		renamer.setIcon(QIcon(str(gray("text_edit.svg"))))
		renamer.clicked.connect(self.open_edit_mf_alias)
		self.title_layout.addWidget(renamer)

		# --- прокручиваемая область ---
		scroll_content = TransparentWidget()
		scroll_layout = QVBoxLayout(scroll_content)
		scroll_layout.setContentsMargins(0, 0, 5, 0)

		self.path_widget = MfPathWidget(mf=self.mf)
		self.path_widget.path_chosen.connect(self._auto_apply_path)
		scroll_layout.addWidget(self.path_widget)

		self.auto_update_widget = AutoUpdateMf(self.mf)
		scroll_layout.addWidget(self.auto_update_widget)

		self.mf_stop_list = MfStopListWidget(self.mf)
		self.mf_stop_list.applied.connect(self.restart_scaner.emit)
		scroll_layout.addWidget(self.mf_stop_list)

		self.repair_widget = MfRepairWidget()
		self.repair_widget.clicked.connect(self.open_repair_win)
		scroll_layout.addWidget(self.repair_widget)

		self.export_widget = ExportMf(self.mf)
		scroll_layout.addWidget(self.export_widget)

		if len(Mf.items) > 1:
			self.remove_folder = MfRemoveWidget()
			self.remove_folder.clicked.connect(self.remove_mf)
			scroll_layout.addWidget(self.remove_folder)

		scroll_layout.addStretch()

		scroll = UScrollVerticalArea()
		scroll.setWidget(scroll_content)

		self.content_layout.addWidget(scroll)

	def open_edit_mf_alias(self, e):
		self.edit_mf_alias = EditMfAliasWin(self.mf)
		self.edit_mf_alias.saved.connect(self.title_wid.setText)
		self.edit_mf_alias.saved.connect(self.renamed.emit)
		self.edit_mf_alias.center_to_parent(self.window())
		self.edit_mf_alias.show()

	def _auto_apply_path(self, new_path: str):
		"""Путь выбран через обзор или drop: применяем сразу, как в WinSmb по кнопке."""
		# страница могла быть удалена, пока открыт обзор
		if sip.isdeleted(self):
			return
		# тот же каталог повторно выбран: ничего не меняем и не показываем алерт
		if new_path == self.mf.mf_path:
			return

		MfPathWidget.apply_path(self.mf, new_path)
		self.path_widget.show_found_alert()
		self.restart_scaner.emit()

	def remove_mf(self, *args):
		if len(Mf.items) == 1:
			self.allert = AllertWin(Lng.at_least_one_folder_required, "blue", "yellow")
			self.allert.center_to_parent(self.window())
			self.allert.show()
		else:
			self.confirm = ConfirmWin(Lng.remove_catalog_warn, "red", "yellow")
			self.confirm.ok_clicked.connect(lambda: self.start_mf_cleaner("remove_mf"))
			self.confirm.center_to_parent(self.window())
			self.confirm.show()

	def open_repair_win(self, *args):
		self.repair_win = MfRepairWin()
		self.repair_win.simple_repair_clicked.connect(
			lambda: self._start_repair("simple_repair")
		)
		self.repair_win.full_repair_clicked.connect(
			lambda: self._start_repair("full_repair")
		)
		self.repair_win.center_to_parent(self.window())
		self.repair_win.show()

	def _start_repair(self, clean_type: str):
		# окно ремонта закрываем до запуска очистки, чтобы алерт появлялся поверх настроек
		if self.repair_win is not None:
			self.repair_win.deleteLater()
			self.repair_win = None
		self.start_mf_cleaner(clean_type)

	def _cleaner_text(self, pct: int) -> str:
		return f"{Lng.please_wait}\n{Lng.removing_catalog} {pct}%"

	def start_mf_cleaner(self, clean_type: str):
		if clean_type == "remove_mf":
			self._start_cleaner_with_progress(clean_type)
			return

		# ремонт без окна ожидания
		self.reset_task = MfCleaner(self.mf, clean_type)
		self.reset_task.sigs.finished_.connect(
			lambda ok: self._on_cleaner_finished(ok, clean_type)
		)
		UThreadPool.start(self.reset_task)

	def _start_cleaner_with_progress(self, clean_type: str):
		self._cleaner_pid += 1
		pid = self._cleaner_pid

		self.cleaner_win = PleaseWaitWin(text=self._cleaner_text(0))
		self.cleaner_win.center_to_parent(self.window())
		self.cleaner_win.show()

		self.cleaner_result = None
		self.cleaner_min_time = False
		QTimer.singleShot(1000, lambda: self._on_cleaner_min_time(pid))

		self.reset_task = MfCleaner(self.mf, clean_type)
		self.reset_task.sigs.progress_.connect(self._on_cleaner_progress)
		self.reset_task.sigs.finished_.connect(
			lambda ok: self._on_cleaner_done(ok, clean_type)
		)
		UThreadPool.start(self.reset_task)

	def _on_cleaner_progress(self, pct: int):
		if self.cleaner_win is not None:
			self.cleaner_win.set_text(self._cleaner_text(pct))

	def _on_cleaner_min_time(self, pid: int):
		if pid != self._cleaner_pid:
			return
		self.cleaner_min_time = True
		self._try_finish_cleaner()

	def _on_cleaner_done(self, ok: bool, clean_type: str):
		self.cleaner_result = (ok, clean_type)
		self._try_finish_cleaner()

	def _try_finish_cleaner(self):
		# окно ожидания закрываем только когда прошла секунда и работа завершена
		if not (self.cleaner_min_time and self.cleaner_result):
			return

		if self.cleaner_win is not None:
			self.cleaner_win.close_now()
			self.cleaner_win = None

		ok, clean_type = self.cleaner_result
		self._on_cleaner_finished(ok, clean_type)

	def _on_cleaner_finished(self, success: bool, clean_type: str):
		if not success:
			self.allert = AllertWin(Lng.repair_failed, "blue", "yellow")
			self.allert.center_to_parent(self.window())
			self.allert.show()
			return

		if clean_type == "remove_mf":
			self.mf_removed.emit()
		else:
			self.repair_done.emit(clean_type)

	def mouseReleaseEvent(self, a0):
		self.setFocus()
		return super().mouseReleaseEvent(a0)


class WinSettings(UMainWindow):
	closed = pyqtSignal()
	mf_removed = pyqtSignal()
	repair_done = pyqtSignal(str)
	restart_scaner = pyqtSignal()
	mf_created = pyqtSignal(object)
	catalogs_reordered = pyqtSignal()
	mf_renamed = pyqtSignal(str)
	update_root_thumbnails = pyqtSignal(bool)   # наружу, главному окну
	scan_interval_changed = pyqtSignal()   # наружу, главному окну
	exit_clicked = pyqtSignal()

	WIDTH = 700

	def __init__(self):
		super().__init__()

		self.set_always_on_top()
		self.set_close_only()
		self.setWindowTitle(Lng.settings)
		self.setFixedWidth(self.WIDTH)
		self.central_layout.setSpacing(0)

		self.current_page = None
		self.current_idx = 0

		self.splitter = QSplitter()
		self.splitter.setHandleWidth(15)
		self.splitter.setOrientation(Qt.Orientation.Horizontal)
		self.central_layout.addWidget(self.splitter)

		self.left_menu = UListWidget()
		self.left_menu.clicked.connect(self.left_menu_click)
		self.splitter.addWidget(self.left_menu)
		self._build_left_menu()

		self.right_wid = TransparentWidget()
		self.right_lay = QVBoxLayout(self.right_wid)
		self.right_lay.setContentsMargins(0, 0, 0, 0)
		self.right_lay.setSpacing(0)
		self.right_lay.setAlignment(Qt.AlignmentFlag.AlignTop)
		self.splitter.addWidget(self.right_wid)
		self.splitter.setStretchFactor(0, 0)
		self.splitter.setStretchFactor(1, 1)
		self.splitter.setSizes([200, 600])

		self.left_menu.setCurrentRow(0)
		self.init_right_side()

		# кнопки внизу правой части: растяжка прижимает блок к низу
		self.central_layout.addStretch(1)

		btn_wrapper = TransparentWidget()
		self.central_layout.addWidget(btn_wrapper)
		btn_lay = QHBoxLayout(btn_wrapper)
		btn_lay.setContentsMargins(0, 10, 0, 0)
		btn_lay.setSpacing(5)

		self.new_catalog_btn = UPushButton(Lng.new_catalog)
		self.new_catalog_btn.setIcon(QIcon(gray("add.svg")))
		self.new_catalog_btn.clicked.connect(self.open_new_catalog_win)
		btn_lay.addWidget(self.new_catalog_btn)
		register(self.new_catalog_btn, "add.svg")

		btn_lay.addStretch()

		self.exit_btn = UPushButton(Lng.exit)
		self.exit_btn.clicked.connect(self.exit_clicked.emit)
		btn_lay.addWidget(self.exit_btn)

		self.close_btn = ActiveButton(Lng.close_settings)
		self.close_btn.clicked.connect(self.deleteLater)
		btn_lay.addWidget(self.close_btn)

		Lng._register_callback(self.update_langs)

		self.resized = False

		self.left_menu.setFixedHeight(605)
		self.adjustSize()
		self.setFixedHeight(self.height())

	def update_langs(self):
		self.new_catalog_btn.setText(Lng.new_catalog)
		self.close_btn.setText(Lng.close_settings)
		self.left_menu.item(0).setText(Lng.general_settings)
		self.setWindowTitle(Lng.settings)

	def import_finished(self, mf: Mf):
		self._build_left_menu()
		self._on_new_mf_created(mf)

	def _build_left_menu(self):
		self.left_menu.clear()

		self.main_settings_item = UListWidgetItem(parent=self.left_menu, text=Lng.general)
		self.main_settings_item.setIcon(QIcon(str(Static.COLOR_ICONS / "settings_pictogram.svg")))
		self.main_settings_item.setData(Qt.ItemDataRole.UserRole, None)
		self.left_menu.addItem(self.main_settings_item)

		for mf in Mf.items:
			item = UListWidgetItem(self.left_menu, text=mf.mf_alias)
			item.setIcon(QIcon(str(Static.COLOR_ICONS / "folder_pictogram.svg")))
			item.setData(Qt.ItemDataRole.UserRole, mf)
			self.left_menu.addItem(item)

	def open_new_catalog_win(self):
		self.new_catalog_win = NewMfWin()
		self.new_catalog_win.created.connect(self._on_new_mf_created)
		self.new_catalog_win.center_to_parent(self)
		self.new_catalog_win.show()

	def _on_new_mf_created(self, mf: Mf):
		self._build_left_menu()
		row = self.left_menu.count() - 1
		self.left_menu.setCurrentRow(row)
		self._switch_page(row)

		self.allert = AllertWin(Lng.mf_created.format(mf_alias=mf.mf_alias), "blue", "green")
		self.allert.center_to_parent(self)
		QTimer.singleShot(500, self.allert.show)

		self.mf_created.emit(mf)

	def _on_mf_removed(self, mf: Mf):
		self._build_left_menu()
		row = 2 if self.left_menu.count() > 2 else 0
		self.left_menu.setCurrentRow(row)
		self._switch_page(row)

		self.allert = AllertWin(Lng.catalog_removed.format(mf_alias=mf.mf_alias), "blue", "green")
		self.allert.center_to_parent(self)
		self.allert.show()

		self.mf_removed.emit()

	def init_right_side(self):
		item = self.left_menu.currentItem()
		data = item.data(Qt.ItemDataRole.UserRole)

		if data is None:
			r_wid = GeneralSettings()
			r_wid.catalogs_reordered.connect(self._on_catalogs_reordered)
			r_wid.update_root_thumbnails.connect(self.update_root_thumbnails.emit)
			r_wid.scan_interval_changed.connect(self.scan_interval_changed.emit)
		else:
			r_wid = MfSettings(data)
			r_wid.mf_removed.connect(lambda: self._on_mf_removed(data))
			r_wid.repair_done.connect(self._on_repair_done)
			r_wid.restart_scaner.connect(self.restart_scaner.emit)
			r_wid.renamed.connect(self.on_mf_renamed)

		r_wid.ensurePolished()
		self.current_page = r_wid
		self.right_lay.insertWidget(0, r_wid)

	def on_mf_renamed(self, new_alias: str):
		# Mf уже переименован в MfRenamer, здесь только обновляем UI
		self.left_menu.blockSignals(True)
		self._build_left_menu()
		item = self.left_menu.item(self.current_idx)
		if item is not None:
			self.left_menu.setCurrentItem(item)
			item.setSelected(True)
			self.left_menu.scrollToItem(item)
		self.left_menu.blockSignals(False)

		self.mf_renamed.emit(new_alias)

	def _on_repair_done(self, clean_type: str):
		self.repair_done.emit(clean_type)

	def clear_right_side(self):
		page = self.current_page
		if page is not None:
			# отложенные значения общих настроек записываем до удаления страницы
			if isinstance(page, GeneralSettings):
				page.flush()
			self.right_lay.removeWidget(page)
			page.deleteLater()
		self.current_page = None

	def left_menu_click(self, *args):
		new_idx = self.left_menu.currentRow()
		if new_idx == self.current_idx:
			return

		self._switch_page(new_idx)

	def _switch_page(self, idx: int):
		self.clear_right_side()

		self.left_menu.blockSignals(True)
		self.left_menu.setCurrentRow(idx)
		self.left_menu.blockSignals(False)

		self.current_idx = idx
		self.init_right_side()

	def _on_catalogs_reordered(self):
		# порядок Mf.items уже записан: перестраиваем меню каталогов, сохраняя выбранную строку
		self.left_menu.blockSignals(True)
		self._build_left_menu()
		self.left_menu.setCurrentRow(self.current_idx)
		self.left_menu.blockSignals(False)

		self.catalogs_reordered.emit()

	def closeEvent(self, event):
		if isinstance(self.current_page, GeneralSettings):
			self.current_page.flush()
		self.closed.emit()
		super().closeEvent(event)

	def keyPressEvent(self, a0):
		if a0.key() == Qt.Key.Key_Escape:
			self.close()
		return super().keyPressEvent(a0)