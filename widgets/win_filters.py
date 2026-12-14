from PyQt6.QtCore import QDate, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QIcon
from PyQt6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout

from cfg import Dynamic, JsonData, Static
from system.icon_cache import gray
from system.items import Filters, ReadableDateItem
from system.lang import Lng

from ._base_widgets import (ActiveButton, DarkGroupBox, ConfirmWin, FlowLayout,
                            TagWidget, TitleWidget, TransparentLabel,
                            TransparentWidget, ULineEdit,
                            UMainWindow, UMenu, UPushButton, WrapLabel)
from .win_calendar import WinCalendar


def _to_qdate(py_date):
	return QDate(py_date.year, py_date.month, py_date.day) if py_date else None


class InputTextWin(UMainWindow):
	ok_clicked = pyqtSignal(str)

	def __init__(self, title: str, description: str):
		super().__init__()
		self.set_always_on_top()
		self.set_close_only()
		self.setWindowTitle(title)
		self.show_titlebar_sep()
		self.central_layout.setSpacing(5)

		text = " " + description
		self.description_label = WrapLabel(self, text)
		self.description_label.setAlignment(Qt.AlignmentFlag.AlignLeft)
		self.description_label.set_style("gray", "regular", "regular")
		self.central_layout.addWidget(self.description_label)

		self.line_edit_widget = ULineEdit()
		self.line_edit_widget.setPlaceholderText(Lng.input_text)
		self.central_layout.addWidget(self.line_edit_widget)

		self.central_layout.addSpacing(5)

		btn_widget = TransparentWidget()
		self.central_layout.addWidget(btn_widget)

		btn_layout = QHBoxLayout(btn_widget)
		btn_layout.setContentsMargins(0, 0, 0, 0)
		btn_layout.setSpacing(5)

		reset_btn = UPushButton(Lng.reset)
		reset_btn.clicked.connect(self.line_edit_widget.clear)
		btn_layout.addWidget(reset_btn)

		btn_layout.addStretch()

		self.cancel_btn = UPushButton(Lng.close)
		self.cancel_btn.clicked.connect(self.deleteLater)
		btn_layout.addWidget(self.cancel_btn)

		self.ok_btn = ActiveButton(Lng.apply)
		self.ok_btn.clicked.connect(self.ok_clicked_cmd)
		btn_layout.addWidget(self.ok_btn)

		self.setFixedWidth(300)
		self.set_fixed_height_wraps()

	def ok_clicked_cmd(self):
		text = self.line_edit_widget.text()
		text = text.strip().replace("\n", " ")
		self.ok_clicked.emit(text)
		self.deleteLater()

	def keyPressEvent(self, a0):
		if a0.key() == Qt.Key.Key_Escape:
			self.deleteLater()
		elif a0.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
			self.ok_clicked_cmd()
		return super().keyPressEvent(a0)


class WinFiltersTitleWidget(TitleWidget):
	reset_clicked = pyqtSignal()

	def __init__(self, title, title_svg):
		super().__init__(title=title, title_svg=title_svg)

		self.reset_button = UPushButton(Lng.reset)
		self.reset_button.clicked.connect(self.reset_clicked.emit)
		self.add_title_button(self.reset_button)
		self.set_margins(0, 0, 0, 0)


class CalendarTag(TagWidget):
	def __init__(self):
		super().__init__(Lng.not_selected)
		self.adjustSize()
		self.setFixedWidth(self.width())


