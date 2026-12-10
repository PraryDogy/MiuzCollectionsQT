import json
import os
import shutil
import subprocess
import sys
import zipfile
from functools import partial
from pathlib import Path

import sqlalchemy
from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QContextMenuEvent, QIcon, QImage, QPixmap
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QGridLayout,
							 QHBoxLayout, QLineEdit, QSizePolicy, QSpacerItem,
							 QSplitter, QVBoxLayout)

from cfg import JsonData, Static, Themes
from system.database import DB_SCHEMA_VERSION, METADATA, Dbase, Dirs, Thumbs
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
							LightHoverGroupBox, MfPathWidget,
							SaveChangesWidget, TitleWidget, TransparentFrame,
							TransparentLabel, TransparentWidget, UListWidget,
							UListWidgetItem, UMainWindow, UMenu, UPushButton,
							USep, USpinBox, PleaseWaitWin)
from .win_mf_edit import EditMfAliasWin, NewMfWin


def restart_app():
	ProcessWorker.stop_all()
	os.execl(sys.executable, sys.executable, *sys.argv)
	QApplication.exit(0)


def show_files_cmd(*args):
	try:
		subprocess.Popen(["open", Static.APP_DATA_DIR])
	except Exception as e:
		print(e)


class CancelChangesWin(ConfirmWin):
	def __init__(self, text):
		super().__init__(text, "red", "yellow")
		self.confirm_btn.setText(Lng.do_not_save)
		self.cancel_btn.setText(Lng.keep_editing)


class RowArrowWidget(TransparentFrame):
	clicked = pyqtSignal()

	def __init__(
		self,
		text: str,
		icon: Path | str,
		right_widget: TransparentWidget | None = None,
		arrow: bool = True,
		hoverable: bool = True,
		margins: tuple[int, int, int, int] = (5, 8, 5, 8),
		height: int | None = None,
	):
		super().__init__()
		self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
		self.setProperty("hovered", "false")
		self._hoverable = hoverable
		self._clickable = arrow or right_widget is None  # строка с правым виджетом не кликабельна

		layout = QHBoxLayout(self)
		layout.setContentsMargins(*margins)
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

		if height is not None:
			self.setFixedHeight(height)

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


