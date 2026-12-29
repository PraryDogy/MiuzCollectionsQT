from collections import OrderedDict
from dataclasses import dataclass
from multiprocessing import shared_memory
from queue import Empty
import traceback

import numpy as np
from PyQt6 import sip
from PyQt6.QtCore import (QEvent, QObject, QPointF, QSize, Qt, QTimer,
                          pyqtSignal)
from PyQt6.QtGui import (QAction, QContextMenuEvent, QCursor, QImage,
                         QKeyEvent, QMouseEvent, QPainter, QPixmap,
                         QResizeEvent, QTransform)
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (QApplication, QGraphicsOpacityEffect,
                             QGraphicsPixmapItem, QGraphicsScene,
                             QGraphicsView, QVBoxLayout)
from typing_extensions import Literal

from cfg import Static
from system.items import DataItem, ImageArrayItem, Mf, RootProbe
from system.lang import Lng
from system.multiprocess import ImageArrayItemLoader, ProcessWorker
from system.qrunnable import ThumbShowTask, UThreadPool, URunnable

from ._base_widgets import TransparentWidget, UMainWindow, UMenu, UFrame
from .actions import CopyPath, RevealInFinder, Save, SetFav, WinInfoAction

CACHE_MAX_ITEMS = 10
CACHE_MAX_BYTES = 512 * 1024 * 1024   # подберите под память машины


@dataclass(slots=True)
class ImgViewItem:
	start_data_item: DataItem
	data_items: list[DataItem]
	is_selection: bool
	image_apps: dict[str, str]


class WinImgViewGraphics(QGraphicsView):
	mouse_moved = pyqtSignal()

	def __init__(self, pixmap: QPixmap = None):
		super().__init__()

		self.setMouseTracking(True)
		self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
		self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

		self.scene_ = QGraphicsScene()
		self.setScene(self.scene_)

		self.pixmap_item: QGraphicsPixmapItem = None
		self._last_mouse_pos: QPointF = None
		self.is_zoomed = False

		if pixmap:
			self.pixmap_item = QGraphicsPixmapItem(pixmap)
			self.scene_.addItem(self.pixmap_item)
			self.resetTransform()
			self.horizontalScrollBar().setValue(0)
			self.verticalScrollBar().setValue(0)

	def set_pixmap(self, pixmap: QPixmap):
		if self.pixmap_item is None:
			self.pixmap_item = QGraphicsPixmapItem(pixmap)
			self.scene_.addItem(self.pixmap_item)
		else:
			self.pixmap_item.setPixmap(pixmap)
		self.scene_.setSceneRect(self.pixmap_item.boundingRect())
		self.zoom_fit()
		self.horizontalScrollBar().setValue(0)
		self.verticalScrollBar().setValue(0)

	def zoom_in(self):
		# при интерактивном зуме сглаживание выключено, чтобы не тормозить
		self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
		self.scale(1.1, 1.1)
		self.setCursor(Qt.CursorShape.OpenHandCursor)
		self.is_zoomed = True

	def zoom_out(self):
		self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
		self.scale(0.9, 0.9)
		self.setCursor(Qt.CursorShape.OpenHandCursor)
		self.is_zoomed = True

	def zoom_fit(self):
		if self.pixmap_item:
			self.resetTransform()
			# в режиме «вписать» сглаживание включаем: качество важнее при даунскейле
			self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
			self.fitInView(self.pixmap_item, Qt.AspectRatioMode.KeepAspectRatio)
			self.is_zoomed = False
			self.setCursor(Qt.CursorShape.ArrowCursor)

	def set_transparent(self, value: float):
		effect = QGraphicsOpacityEffect(self)
		effect.setOpacity(value)
		self.pixmap_item.setGraphicsEffect(effect)

	def get_pixmap(self) -> QPixmap | None:
		"""Возвращает текущий QPixmap или None, если изображение не загружено"""
		if self.pixmap_item:
			return self.pixmap_item.pixmap()
		return None

	# ---------------------- Drag через мышь ----------------------
	def mousePressEvent(self, event: QMouseEvent):
		if event.button() == Qt.MouseButton.LeftButton:
			self.setCursor(Qt.CursorShape.ClosedHandCursor)
			self._last_mouse_pos = event.pos()
		super().mousePressEvent(event)

	def mouseMoveEvent(self, event: QMouseEvent):
		self.mouse_moved.emit()
		if self._last_mouse_pos and event.buttons() & Qt.MouseButton.LeftButton:
			delta = event.pos() - self._last_mouse_pos
			self._last_mouse_pos = event.pos()

			self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
			self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
		super().mouseMoveEvent(event)

	def mouseReleaseEvent(self, event: QMouseEvent):
		if self.is_zoomed:
			self.setCursor(Qt.CursorShape.OpenHandCursor)
		else:
			self.setCursor(Qt.CursorShape.ArrowCursor)
		self._last_mouse_pos = None
		super().mouseReleaseEvent(event)

	def keyPressEvent(self, event):
		# Если это стрелки, не обрабатываем их здесь
		if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
			event.ignore()  # передаём событие родителю
			return
		# для остальных клавиш можно оставить стандартную обработку
		super().keyPressEvent(event)

	def resizeEvent(self, event):
		super().resizeEvent(event)
		if self.pixmap_item:
			self.fitInView(self.pixmap_item, Qt.AspectRatioMode.KeepAspectRatio)


