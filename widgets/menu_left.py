import os
import re

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtGui import QAction, QIcon

from cfg import JsonData, Static
from system.items import Mf
from system.lang import Lng
from system.runnable import DbDirsLoader, UThreadPool

from ._base_widgets import UMenu, UTreeWidget, UTreeWidgetItem


class MenuLeftTreeWidgetItem(UTreeWidgetItem):
	def __init__(self, parent, text, rel_path: str):
		super().__init__(parent, text)
		self.rel_path = rel_path
		self.abs_path = Mf.current_mf.create_abs_path(rel_path)


class MenuLeft(UTreeWidget):
	load_st_grid = pyqtSignal()
	removed_from_stop_list = pyqtSignal()
	reveal = pyqtSignal(list)
	copy_path = pyqtSignal(list)
	on_tree_clicked = pyqtSignal(tuple)
	on_hide_digits_clicked = pyqtSignal()
	on_scroll_changed = pyqtSignal(int)
	added_to_stop_list = pyqtSignal()

	# компилируем один раз, а не при каждом вызове
	_leading_non_letters = re.compile(r'^[^A-Za-zА-Яа-я]+')

	def __init__(self):
		super().__init__()
		self.itemClicked.connect(self.on_item_click)
		self.verticalScrollBar().valueChanged.connect(self.on_scroll_changed)
		self.rel_selected_path: str = os.sep
		self.abs_selected_path: str = os.sep
		self.items: dict[str, MenuLeftTreeWidgetItem] = {}
		self.stop_paths: set[str] = set()
		self.root_item: MenuLeftTreeWidgetItem | None = None
		# кэш относительных путей из БД, чтобы перестраивать дерево без запроса к БД
		self._paths: list[str] = []
		self._build_gen = 0

		self.base_folder_icon = QIcon(str(Static.COLOR_ICONS / "folder_pictogram.svg"))
		self.base_stop_list_icon = QIcon(str(Static.COLOR_ICONS / "base_folder_stop_list.svg"))
		self.home_icon = QIcon(str(Static.COLOR_ICONS / "home_pictogram.svg"))

		Lng._register_callback(self.update_langs)

	def need_hide_digits(self) -> bool:
		return Mf.current_mf.mf_alias in JsonData.hide_digits_mf_lst

	# --- сортировка ---

	def strip_to_first_letter(self, s: str) -> str:
		"""Удаляет начальные символы, которые не являются буквами, для сортировки."""
		return self._leading_non_letters.sub('', s)

	# --- полная перестройка (смена каталога, обновление по кнопке) ---

	def update_langs(self):
		if self.root_item is not None:
			self.root_item.setText(0, Lng.all_images)

	def init_ui(self):
		self.clear()
		self._build_gen += 1
		gen = self._build_gen

		# при смене Mf или обновлении всегда начинаем с корня
		self.rel_selected_path = os.sep

		self.root_item = MenuLeftTreeWidgetItem(self, Lng.all_images, os.sep)
		self.root_item.setIcon(0, self.home_icon)

		font = self.root_item.font(0)
		font.setBold(True)
		self.root_item.setFont(0, font)

		self.root_item = self.root_item
		self.items = {os.sep: self.root_item}
		self.abs_selected_path = self.root_item.abs_path
		self.setCurrentItem(self.root_item)

		task = DbDirsLoader(Mf.current_mf)
		task.sigs.finished_.connect(
			lambda lst, g=gen, r=self.root_item: self.build_tree(g, r, lst)
		)
		UThreadPool.start(task)

	def build_tree(self, gen: int, root_item: MenuLeftTreeWidgetItem, paths: list[str]) -> None:
		# результат устарел: дерево уже пересоздано другим вызовом init_ui()
		if gen != self._build_gen:
			return
		# корень могли удалить через clear(), тогда строить нечего
		try:
			root_item.text(0)
		except RuntimeError:
			return

		self.root_item = root_item
		# пути из БД уже относительные: /subfolder/subfolder
		self._paths = [p for p in paths if p != os.sep]
		self._rebuild()

	# --- мягкое обновление (после сканера): сохраняет раскрытие, выделение и скролл ---

	def refresh_tree(self):
		"""Мягкое обновление после сканера: сохраняет раскрытие, выделение и скролл."""
		if Mf.current_mf is None or self.root_item is None:
			return

		expanded = {
			rel for rel, item in self.items.items()
			if item is not self.root_item and item.isExpanded()
		}
		selected_rel = self.rel_selected_path
		scroll = self.verticalScrollBar().value()

		self._build_gen += 1
		gen = self._build_gen

		task = DbDirsLoader(Mf.current_mf)
		task.sigs.finished_.connect(
			lambda lst, g=gen: self._on_refresh_loaded(g, lst, expanded, selected_rel, scroll)
		)
		UThreadPool.start(task)

	def _on_refresh_loaded(self, gen: int, paths: list[str], expanded: set[str],
						   selected_rel: str, scroll: int):
		if gen != self._build_gen:
			return
		self._paths = [p for p in paths if p != os.sep]

		self.blockSignals(True)
		try:
			self._rebuild(reveal_selected=False)
			for rel in expanded:
				item = self.items.get(rel)
				if item is not None:
					item.setExpanded(True)

			if selected_rel in self.items:
				self.rel_selected_path = selected_rel
				self.abs_selected_path = self.items[selected_rel].abs_path
				self.setCurrentItem(self.items[selected_rel])
			else:
				# выбранная папка пропала: возвращаемся к корню без прокрутки к нему
				self.rel_selected_path = os.sep
				self.abs_selected_path = self.root_item.abs_path
				self.setCurrentItem(self.root_item)
		finally:
			self.blockSignals(False)

		self.verticalScrollBar().setValue(scroll)

	# --- построение дерева из кэша ---

	def _rebuild(self, reveal_selected: bool = True):
		root = self.root_item
		if root is None:
			return

		# убираем все строки верхнего уровня, кроме корня
		for i in reversed(range(self.topLevelItemCount())):
			if self.topLevelItem(i) is not root:
				self.takeTopLevelItem(i)

		stop_list = set(Mf.current_mf.mf_stop_list)
		hide_digits = self.need_hide_digits()

		children_of: dict[str, list[tuple[str, str]]] = {}
		for path in self._paths:
			parent = os.path.dirname(path) or os.sep
			name = os.path.basename(path)
			if hide_digits and path.count(os.sep) == 1:
				name = self.strip_to_first_letter(name)
			children_of.setdefault(parent, []).append((name, path))

		self.items = {os.sep: root}
		self.stop_paths = set()
		stack = [os.sep]

		while stack:
			parent_path = stack.pop()
			if parent_path in self.stop_paths:
				continue

			# дети корня — строки верхнего уровня, остальные — дети своих папок
			parent_widget = self if parent_path == os.sep else self.items[parent_path]
			kids = children_of.get(parent_path, [])
			kids.sort(key=lambda kid: self.strip_to_first_letter(kid[0]).lower())

			for name, path in kids:
				is_stop = path in stop_list

				child = MenuLeftTreeWidgetItem(parent_widget, name, path)
				if is_stop:
					child.setIcon(0, self.base_stop_list_icon)
					self.stop_paths.add(path)
				else:
					child.setIcon(0, self.base_folder_icon)

				self.items[path] = child
				stack.append(path)

		if reveal_selected:
			self.expand_to_path(self.rel_selected_path)
		self._refresh_geometry()

	def _refresh_geometry(self):
		"""Пересчитывает высоты элементов после перестройки, иначе корень может остаться низким."""
		self.doItemsLayout()
		self.updateGeometry()
		self.viewport().update()

	def expand_to_path(self, rel_path: str):
		item = self.items.get(rel_path)
		if item is None:
			return
		self.rel_selected_path = rel_path
		self.abs_selected_path = item.abs_path
		parent = item.parent()
		while parent:
			parent.setExpanded(True)
			parent = parent.parent()
		item.setExpanded(True)
		self.setCurrentItem(item)
		self.scrollToItem(item, UTreeWidget.ScrollHint.PositionAtCenter)

	# --- клики и меню ---

	def on_item_click(self, item: MenuLeftTreeWidgetItem, col: int):
		rel_path = item.rel_path
		if rel_path == self.rel_selected_path:
			return
		self.rel_selected_path = rel_path
		self.abs_selected_path = item.abs_path
		self.on_tree_clicked.emit((item.abs_path, item.rel_path))

	def contextMenuEvent(self, a0):

		def hide_digits_cmd():
			if Mf.current_mf.mf_alias not in JsonData.hide_digits_mf_lst:
				JsonData.hide_digits_mf_lst.append(Mf.current_mf.mf_alias)
				JsonData.write_json_data()
				self._rebuild()
				self.on_hide_digits_clicked.emit()

		def show_digits_cmd():
			if Mf.current_mf.mf_alias in JsonData.hide_digits_mf_lst:
				JsonData.hide_digits_mf_lst.remove(Mf.current_mf.mf_alias)
				JsonData.write_json_data()
				self._rebuild()

		def collapse_all_cmd():
			self.collapseAll()
			self.setCurrentItem(self.root_item)

		def add_stop_list_cmd():
			if rel_path in Mf.current_mf.mf_stop_list:
				return
			Mf.current_mf.mf_stop_list.append(rel_path)
			Mf.write_json_data()
			self.on_tree_clicked.emit((item.abs_path, item.rel_path))
			self.added_to_stop_list.emit()
			self._rebuild()

		def rem_stop_list_cmd():
			if rel_path in Mf.current_mf.mf_stop_list:
				Mf.current_mf.mf_stop_list.remove(rel_path)
				Mf.write_json_data()
				print("папка удалена из игнор листа")
			self.on_tree_clicked.emit((item.abs_path, item.rel_path))
			self.removed_from_stop_list.emit()
			self._rebuild()

		def add_root_actions(menu):
			update = QAction(Lng.update_grid, menu)
			update.triggered.connect(self.init_ui)
			menu.addAction(update)

			menu.addSeparator()

			expand_all = QAction(Lng.expand_all, menu)
			expand_all.triggered.connect(self.expandAll)
			menu.addAction(expand_all)

			collapse_all = QAction(Lng.collapse_all, menu)
			collapse_all.triggered.connect(collapse_all_cmd)
			menu.addAction(collapse_all)

			menu.addSeparator()

			if self.need_hide_digits():
				digits = QAction(Lng.show_digits, menu)
				digits.triggered.connect(show_digits_cmd)
			else:
				digits = QAction(Lng.hide_digits, menu)
				digits.triggered.connect(hide_digits_cmd)
			menu.addAction(digits)

		item: MenuLeftTreeWidgetItem | None = self.itemAt(a0.pos())
		menu = UMenu(parent=self)

		# клик по пустому месту: всегда одно и то же меню, без работы с выбранной папкой
		if item is None:
			add_root_actions(menu)
			menu.show_menu_under_cursor(a0)
			return

		rel_path = item.rel_path  # относительный, как в mf_stop_list
		self.rel_selected_path = rel_path
		self.abs_selected_path = item.abs_path

		view = QAction(Lng.open, menu)
		view.triggered.connect(
			lambda: self.on_tree_clicked.emit((item.abs_path, item.rel_path))
		)
		menu.addAction(view)
		menu.addSeparator()

		if rel_path == os.sep:
			add_root_actions(menu)
			menu.addSeparator()

		copy_path = QAction(Lng.copy_dirpath, menu)
		copy_path.triggered.connect(lambda: self.copy_path.emit([item.abs_path, ]))
		menu.addAction(copy_path)

		reveal = QAction(Lng.reveal_in_finder, menu)
		reveal.triggered.connect(lambda: self.reveal.emit([item.abs_path, ]))
		menu.addAction(reveal)

		# корень Mf нельзя добавить в стоп-лист
		if rel_path != os.sep:
			menu.addSeparator()
			if rel_path in Mf.current_mf.mf_stop_list:
				rem_stop_list = QAction(Lng.remove_from_ignore_list, menu)
				rem_stop_list.triggered.connect(rem_stop_list_cmd)
				menu.addAction(rem_stop_list)
			else:
				add_stop_list = QAction(Lng.add_ignore_list, menu)
				add_stop_list.triggered.connect(add_stop_list_cmd)
				menu.addAction(add_stop_list)

		menu.show_menu_under_cursor(a0)