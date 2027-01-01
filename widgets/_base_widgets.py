import math
import os
from pathlib import Path
from typing import Literal

from PyQt6.QtCore import (QEvent, QPoint, QRect, QRectF, QSize, Qt, QTimer,
                          pyqtSignal)
from PyQt6.QtGui import (QAction, QCloseEvent, QColor, QContextMenuEvent,
                         QFontMetrics, QIcon, QPainter, QPainterPath, QPalette)
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (QCheckBox, QFileDialog, QFrame, QGroupBox,
                             QHBoxLayout, QLabel, QLayout, QLineEdit,
                             QListWidget, QListWidgetItem, QMainWindow, QMenu,
                             QPushButton, QScrollArea, QSizePolicy, QSlider,
                             QSpinBox, QStyle, QStyledItemDelegate,
                             QStyleOptionViewItem, QTableWidget, QTextEdit,
                             QTreeView, QTreeWidget, QTreeWidgetItem,
                             QVBoxLayout, QWidget, QTabBar)

from cfg import Static
from system.icon_cache import gray, register
from system.items import Mf
from system.lang import Lng
from system.qrunnable import MfRelinker, PathProbe, UThreadPool
from system.themes import ThemeChanger
from system.utils import Utils


class TransparentButton(QPushButton):
	pass

class TransparentWidget(QWidget):
	pass


class TransparentFrame(QFrame):
	pass


class TransparentLineEdit(QLineEdit):
	pass


class TransparentTextEdit(QTextEdit):
	pass

class TransparentMenu(QMenu):
	pass


class TransparentScrollArea(QScrollArea):
	pass


class LightGroupBox(QGroupBox):
	pass


class DarkGroupBox(QGroupBox):
	pass


class UTableWidget(QTableWidget):
	pass


class UTabBar(QTabBar):
	icon_size = (12, 12)

	def __init__(self):
		super().__init__()
		# self.setFixedHeight(28) # как кнопка
		# self.setIconSize(QSize(*self.icon_size))


class TextMixin:
	"""Общее поведение текстовых виджетов: стиль, выделение, копирование, меню."""
	sym_line_feed = "\u000a"
	sym_paragraph_sep = "\u2029"

	def _init_text_mixin(self, text: str):
		self._original_text = text or ""
		self._context_menu_enabled = False

	# --- Стиль ---

	def set_style(
			self: QLabel | QTextEdit,
			color: Literal["regular", "gray"],
			size: Literal["regular", "small", "big"],
			weight: Literal["regular", "bold"],
			underline: bool = False
	):
		if underline:
			font = self.font()
			font.setUnderline(underline)
			self.setFont(font)
		for k, v in {"state": color, "text_size": size, "text_weight": weight}.items():
			self.setProperty(k, v)
		self.style().unpolish(self)
		self.style().polish(self)
		self.updateGeometry()
		self.update()

	def set_state(self: QLabel | QTextEdit, state: str):
		self.setProperty("state", state)

	def set_context_menu(self, enabled: bool):
		self._context_menu_enabled = enabled

	# --- Выделение и меню ---

	def set_selectable(self: QLabel | QTextEdit, enabled: bool):
		self._selectable = enabled

		flags = (
			Qt.TextInteractionFlag.TextSelectableByMouse
			if enabled else Qt.TextInteractionFlag.NoTextInteraction
		)
		self.setTextInteractionFlags(flags)

		cursor = Qt.CursorShape.IBeamCursor if enabled else Qt.CursorShape.ArrowCursor
		self.setCursor(cursor)

		if isinstance(self, QTextEdit):
			self.viewport().setCursor(cursor)

		self.setAttribute(
			Qt.WidgetAttribute.WA_TransparentForMouseEvents,
			not enabled
		)

		self.set_context_menu(enabled)

	def set_context_menu(self, enabled: bool):
		self._context_menu_enabled = enabled

	@staticmethod
	def _clean(s: str) -> str:
		return s.replace(TextMixin.sym_paragraph_sep, "").replace(TextMixin.sym_line_feed, "")

	def _selected_text(self) -> str:
		raise NotImplementedError

	def _menu_copy_text(self: QLabel | QTextEdit, full_text: str) -> str:
		return self._clean(self._selected_text()) or full_text

	def contextMenuEvent(self: QLabel | QTextEdit , ev: QContextMenuEvent):
		if not self._context_menu_enabled:
			return super().contextMenuEvent(ev)

		full_text = self._clean(self._original_text)
		copy_text = self._menu_copy_text(full_text)

		menu = UMenu(parent=self)

		copy_action = QAction(Lng.copy, menu)
		copy_action.triggered.connect(lambda: Utils.pyqt_copy_text(copy_text))
		menu.addAction(copy_action)

		if os.path.isfile(full_text) or os.path.isdir(full_text):
			reveal_action = QAction(Lng.reveal_in_finder, menu)
			reveal_action.triggered.connect(lambda: Utils.macos_reveal_files([full_text]))
			menu.addAction(reveal_action)

		menu.show_menu_under_cursor(ev)


class TransparentLabel(TextMixin, QLabel):
	def __init__(self, text: str = "", parent=None):
		super().__init__(parent)
		self._init_text_mixin("")
		self._elide_enabled = False
		self._auto_tooltip = False
		self._base_policy = self.sizePolicy()
		self._base_min_width = self.minimumWidth()
		self.setText(text)

	def setText(self, text: str):
		self._original_text = text or ""
		self._update_text()

	# def setWordWrap(self, on: bool):
		# raise RuntimeError("TransparentLabel однострочный, для переноса используйте WrapLabel")

	def _selected_text(self) -> str:
		return self.selectedText()

	def _menu_copy_text(self, full_text: str) -> str:
		# при элидинге выделение относится к обрезанной строке, копируем исходный текст
		return full_text if self._elide_enabled else super()._menu_copy_text(full_text)

	def _update_text(self):
		shown = self.get_elided_text() if self._elide_enabled else self._original_text
		if shown != self.text():
			QLabel.setText(self, shown)
		self._update_tooltip(shown)

	def _update_tooltip(self, shown: str):
		need_tip = self._elide_enabled and shown != self._original_text
		if need_tip:
			self.setToolTip(self._original_text)
		elif self._auto_tooltip:
			self.setToolTip("")
		self._auto_tooltip = need_tip

	def set_elide(self, enabled: bool = True, ignore_width: bool = True):
		self._elide_enabled = enabled
		if enabled:
			policy = QSizePolicy.Policy.Ignored if ignore_width else QSizePolicy.Policy.Preferred
			self.setMinimumWidth(0)
			self.setSizePolicy(policy, QSizePolicy.Policy.Preferred)
		else:
			self.setMinimumWidth(self._base_min_width)
			self.setSizePolicy(self._base_policy)
		self._update_text()

	def get_elided_text(self) -> str:
		width = self.contentsRect().width()
		if width <= 0:
			return self._original_text
		fm = QFontMetrics(self.font())
		return "\n".join(
			fm.elidedText(line, Qt.TextElideMode.ElideMiddle, width)
			for line in self._original_text.split("\n")
		)

	def refresh_elide(self):
		if self._elide_enabled:
			self._update_text()

	def set_underline(self, on: bool = True):
		font = self.font()
		font.setUnderline(on)
		self.setFont(font)

	def sizeHint(self):
		hint = super().sizeHint()
		if self._elide_enabled:
			fm = QFontMetrics(self.font())
			hint.setWidth(hint.width()
						  - fm.horizontalAdvance(self.text())
						  + fm.horizontalAdvance(self._original_text))
		return hint

	def minimumSizeHint(self):
		hint = super().minimumSizeHint()
		if self._elide_enabled:
			hint.setWidth(0)
		return hint

	def resizeEvent(self, event):
		super().resizeEvent(event)
		if self._elide_enabled:
			self._update_text()


