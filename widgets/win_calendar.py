from PyQt6.QtCore import QDate, QPoint, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QGuiApplication, QMouseEvent
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from cfg import Static
from system.icon_cache import gray
from system.items import ReadableDateItem
from system.lang import Lng

from ._base_widgets import (ActiveButton, DarkGroupBox, SvgBg, TitleWidget,
							TransparentLabel, TransparentWidget, UMenu,
							UPushButton, USep)


class CalendarSvgNavi(TransparentWidget):
	clicked = pyqtSignal()

	def __init__(self, svg, alignment):
		super().__init__()
		self.setSizePolicy(self.sizePolicy().horizontalPolicy(), self.sizePolicy().verticalPolicy())

		h_lay = QHBoxLayout(self)
		h_lay.setContentsMargins(0, 0, 0, 0)
		h_lay.setAlignment(alignment)

		svg_btn = SvgBg(svg, 25, 15)
		svg_btn.clicked_.connect(self.svg_clicked)
		h_lay.addWidget(svg_btn)

		self._is_active = True
		self.set_enabled()

	def set_enabled(self):
		self._is_active = True
		self.setCursor(Qt.CursorShape.PointingHandCursor)

	def set_disabled(self):
		self._is_active = False
		self.setCursor(Qt.CursorShape.ForbiddenCursor)

	def svg_clicked(self):
		if self._is_active:
			self.clicked.emit()

	def mouseReleaseEvent(self, a0):
		if self._is_active and a0.button() == Qt.MouseButton.LeftButton:
			self.clicked.emit()
		return super().mouseReleaseEvent(a0)


class CalendarDay(TransparentLabel):
	clicked = pyqtSignal(QDate)

	def __init__(self, text: str, date: QDate, inactive: bool = False):
		super().__init__(text)
		self.date = date
		self.setAlignment(Qt.AlignmentFlag.AlignCenter)
		self.setCursor(Qt.CursorShape.PointingHandCursor)
		if inactive:
			self.set_style("gray", "regular", "regular")

	def mouseReleaseEvent(self, ev: QMouseEvent):
		if ev.button() == Qt.MouseButton.LeftButton:
			self.clicked.emit(self.date)
		super().mouseReleaseEvent(ev)


class CalendarCircle(TransparentLabel):
	pass


