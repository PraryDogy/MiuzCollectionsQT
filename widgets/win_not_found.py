import os
from contextlib import contextmanager

from PyQt6.QtCore import (QMimeData, QPoint, QRect, QRectF, QSize, Qt, QTimer,
						  QUrl, pyqtSignal)
from PyQt6.QtGui import (QAction, QColor, QContextMenuEvent, QDrag, QFont,
						 QFontMetrics, QIcon, QImage, QKeyEvent, QMouseEvent,
						 QPainter, QPixmap, QResizeEvent)
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (QApplication, QHBoxLayout, QLayout, QRubberBand,
							 QVBoxLayout, QSizePolicy)

from cfg import Dynamic, JsonData, Static
from system.icon_cache import gray, register
from system.items import DataItem, Mf, ReadableDateItem
from system.lang import Lng
from system.runnable import (AppsScanner, ThumbArrayTask, ThumbLoadTask,
							 ThumbnailsLoader, ThumbSignals, UThreadPool)
from system.utils import Utils

from ._base_widgets import (FlowLayout, TagWidget, TransparentFrame,
							TransparentLabel,
							TransparentWidget, UMenu, UPushButton,
							UScrollVerticalArea, USep, UMainWindow, UTextEdit, ActiveButton)


class NotFoundWin(UMainWindow):
    def __init__(self, not_found_list: list):
        super().__init__()
        self.set_close_only()
        self.set_always_on_top()

        self.text_edit = UTextEdit()
        self.text_edit.setPlainText("\n".join(not_found_list))
        self.text_edit.setReadOnly(True)
        self.central_layout.addWidget(self.text_edit)

        button_wrapper = TransparentWidget()
        self.central_layout.addWidget(button_wrapper)
        button_layout = QHBoxLayout(button_wrapper)
        button_layout.setContentsMargins(0, 0, 0, 0)
        button_layout.setSpacing(5)

        close_button = UPushButton(Lng.close)
        close_button.clicked.connect(self.deleteLater)
        button_layout.addWidget(close_button)

        self.setFixedSize(400, 400)