class WrapLabel(TextMixin, QTextEdit):
	def __init__(self, parent: TransparentWidget, text: str):
		super().__init__(text, parent)
		self._init_text_mixin(text)
		self.set_selectable(False)
		self.setReadOnly(True)
		self.setFrameShape(QFrame.Shape.NoFrame)
		self.setContentsMargins(0, 0, 0, 0)
		self.setViewportMargins(0, 0, 0, 0)
		self.document().setDocumentMargin(0)
		self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
		self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
		self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

		# Горизонталь растягиваем, вертикаль - только по содержимому
		sp = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
		sp.setHeightForWidth(True)
		self.setSizePolicy(sp)

		self.document().contentsChanged.connect(self.updateGeometry)

	def _selected_text(self) -> str:
		selected_text = self.textCursor().selectedText()
		return selected_text

	def _text_height(self, width: int) -> int:
		doc = self.document().clone()
		doc.setDocumentMargin(0)  # клон может не унаследовать настройку
		doc.setTextWidth(width)
		return math.ceil(doc.size().height())

	def hasHeightForWidth(self) -> bool:
		return True

	def heightForWidth(self, width: int) -> int:
		return self._text_height(width)

	def sizeHint(self):
		size = super().sizeHint()
		size.setHeight(self._text_height(self.width() or size.width()))
		return size

	def minimumSizeHint(self):
		size = super().minimumSizeHint()
		size.setHeight(self._text_height(self.width() or size.width()))
		return size

	def resizeEvent(self, event):
		super().resizeEvent(event)
		self.updateGeometry()


class HoverGroupBox(LightGroupBox):
	def __init__(self, parent=None):
		super().__init__(parent)
		self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
		self.setProperty("hovered", False)

	def _set_hovered(self, value: bool):
		if self.property("hovered") == value:
			return
		self.setProperty("hovered", value)
		# перерисовываем стиль с учётом нового значения свойства
		self.style().unpolish(self)
		self.style().polish(self)
		self.update()

	def enterEvent(self, event):
		self._set_hovered(True)
		super().enterEvent(event)

	def leaveEvent(self, event):
		self._set_hovered(False)
		super().leaveEvent(event)


class TransparentHoverGroupBox(HoverGroupBox):
	pass


class LightHoverGroupBox(HoverGroupBox):
	pass


class TransparentListWidget(QListWidget):
	pass


class TransparentTreeWidget(QTreeWidget):
	pass


class TransparentTreeView(QTreeView):
	pass


class UMenu(TransparentMenu):
	def __init__(self, title=None, parent=None):
		super().__init__(title, parent)

	def show_menu_under_cursor(self, event: QContextMenuEvent):
		self.exec(event.globalPos())

	def mouseReleaseEvent(self, a0):
		if a0.button() == Qt.MouseButton.RightButton:
			a0.ignore()
		else:
			super().mouseReleaseEvent(a0)


class ULineEdit(TransparentLineEdit):
	cleared = pyqtSignal()   # испускается после очистки кнопкой

	def __init__(self):
		super().__init__()

		self.clear_btn = QSvgWidget(str(gray("cancel_solid.svg")))
		self.clear_btn.setParent(self)
		self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
		self.clear_btn.setFixedSize(13, 13)
		self.clear_btn.mouseReleaseEvent = lambda e: self.clear_text()
		self.clear_btn.hide()

		# отступ справа, чтобы текст не заходил под кнопку
		self.setTextMargins(0, 0, self.clear_btn.width() + 7, 0)
		self.textChanged.connect(self._update_clear_btn)

	def _update_clear_btn(self, text: str):
		self.clear_btn.setVisible(bool(text))

	def clear_text(self):
		self.clear()
		self.cleared.emit()

	def update_clear_btn_position(self):
		offset = 7
		x = self.width() - self.clear_btn.width() - offset
		y = (self.height() - self.clear_btn.height()) // 2
		self.clear_btn.move(x, y)

	def resizeEvent(self, event):
		super().resizeEvent(event)
		self.update_clear_btn_position()

	def cut_selection(self, *args):
		text = self.selectedText()
		Utils.pyqt_copy_text(text)

		new_text = self.text().replace(text, "")
		self.setText(new_text)

	def paste_text(self, *args):
		text = Utils.pyqt_paste_text()
		self.insert(text)

	def reset_text(self, emit_cleared: bool = False):
		"""Очищает текст программно и синхронно скрывает кнопку очистки."""
		self.clear()
		self._update_clear_btn(self.text())
		if emit_cleared:
			self.cleared.emit()

	def contextMenuEvent(self, a0: QContextMenuEvent | None) -> None:
		self.menu_ = UMenu(parent=self)

		actions = [
			(Lng.cut, self.cut_selection),
			(Lng.copy, lambda: Utils.pyqt_copy_text(self.selectedText())),
			(Lng.paste, self.paste_text),
		]

		for text, slot in actions:
			act = QAction(text=text, parent=self.menu_)
			act.triggered.connect(slot)
			self.menu_.addAction(act)

		self.menu_.show_menu_under_cursor(a0)


class UTextEdit(TransparentTextEdit):
	def __init__(self):
		super().__init__()

	def copy_selection(self):
		cur = self.textCursor()
		text = cur.selectedText().strip()
		Utils.pyqt_copy_text(text)

	def cut_selection(self):
		cur = self.textCursor()
		text = cur.selectedText().strip()
		Utils.pyqt_copy_text(text)
		cur.removeSelectedText()

	def paste_text(self):
		text = Utils.pyqt_paste_text()
		new_text = self.toPlainText() + text
		self.setPlainText(new_text)

	def contextMenuEvent(self, a0: QContextMenuEvent | None) -> None:
		menu_ = UMenu(parent=self)

		actions = [
			(Lng.cut, self.cut_selection),
			(Lng.copy, self.copy_selection),
			(Lng.paste, self.paste_text),
		]

		for text, slot in actions:
			act = QAction(text=text, parent=menu_)
			act.triggered.connect(slot)
			menu_.addAction(act)

		menu_.show_menu_under_cursor(a0)


class UScrollVerticalArea(TransparentScrollArea):
	def __init__(self):
		super().__init__()
		self.setWidgetResizable(True)
		self.setAcceptDrops(True)
		self.horizontalScrollBar().setDisabled(True)
		self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)


class UListSpacerItem(QListWidgetItem):
	def __init__(self, parent: QListWidget):
		super().__init__()
		self.setFlags(Qt.ItemFlag.NoItemFlags)


class UListWidgetItem(QListWidgetItem):
	def __init__(self, parent: QListWidget, text: str):
		super().__init__(text, parent)

	def set_checkable(self):
		self.setFlags(self.flags() | Qt.ItemFlag.ItemIsUserCheckable)
		self.setCheckState(Qt.CheckState.Unchecked)


class UTreeWidgetItem(QTreeWidgetItem):
	def __init__(self, parent: QTreeWidget | QTreeWidgetItem, texts: str | list[str]):
		if isinstance(texts, str):
			texts = [texts]
		super().__init__(parent, texts)


class UListWidget(TransparentListWidget):
	
	def __init__(self):
		super().__init__()
		self.horizontalScrollBar().setDisabled(True)
		self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
		self.setIconSize(QSize(16, 16))


