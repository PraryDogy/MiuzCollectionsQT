import os
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image, ImageCms
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColorSpace, QImage, QPixmap
from PyQt6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

# Цвета в sRGB-значениях: эталон для измерения через Digital Color Meter
TEST_COLORS = [
	("red",      (255, 0, 0)),
	("orange",   (255, 128, 0)),
	("yellow",   (255, 255, 0)),
	("rust",     (183, 65, 14)),
	("dark red", (140, 0, 0)),
	("skin",     (224, 172, 105)),
]
SIZE = 160

# Системные профили macOS, которые ищем для варианта P3
P3_CANDIDATES = [
	"/System/Library/ColorSync/Profiles/Display P3.icc",
	"/System/Library/ColorSync/Profiles/DisplayP3.icc",
]


def build_array() -> np.ndarray:
	arr = np.zeros((SIZE, SIZE * len(TEST_COLORS), 3), dtype=np.uint8)
	for i, (_, rgb) in enumerate(TEST_COLORS):
		arr[:, i * SIZE:(i + 1) * SIZE] = rgb
	return arr


def make_files(folder: str) -> dict[str, str]:
	"""Возвращает {название варианта: путь к файлу}."""
	arr = build_array()
	files = {}

	untagged = os.path.join(folder, "untagged.png")
	Image.fromarray(arr).save(untagged)
	files["untagged (без профиля)"] = untagged

	srgb_bytes = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
	tagged = os.path.join(folder, "tagged_srgb.png")
	Image.fromarray(arr).save(tagged, icc_profile=srgb_bytes)
	files["tagged sRGB"] = tagged

	p3_path = next((p for p in P3_CANDIDATES if os.path.exists(p)), None)
	if p3_path:
		with open(p3_path, "rb") as f:
			p3_bytes = f.read()
		p3 = os.path.join(folder, "tagged_p3.png")
		Image.fromarray(arr).save(p3, icc_profile=p3_bytes)
		files["tagged Display P3 (те же числа)"] = p3
	else:
		print("Display P3.icc не найден, вариант P3 пропущен")

	return files


def print_reference():
	"""Эталонные значения: что должно быть в центре каждой полосы."""
	print(f"{'цвет':<12}{'RGB в файле':<18}")
	for name, rgb in TEST_COLORS:
		print(f"{name:<12}{str(rgb):<18}")
	print()


def open_in_preview(path: str):
	subprocess.Popen(["open", "-a", "Preview", path])


class PyQtWindow(QWidget):
	"""Файл открывается в QImage. Для тегированного файла ставим sRGB, для untagged тоже."""

	def __init__(self, path: str, title: str):
		super().__init__()
		self.setWindowTitle(f"PyQt6: {title}")
		lay = QVBoxLayout(self)
		lay.setContentsMargins(0, 0, 0, 0)

		img = QImage(path).convertToFormat(QImage.Format.Format_RGB888)
		img.setColorSpace(QColorSpace(QColorSpace.NamedColorSpace.SRgb))

		label = QLabel()
		label.setPixmap(QPixmap.fromImage(img))
		label.setAlignment(Qt.AlignmentFlag.AlignCenter)
		lay.addWidget(label)
		self.resize(img.width(), img.height())


def main():
	folder = tempfile.mkdtemp(prefix="srgb_test_")
	files = make_files(folder)

	print("папка с файлами:", folder)
	print_reference()

	app = QApplication(sys.argv)

	windows = []
	for i, (title, path) in enumerate(files.items()):
		print(f"{title}: {path}")
		w = PyQtWindow(path, title)
		w.move(100 + i * 40, 100 + i * 40)
		w.show()
		windows.append(w)
		open_in_preview(path)

	print()
	print("Измеряйте центр полосы через Digital Color Meter (режим Display in sRGB).")
	print("Ожидаемо для sRGB-значений: красный 255,0,0; оранжевый 255,128,0.")

	sys.exit(app.exec())


if __name__ == "__main__":
	main()