from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtSvgWidgets import QSvgWidget

from cfg import Static
from system.lang import Lng

from ._base_widgets import (ActiveButton, TransparentLabel, UMainWindow,
                            UPushButton, WrapLabel)


class SuperWarnWin(UMainWindow):
	change_path_clicked = pyqtSignal()
	catalog_correct_clicked = pyqtSignal()

	def __init__(self, text: str):
		super().__init__()
		self.setWindowTitle(Lng.upload_files)
		self.show_titlebar_sep()
		self.central_layout.setSpacing(0)
		self.central_layout.setContentsMargins(10, 10, 10, 10)

		self.svg_widget = QSvgWidget(str(Static.COLOR_ICONS / "red_warning.svg"))
		self.svg_widget.setFixedSize(65, 65)
		self.central_layout.addWidget(self.svg_widget, alignment=Qt.AlignmentFlag.AlignCenter)

		self.central_layout.addSpacing(10)

		self.dest_widget = WrapLabel(self, text)
		self.dest_widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
		self.dest_widget.set_style("regular", "regular", "regular")
		self.central_layout.addWidget(self.dest_widget)

		self.central_layout.addSpacing(10)

		self.change_path_btn = ActiveButton(Lng.change_path)
		self.change_path_btn.clicked.connect(self.change_path_cmd)
		self.central_layout.addWidget(self.change_path_btn)

		self.central_layout.addSpacing(5)

		self.catalog_corrent_btn = UPushButton(Lng.catalog_path_is_correct)
		self.catalog_corrent_btn.clicked.connect(self.catalog_correct_cmd)
		self.central_layout.addWidget(self.catalog_corrent_btn)

		self.setFixedWidth(280)
		self.set_fixed_height_wraps()

	def change_path_cmd(self):
		self.change_path_clicked.emit()
		self.deleteLater()

	def catalog_correct_cmd(self):
		self.catalog_correct_clicked.emit()
		self.deleteLater()

	def keyPressEvent(self, a0):
		if a0.key() == Qt.Key.Key_Escape:
			self.change_path_clicked.emit()
			self.deleteLater()
		return super().keyPressEvent(a0)



# self.confirm = ConfirmWin(Lng.catalog_mismatch_text, "blue", "red")
# self.confirm.confirm_btn.setText(Lng.change_path)
# self.confirm.cancel_btn.setText(Lng.catalog_path_is_correct)
# self.confirm.ok_clicked.connect(revert_to_old_catalog)
# self.confirm.cancel_clicked.connect(confirm_other_catalog)
# self.confirm.center_to_parent(self)
# self.confirm.show()