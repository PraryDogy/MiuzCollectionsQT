import os
import shutil
import subprocess
import sys
from functools import partial
from pathlib import Path

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QContextMenuEvent, QIcon, QImage, QPixmap
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (QApplication, QHBoxLayout, QLineEdit, QSizePolicy,
                             QSpacerItem, QSplitter, QTableWidgetItem,
                             QVBoxLayout)

from cfg import JsonData, Static, Themes
from system.items import Mf
from system.lang import Lng
from system.multiprocess import ProcessWorker
from system.runnable import (HashDirSize, HashDirSizeItem, MfCleaner,
                             UThreadPool)
from system.themes import ThemeChanger
from system.utils import Utils

from ._base_widgets import (ActiveButton, AllertWin, ConfirmWin, DarkGroupBox,
                            LightGroupBox, LightHoverGroupBox, ULineEdit,
                            MfPathWidget, RowArrowWidget, TagWidget,
                            TitleWidget, TransparentLabel, TransparentWidget,
                            UListWidget, UListWidgetItem, UMainWindow, UMenu,
                            UPushButton, ArrowActionWidget, USep, USpinBox,
                            UTableWidget)


def restart_app():
	ProcessWorker.stop_all()
	os.execl(sys.executable, sys.executable, *sys.argv)
	QApplication.exit(0)


class CancelChangesWin(ConfirmWin):
	def __init__(self, text):
		super().__init__(text, "red", "yellow")
		self.confirm_btn.setText(Lng.do_not_save)
		self.cancel_btn.setText(Lng.keep_editing)


class SaveRowWidget(TransparentWidget):
	save_clicked = pyqtSignal()
	cancel_clicked = pyqtSignal()
	new_catalog_clicked = pyqtSignal()

	def __init__(self):
		super().__init__()
		self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

		self.h_lay = QHBoxLayout(self)
		self.h_lay.setContentsMargins(0, 0, 0, 0)
		self.h_lay.setSpacing(5)

		self.h_lay.addStretch()

		self.attention_icon = TagWidget(Lng.unsaved_changes, Static.GRAY_ICONS / "attention.svg", max_text_width=210)
		self.attention_icon.set_qss_style(self.attention_icon.qss_yellow)
		self.h_lay.addWidget(self.attention_icon)

		self.h_lay.addSpacing(5)

		self.cancel_button = UPushButton(Lng.cancel)
		self.cancel_button.clicked.connect(self.cancel_clicked.emit)
		self.h_lay.addWidget(self.cancel_button)

		self.save_button = ActiveButton(Lng.save_changes_text)
		self.save_button.clicked.connect(self.save_clicked.emit)
		self.h_lay.addWidget(self.save_button)

		self.hide_warning()

	def show_warning(self):
		self.attention_icon.show()

	def hide_warning(self):
		self.attention_icon.hide()

	def add_left_button(self, widget: UPushButton):
		self.h_lay.insertWidget(0, widget)
		# self.h_lay.insertStretch(1)


class LangTimeWidget(LightGroupBox):
	def __init__(self, title=None, parent=None):
		super().__init__(title, parent)