class RoundedRowDelegate(QStyledItemDelegate):
	def paint(self, painter, option, index):
		view = option.widget
		if view is None or index.column() != 0:
			super().paint(painter, option, index)
			return

		if view.selectionModel().isSelected(index):
			text = QColor(view.theme.sel_text)
			opt = QStyleOptionViewItem(option)
			pal = QPalette(opt.palette)
			pal.setColor(QPalette.ColorRole.Text, text)
			pal.setColor(QPalette.ColorRole.HighlightedText, text)
			opt.palette = pal
			super().paint(painter, opt, index)
			return

		super().paint(painter, option, index)


class UTreeWidget(TransparentTreeWidget):
	BRANCH_ICON_X = 3   # x левого края иконки ветки от края viewport, подбирается по скриншоту
	GAP = 5  # px между левым краем подсветки и иконкой

	def __init__(self):
		super().__init__()
		self.horizontalScrollBar().setDisabled(True)
		self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
		self.setIconSize(QSize(16, 16))
		self.setHeaderHidden(True)
		self.setAutoScroll(False)
		self.setIndentation(15)
		self.setItemDelegate(RoundedRowDelegate(self))

		# Оставляем: без этой строки Qt снова рисует серый прямоугольник у branch
		pal = self.palette()
		pal.setColor(QPalette.ColorRole.Highlight, QColor(0, 0, 0, 0))
		self.setPalette(pal)

	@property
	def theme(self):
		return ThemeChanger.tree_theme

	def drawRow(self, painter, option, index):
		if self.selectionModel().isSelected(index):
			t = self.theme

			# Абсолютная позиция: одна и та же для всех строк, потому что
			# option.rect всегда начинается с края viewport
			left = max(0, self.BRANCH_ICON_X - self.GAP)

			rect = QRectF(
				left,
				option.rect.y() + t.v_margin,
				self.viewport().width() - left - t.h_margin,
				option.rect.height() - 2 * t.v_margin,
			)
			path = QPainterPath()
			path.addRoundedRect(rect, t.sel_radius, t.sel_radius)

			painter.save()
			painter.setRenderHint(QPainter.RenderHint.Antialiasing)
			painter.fillPath(path, QColor(t.sel_color))
			painter.restore()

			option = QStyleOptionViewItem(option)
			option.state &= ~QStyle.StateFlag.State_Selected

		super().drawRow(painter, option, index)


class UTreeView(TransparentTreeView):
	def __init__(self, parent=None):
		super().__init__(parent)


class UPushButton(TransparentButton):
	icon_size = (12, 12)
	def __init__(self, text: str):
		self._raw_text = ""      # Инициализируем переменную для хранения чистого текста
		super().__init__("")
		self.setIconSize(QSize(*self.icon_size))
		self.setFixedHeight(28)
		self.setText(text)       # Вызываем наш переопределенный setText
		self.ensurePolished()

	def setText(self, text):
		self._raw_text = text    # Сохраняем оригинальный текст без пробелов
		self._apply_text()       # Применяем форматирование

	def text(self):
		# Возвращаем чистый текст, чтобы в других частях программы не вылезали лишние пробелы
		return self._raw_text

	def setIcon(self, icon):
		super().setIcon(icon)
		self._apply_text()       # Пересчитываем текст, так как иконка могла появиться или исчезнуть

	def _apply_text(self):
		# Если у кнопки есть иконка (не пустая) и есть текст — добавляем пробел
		if not self.icon().isNull() and self._raw_text:
			super().setText(" " + self._raw_text)
		else:
			super().setText(self._raw_text)

	def enterEvent(self, event):
		self.setCursor(Qt.CursorShape.PointingHandCursor)
		super().enterEvent(event)


class ActiveButton(UPushButton):
	def __init__(self, text):
		super().__init__(text)


class RedButton(UPushButton):
	def __init__(self, text):
		super().__init__(text)


class USep(TransparentFrame):
	def __init__(self):
		super().__init__()
		self.setFixedHeight(1)


class USlider(QSlider):
	clicked = pyqtSignal(int)

	def __init__(self):
		super().__init__()
		self.valueChanged.connect(self._on_value_changed)

	def mousePressEvent(self, ev):
		if ev.button() != Qt.MouseButton.LeftButton:
			ev.ignore()
			return

		ratio = ev.pos().x() / self.width()
		value = self.minimum() + round(ratio * (self.maximum() - self.minimum()))
		self.setValue(value)
		ev.accept()
		return super().mousePressEvent(ev)

	def wheelEvent(self, e) -> None:
		if e:
			e.ignore()

	def _on_value_changed(self, value: int):
		self.blockSignals(True)
		self.setValue(value)
		self.blockSignals(False)
		self.clicked.emit(value)


class USpinBox(QSpinBox):
	def __init__(self, *args, **kw):
		super().__init__(*args, **kw)
		self.setFixedHeight(27)

	def enterEvent(self, event):
		self.setCursor(Qt.CursorShape.PointingHandCursor)
		return super().enterEvent(event)


class UCheckBox(QCheckBox):
	def __init__(self, text: str = None, parent=None):
		super().__init__(text, parent)
		self.setCursor(Qt.CursorShape.PointingHandCursor)


class MacControlButton(QPushButton):
	traffic_lights_path = Static.ICONS / "traffic_lights"

	def __init__(self, btn_type: str, parent=None):
		super().__init__(parent)
		self.btn_type = btn_type  # 'close', 'minimize', 'maximize'
		self.setFixedSize(12, 12)

		self.is_window_focused = True
		self.is_group_hovered = False
		self.is_pressed = False

		self.update_icon()

	def update_icon(self):
		# Если окно не в фокусе ИЛИ кнопка отключена — ставим серую иконку
		if not self.isEnabled() or not self.is_window_focused:
			icon_path = f"{self.traffic_lights_path}/unfocused.svg"
		elif self.is_pressed:
			icon_path = f"{self.traffic_lights_path}/{self.btn_type}/active.svg"
		elif self.is_group_hovered:
			icon_path = f"{self.traffic_lights_path}/{self.btn_type}/hover.svg"
		else:
			icon_path = f"{self.traffic_lights_path}/{self.btn_type}/default.svg"

		self.setIcon(QIcon(icon_path))
		self.setIconSize(QSize(12, 12))

	def mousePressEvent(self, e):
		if e.button() == Qt.MouseButton.LeftButton:
			self.is_pressed = True
			self.update_icon()
		return super().mousePressEvent(e)

	def mouseReleaseEvent(self, e):
		self.is_pressed = False
		self.update_icon()
		return super().mouseReleaseEvent(e)


