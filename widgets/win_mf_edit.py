import json
import os
import sys
from pathlib import Path

from PyQt6.QtCore import QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QIcon
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (QFileDialog, QHBoxLayout,
							 QSizePolicy, QVBoxLayout)
from system.database import Dbase
from cfg import JsonData, Static
from system.icon_cache import gray
from system.items import Mf
from system.lang import Lng
from system.qrunnable import (CatalogImporter, CatalogPreparer, ImportSession,
							 MfRenamer, UThreadPool)

from ._base_widgets import (AllertWin, ConfirmWin, DarkGroupBox, LightGroupBox,
							MfPathWidget, PleaseWaitWin, SaveChangesWidget,
							TitleWidget, TransparentLabel, TransparentWidget,
							ULineEdit, UMainWindow, UMenu, UPushButton, AutoUpdateMf)

def restart_app():
	# os.execl заменяет процесс, дальше код не выполняется
	os.execl(sys.executable, sys.executable, *sys.argv)


class MfAliasWidget(LightGroupBox):
	changed = pyqtSignal()
	auto_name_clicked = pyqtSignal()

	MAX_SUGGEST = 1000
	VALIDATE_DELAY_MS = 500
	MINIM = 3
	MAXIM = 30

	def __init__(self, exclude: Mf | None = None):
		super().__init__()
		self.exclude = exclude
		self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)

		self.name_is_valid: bool = False

		v_layout = QVBoxLayout(self)
		v_layout.setContentsMargins(10, 5, 10, 5)
		v_layout.setSpacing(5)

		title = TitleWidget(
			Lng.name,
			title_svg=str(Static.COLOR_ICONS / "info.svg"),
			sep=False
		)
		title.set_margins(0, 0, 0, 0)
		v_layout.addWidget(title)

		autoname_button = UPushButton(Lng.suggest_free_name)
		autoname_button.setIcon(QIcon(str(gray("wand.svg"))))
		autoname_button.clicked.connect(self._on_autoname_clicked)
		title.add_title_button(autoname_button)

		v_layout.addSpacing(2)

		self.line_edit = ULineEdit()
		self.line_edit.setPlaceholderText(Lng.folder_name_full.format(minim=self.MINIM, maxim=self.MAXIM))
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

	def _on_autoname_clicked(self):
		self.set_mf_name(self.suggest_free_name())

	def suggest_free_name(self) -> str:
		base = self.line_edit.text().strip() or Lng.catalog

		for n in range(2, self.MAX_SUGGEST + 1):
			suffix = f" {n}"
			# основа обрезается так, чтобы имя с суффиксом уложилось в MAXIM
			stem = base[:self.MAXIM - len(suffix)].rstrip()
			candidate = f"{stem}{suffix}"
			if self._get_error(candidate) is None:
				return candidate

		# все варианты заняты: возвращаем основу, проверка покажет ошибку
		return base[:self.MAXIM]

	def set_mf_name(self, text: str):
		self.line_edit.setText(text)
		# setText запускает таймер через _on_text_changed, поэтому останавливаем его после
		self.validate_timer.stop()
		self._show_state(self._get_error(text))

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
			self.checker_text.setText(Lng.please_enter_name)
		elif error_text:
			self.checker_svg.load(str(Static.COLOR_ICONS / "yellow_warning.svg"))
			self.checker_text.setText(error_text)
		else:
			self.checker_svg.load(str(Static.COLOR_ICONS / "green_checkmark.svg"))
			self.checker_text.setText(Lng.name_is_free)

	# --- Правила проверки (одно место для ввода и для сохранения) ---

	def _get_error(self, mf_alias: str) -> str | None:
		if not mf_alias:
			return Lng.please_enter_name
		if len(mf_alias) < self.MINIM or len(mf_alias) > self.MAXIM:
			return Lng.string_limit.format(minim=self.MINIM, maxim=self.MAXIM)
		if Mf.is_alias_taken(mf_alias, exclude=self.exclude):
			return Lng.name_is_taken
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