class RebootableSettings(LightGroupBox):
	changed = pyqtSignal()
	lang_changed = pyqtSignal()
	SPIN_MAX = 60
	SPIN_MIN = 0

	def __init__(self):
		super().__init__()

		self.lng_index = JsonData.lng_index
		self.scanner_minutes = JsonData.scaner_minutes

		self.rus_flag_icon = QIcon(str(Static.COLOR_ICONS / "rus_flag.svg"))
		self.eng_flag_icon = QIcon(str(Static.COLOR_ICONS / "eng_flag.svg"))

		main_layout = QVBoxLayout(self)
		main_layout.setContentsMargins(10, 2, 5, 5)
		main_layout.setSpacing(5)

		self._create_language_widget(main_layout)
		main_layout.addWidget(USep())

		self._create_scanner_widget(main_layout)

	def _create_language_widget(self, layout):
		widget = RowArrowWidget(Lng.language_max)
		widget.set_left_icon(Static.COLOR_ICONS / "language.svg")

		self.lng_btn = UPushButton("")
		self.lng_btn.setIconSize(QSize(17, 17))
		self.lng_btn.setFixedWidth(50)

		menu = UMenu(parent=self)
		self.lang_actions = []

		languages = (
			(Lng.lng_menu_rus, self.rus_flag_icon, 0),
			(Lng.lng_menu_eng, self.eng_flag_icon, 1),
		)

		for title, icon, index in languages:
			action = QAction(title, menu)
			action.setIcon(icon)
			action.setIconVisibleInMenu(True)
			action.setCheckable(True)
			action.triggered.connect(
				lambda checked=False, i=index: self.set_language(i)
			)

			menu.addAction(action)
			self.lang_actions.append(action)

			if index == self.lng_index:
				action.setChecked(True)

		self.lng_btn.setMenu(menu)
		widget.replace_arrow_widget(self.lng_btn)

		layout.addWidget(widget)

		self._update_language_icon()
		self._update_language_checked()
		widget.setFixedHeight(self.lng_btn.height() + 4)

	def _create_scanner_widget(self, layout):
		widget = RowArrowWidget(Lng.search_interval)
		widget.set_left_icon(Static.COLOR_ICONS / "clock.svg")
		widget.setFixedHeight(widget.height() + 1)

		self.spin = USpinBox(self)
		self.spin.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
		self.spin.setRange(self.SPIN_MIN, self.SPIN_MAX)
		self.spin.findChild(QLineEdit).setTextMargins(3, 0, 3, 0)
		self.spin.setSuffix(f" {Lng.minutes}")
		self.spin.setValue(self.scanner_minutes)

		self.spin.valueChanged.connect(self.change_scan_time)

		widget.replace_arrow_widget(self.spin)
		layout.addWidget(widget)

	def set_language(self, index):
		if self.lng_index == index:
			return

		self.lng_index = index
		self._update_language_icon()
		self._update_language_checked()

		self.changed.emit()
		self.lang_changed.emit()

	def _update_language_icon(self):
		icon = self.rus_flag_icon if self.lng_index == 0 else self.eng_flag_icon
		self.lng_btn.setIcon(icon)

	def _update_language_checked(self):
		for i, action in enumerate(self.lang_actions):
			action.setChecked(i == self.lng_index)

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


class SizesWin(UMainWindow):
	def __init__(self, size_items: list[HashDirSizeItem], parent=None):
		super().__init__(parent)
		self.set_always_on_top()
		self.set_close_only()
		self.setWindowTitle(Lng.data_size)
		self.resize(500, 330)
		self.central_layout.setSpacing(10)

		total_size = Utils.get_f_size(sum(
			item.size for item in size_items
		))
		first_row = TransparentLabel(f"{Lng.data_size}: {total_size}")
		self.central_layout.addWidget(first_row)

		total = sum(item.total_images for item in size_items)
		sec_row = TransparentLabel(f"{Lng.images}: {total}")
		self.central_layout.addWidget(sec_row)

		headers = [
			Lng.folder,
			Lng.file_size,
			Lng.images
		]
		self.table = UTableWidget()
		self.table.horizontalHeader().setHighlightSections(False)
		self.table.setSortingEnabled(True)
		self.table.setColumnCount(len(headers))
		self.table.setHorizontalHeaderLabels(headers)
		self.table.setRowCount(len(size_items))
		self.table.verticalHeader().hide()
		self.table.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignVCenter)
		self.table.setSelectionBehavior(UTableWidget.SelectionBehavior.SelectRows)
		self.table.horizontalScrollBar().setDisabled(True)
		self.table.horizontalScrollBar().hide()

		name_width = self.width() // 2
		other_width = self.width() // 4
		self.table.setColumnWidth(0, name_width)
		self.table.setColumnWidth(1, other_width)
		self.table.setColumnWidth(2, other_width)

		self.central_layout.addWidget(self.table)

		self.populate_table(size_items)
		self.setFocus()

	def populate_table(self, size_items: list[HashDirSizeItem]):
		item_flags = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled
		v_center = Qt.AlignmentFlag.AlignVCenter

		for row, item in enumerate(size_items):
			folder_item = QTableWidgetItem(item.mf.mf_alias)
			folder_item.setFlags(
				Qt.ItemFlag.ItemIsSelectable|Qt.ItemFlag.ItemIsEnabled
			)
			folder_item.setTextAlignment(
				Qt.AlignmentFlag.AlignLeft | v_center
			)

			size_item = QTableWidgetItem(Utils.get_f_size(item.size))
			size_item.setFlags(item_flags)
			size_item.setTextAlignment(
				Qt.AlignmentFlag.AlignLeft | v_center
			)

			total_item = QTableWidgetItem(str(item.total_images))
			total_item.setFlags(item_flags)
			total_item.setTextAlignment(
				Qt.AlignmentFlag.AlignLeft | v_center
			)

			self.table.setItem(row, 0, folder_item)
			self.table.setItem(row, 1, size_item)
			self.table.setItem(row, 2, total_item)

	def keyPressEvent(self, a0):
		if a0.key() == Qt.Key.Key_Escape:
			self.deleteLater()
		return super().keyPressEvent(a0)


