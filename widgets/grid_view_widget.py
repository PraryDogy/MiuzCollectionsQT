import os
from contextlib import contextmanager

from PyQt6.QtCore import (QEvent, QMimeData, QPoint, QRect, QRectF, QSize, Qt,
                          QTimer, QUrl, pyqtSignal)
from PyQt6.QtGui import (QAction, QColor, QContextMenuEvent, QDrag, QFont,
                         QFontMetrics, QHelpEvent, QImage, QKeyEvent,
                         QMouseEvent, QPainter, QPixmap, QResizeEvent)
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (QApplication, QHBoxLayout, QRubberBand, QToolTip,
                             QVBoxLayout)

from cfg import Dynamic, JsonData, Static
from system.icon_cache import gray
from system.items import DataItem, Mf
from system.lang import Lng
from system.qrunnable import (ThumbArrayTask, ThumbHddLoader, ThumbnailsLoader,
                              ThumbSignals, UThreadPool)
from system.utils import Utils

from ._base_widgets import (TransparentFrame, TransparentLabel,
                            TransparentWidget, UMenu, UScrollVerticalArea)
from ._grid_controls import GridToolBar, NewBanner, UpBtn
from .actions import (CopyFiles, CopyPath, GoToThumbnail, OpenInView,
                      PasteFiles, RemoveFiles, RevealInFinder, Save, SetFav,
                      ShowTogetherAction, UpdateThumbAction, WinInfoAction)
from ._view_base import ViewContract, bind_toolbar
from system.qrunnable import (ThumbArrayTask, ThumbHddLoader, ThumbnailsLoader,
							  ThumbSignals, ThumbStyle, UThreadPool)

class ThumbImgWidget(TransparentLabel):
	_badge_font = None  # общий для всех миниатюр, создаётся лениво
	_new_color = QColor(22, 120, 52)      # тёмно-зелёный: белый текст контрастен (около 5.6:1)

	def __init__(self):
		super().__init__()
		self.setAlignment(Qt.AlignmentFlag.AlignCenter)
		# клики не перехватываем: попадание считает Thumb по своим зонам
		self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
		self._saved_pixmap = None
		self.badge_text = ""
		self._is_new = False

	@classmethod
	def _get_font(cls) -> QFont:
		if cls._badge_font is None:
			f = QFont(QApplication.font())
			f.setBold(True)
			f.setPointSizeF(max(7.0, f.pointSizeF() * 0.85))
			cls._badge_font = f
		return cls._badge_font

	def set_badge_text(self, text: str):
		self.badge_text = text
		self.update()

	def set_new(self, value: bool):
		if self._is_new != value:
			self._is_new = value
			self.update()

	@staticmethod
	def _draw_badge(p: QPainter, rect: QRect, text: str, bg: QColor):
		r = QRectF(rect)
		# тень: тёмный слой на 1 px ниже, плашка не теряется на светлых фото
		p.setPen(Qt.PenStyle.NoPen)
		p.setBrush(QColor(0, 0, 0, 90))
		p.drawRoundedRect(r.translated(0, 1), 4, 4)
		# сама плашка без обводки
		p.setPen(Qt.PenStyle.NoPen)
		p.setBrush(bg)
		p.drawRoundedRect(r, 4, 4)
		# текст
		p.setPen(QColor(255, 255, 255))
		p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

	def paintEvent(self, event):
		super().paintEvent(event)
		has_pixmap = self.pixmap() is not None and not self.pixmap().isNull()
		show_ext = bool(self.badge_text) and has_pixmap
		if not show_ext and not self._is_new:
			return

		p = QPainter(self)
		p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
		p.setFont(self._get_font())
		fm = p.fontMetrics()

		pad_x, pad_y, margin = 6, 3, 6
		h = fm.height() + pad_y * 2

		top = margin
		if show_ext:
			w = fm.horizontalAdvance(self.badge_text) + pad_x * 2
			rect = QRect(self.width() - w - margin, top, w, h)
			self._draw_badge(p, rect, self.badge_text, QColor(0, 0, 0, 230))
			top += h + 4

		if self._is_new:
			w = fm.horizontalAdvance(Lng.new) + pad_x * 2
			rect = QRect(self.width() - w - margin, top, w, h)
			self._draw_badge(p, rect, Lng.new, self._new_color)

		p.end()

	def show_updating(self):
		"""Показывает текст 'обновление' вместо изображения."""
		self._saved_pixmap = self.pixmap()
		self.setPixmap(QPixmap())
		self.setText(Lng.updating)

	def restore_image(self):
		"""Удаляет текст и возвращает исходное изображение."""
		self.setText("")
		if self._saved_pixmap:
			self.setPixmap(self._saved_pixmap)


class ThumbFilenameWid(TransparentLabel):
	def __init__(self, filename: str):
		super().__init__(filename)
		self.set_elide(True)
		self.setAlignment(Qt.AlignmentFlag.AlignCenter)
		self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)


class ThumbModWidget(TransparentLabel):
	"""Подпись даты изменения. При show_root добавляется вторая строка с каталогом."""

	def __init__(self, data_item: DataItem, show_root: bool):
		super().__init__("")
		self.data_item = data_item
		self.show_root = show_root
		self.set_elide(True)
		self.setAlignment(Qt.AlignmentFlag.AlignCenter)
		self.set_style("gray", "regular", "regular")
		self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
		self.set_text()

	def _root_folder_name(self) -> str:
		root = os.path.dirname(self.data_item.rel_path)
		if len(root) == 1:
			return Lng.all_images
		return root.split(os.sep)[1]

	def set_text(self):
		lines = [f"{Lng.changed_short} {self.data_item.day_month_year}"]
		if self.show_root:
			lines.append(self._root_folder_name())
		self.setText("\n".join(lines))


