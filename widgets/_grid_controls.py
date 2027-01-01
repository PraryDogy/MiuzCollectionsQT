from PyQt6.QtCore import QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QFont, QFontMetrics, QIcon, QPainter
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import QHBoxLayout, QLayout, QVBoxLayout

from cfg import Dynamic, JsonData
from system.icon_cache import gray, register
from system.items import ReadableDateItem
from system.lang import Lng

from ._base_widgets import (FlowLayout, TagWidget, TransparentFrame,
                            TransparentWidget, UMenu, UPushButton, USep,
                            UTabBar)


class NewBanner(TagWidget):
	clicked = pyqtSignal()

	def __init__(self):
		super().__init__("")
		self._count = 0
		self.text_widget.set_elide(False)
		self.text_widget.setMaximumWidth(400)
		self.set_qss_style(TagWidget.qss_green)
		self.h_lay.setContentsMargins(10, 5, 10, 5)
		self.setMinimumHeight(0)
		self.setMaximumHeight(50)
		self.hide()

	def set_count(self, count: int):
		self._count = count
		if count <= 0:
			self.hide()
			return
		if count > 99:
			cnt = "99+"
		else:
			cnt = count
		self.text_widget.setText(Lng.new_images_count.format(count=cnt))
		self.show()

	def update_langs(self):
		if self._count > 0:
			self.text_widget.setText(Lng.new_images_count.format(count=self._count))

	def mouseReleaseEvent(self, event):
		if event.button() == Qt.MouseButton.LeftButton:
			self.clicked.emit()
		super().mouseReleaseEvent(event)


class UpBtn(TransparentFrame):
	scroll_to_top = pyqtSignal()

	def __init__(self, parent=None):
		super().__init__(parent)
		self.setObjectName("UpBtn")
		# self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
		self.setCursor(Qt.CursorShape.PointingHandCursor)
		self.setFixedSize(40, 40)
		self._pending = 0
		self.count = 0

		lay = QVBoxLayout(self)
		lay.setContentsMargins(0, 0, 0, 0)
		lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

		self.svg = QSvgWidget(str(gray("arrow_up.svg")))
		self.svg.setFixedSize(20, 20)
		self.svg.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
		lay.addWidget(self.svg)

		register(self.svg, "arrow_up.svg")

	def update_langs(self):
		self.setToolTip(Lng.x_new_images.format(count=self.count) if self.count else "")

	def set_pending(self, count: int):
		self._pending = count
		self.count = count
		self.setToolTip(Lng.x_new_images.format(count=count) if count else "")
		self.update()

	def paintEvent(self, event):
		super().paintEvent(event)
		if not self._pending:
			return
		text = str(self._pending) if self._pending < 100 else "99+"
		p = QPainter(self)
		p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
		font = QFont(p.font())
		font.setBold(True)
		font.setPointSizeF(max(7.0, font.pointSizeF() * 0.75))
		p.setFont(font)
		fm = p.fontMetrics()
		w = max(16, fm.horizontalAdvance(text) + 8)
		h = fm.height() + 2
		rect = QRect(self.width() - w, 0, w, h)
		p.setPen(Qt.PenStyle.NoPen)
		p.setBrush(QColor(200, 60, 60))
		p.drawRoundedRect(rect, h / 2, h / 2)
		p.setPen(QColor(255, 255, 255))
		p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
		p.end()

	def mouseReleaseEvent(self, event):
		if event.button() == Qt.MouseButton.LeftButton:
			self.scroll_to_top.emit()
		super().mouseReleaseEvent(event)


class GridModeBar(UTabBar):
	pass