class NonRebootableSettings(LightGroupBox):
	def __init__(self):
		super().__init__()
		main_layout = QVBoxLayout(self)
		main_layout.setContentsMargins(10, 5, 5, 5)
		main_layout.setSpacing(5)

		self.size_items = {}

		data_size_wid = RowArrowWidget(Lng.statistic)
		data_size_wid.set_left_icon(Static.COLOR_ICONS / "hdd.svg")
		data_size_wid.clicked.connect(self.show_sizes_win)
		main_layout.addWidget(data_size_wid)

		main_layout.addWidget(USep())

		show_files_wid = RowArrowWidget(Lng.show_system_files)
		show_files_wid.set_left_icon(Static.COLOR_ICONS / "finder.svg")
		show_files_wid.clicked.connect(self.show_files_cmd)
		main_layout.addWidget(show_files_wid)

		self.get_sizes()

	def show_sizes_win(self, *args):
		self.sizes_win = SizesWin(self.size_items)
		self.sizes_win.center_to_parent(self.window())
		self.sizes_win.show()

	def get_sizes(self):
		def on_finish(items: list[HashDirSizeItem]):
			self.size_items = items
		self.hashdir_size = HashDirSize()
		self.hashdir_size.sigs.finished_.connect(on_finish)
		UThreadPool.start(self.hashdir_size)

	def show_files_cmd(self, *args):
		try:
			subprocess.Popen(["open", Static.APP_DATA_DIR])
		except Exception as e:
			print(e)


class ThemeBtn(TransparentWidget):
	clicked = pyqtSignal()

	def __init__(self, theme_name: str, svg_paths: list[Path]):
		super().__init__()
		self.theme_name = theme_name
		self.svg_1, self.svg_2 = svg_paths

		self.setFixedSize(70, 70)

		layout_ = QVBoxLayout(self)
		layout_.setContentsMargins(0, 0, 0, 0)
		layout_.setSpacing(5)

		self.svg_widget = QSvgWidget()
		self.svg_widget.setFixedSize(40, 40)
		layout_.addWidget(self.svg_widget, alignment=Qt.AlignmentFlag.AlignCenter)

		self.title_label = TransparentLabel(self.theme_name)
		layout_.addWidget(self.title_label, alignment=Qt.AlignmentFlag.AlignCenter)

		self.clear_selection()

	def select(self):
		self.svg_widget.load(str(self.svg_2))

	def clear_selection(self):
		self.svg_widget.load(str(self.svg_1))

	def mouseReleaseEvent(self, a0):
		if a0.button() == Qt.MouseButton.LeftButton:
			self.clicked.emit()
		return super().mouseReleaseEvent(a0)

	def enterEvent(self, event):
		self.setCursor(Qt.CursorShape.PointingHandCursor)
		return super().enterEvent(event)