class DatesWidget(DarkGroupBox):
	load_st_grid = pyqtSignal()
	readable_date = None

	def __init__(self, parent=None):
		super().__init__(parent)

		_today = QDate.currentDate()
		self.readable_date_wid = ReadableDateItem(JsonData.lng_index)

		self.dates_dict = {
			(_today, _today): Lng.preset_today,
			(_today.addDays(-1), _today.addDays(-1)): Lng.preset_yesterday,
			(_today.addDays(-7), _today): Lng.preset_week,
			(_today.addDays(-14), _today): Lng.preset_two_weeks,
			(_today.addMonths(-1), _today): Lng.preset_month,
			(_today.addYears(-1), _today): Lng.preset_year,
		}

		self.main_layout = QVBoxLayout(self)
		self.main_layout.setContentsMargins(5, 5, 5, 5)
		self.main_layout.setSpacing(7)

		self.title_widget = WinFiltersTitleWidget(Lng.dates_management, Static.COLOR_ICONS / "calendar.svg")
		self.title_widget.reset_clicked.connect(self.reset_dates)
		self.main_layout.addWidget(self.title_widget)

		dynamic_container = TransparentWidget()
		dynamic_container_lay = QHBoxLayout(dynamic_container)
		dynamic_container_lay.setContentsMargins(0, 0, 0, 0)
		dynamic_container_lay.setSpacing(5)

		self.dynamic_label = TransparentLabel(Lng.selected_dates)
		dynamic_container_lay.addWidget(self.dynamic_label)

		self.main_layout.addWidget(dynamic_container)
		self.main_layout.addSpacing(5)

		self.preset_menu = UMenu(parent=self)

		for qdates, text in self.dates_dict.items():
			action = QAction(text, self.preset_menu)
			action.triggered.connect(
				lambda _, d=qdates: self.apply_dates(d[0], d[1])
			)
			self.preset_menu.addAction(action)

		self.date_btns_widget = TransparentWidget()
		self.date_btns_layout = QHBoxLayout(self.date_btns_widget)
		self.date_btns_layout.setContentsMargins(0, 0, 0, 0)
		self.date_btns_layout.setSpacing(5)

		dates_btn = UPushButton(Lng.period)
		dates_btn.setMenu(self.preset_menu)
		self.date_btns_layout.addWidget(dates_btn)

		self.date_btns_layout.addSpacing(10)

		from_label = TransparentLabel(Lng.start_date)
		from_label.set_style("gray", "regular", "regular")
		self.date_btns_layout.addWidget(from_label)

		self.left_calendar_tag = CalendarTag()
		self.left_calendar_tag.clicked.connect(lambda: self.show_calendar_win("start"))
		self.date_btns_layout.addWidget(self.left_calendar_tag)

		self.date_btns_layout.addSpacing(10)

		to_label = TransparentLabel(Lng.end_date)
		to_label.set_style("gray", "regular", "regular")
		self.date_btns_layout.addWidget(to_label)

		self.right_calendar_tag = CalendarTag()
		self.right_calendar_tag.clicked.connect(lambda: self.show_calendar_win("end"))
		self.date_btns_layout.addWidget(self.right_calendar_tag)

		self.date_btns_layout.addStretch(1)
		self.main_layout.addWidget(self.date_btns_widget)

		self.refresh_labels()

	# --- состояние берём напрямую из Dynamic ---

	@staticmethod
	def current_start() -> QDate | None:
		return _to_qdate(Dynamic.py_date_start)

	@staticmethod
	def current_end() -> QDate | None:
		return _to_qdate(Dynamic.py_date_end)

	def is_all_time(self) -> bool:
		return Dynamic.py_date_start is None and Dynamic.py_date_end is None

	def date_digits(self, q_date: QDate) -> str:
		return q_date.toString("dd.MM.yyyy")

	# --- применение ---

	def apply_dates(self, start: QDate | None, end: QDate | None):
		"""Единственная точка записи дат в Dynamic."""
		new_start = start.toPyDate() if start else None
		new_end = end.toPyDate() if end else None

		if new_start == Dynamic.py_date_start and new_end == Dynamic.py_date_end:
			return

		Dynamic.py_date_start = new_start
		Dynamic.py_date_end = new_end
		self.refresh_labels()
		self.load_st_grid.emit()

	def clear_dates(self) -> bool:
		"""Сбрасывает даты без сигнала. Возвращает True, если что-то было применено."""
		applied = bool(Dynamic.py_date_start or Dynamic.py_date_end)
		Dynamic.py_date_start = None
		Dynamic.py_date_end = None
		self.refresh_labels()
		return applied

	def reset_dates(self):
		if self.clear_dates():
			self.load_st_grid.emit()

	# --- календарь ---

	def show_calendar_win(self, flag: str):
		qdate = self.current_start() if flag == "start" else self.current_end()
		self.calendar_win = WinCalendar(qdate)
		self.calendar_win.center_to_parent(self.window())
		self.calendar_win.date_selected.connect(
			lambda date, f=flag: self._on_calendar_date(f, date)
		)
		self.calendar_win.show()

	def _on_calendar_date(self, flag: str, date: QDate):
		# вызывается только по кнопке «Применить» в календаре
		start, end = self.current_start(), self.current_end()
		new_date = date if date.isValid() else None

		if flag == "start":
			start = new_date
		else:
			end = new_date

		if start is not None and end is not None and start > end:
			if flag == "start":
				end = start
			else:
				start = end

		self.apply_dates(start, end)

	# --- отрисовка ---

	def refresh_labels(self):
		self.set_date_buttons_text()
		self.update_readable_date_label()

	def set_date_buttons_text(self):
		empty_text = Lng.not_selected
		start, end = self.current_start(), self.current_end()

		if start is None:
			self.left_calendar_tag.text_widget.setText(empty_text)
			self.left_calendar_tag.set_qss_style(self.left_calendar_tag.qss_gray)
		else:
			self.left_calendar_tag.text_widget.setText(self.date_digits(start))
			self.left_calendar_tag.set_qss_style(self.left_calendar_tag.qss_green)

		if end is None:
			self.right_calendar_tag.text_widget.setText(empty_text)
			self.right_calendar_tag.set_qss_style(self.right_calendar_tag.qss_gray)
		else:
			self.right_calendar_tag.text_widget.setText(self.date_digits(end))
			self.right_calendar_tag.set_qss_style(self.right_calendar_tag.qss_green)

	def update_readable_date_label(self):
		start, end = self.current_start(), self.current_end()

		if self.is_all_time():
			text = Lng.all_time
		elif start is not None and end is not None and (start, end) in self.dates_dict:
			text = self.dates_dict[start, end]
		elif start is not None and end is None:
			text = Lng.date_from.format(date=self.readable_date_wid.get_readable_date(start))
		elif start is None and end is not None:
			text = Lng.date_to.format(date=self.readable_date_wid.get_readable_date(end))
		else:
			str_from = self.readable_date_wid.get_readable_date(start)
			str_to = self.readable_date_wid.get_readable_date(end)
			text = Lng.date_from_to.format(date_start=str_from, date_end=str_to)

		DatesWidget.readable_date = text.lower()
		self.dynamic_label.setText(f"{Lng.selected_dates}: {text.lower()}")