class Thumb(TransparentFrame):
	sym_star = "\U00002605"
	thumb_width = 0
	thumb_offset = 0
	img_w = 0       # ширина области картинки
	img_h = 0       # высота области картинки
	frame_w = 0     # полная ширина виджета Thumb
	frame_h = 0     # полная высота виджета Thumb
	show_root_folder = False   # решается один раз в calculate_size, общее для всей сетки
	BORDER_W = 2  # должна совпадать с border в QSS для Thumb и SquareThumb
	THUMB_STYLE = ThumbStyle.PLAIN

	# не передавай PARENT в Thumb, иначе не отображаются

	def __init__(self, data_item: DataItem):
		super().__init__()
		self.setCursor(Qt.CursorShape.PointingHandCursor)
		self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

		self.row, self.col, self.idx = 0, 0, 0   # idx — линейный индекс в сетке
		self.data_item = data_item
		if self.data_item.fav:
			self.data_item.filename = f"{self.sym_star} {self.data_item.filename}"

		self._size_key = None
		self._framed = False
		# размер (индекс из THUMB_WIDTHS), который нарисован сейчас
		self._shown_idx: int | None = None
		# запрос, который ждёт ответа: (req_id, idx размера)
		self._req_id = 0
		self._requested: tuple[int, int] | None = None
		# зоны клика в координатах Thumb: реальная картинка и имя
		self._hit_zones: list[QRect] = []

		# --- Layout ---
		self.v_lay = QVBoxLayout(self)
		self.v_lay.setSpacing(3)
		self.v_lay.setAlignment(Qt.AlignmentFlag.AlignTop)

		self.img_wid = ThumbImgWidget()
		self.v_lay.addWidget(self.img_wid, alignment=Qt.AlignmentFlag.AlignCenter)
		self.img_wid.set_badge_text(self.data_item.ext)

		self._add_captions()
		self.set_text_and_size()
		self.set_tooltip()

	# --- Геометрия: считается один раз в calculate_size ---

	@classmethod
	def _img_box_size(cls) -> tuple[int, int]:
		return (cls.thumb_width + cls.thumb_offset, cls.thumb_width)

	@classmethod
	def _margins(cls) -> tuple[int, int, int, int]:
		return (10, 10, 10, 5)

	@classmethod
	def _captions_height(cls) -> int:
		fm = QFontMetrics(QApplication.font())
		name_lines = 1
		extra = 2 if cls.show_root_folder else 1   # дата (и каталог)
		return fm.height() * (name_lines + extra) + 5 + 3 * 3

	@classmethod
	def calculate_size(cls):
		ind = Dynamic.current_pixmap_size_index
		cls.thumb_width = Static.THUMB_WIDTHS[ind]
		cls.thumb_offset = Static.THUMB_OFFSETS[ind]
		cls.show_root_folder = bool(JsonData.root_folder_name)

		cls.img_w, cls.img_h = cls._img_box_size()
		left, top, right, bottom = cls._margins()
		b = cls.BORDER_W * 2
		cls.frame_w = cls.img_w + left + right + b
		cls.frame_h = cls.img_h + cls._captions_height() + b + cls._vertical_pad()

	@classmethod
	def _vertical_pad(cls) -> int:
		"""Вертикальные поля, которые должны входить в высоту виджета."""
		return 0

	# --- Построение лейаута ---

	def _caption_text(self) -> str:
		return self.data_item.filename

	def set_tooltip(self):
		ext = f"{Lng.type_}: {self.data_item.ext}"
		filename = f"{Lng.file_name}: {self.data_item.filename}"
		location = f"{Lng.location}: {self.data_item.abs_path}"
		modified = f"{Lng.changed}: {self.data_item.day_month_year} {self.data_item.hour_min_sec}"
		self.setToolTip("\n".join([ext, filename, location, modified]))

	def _add_captions(self):
		self.v_lay.setContentsMargins(*self._margins())
		self.v_lay.addSpacing(2)
		self.filename_widget = ThumbFilenameWid(self.data_item.filename)
		self.v_lay.addWidget(self.filename_widget, alignment=Qt.AlignmentFlag.AlignCenter)
		self.mod_widget = ThumbModWidget(self.data_item, self.show_root_folder)
		self.v_lay.addWidget(self.mod_widget, alignment=Qt.AlignmentFlag.AlignCenter)

	def update_langs(self):
		self.mod_widget.set_text()
		self.set_tooltip()

	# --- Зоны клика ---

	def _has_name_zone(self) -> bool:
		return getattr(self, "filename_widget", None) is not None

	def _update_hit_zones(self):
		"""Зоны клика в координатах Thumb: только реально нарисованная картинка и имя."""
		zones = []
		pm = self.img_wid.pixmap()
		if pm is not None and not pm.isNull():
			# картинка центрируется внутри img_wid (AlignCenter)
			dpr = pm.devicePixelRatio()
			w = round(pm.width() / dpr)
			h = round(pm.height() / dpr)
			iw = self.img_wid
			x = iw.x() + (iw.width() - w) // 2
			y = iw.y() + (iw.height() - h) // 2
			zones.append(QRect(x, y, w, h))
		if self._has_name_zone():
			zones.append(self.filename_widget.geometry())
		self._hit_zones = zones

	def is_hit(self, pos: QPoint) -> bool:
		return any(z.contains(pos) for z in self._hit_zones)

	# --- Стили ---

	def _update_style(self):
		# Принудительное обновление QSS-стиля виджета
		self.style().unpolish(self)
		self.style().polish(self)

	def _set_framed(self, value: bool):
		# polish дорогой, поэтому вызываем только при реальном изменении
		if self._framed == value:
			return
		self._framed = value

		if value:
			value = "frame"
		else:
			value = "noframe"

		self.setProperty("framed", value)
		self._update_style()

	def set_frame(self):
		self._set_framed(True)

	def set_no_frame(self):
		self._set_framed(False)

	def set_new(self, value: bool):
		self.img_wid.set_new(value)

	# --- Картинка ---

	def needs_load(self, idx: int) -> bool:
		"""True, если нужного размера нет ни на экране, ни в очереди."""
		pending_idx = self._requested[1] if self._requested else None
		return idx != self._shown_idx and idx != pending_idx

	def mark_requested(self, idx: int) -> int:
		"""Новый запрос отменяет предыдущий: его ответ будет отброшен."""
		self._req_id += 1
		self._requested = (self._req_id, idx)
		return self._req_id

	def apply_pixmap(self, req_id: int, idx: int, qimg: QImage) -> bool:
		"""Ставит картинку, если она отвечает на последний запрос. Устаревшие ответы отбрасываются."""
		if self._requested != (req_id, idx):
			return False
		self._requested = None
		self._shown_idx = idx
		self.img_wid.setPixmap(QPixmap.fromImage(qimg))
		self._update_hit_zones()
		return True

	def unload_pixmap(self):
		"""Освобождает QPixmap у виджета вне экрана. Геометрия и подписи остаются."""
		self.img_wid.clear()
		self._shown_idx = None
		self._requested = None
		self._update_hit_zones()

	def set_text_and_size(self):
		# только геометрия, картинку не трогаем
		key = (self.img_w, self.img_h, self.frame_w, self.frame_h)
		if key != self._size_key:
			self._size_key = key
			self.img_wid.setFixedSize(self.img_w, self.img_h)
			self.setFixedWidth(self.frame_w)
			self._update_hit_zones()

	# --- Избранное ---

	def _set_fav_data(self, value: int):
		self.data_item.fav = 1 if value else 0
		base = os.path.basename(self.data_item.rel_path)
		self.data_item.filename = f"{self.sym_star} {base}" if value else base

	def _update_caption(self):
		self.filename_widget.setText(self._caption_text())

	def set_fav(self, value: int):
		self._set_fav_data(value)
		self._update_caption()

	def has_pixmap(self) -> bool:
		return self._shown_idx is not None