class ImportAliasWin(UMainWindow):
	"""Окно выбора имени, если импортируемый alias уже занят."""
	confirmed = pyqtSignal(str)   # выбранное имя
	cancelled = pyqtSignal()      # окно закрыто без выбора

	def __init__(self, taken_alias: str):
		super().__init__()
		self.taken_alias = taken_alias
		self._accepted = False
		self.allert = None

		self.setWindowTitle(Lng.new_catalog)
		self.set_always_on_top()
		self.set_close_only()
		self.setFixedWidth(410)

		group = DarkGroupBox()
		self.central_layout.addWidget(group)
		group_lay = QVBoxLayout(group)
		group_lay.setContentsMargins(5, 5, 5, 5)
		group_lay.setSpacing(10)

		title = TitleWidget(
			title=Lng.name_is_taken,
			descr=Lng.alias_taken_long.format(mf_alias=taken_alias),
			sep=False
		)
		title.set_margins(2, 0, 2, 0)
		group_lay.addWidget(title)

		self.mf_alias_widget = MfAliasWidget()
		self.mf_alias_widget.auto_name_clicked.connect(self.autoname_cmd)
		self.mf_alias_widget.set_mf_name(self._suggest_name())
		group_lay.addWidget(self.mf_alias_widget)

		footer = SaveChangesWidget()
		footer.save_clicked.connect(self.save_cmd)
		footer.cancel_clicked.connect(self.close)
		footer.attention_icon.text_widget.deleteLater()
		self.central_layout.addWidget(footer)

		self.set_fixed_height_wraps()

	def _suggest_name(self) -> str:
		n = 2
		while Mf.is_alias_taken(f"{self.taken_alias} {n}"):
			n += 1
		return f"{self.taken_alias} {n}"

	def autoname_cmd(self):
		self.mf_alias_widget.set_mf_name(self._suggest_name())

	def save_cmd(self):
		# validate_and_show_win уже проверяет занятость имени
		name = self.mf_alias_widget.validate_and_show_win()
		if not name:
			return
		name = name.replace("\n", " ").strip()

		self._accepted = True
		self.confirmed.emit(name)
		self.close()

	def closeEvent(self, a0):
		if not self._accepted:
			self.cancelled.emit()
		super().closeEvent(a0)
		self.deleteLater()

	def keyPressEvent(self, a0):
		if a0.key() == Qt.Key.Key_Escape:
			self.close()
			return
		return super().keyPressEvent(a0)