class FavTag(TagWidget):
	changed = pyqtSignal()

	def __init__(self):
		super().__init__(Lng.favorites, gray("star.svg"))
		self.clicked.connect(self.toggle_fav)
		self.refresh_style()

	def refresh_style(self):
		self.set_qss_style(self.qss_green if Dynamic.favs_tag_enabled else self.qss_gray)

	def toggle_fav(self, *args):
		Dynamic.favs_tag_enabled = not Dynamic.favs_tag_enabled
		self.refresh_style()
		self.changed.emit()


class SubfoldersTag(TagWidget):
	changed = pyqtSignal()

	def __init__(self):
		super().__init__(Lng.without_subfolders, gray("folder.svg"))
		self.clicked.connect(self.toggle_subfolders)
		self.refresh_style()

	def refresh_style(self):
		self.set_qss_style(self.qss_green if Dynamic.no_subfolders_tag_enabled else self.qss_gray)

	def toggle_subfolders(self, *args):
		Dynamic.no_subfolders_tag_enabled = not Dynamic.no_subfolders_tag_enabled
		self.refresh_style()
		self.changed.emit()


class WordTag(TagWidget):
	changed = pyqtSignal()

	def __init__(self, text: str):
		super().__init__(text, gray("tags.svg"), gray("trash.svg"))
		self.word = text
		self.clicked.connect(self.toggle_word_tag)
		self.refresh_style()

	def refresh_style(self):
		self.set_qss_style(self.qss_green if self.word in Dynamic.word_tags_list else self.qss_gray)

	def toggle_word_tag(self, *args):
		if self.word in Dynamic.word_tags_list:
			Dynamic.word_tags_list.remove(self.word)
		else:
			Dynamic.word_tags_list.append(self.word)
		self.refresh_style()
		self.changed.emit()