class RebootableSettings(LightGroupBox):
	changed = pyqtSignal()

	SPIN_MAX = 60
	SPIN_MIN = 0

	def __init__(self):
		super().__init__()

		self.lng_index = JsonData.lng_index
		self.scanner_minutes = JsonData.scaner_minutes
		self.show_root_folder = JsonData.root_folder_name

		self.rus_flag_icon = QIcon(str(Static.COLOR_ICONS / "rus_flag.svg"))
		self.eng_flag_icon = QIcon(str(Static.COLOR_ICONS / "eng_flag.svg"))

		main_layout = QVBoxLayout(self)
		main_layout.setContentsMargins(8, 5, 8, 5)
		main_layout.setSpacing(5)

		self._create_language_widget(main_layout)
		main_layout.addWidget(USep())

		self._create_scanner_widget(main_layout)
		main_layout.addWidget(USep())

		self._create_root_folder_widget(main_layout)

		# Регистрируем окно один раз
		Lng._register_callback(self.update_langs)

	def _create_language_widget(self, layout):
		self.lng_btn = UPushButton("")
		self.lng_btn.setIconSize(QSize(17, 17))
		self.lng_btn.setFixedWidth(50)

		self.lng_row = RowArrowWidget(
			Lng.language_max,
			Static.COLOR_ICONS / "language.svg",
			right_widget=self.lng_btn,
			arrow=False,
			hoverable=False,
			margins=(5, 0, 5, 0),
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
		self._update_language_checked()

	def _create_scanner_widget(self, layout):
		self.spin = USpinBox(self)
		self.spin.setContextMenuPolicy(
			Qt.ContextMenuPolicy.NoContextMenu
		)
		self.spin.setRange(self.SPIN_MIN, self.SPIN_MAX)
		self.spin.findChild(QLineEdit).setTextMargins(3, 0, 3, 0)
		self.spin.setSuffix(f" {Lng.minutes}")
		self.spin.setValue(self.scanner_minutes)
		self.spin.valueChanged.connect(self.change_scan_time)

		self.scanner_row = RowArrowWidget(
			Lng.search_interval,
			Static.COLOR_ICONS / "clock.svg",
			right_widget=self.spin,
			arrow=False,
			hoverable=False,
			margins=(5, 0, 5, 0),
		)

		layout.addWidget(self.scanner_row)

	def _create_root_folder_widget(self, layout):
		self.shot_roow_btn = UPushButton("")
		self.shot_roow_btn.setFixedWidth(60)

		menu = UMenu(parent=self)
		self.root_folder_actions = []

		options = (
			(Lng.show, True),
			(Lng.not_show, False),
		)

		for title, value in options:
			action = QAction(title, menu)
			action.triggered.connect(
				lambda checked=False, v=value: self._toggle_root_folder(v)
			)

			menu.addAction(action)
			self.root_folder_actions.append(action)

		self.shot_roow_btn.setMenu(menu)

		self.root_folder_row = RowArrowWidget(
			Lng.advanced_info,
			Static.COLOR_ICONS / "base_folder.svg",
			right_widget=self.shot_roow_btn,
			arrow=False,
			hoverable=False,
			margins=(5, 0, 5, 0),
		)

		layout.addWidget(self.root_folder_row)


		self.set_root_btn_text()

	def set_root_btn_text(self):
		if JsonData.root_folder_name:
			self.shot_roow_btn.setText(Lng.show)
		else:
			self.shot_roow_btn.setText(Lng.not_show)

	def update_langs(self):
		# Подписи
		self.lng_row.text_widget.setText(Lng.language_max)
		self.scanner_row.text_widget.setText(Lng.search_interval)
		self.root_folder_row.text_widget.setText(Lng.advanced_info)
		self.set_root_btn_text()

		# SpinBox
		self.spin.setSuffix(f" {Lng.minutes}")

		# Меню языков
		for action, text in zip(
			self.lang_actions,
			(Lng.lng_menu_rus, Lng.lng_menu_eng)
		):
			action.setText(text)

		# Меню корневой папки
		for action, text in zip(
			self.root_folder_actions,
			(Lng.show, Lng.not_show)
		):
			action.setText(text)

		self.lng_index = Lng.CURRENT_LNG_INDEX

		self._update_language_icon()
		self._update_language_checked()

	def set_language(self, index):
		if self.lng_index == index:
			return

		JsonData.lng_index = index
		Lng.init_lang(index)

	def _update_language_icon(self):
		icon = (
			self.rus_flag_icon
			if self.lng_index == 0
			else self.eng_flag_icon
		)
		self.lng_btn.setIcon(icon)

	def _update_language_checked(self):
		pass

	def _toggle_root_folder(self, value: bool):
		self.show_root_folder = value
		JsonData.root_folder_name = value
		self.set_root_btn_text()

	def change_scan_time(self, value: int):
		if value == self.SPIN_MAX:
			self.spin.blockSignals(True)
			self.spin.setValue(self.SPIN_MIN + 1)
			self.spin.blockSignals(False)
			value = self.SPIN_MIN

		elif value == self.SPIN_MIN:
			self.spin.blockSignals(True)
			self.spin.setValue(self.SPIN_MAX - 1)
			self.spin.blockSignals(False)
			value = self.SPIN_MAX

		self.scanner_minutes = value
		self.changed.emit()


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
			title_svg=Static.COLOR_ICONS / "hdd.svg",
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

		for col, text in enumerate((Lng.folder, Lng.file_size, Lng.images)):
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
	ROW_HEIGHT = 30   # совпадает с height у UListWidget::item в QSS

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
			descr=Lng.catalog_sort_descr,
			title_svg=Static.COLOR_ICONS / "sort_folder.svg",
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
			self.list_widget.addItem(item)

			item.setIcon(QIcon(str(Static.COLOR_ICONS / "image_folder.svg")))

		self.list_widget.setCurrentRow(0)

	def _current_aliases(self) -> list[str]:
		return [
			self.list_widget.item(i).data(Qt.ItemDataRole.UserRole)
			for i in range(self.list_widget.count())
		]

	def _sort_alphabetically(self):
		self._fill_list(sorted(self._current_aliases(), key=str.lower))

	def _save(self):
		new_order = self._current_aliases()
		by_alias = {mf.mf_alias: mf for mf in Mf.items}
		Mf.items[:] = [by_alias[alias] for alias in new_order if alias in by_alias]
		Mf.write_json_data()

		self.order_saved.emit()
		self.close()

		self.allert = AllertWin(Lng.changes_saved, "blue", "green")
		self.allert.ok_clicked.connect(self.allert.deleteLater)
		self.allert.center_to_parent(self.window())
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

		self.storage_row = RowArrowWidget(Lng.data_storage_title, Static.COLOR_ICONS / "hdd.svg")
		self.storage_row.clicked.connect(self.show_sizes_win)
		main_layout.addWidget(self.storage_row)

		main_layout.addWidget(USep())

		self.order_row = RowArrowWidget(Lng.catalog_sort, Static.COLOR_ICONS / "sort_folder.svg")
		self.order_row.clicked.connect(self.show_order_win)
		main_layout.addWidget(self.order_row)

		main_layout.addWidget(USep())

		self.finder_row = RowArrowWidget(Lng.show_system_files, Static.COLOR_ICONS / "finder.svg")
		self.finder_row.clicked.connect(show_files_cmd)
		main_layout.addWidget(self.finder_row)

		main_layout.addWidget(USep())

		self.erase_row = RowArrowWidget(Lng.erase_data, Static.COLOR_ICONS / "red_trash.svg")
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
		self.confirm.confirm_btn.setText(Lng.erase_data)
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
		self.erase_row.text_widget.setText(Lng.erase_data)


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
            gray("day_night.svg"),
            arrow=False,
            hoverable=False,
            margins=(5, 5, 5, 5),
        )
        register(self.title_wid.left_icon, "day_night.svg")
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


