import functools
import os
import subprocess

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QCloseEvent, QGuiApplication, QKeyEvent
from PyQt6.QtWidgets import QSizePolicy, QSplitter, QVBoxLayout

from cfg import Dynamic, JsonData, Static
from system.image_reader import ImageReader
from system.items import DataItem, Filters, Mf, RootProbe
from system.lang import Lng
from system.multiprocess import FilesRemover, ProcessWorker, UpdateThumb
from system.qrunnable import (MfRelinker, NewThumbnailsLoader, SetFav,
                             UThreadPool, Utils)
from system.scaner import (BaseScaner, DirsReady, ForcedScaner,
                           PathCheckPassed, PathMismatch, PathRelinked,
                           ScanerWorker, ScanProgress, ScanUnavailable,
                           ThumbsAdded, ThumbsRemoved)
from .list_widget import ListWidget

from ._base_widgets import (AllertWin, ConfirmWin, DarkGroupBox, MfPathWidget,
                            UMainWindow)
from .bar_bottom import BarBottom
from .bar_macos import BarMacos
from .bar_top import BarTop
from .grid import Grid, GridStandart
from .menu_left import MenuLeft
from .win_copy_files import WinCopyFiles
from .win_filters import WinFilters
from .win_image_view import ImgViewItem, WinImageView
from .win_img_search import WinImgSearch
from .win_info import WinInfo
from .win_not_found import NotFoundWin
from .win_servers import ServersWin
from .win_settings import NewMfWin, WinSettings
from .win_smb import WinSmb
from .win_super_warn import SuperWarnWin
from .win_upload import UploadWin

# =============================================================================
# БИЗНЕС-ЛОГИКА (без зависимостей от виджетов Qt)
# =============================================================================

SUPPORTED_EXT_LOWER = tuple(ext.lower() for ext in ImageReader.ext_all)
AUTO_RELOAD_MS = 800   # сканер шлёт пакеты подряд: одна перерисовка на серию


def destination_dir(mf_current_path: str, current_dir: str) -> str:
	"""Каталог, куда вставляются файлы из буфера."""
	return os.path.join(mf_current_path, current_dir.strip(os.sep))


def dirs_to_rescan(abs_paths) -> set[str]:
	"""Каталоги, которые нужно пересканировать после изменения файлов."""
	return {os.path.dirname(p) for p in abs_paths}


def filter_supported(paths) -> list[str]:
	"""Оставляет файлы с поддерживаемыми расширениями (без учёта регистра)."""
	return [p for p in paths if p.lower().endswith(SUPPORTED_EXT_LOWER)]


def view_selection(selected: list, all_items: list) -> tuple[list, bool]:
	"""Что листать в просмотрщике: одиночный выбор -> вся сетка, иначе только выбранное.
	Возвращает (элементы, is_selection). selected должен быть не пуст."""
	if len(selected) == 1:
		return all_items, False
	return selected, True


def next_size_index(current: int, sizes_count: int, step: int) -> int:
	"""Новый индекс размера миниатюр с ограничением по краям. step: +1 или -1."""
	return max(0, min(current + step, sizes_count - 1))


def find_mf(alias: str) -> Mf | None:
	"""Каталог по алиасу из общего списка."""
	return next((i for i in Mf.items if i.mf_alias == alias), None)


def is_in_view(current_dir: str, dirs: frozenset[str], show_subfolders: bool) -> bool:
	"""Попадают ли изменённые папки в текущий вид сетки.

	- в корне каталога видны все файлы, кроме случая «без подпапок»;
	- иначе учитываются папка текущего вида и (если показываем подпапки) её поддерево.
	Сравнение по пути с разделителем, чтобы /photo не совпадал с /photo2.
	"""
	current = current_dir.rstrip(os.sep) or os.sep
	if current == os.sep and show_subfolders:
		return True
	for d in dirs:
		d = d.rstrip(os.sep) or os.sep
		if d == current:
			return True
		if show_subfolders and d.startswith(current + os.sep):
			return True
	return False


class ForcedDirsRegistry:
	"""
	Папки, которые нужно пересканировать точечно, сгруппированные по каталогу.
	Каталог сохраняется вместе с папками, поэтому переключение Mf после
	вставки не перенаправит сканирование в другой каталог.
	"""

	def __init__(self):
		self._by_alias: dict[str, tuple[Mf, set[str]]] = {}

	def add(self, mf: Mf, *dirs: str) -> None:
		_, current = self._by_alias.setdefault(mf.mf_alias, (mf, set()))
		current.update(dirs)

	def take_next(self) -> tuple[Mf, list[str]] | None:
		"""Забирает папки одного каталога и удаляет их из реестра. None, если пусто."""
		if not self._by_alias:
			return None
		alias = next(iter(self._by_alias))
		mf, dirs = self._by_alias.pop(alias)
		return mf, sorted(dirs)

	def __bool__(self) -> bool:
		return bool(self._by_alias)


# =============================================================================
# UI
# =============================================================================