class ImgViewSvg(TransparentWidget):
	clicked = pyqtSignal()

	def __init__(self, width: int, height: int, parent=None):
		super().__init__(parent)
		self.setFixedSize(width, height)
		self.setStyleSheet("background: transparent; border: none;")
		self.setCursor(Qt.CursorShape.PointingHandCursor)

		lay = QVBoxLayout(self)
		lay.setContentsMargins(0, 0, 0, 0)

		self.svg = QSvgWidget()
		self.svg.setFixedSize(width, height)
		self.svg.setStyleSheet("background: transparent; border: none;")
		self.svg.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
		lay.addWidget(self.svg)

	def load(self, file_path: str):
		self.svg.load(file_path)

	def mouseReleaseEvent(self, a0: QMouseEvent):
		if a0.button() == Qt.MouseButton.LeftButton:
			self.clicked.emit()
		return super().mouseReleaseEvent(a0)


class ZoomWidget(ImgViewSvg):
	zoom_close = pyqtSignal()
	zoom_in = pyqtSignal()
	zoom_out = pyqtSignal()
	zoom_fit = pyqtSignal()

	def __init__(self, parent=None):
		super().__init__(230, 50, parent)
		self.load(str(Static.COLOR_ICONS / "zoom_buttons.svg"))
		self.zone_width = self.width() / 4
		self.start_pos = None
		self.is_move = False

	def mousePressEvent(self, e: QMouseEvent):
		self.start_pos = e.pos()
		self.is_move = False
		super().mousePressEvent(e)

	def mouseMoveEvent(self, e: QMouseEvent):
		if not self.start_pos:
			return
		dx = e.pos().x() - self.start_pos.x()
		if abs(dx) > 30:
			self.is_move = True
			self.setCursor(Qt.CursorShape.SizeHorCursor)
			if dx > 0:
				self.zoom_in.emit()
			else:
				self.zoom_out.emit()
			self.start_pos = e.pos()
		super().mouseMoveEvent(e)

	def mouseReleaseEvent(self, a0: QMouseEvent):
		self.setCursor(Qt.CursorShape.PointingHandCursor)
		if self.is_move:
			self.is_move = False
			return

		zone_index = int(a0.pos().x() // self.zone_width)
		if zone_index == 0:
			self.zoom_out.emit()
		elif zone_index == 1:
			self.zoom_in.emit()
		elif zone_index == 2:
			self.zoom_fit.emit()
		else:
			self.zoom_close.emit()
		return super().mouseReleaseEvent(a0)


class PrevButton(ImgViewSvg):
	def __init__(self, parent=None):
		super().__init__(50, 50, parent)
		self.load(str(Static.COLOR_ICONS / "arrow_left.svg"))


class NextButton(ImgViewSvg):
	def __init__(self, parent=None):
		super().__init__(50, 50, parent)
		self.load(str(Static.COLOR_ICONS / "arrow_right.svg"))


def _release_shm(item: ImageArrayItem):
	"""Удаляет shared memory, которую процесс создал, но которую мы не забрали."""
	try:
		shm = shared_memory.SharedMemory(name=item.shm_name)
		shm.close()
		shm.unlink()
	except FileNotFoundError:
		pass


class ReapTask(URunnable):
	"""Гасит процесс и освобождает shared memory в фоне, не блокируя GUI."""

	def __init__(self, worker: ProcessWorker):
		super().__init__()
		self.worker = worker

	def task(self):
		try:
			self.worker.process.terminate()
			# забираем результат, который успел попасть в очередь
			while True:
				try:
					_release_shm(self.worker.process_queue.get(timeout=0.05))
				except Empty:
					break
		except Exception:
			print("reap error:\n", traceback.format_exc())
		self.worker.terminate_join()


class ShmToQImageTask(URunnable):
	"""Копирует массив из shared memory в QImage в фоне и освобождает shm."""

	class Sigs(QObject):
		ready = pyqtSignal(int, str, QImage)

	def __init__(self, req: int, rel: str, item: ImageArrayItem):
		super().__init__()
		self.sigs = ShmToQImageTask.Sigs()
		self.req = req
		self.rel = rel
		self.item = item

	def task(self):
		shm = None
		arr = None
		try:
			shm = shared_memory.SharedMemory(name=self.item.shm_name)
			arr = np.ndarray(
				self.item.shape,
				dtype=np.dtype(self.item.dtype),
				buffer=shm.buf,
			)
			h, w = arr.shape[:2]
			c = arr.shape[2] if arr.ndim == 3 else 1
			fmt = {
				1: QImage.Format.Format_Grayscale8,
				3: QImage.Format.Format_RGB888,
				4: QImage.Format.Format_RGBA8888,
			}[c]
			# QImage смотрит на память shm без копии, сразу делаем отвязанную копию
			ptr = sip.voidptr(arr.ctypes.data, arr.nbytes)
			qimg = QImage(ptr, w, h, arr.strides[0], fmt).copy()
			self.sigs.ready.emit(self.req, self.rel, qimg)
		except Exception:
			print("full image copy error:\n", traceback.format_exc())
		finally:
			# view должен быть отпущен до close, иначе shm не закроется
			arr = None
			if shm is not None:
				shm.close()
				shm.unlink()


class ImgViewMenu(UMenu):
	pass


class WinImageView(UMainWindow):
	select_thumb = pyqtSignal(str)
	open_win_info = pyqtSignal(DataItem)
	copy_path = pyqtSignal(list)
	reveal_in_finder = pyqtSignal(list)
	set_fav = pyqtSignal(tuple)
	save_files = pyqtSignal(list)
	open_in_app = pyqtSignal(tuple)
	image_not_exists = pyqtSignal()

	ww, hh = 0, 0
	xx, yy = 0, 0

	POLL_MS = 100   # процесс не даёт сигнала о готовности, поэтому опрашиваем очередь

	def __init__(self, img_view_item: ImgViewItem):
		super().__init__(black_mode=True)

		self.image_apps = img_view_item.image_apps
		self.url_to_pixmap: OrderedDict[str, QPixmap] = OrderedDict()
		self._cache_total = 0
		self.img_view_item = img_view_item
		self.current_data_item = img_view_item.start_data_item
		self._index = img_view_item.data_items.index(img_view_item.start_data_item)

		# номер текущего запроса: результаты других запросов отбрасываются
		self._req_id = 0
		# запрос, чей полноразмерный результат уже показан (защита от перезаписи миниатюрой)
		self._shown_req = -1
		# запрос, для которого сейчас идёт загрузка в процессе
		self._full_req: int | None = None
		self.read_img_task: ProcessWorker | None = None

		self.read_img_timer = QTimer(self)
		self.read_img_timer.setSingleShot(True)
		self.read_img_timer.timeout.connect(self._poll_full)

		self.setMinimumSize(QSize(500, 400))
		self.installEventFilter(self)

		self.mouse_move_timer = QTimer(self)
		self.mouse_move_timer.setSingleShot(True)
		self.mouse_move_timer.timeout.connect(self.hide_all_buttons)

		pixmap = QPixmap(10, 10)
		pixmap.fill(Qt.GlobalColor.black)
		self.img_wid = WinImgViewGraphics(pixmap)
		self.img_wid.mouse_moved.connect(self.show_all_buttons)
		self.central_layout.addWidget(self.img_wid)

		self.prev_image_btn = PrevButton(self)
		self.prev_image_btn.clicked.connect(lambda: self.switch_image(-1))

		self.next_image_btn = NextButton(self)
		self.next_image_btn.clicked.connect(lambda: self.switch_image(1))

		self.zoom_btns = ZoomWidget(self)
		self.zoom_btns.setParent(self)
		self.zoom_btns.zoom_in.connect(lambda: self.zoom_cmd("in"))
		self.zoom_btns.zoom_out.connect(lambda: self.zoom_cmd("out"))
		self.zoom_btns.zoom_fit.connect(lambda: self.zoom_cmd("fit"))
		self.zoom_btns.zoom_close.connect(self.deleteLater)

		QTimer.singleShot(100, self.show_current)

	# SYSTEM SYSTEM SYSTEM SYSTEM SYSTEM SYSTEM SYSTEM SYSTEM SYSTEM SYSTEM SYSTEM

	def zoom_cmd(self, flag: Literal["in", "out", "fit"]):
		actions = {
			"in": self.img_wid.zoom_in,
			"out": self.img_wid.zoom_out,
			"fit": self.img_wid.zoom_fit,
		}
		actions[flag]()

	def restart_img_wid(self, pixmap: QPixmap):
		self.img_wid.set_pixmap(pixmap)
		for i in (self.zoom_btns, self.prev_image_btn, self.next_image_btn):
			i.raise_()

	# --- загрузка: миниатюра сразу, полный размер в процессе ---

	def show_current(self):
		"""Показывает текущий файл: из кэша, либо миниатюру и полный размер в фоне."""
		self._req_id += 1
		req = self._req_id
		self._stop_full_load()
		self.set_title()

		rel = self.current_data_item.rel_path
		cached = self._cache_get(rel)
		if cached is not None:
			self.restart_img_wid(cached)
			self._shown_req = req
			return

		abs_thumb = str(Mf.get_abs_thumb_path(self.current_data_item.rel_thumb_path))
		task = ThumbShowTask(req, rel, abs_thumb)
		task.sigs.ready.connect(self._on_thumb_ready)
		UThreadPool.start(task)

		if not RootProbe.is_available(Mf.current_mf.mf_path):
			return  # миниатюра остаётся, полный файл не грузим

		self._start_full_load(req)

	def _on_thumb_ready(self, req: int, rel: str, qimg: QImage):
		# миниатюра пришла позже полного размера или устарела: не трогаем экран
		if req != self._req_id or self._shown_req == req:
			return
		self.restart_img_wid(QPixmap.fromImage(qimg))

	def _start_full_load(self, req: int):
		self._full_req = req
		self.read_img_task = ProcessWorker(
			target=ImageArrayItemLoader.start,
			# args=(self.current_data_item.abs_path, self.width()),
			args=(self.current_data_item.abs_path, None),
		)
		self.read_img_task.start()
		self.read_img_timer.start(self.POLL_MS)

	def _stop_full_load(self):
		self.read_img_timer.stop()
		self._full_req = None
		task = self.read_img_task
		if task is None:
			return
		self.read_img_task = None
		UThreadPool.start(ReapTask(task))

	def _poll_full(self):
		self.read_img_timer.stop()
		task = self.read_img_task
		if task is None:
			return

		queue = task.process_queue
		if not queue.empty():
			self._take_full_array(queue.get())
			self._stop_full_load()   # задача выполнена, процесс больше не нужен
			return

		if not task.is_alive():
			self._stop_full_load()   # процесс завершился без результата
		else:
			self.read_img_timer.start(self.POLL_MS)

	def _take_full_array(self, item: ImageArrayItem):
		req = self._req_id
		rel = self.current_data_item.rel_path

		if item.image_path != self.current_data_item.abs_path:
			_release_shm(item)   # чужой результат: только освобождаем shm
			return

		task = ShmToQImageTask(req, rel, item)
		task.sigs.ready.connect(self._on_full_ready)
		UThreadPool.start(task)

	def _on_full_ready(self, req: int, rel: str, qimg: QImage):
		if req != self._req_id:
			return
		pixmap = QPixmap.fromImage(qimg)
		self._cache_put(rel, pixmap)
		self._shown_req = req
		self.restart_img_wid(pixmap)

	def _cache_get(self, rel: str) -> QPixmap | None:
		pixmap = self.url_to_pixmap.get(rel)
		if pixmap is not None:
			self.url_to_pixmap.move_to_end(rel)   # недавно использованный — в конец
		return pixmap

	@staticmethod
	def _pix_bytes(pixmap: QPixmap) -> int:
		# 4 байта на пиксель: оценка для лимита, не точный размер
		return pixmap.width() * pixmap.height() * 4

	def _cache_put(self, rel: str, pixmap: QPixmap):
		old = self.url_to_pixmap.pop(rel, None)
		if old is not None:
			self._cache_total -= self._pix_bytes(old)
		self.url_to_pixmap[rel] = pixmap
		self._cache_total += self._pix_bytes(pixmap)
		self._cache_evict(keep=rel)

	def _cache_evict(self, keep: str):
		# вытесняем самый давний, но текущий файл не трогаем
		while len(self.url_to_pixmap) > CACHE_MAX_ITEMS or self._cache_total > CACHE_MAX_BYTES:
			victim = next((k for k in self.url_to_pixmap if k != keep), None)
			if victim is None:
				break
			self._cache_total -= self._pix_bytes(self.url_to_pixmap.pop(victim))

	def rotate(self, value: int):
		pixmap = self.img_wid.get_pixmap()
		transform = QTransform().rotate(value)
		pixmap = pixmap.transformed(transform)
		self.restart_img_wid(pixmap)

# GUI GUI GUI GUI GUI GUI GUI GUI GUI GUI GUI GUI GUI GUI GUI GUI GUI GUI

	def hide_all_buttons(self):
		btns = (self.prev_image_btn, self.next_image_btn, self.zoom_btns)
		widget_under_cursor = QApplication.widgetAt(QCursor.pos())
		if isinstance(widget_under_cursor, QSvgWidget):
			return
		for i in btns:
			i.hide()

	def show_all_buttons(self):
		for i in (self.prev_image_btn, self.next_image_btn, self.zoom_btns):
			if not i.isVisible():
				i.show()

	def switch_image(self, offset):
		items = self.img_view_item.data_items
		self._index = (self._index + offset) % len(items)
		self.current_data_item = items[self._index]
		self.show_current()
		if not self.img_view_item.is_selection:
			self.select_thumb.emit(self.current_data_item.rel_path)

	def set_title(self):
		self.setWindowTitle(
			self.current_data_item.filename
		)

# EVENTS EVENTS EVENTS EVENTS EVENTS EVENTS EVENTS EVENTS EVENTS EVENTS

	def keyPressEvent(self, ev: QKeyEvent | None) -> None:

		if ev.modifiers() & Qt.KeyboardModifier.ControlModifier:
			if ev.key() == Qt.Key.Key_I:
				self.open_win_info.emit(self.current_data_item)

			elif ev.key() == Qt.Key.Key_Left:
				self.rotate(-90)

			elif ev.key() == Qt.Key.Key_Right:
				self.rotate(90)

			elif ev.key() == Qt.Key.Key_Equal:
				self.img_wid.zoom_in()

			elif ev.key() == Qt.Key.Key_Minus:
				self.img_wid.zoom_out()

			elif ev.key() == Qt.Key.Key_0:
				self.img_wid.zoom_fit()

		else:
			if ev.key() == Qt.Key.Key_Left:
				self.switch_image(-1)

			elif ev.key() == Qt.Key.Key_Right:
				self.switch_image(1)

			elif ev.key() == Qt.Key.Key_Space:
				self.deleteLater()

			elif ev.key() == Qt.Key.Key_Escape:
				if self.isFullScreen():
					self.showNormal()
					self.raise_()
				else:
					self.deleteLater()

	def contextMenuEvent(self, ev: QContextMenuEvent | None) -> None:

		self.menu_ = ImgViewMenu(parent=self)
		rel_paths = [self.current_data_item.rel_path, ]
		abs_paths = [self.current_data_item.abs_path, ]
		# открыть в приложении
		open_menu = ImgViewMenu(
			title=f"{Lng.open_in_app}",
			parent=self.menu_
		)

		act = QAction(Lng.open_default, open_menu)
		act.triggered.connect(
			lambda: self.open_in_app.emit((abs_paths, None))
		)
		open_menu.addAction(act)
		open_menu.addSeparator()

		for app_path, basename in self.image_apps.items():
			act = QAction(basename, open_menu)
			act.triggered.connect(
				lambda _, x=app_path: self.open_in_app.emit((abs_paths, x))
			)
			open_menu.addAction(act)

		self.menu_.addMenu(open_menu)

		self.fav_action = SetFav(self.menu_, self.current_data_item.fav)
		self.fav_action.triggered.connect(
			lambda: self.set_fav.emit(
				(self.current_data_item.rel_path, not self.current_data_item.fav)
			)
		)
		self.menu_.addAction(self.fav_action)

		self.menu_.addSeparator()

		info = WinInfoAction(self.menu_)
		info.triggered.connect(
			lambda: self.open_win_info.emit(self.current_data_item)
		)
		self.menu_.addAction(info)

		self.menu_.addSeparator()

		reveal = RevealInFinder(self.menu_, 1)
		reveal.triggered.connect(
			lambda: self.reveal_in_finder.emit(abs_paths)
		)
		self.menu_.addAction(reveal)

		copy_path = CopyPath(self.menu_, 1)
		copy_path.triggered.connect(
			lambda: self.copy_path.emit(abs_paths)
		)
		self.menu_.addAction(copy_path)

		self.menu_.addSeparator()

		rotate_cw = QAction(Lng.clockwise, self.menu_)
		rotate_cw.triggered.connect(lambda: self.rotate(90))
		self.menu_.addAction(rotate_cw)

		rotate_ccw = QAction(Lng.counter_clockwise, self.menu_)
		rotate_ccw.triggered.connect(lambda: self.rotate(-90))
		self.menu_.addAction(rotate_ccw)

		self.menu_.addSeparator()

		save = Save(self.menu_, 1)
		save.triggered.connect(
			lambda: self.save_files.emit(abs_paths)
		)
		self.menu_.addAction(save)

		self.menu_.show_menu_under_cursor(ev)

	def resizeEvent(self, a0: QResizeEvent | None) -> None:
		vertical_center = a0.size().height() // 2 - self.next_image_btn.height() // 2
		right_window_side = a0.size().width() - self.next_image_btn.width()
		self.prev_image_btn.move(10, vertical_center)
		self.next_image_btn.move(right_window_side - 10, vertical_center)

		horizontal_center = a0.size().width() // 2 - self.zoom_btns.width() // 2
		bottom_window_side = a0.size().height() - self.zoom_btns.height()
		self.zoom_btns.move(horizontal_center, bottom_window_side - 50)

		self.setFocus()

		return super().resizeEvent(a0)

	def enterEvent(self, event):
		self.show_all_buttons()
		self.mouse_move_timer.start(2000)
		return super().enterEvent(event)

	def leaveEvent(self, a0: QEvent | None) -> None:
		self.hide_all_buttons()
		return super().leaveEvent(a0)

	def _save_geometry(self):
		WinImageView.ww = self.size().width()
		WinImageView.hh = self.size().height()
		WinImageView.xx = self.x()
		WinImageView.yy = self.y()

	def closeEvent(self, a0):
		self._stop_full_load()
		self._save_geometry()
		return super().closeEvent(a0)

	def deleteLater(self):
		self._stop_full_load()
		self._save_geometry()
		return super().deleteLater()