class GeneralSettings(DarkGroupBox):
	changed = pyqtSignal()
	restart_scaner = pyqtSignal()
	catalogs_reordered = pyqtSignal()
	saved = pyqtSignal()

	def __init__(self):
		super().__init__()

		v_lay = QVBoxLayout(self)
		v_lay.setSpacing(10)
		v_lay.setContentsMargins(10, 10, 10, 10)

		self.title_wid = TitleWidget(title=Lng.general_settings, sep=False)
		self.title_wid.set_margins(2, 0, 2, 0)
		v_lay.addWidget(self.title_wid)

		self.rebootable_settings = RebootableSettings()
		self.rebootable_settings.changed.connect(self.changed.emit)
		v_lay.addWidget(self.rebootable_settings)

		non_rebootable = NonRebootableSettings()
		non_rebootable.catalog_order_changed.connect(self.catalogs_reordered.emit)
		v_lay.addWidget(non_rebootable)

		self.themes = ThemesWidget()
		v_lay.addWidget(self.themes)

		v_lay.addWidget(AboutWid())

		self.ensurePolished()
		Lng._register_callback(self.update_langs)

	def update_langs(self):
		self.title_wid.set_text(Lng.general_settings)

	def save_changes(self):
		new_lng = self.rebootable_settings.lng_index
		new_scaner = self.rebootable_settings.scanner_minutes
		new_theme = self.themes.selected_theme
		new_root = self.rebootable_settings.show_root_folder

		# 1. Сменился язык: подтверждение, запись, перезапуск приложения
		if new_lng != JsonData.lng_index:
			self.confirm = ConfirmWin(Lng.app_will_restarted, "blue", "blue")
			self.confirm.ok_clicked.connect(
				partial(self._save_with_restart, new_lng, new_scaner, new_theme, new_root)
			)
			self.confirm.center_to_parent(self.window())
			self.confirm.show()
			return

		# 2. Язык не менялся: сохраняем всё сразу
		scaner_changed = new_scaner != JsonData.scaner_minutes
		root_changed = new_root != JsonData.root_folder_name
		self._write_json(new_scaner, new_theme, new_root)

		if scaner_changed:
			self.restart_scaner.emit()

			self.allert = AllertWin(Lng.settings_saved, "blue", "green")
			self.allert.center_to_parent(self.window())
			self.allert.show()

		self.saved.emit()

	@staticmethod
	def _save_with_restart(lng_index: int, scaner: int, theme, root: bool):
		JsonData.lng_index = lng_index
		JsonData.scaner_minutes = scaner
		JsonData.theme = theme
		JsonData.root_folder_name = root
		JsonData.write_json_data()
		restart_app()

	@staticmethod
	def _write_json(scaner: int, theme, root: bool):
		JsonData.scaner_minutes = scaner
		JsonData.theme = theme
		JsonData.root_folder_name = root
		JsonData.write_json_data()