class StandartTags(TransparentWidget):
	load_st_grid = pyqtSignal()

	def __init__(self, parent=None):
		super().__init__(parent)

		self.flow_layout = FlowLayout(self, spacing=7)
		self.flow_layout.setContentsMargins(0, 0, 0, 0)
		self._create_tags()

	def _create_tags(self):
		self.fav_tag = FavTag()
		self.fav_tag.changed.connect(self.load_st_grid.emit)
		self.flow_layout.addWidget(self.fav_tag)

		self.subfolders_tag = SubfoldersTag()
		self.subfolders_tag.changed.connect(self.load_st_grid.emit)
		self.flow_layout.addWidget(self.subfolders_tag)


class UserTags(TransparentWidget):
	load_st_grid = pyqtSignal()

	def __init__(self, parent=None):
		super().__init__(parent)

		policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
		policy.setHeightForWidth(True)
		self.setSizePolicy(policy)

		self.flow_layout = FlowLayout(self, spacing=7)
		self.flow_layout.setContentsMargins(0, 0, 0, 0)
		self._create_tags()

	def _create_tags(self):
		for word in Filters.items:
			tag = WordTag(word)
			tag.changed.connect(self.load_st_grid.emit)
			tag.right_svg_clicked.connect(lambda w=tag: self.show_remove_tag_win(w))
			self.flow_layout.addWidget(tag)

	def refresh_styles(self):
		for tag in self.findChildren(WordTag):
			tag.refresh_style()

	def show_text_win(self):

		def ok_clicked(text: str):
			if text and text not in Filters.items:
				Filters.items.append(text)
				Filters.write_json_data()
				self.flow_layout.clear()
				self._create_tags()

		self.text_win = InputTextWin(
			title=Lng.new_tag,
			description=Lng.choose_tag_name
		)
		self.text_win.setWindowTitle(Lng.new_tag)
		self.text_win.center_to_parent(self.window())
		self.text_win.ok_clicked.connect(ok_clicked)
		self.text_win.show()

	def show_remove_tag_win(self, widget: WordTag):

		def ok_clicked():
			text = widget.word
			Filters.items.remove(text)
			Filters.write_json_data()

			# удаление тега необратимо, поэтому убираем его из применённых
			if text in Dynamic.word_tags_list:
				Dynamic.word_tags_list.remove(text)
				self.load_st_grid.emit()
			widget.deleteLater()

		self.confirm = ConfirmWin(Lng.remove_tag_question, "red", "yellow")
		self.confirm.confirm_btn.setText(Lng.remove_tag_confirm)
		self.confirm.ok_clicked.connect(ok_clicked)
		self.confirm.center_to_parent(self.window())
		self.confirm.show()

	def hasHeightForWidth(self):
		return True

	def heightForWidth(self, width):
		return self.flow_layout.heightForWidth(width)

	def sizeHint(self):
		width = self.parentWidget().width() if self.parentWidget() else 500
		return QSize(width, self.heightForWidth(width))


