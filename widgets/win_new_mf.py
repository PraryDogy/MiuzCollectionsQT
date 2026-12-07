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
from system.runnable import CatalogImporter, URunnable, UThreadPool

from ._base_widgets import (AllertWin, ArrowActionWidget, ConfirmWin,
                            DarkGroupBox, LightGroupBox, MfPathWidget,
                            SaveChangesWidget, TitleWidget, TransparentLabel,
                            TransparentWidget, ULineEdit, UMainWindow, UMenu,
                            UPushButton)


def restart_app():
	os.execl(sys.executable, sys.executable, *sys.argv)
	QApplication.exit(0)


class ProgressAllertWin(AllertWin):
	"""Информационное окно без кнопок: закрывается программно по завершении работы."""

	def closeEvent(self, event):
		event.ignore()

	def _add_buttons(self):
		# кнопку не добавляем: окно закроется само
		pass

	def keyPressEvent(self, event):
		# Esc не закрывает окно во время работы, отмена не предусмотрена
		if event.key() == Qt.Key.Key_Escape:
			return
		super().keyPressEvent(event)


class MfAliasWidget(LightGroupBox):
	changed = pyqtSignal()
	auto_name_clicked = pyqtSignal()

	VALIDATE_DELAY_MS = 500
	MINIM = 3
	MAXIM = 30

	def __init__(self):
		super().__init__()
		self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)

		self.name_is_valid: bool = False

		v_layout = QVBoxLayout(self)
		v_layout.setContentsMargins(10, 5, 10, 5)
		v_layout.setSpacing(5)

		title = TitleWidget(
			Lng.catalog_name,
			# Lng.folder_name_full.format(minim=self.MINIM, maxim=self.MAXIM),
			title_svg=Static.COLOR_ICONS / "info.svg",
			sep=False
		)
		# title.v_lay.setSpacing(5)
		title.set_margins(0, 0, 0, 0)
		v_layout.addWidget(title)


		autoname_button = UPushButton(Lng.auto_name)
		autoname_button.setIcon(QIcon(str(gray("wand.svg"))))
		autoname_button.clicked.connect(self.auto_name_clicked.emit)
		title.add_title_button(autoname_button)

		v_layout.addSpacing(2)

		self.line_edit = ULineEdit()
		self.line_edit.setPlaceholderText(Lng.folder_name_full.format(minim=self.MINIM, maxim=self.MAXIM))
		# self.line_edit.setPlaceholderText(Lng.alias_immutable)
		self.line_edit.textChanged.connect(self._on_text_changed)
		v_layout.addWidget(self.line_edit)

		# таймер отложенной проверки: перезапускается при каждом изменении текста
		self.validate_timer = QTimer(self)
		self.validate_timer.setSingleShot(True)
		self.validate_timer.timeout.connect(self._check_and_show)

		checker_wrapper = TransparentWidget()
		checker_lay = QHBoxLayout(checker_wrapper)
		checker_lay.setContentsMargins(0, 0, 0, 0)
		checker_lay.setSpacing(5)

		self.checker_svg = QSvgWidget()
		self.checker_svg.setFixedSize(13, 13)
		checker_lay.addWidget(self.checker_svg)

		self.checker_text = TransparentLabel("")
		self.checker_text.set_elide(True, ignore_width=False)
		checker_lay.addWidget(self.checker_text)
		checker_lay.addStretch()
		v_layout.addWidget(checker_wrapper)

		self._show_state(None)

	# --- Отложенная проверка при вводе ---

	def set_mf_name(self, text: str):
		self.line_edit.setText(text)

	def _on_text_changed(self, _text: str):
		self.changed.emit()
		self.validate_timer.start(self.VALIDATE_DELAY_MS)

	def _check_and_show(self):
		self._show_state(self._get_error(self.line_edit.text()))

	def _show_state(self, error_text: str | None):
		text = self.line_edit.text()

		# единая точка обновления флага: читается при сохранении
		self.name_is_valid = bool(text) and error_text is None

		if not text:
			self.checker_svg.load(str(Static.COLOR_ICONS / "yellow_warning.svg"))
			self.checker_text.setText(Lng.enter_alias_warning)
		elif error_text:
			self.checker_svg.load(str(Static.COLOR_ICONS / "yellow_warning.svg"))
			self.checker_text.setText(error_text)
		else:
			self.checker_svg.load(str(Static.COLOR_ICONS / "green_checkmark.svg"))
			self.checker_text.setText(Lng.alias_ok)

	# --- Правила проверки (одно место для ввода и для сохранения) ---

	def _get_error(self, mf_alias: str) -> str | None:
		if not mf_alias:
			return Lng.enter_alias_warning
		if len(mf_alias) < self.MINIM or len(mf_alias) > self.MAXIM:
			return Lng.string_limit.format(minim=self.MINIM, maxim=self.MAXIM)
		# if not self.PATTERN.fullmatch(mf_alias):
			# return Lng.valid_message
		if any(i.mf_alias.lower() == mf_alias.lower() for i in Mf.items):
			return Lng.alias_taken
		return None

	def validate_and_show_win(self):
		mf_alias = self.line_edit.text()
		error_text = self._get_error(mf_alias)
		# при сохранении проверка срабатывает сразу, без ожидания таймера
		self.validate_timer.stop()
		self._show_state(error_text)
		if error_text:
			self.allert = AllertWin(error_text, "blue", "yellow")
			self.allert.center_to_parent(self.window())
			self.allert.show()
			return None
		return mf_alias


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

		self.progress_win = ProgressAllertWin("Распаковка каталога…", "regular", "blue")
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

	def _on_import_error(self, text: str):
		self.import_result = ("error", text)
		self._try_show_result()

	def _try_show_result(self):
		# результат показываем, когда прошла секунда и задача завершилась
		if not (self.min_time_passed and self.import_result):
			return

		if self.progress_win is not None:
			self.progress_win.deleteLater()
			self.progress_win = None

		kind, value = self.import_result
		if kind == "ok":
			self._show_done(value)
		else:
			self._show_error(value)

	def _show_done(self, mf: Mf):
		self.confirm = ConfirmWin(Lng.done, "blue", "green")
		self.confirm.ok_clicked.connect(lambda: self._finish_import(mf))
		self.confirm.center_to_parent(self)
		self.confirm.show()

	def _show_error(self, text: str):
		self.allert = AllertWin(text, "regular", "red")
		self.allert.center_to_parent(self)
		self.allert.show()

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


class ZipTask(URunnable):

	class Sigs(QObject):
		error = pyqtSignal()
		finished = pyqtSignal()

	def __init__(self):
		super().__init__()
		self.sigs = self.Sigs()

	def task(self):
		shutil.rmtree(Static.APP_DATA_DIR, ignore_errors=True)
		try:
			Static.APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
			dest = Path(shutil.copy(Static.MIUZ_ZIP, Static.APP_DATA_DIR))
			with ZipFile(dest, "r") as zip_ref:
				zip_ref.extractall(Static.APP_DATA_DIR)
			dest.unlink(missing_ok=True)
		except Exception as e:
			print(f"ZipTask critical error: {e}")
			self.sigs.error.emit()
			return
		self.sigs.finished.emit()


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

		self.copy_task = ZipTask()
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