class ThemesWidget(LightGroupBox):
	def __init__(self):
		super().__init__()
		main_lay = QVBoxLayout(self)
		main_lay.setContentsMargins(10, 5, 5, 5)
		main_lay.setSpacing(5)

		title_wid = RowArrowWidget(Lng.theme)
		title_wid.set_left_icon(Static.COLOR_ICONS / "theme.svg")
		title_wid.hide_arrow()
		main_lay.addWidget(title_wid)

		main_lay.addWidget(USep())
		main_lay.addSpacing(5)

		themes_wid = TransparentWidget()
		themes_layout = QHBoxLayout(themes_wid)
		themes_layout.setContentsMargins(0, 0, 0, 0)
		themes_layout.setSpacing(5)
		themes_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)
		main_lay.addWidget(themes_wid)

		themes_mappings = (
			(Themes.theme_auto, Lng.theme_auto,
				Static.COLOR_ICONS / "theme_auto_1.svg",
				Static.COLOR_ICONS / "theme_auto_2.svg"),
			(Themes.theme_light, Lng.theme_light,
				Static.COLOR_ICONS / "theme_light_1.svg",
				Static.COLOR_ICONS / "theme_light_2.svg"),
			(Themes.theme_dark, Lng.theme_dark,
				Static.COLOR_ICONS / "theme_dark_1.svg",
				Static.COLOR_ICONS / "theme_dark_2.svg"),
		)

		self.selected_theme = JsonData.theme
		self.theme_btns = []

		for theme_type, theme_name, svg_1, svg_2 in themes_mappings:
			btn = ThemeBtn(theme_name, (svg_1, svg_2))
			btn.clicked.connect(
				lambda t=theme_type, b=btn: self.on_btn_clicked(t, b)
			)
			themes_layout.addWidget(btn)
			self.theme_btns.append((theme_type, btn))

		self._refresh_selection()

	def _refresh_selection(self):
		for theme_type, btn in self.theme_btns:
			if theme_type == self.selected_theme:
				btn.select()
			else:
				btn.clear_selection()

	def on_btn_clicked(self, theme_type: str, btn: ThemeBtn):
		if theme_type == self.selected_theme:
			return
		self.selected_theme = theme_type
		self._refresh_selection()
		# Тема сразу сохраняется и применяется, без участия в несохранённых изменениях
		JsonData.theme = theme_type
		JsonData.write_json_data()
		ThemeChanger.init()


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


class ResetAllWidget(ArrowActionWidget):
	def __init__(self):
		super().__init__(
			Lng.erase_data,
			Lng.reset_all_description,
			Static.COLOR_ICONS / "red_trash.svg",
		)
		self.clicked.connect(self.erase_all_data)

	def erase_all_data(self, *args):

		def fin():
			self.hide()
			shutil.rmtree(Static.APP_DATA_DIR, ignore_errors=True)
			restart_app()

		self.confirm = ConfirmWin(Lng.erase_data, "red", "yellow")
		self.confirm.ok_clicked.connect(fin)
		self.confirm.center_to_parent(self.window())
		self.confirm.show()


class GeneralSettings(DarkGroupBox):
	changed = pyqtSignal()
	restart_scaner = pyqtSignal()
	saved = pyqtSignal()

	def __init__(self):
		super().__init__()

		v_lay = QVBoxLayout(self)
		v_lay.setSpacing(10)
		v_lay.setContentsMargins(10, 10, 10, 10)

		title = TitleWidget(title=Lng.general_settings, sep=False)
		title.set_margins(2, 0, 2, 0)
		v_lay.addWidget(title)

		self.rebootable_settings = RebootableSettings()
		self.rebootable_settings.changed.connect(self.changed.emit)
		v_lay.addWidget(self.rebootable_settings)

		self.reset_all_widget = ResetAllWidget()
		v_lay.addWidget(self.reset_all_widget)

		v_lay.addWidget(NonRebootableSettings())

		self.themes = ThemesWidget()
		v_lay.addWidget(self.themes)

		v_lay.addWidget(AboutWid())

		self.ensurePolished()

	def save_changes(self):
		new_lng = self.rebootable_settings.lng_index
		new_scaner = self.rebootable_settings.scanner_minutes
		new_theme = self.themes.selected_theme

		# 1. Сменился язык: подтверждение, запись, перезапуск приложения
		if new_lng != JsonData.lng_index:
			self.confirm = ConfirmWin(Lng.app_will_restarted, "blue", "blue")
			self.confirm.ok_clicked.connect(
				partial(self._save_with_restart, new_lng, new_scaner, new_theme)
			)
			self.confirm.center_to_parent(self.window())
			self.confirm.show()
			return

		# 2. Язык не менялся: сохраняем всё сразу
		scaner_changed = new_scaner != JsonData.scaner_minutes
		self._write_json(new_scaner, new_theme)

		if scaner_changed:
			self.restart_scaner.emit()

			self.allert = AllertWin(Lng.settings_saved, "blue", "blue")
			self.allert.center_to_parent(self.window())
			self.allert.show()

		# 3. Тема или любая другая настройка: ничего не перезапускаем
		self.saved.emit()

	@staticmethod
	def _save_with_restart(lng_index: int, scaner: int, theme):
		JsonData.lng_index = lng_index
		JsonData.scaner_minutes = scaner
		JsonData.theme = theme
		JsonData.write_json_data()
		restart_app()

	@staticmethod
	def _write_json(scaner: int, theme):
		JsonData.scaner_minutes = scaner
		JsonData.theme = theme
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

		self.adjustSize()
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

		close_btn = UPushButton(Lng.cancel)
		close_btn.clicked.connect(self._try_close)
		btns_lay.addWidget(close_btn)

		save_btn = ActiveButton(Lng.save)
		save_btn.clicked.connect(self.save_changes)
		btns_lay.addWidget(save_btn)

		self.setFixedWidth(380)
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

		self.add_button = QSvgWidget(str(Static.GRAY_ICONS / "arrow_right.svg"))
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

		alert = AllertWin(Lng.wait_for_scan, "blue", "blue")
		alert.ok_clicked.connect(alert.deleteLater)
		alert.center_to_parent(self.window())
		alert.show()
		self.alert = alert  # держим ссылку, чтобы окно не удалилось

		if self.ignore_win is not None:
			self.ignore_win.hide()

		self.applied.emit()


