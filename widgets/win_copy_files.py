import os
from queue import Empty

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import QHBoxLayout, QProgressBar, QVBoxLayout

from cfg import Static
from system.icon_cache import gray
from system.items import Mf
from system.lang import Lng
from system.multiprocess import CopyTask, CopyTaskItem, CopyTaskWorker

from ._base_widgets import (ActiveButton, AllertWin, TransparentLabel,
                            TransparentWidget, UCheckBox, UMainWindow,
                            UPushButton, WrapLabel)


class ReplaceWin(UMainWindow):
	replace_pressed = pyqtSignal()
	skip_pressed = pyqtSignal()
	cancel_pressed = pyqtSignal()
	keep_both = pyqtSignal()

	def __init__(self, filename: str, show_checkbox: bool):
		super().__init__()

		self.filename = filename
		self.show_checkbox = show_checkbox

		self.setWindowTitle(Lng.replace)
		self.set_close_only()
		self.set_always_on_top()
		self.show_titlebar_sep()
		self._init_ui()

		self.setFixedWidth(280)
		self.set_fixed_height_wraps()

	def _init_ui(self):
		self.central_layout.setSpacing(0)
		self.central_layout.setContentsMargins(15, 15, 15, 15)

		icon = QSvgWidget(str(Static.COLOR_ICONS / "yellow_warning.svg"))
		icon.setFixedSize(65, 65)
		self.central_layout.addWidget(icon, alignment=Qt.AlignmentFlag.AlignCenter)

		self.central_layout.addSpacing(10)

		message = TransparentLabel(Lng.file_exists)
		message.setAlignment(Qt.AlignmentFlag.AlignCenter)
		message.set_style("gray", "regular", "regular")
		self.central_layout.addWidget(message)

		self.central_layout.addSpacing(2)

		self.filename_label = WrapLabel(self, self.filename[:400])
		self.filename_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
		self.filename_label.set_style("regular", "regular", "bold")
		self.central_layout.addWidget(self.filename_label)

		self.central_layout.addSpacing(10)

		self.actions_widget = TransparentWidget()
		self.central_layout.addWidget(self.actions_widget)

		self.actions_layout = QHBoxLayout(self.actions_widget)
		self.actions_layout.setContentsMargins(0, 0, 0, 0)
		self.actions_layout.setSpacing(5)

		self.replace_button = ActiveButton(Lng.replace)
		self.replace_button.clicked.connect(self._replace)
		self.actions_layout.addWidget(self.replace_button)

		self.keep_both_button = UPushButton(Lng.keep_both)
		self.keep_both_button.clicked.connect(self._keep_both)
		self.actions_layout.addWidget(self.keep_both_button)

		self.central_layout.addSpacing(5)

		self.skip_button = UPushButton(Lng.skip)
		self.skip_button.clicked.connect(self._skip)
		self.central_layout.addWidget(self.skip_button)

		self.central_layout.addSpacing(5)

		self.cancel_button = UPushButton(Lng.cancel)
		self.cancel_button.clicked.connect(self._cancel)
		self.central_layout.addWidget(self.cancel_button)

		self.central_layout.addSpacing(3)

		self.replace_all_checkbox = UCheckBox(Lng.apply_to_all_files)
		self.replace_all_checkbox.clicked.connect(self._checkbox_clicked)
		self.replace_all_checkbox.setChecked(False)

		if self.show_checkbox:
			self.central_layout.addSpacing(5)

			self.central_layout.addWidget(
				self.replace_all_checkbox,
				alignment=Qt.AlignmentFlag.AlignCenter
			)
			self.central_layout.addSpacing(5)

	def _checkbox_clicked(self):
		if self.replace_all_checkbox.isChecked():
			self.replace_button.setText(Lng.replace_all)
			self.keep_both_button.setText(Lng.keep_all)
		else:
			self.replace_button.setText(Lng.replace)
			self.keep_both_button.setText(Lng.keep_both)

	def _keep_both(self):
		self.keep_both.emit()

	def _replace(self):
		self.replace_pressed.emit()

	def _skip(self):
		self.skip_pressed.emit()

	def _cancel(self):
		self.cancel_pressed.emit()

	def is_replace_all(self) -> bool:
		return self.replace_all_checkbox.isChecked()

	def closeEvent(self, event):
		self.cancel_pressed.emit()
		event.accept()


