from ._base_widgets import UListWidget, UListWidgetItem

class ListWidget(UListWidget):
    def __init__(self, *args):
        super().__init__()

        for i in range(0, 40):
            item = UListWidgetItem(self, f"filename {i}")
            self.addItem(item)