class TitleBar(TransparentWidget):
	TRAFFIC_LIGHT_WIDTH = 0

	def __init__(self, parent: QMainWindow):
		super().__init__(parent)
		self.setFixedHeight(28)

		self.parent_ = parent
		self._drag_pos = None

		self.h_layout = QHBoxLayout(self)
		self.h_layout.setContentsMargins(0, 0, 0, 0)
		self.h_layout.setSpacing(0)

		
		# --- 1. Контейнер для кнопок-светофоров ---
		self.buttons_widget = TransparentWidget()
		self.buttons_layout = QHBoxLayout(self.buttons_widget)
		self.buttons_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

		self.close_btn = MacControlButton('close') # (12px)
		self.min_btn = MacControlButton('minimize') # (12px)
		self.max_btn = MacControlButton('maximize') # (12px)

		self.close_btn.clicked.connect(self.parent_.close)
		self.min_btn.clicked.connect(self.parent_.showMinimized)
		self.max_btn.clicked.connect(self.toggle_maximize)

		self.buttons_layout.setContentsMargins(0, 0, 0, 0)
		self.buttons_layout.setSpacing(0)
		self.buttons_layout.addSpacing(10)
		self.buttons_layout.addWidget(self.close_btn)
		self.buttons_layout.addSpacing(8)
		self.buttons_layout.addWidget(self.min_btn)
		self.buttons_layout.addSpacing(8)
		self.buttons_layout.addWidget(self.max_btn)
		self.buttons_layout.addSpacing(15)

		self.h_layout.addWidget(self.buttons_widget)
		self.buttons_widget.adjustSize()
		TitleBar.TRAFFIC_LIGHT_WIDTH = self.buttons_widget.sizeHint().width()
		
		# --- 2. Контейнер для заголовка или кастомного виджета ---
		self.content_container = TransparentWidget()
		self.content_container.setSizePolicy(
			QSizePolicy.Policy.Expanding,
			QSizePolicy.Policy.Preferred
		)
		
		self.content_layout = QVBoxLayout(self.content_container)
		self.content_layout.setContentsMargins(0, 0, 0, 0)
		
		self.title_label = TransparentLabel()
		self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
		self.content_layout.addWidget(self.title_label)
		
		self.h_layout.addWidget(self.content_container)

		# --- 3. Балансировочная пустышка справа ---
		# Ширина: 10 + 36 + 16 + 15 = 77 пикселей
		self.right_spacer = TransparentWidget()
		self.right_spacer.setFixedWidth(self.TRAFFIC_LIGHT_WIDTH)
		self.h_layout.addWidget(self.right_spacer)

		self.close_btn.installEventFilter(self)
		self.min_btn.installEventFilter(self)
		self.max_btn.installEventFilter(self)
		self.set_right_spacer(False)

	def set_right_spacer(self, value: bool):
		self.right_spacer.show() if value else self.right_spacer.hide()

	def set_custom_widget(self, widget: TransparentWidget):
		# Прячем стандартный текст вместо его удаления
		self.title_label.hide()
		
		# Безопасно удаляем старые кастомные виджеты, не трогая title_label
		for i in reversed(range(self.content_layout.count())):
			item = self.content_layout.itemAt(i)
			w = item.widget()
			if w and w != self.title_label:
				self.content_layout.removeItem(item)
				w.deleteLater()
				
		self.content_layout.addWidget(widget)

	def set_title_text(self, text: str):
		# Удаляем любые кастомные виджеты, если они были добавлены
		for i in reversed(range(self.content_layout.count())):
			item = self.content_layout.itemAt(i)
			w = item.widget()
			if w and w != self.title_label:
				self.content_layout.removeItem(item)
				w.deleteLater()
				
		# Снова показываем наш текстовый лейбл
		self.title_label.setText(text)
		self.title_label.show()
		self.right_spacer.show()

	def set_group_hovered(self, state: bool):
		self.close_btn.is_group_hovered = state
		self.min_btn.is_group_hovered = state
		self.max_btn.is_group_hovered = state
		self.close_btn.update_icon()
		self.min_btn.update_icon()
		self.max_btn.update_icon()

	def set_window_focused(self, state: bool):
		self.close_btn.is_window_focused = state
		self.min_btn.is_window_focused = state
		self.max_btn.is_window_focused = state
		self.close_btn.update_icon()
		self.min_btn.update_icon()
		self.max_btn.update_icon()

	def toggle_maximize(self):
		if self.parent_.isMaximized():
			self.parent_.showNormal()
		else:
			self.parent_.showMaximized()

	def set_close_only(self):
		self.min_btn.setEnabled(False)
		self.max_btn.setEnabled(False)
		self.min_btn.update_icon()
		self.max_btn.update_icon()

	def eventFilter(self, a0, a1):
		if a0 in (self.close_btn, self.min_btn, self.max_btn):
			if a1.type() == QEvent.Type.Enter:
				self.set_group_hovered(True)
			elif a1.type() == QEvent.Type.Leave:
				self.set_group_hovered(False)
		return super().eventFilter(a0, a1)

	def mousePressEvent(self, a0):
		if a0.button() == Qt.MouseButton.LeftButton:
			self._drag_pos = a0.globalPosition().toPoint()

	def mouseMoveEvent(self, a0):
		if self._drag_pos is not None:
			delta = a0.globalPosition().toPoint() - self._drag_pos
			self.parent_.move(self.parent_.pos() + delta)
			self._drag_pos = a0.globalPosition().toPoint()

	def mouseReleaseEvent(self, a0):
		self._drag_pos = None


class UFrame(TransparentFrame):
	pass


class BlackFrame(TransparentFrame):
	pass


class UMainWindow(QMainWindow):
	win_list: list["UMainWindow"] = []

	def __init__(self, parent = None, black_mode = False):
		super().__init__(parent)
		self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
		self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
		self.setup_window(black_mode)

	def setWindowTitle(self, title: str):
		self.title_bar.set_title_text(title)
		return super().setWindowTitle(title)

	def setup_window(self, black_mode):
		if black_mode:
			central_widget = BlackFrame()
		else:
			central_widget = UFrame()
		self.setCentralWidget(central_widget)

		self.window_layout = QVBoxLayout(central_widget)
		self.window_layout.setContentsMargins(0, 0, 0, 0)
		self.window_layout.setSpacing(0)

		self.title_bar = TitleBar(self)
		self.window_layout.addWidget(self.title_bar)

		self.sep_container = TransparentWidget()
		self.sep_layout = QVBoxLayout(self.sep_container)
		self.sep_layout.setContentsMargins(5, 1, 5, 1)
		self.sep_layout.setSpacing(0)
		self.sep = USep()
		self.sep_layout.addWidget(self.sep)
		self.window_layout.addWidget(self.sep_container)
		self.sep_container.setVisible(False)

		self.central_layout = QVBoxLayout()
		self.central_layout.setContentsMargins(10, 5, 10, 10)
		self.central_layout.setSpacing(10)
		self.window_layout.addLayout(self.central_layout)

		self.register_window()

	def set_titlebar_right_spacer(self, value: bool):
		self.title_bar.set_right_spacer(value)

	def set_titlebar_height(self, h: int):
		self.title_bar.setFixedHeight(h)

	def show_titlebar_sep(self):
		self.sep_container.setVisible(True)

	def set_titlebar_widget(self, widget):
		self.title_bar.set_custom_widget(widget)

	def register_window(self):
		self.win_list.append(self)
		oid = id(self)
		self.destroyed.connect(lambda *_: UMainWindow._drop_by_id(oid))

	@classmethod
	def _drop_by_id(cls, oid: int):
		cls.win_list[:] = [w for w in cls.win_list if id(w) != oid]

	def unregister_window(self):
		self._drop_by_id(id(self))

	def center_to_parent(self, parent: QWidget):
		try:
			geo = self.geometry()
			geo.moveCenter(parent.geometry().center())
			self.setGeometry(geo)
		except Exception as e:
			print("center error:", e)

	def set_always_on_top(self):
		self.setWindowModality(Qt.WindowModality.ApplicationModal)

	def set_close_only(self):
		self.title_bar.set_close_only()

	def closeEvent(self, event: QCloseEvent | None):
		self.unregister_window()
		return super().closeEvent(event)

	def changeEvent(self, a0):
		if a0.type() == QEvent.Type.ActivationChange:
			self.title_bar.set_window_focused(self.isActiveWindow())
		return super().changeEvent(a0)

	def set_fixed_height_wraps(self):
		wrap_labels = self.findChildren(WrapLabel)
		if not wrap_labels:
			raise Exception("UMainWindow нет WrapLabels, фиксируй высоту обычным способом")

		layout = self.centralWidget().layout()
		layout.activate()
		width = self.width() if self.width() > 0 else self.minimumWidth()
		self.setFixedHeight(layout.totalHeightForWidth(width))

	def change_top_margin(self, value: int):
		m = self.central_layout.contentsMargins()
		self.setContentsMargins(m.left(), value, m.right(), m.bottom())