class NewMfWin(UMainWindow):
	closed = pyqtSignal()
	created = pyqtSignal(object)   # Mf, уже добавлен в Mf.items и записан в JSON

	def __init__(self, mf_path: str = None):
		super().__init__()
		self.setWindowTitle(Lng.new_catalog)
		self.set_always_on_top()
		self.set_close_only()
		self.setFixedWidth(450)
		self.setAcceptDrops(True)

		self.has_unsaved = False
		self.discard_win = None
		self.progress_win = None
		self.preparer = None
		self.importer = None
		self.session: ImportSession | None = None
		self.alias_win = None
		self.done_win = None
		self.confirm = None
		self.allert = None
		self.imported_mf: Mf | None = None
		self.min_time_passed = False
		self.import_result = None
		self._progress_id = 0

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

		title = TitleWidget(title=Lng.new_catalog, sep=False)
		title.set_margins(2, 0, 2, 0)
		self.main_title_lay.addWidget(title)

		self.mf_alias_widget = MfAliasWidget()
		self.mf_alias_widget.auto_name_clicked.connect(self.autoname_cmd)
		self.mf_alias_widget.changed.connect(self._on_alias_changed)
		self.group_lay.addWidget(self.mf_alias_widget)

		self.mf_path_widget = MfPathWidget(mf=None)
		self.mf_path_widget.changed.connect(self._on_path_changed)
		self.group_lay.addWidget(self.mf_path_widget)

		self.auto_update_widget = AutoUpdateMf(mf=None, initial=False)
		self.group_lay.addWidget(self.auto_update_widget)

		self.save_changes_wid = SaveChangesWidget()
		self.save_changes_wid.save_clicked.connect(self.save_changes)
		self.save_changes_wid.cancel_clicked.connect(self._try_close)
		self.save_changes_wid.attention_icon.text_widget.deleteLater()
		self.central_layout.addWidget(self.save_changes_wid)

		find_catalog = UPushButton(Lng.import_)
		find_catalog.setIcon(QIcon(str(gray("magnifier.svg"))))
		find_catalog.clicked.connect(self.import_cmd)
		self.save_changes_wid.add_left_button(find_catalog)

		if mf_path:
			self.mf_path_widget.set_path(mf_path)

		self.set_fixed_height_wraps()

	# --- имя и поля ---

	def autoname_cmd(self):
		if self.mf_path_widget.draft_mf_path:
			base = os.path.basename(self.mf_path_widget.draft_mf_path)
		else:
			base = Lng.catalog
		name, n = base, 1
		while Mf.is_alias_taken(name):
			name = f"{base} {n}"
			n += 1
		self.mf_alias_widget.set_mf_name(name)

	def _has_any_data(self) -> bool:
		return bool(self.mf_alias_widget.line_edit.text() or self.mf_path_widget.draft_mf_path)

	def _on_alias_changed(self):
		# имя меняет только пользователь: ничего не подставляем, только обновляем флаг
		self.has_unsaved = self._has_any_data()

	def _on_path_changed(self):
		# подставляем имя папки только если путь выбран, а поле имени пустое
		if not self.mf_alias_widget.line_edit.text() and self.mf_path_widget.draft_mf_path:
			basename = os.path.basename(self.mf_path_widget.draft_mf_path)
			self.mf_alias_widget.line_edit.setText(basename)
		self.has_unsaved = self._has_any_data()

	# --- импорт: выбор архива, подготовка, имя, слияние ---

	def import_cmd(self):
		zip_path, _ = QFileDialog.getOpenFileName(
			self,
			Lng.import_catalog,
			os.path.expanduser("~/Downloads"),
			"ZIP (*.zip)",
		)
		if not zip_path:
			return

		self.session = None
		self._start_progress()

		self.preparer = CatalogPreparer(Path(zip_path))
		self.preparer.sigs.progress_.connect(self._on_import_progress)
		self.preparer.sigs.prepared.connect(self._on_prepared)
		self.preparer.sigs.error_.connect(self._on_import_error)
		Dbase.init()
		UThreadPool.init()
		UThreadPool.start(self.preparer)

	def _import_text(self, pct: int) -> str:
		return f"{Lng.please_wait}\n{Lng.import_progress} {pct}%"

	def _start_progress(self):
		# предыдущее окно ожидания не должно оставаться на экране
		self._close_progress()
		self._progress_id += 1
		pid = self._progress_id

		self.progress_win = PleaseWaitWin(self._import_text(0))
		self.progress_win.center_to_parent(self)
		self.progress_win.show()

		self.min_time_passed = False
		self.import_result = None
		QTimer.singleShot(1000, lambda: self._on_min_time_passed(pid))

	def _on_import_progress(self, pct: int):
		if self.progress_win is not None:
			self.progress_win.set_text(self._import_text(pct))

	def _close_progress(self):
		if self.progress_win is not None:
			self.progress_win.close_now()
			self.progress_win = None

	def _on_min_time_passed(self, pid: int):
		# таймер от предыдущего окна ожидания не должен относиться к новому
		if pid != self._progress_id:
			return
		self.min_time_passed = True
		self._try_show_result()

	def _on_prepared(self, session: ImportSession):
		self.session = session
		if not Mf.is_alias_taken(session.alias):
			self._start_merge(session.alias)
			return

		# имя занято: окно ожидания убираем и спрашиваем новое имя
		self._close_progress()
		self.alias_win = ImportAliasWin(session.alias)
		self.alias_win.confirmed.connect(self._start_merge)
		self.alias_win.cancelled.connect(self._cancel_import)
		self.alias_win.center_to_parent(self)
		self.alias_win.show()

	def _start_merge(self, alias: str):
		if self.progress_win is None:
			self._start_progress()

		self.importer = CatalogImporter(self.session, alias)
		self.importer.sigs.progress_.connect(self._on_import_progress)
		self.importer.sigs.finished_.connect(self._on_import_finished)
		self.importer.sigs.error_.connect(self._on_import_error)
		UThreadPool.start(self.importer)

	def _cancel_import(self):
		self._close_progress()
		if self.session is not None:
			self.session.cleanup()
			self.session = None

	def _on_import_finished(self, mf: Mf):
		self.import_result = ("ok", mf)
		self._try_show_result()

	def _on_import_error(self):
		self.import_result = ("error", None)
		self._try_show_result()

	def _try_show_result(self):
		if not (self.min_time_passed and self.import_result):
			return

		self._close_progress()

		kind, value = self.import_result
		if kind == "ok":
			self._show_done(value)
		else:
			self._show_error()

	def _show_error(self):
		self.allert = AllertWin(Lng.import_error, "blue", "red")
		self.allert.confirm_btn.setText(Lng.close)
		self.allert.center_to_parent(self)
		self.allert.show()

	def _show_done(self, mf: Mf):
		# Mf ещё не добавлен в список: добавление и закрытие выполняются после подтверждения
		self.imported_mf = mf
		self.done_win = AllertWin(Lng.done, "blue", "green")
		self.done_win.confirm_btn.setText(Lng.close)
		self.done_win.ok_clicked.connect(self._finish_import)
		self.done_win.center_to_parent(self)
		self.done_win.show()

	def _finish_import(self):
		# Mf добавляется в список и записывается здесь, в GUI-потоке
		mf = self.imported_mf
		if mf is None:
			return
		if Mf.is_alias_taken(mf.mf_alias):
			# имя могло быть занято, пока шло подтверждение: не добавляем молча
			self._show_error()
			return

		Mf.items.append(mf)
		Mf.write_json_data()
		self.has_unsaved = False
		self.created.emit(mf)
		self.closed.emit()
		self.deleteLater()
		self.after_save()

	# --- создание каталога вручную ---

	def save_changes(self):
		# validate_and_show_win проверяет имя, включая занятость
		mf_alias = self.mf_alias_widget.validate_and_show_win()
		if not mf_alias:
			return

		mf_path = self.mf_path_widget.validate_and_show_win()
		if not mf_path:
			return

		alias = mf_alias.replace("\n", " ").strip()
		auto_update = self.auto_update_widget.value()

		def fin():
			mf = Mf(
				mf_alias=alias,
				mf_paths=[mf_path],
				mf_stop_list=[],
				auto_update=auto_update,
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

	def after_save(self):
		pass

	# --- закрытие с проверкой несохранённых изменений ---

	def _try_close(self):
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
		self.discard_win = self.confirm
		self.confirm.center_to_parent(self)
		self.confirm.show()

	def _on_discard_confirmed(self):
		self.has_unsaved = False
		self.close()

	def closeEvent(self, a0):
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

	def dragEnterEvent(self, a0):
		# приём перетаскивания такой же, как на MfPathWidget
		self.mf_path_widget.dragEnterEvent(a0)

	def dropEvent(self, a0):
		# обработка такая же, как на MfPathWidget
		self.mf_path_widget.dropEvent(a0)


class EditMfAliasWin(UMainWindow):
	saved = pyqtSignal(str)

	def __init__(self, mf: Mf):
		super().__init__()
		self.mf = mf
		self.original_alias = mf.mf_alias.strip()
		self.has_unsaved = False
		self.discard_win = None
		self.confirm = None
		self.allert = None
		self.progress_win = None
		self.job = None
		self.done_win = None
		self._pending_alias = ""
		self._busy = False
		self._min_time_passed = False
		self._job_result = None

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
			title=Lng.new_name_catalog,
			descr=Lng.new_name_catalog_descr,
			sep=False
		)
		title.set_margins(2, 0, 2, 0)
		main_title_lay.addWidget(title)

		self.mf_alias_widget = MfAliasWidget(exclude=mf)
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

	def autoname_cmd(self):
		base = Lng.catalog
		name, n = base, 1
		# проверка без учёта регистра, как и в валидации
		while Mf.is_alias_taken(name, exclude=self.mf):
			name = f"{base} {n}"
			n += 1
		self.mf_alias_widget.set_mf_name(name)

	def _on_changed(self):
		current = self.mf_alias_widget.line_edit.text().strip()
		self.has_unsaved = current != self.original_alias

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

		self.confirm = ConfirmWin(Lng.rename_catalog_confirm, "blue", "blue")
		self.confirm.ok_clicked.connect(lambda: self._start_rename(new_alias))
		self.confirm.center_to_parent(self)
		self.confirm.show()

	def _rename_text(self, pct: int) -> str:
		return f"{Lng.please_wait}\n{Lng.renaming_catalog} {pct}%"

	def _start_rename(self, new_alias: str):
		self._pending_alias = new_alias
		self._busy = True
		self._min_time_passed = False
		self._job_result = None

		self.progress_win = PleaseWaitWin(self._rename_text(0))
		self.progress_win.center_to_parent(self)
		self.progress_win.show()

		QTimer.singleShot(1000, self._on_min_time_passed)

		self.job = MfRenamer(self.original_alias, new_alias)
		self.job.signals.progress_.connect(self._on_rename_progress)
		self.job.signals.finished.connect(self._on_rename_finished)
		UThreadPool.start(self.job)

	def _on_rename_progress(self, pct: int):
		if self.progress_win is not None:
			self.progress_win.set_text(self._rename_text(pct))

	def _on_min_time_passed(self):
		self._min_time_passed = True
		self._try_finish_rename()

	def _on_rename_finished(self, ok: bool, msg: str):
		self._job_result = (ok, msg)
		self._try_finish_rename()

	def _try_finish_rename(self):
		if not (self._min_time_passed and self._job_result):
			return

		ok, msg = self._job_result
		self._busy = False

		if self.progress_win is not None:
			self.progress_win.close_now()
			self.progress_win = None

		if not ok:
			self._show_error(msg)
			return

		self._show_done()

	def _show_done(self):
		self.done_win = AllertWin(Lng.done, "blue", "green")
		self.done_win.confirm_btn.setText(Lng.close)
		self.done_win.ok_clicked.connect(self._on_done_closed)
		self.done_win.center_to_parent(self)
		self.done_win.show()

	def _on_done_closed(self):
		# Mf обновляется здесь, в GUI-потоке, после подтверждения
		self.mf.mf_alias = self._pending_alias
		Mf.write_json_data()
		self.original_alias = self._pending_alias
		self.has_unsaved = False
		self.saved.emit(self._pending_alias)
		self.close()

	def _show_error(self, msg: str):
		self.allert = AllertWin(Lng.rename_error, "blue", "red")
		self.allert.confirm_btn.setText(Lng.close)
		self.allert.center_to_parent(self)
		self.allert.show()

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
		self.discard_win = self.confirm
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
		self.deleteLater()

	def mouseReleaseEvent(self, a0):
		self.setFocus()
		return super().mouseReleaseEvent(a0)

	def keyPressEvent(self, a0):
		if a0.key() == Qt.Key.Key_Escape:
			self._try_close()
			return
		return super().keyPressEvent(a0)