class SquareThumb(Thumb):
	THUMB_STYLE = ThumbStyle.COVER
	GAP = 2   # отступ картинки от рамки с каждой стороны, px

	@classmethod
	def _margins(cls) -> tuple[int, int, int, int]:
		return (cls.GAP, cls.GAP, cls.GAP, cls.GAP)

	@classmethod
	def _vertical_pad(cls) -> int:
		# поля сверху и снизу, которые входят в высоту виджета
		return 2 * cls.GAP

	@classmethod
	def _img_box_size(cls) -> tuple[int, int]:
		return (cls.thumb_width, cls.thumb_width)

	@classmethod
	def _captions_height(cls) -> int:
		return 0

	def _add_captions(self):
		# Подписей нет. Картинка центрируется, чтобы лишняя высота делилась поровну
		self.v_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
		self.v_lay.setContentsMargins(*self._margins())

	def _update_caption(self):
		# Подписи нет, обновлять нечего
		pass


class PixmapPool:
	"""
	Держит QPixmap только у недавно показанных виджетов.
	Видимые виджеты не выгружаются, даже если их больше capacity.
	"""

	def __init__(self, capacity: int = 80):
		self.capacity = capacity
		self._shown: dict[Thumb, None] = {}   # порядок вставки = давность показа

	def mark_shown(self, wid: "Thumb", visible: set):
		self._shown.pop(wid, None)
		self._shown[wid] = None
		self.trim(visible)

	def forget(self, wid: "Thumb"):
		self._shown.pop(wid, None)

	def trim(self, visible: set):
		limit = max(self.capacity, 2 * len(visible))
		for wid in list(self._shown):
			if len(self._shown) <= limit:
				break
			if wid in visible:
				continue
			wid.unload_pixmap()
			del self._shown[wid]

	def clear(self):
		self._shown.clear()