class MfSettings(DarkGroupBox):
	changed = pyqtSignal()
	mf_removed = pyqtSignal()
	repair_done = pyqtSignal(str)   # clean_type: "simple_repair" или "full_repair"
	restart_scaner = pyqtSignal()   # папка изменена, сканер нужно перезапустить
	saved = pyqtSignal()            # изменения записаны, WinSettings может закрыться

	def __init__(self, mf: Mf):
		super().__init__()

		self.mf = mf

		main_lay = QVBoxLayout(self)
		main_lay.setContentsMargins(10, 10, 10, 15)
		main_lay.setSpacing(10)
		self.main_lay = main_lay

		title = f"{Lng.settings} {self.mf.mf_alias}"
		self.title_label = TitleWidget(title=title, sep=False)
		self.title_label.set_margins(2, 0, 2, 0)
		self.main_lay.addWidget(self.title_label)

		self.path_widget = MfPathWidget(mf=self.mf)
		main_lay.addWidget(self.path_widget)

		self.mf_stop_list = MfStopListWidget(self.mf)
		self.mf_stop_list.applied.connect(self.restart_scaner.emit)
		main_lay.addWidget(self.mf_stop_list)

		self.repair_widget = MfRepairWidget()
		self.repair_widget.clicked.connect(self.open_repair_win)
		main_lay.addWidget(self.repair_widget)

		if len(Mf.items) > 1:
			self.remove_folder = MfRemoveWidget()
			self.remove_folder.clicked.connect(self.remove_mf)
			main_lay.addWidget(self.remove_folder)

		self._initial_path = self.mf.mf_path
		self.path_widget.changed.connect(self._on_fields_changed)

		self.ensurePolished()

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
		self.repair_win.simple_repair_clicked.connect(lambda: self.start_mf_cleaner("simple_repair"))
		self.repair_win.full_repair_clicked.connect(lambda: self.start_mf_cleaner("full_repair"))
		self.repair_win.center_to_parent(self.window())
		self.repair_win.show()

	def start_mf_cleaner(self, clean_type: str):

		def on_finish(success: bool):
			if not success:
				self.allert = AllertWin(Lng.repair_failed, "blue", "yellow")
				self.allert.center_to_parent(self.window())
				self.allert.show()
				return

			if clean_type == "remove_mf":
				self.mf_removed.emit()
			else:
				self.repair_done.emit(clean_type)

		self.reset_task = MfCleaner(self.mf, clean_type)
		self.reset_task.sigs.finished_.connect(on_finish)
		UThreadPool.start(self.reset_task)

	def mouseReleaseEvent(self, a0):
		self.setFocus()
		return super().mouseReleaseEvent(a0)