class GridModeTabBar(GridModeBar):
	load_st_grid = pyqtSignal()

	def __init__(self):
		super().__init__()
		# self.setExpanding(False)        # вкладки по ширине текста, а не на всю строку
		self.setDrawBase(False)         # без линии под вкладками
		self.setUsesScrollButtons(False)
		# self.setFocusPolicy(Qt.FocusPolicy.NoFocus)   # стрелки не отнимаем у сетки

		self.setElideMode(Qt.TextElideMode.ElideNone)
		# self.setMinimumWidth(self.sizeHint().width())

		for index, text, icon in self._mode_texts():
			self.addTab(text)           # индекс вкладки совпадает с режимом: 0, 1, 2
			self.setTabIcon(index, QIcon(icon))
			self.setTabToolTip(index, text)

		self.setCurrentIndex(JsonData.view_mode)
		self.currentChanged.connect(self._on_current_changed)

	def _mode_texts(self) -> dict[int, str]:
		grid_1 = "grid_view_1.svg"
		grid_2 = "grid_view_2.svg"
		list_view = "list_view.svg"

		for i in (grid_1, grid_2, list_view):
			register(self, i)

		# return (
		# 	(0, Lng.grid_one, gray(grid_1)),
		# 	(1, Lng.grid_two, gray(grid_2)),
		# 	(2, Lng.list_view, gray(list_view)),
		# )

		return (
			(0, "", gray(grid_1)),
			(1, "", gray(grid_2)),
			(2, "", gray(list_view)),
		)

	def _on_current_changed(self, index: int):
		if index < 0 or index == JsonData.view_mode:
			return
		JsonData.view_mode = index
		self.load_st_grid.emit()
		JsonData.write_json_data()

	def update_langs(self):
		for index, text , icon in self._mode_texts():
			self.setTabText(index, text)
			self.setTabToolTip(index, text)



class GridModeWidget(UPushButton):
	load_st_grid = pyqtSignal()

	def __init__(self):
		self.MODES = self._mode_texts()

		current = JsonData.view_mode
		super().__init__(self.MODES[current])

		self.setIcon(QIcon(str(gray("view_mode.svg"))))
		register(self, "view_mode.svg")

		self.menu_ = UMenu(parent=self)
		self.setMenu(self.menu_)

		self.actions_ = {}
		for mode, text in self.MODES.items():
			act = QAction(text, self.menu_)
			act.triggered.connect(lambda _, m=mode: self.change_mode(m))
			self.menu_.addAction(act)
			self.actions_[mode] = act

		self.actions_[current].setChecked(True)

		self._fix_width()

	@staticmethod
	def _mode_texts() -> dict[int, str]:
		return {
			0: Lng.captions_on,
			1: Lng.captions_off,
			2: Lng.list_view,
		}

	def _fix_width(self):
		metrics = QFontMetrics(self.font())
		text_width = max(metrics.horizontalAdvance(text) for text in self.MODES.values())
		self.setFixedWidth(text_width + 55 + self.iconSize().width())

	def update_langs(self):
		self.MODES = self._mode_texts()
		for mode, act in self.actions_.items():
			act.setText(self.MODES[mode])
		self.setText(self.MODES[JsonData.view_mode])
		self._fix_width()

	def change_mode(self, value: int):
		JsonData.view_mode = value
		self.setText(self.MODES[value])
		self.load_st_grid.emit()
		JsonData.write_json_data()


class GridSortWidget(TransparentWidget):
	load_st_grid = pyqtSignal()

	def __init__(self):
		super().__init__()

		self.sort_icon = QIcon(str(gray("sort 2.svg")))

		self.h_lay = QHBoxLayout(self)
		self.h_lay.setContentsMargins(0, 0, 0, 0)
		self.h_lay.setSpacing(5)
		self.h_lay.setAlignment(Qt.AlignmentFlag.AlignVCenter)

		self.button = UPushButton("")
		self.button.setIcon(self.sort_icon)
		self.h_lay.addWidget(self.button)

		register(self.button, "sort 2.svg")

		self.button_menu = UMenu(parent=self)
		self.button.setMenu(self.button_menu)

		self.mod_action = QAction(Lng.sort_by_mod, self.button_menu)
		self.mod_action.triggered.connect(lambda: self.sort_btn_cmd(True))
		self.button_menu.addAction(self.mod_action)

		self.recent_action = QAction(Lng.sort_by_recent, self.button_menu)
		self.recent_action.triggered.connect(lambda: self.sort_btn_cmd(False))
		self.button_menu.addAction(self.recent_action)

		self.update_langs()

		Lng._register_callback(self.update_langs)

	def update_langs(self):
		# Обновляем пункты меню
		self.mod_action.setText(Lng.sort_by_mod)
		self.recent_action.setText(Lng.sort_by_recent)

		# Обновляем текст кнопки и её ширину
		text = Lng.sort_by_mod if Dynamic.sort_by_mod_enabled else Lng.sort_by_recent
		self.button.setText(text)

		metrics = QFontMetrics(self.button.font())
		text_width = max(
			metrics.horizontalAdvance(Lng.sort_by_mod),
			metrics.horizontalAdvance(Lng.sort_by_recent)
		)

		# Запас под иконку и стрелку меню
		self.button.setFixedWidth(text_width + 55)

	def sort_btn_cmd(self, value: bool):
		Dynamic.sort_by_mod_enabled = value
		self.update_langs()
		self.load_st_grid.emit()


