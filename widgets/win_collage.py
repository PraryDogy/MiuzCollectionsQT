from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QGridLayout

from cfg import Static
from system.items import DataItem, Mf
from system.lang import Lng
from system.utils import Utils

from ._base_widgets import (TransparentFrame, TransparentLabel,
							TransparentScrollArea, UMainWindow)


class WinCollage(UMainWindow):
	def __init__(self, data_items: list[DataItem]):
		super().__init__()
		self.set_always_on_top()
		self.set_close_only()
		self.resize(700, 700)
		self.setMinimumSize(400, 400)
		self.setWindowTitle(Lng.show_together)
		self.show_titlebar_sep()

		# миниатюры читаем с диска один раз при открытии окна
		self.pixmaps: list[QPixmap] = []
		for item in data_items:
			abs_path = Mf.get_abs_thumb_path(item.rel_thumb_path)
			nd_array = Utils.load_thumbnail(abs_path)
			if nd_array is None:
				continue
			qimg = Utils.qimage_from_array(nd_array)
			self.pixmaps.append(QPixmap.fromImage(qimg))

		self.image_labels: list[TransparentLabel] = []

		self.resize_timer = QTimer()
		self.resize_timer.setSingleShot(True)
		self.resize_timer.timeout.connect(self.rebuild_grid)

		self.scroll_area = TransparentScrollArea()
		self.scroll_area.setWidgetResizable(True)
		self.scroll_area.setHorizontalScrollBarPolicy(
			Qt.ScrollBarPolicy.ScrollBarAlwaysOff
		)

		self.container = TransparentFrame()
		self.grid_layout = QGridLayout(self.container)
		self.grid_layout.setSpacing(10)
		self.grid_layout.setContentsMargins(0, 20, 0, 20)
		self.grid_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
		self.scroll_area.setWidget(self.container)
		self.central_layout.addWidget(self.scroll_area)

		self.container.hide()
		self.rebuild_grid()
		self.container.show()

	def resizeEvent(self, event):
		super().resizeEvent(event)
		if not self.resize_timer.isActive():
			self.resize_timer.start(300)

	def rebuild_grid(self):
		while self.grid_layout.count() > 0:
			item = self.grid_layout.takeAt(0)
			widget = item.widget()
			widget.deleteLater()
		self.image_labels.clear()

		columns = max(1, self.width() // Static.THUMB_MAX_SIZE)

		for index, pixmap in enumerate(self.pixmaps):
			row, col = divmod(index, columns)
			label = TransparentLabel()
			label.setAlignment(Qt.AlignmentFlag.AlignCenter)
			label.setPixmap(pixmap)
			label.setFixedSize(Static.THUMB_MAX_SIZE, Static.THUMB_MAX_SIZE)
			self.grid_layout.addWidget(label, row, col)
			self.image_labels.append(label)

	def keyPressEvent(self, event):
		if event.key() == Qt.Key.Key_Escape:
			self.deleteLater()
		return super().keyPressEvent(event)