class MfAliasWidget(LightGroupBox):
	changed = pyqtSignal()
	auto_name_clicked = pyqtSignal()

	VALIDATE_DELAY_MS = 500
	MINIM = 3
	MAXIM = 30

	def __init__(self):
		super().__init__()
		self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)

		self.name_is_valid: bool = False

		v_layout = QVBoxLayout(self)
		v_layout.setContentsMargins(10, 5, 10, 5)
		v_layout.setSpacing(5)

		title = TitleWidget(
			Lng.catalog_name,
			# Lng.folder_name_full.format(minim=self.MINIM, maxim=self.MAXIM),
			title_svg=Static.COLOR_ICONS / "info.svg",
			sep=False
		)
		# title.v_lay.setSpacing(5)
		title.set_margins(0, 0, 0, 0)
		v_layout.addWidget(title)


		autoname_button = UPushButton(Lng.auto_name)
		autoname_button.setIcon(QIcon(str(Static.GRAY_ICONS / "wand.svg")))
		autoname_button.clicked.connect(self.auto_name_clicked.emit)
		title.add_title_button(autoname_button)

		v_layout.addSpacing(2)

		self.line_edit = ULineEdit()
		self.line_edit.setPlaceholderText(Lng.folder_name_full.format(minim=self.MINIM, maxim=self.MAXIM))
		# self.line_edit.setPlaceholderText(Lng.alias_immutable)
		self.line_edit.textChanged.connect(self._on_text_changed)
		v_layout.addWidget(self.line_edit)

		# таймер отложенной проверки: перезапускается при каждом изменении текста
		self.validate_timer = QTimer(self)
		self.validate_timer.setSingleShot(True)
		self.validate_timer.timeout.connect(self._check_and_show)

		checker_wrapper = TransparentWidget()
		checker_lay = QHBoxLayout(checker_wrapper)
		checker_lay.setContentsMargins(0, 0, 0, 0)
		checker_lay.setSpacing(5)

		self.checker_svg = QSvgWidget()
		self.checker_svg.setFixedSize(13, 13)
		checker_lay.addWidget(self.checker_svg)

		self.checker_text = TransparentLabel("")
		self.checker_text.set_elide(True, ignore_width=False)
		checker_lay.addWidget(self.checker_text)
		checker_lay.addStretch()
		v_layout.addWidget(checker_wrapper)

		self._show_state(None)

	# --- Отложенная проверка при вводе ---

	def set_mf_name(self, text: str):
		self.line_edit.setText(text)

	def _on_text_changed(self, _text: str):
		self.changed.emit()
		self.validate_timer.start(self.VALIDATE_DELAY_MS)

	def _check_and_show(self):
		self._show_state(self._get_error(self.line_edit.text()))

	def _show_state(self, error_text: str | None):
		text = self.line_edit.text()

		# единая точка обновления флага: читается при сохранении
		self.name_is_valid = bool(text) and error_text is None

		if not text:
			self.checker_svg.load(str(Static.COLOR_ICONS / "yellow_warning.svg"))
			self.checker_text.setText(Lng.enter_alias_warning)
		elif error_text:
			self.checker_svg.load(str(Static.COLOR_ICONS / "yellow_warning.svg"))
			self.checker_text.setText(error_text)
		else:
			self.checker_svg.load(str(Static.COLOR_ICONS / "green_checkmark.svg"))
			self.checker_text.setText(Lng.alias_ok)

	# --- Правила проверки (одно место для ввода и для сохранения) ---

	def _get_error(self, mf_alias: str) -> str | None:
		if not mf_alias:
			return Lng.enter_alias_warning
		if len(mf_alias) < self.MINIM or len(mf_alias) > self.MAXIM:
			return Lng.string_limit.format(minim=self.MINIM, maxim=self.MAXIM)
		# if not self.PATTERN.fullmatch(mf_alias):
			# return Lng.valid_message
		if any(i.mf_alias.lower() == mf_alias.lower() for i in Mf.items):
			return Lng.alias_taken
		return None

	def validate_and_show_win(self):
		mf_alias = self.line_edit.text()
		error_text = self._get_error(mf_alias)
		# при сохранении проверка срабатывает сразу, без ожидания таймера
		self.validate_timer.stop()
		self._show_state(error_text)
		if error_text:
			self.allert = AllertWin(error_text, "blue", "yellow")
			self.allert.center_to_parent(self.window())
			self.allert.show()
			return None
		return mf_alias