class GridFiltersWidget(TransparentWidget):
	open_filters_win = pyqtSignal()

	def __init__(self):
		super().__init__()

		self.sort_icon = QIcon(str(gray("filters.svg")))

		self.h_lay = QHBoxLayout(self)
		self.h_lay.setContentsMargins(0, 0, 0, 0)

		self.button = UPushButton(Lng.filters)
		self.button.clicked.connect(self.open_filters_win.emit)
		self.button.setIcon(self.sort_icon)
		self.h_lay.addWidget(self.button)
		register(self.button, "filters.svg")


class ControlsWrapper(TransparentWidget):
	def __init__(self, layout: QLayout, spacing: int):
		super().__init__()
		self.content_layout: QLayout = layout(self)
		self.content_layout.setContentsMargins(5, 0, 5, 0)
		self.content_layout.setSpacing(spacing)


class GridControlsWidget(ControlsWrapper):
	# Общий сигнал, который будет срабатывать при изменении сортировки или фильтров
	load_st_grid = pyqtSignal()
	open_filters_win = pyqtSignal()

	def __init__(self):
		super().__init__(QHBoxLayout, 10)

		self.grid_tabs = GridModeTabBar()
		# self.grid_mode_widget = GridModeWidget()
		self.sort_widget = GridSortWidget()
		self.filters_widget = GridFiltersWidget()

		self.content_layout.addWidget(self.grid_tabs)
		# self.content_layout.addWidget(self.grid_mode_widget)
		self.content_layout.addWidget(self.sort_widget)
		self.content_layout.addWidget(self.filters_widget)

		self.grid_tabs.load_st_grid.connect(self.load_st_grid.emit)
		# self.grid_mode_widget.load_st_grid.connect(self.load_st_grid.emit)
		self.sort_widget.load_st_grid.connect(self.load_st_grid.emit)
		self.filters_widget.open_filters_win.connect(self.open_filters_win.emit)

		self.content_layout.addStretch()

	def update_langs(self):
		self.grid_tabs.update_langs()
		# self.grid_mode_widget.update_langs()
		self.sort_widget.update_langs()
		self.filters_widget.button.setText(Lng.filters)


class GridTag(TagWidget):
	RIGHT_ICON = "cancel_solid_offset.svg"

	def __init__(self, text: str, l_icon: str):
		# l_icon: имя серой иконки из GRAY_ICONS, например "calendar.svg"
		super().__init__(text, gray(l_icon), gray(self.RIGHT_ICON))
		self.set_qss_style(self.qss_green)
		self.right_svg_widget.setFixedSize(12, 12)

		# перекраска при смене темы: обе иконки серые, значит обе регистрируем
		register(self.left_svg_widget, l_icon)
		register(self.right_svg_widget, self.RIGHT_ICON)

	def update_lang(self):
		raise Exception("забыл переназначить update lang")


class GridDatesTag(GridTag):
	def __init__(self):
		super().__init__(self.get_date(), "calendar.svg")
		self.right_svg_clicked.connect(self.reset_dates)
		self.text_widget.setMaximumWidth(250)

	def reset_dates(self, *args):
		Dynamic.py_date_start = None
		Dynamic.py_date_end = None

	def get_date(self):
		item = ReadableDateItem()
		return item.get_full_date_row(Dynamic.py_date_start, Dynamic.py_date_end)

	def update_langs(self):
		date = self.get_date()
		self.text_widget.setText(date)


class GridWordTag(GridTag):
	def __init__(self, text: str):
		super().__init__(text, "tags.svg")
		self.right_svg_clicked.connect(self.remove_word_tag)

	def remove_word_tag(self, *args):
		Dynamic.word_tags_list.remove(self.text_widget.text())

	def update_langs(self):
		pass


class GridFavTag(GridTag):
	def __init__(self):
		super().__init__(Lng.favorites, "star.svg")
		self.right_svg_clicked.connect(self.disable_fav_tag)

	def disable_fav_tag(self, *args):
		Dynamic.favs_tag_enabled = False

	def update_langs(self):
		self.text_widget.setText(Lng.favorites)


class GridNoSubfoldersTag(GridTag):
	def __init__(self):
		super().__init__(Lng.without_subfolders, "folder.svg")
		self.right_svg_clicked.connect(self.disable_subfolders_tag)

	def disable_subfolders_tag(self, *args):
		Dynamic.no_subfolders_tag_enabled = False

	def update_langs(self):
		self.text_widget.setText(Lng.without_subfolders)


