import json  # добавь в импорты
import os
import shutil
import sys
from pathlib import Path
from zipfile import ZipFile

from PyQt6.QtCore import QObject, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QIcon
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (QApplication, QFileDialog, QHBoxLayout,
                             QSizePolicy, QVBoxLayout)

from cfg import JsonData, Static
from system.icon_cache import gray
from system.items import Mf
from system.lang import Lng
from system.runnable import (CatalogImporter, MfRenamer, UThreadPool,
                             ZipMiuzExtractor)

from ._base_widgets import (AllertWin, ArrowActionWidget, ConfirmWin,
                            DarkGroupBox, MfAliasWidget, MfPathWidget,
                            PleaseWainWin, SaveChangesWidget, TitleWidget,
                            TransparentLabel, TransparentWidget, ULineEdit,
                            UMainWindow, UMenu, UPushButton)


def restart_app():
	os.execl(sys.executable, sys.executable, *sys.argv)
	QApplication.exit(0)


class NewMfWin(UMainWindow):
	closed = pyqtSignal()
	created = pyqtSignal(object)   # Mf, уже записан в JSON

	def __init__(self, mf_path: str = None):

		super().__init__()
		self.setWindowTitle(Lng.new_catalog)
		self.set_always_on_top()
		self.set_close_only()
		self.setFixedWidth(510)

		self.has_unsaved = False
		self.discard_win = None
		self.progress_win = None
		self.importer = None

		group_wrapper = DarkGroupBox()
		self.central_layout.addWidget(group_wrapper)
		self.group_lay = QVBoxLayout(group_wrapper)
		self.group_lay.setContentsMargins(5, 5, 5, 5)
		self.group_lay.setSpacing(10)

		main_title_wrapper = TransparentWidget()
		self.group_lay.addWidget(main_title_wrapper)
		self.main_title_lay = QHBoxLayout(main_title_wrapper)
		self.main_title_lay.setContentsMargins(0, 0, 0, 0)
		self.main_title_lay.setSpacing(0)

		title = TitleWidget(
			title=Lng.new_catalog,
			sep=False
		)
		title.set_margins(2, 0, 2, 0)
		self.main_title_lay.addWidget(title)

		self.mf_alias_widget = MfAliasWidget()
		self.mf_alias_widget.auto_name_clicked.connect(self.autoname_cmd)
		self.mf_alias_widget.changed.connect(self._on_changed)
		self.group_lay.addWidget(self.mf_alias_widget)

		self.mf_path_widget = MfPathWidget(mf=None)
		self.mf_path_widget.changed.connect(self.mf_path_widget_changed)
		self.group_lay.addWidget(self.mf_path_widget)

		# Футер с кнопками без «Новый каталог»
		self.save_changes_wid = SaveChangesWidget()
		self.save_changes_wid.save_clicked.connect(self.save_changes)
		self.save_changes_wid.cancel_clicked.connect(self._try_close)
		self.save_changes_wid.attention_icon.text_widget.deleteLater()
		self.central_layout.addWidget(self.save_changes_wid)

		find_catalog = UPushButton(Lng.import_catalog)
		find_catalog.setIcon(QIcon(str(gray("magnifier.svg"))))
		find_catalog.clicked.connect(self.import_cmd)
		self.save_changes_wid.add_left_button(find_catalog)

		if mf_path:
			self.mf_path_widget.set_path(mf_path)
		else:
			title_wid = self.mf_path_widget.findChild(TitleWidget)
			title_wid.description_widget.setText(Lng.new_catalog_descr)

		self.set_fixed_height_wraps()

	def autoname_cmd(self):
		if self.mf_path_widget.draft_mf_path:
			base = os.path.basename(self.mf_path_widget.draft_mf_path)
		else:
			base = Lng.catalog
		taken = {mf.mf_alias for mf in Mf.items}
		name = base
		n = 1
		while name in taken:
			name = f"{base} {n}"
			n += 1
		self.mf_alias_widget.set_mf_name(name)

	def import_cmd(self):
		zip_path, _ = QFileDialog.getOpenFileName(
			self,
			Lng.import_catalog,
			os.path.expanduser("~/Downloads"),
			"ZIP (*.zip)",
		)
		if not zip_path:
			return

		self.progress_win = PleaseWainWin(Lng.import_progress, "regular", "blue")
		self.progress_win.center_to_parent(self)
		self.progress_win.show()

		self.min_time_passed = False
		self.import_result = None
		QTimer.singleShot(1000, self._on_min_time_passed)

		self.importer = CatalogImporter(Path(zip_path))
		self.importer.sigs.finished_.connect(self._on_import_finished)
		self.importer.sigs.error_.connect(self._on_import_error)
		UThreadPool.start(self.importer)

	def _on_min_time_passed(self):
		self.min_time_passed = True
		self._try_show_result()

	def _on_import_finished(self, mf: Mf):
		self.import_result = ("ok", mf)
		self._try_show_result()

	def _on_import_error(self):
		self.import_result = ("error", None)
		self._try_show_result()

	def _show_error(self):
		self.allert = AllertWin(Lng.import_error, "regular", "red")
		self.allert.confirm_btn.setText(Lng.close)
		self.allert.center_to_parent(self)
		self.allert.show()

	def _try_show_result(self):
		if not (self.min_time_passed and self.import_result):
			return

		if self.progress_win is not None:
			self.progress_win.deleteLater()
			self.progress_win = None

		kind, value = self.import_result
		if kind == "ok":
			self._show_done(value)
		else:
			self._show_error()

	def _show_done(self, mf: Mf):
		self.confirm = ConfirmWin(Lng.done, "blue", "green")
		self.confirm.ok_clicked.connect(lambda: self._finish_import(mf))
		self.confirm.center_to_parent(self)
		self.confirm.show()

	def _finish_import(self, mf: Mf):
		self.has_unsaved = False  # импорт уже записан, спрашивать о несохранённом не нужно
		self.created.emit(mf)
		self.closed.emit()
		self.deleteLater()
		self.after_save()

	def _on_changed(self):

		if not self.mf_alias_widget.line_edit.text() and self.mf_path_widget.draft_mf_path is not None:
			basename = os.path.basename(self.mf_path_widget.draft_mf_path)
			self.mf_alias_widget.line_edit.setText(basename)

		if self.mf_alias_widget.line_edit.text() or self.mf_path_widget.draft_mf_path:
			self.has_unsaved = True
		else:
			self.has_unsaved = False

	def mf_path_widget_changed(self):
		self._on_changed()

	def after_save(self):
		pass

	def save_changes(self):
		mf_alias = self.mf_alias_widget.validate_and_show_win()
		if not mf_alias:
			return

		mf_path = self.mf_path_widget.validate_and_show_win()
		if not mf_path:
			return

		def fin():
			mf = Mf(
				mf_alias=mf_alias.replace("\n", " "),
				mf_paths=[mf_path],
				mf_stop_list=[]
			)
			Mf.items.append(mf)
			Mf.write_json_data()
			self.created.emit(mf)
			self.closed.emit()
			self.deleteLater()
			self.after_save()

		self.confirm = ConfirmWin(Lng.new_mf_confirm, "blue", "blue")
		self.confirm.ok_clicked.connect(fin)
		self.confirm.center_to_parent(self)
		self.confirm.show()

	def _try_close(self):
		# Кнопка «Отмена» и Esc: сначала проверка несохранённых изменений
		if self.has_unsaved:
			self._ask_discard()
			return
		self.close()

	def _ask_discard(self):
		self.confirm = ConfirmWin(
			text=Lng.unsaved_changes_confirm,
			confirm_btn="red",
			icon="yellow"
		)
		self.confirm.confirm_btn.setText(Lng.do_not_save)
		self.confirm.cancel_btn.setText(Lng.keep_editing)
		self.confirm.ok_clicked.connect(self._on_discard_confirmed)
		self.discard_win = self.confirm  # держим ссылку, чтобы окно не удалилось
		self.confirm.center_to_parent(self)
		self.confirm.show()

	def _on_discard_confirmed(self):
		self.has_unsaved = False
		self.close()

	def closeEvent(self, a0):
		# Крестик окна тоже проходит проверку
		if self.has_unsaved:
			a0.ignore()
			self._ask_discard()
			return
		return super().closeEvent(a0)

	def mouseReleaseEvent(self, a0):
		self.setFocus()
		return super().mouseReleaseEvent(a0)

	def keyPressEvent(self, a0):
		if a0.key() == Qt.Key.Key_Escape:
			self._try_close()
			return
		return super().keyPressEvent(a0)


