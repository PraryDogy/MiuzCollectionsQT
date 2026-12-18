from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QAction, QIcon
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout

from cfg import Dynamic, Static
from system.icon_cache import gray, register
from system.items import Mf, RootProbe
from system.lang import Lng

from ._base_widgets import (ActiveButton, DarkGroupBox, UPopup,
                            LightHoverGroupBox, SvgBg, TitleWidget,
                            TransparentFrame, TransparentLabel,
                            TransparentWidget, ULineEdit, UMainWindow, UMenu,
                            UPushButton, UScrollVerticalArea, WrapLabel, USep)
from .win_servers import ServersWin
from .win_text_search import WinTextSearch


def count_unavailable() -> int:
	return sum(1 for mf in Mf.items if not RootProbe.is_available(mf.mf_path))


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
		self.win_text_search = WinTextSearch()
		self.win_text_search.ok_clicked.connect(self.win_text_search_cmd)
		self.win_text_search.reset_clicked.connect(self.clear_search)
		self.win_text_search.center_to_parent(self.window())
		self.win_text_search.show()

	def update_placeholder(self):
		self.setPlaceholderText(
			Lng.search_in_mf_alias.format(mf_alias=Mf.current_mf.mf_alias)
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

	def keyPressEvent(self, event):
		if event.key() in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
			self.delayed_search()
		elif event.key() == Qt.Key.Key_Escape:
			self.clearFocus()
		super().keyPressEvent(event)


class CatalogRowBase(TransparentWidget):
	"""Базовая строка каталога: иконка и подпись, hover-стили, клик по строке."""

	ROW_HEIGHT = 30
	ICON_SIZE = 18

	clicked = pyqtSignal()

	def __init__(self):
		super().__init__()
		self.label: TransparentLabel | None = None

		self.setFixedHeight(self.ROW_HEIGHT)
		self.setCursor(Qt.CursorShape.PointingHandCursor)

		self.content_layout = QHBoxLayout(self)
		self.content_layout.setContentsMargins(5, 2, 2, 2)
		self.content_layout.setSpacing(10)

	# --- Хелперы для наследников ---

	def _add_icon(self, path) -> QSvgWidget:
		icon = QSvgWidget(str(path))
		icon.setFixedSize(self.ICON_SIZE, self.ICON_SIZE)
		self.content_layout.addWidget(icon)
		return icon

	def _add_label(self, text: str, elide: bool = False) -> TransparentLabel:
		label = TransparentLabel(text)
		label.setCursor(Qt.CursorShape.PointingHandCursor)
		if elide:
			label.set_elide(True, ignore_width=False)
		self.content_layout.addWidget(label)
		self.label = label
		return label

	# --- Hover ---

	def enterEvent(self, event):
		self._set_hovered(True)
		super().enterEvent(event)

	def leaveEvent(self, event):
		self._set_hovered(False)
		super().leaveEvent(event)

	def _set_hovered(self, hovered: bool):
		if self.label is not None:
			self.label.set_style("regular", "regular", "bold" if hovered else "regular", False if hovered else True)
		self.on_hover_changed(hovered)

	def on_hover_changed(self, hovered: bool):
		"""Переопределяется в наследниках: дополнительные эффекты при наведении."""

	# --- Клик ---

	def mouseReleaseEvent(self, event):
		# Клик засчитывается, только если отпускание произошло внутри строки
		if (event.button() == Qt.MouseButton.LeftButton
				and self.rect().contains(event.position().toPoint())):
			self.clicked.emit()
		super().mouseReleaseEvent(event)


class CatalogItem(CatalogRowBase):
	mf_open = pyqtSignal(Mf)
	mf_edit = pyqtSignal(Mf)

	def __init__(self, mf: Mf):
		super().__init__()
		self.mf = mf

		self._add_icon(Static.COLOR_ICONS / "folder_pictogram.svg")
		self._add_label(mf.mf_alias, elide=True)

		self.content_layout.addSpacing(30)
		self.content_layout.addStretch()

		self.edit_btn = UPushButton(Lng.edit)
		self.edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
		self.edit_btn.setFixedWidth(self.edit_btn.sizeHint().width())

		policy = self.edit_btn.sizePolicy()
		policy.setRetainSizeWhenHidden(True)
		self.edit_btn.setSizePolicy(policy)

		self.edit_btn.clicked.connect(lambda: self.mf_edit.emit(self.mf))
		self.content_layout.addWidget(self.edit_btn)
		self.edit_btn.hide()

		self.clicked.connect(lambda: self.mf_open.emit(self.mf))

	def on_hover_changed(self, hovered: bool):
		self.edit_btn.setVisible(hovered)


class NewCatalogItem(CatalogRowBase):
	def __init__(self):
		super().__init__()
		self._add_icon(Static.COLOR_ICONS / "new_folder_pictogram.svg")
		self._add_label(Lng.new_catalog)


class CatalogPopUp(UPopup):
	mf_open = pyqtSignal(Mf)
	mf_edit = pyqtSignal(Mf)
	mf_new = pyqtSignal()

	def __init__(self):
		super().__init__()
		self.setMaximumWidth(450)
		self.central_layout.setSpacing(5)

		for i in Mf.items:
			item = CatalogItem(i)
			item.mf_open.connect(self.mf_open.emit)
			item.mf_edit.connect(self.mf_edit.emit)
			self.central_layout.addWidget(item)

		self.central_layout.addWidget(USep())

		self.new_catalog = NewCatalogItem()
		self.new_catalog.clicked.connect(self.mf_new.emit)
		self.central_layout.addWidget(self.new_catalog)


class CatalogWidget(TransparentWidget):
	mf_open = pyqtSignal(Mf)
	mf_new = pyqtSignal()
	mf_edit = pyqtSignal(Mf)

	MAX_BTN_WIDTH = 200  # максимальная ширина кнопки
	MIN_BTN_WIDTH = 80   # минимальная ширина, чтобы кнопка не схлопывалась в точку

	def __init__(self):
		super().__init__()
		self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
		self._full_text = ""

		self.h_lay = QHBoxLayout(self)
		self.h_lay.setContentsMargins(0, 0, 0, 0)
		self.h_lay.setSpacing(10)

		self.text_widget = TransparentLabel(Lng.catalog)
		self.text_widget.set_style("gray", "regular", "regular")
		self.h_lay.addWidget(self.text_widget)

		self.button = UPushButton("")
		self.button.setIcon(QIcon(gray("folder.svg")))
		self.button.clicked.connect(self.show_popup)
		self.h_lay.addWidget(self.button, alignment=Qt.AlignmentFlag.AlignLeft)

		self.h_lay.addStretch()

		self.catalog_btn_text(Mf.current_mf.mf_alias)

	def show_popup(self):
		self.popup = CatalogPopUp()
		self.popup.mf_open.connect(self.mf_open_cmd)
		self.popup.mf_open.connect(self.popup.deleteLater)
		self.popup.mf_edit.connect(self.mf_edit.emit)
		self.popup.mf_new.connect(self.mf_new.emit)
		self.popup.show_below(self.button)

		# self.button_menu = UMenu(parent=self)
		# self.button_menu.setMaximumWidth(290)
		# self.button.setMenu(self.button_menu)

		# self.rebuild_menu()

	# def rebuild_menu(self):
	# 	"""Пересобирает меню из Mf.items: каталоги могли добавиться или удалиться."""
	# 	self.button_menu.clear()

	# 	for i in Mf.items:
	# 		action = QAction(i.mf_alias, self.button_menu)
	# 		action.triggered.connect(lambda checked=False, mf=i: self.mf_open_cmd(mf))
	# 		self.button_menu.addAction(action)

	# 	self.button_menu.addSeparator()

	# 	new_folder_action = QAction(Lng.new_catalog, self.button_menu)
	# 	new_folder_action.triggered.connect(self.mf_new_cmd)
	# 	self.button_menu.addAction(new_folder_action)

	# 	# кнопка показывает текущий каталог
	# 	self.catalog_btn_text(Mf.current_mf.mf_alias)

	# def mf_new_cmd(self):
	# 	self.mf_new.emit()

	def mf_open_cmd(self, mf: Mf):
		self.catalog_btn_text(mf.mf_alias)
		self.mf_open.emit(mf)

	def catalog_btn_text(self, text: str):
		self._full_text = text
		self._fit_button()

	def _fit_button(self):
		btn = self.button

		self.setUpdatesEnabled(False)
		try:
			btn.setText(self._full_text)
			natural = btn.sizeHint().width()

			if natural <= self.MAX_BTN_WIDTH:
				width = max(natural, self.MIN_BTN_WIDTH)
				shown = self._full_text
			else:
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
		finally:
			self.setUpdatesEnabled(True)

		self.updateGeometry()


class NoConnItem(LightHoverGroupBox):
	clicked = pyqtSignal(Mf)

	def __init__(self, mf: Mf):
		super().__init__()
		self.mf = mf

		self.setCursor(Qt.CursorShape.PointingHandCursor)

		self.content_layout = QVBoxLayout(self)
		self.content_layout.setContentsMargins(10, 5, 10, 5)
		self.content_layout.setSpacing(5)

		self.title_widget = TitleWidget(
			title=mf.mf_alias,
			title_svg=Static.COLOR_ICONS / "folder_pictogram.svg",
			sep=False
			)
		self.content_layout.addWidget(self.title_widget)

		self.mf_path_widget = WrapLabel(self, mf.mf_path)
		self.content_layout.addWidget(self.mf_path_widget)

	def mouseReleaseEvent(self, event):
		if event.button() == Qt.MouseButton.LeftButton:
			self.clicked.emit(self.mf)
		return super().mouseReleaseEvent(event)


class NoConnectionWin(UMainWindow):
	open_smb_win = pyqtSignal(Mf)
	WIDTH = 380

	def __init__(self, parent=None):
		super().__init__(parent)
		self.set_always_on_top()
		self.set_close_only()
		self.setWindowTitle(Lng.no_connection)
		self.setFixedWidth(self.WIDTH)

		card = DarkGroupBox()
		self.central_layout.addWidget(card)
		card_lay = QVBoxLayout(card)
		card_lay.setContentsMargins(5, 5, 5, 0)
		card_lay.setSpacing(5)

		title = TitleWidget(
			title=Lng.no_connection,
			descr=Lng.no_connection_descr,
			title_svg=Static.COLOR_ICONS / "yellow_warning.svg",
			sep=True,
		)
		title.set_margins(5, 0, 5, 0)
		card_lay.addWidget(title)
		card_lay.addSpacing(5)

		self.scroll_area = UScrollVerticalArea()
		card_lay.addWidget(self.scroll_area)

		self.scroll_widget = TransparentWidget()
		self.scroll_area.setWidget(self.scroll_widget)

		self.scroll_layout = QVBoxLayout(self.scroll_widget)
		self.scroll_layout.setContentsMargins(0, 5, 5, 5)
		self.scroll_layout.setSpacing(5)

		btn_wid = TransparentWidget()
		self.central_layout.addWidget(btn_wid)
		btn_lay = QHBoxLayout(btn_wid)
		btn_lay.setContentsMargins(0, 0, 0, 0)
		btn_lay.setSpacing(5)

		btn_lay.addStretch()

		smb_btn = ActiveButton(Lng.close)
		smb_btn.clicked.connect(self.deleteLater)
		btn_lay.addWidget(smb_btn)

		self.update_list()
		self.set_fixed_height_wraps()

	def update_list(self):
		self.clear_layout()
		self.fill_unavailable()
		if len(self.findChildren(NoConnItem)) == 0:
			self.deleteLater()

	def clear_layout(self):
		for i in self.findChildren(NoConnItem):
			i.deleteLater()

	def fill_unavailable(self):
		"""Обход Mf.items при открытии окна: список недоступных каталогов."""
		for mf in Mf.items:
			if RootProbe.is_available(mf.mf_path):
				continue
			item = NoConnItem(mf)
			item.clicked.connect(self.on_item_click)
			self.scroll_layout.addWidget(item)

		self.scroll_layout.addStretch()

	def on_item_click(self, mf: Mf):
		self.open_smb_win.emit(mf)

	def keyPressEvent(self, a0):
		if a0.key() == Qt.Key.Key_Escape:
			self.deleteLater()


class BarTop(TransparentFrame):
	connection_restored = pyqtSignal()   # все каталоги доступны, иконку можно скрыть
	open_settings_win = pyqtSignal()
	open_img_search_win = pyqtSignal()
	start_text_search = pyqtSignal()
	mf_open = pyqtSignal(Mf)
	mf_new = pyqtSignal()
	mf_edit = pyqtSignal(Mf)
	open_smb_win = pyqtSignal(tuple)

	def __init__(self):
		super().__init__()
		self.no_connection_win = NoConnItem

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
		self.catalog_widget.mf_edit.connect(self.mf_edit.emit)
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
		self.search_wid.setMaximumWidth(300)
		self.search_wid.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
		self.search_wid.reload_thumbnails.connect(self.start_text_search.emit)
		center_lay.addWidget(self.search_wid)

		# --- правая часть: подключения и настройки, прижаты к правому краю ---
		right = TransparentWidget()
		right_lay = QHBoxLayout(right)
		right_lay.setContentsMargins(0, 0, 0, 0)
		right_lay.setSpacing(0)

		right_lay.addStretch()

		self.no_connection_btn = SvgBg(Static.COLOR_ICONS / "yellow_warning.svg", 28, 14)
		self.no_connection_btn.clicked_.connect(self.open_no_connection_window)
		right_lay.addWidget(self.no_connection_btn)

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
		self.grid.addWidget(center, 0, 1)
		self.grid.addWidget(right, 0, 2)
		center.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
		center.setMaximumWidth(28 + 5 + 300)

		# одинаковый коэффициент растяжения у боковых колонок даёт точный центр
		self.grid.setColumnStretch(0, 1)
		self.grid.setColumnStretch(1, 2)
		self.grid.setColumnStretch(2, 1)

		self.setFixedHeight(30)
		for i in (self.img_search_btn, self.connect_btn, self.settings_btn):
			i.setFixedSize(self.height() - 2, self.height() - 2)
		self.search_wid.setFixedHeight(self.height() - 2)

		Lng._register_callback(self.update_langs)

	def update_langs(self):
		self.catalog_widget.text_widget.setText(Lng.catalog)
		self.search_wid.update_placeholder()

	def open_no_connection_window(self):
		# окно нужно только если есть недоступные каталоги; иначе сообщаем, что всё доступно
		if count_unavailable() == 0:
			self.connection_restored.emit()
			return
		self.no_connection_win = NoConnectionWin()
		self.no_connection_win.center_to_parent(self.window())
		self.no_connection_win.open_smb_win.connect(
			lambda mf: self.open_smb_win.emit((mf, self.update_no_conn_list))
		)
		self.no_connection_win.show()

	def mouseReleaseEvent(self, a0):
		self.setFocus()
		return super().mouseReleaseEvent(a0)

	def open_server_window(self):
		self.server_win = ServersWin()
		self.server_win.center_to_parent(self.window())
		self.server_win.show()

	def update_no_conn_list(self):
		try:
			self.no_connection_win.update_list()
		except RuntimeError:
			pass # окна нет или уничтожено