class GridTextSearchTag(GridTag):
	def __init__(self):
		text = ", ".join(Dynamic.search_words_list)
		if len(text) > 20:
			short_text = f"{text[:8]}...{text[-8:]}"
		else:
			short_text = text
		super().__init__(short_text, "text_edit.svg")
		self.setToolTip(text)

	def update_langs(self):
		pass


class GridImgSearchTag(GridTag):
	def __init__(self):
		super().__init__(Lng.image_search, "camera.svg")

	def update_langs(self):
		self.text_widget.setText(Lng.image_search)


class ResetTag(GridTag):
	def __init__(self):
		super().__init__(text=Lng.reset_all, l_icon=gray("restore.svg"))
		self.right_svg_widget.deleteLater()

	def update_langs(self):
		self.text_widget.setText(Lng.reset_all)


class NotFoundTag(GridTag):
	def __init__(self, words: list[str]):
		super().__init__(Lng.not_found_count.format(count=len(words)), "text_edit.svg")
		self._words = words
		self.set_qss_style(self.qss_yellow)
		self.setToolTip(", ".join(words))
		# крестика нет: тег сбрасывается вместе с поиском
		self.right_svg_widget.deleteLater()

	def update_langs(self):
		self.text_widget.setText(Lng.not_found_count.format(count=len(self._words)))


class ShowTogetherTag(GridTag):
	def __init__(self):
		super().__init__(Lng.show_together, "images.svg")

	def update_langs(self):
		self.text_widget.setText(Lng.show_together)


class TagsWidget(ControlsWrapper):
	load_st_grid = pyqtSignal()
	open_filters_win = pyqtSignal()
	clear_word_search = pyqtSignal()
	open_word_search = pyqtSignal()
	clear_img_search = pyqtSignal()
	open_img_search = pyqtSignal()
	reset_all_filters = pyqtSignal()
	open_not_found = pyqtSignal()

	def __init__(self, parent=None):
		super().__init__(FlowLayout, 7)
		self._not_found_words: list[str] = []
		self._create_tags()

	@staticmethod
	def _has_filters() -> bool:
		return any((
			Dynamic.py_date_start,
			Dynamic.py_date_end,
			Dynamic.word_tags_list,
			Dynamic.favs_tag_enabled,
			Dynamic.no_subfolders_tag_enabled,
			Dynamic.search_words_list,
			Dynamic.img_search_thumb_paths,
			Dynamic.show_together,
		))

	def _clear_show_together(self):
		Dynamic.show_together = set()
		self.load_st_grid.emit()

	def _create_tags(self):
		if Dynamic.search_words_list:
			tag = GridTextSearchTag()
			tag.right_svg_clicked.connect(self.clear_word_search.emit)
			tag.clicked.connect(self.open_word_search.emit)
			self.content_layout.addWidget(tag)

		if self._not_found_words:
			tag = NotFoundTag(self._not_found_words)
			tag.clicked.connect(self.open_not_found.emit)
			self.content_layout.addWidget(tag)

		if Dynamic.img_search_thumb_paths:
			tag = GridImgSearchTag()
			tag.right_svg_clicked.connect(self.clear_img_search.emit)
			tag.clicked.connect(self.open_img_search.emit)
			self.content_layout.addWidget(tag)

		if Dynamic.favs_tag_enabled:
			tag = GridFavTag()
			tag.right_svg_clicked.connect(self.load_st_grid.emit)
			tag.clicked.connect(self.open_filters_win.emit)
			self.content_layout.addWidget(tag)

		if Dynamic.no_subfolders_tag_enabled:
			tag = GridNoSubfoldersTag()
			tag.right_svg_clicked.connect(self.load_st_grid.emit)
			tag.clicked.connect(self.open_filters_win.emit)
			self.content_layout.addWidget(tag)

		if Dynamic.show_together:
			tag = ShowTogetherTag()
			tag.right_svg_clicked.connect(self._clear_show_together)
			self.content_layout.addWidget(tag)

		if Dynamic.py_date_start or Dynamic.py_date_end:
			tag = GridDatesTag()
			tag.right_svg_clicked.connect(self.load_st_grid.emit)
			tag.clicked.connect(self.open_filters_win.emit)
			self.content_layout.addWidget(tag)

		if Dynamic.word_tags_list:
			for word in Dynamic.word_tags_list:
				tag = GridWordTag(word)
				tag.right_svg_clicked.connect(self.load_st_grid.emit)
				tag.clicked.connect(self.open_filters_win.emit)
				self.content_layout.addWidget(tag)

		if self._has_filters():
			self.tag_reset = ResetTag()
			self.tag_reset.set_qss_style(TagWidget.qss_red)
			self.tag_reset.clicked.connect(self.reset_all_filters.emit)
			self.content_layout.addWidget(self.tag_reset)
			register(self.tag_reset.left_svg_widget, "restore.svg")

			m = self.content_layout.contentsMargins()
			self.content_layout.setContentsMargins(m.left(), m.top(), m.right(), 10)

	def update_langs(self):
		for i in self.findChildren(TagWidget):
			i.update_langs()

	def refresh(self):
		while self.content_layout.count():
			item = self.content_layout.takeAt(0)
			if item.widget():
				item.widget().deleteLater()
		self._create_tags()

	def set_not_found(self, words: list[str]):
		if words != self._not_found_words:
			self._not_found_words = list(words)
			self.refresh()

	def hasHeightForWidth(self):
		return True

	def heightForWidth(self, width):
		return self.content_layout.heightForWidth(width)

	def sizeHint(self):
		width = self.parentWidget().width() if self.parentWidget() else 500
		return QSize(width, self.heightForWidth(width))