class WinCopyFiles(UMainWindow):
	cancel_clicked = pyqtSignal()
	copy_files_finished = pyqtSignal(list)
	ms = 100

	def __init__(self, target_dir: str, files_to_copy: list[str]):
		super().__init__()
		self.setFixedWidth(370)
		self.set_close_only()
		self.set_always_on_top()
		self.show_titlebar_sep()

		self.target_dir = target_dir
		self.files_to_copy = files_to_copy
		self.dst_urls: list[str] = []

		self.copy_item: CopyTaskItem | None = None
		self.replace_win: ReplaceWin | None = None
		self.allert: AllertWin | None = None
		self.stopping = False

		self._build_ui()

		dst_text = os.path.basename(target_dir)
		if not dst_text:
			dst_text = Mf.current_mf.mf_alias

		self.setWindowTitle(Lng.copying)
		self.top_label.setText(Lng.copying_in.format(dest=dst_text))
		self.bottom_label.setText(Lng.preparing)

		self.copy_item = CopyTaskItem(
			dst_dir=target_dir,
			src_urls=files_to_copy,
			current_percent=0,
			copied_bytes=0,
			total_bytes=0,
			current_file_count=0,
			total_file_count=0,
			dst_urls=[],
			msg="none",
		)

		self.copy_task = CopyTaskWorker(
			target=CopyTask.start,
			args=(self.copy_item,),
		)

		self.copy_timer = QTimer(self)
		self.copy_timer.setSingleShot(True)
		self.copy_timer.timeout.connect(self.poll_task)

		self.copy_task.start()
		self.copy_timer.start(self.ms)

		# Высота по содержимому, как раньше
		self.adjustSize()
		self.setFixedHeight(self.height())

	def _build_ui(self):
		self.central_layout.setSpacing(0)

		h_wid = TransparentWidget()
		self.central_layout.addWidget(h_wid)
		h_lay = QHBoxLayout(h_wid)
		h_lay.setContentsMargins(0, 0, 0, 0)
		h_lay.setSpacing(10)

		left_side_icon = QSvgWidget(str(Static.COLOR_ICONS / "copy_files.svg"))
		left_side_icon.setFixedSize(40, 40)
		h_lay.addWidget(left_side_icon)

		right_side_wid = TransparentWidget()
		right_side_lay = QVBoxLayout(right_side_wid)
		right_side_lay.setContentsMargins(0, 0, 0, 0)
		right_side_lay.setSpacing(2)
		h_lay.addWidget(right_side_wid)

		self.top_label = TransparentLabel("top label")
		right_side_lay.addWidget(self.top_label)

		progressbar_row = TransparentWidget()
		right_side_lay.addWidget(progressbar_row)
		progressbar_lay = QHBoxLayout(progressbar_row)
		progressbar_lay.setContentsMargins(0, 0, 0, 0)
		progressbar_lay.setSpacing(10)
		progressbar_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

		self.progressbar = QProgressBar()
		self.progressbar.setTextVisible(False)
		self.progressbar.setFixedHeight(6)
		self.progressbar.setMaximum(100)
		progressbar_lay.addWidget(self.progressbar)

		self.cancel_btn = QSvgWidget(str(gray("cancel_solid.svg")))
		self.cancel_btn.setFixedSize(13, 13)
		self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
		self.cancel_btn.mouseReleaseEvent = lambda e: self.close()
		progressbar_lay.addWidget(self.cancel_btn)

		self.bottom_label = TransparentLabel("bottom label")
		right_side_lay.addWidget(self.bottom_label)

	def poll_task(self):
		if self.stopping:
			return

		while True:
			try:
				copy_item: CopyTaskItem = (
					self.copy_task.process_queue.get_nowait()
				)
			except Empty:
				break

			self.copy_item = copy_item

			if copy_item.dst_urls:
				self.dst_urls = list(copy_item.dst_urls)

			if copy_item.msg == "error":
				self.show_error(copy_item.error_traceback)
				return

			if copy_item.msg == "need_replace":
				self.show_replace_window(copy_item)
				return

			if copy_item.msg == "finished":
				self.finish_task()
				return

			self.update_progress(copy_item)

		if not self.copy_task.is_alive():
			self.finish_task()
			return

		self.copy_timer.start(self.ms)

	def update_progress(self, copy_item: CopyTaskItem):
		self.progressbar.setValue(copy_item.current_percent)

		below_text = (
			self.windowTitle(),
			Lng.copying_file_count.format(current=str(copy_item.current_file_count), total=str(copy_item.total_file_count))
		)
		self.bottom_label.setText(" ".join(below_text))

	def show_replace_window(self, copy_item: CopyTaskItem):
		if self.stopping:
			return

		index = copy_item.current_file_count - 1
		filename = ""

		if 0 <= index < len(copy_item.src_urls):
			filename = os.path.basename(
				copy_item.src_urls[index]
			)

		self.replace_win = ReplaceWin(
			filename,
			len(copy_item.src_urls) > 1,
		)
		self.replace_win.center_to_parent(self)

		self.replace_win.replace_pressed.connect(self.replace_file)
		self.replace_win.keep_both.connect(self.keep_both_file)
		self.replace_win.skip_pressed.connect(self.skip_file)
		self.replace_win.cancel_pressed.connect(self.cancel_from_replace)

		self.replace_win.show()

	def replace_file(self):
		if self.stopping or self.replace_win is None:
			return

		replace_all = self.replace_win.is_replace_all()

		self.close_replace_window()

		if replace_all:
			self.copy_task.replace_all()
		else:
			self.copy_task.replace_one()

		self.copy_timer.start(self.ms)

	def keep_both_file(self):
		if self.stopping or self.replace_win is None:
			return

		keep_all = self.replace_win.is_replace_all()

		self.close_replace_window()

		if keep_all:
			self.copy_task.keep_all()
		else:
			self.copy_task.keep_both()

		self.copy_timer.start(self.ms)

	def skip_file(self):
		if self.stopping or self.replace_win is None:
			return

		self.close_replace_window()
		self.copy_task.skip()
		self.copy_timer.start(self.ms)

	def cancel_from_replace(self):
		if self.stopping:
			return

		# Отмена в окне замены закрывает всё копирование
		self.close()

	def close_replace_window(self):
		if self.replace_win is None:
			return

		window = self.replace_win
		self.replace_win = None

		window.blockSignals(True)
		window.close()
		window.deleteLater()

		QTimer.singleShot(50, self.raise_)

	def show_error(self, traceback_text: str):
		if self.stopping:
			return

		self.close_replace_window()

		# Алерт без родителя-окна: иначе он удалится вместе с этим окном
		self.allert = AllertWin(f"{Lng.copy_file_error}\n{traceback_text}", "blue", "yellow",)
		self.allert.center_to_parent(self)
		self.allert.show()

		self.close()

	def finish_task(self):
		if self.stopping:
			return

		self.progressbar.setValue(self.progressbar.maximum())

		if self.copy_item:
			below_text = (
				self.windowTitle(),
				Lng.copying_file_count.format(current=str(self.copy_item.total_file_count), total=str(self.copy_item.total_file_count))
			)
			self.bottom_label.setText(" ".join(below_text))

		# stop_task выставляет stopping, поэтому closeEvent не эмитит cancel_clicked
		self.stop_task()
		self.copy_files_finished.emit(self.dst_urls)
		self.close()

	def stop_task(self):
		if self.stopping:
			return

		self.stopping = True
		self.copy_timer.stop()

		self.close_replace_window()

		if self.copy_task.is_alive():
			self.copy_task.cancel()

		self.copy_task.terminate_join()

	def closeEvent(self, event):
		# Закрытие до завершения (Cancel, крестик, ошибка) считаем отменой
		was_running = not self.stopping

		self.stop_task()

		if was_running:
			self.cancel_clicked.emit()

		return super().closeEvent(event)