
from PyQt6.QtCore import QByteArray, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QIcon, QKeyEvent
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import QHBoxLayout, QGridLayout, QSizePolicy

from cfg import Dynamic, Static
from system.icon_cache import gray, register
from system.items import Mf
from system.lang import Lng
from system.themes import TreeTheme
from system.utils import Utils

from ._base_widgets import (SvgBg, TitleBar, TransparentFrame,
							TransparentLabel, TransparentWidget, ULineEdit,
							UMenu, UPushButton)
from .win_servers import ServersWin
from .win_text_search import WinTextSearch


class SearchWidLineEdit(ULineEdit):
	reload_thumbnails = pyqtSignal()
	ww = 162

	def __init__(self):
		super().__init__()
		self.setMinimumWidth(self.ww)
		self.setMaximumWidth(self.ww * 2)

		self.textChanged.connect(self.create_search)
		self.cleared.connect(self.clear_search)

		self.left_btn = QSvgWidget(str(gray("text_edit.svg")))
		self.left_btn.setParent(self)
		self.left_btn.setCursor(Qt.CursorShape.PointingHandCursor)
		self.left_btn.setFixedSize(13, 13)
		self.left_btn.mouseReleaseEvent = lambda e: self.open_win_text_search()
		self.left_btn.show()

		register(self.left_btn, "text_edit.svg")

		self.update_buttons_position()

	def open_win_text_search(self):
		text = ", ".join(Dynamic.search_words_list)
		self.win_text_search = WinTextSearch()
		self.win_text_search.ok_clicked.connect(self.win_text_search_cmd)
		self.win_text_search.reset_clicked.connect(self.clear_search)
		self.win_text_search.center_to_parent(self.window())
		self.win_text_search.show()

	def update_placeholder(self):
		self.setPlaceholderText(
			Lng.search_in.format(mf_alias=Mf.current_mf.mf_alias)
		)

	def win_text_search_cmd(self, text: str):
		if text:
			self.setText(text)
			self.create_search(text)
			self.delayed_search()
		else:
			self.clear_search()

	def resizeEvent(self, event):
		super().resizeEvent(event)
		self.update_buttons_position()

	def update_buttons_position(self):
		offset = 7
		left_y = (self.height() - self.left_btn.height()) // 2
		self.left_btn.move(offset, left_y)

	def create_search(self, new_text: str):
		Dynamic.search_words_list = [
			word for item in new_text.split(",") if (word := item.strip())
		]

	def delayed_search(self):
		self.reload_thumbnails.emit()

	def clear_search(self):
		self.clear()
		Dynamic.search_words_list.clear()
		Dynamic.loaded_thumbs = 0
		self.reload_thumbnails.emit()

	def keyPressEvent(self, event: QKeyEvent | None):
		if event.key() in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
			self.delayed_search()
		elif event.key() == Qt.Key.Key_Escape:
			self.clearFocus()
		super().keyPressEvent(event)


class CatalogWidget(TransparentWidget):
	mf_open = pyqtSignal(Mf)
	mf_new = pyqtSignal()

	MAX_BTN_WIDTH = 200  # максимальная ширина кнопки
	MIN_BTN_WIDTH = 80   # минимальная ширина, чтобы кнопка не схлопывалась в точку
	ICON_SIZE = 15
	ICON_GAP = 6         # отступ между иконкой и текстом
	ARROW_AREA = 20      # место под стрелку меню

	def __init__(self):
		super().__init__()
		self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
		self._full_text = ""
		self.image_folder_icon = QIcon(str(Static.COLOR_ICONS / "image_folder.svg"))
		self.new_folder_icon = QIcon(str(Static.COLOR_ICONS / "new_folder.svg"))

		self.h_lay = QHBoxLayout(self)
		self.h_lay.setContentsMargins(0, 0, 0, 0)
		self.h_lay.setSpacing(10)

		tit = TransparentLabel(Lng.catalog)
		tit.set_style("gray", "regular", "regular")
		self.h_lay.addWidget(tit)

		self.button = UPushButton("")
		self.button.setIcon(self.image_folder_icon)
		self.button.setIconSize(QSize(self.ICON_SIZE, self.ICON_SIZE))
		self.h_lay.addWidget(self.button, alignment=Qt.AlignmentFlag.AlignLeft)

		self.button_menu = UMenu(parent=self)
		self.button_menu.setMaximumWidth(290)
		self.button.setMenu(self.button_menu)

		self.rebuild_menu()

	def rebuild_menu(self):
		"""Пересобирает меню из Mf.items: каталоги могли добавиться или удалиться."""
		self.button_menu.clear()

		for i in Mf.items:
			action = QAction(i.mf_alias, self.button_menu)
			action.setIcon(self.image_folder_icon)
			action.setIconVisibleInMenu(True)
			action.triggered.connect(lambda checked=False, mf=i: self.mf_open_cmd(mf))
			self.button_menu.addAction(action)

		self.button_menu.addSeparator()

		new_folder_action = QAction(Lng.new_catalog, self.button_menu)
		new_folder_action.setIcon(self.new_folder_icon)
		new_folder_action.setIconVisibleInMenu(True)
		new_folder_action.triggered.connect(self.mf_new_cmd)
		self.button_menu.addAction(new_folder_action)

		# кнопка показывает текущий каталог
		self.catalog_btn_text(Mf.current_mf.mf_alias)

	def mf_new_cmd(self):
		self.mf_new.emit()

	def mf_open_cmd(self, mf: Mf):
		self.catalog_btn_text(mf.mf_alias)
		self.mf_open.emit(mf)

	def catalog_btn_text(self, text: str):
		self._full_text = text
		self._fit_button()

	def _fit_button(self):
		"""Подгоняет ширину кнопки под текст. Если текст не помещается в максимум, элидит его по середине."""
		btn = self.button

		# natural width с полным текстом: стиль, иконка, отступы и стрелка меню учтены самой кнопкой
		btn.setText(self._full_text)
		natural = btn.sizeHint().width()

		if natural <= self.MAX_BTN_WIDTH:
			width = max(natural, self.MIN_BTN_WIDTH)
			shown = self._full_text
		else:
			# ширина «обвязки» без текста: иконка, отступы, стрелка
			btn.setText("")
			chrome = btn.sizeHint().width()

			width = self.MAX_BTN_WIDTH
			text_area = max(width - chrome, 20)
			shown = btn.fontMetrics().elidedText(
				self._full_text, Qt.TextElideMode.ElideMiddle, text_area
			)

		btn.setText(shown)
		btn.setFixedWidth(width)
		btn.setToolTip(self._full_text)