class WinCalendar(QFrame):
	date_selected = pyqtSignal(QDate)   # невалидный QDate() означает «дата сброшена»

	min_year = 2015
	cell_size = (45, 35)
	svg_circle_size = 27
	WEEK_ROWS = 6   # всегда 6 строк: высота попапа не прыгает при смене месяца

	def __init__(self, date: QDate | None = None, parent: QWidget | None = None):
		super().__init__(parent, Qt.WindowType.Popup)
		self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
		self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

		self.readable = ReadableDateItem()
		self.date_now = QDate.currentDate()

		# даты нет: в фильтре пусто, календарь открывается на сегодняшнем месяце
		if date is not None and date.isValid():
			self.selected_date = QDate(date)
			self.view_date = QDate(date)
		else:
			self.selected_date = QDate()
			self.view_date = QDate(self.date_now)

		root = QVBoxLayout(self)
		root.setContentsMargins(0, 0, 0, 0)

		self.wrapper = DarkGroupBox()
		root.addWidget(self.wrapper)

		self.wrapper_layout = QVBoxLayout(self.wrapper)
		self.wrapper_layout.setContentsMargins(5, 10, 5, 5)
		self.wrapper_layout.setSpacing(0)

		self.calendar_widget: TransparentWidget | None = None

		self._build_ui()
		self._render()
		self.adjustSize()

	# --- построение ---

	def _build_ui(self):
		title = TitleWidget("", title_svg=Static.COLOR_ICONS / "calendar 2.svg")
		title.v_lay.setSpacing(10)
		self.wrapper_layout.addWidget(title)
		self.dynamic_label = title.title_label

		nav_widget = TransparentWidget()
		self.wrapper_layout.addWidget(nav_widget)

		nav_layout = QHBoxLayout(nav_widget)
		nav_layout.setContentsMargins(0, 7, 0, 7)
		nav_layout.setSpacing(5)
		nav_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

		self.btn_prev = CalendarSvgNavi(gray("arrow_left.svg"), Qt.AlignmentFlag.AlignLeft)
		self.btn_prev.clicked.connect(self.prev_month)
		nav_layout.addWidget(self.btn_prev)

		self.btn_month = UPushButton("")
		self.menu_month = UMenu(parent=self)
		self.btn_month.setMenu(self.menu_month)
		self._populate_months()
		nav_layout.addWidget(self.btn_month)

		self.btn_year = UPushButton("")
		self.menu_year = UMenu(parent=self)
		self.btn_year.setMenu(self.menu_year)
		self._populate_years()
		nav_layout.addWidget(self.btn_year)

		self.btn_next = CalendarSvgNavi(gray("arrow_right.svg"), Qt.AlignmentFlag.AlignRight)
		self.btn_next.clicked.connect(self.next_month)
		nav_layout.addWidget(self.btn_next)

		self.wrapper_layout.addWidget(USep())

		header = TransparentWidget()
		header_layout = QHBoxLayout(header)
		header_layout.setContentsMargins(0, 0, 0, 0)
		header_layout.setSpacing(0)

		locale = self.readable.q_locale
		for col in range(7):
			name = locale.dayName(col + 1, locale.FormatType.ShortFormat)
			lbl = TransparentLabel(name.capitalize())
			lbl.set_style("gray", "regular", "regular")
			lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
			lbl.setFixedSize(*self.cell_size)
			header_layout.addWidget(lbl)
		self.wrapper_layout.addWidget(header)

		self.wrapper_layout.addWidget(USep())

		self.calendar_container = TransparentWidget()
		self.calendar_container_layout = QVBoxLayout(self.calendar_container)
		self.calendar_container_layout.setContentsMargins(0, 0, 0, 0)
		self.calendar_container_layout.setSpacing(0)
		self.wrapper_layout.addWidget(self.calendar_container)

		self.wrapper_layout.addWidget(USep())

		buttons = TransparentWidget()
		btn_layout = QHBoxLayout(buttons)
		btn_layout.setContentsMargins(0, 0, 0, 0)
		btn_layout.setSpacing(5)
		btn_layout.addStretch(1)

		reset_btn = UPushButton(Lng.reset)
		reset_btn.clicked.connect(self.reset_date)
		btn_layout.addWidget(reset_btn)

		done_btn = ActiveButton(Lng.close_calendar)
		done_btn.clicked.connect(self.close)
		btn_layout.addWidget(done_btn)

		self.wrapper_layout.addWidget(buttons)

	def _populate_months(self):
		self.menu_month.clear()
		locale = self.readable.q_locale
		fm = self.btn_month.fontMetrics()
		max_width = 0
		for month in range(1, 13):
			name = locale.standaloneMonthName(month, locale.FormatType.LongFormat).capitalize()
			action = QAction(name, self.menu_month)
			action.triggered.connect(lambda _=False, m=month: self.set_month(m))
			self.menu_month.addAction(action)
			max_width = max(max_width, fm.horizontalAdvance(name))
		self.btn_month.setFixedWidth(max_width + 30)

	def _populate_years(self):
		self.menu_year.clear()
		max_year = self.date_now.year()
		for year in range(self.min_year, max_year + 1):
			action = QAction(str(year), self.menu_year)
			action.triggered.connect(lambda _=False, y=year: self.set_year(y))
			self.menu_year.addAction(action)
		width = self.btn_year.fontMetrics().horizontalAdvance(str(max_year))
		self.btn_year.setFixedWidth(width + 35)

	# --- изменения: каждое сразу применяется ---

	def _apply(self):
		self._render()
		self.date_selected.emit(self.selected_date)

	def select_date(self, date: QDate):
		self.selected_date = QDate(date)
		self.view_date = QDate(date)
		self._apply()

	def set_month(self, month: int):
		year = self.view_date.year()
		day = min(self.view_date.day(), QDate(year, month, 1).daysInMonth())
		self.select_date(QDate(year, month, day))

	def set_year(self, year: int):
		month = self.view_date.month()
		day = min(self.view_date.day(), QDate(year, month, 1).daysInMonth())
		self.select_date(QDate(year, month, day))

	def prev_month(self):
		new_date = self.view_date.addMonths(-1)
		if new_date >= QDate(self.min_year, 1, 1):
			self.select_date(new_date)

	def next_month(self):
		new_date = self.view_date.addMonths(1)
		if new_date <= QDate(self.date_now.year(), 12, 31):
			self.select_date(new_date)

	def reset_date(self):
		self.selected_date = QDate()
		self.view_date = QDate(self.date_now)
		self._apply()

	# --- отрисовка ---

	def _render(self):
		self._update_label()
		self._update_nav()
		self._rebuild_grid()
		self.adjustSize()

	def _update_label(self):
		if self.selected_date.isValid():
			self.dynamic_label.setText(self.readable.get_readable_date(self.selected_date))
		else:
			self.dynamic_label.setText(Lng.not_selected)

	def _update_nav(self):
		locale = self.readable.q_locale
		year = self.view_date.year()
		month = self.view_date.month()

		self.btn_month.setText(locale.standaloneMonthName(month, locale.FormatType.LongFormat).capitalize())
		self.btn_year.setText(str(year))

		self._set_nav(self.btn_prev, not (year == self.min_year and month == 1))
		self._set_nav(self.btn_next, not (year == self.date_now.year() and month == 12))

	@staticmethod
	def _set_nav(btn: CalendarSvgNavi, enabled: bool):
		if enabled:
			btn.set_enabled()
		else:
			btn.set_disabled()

	def _weeks(self) -> list[list[tuple[QDate, bool]]]:
		first = QDate(self.view_date.year(), self.view_date.month(), 1)
		start = first.addDays(-(first.dayOfWeek() - 1))

		cells = []
		for i in range(self.WEEK_ROWS * 7):
			d = start.addDays(i)
			in_month = d.year() == first.year() and d.month() == first.month()
			cells.append((d, in_month))

		return [cells[i:i + 7] for i in range(0, len(cells), 7)]

	def _rebuild_grid(self):
		old = self.calendar_widget
		if old is not None:
			self.calendar_container_layout.removeWidget(old)
			old.hide()
			old.deleteLater()

		self.calendar_widget = TransparentWidget()
		self.calendar_layout = QVBoxLayout(self.calendar_widget)
		self.calendar_layout.setContentsMargins(0, 0, 0, 0)
		self.calendar_layout.setSpacing(0)
		self.calendar_container_layout.addWidget(self.calendar_widget)

		weeks = self._weeks()
		for week_index, week in enumerate(weeks):
			row = TransparentWidget()
			row_layout = QHBoxLayout(row)
			row_layout.setContentsMargins(0, 0, 0, 0)
			row_layout.setSpacing(0)

			for d_date, in_month in week:
				cell = CalendarDay(str(d_date.day()), d_date, inactive=not in_month)
				cell.setFixedSize(*self.cell_size)
				cell.clicked.connect(self.select_date)

				if in_month:
					if self.selected_date.isValid() and d_date == self.selected_date:
						self._mark_cell(cell, "selected")
					elif d_date == self.date_now:
						self._mark_cell(cell, "today")

				row_layout.addWidget(cell)

			self.calendar_layout.addWidget(row)
			if week_index < len(weeks) - 1:
				self.calendar_layout.addWidget(USep())

	def _mark_cell(self, cell: CalendarDay, kind: str):
		cell.setText("")
		size = self.svg_circle_size

		circle = CalendarCircle(str(cell.date.day()), parent=cell)
		circle.setProperty("circle", kind)   # "selected" или "today"
		circle.setAlignment(Qt.AlignmentFlag.AlignCenter)
		circle.setFixedSize(size, size)
		# клик должен попадать в ячейку, а не в круг
		circle.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
		circle.move((self.cell_size[0] - size) // 2, (self.cell_size[1] - size) // 2)
		circle.show()

	# --- показ и закрытие ---

	def show_below(self, anchor: QWidget):
		self.adjustSize()
		below = anchor.mapToGlobal(QPoint(0, anchor.height() + 4))
		above = anchor.mapToGlobal(QPoint(0, -self.height() - 4))

		screen = QGuiApplication.screenAt(below) or anchor.screen()
		area = screen.availableGeometry()

		x = min(max(below.x(), area.left()), area.right() - self.width() + 1)
		y = below.y() if below.y() + self.height() <= area.bottom() else above.y()

		self.move(x, y)
		self.show()

	def keyPressEvent(self, ev):
		if ev.key() == Qt.Key.Key_Escape:
			self.close()
			return
		super().keyPressEvent(ev)