class GridViewParent(ViewContract, TransparentWidget):
	load_st_grid = pyqtSignal()
	reload_requested = pyqtSignal()
	scan_all_forced = pyqtSignal()
	scan_current_forced = pyqtSignal()
	remove_files = pyqtSignal(list)
	save_files = pyqtSignal(list)
	path_bar_update = pyqtSignal(str)
	open_img_view = pyqtSignal()
	open_info_win = pyqtSignal(DataItem)
	copy_path = pyqtSignal(list)
	reveal_in_finder = pyqtSignal(list)
	set_fav = pyqtSignal(tuple)
	open_in_app = pyqtSignal(tuple)
	paste_files = pyqtSignal()
	set_files_to_copy = pyqtSignal(list)
	update_thumb = pyqtSignal(list)
	go_to_thumbnail = pyqtSignal(str)
	finished_ = pyqtSignal()
	open_filters_win = pyqtSignal()
	selection_count_changed = pyqtSignal(int)
	thumb_cls = Thumb
	clear_word_search = pyqtSignal()
	open_word_search = pyqtSignal()
	clear_img_search = pyqtSignal()
	open_img_search = pyqtSignal()
	reset_all_filters = pyqtSignal()
	open_not_found = pyqtSignal()
	not_found_list = pyqtSignal(list)
	MAX_THUMBS = 80
	_VIEWPORT_HANDLERS = {
		QEvent.Type.MouseButtonPress: "mousePressEvent",
		QEvent.Type.MouseMove: "mouseMoveEvent",
		QEvent.Type.MouseButtonRelease: "mouseReleaseEvent",
		QEvent.Type.MouseButtonDblClick: "mouseDoubleClickEvent",
		QEvent.Type.ContextMenu: "contextMenuEvent",
	}

	def __init__(self):
		super().__init__()
		qimage = QImage(str(Static.COLOR_ICONS / "copy_files.svg"))
		qimage_scaled = Utils.scale_qimage_dpr(qimage, 80)
		self.copy_files_icon = QPixmap.fromImage(qimage_scaled)
		self._freeze_depth = 0

		# --- Состояние и данные ---
		self.wid_under_mouse: Thumb | None = None
		self.origin_pos = QPoint()
		self._sel: dict[Thumb, None] = {}      # выделение: порядок вставки, O(1)
		self.ordered: list[Thumb] = []         # виджеты в порядке отображения, idx = позиция
		self._cols = 1
		self._layout_cols = -1                 # колонки последней раскладки
		self._layout_count = -1                # число виджетов последней раскладки
		self.cell_to_wid: dict[tuple, Thumb] = {}
		self.url_to_wid: dict[str, Thumb] = {}
		self.files_to_copy = set()
		self._swallow_wheel = False            # гасим прокрутку до конца жеста и инерции

		# новые файлы, пришедшие пока пользователь не наверху
		self._pending_new: dict[str, DataItem] = {}
		# файлы с бейджем «новый»: живут до выделения или пересборки сетки
		self._new_paths: set[str] = set()

		# --- Дозагрузка ---
		self._loading_more = False
		self._exhausted = False

		# --- Уведомление о числе выделенных ---
		self._sel_notify_enabled = True
		self._last_sel_count = 0

		self._hgap = 0          # горизонтальный промежуток: одинаковый между колонками и по краям
		self._layout_hgap = -1  # промежуток последней раскладки

		self._sel_on_release: Thumb | None = None   # выделение, которое сузим при release, если не было drag

		# --- Приложения для «Открыть в…» приходят из WinMain ---
		self._image_apps: dict[str, str] = {}

		# --- Раскладка: settle после ресайза и прокрутки ---
		self._settle_timer = QTimer(self)
		self._settle_timer.setSingleShot(True)
		self._settle_timer.timeout.connect(self.rearrange)
		self._settle_debounce_ms = 200

		# --- Загрузка миниатюр ---
		self._thumb_signals = ThumbSignals()
		self._thumb_signals.done.connect(self._on_thumb_loaded)
		self._pixmap_pool = PixmapPool(capacity=self.MAX_THUMBS)
		self._visible_cache: set = set()   # видимые виджеты последней раскладки

		self.v_layout = QVBoxLayout(self)
		self.v_layout.setContentsMargins(0, 0, 0, 0)
		self.v_layout.setSpacing(0)

		# общая панель: кнопки и теги; баннер «новые» живёт поверх области прокрутки
		self.grid_toolbar = GridToolBar()
		bind_toolbar(self, self.grid_toolbar)
		self.grid_toolbar.empty_clicked.connect(self.clear_selected_widgets)
		self.grid_toolbar.context_requested.connect(self._show_empty_menu)
		self.v_layout.addWidget(self.grid_toolbar)

		self.scroll_area = UScrollVerticalArea()
		self.v_layout.addWidget(self.scroll_area, stretch=1)

		# --- Вкладка прокрутки ---
		self.scroll_wid = TransparentFrame()
		self.scroll_area.setWidget(self.scroll_wid)
		self.setMouseTracking(True)                  # hover без нажатой кнопки
		self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
		self.scroll_area.viewport().setMouseTracking(True)
		self._tooltip_wid: Thumb | None = None       # миниатюра, для которой показана подсказка

		self.scroll_layout = QVBoxLayout(self.scroll_wid)
		self.scroll_layout.setContentsMargins(0, 0, 0, 0)
		self.scroll_layout.setSpacing(0)
		self.scroll_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

		# кнопки на self, а не на viewport: viewport сдвигает дочерние виджеты при прокрутке
		self.up_btn = UpBtn(self)
		self.up_btn.scroll_to_top.connect(self._show_pending)
		self.up_btn.hide()

		# баннер «новые» плавает поверх области миниатюр, под тулбаром
		self.new_banner = NewBanner()
		self.new_banner.setParent(self)
		self.new_banner.clicked.connect(self._show_pending)
		self.new_banner.hide()

		# виджеты миниатюр лежат прямо в grid_wid, раскладка ручная (без QGridLayout)
		self.grid_wid = TransparentFrame()
		self.scroll_layout.addWidget(self.grid_wid)

		# Клики по пустой области часто попадают не в Grid, а в один из
		# внутренних виджетов QScrollArea. Возвращаем фокус Grid и забираем
		# клавиши навигации до того, как QScrollArea прокрутит содержимое.
		self._focus_event_wids = (
			self.scroll_area,
			self.scroll_area.viewport(),
			self.scroll_wid,
			self.grid_wid,
		)
		for wid in self._focus_event_wids:
			wid.installEventFilter(self)
		self.rubberBand = QRubberBand(QRubberBand.Shape.Rectangle, self.scroll_area.viewport())
		self.scroll_area.verticalScrollBar().valueChanged.connect(self.checkScrollValue)
		# фокус всегда уходит на сетку миниатюр: клавиши обрабатывает фильтр grid_wid
		self.grid_wid.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
		self.setFocusProxy(self.grid_wid)

	# --- Кнопка «наверх», баннер и счётчик новых ---

	def _update_up_btn(self, value: int | None = None):
		if value is None:
			value = self.scroll_area.verticalScrollBar().value()
		pending = len(self._pending_new)
		self.new_banner.set_count(pending)
		self._place_banner()
		self.up_btn.set_pending(pending)
		self.up_btn.setVisible(value != 0)

	def _place_banner(self):
		# координаты в системе self: баннер сверху по центру области прокрутки
		self.new_banner.place_over(self.scroll_area.geometry())

	def _calc_hgap(self, cols: int) -> int:
		"""Промежуток, при котором cols колонок заполняют всю ширину области прокрутки."""
		cw = self.thumb_cls.frame_w
		free = self.scroll_area.viewport().width() - cols * cw
		return max(self.get_grid_spacing(), free // (cols + 1))

	# --- Выделение ---

	@property
	def selected_widgets(self) -> list[Thumb]:
		return list(self._sel)

	def _notify_selection(self):
		if not self._sel_notify_enabled:
			return
		n = len(self._sel)
		if n != self._last_sel_count:
			self._last_sel_count = n
			self.selection_count_changed.emit(n)

	def _bulk_selection(self, fn):
		self._sel_notify_enabled = False
		try:
			fn()
		finally:
			self._sel_notify_enabled = True
			self._notify_selection()

	def _add_sel(self, wid: Thumb):
		if wid not in self._sel:
			self._sel[wid] = None
			wid.set_frame()
			if wid.data_item.rel_path in self._new_paths:
				self._new_paths.discard(wid.data_item.rel_path)
				wid.set_new(False)
			self._notify_selection()

	def _remove_sel(self, wid: Thumb):
		if wid in self._sel:
			del self._sel[wid]
			wid.set_no_frame()
			self._notify_selection()

	def on_not_found(self, words: list[str]):
		self.not_found_list.emit(words)

	def clear_selected_widgets(self):
		for w in self._sel:
			w.set_no_frame()
		self._sel.clear()
		self._notify_selection()

	def wid_to_selected_widgets(self, wid: Thumb):
		if isinstance(wid, Thumb):
			self._add_sel(wid)

	def select_by_url(self, path: str):
		if path in self.url_to_wid:
			wid = self.url_to_wid.get(path)
			self.clear_selected_widgets()
			self.wid_to_selected_widgets(wid)

	def selected_urls(self) -> list[str]:
		return [w.data_item.rel_path for w in self._sel]

	def select_by_urls(self, urls: list[str]):
		def apply():
			self.clear_selected_widgets()
			for url in urls:
				wid = self.url_to_wid.get(url)
				if wid is not None:
					self._add_sel(wid)
		self._bulk_selection(apply)

	# --- Геометрия ---

	def get_grid_spacing(self):
		if JsonData.view_mode == 0:
			return 5
		return Static.GRID_SPACINGS[Dynamic.current_pixmap_size_index]

	def get_max_columns(self):
		if not self.url_to_wid:
			return 1
		spacing = self.get_grid_spacing()
		thumb_w = self.thumb_cls.frame_w + spacing
		total_w = self.scroll_area.viewport().width() - spacing * 2
		if thumb_w <= 0 or total_w <= 0:
			return 1
		return max(1, total_w // thumb_w)

	@contextmanager
	def _frozen(self):
		# вложенные батчи: обновление выключается на верхнем уровне и включается один раз
		self._freeze_depth += 1
		if self._freeze_depth == 1:
			self.scroll_area.viewport().setUpdatesEnabled(False)
		try:
			yield
		finally:
			self._freeze_depth -= 1
			if self._freeze_depth == 0:
				self.scroll_area.viewport().setUpdatesEnabled(True)
				self.scroll_area.viewport().update()

	def _grid_metrics(self) -> tuple[int, int, int]:
		sp = self.get_grid_spacing()
		return sp, self.thumb_cls.frame_w, self.thumb_cls.frame_h

	def _place_widget(self, idx: int, w: Thumb):
		sp, cw, ch = self._grid_metrics()
		row, col = divmod(idx, self._cols)
		w.idx, w.row, w.col = idx, row, col
		self.cell_to_wid[row, col] = w
		w.setGeometry(
			self._hgap + col * (cw + self._hgap),
			sp + row * (ch + sp),
			cw,
			ch,
		)

	def _update_grid_height(self):
		sp, _, ch = self._grid_metrics()
		rows = (len(self.ordered) + self._cols - 1) // self._cols if self.ordered else 0
		self.grid_wid.setFixedHeight(rows * (ch + sp) + sp if rows else 0)

	def rearrange(self):
		max_col = self.get_max_columns()
		count = len(self.url_to_wid)
		hgap = self._calc_hgap(max_col) if max_col else 0

		if (max_col == self._layout_cols
				and count == self._layout_count
				and hgap == self._layout_hgap):
			self._refresh_visible()
			return

		with self._frozen():
			self._hgap = hgap
			if (max_col == self._layout_cols
					and hgap == self._layout_hgap
					and 0 <= self._layout_count < count):
				# дозагрузка: ставим только новые виджеты
				all_w = list(self.url_to_wid.values())
				for x in range(self._layout_count, count):
					w = all_w[x]
					if w.parent() is not self.grid_wid:
						w.setParent(self.grid_wid)
						w.show()
					self._place_widget(x, w)
				self.ordered = all_w
			else:
				# смена колонок, промежутка или размера: переставляем всё
				self._cols = max_col
				self.ordered = list(self.url_to_wid.values())
				self.cell_to_wid.clear()
				for x, w in enumerate(self.ordered):
					if w.parent() is not self.grid_wid:
						w.setParent(self.grid_wid)
						w.show()
					self._place_widget(x, w)
			self._layout_cols = max_col
			self._layout_count = count
			self._layout_hgap = hgap
			self._update_grid_height()
		self._refresh_visible()
		self.grid_wid.setFixedWidth(self.scroll_area.viewport().width())

	def _kick_settle(self):
		if not self._settle_timer.isActive():
			self._settle_timer.start(self._settle_debounce_ms)

	def resize_thumbnails(self):
		self._apply_resize_fast()
		self._kick_settle()

	def _apply_resize_fast(self):
		self.thumb_cls.calculate_size()
		for wid in self.url_to_wid.values():
			wid.set_text_and_size()
		self.rearrange()

	def _visible_widgets(self) -> list[Thumb]:
		if not self.ordered or self._cols <= 0:
			return []
		sp, _, ch = self._grid_metrics()
		row_h = ch + sp
		if row_h <= 0:
			return []

		top = self.scroll_area.verticalScrollBar().value() - self.grid_wid.y()
		bottom = top + self.scroll_area.viewport().height()
		total_rows = (len(self.ordered) + self._cols - 1) // self._cols
		row_from = max(0, top // row_h - 1)
		row_to = min(total_rows - 1, bottom // row_h + 1)

		result = []
		for row in range(row_from, row_to + 1):
			for col in range(self._cols):
				wid = self.cell_to_wid.get((row, col))
				if wid is not None:
					result.append(wid)
		return result

	# --- Загрузка миниатюр ---

	def apply_thumb_array(self, rel_path: str, array):
		wid = self.url_to_wid.get(rel_path)
		if wid is None:
			return
		if array is None:
			wid.img_wid.restore_image()
			wid._update_hit_zones()
			return
		idx = Dynamic.current_pixmap_size_index
		req_id = wid.mark_requested(idx)
		UThreadPool.start(ThumbArrayTask(rel_path, req_id, array, idx,
										 self._thumb_signals, wid.THUMB_STYLE))

	def _hit_thumb(self, pos: QPoint) -> Thumb | None:
		"""pos в координатах viewport. Возвращает миниатюру, если попали в pixmap или имя."""
		p = self.grid_wid.mapFrom(self.scroll_area.viewport(), pos)
		for wid in self._visible_widgets():
			if wid.is_hit(wid.mapFrom(self.grid_wid, p)):
				return wid
		return None

	def _request_pixmaps(self, widgets: list[Thumb]):
		idx = Dynamic.current_pixmap_size_index
		jobs = []
		for w in widgets:
			if w.needs_load(idx):
				req_id = w.mark_requested(idx)
				jobs.append((
					w.data_item.rel_path,
					req_id,
					str(Mf.get_abs_thumb_path(w.data_item.rel_thumb_path)),
					idx,
					w.THUMB_STYLE,
				))
		if jobs:
			UThreadPool.start(ThumbHddLoader(jobs, self._thumb_signals))

	def _on_thumb_loaded(self, rel_path: str, req_id: int, idx: int, qimg: QImage):
		wid = self.url_to_wid.get(rel_path)
		if wid is None:
			return
		if wid.apply_pixmap(req_id, idx, qimg):
			self._pixmap_pool.mark_shown(wid, self._visible_cache)

	def _refresh_visible(self, visible: list[Thumb] | None = None):
		if visible is None:
			visible = self._visible_widgets()
		self._visible_cache = set(visible)
		self._request_pixmaps(visible)
		self._pixmap_pool.trim(self._visible_cache)

	# --- Добавление и удаление ---

	def _on_content_changed(self):
		"""Хук для наследников: вызывается после добавления или удаления виджетов."""
		pass

	def _detach(self, rel_paths) -> bool:
		targets = [self.url_to_wid[p] for p in set(rel_paths) if p in self.url_to_wid]
		if not targets:
			return False

		self._bulk_selection(lambda: [self._remove_sel(w) for w in targets])
		for w in targets:
			if self.wid_under_mouse is w:
				self.wid_under_mouse = None
			del self.url_to_wid[w.data_item.rel_path]
			self._new_paths.discard(w.data_item.rel_path)
			self._pixmap_pool.forget(w)
			w.hide()
			w.deleteLater()
		return True

	def remove_thumbs(self, rel_paths) -> None:
		for p in rel_paths:
			self._pending_new.pop(p, None)
		self._update_up_btn()

		with self._frozen():
			if not self._detach(rel_paths):
				return
			self._layout_count = -1
			self.rearrange()
		self._on_content_changed()

	def add_thumbs(self, items: list[DataItem], immediate: bool = False) -> None:
		if not items:
			return
		if immediate or not self.url_to_wid:
			self._insert_thumbs(items)
			return
		self._queue_new(items)

	def _queue_new(self, items: list[DataItem]) -> None:
		for item in items:
			self._pending_new[item.rel_path] = item
		self._update_up_btn()

	def _show_pending(self) -> None:
		items = list(self._pending_new.values())
		self._pending_new.clear()
		self.scroll_area.verticalScrollBar().setValue(0)
		self._update_up_btn(0)
		if items:
			self._insert_thumbs(items)

	def _insert_thumbs(self, items: list[DataItem]) -> None:
		if JsonData.view_mode == 0:
			self.thumb_cls = Thumb
		elif JsonData.view_mode == 1:
			self.thumb_cls = SquareThumb

		self.thumb_cls.calculate_size()

		with self._frozen():
			self._detach([item.rel_path for item in items])

			new_widgets = {}
			for item in items:
				wid = self.thumb_cls(item)
				wid.set_no_frame()
				wid.set_new(True)
				self._new_paths.add(item.rel_path)
				new_widgets[item.rel_path] = wid
			self.url_to_wid = {**new_widgets, **self.url_to_wid}

			self._layout_count = -1
			self.rearrange()
		self._kick_settle()
		self._on_content_changed()

	def restore_view(self, urls: list[str], scroll: int):
		self.scroll_layout.activate()

		present = [u for u in urls if u in self.url_to_wid]
		if not present:
			self.scroll_area.verticalScrollBar().setValue(scroll)
			return

		self.select_by_urls(present)
		first = self.url_to_wid[present[0]]
		QTimer.singleShot(0, lambda: self.scroll_area.ensureWidgetVisible(first))

	def clear_grid(self):
		self._pixmap_pool.clear()
		self._pending_new.clear()
		self._new_paths.clear()
		self._update_up_btn(0)
		for w in self.url_to_wid.values():
			w.deleteLater()
		self.url_to_wid.clear()
		self.cell_to_wid.clear()
		self.ordered = []
		self._sel.clear()
		self.wid_under_mouse = None
		self._cols = 1
		self._layout_cols = -1
		self._layout_count = -1
		self._last_sel_count = 0
		try:
			self.selection_count_changed.emit(0)
		except RuntimeError:
			pass

	# --- Дозагрузка ---

	def checkScrollValue(self, value: int):
		self._update_up_btn(value)
		self._refresh_visible()
		self._kick_settle()
		self._fill_if_needed()

	def _content_bottom(self) -> int:
		last = self.ordered[-1]
		return self.grid_wid.y() + last.geometry().bottom()

	def _visible_bottom(self) -> int:
		return self.scroll_area.verticalScrollBar().value() + self.scroll_area.viewport().height()

	def _fill_if_needed(self):
		if self._loading_more or self._exhausted or not self.ordered:
			return
		if self._content_bottom() - self._visible_bottom() <= 50:
			self._loading_more = True
			self.load_more_thumbnails()

	# --- Контракт ViewContract ---

	def set_image_apps(self, apps: dict[str, str]):
		self._image_apps = apps

	def all_data_items(self):
		return [w.data_item for w in self.ordered]

	def selected_data_items(self):
		return [w.data_item for w in self._sel]

	def has_item(self, rel_path):
		return rel_path in self.url_to_wid

	def scroll_value(self):
		return self.scroll_area.verticalScrollBar().value()

	def reveal_url(self, rel_path):
		wid = self.url_to_wid.get(rel_path)
		if wid is not None:
			self.scroll_area.ensureWidgetVisible(wid)

	def mark_updating(self, rel_paths):
		rel_set = set(rel_paths)
		for url, wid in self.url_to_wid.items():
			if url in rel_set:
				wid.img_wid.show_updating()

	def apply_fav(self, rel_path, value):
		wid = self.url_to_wid.get(rel_path)
		if wid is not None:
			wid.set_fav(value)

	# --- Клавиатура и события viewport ---

	def eventFilter(self, watched, event):
		etype = event.type()

		# фокус ставим до обработки: обработанные события дальше не идут
		if etype == QEvent.Type.MouseButtonPress and watched in self._focus_event_wids:
			self.setFocus(Qt.FocusReason.MouseFocusReason)

		if watched is self.scroll_area.viewport():
			if etype == QEvent.Type.Wheel:
				if self._handle_wheel(event):
					return True
			elif etype == QEvent.Type.Resize:
				QTimer.singleShot(0, self.position_up_btn)
			elif etype == QEvent.Type.ToolTip:
				self._show_thumb_tooltip(event)
				return True
			else:
				handler = self._VIEWPORT_HANDLERS.get(etype)
				if handler is not None:
					getattr(self, handler)(event)
					# событие обработано: Qt не должен повторять его через стандартный
					# mousePressEvent и не должен передавать его родителю
					return True

		if etype == QEvent.Type.KeyPress and watched in self._focus_event_wids:
			self.keyPressEvent(event)
			return True

		return super().eventFilter(watched, event)

	def _handle_wheel(self, event) -> bool:
		"""True, если колесо нужно погасить: во время подгрузки и её инерции."""
		if self._loading_more:
			self._swallow_wheel = True
		if self._swallow_wheel:
			if not self._loading_more and event.phase() in (
				Qt.ScrollPhase.NoScrollPhase, Qt.ScrollPhase.ScrollEnd
			):
				self._swallow_wheel = False
			return True   # событие съедено
		return False

	def _navigate(self, key):
		if not self.ordered:
			return
		steps = {
			Qt.Key.Key_Right: 1,
			Qt.Key.Key_Left: -1,
			Qt.Key.Key_Down: self._cols,
			Qt.Key.Key_Up: -self._cols,
		}
		step = steps.get(key)
		if step is None:
			return

		cur = next(reversed(self._sel)).idx if self._sel else 0
		new_idx = min(max(cur + step, 0), len(self.ordered) - 1)
		target = self.ordered[new_idx]

		self.clear_selected_widgets()
		self._add_sel(target)
		self.scroll_area.ensureWidgetVisible(target)
		self.wid_under_mouse = target

		self.path_bar_update.emit(self.wid_under_mouse.data_item.abs_path)

	def keyPressEvent(self, event: QKeyEvent | None) -> None:
		def remove_files():
			self.remove_files.emit([i.data_item.abs_path for i in self.selected_widgets])

		def open_info():
			if self._sel:
				self.open_info_win.emit(self.wid_under_mouse.data_item)

		def select_all():
			self._bulk_selection(lambda: [self._add_sel(w) for w in self.ordered])

		def open_last_selected():
			if self._sel:
				self.open_img_view.emit()


		CTRL = Qt.KeyboardModifier.ControlModifier
		NAVI_KEYS = (
			Qt.Key.Key_Left, Qt.Key.Key_Right,
			Qt.Key.Key_Up, Qt.Key.Key_Down,
		)

		if event.modifiers() == CTRL and event.key() == Qt.Key.Key_Backspace:
			if self._sel:
				remove_files()
		if event.modifiers() == CTRL and event.key() == Qt.Key.Key_I:
			open_info()
		elif event.modifiers() == CTRL and event.key() == Qt.Key.Key_A:
			select_all()
		elif event.modifiers() == CTRL and event.key() == Qt.Key.Key_C:
			self.set_files_to_copy.emit([i.data_item.abs_path for i in self.selected_widgets])
		elif event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return):
			if not event.isAutoRepeat():
				open_last_selected()
		elif event.key() in NAVI_KEYS:
			self._navigate(event.key())

		super().keyPressEvent(event)

	# --- Мышь ---

	def get_clicked_widget(self, a0) -> Thumb | None:
		if isinstance(a0, QContextMenuEvent):
			pos = self.scroll_area.viewport().mapFromGlobal(a0.globalPos())
		else:
			pos = a0.position().toPoint()
		return self._hit_thumb(pos)

	def handle_rubber_band_selection(self, rect: QRect, ctrl: bool):
		rect_g = QRect(self.grid_wid.mapFrom(self.scroll_area.viewport(), rect.topLeft()), rect.size())
		hits = [w for w in self.ordered if rect_g.intersects(w.geometry())]

		def apply():
			if not ctrl:
				self.clear_selected_widgets()
			for w in hits:
				if ctrl and w in self._sel:
					self._remove_sel(w)
				else:
					self._add_sel(w)
		self._bulk_selection(apply)

	def handle_shift_click(self):
		anchor = next(reversed(self._sel))
		target = self.wid_under_mouse
		lo, hi = sorted((anchor.idx, target.idx))
		self._bulk_selection(
			lambda: [self._add_sel(w) for w in self.ordered[lo:hi + 1]]
		)

	def handle_control_click(self):
		w = self.wid_under_mouse
		if w in self._sel:
			self._remove_sel(w)
		else:
			self._add_sel(w)

	def mouseReleaseEvent(self, a0: QMouseEvent | None) -> None:
		if a0.button() != Qt.MouseButton.LeftButton:
			return

		if self.rubberBand.isVisible():
			rect = QRect(self.origin_pos, a0.pos()).normalized()
			self.rubberBand.hide()
			self.handle_rubber_band_selection(rect, a0.modifiers() == Qt.KeyboardModifier.ControlModifier)
			return

		# клик без drag по одной из группы: оставляем только нажатую миниатюру
		if self._sel_on_release is not None:
			w = self._sel_on_release
			self._sel_on_release = None
			self.clear_selected_widgets()
			self._add_sel(w)

	def position_up_btn(self):
		self._place_banner()
		# кнопка на self, поэтому координаты берём у области прокрутки, а не у viewport
		r = self.scroll_area.geometry()
		self.up_btn.move(
			r.right() - self.up_btn.width() - 10,
			r.bottom() - self.up_btn.height() - 20,
		)
		self.up_btn.raise_()
		self.new_banner.raise_()

	def show_together_cmd(self, data_items: list[DataItem]):
		Dynamic.show_together = {i.rel_path for i in data_items}
		self.load_st_grid.emit()

	def resizeEvent(self, a0: QResizeEvent | None) -> None:
		super().resizeEvent(a0)
		self._kick_settle()
		QTimer.singleShot(0, self.position_up_btn)

	def _show_empty_menu(self, event):
		"""Меню пустой области: используется и для правого клика по сетке, и для тулбара."""
		self.clear_selected_widgets()
		self.menu_ = UMenu(parent=self)

		# это костыль, может сломаться если мы переименуем buffer в main_win
		if self.files_to_copy:
			self.menu_.addSeparator()
			paste = PasteFiles(self.menu_)
			paste.triggered.connect(lambda: self.paste_files.emit())
			self.menu_.addAction(paste)
			self.menu_.addSeparator()

		update_grid = QAction(Lng.update_grid, self.menu_)
		update_grid.triggered.connect(lambda: self.load_st_grid.emit())
		self.menu_.addAction(update_grid)

		scan_current = QAction(Lng.scan_current_catalog, self.menu_)
		scan_current.triggered.connect(lambda: self.scan_current_forced.emit())
		self.menu_.addAction(scan_current)

		self.menu_.addSeparator()

		scan_all = QAction(Lng.scan_all_catalogs, self.menu_)
		scan_all.triggered.connect(lambda: self.scan_all_forced.emit())
		self.menu_.addAction(scan_all)

		self.menu_.show_menu_under_cursor(event)

	def contextMenuEvent(self, a0: QContextMenuEvent | None) -> None:
		clicked_wid = self.get_clicked_widget(a0)

		if not clicked_wid:
			self._show_empty_menu(a0)
			return

		self.menu_ = UMenu(parent=self)

		def menu_widget(clicked: Thumb):
			if not self._sel:
				self._add_sel(clicked)
			elif clicked not in self._sel:
				self.clear_selected_widgets()
				self._add_sel(clicked)

			data_items = [w.data_item for w in self.selected_widgets]
			rel_paths = [di.rel_path for di in data_items]
			abs_paths = [di.abs_path for di in data_items]

			act = OpenInView(self.menu_)
			act.triggered.connect(lambda: self.open_img_view.emit())
			self.menu_.addAction(act)

			if len(rel_paths) == 1:
				open_menu = UMenu(title=f"{Lng.open_in_app}", parent=self.menu_)
				act = QAction(Lng.open_default, open_menu)
				act.triggered.connect(lambda: self.open_in_app.emit((abs_paths, None)))
				open_menu.addAction(act)
				open_menu.addSeparator()

				# список приходит из WinMain; пока он пуст, только «По умолчанию»
				for app_path, basename in self._image_apps.items():
					act = QAction(basename, open_menu)
					act.triggered.connect(
						lambda _, x=app_path: self.open_in_app.emit((abs_paths, x))
					)
					open_menu.addAction(act)

				self.menu_.addMenu(open_menu)
				self.menu_.addSeparator()

				fav = SetFav(self.menu_, clicked.data_item.fav)
				fav.triggered.connect(
					lambda: self.set_fav.emit((clicked.data_item.rel_path, not clicked.data_item.fav))
				)
				self.menu_.addAction(fav)

				go_to_thumb = GoToThumbnail(self.menu_)
				go_to_thumb.triggered.connect(
					lambda: self.go_to_thumbnail.emit(clicked.data_item.rel_path)
				)
				self.menu_.addAction(go_to_thumb)

				act = WinInfoAction(self.menu_)
				act.triggered.connect(
					lambda: self.open_info_win.emit(self.wid_under_mouse.data_item)
				)
				self.menu_.addAction(act)

			self.menu_.addSeparator()

			act = RevealInFinder(self.menu_, len(abs_paths))
			act.triggered.connect(lambda: self.reveal_in_finder.emit(abs_paths))
			self.menu_.addAction(act)

			if len(rel_paths) > 1:
				show_together = ShowTogetherAction(self.menu_)
				show_together.triggered.connect(lambda: self.show_together_cmd(data_items))
				self.menu_.addAction(show_together)

			update_thumb = UpdateThumbAction(self.menu_, rel_paths)
			update_thumb.triggered.connect(lambda: self.update_thumb.emit(rel_paths))
			self.menu_.addAction(update_thumb)

			self.menu_.addSeparator()

			act = CopyFiles(self.menu_, abs_paths)
			act.triggered.connect(lambda: self.set_files_to_copy.emit(abs_paths))
			self.menu_.addAction(act)

			act = CopyPath(self.menu_, len(abs_paths))
			act.triggered.connect(lambda: self.copy_path.emit(abs_paths))
			self.menu_.addAction(act)

			self.menu_.addSeparator()

			act = Save(self.menu_, len(abs_paths))
			act.triggered.connect(lambda: self.save_files.emit(abs_paths))
			self.menu_.addAction(act)

			act = RemoveFiles(self.menu_, len(self._sel))
			act.triggered.connect(lambda: self.remove_files.emit(abs_paths))
			self.menu_.addAction(act)

			self.menu_.addSeparator()

		menu_widget(clicked_wid)
		self.menu_.show_menu_under_cursor(a0)

	def mouseDoubleClickEvent(self, a0):
		def fin(wid: Thumb):
			self.wid_to_selected_widgets(wid)

		if self.wid_under_mouse:
			self.open_img_view.emit()
			QTimer.singleShot(150, lambda w=self.wid_under_mouse: fin(w))

	def mousePressEvent(self, a0):
		self.origin_pos = a0.pos()
		self.wid_under_mouse = self.get_clicked_widget(a0)
		self._sel_on_release = None

		if self.wid_under_mouse:
			self.path_bar_update.emit(self.wid_under_mouse.data_item.abs_path)
		else:
			self.path_bar_update.emit(Mf.current_mf.create_abs_path(Dynamic.current_dir))

		if a0.button() == Qt.MouseButton.LeftButton:
			self._select_on_press(a0.modifiers())

	def _select_on_press(self, modifiers: Qt.KeyboardModifier):
		w = self.wid_under_mouse
		ctrl = modifiers == Qt.KeyboardModifier.ControlModifier
		shift = modifiers == Qt.KeyboardModifier.ShiftModifier

		if w is None:
			# Ctrl+рамка должна сохранять выделение, поэтому не сбрасываем
			if not ctrl and not shift:
				self.clear_selected_widgets()
			return

		if shift and self._sel:
			self.handle_shift_click()
		elif ctrl:
			self.handle_control_click()
		elif w in self._sel:
			# уже выделен в группе: не сбрасываем, чтобы drag тащил всю группу
			self._sel_on_release = w
		else:
			self.clear_selected_widgets()
			self._add_sel(w)

	def mouseMoveEvent(self, a0):
		if not (a0.buttons() & Qt.MouseButton.LeftButton):
			return

		distance = (a0.pos() - self.origin_pos).manhattanLength()
		if distance < QApplication.startDragDistance():
			return

		def start_rubber_band():
			self.rubberBand.setGeometry(QRect(self.origin_pos, QSize()))
			self.rubberBand.show()

		def update_rubber_band():
			rect = QRect(self.origin_pos, a0.pos()).normalized()
			self.rubberBand.setGeometry(rect)

		def start_drag():
			if self.wid_under_mouse and self.wid_under_mouse not in self._sel:
				self.clear_selected_widgets()
				self._add_sel(self.wid_under_mouse)

			paths = []
			if Mf.current_mf.is_root_alive():
				paths = [wid.data_item.abs_path for wid in self.selected_widgets]

			drag = QDrag(self)
			mime_data = QMimeData()
			drag.setMimeData(mime_data)
			drag.setPixmap(self.copy_files_icon)
			mime_data.setUrls([QUrl.fromLocalFile(p) for p in paths])

			if not paths:
				drag.exec(Qt.DropAction.IgnoreAction)
			else:
				drag.exec(Qt.DropAction.CopyAction)

		if self.wid_under_mouse is None and not self.rubberBand.isVisible():
			start_rubber_band()
		elif self.rubberBand.isVisible():
			update_rubber_band()
		else:
			start_drag()

	def _show_thumb_tooltip(self, e: QHelpEvent):
		wid = self._hit_thumb(e.pos())
		text = wid.toolTip() if wid is not None else ""

		if not text:
			self._tooltip_wid = None
			QToolTip.hideText()
			return

		# подсказка одна на всю миниатюру: показываем текст Thumb, даже если курсор над подписью
		self._tooltip_wid = wid
		QToolTip.showText(e.globalPos(), text, self.scroll_area.viewport())


class GridViewWidget(GridViewParent):
	upload_files = pyqtSignal(list)

	def __init__(self):
		super().__init__()
		self.setAcceptDrops(True)
		self._load_id = 0
		self._tasks: dict[int, ThumbnailsLoader] = {}

		# заглушка занимает место области прокрутки, центрируется layout'ом
		self.empty_state = TransparentWidget()
		empty_layout = QVBoxLayout(self.empty_state)
		empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
		empty_layout.setSpacing(10)

		self.icon_wid = QSvgWidget()
		self.icon_wid.setFixedSize(25, 25)
		self.icon_wid.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
		self._empty_lbl = TransparentLabel("")
		self._empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

		empty_layout.addWidget(self.icon_wid, alignment=Qt.AlignmentFlag.AlignCenter)
		empty_layout.addWidget(self._empty_lbl, alignment=Qt.AlignmentFlag.AlignCenter)

		self.empty_state.hide()
		self.v_layout.addWidget(self.empty_state, stretch=1)

		self.load_db_images_task(reset=True)

	def is_current_dir_stopped(self) -> bool:
		return ThumbnailsLoader.is_stopped_path(Dynamic.current_dir)

	def load_more_thumbnails(self):
		if self._exhausted:
			self._loading_more = False
			return
		Dynamic.loaded_thumbs += Static.THUMBS_LOAD_LIMIT
		self.load_db_images_task(reset=False)

	def load_db_images_task(self, reset: bool = True):
		if reset:
			Dynamic.loaded_thumbs = 0

		if reset and self.is_current_dir_stopped():
			self._load_id += 1
			self.clear_grid()
			self._exhausted = True
			self._loading_more = False
			self.show_empty_state()
			self.finished_.emit()
			return

		self._load_id += 1
		lid = self._load_id
		task = ThumbnailsLoader()
		task.sigs.finished_.connect(
			lambda items, lid=lid, reset=reset: self._on_loaded(items, lid, reset)
		)
		task.sigs.not_found.connect(self.on_not_found)
		self._tasks[lid] = task
		UThreadPool.start(task)

	def _on_loaded(self, items, load_id, reset):
		self._tasks.pop(load_id, None)
		if load_id != self._load_id:
			self._loading_more = False
			return
		if reset:
			self.clear_grid()
			self._exhausted = False
		new_count = sum(1 for i in items if i.rel_path not in self.url_to_wid)
		if not items or new_count == 0:
			self._exhausted = True
		self.create_thumbnails(items)

	def show_empty_state(self):
		if self.is_current_dir_stopped():
			self.icon_wid.load(str(Static.COLOR_ICONS / "stop 2.svg"))
			self._empty_lbl.setText(Lng.folder_in_ignore_list)
		else:
			self.icon_wid.load(str(gray("image_icon.svg")))
			self._empty_lbl.setText(Lng.no_photo)
		self._set_empty(True)

	def hide_empty_state(self):
		self._set_empty(False)

	def create_thumbnails(self, db_images):
		if JsonData.view_mode == 0:
			self.thumb_cls = Thumb
		elif JsonData.view_mode == 1:
			self.thumb_cls = SquareThumb
		self.thumb_cls.calculate_size()

		with self._frozen():
			for data_item in db_images:
				if data_item.rel_path in self.url_to_wid:
					continue
				thumbnail = self.thumb_cls(data_item)
				thumbnail.set_no_frame()
				self.url_to_wid[thumbnail.data_item.rel_path] = thumbnail

			if not self.url_to_wid:
				self.show_empty_state()
			else:
				self.hide_empty_state()
				# _layout_count не сбрасываем: дозагрузка дописывает в конец,
				# полная раскладка будет только после clear_grid() (reset=True)
				self.rearrange()

		self._loading_more = False
		self.finished_.emit()

	def _set_empty(self, empty: bool):
		self.scroll_area.setVisible(not empty)
		self.empty_state.setVisible(empty)

	def _on_content_changed(self):
		if self.url_to_wid:
			self.hide_empty_state()
		else:
			self.show_empty_state()

	def dragEnterEvent(self, a0):
		a0.acceptProposedAction()
		return super().dragEnterEvent(a0)

	def dropEvent(self, a0):
		if not a0.mimeData().hasUrls() or a0.source() is not None:
			return
		elif Dynamic.search_words_list:
			return
		elif Dynamic.current_dir in Mf.current_mf.mf_stop_list:
			return

		paths: list[str] = [
			i.toLocalFile().rstrip(os.sep)
			for i in a0.mimeData().urls()
			if os.path.isfile(i.toLocalFile())
		]

		if paths:
			self.upload_files.emit(paths)
		return super().dropEvent(a0)