class BarTop(TransparentFrame):
	open_settings_win = pyqtSignal()
	open_img_search_win = pyqtSignal()
	start_text_search = pyqtSignal()
	mf_open = pyqtSignal(Mf)
	mf_new = pyqtSignal()

	def __init__(self):
		super().__init__()

		self.grid = QGridLayout(self)
		self.grid.setContentsMargins(0, 0, 0, 0)
		self.grid.setSpacing(0)

		# --- левая часть: отступ под светофор и каталог ---
		left = TransparentWidget()
		left_lay = QHBoxLayout(left)
		left_lay.setContentsMargins(8, 0, 0, 0)  # отступ от кнопок окна
		left_lay.setSpacing(0)

		self.catalog_widget = CatalogWidget()
		self.catalog_widget.mf_open.connect(self.mf_open.emit)
		self.catalog_widget.mf_new.connect(self.mf_new.emit)
		left_lay.addWidget(self.catalog_widget, alignment=Qt.AlignmentFlag.AlignLeft)
		left_lay.addStretch()

		# --- центр: поиск по картинке и поиск по тексту ---
		center = TransparentWidget()
		center_lay = QHBoxLayout(center)
		center_lay.setContentsMargins(0, 0, 0, 0)
		center_lay.setSpacing(0)

		self.img_search_btn = SvgBg(gray("camera.svg"), 28, 14)
		self.img_search_btn.clicked_.connect(self.open_img_search_win.emit)
		center_lay.addWidget(self.img_search_btn)
		register(self.img_search_btn.svg_widget, "camera.svg")

		center_lay.addSpacing(5)

		self.search_wid = SearchWidLineEdit()
		self.search_wid.setMaximumWidth(300)  # шире не растягивается
		self.search_wid.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
		self.search_wid.reload_thumbnails.connect(self.start_text_search.emit)
		center_lay.addWidget(self.search_wid)

		# --- правая часть: подключения и настройки, прижаты к правому краю ---
		right = TransparentWidget()
		right_lay = QHBoxLayout(right)
		right_lay.setContentsMargins(0, 0, 0, 0)
		right_lay.setSpacing(0)

		right_lay.addStretch()

		self.connect_btn = SvgBg(gray("connections.svg"), 28, 14)
		self.connect_btn.clicked_.connect(self.open_server_window)
		right_lay.addWidget(self.connect_btn)
		register(self.connect_btn.svg_widget, "connections.svg")

		right_lay.addSpacing(5)

		self.settings_btn = SvgBg(gray("settings.svg"), 28, 14)
		self.settings_btn.clicked_.connect(self.open_settings_win.emit)
		right_lay.addWidget(self.settings_btn)
		register(self.settings_btn.svg_widget, "settings.svg")

		# боковые колонки должны быть одинаковой ширины, иначе центр уедет
		side_width = max(left.minimumSizeHint().width(), right.minimumSizeHint().width())
		left.setMinimumWidth(side_width)
		right.setMinimumWidth(side_width)

		self.grid.addWidget(left, 0, 0)
		self.grid.addWidget(center, 0, 1)  # без alignment: ячейка растягивает блок
		self.grid.addWidget(right, 0, 2)
		center.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
		center.setMaximumWidth(28 + 5 + 300)  # камера + отступ + поле

		# одинаковый коэффициент растяжения у боковых колонок даёт точный центр
		self.grid.setColumnStretch(0, 1)
		self.grid.setColumnStretch(1, 2)
		self.grid.setColumnStretch(2, 1)

		self.setFixedHeight(30)
		for i in (self.img_search_btn, self.connect_btn, self.settings_btn):
			i.setFixedSize(self.height() - 2, self.height() - 2)
		self.search_wid.setFixedHeight(self.height() - 2)

	def mouseReleaseEvent(self, a0):
		self.setFocus()
		return super().mouseReleaseEvent(a0)

	def open_server_window(self):
		self.server_win = ServersWin()
		self.server_win.center_to_parent(self.window())
		self.server_win.show()

	def reload_catalog_menu(self):
		self.catalog_widget.rebuild_menu()