class NewMfWin(UMainWindow):
	closed = pyqtSignal()

	def __init__(self, mf_path: str = None):

		super().__init__()
		self.setWindowTitle(Lng.new_catalog)
		self.set_always_on_top()
		self.set_close_only()
		self.setFixedWidth(510)

		self.has_unsaved = False
		self.discard_win = None

		group_wrapper = DarkGroupBox()
		self.central_layout.addWidget(group_wrapper)
		self.group_lay = QVBoxLayout(group_wrapper)
		self.group_lay.setContentsMargins(5, 5, 5, 5)
		self.group_lay.setSpacing(10)

		main_title_wrapper = TransparentWidget()
		self.group_lay.addWidget(main_title_wrapper)
		self.main_title_lay = QHBoxLayout(main_title_wrapper)
		self.main_title_lay.setContentsMargins(0, 0, 0, 0)
		self.main_title_lay.setSpacing(0)

		title = TitleWidget(
			title=Lng.new_catalog,
			sep=False
		)
		title.set_margins(2, 0, 2, 0)
		self.main_title_lay.addWidget(title)


		self.mf_alias_widget = MfAliasWidget()
		self.mf_alias_widget.auto_name_clicked.connect(self.autoname_cmd)
		self.mf_alias_widget.changed.connect(self._on_changed)
		self.group_lay.addWidget(self.mf_alias_widget)

		self.mf_path_widget = MfPathWidget(mf=None)
		self.mf_path_widget.changed.connect(self.mf_path_widget_changed)
		self.group_lay.addWidget(self.mf_path_widget)

		# Футер с кнопками без «Новый каталог»
		self.save_group = SaveRowWidget()
		self.save_group.save_clicked.connect(self.save_changes)
		self.save_group.cancel_clicked.connect(self._try_close)
		self.central_layout.addWidget(self.save_group)

		find_catalog = UPushButton(Lng.find_catalog)
		find_catalog.setIcon(QIcon(str(Static.GRAY_ICONS / "magnifier.svg")))
		find_catalog.clicked.connect(self.mf_path_widget.dialog_dir)
		self.save_group.add_left_button(find_catalog)

		if mf_path:
			self.mf_path_widget.set_path(mf_path)
		else:
			title_wid = self.mf_path_widget.findChild(TitleWidget)
			title_wid.description_widget.setText(Lng.new_catalog_descr)

		self.set_fixed_height_wraps()

	def autoname_cmd(self):
		if self.mf_path_widget.draft_mf_path:
			base = os.path.basename(self.mf_path_widget.draft_mf_path)
		else:
			base = Lng.catalog
		taken = {mf.mf_alias for mf in Mf.items}
		name = base
		n = 1
		while name in taken:
			name = f"{base} {n}"
			n += 1
		self.mf_alias_widget.set_mf_name(name)

	def _on_changed(self):
		self.has_unsaved = True
		# self.save_group.show_warning()

	def mf_path_widget_changed(self):
		self._on_changed()

	def after_save(self):
		pass

	def save_changes(self):
		mf_alias = self.mf_alias_widget.validate_and_show_win()
		if not mf_alias:
			return

		mf_path = self.mf_path_widget.validate_and_show_win()
		if not mf_path:
			return

		def fin():
			mf = Mf(
				mf_alias=mf_alias.replace("\n", " "),
				mf_paths=[mf_path],
				mf_stop_list=[]
			)
			Mf.items.append(mf)
			Mf.write_json_data()
			self.closed.emit()
			self.deleteLater()
			self.after_save()

		self.confirm = ConfirmWin(Lng.new_mf_confirm, "blue", "blue")
		self.confirm.ok_clicked.connect(fin)
		self.confirm.center_to_parent(self)
		self.confirm.show()

	def _try_close(self):
		# Кнопка «Отмена» и Esc: сначала проверка несохранённых изменений
		if self.has_unsaved:
			self._ask_discard()
			return
		self.close()

	def _ask_discard(self):
		self.confirm = CancelChangesWin(Lng.unsaved_changes_confirm)
		self.confirm.ok_clicked.connect(self._on_discard_confirmed)
		self.discard_win = self.confirm  # держим ссылку, чтобы окно не удалилось
		self.confirm.center_to_parent(self)
		self.confirm.show()

	def _on_discard_confirmed(self):
		self.has_unsaved = False
		self.close()

	def closeEvent(self, a0):
		# Крестик окна тоже проходит проверку
		if self.has_unsaved:
			a0.ignore()
			self._ask_discard()
			return
		return super().closeEvent(a0)

	def mouseReleaseEvent(self, a0):
		self.setFocus()
		return super().mouseReleaseEvent(a0)

	def keyPressEvent(self, a0):
		if a0.key() == Qt.Key.Key_Escape:
			self._try_close()
			return
		return super().keyPressEvent(a0)


