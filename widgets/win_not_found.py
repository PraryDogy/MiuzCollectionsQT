import os
from contextlib import contextmanager

from PyQt6.QtCore import (QMimeData, QPoint, QRect, QRectF, QSize, Qt, QTimer,
                          QUrl, pyqtSignal)
from PyQt6.QtGui import (QAction, QColor, QContextMenuEvent, QDrag, QFont,
                         QFontMetrics, QIcon, QImage, QKeyEvent, QMouseEvent,
                         QPainter, QPixmap, QResizeEvent)
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (QApplication, QHBoxLayout, QLayout, QRubberBand,
                             QSizePolicy, QVBoxLayout)

from cfg import Dynamic, JsonData, Static
from system.icon_cache import gray, register
from system.items import DataItem, Mf, ReadableDateItem
from system.lang import Lng
from system.runnable import (AppsScanner, ThumbArrayTask, ThumbLoadTask,
                             ThumbnailsLoader, ThumbSignals, UThreadPool)
from system.utils import Utils

from ._base_widgets import (ActiveButton, DarkGroupBox, FlowLayout, TagWidget,
                            TransparentFrame, TransparentLabel,
                            TransparentWidget, UMainWindow, UMenu, UPushButton,
                            UScrollVerticalArea, USep, UTextEdit, WrapLabel)


class NotFoundWin(UMainWindow):
    def __init__(self, not_found_list: list):
        super().__init__()
        self.set_close_only()
        self.set_always_on_top()

        self.setWindowTitle(Lng.text_search)

        self.main_widget = DarkGroupBox()
        self.central_layout.addWidget(self.main_widget)
        self.main_layout = QVBoxLayout(self.main_widget)
        self.main_layout.setContentsMargins(5, 5, 5, 5)
        self.main_layout.setSpacing(5)

        self.not_found_wid = TransparentWidget()
        self.not_found_lay = QVBoxLayout(self.not_found_wid)
        self.not_found_lay.setContentsMargins(2, 0, 2, 0)
        self.not_found_lay.setSpacing(5)

        self.title_widget = TransparentLabel(Lng.not_found)
        self.title_widget.set_style("regular", "big", "bold")
        self.not_found_lay.addWidget(self.title_widget)

        self.not_found_lay.addWidget(USep())

        self.descr_widget = WrapLabel(self, Lng.not_found_descr)
        self.not_found_lay.addWidget(self.descr_widget)

        self.main_layout.addWidget(self.not_found_wid)

        self.main_layout.addSpacing(5)

        self.text_edit = UTextEdit()
        self.text_edit.setPlainText("\n".join(not_found_list))
        self.text_edit.setReadOnly(True)
        self.main_layout.addWidget(self.text_edit)

        button_wrapper = TransparentWidget()
        self.central_layout.addWidget(button_wrapper)
        button_layout = QHBoxLayout(button_wrapper)
        button_layout.setContentsMargins(0, 0, 0, 0)
        button_layout.setSpacing(5)

        close_button = ActiveButton(Lng.close)
        close_button.clicked.connect(self.deleteLater)
        button_layout.addWidget(close_button)

        self.resize(330, 330)
        self.setMinimumSize(330, 330)

    def keyPressEvent(self, a0):
        if a0.key() == Qt.Key.Key_Escape:
            self.deleteLater()
        return super().keyPressEvent(a0)