class TagsWidget(DarkGroupBox):
	load_st_grid = pyqtSignal()

	def __init__(self):
		super().__init__()

		self.v_lay = QVBoxLayout(self)
		self.v_lay.setContentsMargins(5, 5, 5, 5)
		self.v_lay.setSpacing(7)

		self.title_widget = WinFiltersTitleWidget(Lng.tag_management, Static.COLOR_ICONS / "tags.svg")
		self.title_widget.reset_clicked.connect(self.reset_tags)
		self.v_lay.addWidget(self.title_widget)

		st_tags_title = TransparentLabel(Lng.standart_tags)
		st_tags_title.set_style("gray", "regular", "regular")
		self.v_lay.addWidget(st_tags_title)

		self.standart_tags = StandartTags()
		self.standart_tags.load_st_grid.connect(self.load_st_grid.emit)
		self.v_lay.addWidget(self.standart_tags)

		user_tags_title = TransparentLabel(Lng.user_tags)
		user_tags_title.set_style("gray", "regular", "regular")
		self.v_lay.addWidget(user_tags_title)

		self.user_tags = UserTags()
		self.user_tags.load_st_grid.connect(self.load_st_grid.emit)
		self.v_lay.addWidget(self.user_tags)

	@staticmethod
	def tags_applied_in_dynamic() -> bool:
		return bool(
			Dynamic.favs_tag_enabled
			or Dynamic.no_subfolders_tag_enabled
			or Dynamic.word_tags_list
		)

	def clear_tags(self) -> bool:
		"""Сбрасывает теги без сигнала. Возвращает True, если что-то было применено."""
		applied = self.tags_applied_in_dynamic()
		Dynamic.favs_tag_enabled = False
		Dynamic.no_subfolders_tag_enabled = False
		Dynamic.word_tags_list.clear()

		self.standart_tags.fav_tag.refresh_style()
		self.standart_tags.subfolders_tag.refresh_style()
		self.user_tags.refresh_styles()
		return applied

	def reset_tags(self):
		if self.clear_tags():
			self.load_st_grid.emit()


class WinFilters(UMainWindow):
	load_st_grid = pyqtSignal()

	def __init__(self):
		super().__init__()
		self.set_always_on_top()
		self.set_close_only()
		self.setWindowTitle(Lng.filters)
		self.setFixedWidth(590)

		self.dates_widget = DatesWidget()
		self.dates_widget.load_st_grid.connect(self.load_st_grid.emit)
		self.central_layout.addWidget(self.dates_widget)

		self.tags_widget = TagsWidget()
		self.tags_widget.load_st_grid.connect(self.load_st_grid.emit)
		self.central_layout.addWidget(self.tags_widget)

		buttons_widget = TransparentWidget()
		self.central_layout.addWidget(buttons_widget)
		self.buttons_layout = QHBoxLayout(buttons_widget)
		self.buttons_layout.setContentsMargins(0, 0, 0, 0)
		self.buttons_layout.setSpacing(5)

		self.new_tag_button = UPushButton(Lng.new_tag)
		self.new_tag_button.clicked.connect(lambda: self.tags_widget.user_tags.show_text_win())
		self.new_tag_button.setIcon(QIcon(gray("add.svg")))
		# self.new_tag_button.setIconSize(QSize(10, 10))
		self.buttons_layout.addWidget(self.new_tag_button)

		self.buttons_layout.addStretch(1)

		self.reset_all_button = UPushButton(Lng.reset_all)
		self.reset_all_button.clicked.connect(self.reset_all_cmd)
		self.buttons_layout.addWidget(self.reset_all_button)

		close_button = ActiveButton(Lng.close)
		close_button.clicked.connect(self.deleteLater)
		self.buttons_layout.addWidget(close_button)

		self.tags_widget.user_tags.adjustSize()
		self.tags_widget.adjustSize()
		self.adjustSize()

	def reset_all_cmd(self):
		dates_applied = self.dates_widget.clear_dates()
		tags_applied = self.tags_widget.clear_tags()

		if dates_applied or tags_applied:
			self.load_st_grid.emit()

	def keyPressEvent(self, a0):
		if a0.key() == Qt.Key.Key_Escape:
			self.deleteLater()
		return super().keyPressEvent(a0)