class AllertWin(UMainWindow):
	WIDTH = 250
	BUTTONS: dict[str, type[UPushButton]] = {
		"red": RedButton,
		"blue": ActiveButton,
		"regular": UPushButton,
	}
	ICONS = {
		"red": "red_warning.svg",
		"blue": "info.svg",
		"yellow": "yellow_warning.svg",
		"green": "green_checkmark.svg",
	}

	ok_clicked = pyqtSignal()
	cancel_clicked = pyqtSignal()

	def __init__(
		self,
		text: str,
		confirm_btn: Literal["red", "blue", "regular"],
		icon: Literal["red", "blue", "yellow", "green"],
	):
		super().__init__()
		self._confirmed = False      # нажата ли кнопка подтверждения
		self._result_sent = False    # защита от двойной отправки результата

		self.setFixedWidth(self.WIDTH)
		self.set_always_on_top()
		self.set_close_only()
		self.show_titlebar_sep()

		if icon == "green":
			tit = Lng.done
		else:
			tit = Lng.attention
		self.setWindowTitle(tit)

		self.central_layout.setContentsMargins(15, 15, 15, 15)
		self.central_layout.setSpacing(0)
		self.central_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

		self.confirm_button_cls = self.BUTTONS[confirm_btn]

		self._setup_icon(str(Static.COLOR_ICONS / self.ICONS[icon]))
		self.central_layout.addSpacing(5)
		self._setup_text(text)
		self._add_buttons()
		self.set_fixed_height_wraps()

	def _setup_icon(self, icon_path: str):
		self.svg_widget = QSvgWidget(icon_path)
		self.svg_widget.setFixedSize(65, 65)
		self.central_layout.addWidget(
			self.svg_widget,
			alignment=Qt.AlignmentFlag.AlignCenter,
		)

	def _setup_text(self, text: str):
		self.description_label = WrapLabel(self, text)
		self.description_label.set_style("gray", "regular", "regular")
		self.description_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

		self.central_layout.addSpacing(5)
		self.central_layout.addWidget(
			self.description_label,
			alignment=Qt.AlignmentFlag.AlignCenter,
		)
		self.central_layout.addSpacing(5)

	def _add_buttons(self):
		self.central_layout.addSpacing(5)
		self.confirm_btn = self.confirm_button_cls(Lng.confirm)
		self.confirm_btn.clicked.connect(self.on_confirm)
		self.central_layout.addWidget(self.confirm_btn)

	def on_confirm(self):
		self._confirmed = True
		self.close()

	def on_cancel(self):
		self.close()

	def _emit_close_result(self):
		# для информационного окна любое закрытие считается подтверждением
		self.ok_clicked.emit()

	def closeEvent(self, a0):
		if not self._result_sent:
			self._result_sent = True
			self._emit_close_result()
		super().closeEvent(a0)
		self.deleteLater()

	def keyPressEvent(self, event):
		if event.key() == Qt.Key.Key_Escape:
			self.on_cancel()
		else:
			super().keyPressEvent(event)


class ConfirmWin(AllertWin):
	def _add_buttons(self):
		super()._add_buttons()
		self.cancel_btn = UPushButton(Lng.cancel)
		self.cancel_btn.clicked.connect(self.on_cancel)
		self.central_layout.addSpacing(6)
		self.central_layout.addWidget(self.cancel_btn)

	def _emit_close_result(self):
		# подтверждение только по кнопке подтверждения, любое другое закрытие - отмена
		if self._confirmed:
			self.ok_clicked.emit()
		else:
			self.cancel_clicked.emit()


class PleaseWaitWin(UMainWindow):
	WIDTH = 250

	def __init__(self, text: str):
		super().__init__()
		self.setFixedWidth(self.WIDTH)
		self.set_always_on_top()
		self.show_titlebar_sep()
		self.set_close_only()
		self.setWindowTitle(Lng.attention)

		self.central_layout.setContentsMargins(15, 10, 15, 15)
		self.central_layout.setSpacing(10)
		self.central_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

		self.svg_widget = QSvgWidget(str(Static.COLOR_ICONS / "info.svg"))
		self.svg_widget.setFixedSize(65, 65)
		self.central_layout.addWidget(
			self.svg_widget,
			alignment=Qt.AlignmentFlag.AlignCenter,
		)

		self.description_label = TransparentLabel(text, self)
		self.description_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
		self.description_label.set_style("regular", "regular", "regular")
		self.central_layout.addWidget(
			self.description_label,
			alignment=Qt.AlignmentFlag.AlignCenter,
		)

		self.adjustSize()
		self.setFixedHeight(self.height())

	def set_text(self, text: str):
		self.description_label.setText(text)

	def closeEvent(self, event):
		# окно закрывает только вызывающий код через close_now()
		if not getattr(self, "_force_close", False):
			event.ignore()
			return
		super().closeEvent(event)
		self.deleteLater()

	def close_now(self):
		self._force_close = True
		self.close()

	def keyPressEvent(self, event):
		# Esc не закрывает окно во время работы
		if event.key() == Qt.Key.Key_Escape:
			return
		super().keyPressEvent(event)


class UPopupBg(UFrame):
	pass


