from ._base_widgets import UListWidget, UListWidgetItem
from system.qrunnable import ThumbnailsLoader, ThumbHddLoader, UThreadPool
from system.items import DataItem

class ListWidget(UListWidget):
    def __init__(self, *args):
        super().__init__()

        self.load_db_items()

    def load_db_items(self):
        task = ThumbnailsLoader()
        task.sigs.finished_.connect(self.load_finished)
        UThreadPool.start(task)

    def load_finished(self, data_items: list[DataItem]):
        for i in data_items:
            item = UListWidgetItem(self, i.filename)
            self.addItem(item)