class WinMain(UMainWindow):
	hh = 800
	ww = 0

	def __init__(self, argv: list):
		super().__init__()
		# отступы от окна слева справа, кроме заголовка окна
		self.setMinimumWidth(750)
		self.setMenuBar(BarMacos())
		m = self.central_layout.contentsMargins()
		self.central_layout.setContentsMargins(m.left(), m.top(), m.right(), 0)

		self.ww = 1240 if JsonData.square_thumbs else 1160
		self._relink_tasks: set = set()
		self._thumb_tasks: set = set()
		self._pending_alias: str | None = None      # каталог, для которого копятся пути
		self._pending_paths: set[str] = set()       # rel_path, ждут пакетной вставки
		self._thumbs_flush_timer = QTimer(self)
		self._thumbs_flush_timer.setSingleShot(True)
		self._thumbs_flush_timer.setInterval(AUTO_RELOAD_MS)
		self._thumbs_flush_timer.timeout.connect(self._flush_new_thumbs)
		self.forced_scaner_dirs = ForcedDirsRegistry()
		self.go_to_url: str | None = None
		self.files_to_copy = set()
		self.stop_scaner = True
		self.stop_list_changed = False
		self.win_smb = None
		self._not_found_words: list[str] = []

		# состояние для восстановления сетки после авто-обновления
		self._pending_selection: list[str] | None = None
		self._pending_scroll = 0

		self._unavailable_aliases: set[str] = set()
		self.is_upload = False

		self.bar_top = BarTop()
		# отступ справа в заголовке окна
		self.bar_top.grid.setContentsMargins(0, 0, 10, 0)
		self.set_titlebar_widget(self.bar_top)
		self.set_titlebar_height(self.bar_top.height() + 8)

		self.bar_top.open_settings_win.connect(
			lambda: self.open_settings_win()
		)
		self.bar_top.open_img_search_win.connect(
			lambda: self.open_img_search_win()
		)
		self.bar_top.start_text_search.connect(
			lambda: self.base_search_start()
		)
		self.bar_top.mf_new.connect(
			lambda: self.open_new_mf_win()
		)
		self.bar_top.mf_open.connect(
			lambda mf: self.on_mf_clicked(mf)
		)
		self.bar_top.mf_edit.connect(
			lambda mf: self.on_mf_edit(mf)
		)
		self.bar_top.connection_restored.connect(
			lambda: self._replace_unavailable(())
		)
		self.bar_top.open_smb_win.connect(
			lambda args: self.open_win_smb(mf=args[0], dialog=True, callback=args[1])
		)
		self._render_connection_state()

		# Создаем QSplitter
		self.splitter = QSplitter(Qt.Orientation.Horizontal)
		self.splitter.setHandleWidth(15)
		self.splitter.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
		self.central_layout.addWidget(self.splitter)

		self.left_menu = MenuLeft()
		self.left_menu.reveal.connect(
			lambda abs_paths: self.reveal_in_finder(abs_paths)
		)
		self.left_menu.on_tree_clicked.connect(
			lambda data: self.on_tree_clicked(data)
		)
		self.left_menu.on_hide_digits_clicked.connect(
			lambda: self.on_hide_digits_clicked()
		)
		self.left_menu.copy_path.connect(
			lambda abs_paths: self.copy_path(abs_paths)
		)
		self.left_menu.removed_from_stop_list.connect(
			lambda: self.stop_list_changed_cmd()
		)
		self.left_menu.added_to_stop_list.connect(
			lambda: self.stop_list_changed_cmd()
		)
		self.splitter.addWidget(self.left_menu)

		right_wid = DarkGroupBox()
		self.right_wid = right_wid
		self.splitter.addWidget(right_wid)
		self.right_layout = QVBoxLayout(right_wid)
		self.right_layout.setContentsMargins(0, 0, 0, 0)
		self.right_layout.setSpacing(0)

		self.grid = Grid()
		self.load_st_grid()

		self.splitter.setStretchFactor(0, 0)
		self.splitter.setStretchFactor(1, 1)
		self.resize(self.ww, self.hh)

		# левый и правый маргин для красивого отступа
		self.bar_bottom = BarBottom()
		self.bar_bottom.resize_thumbnails.connect(
			lambda: self.grid.resize_thumbnails()
		)
		self.central_layout.addWidget(self.bar_bottom)

		if "noscan" not in argv:
			self.start_scaner_task()
		else:
			print("СКАНЕР ВЫКЛЮЧЕН")
			self.bar_bottom.progress_widget.reset()
			self.bar_bottom.progress_widget.setText("СКАНЕР ВЫКЛЮЧЕН")

		self.left_menu.init_ui()
		self.path_bar_update(Mf.current_mf.mf_path)

	@staticmethod
	def with_conn(fn: callable):
		@functools.wraps(fn)
		def wrapper(self: "WinMain", *args):
			mf = Mf.current_mf
			available = RootProbe.is_available(mf.mf_path)
			self._set_unavailable(mf.mf_alias, not available)
			if not available:
				self.open_win_smb(mf)
				return None
			return fn(self, *args)
		return wrapper

	# -------------------------------------------------------------------------
	# Изменения миниатюр от сканера: авто-обновление сетки
	# -------------------------------------------------------------------------

	def _render_connection_state(self):
		"""Единственное место, которое управляет кнопкой предупреждения."""
		# сначала отбрасываем каталоги, которые уже доступны: набор мог устареть
		self._unavailable_aliases = {
			alias for alias in self._unavailable_aliases
			if (mf := find_mf(alias)) is not None and not RootProbe.is_available(mf.mf_path)
		}
		visible = bool(self._unavailable_aliases)
		self.bar_top.no_connection_btn.setVisible(visible)
		self.bar_top.no_connection_btn.setToolTip(", ".join(sorted(self._unavailable_aliases)))

		# print(visible, self._unavailable_aliases)

	def _replace_unavailable(self, aliases):
		"""Полная картина от сканера: заменяет состояние целиком."""
		self._unavailable_aliases = set(aliases)
		self._render_connection_state()

	def _set_unavailable(self, alias: str, unavailable: bool):
		"""Точечное уточнение по действию пользователя."""
		if unavailable:
			self._unavailable_aliases.add(alias)
		else:
			self._unavailable_aliases.discard(alias)
		self._render_connection_state()

	def _is_current_mf(self, mf_alias: str) -> bool:
		return Mf.current_mf is not None and Mf.current_mf.mf_alias == mf_alias

	def _has_active_filters(self) -> bool:
		"""Фильтры, по которым новый файл может не попасть в сетку."""
		return any((
			Dynamic.py_date_start,
			Dynamic.py_date_end,
			Dynamic.word_tags_list,
			Dynamic.favs_tag_enabled,
			Dynamic.search_words_list,
			Dynamic.img_search_thumb_paths,
		))

	def on_mf_edit(self, mf: Mf):
		self.open_settings_win(mf)

	def on_thumbs_added(self, data: ThumbsAdded):
		if not self._is_current_mf(data.mf_alias):
			return

		if self._pending_alias != data.mf_alias:
			# старый каталог уже не нужен: сетка перестроена по другому каталогу
			self._pending_alias = data.mf_alias
			self._pending_paths.clear()

		self._pending_paths.update(data.rel_paths)

		# таймер не перезапускаем: при непрерывном потоке пакет уходит не чаще AUTO_RELOAD_MS
		if not self._thumbs_flush_timer.isActive():
			self._thumbs_flush_timer.start()

	def _flush_new_thumbs(self):
		self._thumbs_flush_timer.stop()
		paths, alias = self._pending_paths, self._pending_alias
		self._pending_paths = set()
		self._pending_alias = None

		if not paths or not self._is_current_mf(alias):
			return

		immediate = self.is_upload
		self.is_upload = False

		task = NewThumbnailsLoader(Mf.current_mf, sorted(paths))
		self._thumb_tasks.add(task)
		task.sigs.finished.connect(
			lambda items, alias=alias, t=task, im=immediate: self._on_new_thumbs(alias, items, t, im)
		)
		UThreadPool.start(task)

	def on_thumbs_removed(self, data: ThumbsRemoved):
		if not self._is_current_mf(data.mf_alias):
			return
		# удалённый файл не должен попасть в ещё не отправленную пачку
		self._pending_paths.difference_update(data.rel_paths)
		self.grid.remove_thumbs(data.rel_paths)

	def _on_new_thumbs(self, mf_alias: str, items: list[DataItem], task, immediate: bool):
		self._thumb_tasks.discard(task)
		if not items or not self._is_current_mf(mf_alias):
			return

		current = Dynamic.current_dir
		show_sub = not Dynamic.no_subfolders_tag_enabled
		visible = [
			item for item in items
			if is_in_view(current, frozenset({os.path.dirname(item.rel_path)}), show_sub)
		]
		if visible:
			self.grid.add_thumbs(visible, immediate=immediate)

	def _restore_view(self, urls: list[str], scroll: int):
		"""Возвращает выделение. Если выделения нет, возвращает прокрутку."""
		present = [u for u in urls if u in self.grid.url_to_wid]
		if not present:
			self.grid.verticalScrollBar().setValue(scroll)
			return

		self.grid.select_by_urls(present)
		first = self.grid.url_to_wid[present[0]]
		QTimer.singleShot(100, lambda: self.grid.ensureWidgetVisible(first))

	# -------------------------------------------------------------------------
	# Стоп-лист, поиск, навигация
	# -------------------------------------------------------------------------

	def stop_list_changed_cmd(self):
		"""Стоп-лист изменился в любую сторону: сканер пересчитает папки и миниатюры."""
		self.stop_list_changed = True
		self.restart_scaner_task()
		self.allert = AllertWin(Lng.stop_list_updated, "blue", "green")
		self.allert.center_to_parent(self)
		self.allert.show()

	def set_no_img_search(self):
		Dynamic.img_search_thumb_paths.clear()
		try:
			self.win_img_search.deleteLater()
		except (RuntimeError, AttributeError):
			...

	def base_search_start(self):
		self.left_menu.expand_to_path(os.sep)
		self.load_st_grid()

	def open_img_search_win(self):
		def on_closed():
			win = self.win_img_search
			if not win.preview_widget.pixmap.isNull():
				win.hide()
			else:
				self.win_img_search = None
				win.deleteLater()

		if not getattr(self, "win_img_search", None):
			self.win_img_search = WinImgSearch()
			self.win_img_search.reload_thumbnails.connect(self.load_st_grid)
			self.win_img_search.closed.connect(on_closed)
			self.win_img_search.center_to_parent(self)

		self.win_img_search.show()
		self.win_img_search.raise_()
		self.win_img_search.activateWindow()

	def go_to_thumbnail(self, rel_path: str):
		current_dir = os.path.dirname(rel_path)
		Dynamic.current_dir = current_dir
		self.go_to_url = rel_path
		self.load_st_grid()
		self.left_menu.expand_to_path(current_dir)

	def path_bar_update(self, abs_path: str):
		self.bar_bottom.bar_path.update_path(abs_path)

	def on_hide_digits_clicked(self):
		self.allert = AllertWin(Lng.hide_digits_descr, "blue", "blue")
		self.allert.ok_clicked.connect(self.allert.deleteLater)
		self.allert.center_to_parent(self)
		self.allert.show()

	def open_filters_win(self):
		self.filters_win = WinFilters()
		self.filters_win.load_st_grid.connect(self.load_st_grid)
		self.filters_win.show_below(self.grid.grid_toolbar.get_filter_widget(), align="left")

	@staticmethod
	def _is_alive(widget) -> bool:
		"""False, если окно уже удалено на стороне Qt."""
		if widget is None:
			return False
		try:
			widget.isVisible()
			return True
		except RuntimeError:
			return False

	def open_win_smb(self, mf: Mf, dialog: bool = False, callback = None):
		if self._is_alive(self.win_smb) and self.win_smb.isVisible():
			self.win_smb.activateWindow()
			self.win_smb.raise_()
			if dialog:
				self.win_smb.path_widget.dialog_dir()
			return

		self.win_smb = WinSmb(mf)
		self.win_smb.destroyed.connect(lambda: setattr(self, "win_smb", None))
		self.win_smb.applied.connect(self.restart_scaner_task)

		if callback:
			self.win_smb.applied.connect(callback)

		self.win_smb.center_to_parent(self)
		self.win_smb.show()

		if dialog:
			self.win_smb.path_widget.dialog_dir()

	def on_mf_clicked(self, mf: Mf):
		Mf.current_mf = mf
		Dynamic.current_dir = os.sep
		self.path_bar_update(Mf.current_mf.mf_path)
		self.left_menu.abs_selected_path = os.sep
		self.left_menu.init_ui()
		self.load_st_grid()

		if not RootProbe.is_available(mf.mf_path):
			self._relink_in_background(mf)

	def _apply_relink(self, alias: str, old_path: str, new_path: str):
		"""Новый путь найден сканером или фоновой проверкой. Применяем тихо."""
		mf = find_mf(alias)
		if mf is None or not MfPathWidget.apply_relink(mf, old_path, new_path):
			return
		self._render_connection_state()
		if self._is_current_mf(alias):
			self.path_bar_update(Mf.current_mf.create_abs_path(Dynamic.current_dir))
			self.left_menu.refresh_tree()
			self._load_grid(keep_view=True)

	def _relink_in_background(self, mf: Mf):
		task = MfRelinker([(mf.mf_alias, mf.mf_path)])
		self._relink_tasks.add(task)
		task.sigs.finished_.connect(lambda found, t=task: self._on_relink_finished(found, t))
		UThreadPool.start(task)

	def _on_relink_finished(self, found: list, task):
		self._relink_tasks.discard(task)
		for alias, old_path, new_path, _percent in found:
			self._apply_relink(alias, old_path, new_path)

	def on_tree_clicked(self, data: tuple):
		abs_path, rel_path = data
		Dynamic.current_dir = rel_path
		self.load_st_grid()
		self.path_bar_update(abs_path)

	@with_conn
	def start_update_thumb(self, rel_paths: list[str]):

		def poll_task():
			alive = task.is_alive()
			queue = task.process_queue
			while not queue.empty():
				rel_img_path, array = queue.get()
				self.grid.apply_thumb_array(rel_img_path, array)
			if alive:
				QTimer.singleShot(700, poll_task)
			else:
				task.terminate_join()

		rel_set = set(rel_paths)
		for url, wid in self.grid.url_to_wid.items():
			if url in rel_set:
				wid.img_wid.show_updating()
		task = ProcessWorker(target=UpdateThumb.start, args=(Mf.current_mf, rel_paths))
		self.update_thumb_task = task
		task.start()
		QTimer.singleShot(300, poll_task)

	# -------------------------------------------------------------------------
	# Файловые операции
	# -------------------------------------------------------------------------

	@with_conn
	def save_to_downloads(self, abs_paths: list[str]):
		self.win_copy_files = WinCopyFiles(
			os.path.expanduser("~/Downloads"),
			abs_paths,
		)
		self.win_copy_files.copy_files_finished.connect(Utils.macos_reveal_files)
		self.win_copy_files.copy_files_finished.connect(
			lambda *_: self.win_copy_files.deleteLater()
		)
		self.win_copy_files.cancel_clicked.connect(
			self.win_copy_files.deleteLater
		)
		self.win_copy_files.center_to_parent(self)
		self.win_copy_files.show()

	def set_files_to_copy(self, abs_files_to_copy: list):
		self.files_to_copy = abs_files_to_copy
		self.grid.files_to_copy = abs_files_to_copy

	@with_conn
	def paste_files(self, files_to_copy: list[str], dest: str):

		def set_flag():
			self.is_upload = True

		self.win_copy_files = WinCopyFiles(dest, files_to_copy)
		self.win_copy_files.copy_files_finished.connect(
			lambda *_: self.start_scaner_task()
		)
		self.win_copy_files.copy_files_finished.connect(
			set_flag
		)
		self.win_copy_files.copy_files_finished.connect(
			lambda *_: self.win_copy_files.deleteLater()
		)
		self.win_copy_files.cancel_clicked.connect(
			self.win_copy_files.deleteLater
		)
		self.win_copy_files.center_to_parent(self)
		self.win_copy_files.show()

		self.forced_scaner_dirs.add(Mf.current_mf, dest)
		self.files_to_copy.clear()
		self.grid.files_to_copy.clear()

	@with_conn
	def open_in_app(self, abs_paths: list[str], app_path: str):
		cmd = ["open"]
		if app_path:
			cmd += ["-a", app_path]
		subprocess.Popen(cmd + abs_paths)

	@with_conn
	def reveal_in_finder(self, abs_paths: list):
		if os.path.isdir(abs_paths[0]):
			subprocess.Popen(["open", abs_paths[0]])
		else:
			Utils.macos_reveal_files(abs_paths)

	def copy_path(self, abs_paths: list[str]):
		Utils.pyqt_copy_text("\n".join(abs_paths))

	@with_conn
	def remove_files(self, abs_paths: list, ms = 300):

		def poll_file_remover():
			while not file_remover.process_queue.empty():
				file_remover.process_queue.get_nowait()
			if not file_remover.is_alive():
				file_remover.terminate_join()
				self.forced_scaner_dirs.add(mf, *dirs_to_scan)
				self.start_scaner_task()
			else:
				QTimer.singleShot(ms, poll_file_remover)

		def start_file_remover():
			file_remover.start()
			QTimer.singleShot(ms, poll_file_remover)

		mf = Mf.current_mf
		dirs_to_scan = dirs_to_rescan(abs_paths)
		text = Lng.remove_x_question.format(count=len(abs_paths))

		self.confirm = ConfirmWin(text, "red", "yellow")
		self.confirm.ok_clicked.connect(start_file_remover)
		self.confirm.center_to_parent(self)
		self.confirm.show()
		file_remover = ProcessWorker(FilesRemover.start, (abs_paths, ))

	@with_conn
	def upload_files(self, dropped_files: list[str]):
		files = filter_supported(dropped_files)
		dest = Mf.current_mf.create_abs_path(Dynamic.current_dir)

		win = UploadWin(dest)
		self.upload_win = win

		win.ok_clicked.connect(lambda: self.paste_files(files, dest))
		win.ok_clicked.connect(win.deleteLater)
		win.center_to_parent(self)
		win.show()

	# @with_conn
	def open_info_win(self, data_item: DataItem):
		self.info_win = WinInfo(data_item)
		self.info_win.center_to_parent(UMainWindow.win_list[-2])
		self.info_win.show()

	# -------------------------------------------------------------------------
	# Каталоги и настройки
	# -------------------------------------------------------------------------

	def _apply_unavailable(self, data: ScanUnavailable):
		"""Частичный проход обновляет только свои каталоги, остальные состояния не трогает."""
		checked = set(data.checked)
		self._unavailable_aliases = (self._unavailable_aliases - checked) | set(data.mf_aliases)
		self._render_connection_state()

	def open_new_mf_win(self):
		self.new_mf_win = NewMfWin()
		self.new_mf_win.created.connect(
			lambda mf: self.on_mf_created(mf, show_alert=True)
		)
		self.new_mf_win.center_to_parent(self)
		self.new_mf_win.show()

	def apply_scan_interval(self):
		"""Новый интервал применяется сразу, без запуска сканирования."""
		if not hasattr(self, "scaner_check_timer"):
			return   # сканер ещё ни разу не запускался (noscan)
		scaner = getattr(self, "scaner_task", None)
		if scaner is not None and scaner.is_alive():
			return   # сканер идёт, новый интервал применится при следующем старте
		# QTimer.start перезапускает таймер, отдельный stop не нужен
		self.scaner_check_timer.start(JsonData.scaner_minutes * 60 * 1000)

	def open_settings_win(self, mf=None):
		self.settings_win = WinSettings(mf)
		self.settings_win.mf_removed.connect(self.on_mf_removed)
		self.settings_win.repair_done.connect(self.on_repair_done)
		self.settings_win.restart_scaner.connect(self.restart_scaner_task)
		self.settings_win.mf_created.connect(lambda mf: self.on_mf_created(mf, show_alert=False))
		self.settings_win.mf_renamed.connect(self.on_mf_renamed)
		self.settings_win.update_root_thumbnails.connect(self.on_root_thumbnails_changed)
		self.settings_win.scan_interval_changed.connect(self.apply_scan_interval)
		self.settings_win.exit_clicked.connect(self.on_exit_clicked)
		self.settings_win.center_to_parent(self.window())
		self.settings_win.show()

	def on_exit_clicked(self):
		self.confirm = ConfirmWin(Lng.exit_the_application, "blue", "blue")
		self.confirm.ok_clicked.connect(self.on_exit)
		self.confirm.center_to_parent(self)
		self.confirm.show()

	def on_root_thumbnails_changed(self, _show_root: bool):
		# высота подписи зависит от настройки, поэтому пересобираем сетку;
		# выделение и прокрутка сохраняются
		self._load_grid(keep_view=True)

	def on_mf_renamed(self, text: str):
		self._replace_unavailable(())  # следующий проход сканера пришлёт актуальное состояние
		self.bar_top.catalog_widget.button.setText(text)
		self.bar_top.search_wid.setPlaceholderText(f"{Lng.search_in_mf_alias.format(mf_alias=text)}")

	def on_mf_removed(self):
		"""Каталог удалён: выбираем первый, обновляем меню и перезапускаем сканер."""
		self._replace_unavailable(())
		Mf.current_mf = Mf.items[0]
		self.on_mf_clicked(Mf.current_mf)
		self.restart_scaner_task()

	def on_mf_created(self, mf: Mf, show_alert: bool = True):
		"""Каталог создан: переключаемся на него и делаем первое сканирование, игнорируя авто-обновление."""
		self.on_mf_clicked(mf)
		# первое сканирование обязательно, даже если авто-обновление выключено;
		# дальше каталог обрабатывается по общему правилу
		self.restart_scaner_task(ignore_auto_update=True, mf_list=[mf])
		self.bar_top.catalog_widget.catalog_btn_text(mf.mf_alias)

		if show_alert:
			self.allert = AllertWin(
				text=Lng.mf_created.format(mf_alias=mf.mf_alias),
				confirm_btn="blue",
				icon="green",
			)
			self.allert.center_to_parent(self)
			QTimer.singleShot(500, self.allert.show)

	def on_repair_done(self, clean_type: str):
		self.allert = AllertWin(Lng.reindex_warning, "blue", "green")
		self.allert.center_to_parent(self)
		self.allert.show()
		# full_repair очищает миниатюры, но папки остаются: без полного прохода
		# сканер их не пересоздаст, поэтому запускаем с force_full
		try:
			self.scaner_task.terminate_join()
		except AttributeError:
			pass
		self.load_st_grid()
		self.start_scaner_task(force_full=(clean_type == "full_repair"))

	def close_all_windows_except_main(self):
		for win in list(UMainWindow.win_list):
			if win is self:
				continue
			try:
				win.close()
			except RuntimeError:
				pass  # окно уже удалено

	# -------------------------------------------------------------------------
	# Сетка
	# -------------------------------------------------------------------------

	def load_list_grid(self):
		self.grid.deleteLater()
		self.grid = ListWidget()

		self.grid.load_st_grid.connect(self.load_st_grid)
		self.grid.scan_all_forced.connect(self.scan_all_forced)
		self.grid.scan_current_forced.connect(self.scan_current_forced)
		self.grid.remove_files.connect(
			lambda abs_paths: self.remove_files(abs_paths)
		)
		self.grid.save_files.connect(
			lambda abs_paths: self.save_to_downloads(abs_paths)
		)
		self.grid.path_bar_update.connect(
			lambda abs_path: self.path_bar_update(abs_path)
		)
		self.grid.open_img_view.connect(
			lambda: self.open_view_win(Mf.current_mf)
		)
		self.grid.open_info_win.connect(
			lambda data_item: self.open_info_win(data_item)
		)
		self.grid.copy_path.connect(
			lambda abs_paths: self.copy_path(abs_paths)
		)
		self.grid.reveal_in_finder.connect(
			lambda abs_paths: self.reveal_in_finder(abs_paths)
		)
		self.grid.set_fav.connect(
			lambda data: self.set_fav(data)
		)
		self.grid.open_in_app.connect(
			lambda data: self.open_in_app(*data)
		)
		self.grid.paste_files.connect(
			lambda: self.paste_files(
				self.files_to_copy,
				destination_dir(Mf.current_mf.mf_path, Dynamic.current_dir)
			)
		)
		self.grid.set_files_to_copy.connect(
			lambda abs_paths: self.set_files_to_copy(abs_paths)
		)
		self.grid.update_thumb.connect(
			lambda rel_paths: self.start_update_thumb(rel_paths)
		)
		self.grid.go_to_thumbnail.connect(
			self.go_to_thumbnail
		)
		# self.grid.finished_.connect()
		self.grid.open_filters_win.connect(self.open_filters_win)
		self.grid.selection_count_changed.connect(lambda x: self.bar_bottom.set_selection_count(x))
		self.grid.clear_word_search.connect(lambda: self.bar_top.search_wid.clear_search())
		self.grid.open_word_search.connect(lambda: self.bar_top.search_wid.open_win_text_search())
		self.grid.clear_img_search.connect(self.reset_img_search)
		self.grid.open_img_search.connect(self.open_img_search_win)
		self.grid.reset_all_filters.connect(self._reset_all_filters)
		self.grid.open_not_found.connect(self.open_not_found_win)
		self.grid.not_found_list.connect(self.on_not_found)

		self.right_layout.addWidget(self.grid)

	def load_st_grid(self):
		if isinstance(JsonData.square_thumbs, bool):
			"""Пользовательская навигация: перестраивает сетку без сохранения выделения."""
			self._load_grid(keep_view=False)
		else:
			self.load_list_grid()

	def _load_grid(self, keep_view: bool):
		if keep_view:
			self._pending_selection = [
				w.data_item.rel_path for w in self.grid.selected_widgets
			]
			self._pending_scroll = self.grid.verticalScrollBar().value()
		else:
			self._pending_selection = None

		def finished():
			self.grid.setFocus()
			if self._pending_selection is not None:
				urls, scroll = self._pending_selection, self._pending_scroll
				self._pending_selection = None
				self.grid.restore_view(urls, scroll)
			if self.go_to_url:
				target_url, self.go_to_url = self.go_to_url, str()
				widget = self.grid.url_to_wid.get(target_url)
				if not widget:
					return
				self.grid.select_by_url(target_url)
				QTimer.singleShot(
					100,
					lambda: self.grid.ensureWidgetVisible(widget)
				)

		self.bar_top.search_wid.update_placeholder()
		Dynamic.loaded_thumbs = 0
		self.grid.deleteLater()
		self.grid = GridStandart()
		self.grid.files_to_copy = self.files_to_copy
		self.grid.scan_all_forced.connect(self.scan_all_forced)
		self.grid.scan_current_forced.connect(self.scan_current_forced)
		self.grid.remove_files.connect(
			lambda abs_paths: self.remove_files(abs_paths)
		)
		self.grid.open_img_view.connect(
			lambda: self.open_view_win(Mf.current_mf)
		)
		self.grid.save_files.connect(
			lambda abs_paths: self.save_to_downloads(abs_paths)
		)
		self.grid.open_info_win.connect(
			lambda data_item: self.open_info_win(data_item)
		)
		self.grid.copy_path.connect(
			lambda abs_paths: self.copy_path(abs_paths)
		)
		self.grid.reveal_in_finder.connect(
			lambda abs_paths: self.reveal_in_finder(abs_paths)
		)
		self.grid.set_fav.connect(
			lambda data: self.set_fav(data)
		)
		self.grid.open_in_app.connect(
			lambda data: self.open_in_app(*data)
		)
		# контекстное меню, берешь files_to_copy из буффера
		self.grid.paste_files.connect(
			lambda: self.paste_files(
				self.files_to_copy,
				destination_dir(Mf.current_mf.mf_path, Dynamic.current_dir)
			)
		)
		self.grid.set_files_to_copy.connect(
			lambda abs_paths: self.set_files_to_copy(abs_paths)
		)
		self.grid.path_bar_update.connect(
			lambda abs_path: self.path_bar_update(abs_path)
		)
		self.grid.update_thumb.connect(
			lambda rel_paths: self.start_update_thumb(rel_paths)
		)
		self.grid.go_to_thumbnail.connect(
			self.go_to_thumbnail
		)
		self.grid.finished_.connect(
			finished
		)
		self.grid.load_st_grid.connect(
			self.load_st_grid
		)
		self.grid.upload_files.connect(
			lambda abs_paths: self.upload_files(abs_paths)
		)
		self.grid.open_filters_win.connect(
			lambda: self.open_filters_win()
		)

		self.grid.selection_count_changed.connect(
			lambda x: self.bar_bottom.set_selection_count(x)
		)

		self.grid.clear_word_search.connect(
			lambda: self.bar_top.search_wid.clear_search()
		)

		self.grid.open_word_search.connect(
			lambda: self.bar_top.search_wid.open_win_text_search()
		)

		self.grid.open_img_search.connect(
			lambda: self.open_img_search_win()
		)

		self.grid.clear_img_search.connect(
			lambda: self.reset_img_search()
		)
		self.grid.reset_all_filters.connect(
			lambda: self._reset_all_filters()
		)
		self.grid.not_found_list.connect(
			self.on_not_found
		)
		self.grid.open_not_found.connect(
			self.open_not_found_win
			)

		self.right_layout.addWidget(self.grid)

	def on_not_found(self, words: list[str]):
		# только запоминаем: окно откроется по нажатию на баннер
		self._not_found_words = list(words)

	def open_not_found_win(self):
		if not self._not_found_words:
			return
		self.not_found_win = NotFoundWin(self._not_found_words)
		self.not_found_win.center_to_parent(self)
		self.not_found_win.show()

	def _reset_all_filters(self):
		Dynamic.reset_filters()
		self.bar_top.search_wid.reset_text()
		try:
			self.win_img_search.reset_img_search(load_st_grid=False)
		except AttributeError:
			pass
		self.load_st_grid()

	def reset_img_search(self):
		if getattr(self, "win_img_search", UMainWindow):
			self.win_img_search.reset_img_search()
			self.win_img_search.deleteLater()
			delattr(self, "win_img_search")

	@with_conn
	def open_view_win(self, mf: Mf):
		if not self.grid.selected_widgets:
			return
		all_items = [i.data_item for i in self.grid.url_to_wid.values()]
		selected_items = [i.data_item for i in self.grid.selected_widgets]
		data_items, is_selection = view_selection(selected_items, all_items)
		start_data_item = selected_items[0]

		item = ImgViewItem(
			start_data_item=start_data_item,
			data_items=data_items,
			is_selection=is_selection,
			image_apps=self.grid._image_apps
		)
		self.view_win = WinImageView(item)
		self.view_win.open_win_info.connect(
			lambda data_item: self.open_info_win(data_item)
		)
		self.view_win.copy_path.connect(
			lambda abs_paths: self.copy_path(abs_paths)
		)
		self.view_win.reveal_in_finder.connect(
			lambda abs_paths: self.reveal_in_finder(abs_paths)
		)
		self.view_win.set_fav.connect(
			self.set_fav
		)
		self.view_win.save_files.connect(
			lambda abs_paths: self.save_to_downloads(abs_paths)
		)
		self.view_win.select_thumb.connect(
			lambda path: self.grid.select_by_url(path)
		)
		self.view_win.open_in_app.connect(
			lambda data: self.open_in_app(*data)
		)
		self.view_win.image_not_exists.connect(
			lambda: self.open_win_smb(Mf.current_mf)
		)
		if WinImageView.xx == 0:
			self.view_win.resize(self.ww, self.hh)
			self.view_win.center_to_parent(self.window())
			self.view_win.move(self.view_win.x() + 10, self.view_win.y() + 10)
		else:
			self.view_win.resize(WinImageView.ww, WinImageView.hh)
			self.view_win.move(WinImageView.xx, WinImageView.yy)
		self.view_win.show()

	# -------------------------------------------------------------------------
	# Сканер: обработка сообщений из дочернего процесса
	# -------------------------------------------------------------------------

	def poll_scaner_task(self, ms: int = 3000):
		if not getattr(self, "scaner_task", None):
			self.scaner_poll_timer.start(ms)
			return

		alive = self.scaner_task.is_alive()
		progress = self.bar_bottom.progress_widget

		while not self.scaner_task.process_queue.empty():
			data = self.scaner_task.process_queue.get()
			if isinstance(data, PathMismatch):
				self.on_path_mismatch(data)
			elif isinstance(data, PathCheckPassed):
				self.on_path_check_passed(data)
			elif isinstance(data, DirsReady):
				self.on_dirs_ready(data)
			elif isinstance(data, ScanProgress):
				progress.show_status(data)
			elif isinstance(data, ScanUnavailable):
				self._apply_unavailable(data)
			elif isinstance(data, ThumbsAdded):
				self.on_thumbs_added(data)
			elif isinstance(data, ThumbsRemoved):
				self.on_thumbs_removed(data)
			elif isinstance(data, PathRelinked):
				self._apply_relink(data.mf_alias, data.old_path, data.new_path)

		if not alive:
			self._flush_new_thumbs()   # последняя неполная пачка не ждёт таймера
			self.scaner_task.terminate_join()
			progress.show_timer()

			if self.stop_list_changed:
				self.load_st_grid()
				self.stop_list_changed = False
			self.left_menu.refresh_tree()

			if self.forced_scaner_dirs:
				self.start_scaner_task()
		else:
			self.scaner_poll_timer.start(ms)

	def on_dirs_ready(self, data: DirsReady):
		"""Папки записаны в Dirs: мягко обновляем дерево, сетку не трогаем."""
		if Mf.current_mf is None or Mf.current_mf.mf_alias != data.mf_alias:
			return
		self.left_menu.refresh_tree()

	def on_path_check_passed(self, data: PathCheckPassed):
		"""Каталог совпал: старый путь больше не нужен, сбрасываем флаг."""
		mf = find_mf(data.mf_alias)
		if mf is None:
			return
		mf.old_mf_path = None
		Mf.write_json_data()

	def on_path_mismatch(self, data: PathMismatch):
		"""Каталог не совпал: спрашиваем пользователя, что делать."""
		mf = find_mf(data.mf_alias)
		if mf is None:
			return

		def confirm_other_catalog():
			# OK: пользователь подтвердил, что это другой каталог
			mf.old_mf_path = None
			Mf.write_json_data()
			self.start_scaner_task(force_full=True)

		def revert_to_old_catalog():
			# Cancel: новый путь отбрасывается, возвращаем старый.
			# БД не менялась, сканер прервался до её изменения.
			mf.mf_path = mf.old_mf_path
			mf.old_mf_path = None
			Mf.write_json_data()
			self.on_mf_clicked(mf)
			self.open_win_smb(mf, dialog=True)

		def close_clicked():
			mf.mf_path = mf.old_mf_path
			mf.old_mf_path = None
			Mf.write_json_data()
			self.on_mf_clicked(mf)

		self.confirm = SuperWarnWin(Lng.catalog_mismatch_text)
		self.confirm.change_path_clicked.connect(revert_to_old_catalog)
		self.confirm.catalog_correct_clicked.connect(confirm_other_catalog)
		self.confirm.close_clicked.connect(close_clicked)
		self.confirm.center_to_parent(self)
		self.confirm.show()

	def start_scaner_task(
		self,
		ms: int = 3000,
		force_full: bool = False,
		ignore_auto_update: bool = False,
		mf_list: list[Mf] | None = None,
	):
		if not hasattr(self, "scaner_task"):
			self.scaner_task = None

			self.scaner_check_timer = QTimer(self)
			self.scaner_check_timer.setSingleShot(True)
			self.scaner_check_timer.timeout.connect(
				self.start_scaner_task
			)

			self.scaner_poll_timer = QTimer(self)
			self.scaner_poll_timer.setSingleShot(True)
			self.scaner_poll_timer.timeout.connect(
				self.poll_scaner_task
			)

		can_start = False
		alive = self.scaner_task.is_alive() if self.scaner_task else False

		if not alive:
			can_start = True

		if can_start:
			forced = self.forced_scaner_dirs.take_next()
			if forced:
				mf, dirs = forced
				self.scaner_task = ScanerWorker(
					target=ForcedScaner.start,
					args=(mf, dirs),
				)
			else:
				self.scaner_task = ScanerWorker(
					target=BaseScaner.start,
					args=(
						mf_list if mf_list is not None else Mf.items,
						force_full,
						ignore_auto_update,
					),
				)
			self.bar_bottom.progress_widget.show_loading()
			self.scaner_task.start()
			self.scaner_poll_timer.stop()
			self.scaner_poll_timer.start(ms)
			self.scaner_check_timer.stop()
			self.scaner_check_timer.start(JsonData.scaner_minutes * 60 * 1000)
		else:
			self.scaner_check_timer.stop()
			self.scaner_check_timer.start(5000)

	def restart_scaner_task(
		self,
		ignore_auto_update: bool = False,
		mf_list: list[Mf] | None = None,
	):
		try:
			self.scaner_task.terminate_join()
		except AttributeError as e:
			print("Win main restart scaner task", e)
		self.start_scaner_task(ignore_auto_update=ignore_auto_update, mf_list=mf_list)

	def scan_all_forced(self):
		"""Контекстное меню: все каталоги, игнорируя auto_update."""
		self.restart_scaner_task(ignore_auto_update=True)

	def scan_current_forced(self):
		"""Контекстное меню: только текущий каталог, игнорируя auto_update."""
		self.restart_scaner_task(ignore_auto_update=True, mf_list=[Mf.current_mf])

	# -------------------------------------------------------------------------

	def center_screen(self):
		# Получаем геометрию первичного (главного) экрана
		screen = QGuiApplication.primaryScreen().geometry()
		# Получаем геометрию текущего окна
		size = self.geometry()

		# Вычисляем координаты центра
		x = (screen.width() - size.width()) // 2
		y = (screen.height() - size.height()) // 2

		# Перемещаем окно
		self.move(x, y)

	def on_exit(self):
		try:
			if hasattr(self, "scaner_task"):
				self.scaner_task.terminate_join()
			ProcessWorker.stop_all()
		except Exception as e:
			print("on exit main win terminate error", e)
		JsonData.write_json_data()
		Filters.write_json_data()
		Mf.write_json_data()
		os._exit(0)

	def set_fav(self, data: tuple[str, int]):

		def finished(rel_path: str, value: int):
			wid = self.grid.url_to_wid.get(rel_path)
			if wid:
				wid.set_fav(value)
				try:
					self.view_win.set_title()
				except AttributeError:
					...

		rel_path, value = data
		self.task = SetFav(rel_path, value)
		self.task.sigs.finished_.connect(
			lambda: finished(rel_path, value)
		)
		UThreadPool.start(self.task)

	def open_server_win(self):
		self.server_win = ServersWin()
		self.server_win.center_to_parent(self)
		self.server_win.show()

	def closeEvent(self, a0: QCloseEvent | None) -> None:
		self.hide()
		a0.ignore()

	def keyPressEvent(self, a0: QKeyEvent | None) -> None:

		if a0.key() == Qt.Key.Key_V:
			if a0.modifiers() == Qt.KeyboardModifier.ControlModifier and self.files_to_copy:
				dest = destination_dir(Mf.current_mf.mf_path, Dynamic.current_dir)
				self.paste_files(self.files_to_copy, dest)

		elif a0.key() == Qt.Key.Key_W:
			if a0.modifiers() == Qt.KeyboardModifier.ControlModifier:
				self.hide()

		elif a0.key() == Qt.Key.Key_F:
			if a0.modifiers() == Qt.KeyboardModifier.ControlModifier:
				self.bar_top.search_wid.setFocus()

		elif a0.key() == Qt.Key.Key_K:
			if a0.modifiers() == Qt.KeyboardModifier.ControlModifier:
				self.open_server_win()

		elif a0.key() == Qt.Key.Key_Escape:
			if self.isFullScreen():
				self.showNormal()
				self.raise_()
			else:
				a0.ignore()

		elif a0.key() in (Qt.Key.Key_Equal, Qt.Key.Key_Minus):
			if a0.modifiers() == Qt.KeyboardModifier.ControlModifier:
				step = 1 if a0.key() == Qt.Key.Key_Equal else -1
				new_index = next_size_index(
					Dynamic.current_pixmap_size_index,
					len(Static.THUMB_WIDTHS),
					step
				)
				if new_index != Dynamic.current_pixmap_size_index:
					Dynamic.current_pixmap_size_index = new_index
					self.bar_bottom.slider._on_value_changed(new_index)