class MfRepairGroup(LightHoverGroupBox):

	# WIDTH = 330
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

		btn_wrapper = TransparentWidget()
		self.central_layout.addWidget(btn_wrapper)
		btn_wrapper_lay = QHBoxLayout(btn_wrapper)
		btn_wrapper_lay.setContentsMargins(0, 0, 0, 0)
		btn_wrapper_lay.setSpacing(5)

		btn_wrapper_lay.addStretch()

		self.central_layout.setSpacing(5)

		close_wrapper = TransparentWidget()
		close_layout = QHBoxLayout(close_wrapper)
		close_layout.setContentsMargins(0, 0, 0, 0)
		close_layout.setSpacing(0)

		# close_layout.addStretch(1)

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
			Lng.remove_folder,
			Lng.catalog_delete_warning,
			Static.COLOR_ICONS / "red_trash.svg",
		)


class IgnoreListWin(UMainWindow):
	ok_clicked = pyqtSignal(list)

	def __init__(self, mf: Mf, parent=None):
		super().__init__(parent)
		self.set_always_on_top()
		self.set_close_only()
		self.setWindowTitle(Lng.ignore_list)

		self.mf = mf
		# черновик: все изменения окна касаются только него
		self.draft_stop_list = list(self.mf.mf_stop_list)
		self.has_unsaved = False
		self.discard_win = None

		self.group_box = DarkGroupBox()
		self.group_lay = QVBoxLayout(self.group_box)
		self.group_lay.setContentsMargins(10, 5, 10, 10)
		self.group_lay.setSpacing(10)

		self.title_widget = TitleWidget(
			Lng.ignore_list,
			Lng.ignore_list_descr_short,
			Static.COLOR_ICONS / "stop.svg",
			sep=False
		)
		self.title_widget.set_margins(5, 0, 5, 0)
		self.group_lay.addWidget(self.title_widget)

		self.v_list_widget = UListWidget()
		self.v_list_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
		self.v_list_widget.customContextMenuRequested.connect(self._show_item_menu)
		self.group_lay.addWidget(self.v_list_widget)
		self.v_list_widget.installEventFilter(self)

		# заглушка живёт внутри списка и центрируется в его области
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

		remove_btn = UPushButton(Lng.delete)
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
		"""Перерисовывает список по черновику; при пустом списке показывает заглушку поверх него."""
		self.v_list_widget.clear()
		for path in self.draft_stop_list:
			p = self.mf.create_abs_path(path)
			item = UListWidgetItem(parent=self.v_list_widget, text=p)
			item.setToolTip(p)
			self.v_list_widget.addItem(item)

			item.rel_path = path

		self.empty_lbl.setVisible(not self.draft_stop_list)
		self._place_empty_lbl()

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
		"""Черновое удаление: меняет только draft, в основной список не пишет."""
		if path not in self.draft_stop_list:
			return
		self.draft_stop_list.remove(path)
		self.has_unsaved = True
		self._refresh_list()

	def save_changes(self):
		if self.has_unsaved:
			stop_list = list(self.draft_stop_list)
			# сбрасываем флаги до эмита, чтобы окно не спрашивало о несохранённом
			self.has_unsaved = False
			self.ok_clicked.emit(stop_list)
		self.hide()
		self.deleteLater()

	def _try_close(self):
		if self.has_unsaved:
			self._ask_discard()
			return
		self.deleteLater()

	def _ask_discard(self):
		self.confirm = CancelChangesWin(Lng.unsaved_changes_confirm)
		self.confirm.ok_clicked.connect(self._on_discard_confirmed)
		self.discard_win = self.confirm  # держим ссылку, чтобы окно не удалилось
		self.confirm.center_to_parent(self)
		self.confirm.show()

	def _on_discard_confirmed(self):
		self.has_unsaved = False
		self.deleteLater()

	def closeEvent(self, a0):
		if self.has_unsaved:
			a0.ignore()
			self._ask_discard()
			return
		return super().closeEvent(a0)

	def keyPressEvent(self, a0):
		if a0.key() == Qt.Key.Key_Escape:
			self._try_close()
			return
		return super().keyPressEvent(a0)