class EditMfAliasWin(UMainWindow):
	closed = pyqtSignal()
	saved = pyqtSignal(str, str)

	def __init__(self, mf_alias: str | None = None):
		super().__init__()
		self.original_alias = (mf_alias or "").strip()
		self.has_unsaved = False
		self.discard_win = None
		self.confirm = None
		self.allert = None
		self.progress_win = None
		self.job = None
		self._pending_alias = ""
		self._busy = False

		# self.setWindowTitle(Lng.new_catalog)
		self.set_always_on_top()
		self.set_close_only()

		group_wrapper = DarkGroupBox()
		self.central_layout.addWidget(group_wrapper)
		self.group_lay = QVBoxLayout(group_wrapper)
		self.group_lay.setContentsMargins(5, 5, 5, 5)
		self.group_lay.setSpacing(10)

		main_title_wrapper = TransparentWidget()
		self.group_lay.addWidget(main_title_wrapper)
		main_title_lay = QHBoxLayout(main_title_wrapper)
		main_title_lay.setContentsMargins(0, 0, 0, 0)
		main_title_lay.setSpacing(0)

		title = TitleWidget(
			title="Новое имя каталога",
			descr="Придумайте новое имя для каталога изображений. Имя не может совпадать с уже существующими каталогами.",
			sep=False
		)
		title.set_margins(2, 0, 2, 0)
		main_title_lay.addWidget(title)

		self.mf_alias_widget = MfAliasWidget()
		self.mf_alias_widget.auto_name_clicked.connect(self.autoname_cmd)
		self.mf_alias_widget.changed.connect(self._on_changed)
		if self.original_alias:
			self.mf_alias_widget.set_mf_name(self.original_alias)
		self.group_lay.addWidget(self.mf_alias_widget)

		self.save_changes_wid = SaveChangesWidget()
		self.save_changes_wid.save_clicked.connect(self.save_changes)
		self.save_changes_wid.cancel_clicked.connect(self._try_close)
		self.save_changes_wid.attention_icon.text_widget.deleteLater()
		self.central_layout.addWidget(self.save_changes_wid)

		self.setFixedWidth(410)
		self.set_fixed_height_wraps()

	# --- поля ---

	def autoname_cmd(self):
		base = Lng.catalog
		taken = {mf.mf_alias for mf in Mf.items if mf.mf_alias != self.original_alias}
		name, n = base, 1
		while name in taken:
			name = f"{base} {n}"
			n += 1
		self.mf_alias_widget.set_mf_name(name)

	def _on_changed(self):
		current = self.mf_alias_widget.line_edit.text().strip()
		self.has_unsaved = current != self.original_alias

	# --- сохранение ---

	def save_changes(self):
		if self._busy:
			return

		new_alias = self.mf_alias_widget.validate_and_show_win()
		if not new_alias:
			return
		new_alias = new_alias.replace("\n", " ").strip()

		if new_alias == self.original_alias:
			self.has_unsaved = False
			self.close()
			return

		# архива ещё нет: просто отдаём выбранное имя наружу
		if not self.original_alias:
			self.has_unsaved = False
			self.saved.emit("", new_alias)
			self.close()
			return

		self.confirm = ConfirmWin("Переименовать каталог?", "blue", "blue")
		self.confirm.ok_clicked.connect(lambda: self._start_rename(new_alias))
		self.confirm.center_to_parent(self)
		self.confirm.show()

	def _start_rename(self, new_alias: str):
		self._pending_alias = new_alias
		self._busy = True
		self._min_time_passed = False
		self._job_result = None

		self.progress_win = PleaseWainWin("Переименование каталога...", "regular", "blue")
		self.progress_win.center_to_parent(self)
		self.progress_win.show()

		QTimer.singleShot(1000, self._on_min_time_passed)

		self.job = MfRenamer(self.original_alias, new_alias)
		self.job.signals.finished.connect(self._on_rename_finished)
		UThreadPool.start(self.job)

	def _on_min_time_passed(self):
		self._min_time_passed = True
		self._try_finish_rename()

	def _on_rename_finished(self, ok: bool, msg: str):
		self._job_result = (ok, msg)
		self._try_finish_rename()

	def _try_finish_rename(self):
		# окно ожидания закрывается только когда прошла секунда и работа завершена
		if not (self._min_time_passed and self._job_result):
			return

		ok, msg = self._job_result
		self._busy = False

		if self.progress_win is not None:
			self.progress_win.deleteLater()
			self.progress_win = None

		ok = False

		# результат показываем сразу, без дополнительной задержки
		if not ok:
			self._show_error()
			return

		self._show_done()

	def _show_done(self):
		self.confirm = AllertWin(Lng.done, "regular", "green")
		self.confirm.ok_clicked.connect(self._finish_rename)
		self.confirm.center_to_parent(self)
		self.confirm.show()

	def _finish_rename(self):
		old = self.original_alias
		self.original_alias = self._pending_alias
		self.has_unsaved = False
		self.saved.emit(old, self._pending_alias)
		self.close()

	def _show_error(self):
		self.allert = AllertWin("Не могу переименовать каталог.", "regular", "red")
		self.allert.confirm_btn.setText(Lng.close)
		self.allert.center_to_parent(self)
		self.allert.show()

	# --- закрытие с проверкой несохранённых изменений ---

	def _try_close(self):
		if self._busy:
			return
		if self.has_unsaved:
			self._ask_discard()
			return
		self.close()

	def _ask_discard(self):
		self.confirm = ConfirmWin(
			text=Lng.unsaved_changes_confirm,
			confirm_btn="red",
			icon="yellow"
		)
		self.confirm.confirm_btn.setText(Lng.do_not_save)
		self.confirm.cancel_btn.setText(Lng.keep_editing)
		self.confirm.ok_clicked.connect(self._on_discard_confirmed)
		self.discard_win = self.confirm   # держим ссылку, чтобы окно не удалилось
		self.confirm.center_to_parent(self)
		self.confirm.show()

	def _on_discard_confirmed(self):
		self.has_unsaved = False
		self.close()

	def closeEvent(self, a0):
		if self._busy:
			a0.ignore()
			return
		if self.has_unsaved:
			a0.ignore()
			self._ask_discard()
			return
		super().closeEvent(a0)
		self.closed.emit()
		self.deleteLater()

	def mouseReleaseEvent(self, a0):
		self.setFocus()
		return super().mouseReleaseEvent(a0)

	def keyPressEvent(self, a0):
		if a0.key() == Qt.Key.Key_Escape:
			self._try_close()
			return
		return super().keyPressEvent(a0)


