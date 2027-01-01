from system.items import DataItem

# сигналы тулбара, которые вид пробрасывает наружу с теми же именами
TOOLBAR_SIGNALS = (
	"open_filters_win",
	"load_st_grid",
	"open_img_search",
	"open_word_search",
	"clear_img_search",
	"clear_word_search",
	"reset_all_filters",
	"open_not_found",
)


def bind_toolbar(view, toolbar):
	for name in TOOLBAR_SIGNALS:
		getattr(toolbar, name).connect(getattr(view, name).emit)


class ViewContract:
	"""
	Контракт сетки (Grid) и списка (ListWidget), с которым работает WinMain.
	Сигналы объявлены в каждом классе отдельно, но имена и сигнатуры совпадают:
	load_st_grid, finished_, reload_requested, open_img_view, open_info_win,
	copy_path, reveal_in_finder, set_fav, open_in_app, paste_files,
	set_files_to_copy, update_thumb, go_to_thumbnail, selection_count_changed,
	path_bar_update, save_files, remove_files, scan_all_forced,
	scan_current_forced, not_found_list и сигналы тулбара.
	"""

	# --- данные ---
	def all_data_items(self) -> list[DataItem]:
		raise NotImplementedError

	def selected_data_items(self) -> list[DataItem]:
		raise NotImplementedError

	def selected_urls(self) -> list[str]:
		return [d.rel_path for d in self.selected_data_items()]

	def has_item(self, rel_path: str) -> bool:
		raise NotImplementedError

	def scroll_value(self) -> int:
		raise NotImplementedError

	# --- выделение и прокрутка ---
	def select_by_url(self, rel_path: str):
		raise NotImplementedError

	def select_by_urls(self, rel_paths: list[str]):
		raise NotImplementedError

	def reveal_url(self, rel_path: str):
		raise NotImplementedError

	def restore_view(self, urls: list[str], scroll: int):
		raise NotImplementedError

	# --- обновление содержимого ---
	def add_thumbs(self, items: list[DataItem], immediate: bool = False):
		raise NotImplementedError

	def remove_thumbs(self, rel_paths: list[str]):
		raise NotImplementedError

	def apply_thumb_array(self, rel_path: str, array):
		raise NotImplementedError

	def mark_updating(self, rel_paths: list[str]):
		raise NotImplementedError

	def apply_fav(self, rel_path: str, value: int):
		raise NotImplementedError

	def resize_thumbnails(self):
		raise NotImplementedError

	def set_image_apps(self, apps: dict[str, str]):
		"""Список приложений для «Открыть в…». Нужен видам с контекстным меню."""
		pass