class MfStopListWidget(LightHoverGroupBox):
	applied = pyqtSignal()   # список применён и записан, сканер нужно перезапустить

	def __init__(self, mf: Mf):
		super().__init__()
		self.mf = mf
		self.draft_stop_list = list(self.mf.mf_stop_list)
		self.ignore_win = None
		self.alert = None

		self.setCursor(Qt.CursorShape.PointingHandCursor)
		self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)

		main_lay = QHBoxLayout(self)
		main_lay.setContentsMargins(10, 5, 10, 5)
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
		self.draft_stop_list = list(stop_list)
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
	applied = pyqtSignal()

	def __init__(self, mf: Mf):
		super().__init__(
			title=Lng.export_catalog,
			description=Lng.export_descr,
			icon=Static.COLOR_ICONS / "diskette.svg"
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


class MfSettings(DarkGroupBox):
	changed = pyqtSignal()
	mf_removed = pyqtSignal()
	repair_done = pyqtSignal(str)   # clean_type: "simple_repair" или "full_repair"
	restart_scaner = pyqtSignal()   # папка изменена, сканер нужно перезапустить
	saved = pyqtSignal()            # изменения записаны, WinSettings может закрыться
	renamed = pyqtSignal(str)

	def __init__(self, mf: Mf):
		super().__init__()

		self.mf = mf

		main_lay = QVBoxLayout(self)
		main_lay.setContentsMargins(10, 10, 10, 15)
		main_lay.setSpacing(10)
		self.main_lay = main_lay

		title_wrapper = TransparentWidget()
		self.main_lay.addWidget(title_wrapper)
		title_lay = QHBoxLayout(title_wrapper)
		title_lay.setContentsMargins(2, 0, 2, 0)
		title_lay.setSpacing(10)

		self.title_mf = TransparentLabel(mf.mf_alias)
		self.title_mf.set_style("regular", "big", "bold")
		self.title_mf.set_elide(True, ignore_width=False)
		title_lay.addWidget(self.title_mf)

		title_lay.addStretch()

		renamer = UPushButton(Lng.rename)
		renamer.setIcon(QIcon(str(gray("text_edit.svg"))))
		renamer.clicked.connect(self.open_edit_mf_alias)
		title_lay.addWidget(renamer)

		self.path_widget = MfPathWidget(mf=self.mf)
		main_lay.addWidget(self.path_widget)

		self.mf_stop_list = MfStopListWidget(self.mf)
		self.mf_stop_list.applied.connect(self.restart_scaner.emit)
		main_lay.addWidget(self.mf_stop_list)

		self.repair_widget = MfRepairWidget()
		self.repair_widget.clicked.connect(self.open_repair_win)
		main_lay.addWidget(self.repair_widget)

		self.export_widget = ExportMf(self.mf)
		main_lay.addWidget(self.export_widget)

		if len(Mf.items) > 1:
			self.remove_folder = MfRemoveWidget()
			self.remove_folder.clicked.connect(self.remove_mf)
			main_lay.addWidget(self.remove_folder)

		self._initial_path = self.mf.mf_path
		self.path_widget.changed.connect(self._on_fields_changed)

		self.ensurePolished()

	def open_edit_mf_alias(self, e):
		self.edit_mf_alias = EditMfAliasWin(self.mf.mf_alias)
		self.edit_mf_alias.saved.connect(self.title_mf.setText)
		self.edit_mf_alias.saved.connect(self.renamed.emit)
		self.edit_mf_alias.center_to_parent(self.window())
		self.edit_mf_alias.show()

	def has_changes(self) -> bool:
		return self.path_widget.draft_mf_path != self._initial_path

	def _on_fields_changed(self):
		self.changed.emit()

	def save_changes(self):
		if not self.path_widget.validate_and_show_win():
			self.allert = AllertWin(Lng.select_catalog_path, "blue", "yellow")
			self.allert.ok_clicked.connect(self.allert.deleteLater)
			self.allert.center_to_parent(self.window())
			self.allert.show()
			return

		new_path = self.path_widget.draft_mf_path

		if new_path != self.mf.mf_path:
			self.confirm = ConfirmWin(Lng.make_sure_path, "blue", "yellow")
			self.confirm.svg_widget.load(str(Static.COLOR_ICONS / "red_warning.svg"))
			self.confirm.ok_clicked.connect(partial(self._apply_path, self.mf, new_path))
			self.confirm.center_to_parent(self.window())
			self.confirm.show()
		else:
			self.saved.emit()

	def _apply_path(self, mf: Mf, new_path: str):
		# страница могла быть удалена, пока открыто подтверждение
		if sip.isdeleted(self):
			return

		mf.old_mf_path = mf.mf_path
		mf.mf_path = new_path
		Mf.write_json_data()

		self.restart_scaner.emit()
		self.saved.emit()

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

		# ремонт без окна ожидания, как раньше
		self.reset_task = MfCleaner(self.mf, clean_type)
		self.reset_task.sigs.finished_.connect(
			lambda ok: self._on_cleaner_finished(ok, clean_type)
		)
		UThreadPool.start(self.reset_task)

	def _start_cleaner_with_progress(self, clean_type: str):
		self._cleaner_pid = getattr(self, "_cleaner_pid", 0) + 1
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


class MfOrderPage(DarkGroupBox):
	order_changed = pyqtSignal()
	DEBOUNCE_MS = 1000

	def __init__(self):
		super().__init__()

		main_lay = QVBoxLayout(self)
		main_lay.setContentsMargins(10, 10, 10, 10)
		main_lay.setSpacing(10)

		title = TitleWidget(
			title=Lng.catalog_sort,
			descr=Lng.catalog_sort_descr,
			sep=False
		)
		title.set_margins(5, 0, 5, 0)
		main_lay.addWidget(title)

		self.list_widget = UListWidget()
		self.list_widget.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
		self.list_widget.setDragEnabled(True)
		self.list_widget.setAcceptDrops(True)
		self.list_widget.setDropIndicatorShown(True)
		self.list_widget.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
		self.list_widget.setDefaultDropAction(Qt.DropAction.MoveAction)
		self.list_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
		main_lay.addWidget(self.list_widget)

		# в данные строки кладём alias, по нему потом восстанавливаем порядок Mf
		for mf in Mf.items:
			item = UListWidgetItem(parent=self.list_widget, text=mf.mf_alias)
			item.setData(Qt.ItemDataRole.UserRole, mf.mf_alias)
			self.list_widget.addItem(item)

		self._timer = QTimer(self)
		self._timer.setSingleShot(True)
		self._timer.timeout.connect(self._commit)

		# при перетаскивании Qt может испустить любой из этих сигналов, debounce схлопывает их
		model = self.list_widget.model()
		model.rowsMoved.connect(self._schedule)
		model.rowsInserted.connect(self._schedule)
		model.rowsRemoved.connect(self._schedule)

		self.list_widget.setCurrentRow(0)

		self.ensurePolished()

	def _schedule(self, *args):
		self._timer.start(self.DEBOUNCE_MS)

	def flush(self):
		"""Записывает отложенное изменение немедленно (при уходе со страницы или закрытии)."""
		if not self._timer.isActive():
			return
		self._timer.stop()
		self._commit()

	def _commit(self):
		new_order = [
			self.list_widget.item(i).data(Qt.ItemDataRole.UserRole)
			for i in range(self.list_widget.count())
		]
		current_order = [mf.mf_alias for mf in Mf.items]
		if new_order == current_order:
			return

		by_alias = {mf.mf_alias: mf for mf in Mf.items}
		Mf.items[:] = [by_alias[alias] for alias in new_order if alias in by_alias]
		Mf.write_json_data()
		self.order_changed.emit()


class WinSettings(UMainWindow):
	closed = pyqtSignal()
	mf_removed = pyqtSignal()
	repair_done = pyqtSignal(str)
	restart_scaner = pyqtSignal()
	mf_created = pyqtSignal(object)
	catalogs_reordered = pyqtSignal()   # главному окну: порядок каталогов изменён
	mf_renamed = pyqtSignal(str)
	load_st_grid = pyqtSignal()
	WIDTH = 700

	def __init__(self):
		super().__init__()

		self.set_always_on_top()
		self.set_close_only()
		self.setWindowTitle(Lng.settings)
		self.setFixedWidth(self.WIDTH)

		self.current_page = None
		self.current_idx = 0
		self.pending_idx = None
		self.has_unsaved = False
		self.discard_win = None

		self.splitter = QSplitter()
		self.splitter.setHandleWidth(15)
		self.splitter.setOrientation(Qt.Orientation.Horizontal)
		self.central_layout.addWidget(self.splitter)

		self.central_layout.addSpacing(10)
		# Единственная кнопка сохранения: футер окна
		self.save_widget = SaveChangesWidget()
		self.save_widget.save_clicked.connect(self.save_settings_cmd)
		self.save_widget.cancel_clicked.connect(self.close)
		self.central_layout.addWidget(self.save_widget)

		self.new_catalog_btn = UPushButton(Lng.new_catalog)
		self.new_catalog_btn.setIcon(QIcon(str(gray("crest.svg"))))
		self.new_catalog_btn.setIconSize(QSize(10, 10))
		self.new_catalog_btn.clicked.connect(self.open_new_catalog_win)
		self.save_widget.add_left_button(self.new_catalog_btn)
		register(self.new_catalog_btn, "crest.svg")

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

		self.adjustSize()
		self.setFixedHeight(self.height() + 30)
		Lng._register_callback(self.update_langs)

	def update_langs(self):
		self.left_menu.item(0).setText(Lng.general_settings)
		self.setWindowTitle(Lng.settings)
		self.new_catalog_btn.setText(Lng.new_catalog)

		self.save_widget.cancel_button.setText(Lng.close)
		self.save_widget.save_button.setText(Lng.save_changes_text)

	def import_finished(self, mf: Mf):
		self._build_left_menu()
		self._on_new_mf_created(mf)

	def _build_left_menu(self):
		self.left_menu.clear()

		self.main_settings_item = UListWidgetItem(parent=self.left_menu, text=Lng.general)
		self.main_settings_item.setIcon(QIcon(str(gray("settings 1.svg"))))
		self.main_settings_item.setData(Qt.ItemDataRole.UserRole, None)
		self.left_menu.addItem(self.main_settings_item)
		register(self.main_settings_item, "settings 1.svg")

		for mf in Mf.items:
			item = UListWidgetItem(self.left_menu, text=mf.mf_alias)
			item.setIcon(QIcon(str(Static.COLOR_ICONS / "image_folder.svg")))
			item.setData(Qt.ItemDataRole.UserRole, mf)
			self.left_menu.addItem(item)

	def open_new_catalog_win(self):
		self.new_catalog_win = NewMfWin()
		self.new_catalog_win.created.connect(self._on_new_mf_created)
		self.new_catalog_win.center_to_parent(self)
		self.new_catalog_win.show()

	def _on_new_mf_created(self, mf: Mf):
		# правки текущей страницы не относятся к новому каталогу
		self.has_unsaved = False
		self.save_widget.hide_warning()

		self._build_left_menu()
		row = self.left_menu.count() - 1
		self.left_menu.setCurrentRow(row)
		self._switch_page(row)

		self.allert = AllertWin(
			Lng.mf_created.format(mf_alias=mf.mf_alias),
			"blue",
			"green"
		)
		self.allert.center_to_parent(self)
		QTimer.singleShot(500, self.allert.show)

		self.mf_created.emit(mf)

	def _on_mf_removed(self, mf: Mf):
		self.has_unsaved = False
		self.save_widget.hide_warning()

		self._build_left_menu()
		row = 2 if self.left_menu.count() > 2 else 0
		self.left_menu.setCurrentRow(row)
		self._switch_page(row)

		self.allert = AllertWin(
			Lng.catalog_removed.format(mf_alias=mf.mf_alias),
			"blue",
			"green"
		)
		self.allert.center_to_parent(self)
		self.allert.show()

		self.mf_removed.emit()

	def init_right_side(self):
		item = self.left_menu.currentItem()
		data = item.data(Qt.ItemDataRole.UserRole)

		if data is None:
			r_wid = GeneralSettings()
			r_wid.restart_scaner.connect(self.restart_scaner.emit)
			r_wid.catalogs_reordered.connect(self._on_catalogs_reordered)
			r_wid.saved.connect(self._on_page_saved)
		else:
			r_wid = MfSettings(data)
			r_wid.mf_removed.connect(lambda: self._on_mf_removed(data))
			r_wid.repair_done.connect(self._on_repair_done)
			r_wid.restart_scaner.connect(self.restart_scaner.emit)
			r_wid.renamed.connect(self.on_mf_renamed)
			r_wid.saved.connect(self._on_page_saved)

		r_wid.changed.connect(self._on_page_changed)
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

	def _on_order_changed(self):
		# порядок в Mf.items уже записан: перестраиваем меню и сообщаем главному окну
		self.left_menu.blockSignals(True)
		self._build_left_menu()
		self.left_menu.setCurrentRow(1)
		self.current_idx = 1
		self.left_menu.blockSignals(False)

		self.catalogs_reordered.emit()

	def _flush_page(self):
		# отложенная запись сортировки не должна потеряться при уходе со страницы
		if isinstance(self.current_page, MfOrderPage):
			self.current_page.flush()

	def _on_repair_done(self, clean_type: str):
		self.repair_done.emit(clean_type)

	def _on_page_changed(self):
		self.has_unsaved = True
		self.save_widget.show_warning()

	def _on_page_saved(self):
		# сохранение уже записано, поэтому сбрасываем флаг до close(), иначе он снова спросит
		self.has_unsaved = False
		self.save_widget.hide_warning()
		# self.close()

	def clear_right_side(self):
		wids = (GeneralSettings, MfSettings)
		right_wid = self.right_wid.findChild(wids)
		if right_wid is not None:
			right_wid.deleteLater()
		self.current_page = None

	def left_menu_click(self, *args):
		new_idx = self.left_menu.currentRow()
		if new_idx == self.current_idx:
			return

		if self.has_unsaved:
			self.pending_idx = new_idx
			self._ask_discard_for_switch()
			return

		self._switch_page(new_idx)

	def _switch_page(self, idx: int):
		self.clear_right_side()
		self.has_unsaved = False
		self.save_widget.hide_warning()
		self.left_menu.blockSignals(True)
		self.left_menu.setCurrentRow(idx)
		self.left_menu.blockSignals(False)
		self.current_idx = idx
		self.init_right_side()

	def _restore_selection(self):
		# Возвращаем выделение на открытую страницу без повторного вызова left_menu_click
		self.left_menu.blockSignals(True)
		self.left_menu.setCurrentRow(self.current_idx)
		self.left_menu.blockSignals(False)

	def _ask_discard_for_switch(self):
		win = self._create_unsaved_window()
		win.ok_clicked.connect(self._on_switch_confirmed)
		win.cancel_clicked.connect(self._on_switch_cancelled)
		self._show_unsaved_window(win)

	def _ask_discard_for_close(self):
		win = self._create_unsaved_window()
		win.ok_clicked.connect(self._on_close_confirmed)
		self._show_unsaved_window(win)

	def _create_unsaved_window(self) -> ConfirmWin:
		self.confirm = CancelChangesWin(Lng.unsaved_changes_confirm)
		return self.confirm

	def _show_unsaved_window(self, win: ConfirmWin):
		win.center_to_parent(self)
		win.show()
		self.discard_win = win  # держим ссылку, чтобы окно не удалилось

	def _on_switch_confirmed(self):
		self.has_unsaved = False
		self._switch_page(self.pending_idx)

	def _on_switch_cancelled(self):
		self._restore_selection()

	def _on_close_confirmed(self):
		self.has_unsaved = False
		self.close()

	def _on_catalogs_reordered(self):
		# порядок Mf.items уже записан: перестраиваем меню каталогов, сохраняя выбранную строку
		self.left_menu.blockSignals(True)
		self._build_left_menu()
		self.left_menu.setCurrentRow(self.current_idx)
		self.left_menu.blockSignals(False)

		self.catalogs_reordered.emit()

	def save_settings_cmd(self):
		if not self.has_unsaved:
			self.deleteLater()
			return
		if self.current_page is not None:
			self.current_page.save_changes()

	def close(self) -> bool:
		if self.has_unsaved:
			self._ask_discard_for_close()
			return False
		return super().close()

	def deleteLater(self):
		self._flush_page()
		if self.has_unsaved:
			self._ask_discard_for_close()
			return
		self.closed.emit()
		return super().deleteLater()

	def closeEvent(self, a0):
		self._flush_page()
		if self.has_unsaved:
			a0.ignore()
			self._ask_discard_for_close()
			return
		self.closed.emit()
		return super().closeEvent(a0)

	def keyPressEvent(self, a0):
		if a0.key() == Qt.Key.Key_Escape:
			self.close()
			return
		return super().keyPressEvent(a0)