class FirstLoadWin(NewMfWin):
	TEMP_FILE = Static.APP_DATA_DIR / "temp_new_mf.json"

	def __init__(self, mf_path=None):
		saved = self._read_temp()
		super().__init__(saved.get("mf_path") or mf_path)

		self.setWindowTitle(Static.APP_NAME)

		if saved.get("mf_alias"):
			self.mf_alias_widget.line_edit.setText(saved["mf_alias"])
			self.has_unsaved = True

		self.rus_icon = QIcon(str(Static.COLOR_ICONS / "rus_flag_offset.svg"))
		self.eng_icon = QIcon(str(Static.COLOR_ICONS / "eng_flag_offset.svg"))

		icon = self.rus_icon if Lng.CURRENT_LNG_INDEX == 0 else self.eng_icon

		self.lng_menu = UMenu()

		self.rus_action = QAction(Lng.lng_menu_rus, self.lng_menu)
		self.rus_action.setIcon(self.rus_icon)
		self.rus_action.setIconVisibleInMenu(True)
		self.rus_action.triggered.connect(lambda: self.change_lang_cmd(0))
		self.lng_menu.addAction(self.rus_action)

		self.eng_action = QAction(Lng.lng_menu_eng, self.lng_menu)
		self.eng_action.setIcon(self.eng_icon)
		self.eng_action.setIconVisibleInMenu(True)
		self.eng_action.triggered.connect(lambda: self.change_lang_cmd(1))
		self.lng_menu.addAction(self.eng_action)

		self.lng_button = UPushButton("")
		self.lng_button.setMenu(self.lng_menu)
		self.lng_button.setIcon(icon)
		self.lng_button.setIconSize(QSize(18, 18))
		self.lng_button.adjustSize()
		self.lng_button.setFixedWidth(self.lng_button.width() + 10)
		self.main_title_lay.addWidget(self.lng_button)

		self.setFixedWidth(500)
		self.set_fixed_height_wraps()
		self.setFixedHeight(self.height() + 5)

	@classmethod
	def _read_temp(cls) -> dict:
		try:
			data = json.loads(cls.TEMP_FILE.read_text(encoding="utf-8"))
		except (OSError, ValueError):
			data = {}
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
		self.temp_save()
		JsonData.lng_index = index
		JsonData.write_json_data()
		restart_app()

	def after_save(self):
		# restart_app заменяет процесс, поэтому дальше код не выполняется
		restart_app()

	def keyPressEvent(self, a0):
		if a0.key() == Qt.Key.Key_Escape:
			a0.ignore()
		elif a0.key() == Qt.Key.Key_Q and a0.modifiers() & Qt.KeyboardModifier.ControlModifier:
			os._exit(1)