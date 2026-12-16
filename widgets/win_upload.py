from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtSvgWidgets import QSvgWidget

from system.lang import Lng
from cfg import Static
from ._base_widgets import ActiveButton, UPushButton, UMainWindow, WrapLabel, TransparentLabel


class UploadWin(UMainWindow):
	ok_clicked = pyqtSignal()

	def __init__(self, dest):
		super().__init__()
		self.setWindowTitle(Lng.upload_files)
		self.show_titlebar_sep()
		self.set_close_only()
		self.set_always_on_top()
		self.central_layout.setSpacing(0)
		self.central_layout.setContentsMargins(10, 10, 10, 10)

		self.svg_widget = QSvgWidget(str(Static.COLOR_ICONS / "info.svg"))
		self.svg_widget.setFixedSize(65, 65)
		self.central_layout.addWidget(self.svg_widget, alignment=Qt.AlignmentFlag.AlignCenter)

		self.central_layout.addSpacing(10)

		self.descr = TransparentLabel(Lng.files_will_uploaded_to)
		self.descr.setAlignment(Qt.AlignmentFlag.AlignCenter)
		self.central_layout.addWidget(self.descr)

		self.central_layout.addSpacing(2)

		self.dest_widget = WrapLabel(self, dest[:400])
		self.dest_widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
		self.dest_widget.set_style("regular", "regular", "bold")
		self.central_layout.addWidget(self.dest_widget)

		self.central_layout.addSpacing(10)

		self.ok_btn = ActiveButton(Lng.upload)
		self.ok_btn.clicked.connect(self.ok_clicked.emit)
		self.central_layout.addWidget(self.ok_btn)

		self.central_layout.addSpacing(5)

		self.cancel_btn = UPushButton(Lng.cancel)
		self.cancel_btn.clicked.connect(self.deleteLater)
		self.central_layout.addWidget(self.cancel_btn)

		self.setFixedWidth(280)
		self.set_fixed_height_wraps()

	def keyPressEvent(self, a0):
		if a0.key() == Qt.Key.Key_Escape:
			self.deleteLater()
		return super().keyPressEvent(a0)