class MiuzGroup(ArrowActionWidget):
	clicked = pyqtSignal()

	def __init__(self):
		super().__init__(
			title="MIUZ Diamonds",
			description=Lng.miuz_diamonds_descr,
			icon=Static.COLOR_ICONS / "miuz.svg"
		)

	def mouseReleaseEvent(self, event):
		if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
			self.clicked.emit()
		super().mouseReleaseEvent(event)


class FirstLoadWin(NewMfWin):
	TEMP_FILE = Static.APP_DATA_DIR / "temp_new_mf.json"

	def __init__(self, mf_path = None):
		# читаем временные данные до построения виджетов, чтобы передать путь в базовый класс
		saved = self._read_temp()
		super().__init__(saved.get("mf_path") or mf_path)

		self.setWindowTitle(Static.APP_NAME)

		if saved.get("mf_alias"):
			self.mf_alias_widget.line_edit.setText(saved["mf_alias"])
			self.has_unsaved = True
		
		self.rus_icon = QIcon(str(Static.COLOR_ICONS / "rus_flag.svg"))
		self.eng_icon = QIcon(str(Static.COLOR_ICONS / "eng_flag.svg"))

		if Lng.CURRENT_LNG_INDEX == 0:
			icon = self.rus_icon
		else:
			icon = self.eng_icon

		self.lng_menu = UMenu()

		self.rus_action = QAction(Lng.lng_menu_rus, self.lng_menu)
		self.rus_action.setIcon(self.rus_icon)
		self.rus_action.setIconVisibleInMenu(True)
		self.rus_action.triggered.connect(lambda e: self.change_lang_cmd(0))
		self.lng_menu.addAction(self.rus_action)

		self.eng_action = QAction(Lng.lng_menu_eng, self.lng_menu)
		self.eng_action.setIcon(self.eng_icon)
		self.eng_action.setIconVisibleInMenu(True)
		self.eng_action.triggered.connect(lambda e: self.change_lang_cmd(1))
		self.lng_menu.addAction(self.eng_action)

		self.lng_button = UPushButton("")
		self.lng_button.setMenu(self.lng_menu)
		self.lng_button.setIcon(icon)
		self.lng_button.setIconSize(QSize(18, 18))
		self.lng_button.adjustSize()
		self.lng_button.setFixedWidth(self.lng_button.width() + 10)
		self.main_title_lay.addWidget(self.lng_button)

		if os.path.exists(Static.MIUZ_ZIP):
			idx = self.group_lay.indexOf(self.mf_path_widget) + 1

			self.miuz_wid = MiuzGroup()
			self.miuz_wid.clicked.connect(self.copy_zip_cmd)
			self.group_lay.insertWidget(idx, self.miuz_wid)

		self.setFixedWidth(500)
		self.set_fixed_height_wraps()
		self.setFixedHeight(self.height() + 5) # поправка на кнопку языка в заголовке

	@classmethod
	def _read_temp(cls) -> dict:
		try:
			data = json.loads(cls.TEMP_FILE.read_text(encoding="utf-8"))
		except (OSError, ValueError):
			data = {}
		# файл одноразовый: после чтения удаляем, чтобы старые данные не вернулись
		cls.TEMP_FILE.unlink(missing_ok=True)
		return data if isinstance(data, dict) else {}

	def temp_save(self):
		path = self.mf_path_widget.draft_mf_path
		data = {
			"mf_alias": self.mf_alias_widget.line_edit.text(),
			"mf_path": str(path) if path else None,
		}
		try:
			self.TEMP_FILE.parent.mkdir(parents=True, exist_ok=True)
			self.TEMP_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
		except OSError as e:
			print(f"temp_save: не удалось сохранить черновик: {e}")

	def change_lang_cmd(self, index: int):
		self.temp_save()  # сохраняем черновик до перезапуска
		JsonData.lng_index = index
		JsonData.write_json_data()
		restart_app()

	def copy_zip_cmd(self):

		def fin():
			JsonData.lng_index = Lng.CURRENT_LNG_INDEX
			JsonData.write_json_data()
			restart_app()

		self.copy_task = ZipMiuzExtractor()
		self.copy_task.sigs.finished.connect(fin)
		self.hide()
		UThreadPool.init()
		UThreadPool.start(self.copy_task)

	def after_save(self):
		restart_app()
		return super().after_save()

	def keyPressEvent(self, a0):
		if a0.key() == Qt.Key.Key_Escape:
			a0.ignore()
		elif a0.key() == Qt.Key.Key_Q and a0.modifiers() & Qt.KeyboardModifier.ControlModifier:
			os._exit(1)