class WinSettings(UMainWindow):
	closed = pyqtSignal()
	mf_removed = pyqtSignal()
	repair_done = pyqtSignal(str)
	restart_scaner = pyqtSignal()
	WIDTH = 700
	HEIGHT = 650

	def __init__(self):
		super().__init__()

		self.set_always_on_top()
		self.set_close_only()
		self.setWindowTitle(Lng.settings)
		self.setFixedWidth(self.WIDTH)
		self.setFixedHeight(self.HEIGHT)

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
		self.save_widget = SaveRowWidget()
		self.save_widget.save_clicked.connect(self.save_settings_cmd)
		self.save_widget.cancel_clicked.connect(self.close)
		self.central_layout.addWidget(self.save_widget)


		self.new_catalog_btn = UPushButton(Lng.new_catalog)
		self.new_catalog_btn.setIcon(QIcon(str(Static.GRAY_ICONS / "crest.svg")))
		self.new_catalog_btn.setIconSize(QSize(10, 10))
		self.new_catalog_btn.clicked.connect(self.open_new_catalog_win)
		self.save_widget.add_left_button(self.new_catalog_btn)

		self.left_menu = UListWidget()
		self.left_menu.clicked.connect(self.left_menu_click)
		self.splitter.addWidget(self.left_menu)

		# Первая строка — общие настройки (data = None), остальные — папки (data = Mf)
		main_settings_item = UListWidgetItem(
			parent=self.left_menu,
			text=Lng.general
		)
		main_settings_item.setIcon(QIcon(str(Static.GRAY_ICONS / "settings 1.svg")))
		main_settings_item.setData(Qt.ItemDataRole.UserRole, None)
		self.left_menu.addItem(main_settings_item)

		for mf in Mf.items:
			new_folder = UListWidgetItem(self.left_menu, text=mf.mf_alias)
			new_folder.setIcon(QIcon(str(Static.COLOR_ICONS / "image_folder.svg")))
			new_folder.setData(Qt.ItemDataRole.UserRole, mf)
			self.left_menu.addItem(new_folder)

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

	def open_new_catalog_win(self):
		self.new_catalog_win = NewMfWin()
		self.new_catalog_win.center_to_parent(self)
		self.new_catalog_win.show()

	def init_right_side(self):
		item = self.left_menu.currentItem()
		mf = item.data(Qt.ItemDataRole.UserRole)

		if mf is None:
			r_wid = GeneralSettings()
			r_wid.restart_scaner.connect(self.restart_scaner.emit)
			r_wid.saved.connect(self._on_page_saved)
		else:
			r_wid = MfSettings(mf)
			r_wid.mf_removed.connect(self._on_mf_removed)
			r_wid.repair_done.connect(self._on_repair_done)
			r_wid.restart_scaner.connect(self.restart_scaner.emit)
			r_wid.saved.connect(self._on_page_saved)

		r_wid.changed.connect(self._on_page_changed)
		self.current_page = r_wid
		self.right_lay.insertWidget(0, r_wid)

	def _on_repair_done(self, clean_type: str):
		# очистка уже записана в БД, несохранённых правок не осталось
		self.has_unsaved = False
		self.save_widget.hide_warning()
		self.repair_done.emit(clean_type)
		self.close()

	def _on_mf_removed(self):
		# удаление уже записано в БД и JSON, несохранённых правок от него не осталось
		self.has_unsaved = False
		self.save_widget.hide_warning()
		self.mf_removed.emit()   # сигнал для WinMain (объявлен в WinSettings)
		self.close()

	def _on_page_changed(self):
		self.has_unsaved = True
		self.save_widget.show_warning()

	def _on_page_saved(self):
		# сохранение уже записано, поэтому сбрасываем флаг до close(), иначе он снова спросит
		self.has_unsaved = False
		self.save_widget.hide_warning()
		self.close()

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
		if self.has_unsaved:
			self._ask_discard_for_close()
			return
		self.closed.emit()
		return super().deleteLater()

	def closeEvent(self, a0):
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