class GridToolBar(TransparentWidget):
	open_filters_win = pyqtSignal()
	load_st_grid = pyqtSignal()
	open_img_search = pyqtSignal()
	open_word_search = pyqtSignal()
	clear_img_search = pyqtSignal()
	clear_word_search = pyqtSignal()
	reset_all_filters = pyqtSignal()
	open_not_found = pyqtSignal()
	show_pending = pyqtSignal()
	empty_clicked = pyqtSignal()
	context_requested = pyqtSignal(object)   # QContextMenuEvent

	def __init__(self):
		super().__init__()
		self.content_layout = QVBoxLayout(self)
		self.content_layout.setContentsMargins(0, 5, 0, 5)
		self.content_layout.setSpacing(10)

		self.grid_controls_widget = GridControlsWidget()
		self.grid_controls_widget.open_filters_win.connect(self.open_filters_win.emit)
		self.grid_controls_widget.load_st_grid.connect(self.load_st_grid.emit)
		self.content_layout.addWidget(self.grid_controls_widget)

		if TagsWidget._has_filters():
			sep_wid = TransparentFrame()
			self.content_layout.addWidget(sep_wid)
			sep_lay = QVBoxLayout(sep_wid)
			sep_lay.setContentsMargins(10, 0, 10, 0)
			sep_lay.setSpacing(0)
			sep_lay.addWidget(USep())

			self.tags_widget = TagsWidget()
			self.tags_widget.open_filters_win.connect(self.open_filters_win.emit)
			self.tags_widget.load_st_grid.connect(self.load_st_grid.emit)
			self.tags_widget.open_img_search.connect(self.open_img_search.emit)
			self.tags_widget.open_word_search.connect(self.open_word_search.emit)
			self.tags_widget.clear_img_search.connect(self.clear_img_search.emit)
			self.tags_widget.clear_word_search.connect(self.clear_word_search.emit)
			self.tags_widget.reset_all_filters.connect(self.reset_all_filters.emit)
			self.tags_widget.open_not_found.connect(self.open_not_found.emit)
			self.content_layout.addWidget(self.tags_widget)

		self.new_banner = NewBanner()
		self.new_banner.clicked.connect(self.show_pending.emit)
		self.content_layout.addWidget(self.new_banner, alignment=Qt.AlignmentFlag.AlignCenter)

		Lng._register_callback(self.update_langs)

	def update_langs(self):
		self.grid_controls_widget.update_langs()
		if hasattr(self, "tags_widget"):
			self.tags_widget.update_langs()
		self.new_banner.update_langs()

	def get_filter_widget(self):
		return self.grid_controls_widget.filters_widget

	def set_banner_count(self, pending: int):
		self.new_banner.set_count(pending)

	def mousePressEvent(self, event):
		# клик дошёл до самого тулбара, значит попал в пустое место:
		# дочерние виджеты (кнопки, теги, баннер) принимают свои клики сами
		if event.button() == Qt.MouseButton.LeftButton:
			self.empty_clicked.emit()
		super().mousePressEvent(event)

	def contextMenuEvent(self, event):
		# событие дошло до самого тулбара, значит это пустое место:
		# кнопки и теги обрабатывают правый клик сами
		self.context_requested.emit(event)
		event.accept()