class UPopup(TransparentWidget):
	closed = pyqtSignal()
	ARROW_H = 11
	ARROW_W = 18

	def __init__(self):
		super().__init__()
		self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
		self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
		self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

		outer = QVBoxLayout(self)
		outer.setContentsMargins(0, self.ARROW_H - 1, 0, 0)   # -1: основание хвостика заходит на рамку
		outer.setSpacing(0)

		self.popup_frame = UPopupBg()
		outer.addWidget(self.popup_frame)

		self.central_layout = QVBoxLayout(self.popup_frame)
		self.central_layout.setContentsMargins(10, 10, 10, 10)
		self.central_layout.setSpacing(10)

		# хвостик: отдельный QSvgWidget поверх верхней кромки, позиция задаётся в show_below
		self.arrow = QSvgWidget(self._callout_path(), self)
		self.arrow.setFixedSize(self.ARROW_W, self.ARROW_H)
		self.arrow.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
		register(self.arrow, "callout_up.svg")
		self.arrow.raise_()

	def show_below(self, anchor: QWidget, align: Literal["right", "left"]):
		self.adjustSize()
		origin = anchor.mapToGlobal(QPoint(0, anchor.height() + 2))
		if align == "right":
			x = origin.x()
		elif align == "left":
			x = origin.x() + anchor.width() - self.width()
		self.move(x, origin.y())

		# острие хвостика по центру кнопки, но не дальше краёв попапа
		btn_center_x = anchor.mapToGlobal(QPoint(anchor.width() // 2, 0)).x()
		half = self.ARROW_W // 2 + 8
		tip_x = max(half, min(self.width() - half, btn_center_x - x))
		self.arrow.move(tip_x - self.ARROW_W // 2, 0)

		self.show()

	def _callout_path(self) -> str:
		name = f"callout_up_{ThemeChanger.current_theme()}.svg"
		return str(Static.COLOR_ICONS / name)

	def _load_arrow(self):
		self.arrow.load(self._callout_path())

	def keyPressEvent(self, ev):
		if ev.key() == Qt.Key.Key_Escape:
			self.close()
			return
		super().keyPressEvent(ev)

	def hideEvent(self, ev):
		self.closed.emit()
		super().hideEvent(ev)

	def deleteLater(self):
		self.closed.emit()
		return super().deleteLater()


class TitleWidget(TransparentWidget):
	def __init__(self, title: str, descr: str = None, title_svg: Path | None = None, sep: bool = True):
		super().__init__()

		sp = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
		sp.setHeightForWidth(True)
		self.setSizePolicy(sp)

		self.v_lay = QVBoxLayout(self)
		self.v_lay.setContentsMargins(0, 0, 0, 0)
		self.v_lay.setSpacing(5)

		# строка заголовка: [иконка] [текст] [кнопки...]
		self.title_lay = QHBoxLayout()
		self.title_lay.setSpacing(10)
		self.title_lay.setContentsMargins(0, 0, 0, 0)

		self.svg_widget = None
		if title_svg is not None:
			self.svg_widget = QSvgWidget(str(title_svg))
			self.svg_widget.setFixedSize(23, 23)
			self.title_lay.addWidget(self.svg_widget)

		self.title_label = TransparentLabel(title)
		self.title_label.setObjectName("TitleLabel")
		self.title_lay.addWidget(self.title_label)

		self.v_lay.addLayout(self.title_lay)

		if sep:
			self.sep = USep()
			self.v_lay.addWidget(self.sep)

		self.description_widget = None
		if descr:
			self.description_widget = WrapLabel(self, descr)
			self.description_widget.set_style("regular", "regular", "regular")
			self.v_lay.addWidget(self.description_widget)

	def hasHeightForWidth(self) -> bool:
		return self.v_lay.hasHeightForWidth()

	def heightForWidth(self, width: int) -> int:
		return self.v_lay.totalHeightForWidth(width)

	def add_title_button(self, widget: TransparentButton):
		self.title_lay.addStretch()
		self.title_lay.addWidget(widget)

	def set_margins(self, l, t, r, b):
		self.v_lay.setContentsMargins(l, t, r, b)

	def set_text(self, title: str = None, descr: str = None):
		if title is not None:
			self.title_label.setText(title)
		if descr is not None and self.description_widget is not None:
			self.description_widget.setText(descr)


class RightTagButton(UPushButton):
	def __init__(self, icon: Path):
		super().__init__("")
		self.setIcon(QIcon(str(icon)))


class TagWidget(TransparentFrame):
	right_svg_clicked = pyqtSignal()
	clicked = pyqtSignal()

	qss_property_name = "style"
	qss_blue = "blue"
	qss_gray = "gray"
	qss_transparent = "transparent"
	qss_green = "green"
	qss_yellow = "yellow"
	qss_red = "red"

	def __init__(self, text: str = None, l_svg: Path = None, r_svg: Path = None, max_text_width: int = 150):
		super().__init__()
		self.qss_style = self.qss_gray
		self.setFixedHeight(25)
		self.setProperty(self.qss_property_name, self.qss_gray)
		self.set_qss_style(self.qss_gray)
		self.setCursor(Qt.CursorShape.PointingHandCursor)

		self.h_lay = QHBoxLayout(self)
		self.h_lay.setContentsMargins(7, 2, 7, 2)
		self.h_lay.setSpacing(6)
		self.h_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

		self.left_svg_widget: QSvgWidget | None = None
		if l_svg:
			self.set_left_icon(l_svg)

		text = text if text else ""
		self.text_widget = TransparentLabel(text)
		self.text_widget.setMaximumWidth(max_text_width)
		self.text_widget.set_elide(True, ignore_width=False)
		self.h_lay.addWidget(self.text_widget)

		if r_svg:
			self.right_svg_widget = RightTagButton(r_svg)
			self.right_svg_widget.clicked.connect(self.right_svg_cmd)
			self.right_svg_widget.setFixedSize(14, 14)
			self.h_lay.addWidget(self.right_svg_widget)

	# --- левая иконка ---

	def set_left_icon(self, svg: Path):
		"""Добавляет левую иконку или меняет картинку у существующей.

		Виджет переиспользуется, чтобы ссылка в icon_cache.register оставалась рабочей.
		"""
		if self.left_svg_widget is None:
			self.left_svg_widget = QSvgWidget()
			self.left_svg_widget.setFixedSize(14, 14)
			self.h_lay.insertWidget(0, self.left_svg_widget)
		self.left_svg_widget.load(str(svg))

	def remove_left_icon(self):
		"""Убирает левую иконку из тега. Если её не было, ничего не делает."""
		if self.left_svg_widget is None:
			return
		self.h_lay.removeWidget(self.left_svg_widget)
		self.left_svg_widget.hide()
		self.left_svg_widget.deleteLater()
		self.left_svg_widget = None

	# --- стиль и события ---

	def set_qss_style(self, qss_style: str):
		self.qss_style = qss_style
		self.setProperty(self.qss_property_name, qss_style)
		self.style().unpolish(self)
		self.style().polish(self)
		self.update()

	def right_svg_cmd(self, *args):
		self.right_svg_clicked.emit()

	def mouseReleaseEvent(self, ev):
		child = self.childAt(ev.position().toPoint())
		if isinstance(child, RightTagButton):
			return
		self.clicked.emit()
		super().mouseReleaseEvent(ev)


class ArrowActionWidget(LightHoverGroupBox):
	"""Карточка с заголовком, описанием и стрелкой. Испускает clicked по клику в любом месте карточки."""
	clicked = pyqtSignal()

	def __init__(self, title: str, description: str, icon: Path = None, parent=None):
		super().__init__(parent=parent)
		self.setCursor(Qt.CursorShape.PointingHandCursor)
		self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)

		self.main_lay = QHBoxLayout(self)
		self.main_lay.setContentsMargins(10, 10, 10, 10)
		self.main_lay.setSpacing(10)

		content = TransparentWidget()
		self.text_lay = QVBoxLayout(content)
		self.text_lay.setContentsMargins(0, 0, 0, 0)
		self.text_lay.setSpacing(7)

		self.title_widget = TitleWidget(title, description, icon, sep=False)
		self.title_widget.set_margins(2, 0, 2, 0)
		self.text_lay.addWidget(self.title_widget)

		self.start_btn = QSvgWidget(str(gray("arrow_right.svg")))
		self.start_btn.setFixedSize(15, 15)

		self.main_lay.addWidget(content, 1)
		self.main_lay.addWidget(self.start_btn, 0, Qt.AlignmentFlag.AlignVCenter)

	def mouseReleaseEvent(self, event):
		if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
			self.clicked.emit()
		super().mouseReleaseEvent(event)


class FlowLayout(QLayout):
	def __init__(self, parent=None, spacing=7):
		super().__init__(parent)
		self.items = []
		self.spacing = spacing

	def clear(self):
		while self.count():
			child = self.takeAt(0)
			if child and child.widget():
				# Уничтожаем сам виджет, чтобы он не завис в памяти и на экране
				child.widget().deleteLater()
		self.update()

	def addItem(self, item):
		self.items.append(item)

	def count(self):
		return len(self.items)

	def itemAt(self, index):
		if 0 <= index < len(self.items):
			return self.items[index]
		return None

	def takeAt(self, index):
		if 0 <= index < len(self.items):
			return self.items.pop(index)
		return None

	def expandingDirections(self):
		return Qt.Orientation(0)

	def hasHeightForWidth(self):
		return True

	def heightForWidth(self, width):
		return self._do_layout(QRect(0, 0, width, 0), True)

	def setGeometry(self, rect):
		super().setGeometry(rect)
		self._do_layout(rect, False)

	def sizeHint(self):
		return self.minimumSize()

	def minimumSize(self):
		size = QSize(0, 0)

		for item in self.items:
			size = size.expandedTo(item.minimumSize())

		margins = self.contentsMargins()
		size += QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

		return size

	def _do_layout(self, rect, test_only):
		margins = self.contentsMargins()
		rect = rect.adjusted(
			margins.left(),
			margins.top(),
			-margins.right(),
			-margins.bottom()
		)

		x = rect.x()
		y = rect.y()
		line_height = 0

		for item in self.items:
			item_size = item.sizeHint()
			next_x = x + item_size.width() + self.spacing

			if next_x - self.spacing > rect.right() and line_height > 0:
				x = rect.x()
				y += line_height + self.spacing
				next_x = x + item_size.width() + self.spacing
				line_height = 0

			if not test_only:
				item.setGeometry(QRect(QPoint(x, y), item_size))

			x = next_x
			line_height = max(line_height, item_size.height())

		return y + line_height - rect.y() + margins.bottom()


class SvgBg(TransparentLabel):
	clicked_ = pyqtSignal()

	def __init__(self, svg: Path, ww0: int, ww1: int):
		"""
		ww0: размер подложки
		ww1: размер svg внутри подложки
		"""
		super().__init__()
		self.setCursor(Qt.CursorShape.PointingHandCursor)
		self.setFixedSize(ww0, ww0)
		self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
		self.setProperty("style", "base")

		self.svg_widget = QSvgWidget(str(svg), self)
		self.svg_widget.setFixedSize(ww1, ww1)
		self.svg_widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
		self.svg_widget.move((ww0 - ww1) // 2, (ww0 - ww1) // 2)

	def _set_style_state(self, state: str):
		if self.property("style") == state:
			return
		self.setProperty("style", state)
		self.style().unpolish(self)
		self.style().polish(self)
		self.update()

	def set_selected_style(self):
		self._set_style_state("selected")

	def set_base_style(self):
		self._set_style_state("base")

	def mousePressEvent(self, event):
		if event.button() == Qt.MouseButton.LeftButton:
			self._set_style_state("pressed")
		super().mousePressEvent(event)

	def mouseReleaseEvent(self, event):
		if event.button() == Qt.MouseButton.LeftButton:
			if self.rect().contains(event.pos()):
				self.clicked_.emit()
			self._set_style_state("base")
		super().mouseReleaseEvent(event)


class MfPathWidget(LightHoverGroupBox):
	changed = pyqtSignal()
	path_chosen = pyqtSignal(str)   # путь стал доступен, можно применять
	user_busy = pyqtSignal(bool)

	ACCENT_WIDTH = 8

	def __init__(self, mf: Mf):
		super().__init__()
		self.setCursor(Qt.CursorShape.PointingHandCursor)
		self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
		self.setAcceptDrops(True)
		self._relink_task = None
		self._probes: set = set()
		self.mf = mf
		self.draft_mf_path = mf.mf_path if mf else None

		# результат фоновой проверки: путь, для которого он получен, и доступность
		self._avail_path: str | None = None
		self._avail = False

		self.main_lay = QVBoxLayout(self)
		self.main_lay.setContentsMargins(10, 10, 10, 10)
		self.main_lay.setSpacing(8)

		self.title_wid = TitleWidget(
			title="",
			title_svg=Static.COLOR_ICONS / "connection_red.svg",
			sep=True
		)
		self.title_wid.set_margins(2, 0, 2, 0)
		self.main_lay.addWidget(self.title_wid)

		body = TransparentWidget()
		body_lay = QHBoxLayout(body)
		body_lay.setContentsMargins(0, 0, 0, 0)
		body_lay.setSpacing(10)
		self.main_lay.addWidget(body)

		self.accent = TransparentFrame()
		self.accent.setObjectName("StatusAccent")
		self.accent.setFixedWidth(self.ACCENT_WIDTH)
		self.accent.setProperty("state", "warn")
		body_lay.addWidget(self.accent)

		content = TransparentWidget()
		self.text_lay = QVBoxLayout(content)
		self.text_lay.setContentsMargins(0, 0, 0, 0)
		self.text_lay.setSpacing(0)
		if mf:
			text = mf.mf_path
		else:
			text = Lng.catalog_not_found
		self.mf_path_wid = WrapLabel(self, text)
		# self.mf_path_wid.set_elide(True)
		self.mf_path_wid.set_style("regular", "regular", "regular", True)
		self.text_lay.addWidget(self.mf_path_wid)

		self.text_lay.addSpacing(5)

		self.descr_wid = WrapLabel(self, Lng.catalog_was_moved)
		self.text_lay.addWidget(self.descr_wid)

		bottom_text_wrapper = TransparentWidget()
		self.text_lay.addWidget(bottom_text_wrapper)
		bottom_text_lay = QVBoxLayout(bottom_text_wrapper)
		bottom_text_lay.setContentsMargins(0, 0, 0, 2)
		bottom_text_lay.setSpacing(0)

		self.path_label = TransparentLabel(Lng.press_choose_catalog)
		self.path_label.set_style("regular", "regular", "regular")
		self.path_label.set_elide(True)
		bottom_text_lay.addWidget(self.path_label)

		self.start_btn = QSvgWidget(str(gray("arrow_right.svg")))
		self.start_btn.setFixedSize(15, 15)

		body_lay.addWidget(content, 1)
		body_lay.addWidget(self.start_btn, 0, Qt.AlignmentFlag.AlignVCenter)

		self.title_wid.raise_()
		self.update_ui()
		self._probe_path()

	# --- Фоновая проверка доступности ---

	def _probe_path(self):
		"""Фоновая проверка текущего draft_mf_path. Результат придёт в _on_probe_done."""
		path = self.draft_mf_path
		if not path:
			self._avail_path = None
			self._avail = False
			self.update_ui()
			return
		task = PathProbe(path)
		self._probes.add(task)
		task.sigs.done.connect(self._on_probe_done)
		task.sigs.done.connect(lambda *_, t=task: self._probes.discard(t))
		UThreadPool.start(task)

	def _on_probe_done(self, path: str, ok: bool):
		self.set_availability(path, ok)

	def set_availability(self, path: str, ok: bool):
		"""Результат фоновой проверки. Ответ для старого пути отбрасывается."""
		if path != self.draft_mf_path:
			return
		was_ok = self._avail and self._avail_path == path
		self._avail_path = path
		self._avail = ok
		self.update_ui()
		if ok and not was_ok:
			self.path_chosen.emit(path)

	def _path_exists(self) -> bool:
		# без обращения к диску: только результат фоновой проверки
		return self._avail and self._avail_path == self.draft_mf_path

	# --- Relink ---

	@staticmethod
	def apply_relink(mf: Mf, old_path: str, new_path: str) -> bool:
		"""
		Тихая замена пути после проверки идентичности. old_mf_path не ставим:
		проверка уже пройдена, диалог PathMismatch не нужен.
		"""
		if mf.mf_path != old_path:
			return False
		mf.mf_path = new_path
		Mf.write_json_data()
		return True

	def relink_silently(self):
		"""Вызывать после того, как фоновая проверка сообщила о недоступном пути."""
		if self.mf is None or not self.draft_mf_path or self._relink_task is not None:
			return
		task = MfRelinker([(self.mf.mf_alias, self.draft_mf_path)])
		self._relink_task = task
		task.sigs.finished_.connect(self._on_relink_found)
		UThreadPool.start(task)

	def _on_relink_found(self, found: list):
		self._relink_task = None
		for _alias, old, new, _percent in found:
			# пользователь мог выбрать другой путь, пока шла проверка
			if self.draft_mf_path != old:
				continue
			if self.mf is not None:
				MfPathWidget.apply_relink(self.mf, old, new)
			self.set_path(new)                 # без changed
			self.set_availability(new, True)   # новый путь найден, сразу зелёный статус

	# --- Отображение ---

	def _set_accent_state(self, state: str):
		if self.accent.property("state") == state:
			return
		self.accent.setProperty("state", state)
		self.accent.style().unpolish(self.accent)
		self.accent.style().polish(self.accent)
		self.accent.update()

	def update_ui(self):
		if self._path_exists():
			self.title_wid.set_text(Lng.connected)
			self.title_wid.svg_widget.load(str(Static.COLOR_ICONS / "connection_green.svg"))
			self.descr_wid.setText(Lng.catalog_was_found)
			self.setToolTip(self.draft_mf_path)
			self._set_accent_state("ok")

			self.mf_path_wid.setText(self.draft_mf_path)

		else:
			self.title_wid.set_text(Lng.no_connection)
			self.title_wid.svg_widget.load(str(Static.COLOR_ICONS / "connection_red.svg"))
			self.descr_wid.setText(Lng.catalog_was_moved)
			self.setToolTip(self.mf.mf_path if self.mf else Lng.new_catalog)
			self._set_accent_state("warn")

	# --- Смена пути ---

	def update_path(self, new_path: str):
		"""Единый метод обновления пути из любых событий (обзор или drop)."""
		self.draft_mf_path = new_path.rstrip(os.sep)
		self.changed.emit()
		self.update_ui()
		self._probe_path()

	@staticmethod
	def apply_path(mf: Mf, new_path: str) -> None:
		"""Единая запись нового пути каталога. old_mf_path нужен сканеру для проверки PathMismatch."""
		if new_path == mf.mf_path:
			return
		mf.old_mf_path = mf.mf_path
		mf.mf_path = new_path
		Mf.write_json_data()

	def show_found_alert(self):
		"""Одинаковый алерт «Каталог найден» для смены пути в любом окне."""
		self.allert = AllertWin(Lng.catalog_found, "blue", "green")
		self.allert.confirm_btn.setText(Lng.ok)
		self.allert.ok_clicked.connect(self.allert.deleteLater)
		self.allert.center_to_parent(self.window())
		QTimer.singleShot(300, self.allert.show)

	def set_path(self, path: str | None):
		"""Восстанавливает путь без сигнала changed (не считается изменением пользователя)."""
		self.draft_mf_path = path.rstrip(os.sep) if path else None
		self.update_ui()
		self._probe_path()

	def validate_and_show_win(self):
		if not self._path_exists():
			self.allert = AllertWin(Lng.select_catalog_path, "blue", "yellow")
			self.allert.center_to_parent(self.window())
			self.allert.show()
			return None
		return self.draft_mf_path

	# --- Диалог выбора папки ---

	def _initial_dialog_dir(self) -> str:
		"""Папка для старта диалога: путь каталога, если он доступен, иначе Загрузки."""
		if self.draft_mf_path and os.path.isdir(self.draft_mf_path):
			return self.draft_mf_path
		downloads = os.path.expanduser("~/Downloads")
		return downloads if os.path.isdir(downloads) else os.path.expanduser("~")

	def dialog_dir(self):
		directory = self._initial_dialog_dir()
		self.user_busy.emit(True)
		try:
			url = QFileDialog.getExistingDirectory(self.window(), "", directory)
		finally:
			self.user_busy.emit(False)
		if url and os.path.isdir(url):
			self.update_path(url)

	# --- События мыши и drag-n-drop ---

	def mouseReleaseEvent(self, event):
		if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
			self.dialog_dir()
		super().mouseReleaseEvent(event)

	def dragEnterEvent(self, a0):
		if a0.mimeData().hasUrls():
			a0.accept()
		return super().dragEnterEvent(a0)

	def dropEvent(self, a0):
		if a0.mimeData().hasUrls():
			url = a0.mimeData().urls()[0].toLocalFile()
			if url and os.path.isdir(url):
				self.update_path(url)
				a0.acceptProposedAction()
				return
		return super().dropEvent(a0)

	def resizeEvent(self, a0):
		super().resizeEvent(a0)


class SaveChangesWidget(TransparentWidget):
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

		self.attention_icon = TagWidget(Lng.unsaved_changes, gray("attention.svg"), max_text_width=210)
		self.attention_icon.set_qss_style(self.attention_icon.qss_yellow)
		self.h_lay.addWidget(self.attention_icon)

		self.h_lay.addSpacing(5)

		self.cancel_button = UPushButton(Lng.close)
		self.cancel_button.clicked.connect(self.cancel_clicked.emit)
		self.h_lay.addWidget(self.cancel_button)

		self.save_button = ActiveButton(Lng.save_changes)
		self.save_button.clicked.connect(self.save_clicked.emit)
		self.h_lay.addWidget(self.save_button)

		self.hide_warning()

	def show_warning(self):
		self.attention_icon.show()

	def hide_warning(self):
		self.attention_icon.hide()

	def add_left_button(self, widget: UPushButton):
		self.h_lay.insertWidget(0, widget)


class AutoUpdateMf(LightHoverGroupBox):
	def __init__(self, mf: Mf | None = None, initial: bool = False):
		super().__init__()
		self.mf = mf   # None при создании: значение только хранится в виджете
		self._value = mf.auto_update if mf is not None else initial

		self.setCursor(Qt.CursorShape.PointingHandCursor)
		self.content_layout = QHBoxLayout(self)

		self.title_widget = TitleWidget(
			title=self._title_text(),
			descr=Lng.auto_updates_descr,
			title_svg=self._icon_path(),
			sep=False,
		)
		self.content_layout.addWidget(self.title_widget)

		self.checkbox = UCheckBox()
		self.checkbox.setChecked(self._value)
		# чекбокс только показывает состояние, клики обрабатывает виджет целиком
		self.checkbox.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
		self.content_layout.addWidget(self.checkbox)

	def _title_text(self) -> str:
		return Lng.auto_updates_on if self._value else Lng.auto_updates_off

	def _icon_path(self):
		name = "updates_on.svg" if self._value else "updates_off.svg"
		return Static.COLOR_ICONS / name

	def value(self) -> bool:
		"""Текущее значение, которое сохранит окно при подтверждении."""
		return self._value

	def set_value(self, value: bool):
		"""Обновляет состояние и вид без записи в Mf и JSON."""
		self._value = bool(value)
		self.checkbox.setChecked(self._value)
		self.title_widget.set_text(self._title_text())
		self.title_widget.svg_widget.load(str(self._icon_path()))

	def cmd(self):
		self.set_value(not self._value)
		if self.mf is not None:
			self.mf.auto_update = self._value
			Mf.write_json_data()

	def set_mf(self, mf: Mf):
		self.mf = mf
		self.set_value(mf.auto_update)

	def mouseReleaseEvent(self, event):
		if event.button() == Qt.MouseButton.LeftButton:
			self.cmd()
		return super().mouseReleaseEvent(event)