import weakref


CALLBACKS: list[weakref.WeakMethod] = []


class LngMeta(type):
	def __getattribute__(cls, name):
		value = super().__getattribute__(name)

		if isinstance(value, tuple):
			return value[super().__getattribute__("CURRENT_LNG_INDEX")]

		return value


class Lng(metaclass=LngMeta):
	CURRENT_LNG_INDEX = 0

	@classmethod
	def init_lang(cls, lng_index: int):
		cls.CURRENT_LNG_INDEX = lng_index
		cls._update_widgets()

	@classmethod
	def _register_callback(cls, callback):
		# WeakMethod работает только с методами экземпляра: lambda и функции умрут сразу
		if getattr(callback, "__self__", None) is None:
			raise TypeError(
				"callback должен быть методом экземпляра, а не lambda или функцией"
			)
		CALLBACKS.append(weakref.WeakMethod(callback))
		callback()

	@classmethod
	def _update_widgets(cls):
		alive = []
		# обход по копии: регистрация внутри коллбэка не сломает итерацию
		for callback_ref in list(CALLBACKS):
			callback = callback_ref()
			if callback is None:
				continue
			try:
				callback()
				alive.append(callback_ref)
			except RuntimeError as e:
				# Qt-объект удалён (deleteLater) или другая ошибка времени выполнения
				print("Lng callback dropped:", callback, e)
			except Exception as e:
				# ошибка в одном коллбэке не должна остановить обновление остальных
				print("Lng callback error:", callback, e)
				alive.append(callback_ref)
		CALLBACKS[:] = alive

	file_size = (
		"Размер",
		"Size",
	)
	info = (
		"Инфо",
		"Info",
	)
	loading = (
		"Загрузка...",
		"Loading...",
	)
	no_photo = (
		"Нет фотографий",
		"No photos",
	)
	open_settings_window = (
		"Открыть настройки",
		"Open settings window",
	)
	paste = (
		"Вставить (⌘ + V)",
		"Paste (⌘ + V)",
	)
	update_grid = (
		"Обновить",
		"Update",
	)
	reset = (
		"Сбросить",
		"Reset",
	)
	reset_all = (
		"Сбросить всё",
		"Reset all",
	)
	resol = (
		"Разрешение",
		"Resolution",
	)
	reveal_in_finder = (
		"Показать в Finder",
		"Reveal in Finder",
	)
	save_to_downloads = (
		"Сохранить в загрузки",
		"Save to Downloads",
	)
	search = (
		"Поиск",
		"Search",
	)
	settings = (
		"Настройки",
		"Settings",
	)
	type_ = (
		"Тип",
		"Type",
	)
	open = (
		"Открыть",
		"Open",
	)
	remove = (
		"Удалить",
		"Remove",
	)
	remove_x_question = (
		"Удалить изображения ({count})?",
		"Remove images ({count})?"
	)
	copy_name = (
		"Скопировать имя",
		"Copy filename",
	)
	copy_names = (
		"Скопировать имена объектов",
		"Copy object names",
	)
	attention = (
		"Внимание!",
		"Warning!",
	)
	theme = (
		"Тема оформления",
		"Appearance",
	)
	theme_dark = (
		"Тёмная",
		"Dark",
	)
	theme_light = (
		"Светлая",
		"Light",
	)
	theme_auto = (
		"Авто",
		"Auto",
	)
	cut = (
		"Вырезать (⌘ + X)",
		"Cut (⌘ + X)",
	)
	filters = (
		"Фильтры",
		"Filters",
	)
	catalog = (
		"Каталог",
		"Catalog",
	)
	catalog_not_found = (
		"Каталог не найден",
		"Catalog not found",
	)
	catalog_found = (
		"Каталог найден",
		"Catalog found",
	)
	open_default = (
		"Открыть по умолчанию",
		"Open by default",
	)
	open_in_app = (
		"Открыть в приложении",
		"Open in application",
	)
	save = (
		"Сохранить",
		"Save",
	)
	save_changes = (
		"Сохранить изменения",
		"Save changes",
	)
	new_catalog = (
		"Новый каталог",
		"New catalog",
	)
	please_enter_name = (
		"Пожалуйста, введите имя. Это поле не может быть пустым.",
		"Please enter a name. This field cannot be left blank.",
	)
	select_catalog_path = (
		"Для продолжения работы необходимо указать путь к каталогу.",
		"Specify a catalog path to continue.",
	)
	general = (
		"Основные",
		"General",
	)
	at_least_one_folder_required = (
		"Нужен хотя бы один каталог с изображениями",
		"At least one image catalog is required",
	)
	images = (
		"Изображения",
		"Images",
	)
	menu = (
		"Меню",
		"Menu",
	)
	calendar = (
		"Календарь",
		"Calendar",
	)
	favorites = (
		"Избранное",
		"Favorites",
	)
	connections_list = (
		"Список подключений",
		"Connections list",
	)
	cancel = (
		"Отмена",
		"Cancel",
	)
	no_connection = (
		"Нет подключения",
		"No connection",
	)
	no_connection_descr = (
		"Каталог недоступен. Подключите сетевой диск или укажите новый путь.\nНедоступные каталоги:",
		"The folder is unavailable. Connect the network drive or specify a new path.\nUnavailable folders:",
	)
	ok = (
		"Ок",
		"Ok",
	)
	name = (
		"Имя",
		"Name",
	)
	ignore_list = (
		"Игнор лист",
		"Ignore list",
	)
	export_catalog = (
		"Экспортировать каталог",
		"Export catalog",
	)
	export = (
		"Экспорт",
		"Export",
	)
	export_descr = (
		"Экспорт каталога со всеми настройками и индексированными изображениями.",
		"Export the catalog with all settings and indexed images.",
	)
	export_confirm = (
		'Каталог будет экспортирован в "Загрузки" в формате zip.',
		'The catalog will be exported to "Downloads" as a zip file.',
	)
	import_catalog = (
		"Импортировать каталог",
		"Import catalog",
	)
	import_ = (
		"Импорт",
		"Import"
	)
	minutes = (
		"минут",
		"minutes",
	)
	search_interval = (
		"Интервал поиска новых изображений",
		"Interval for checking new images",
	)
	show_system_files = (
		"Системные файлы в Finder",
		"System files in Finder",
	)
	lng_menu_rus = (
		"Русский (Russian)",
		"Russian (Русский)",
	)
	lng_menu_eng = (
		"Английский (English)",
		"English (Английский)",
	)
	change_language = (
		"Сменить язык (Change language)",
		"Change language (Сменить язык)",
	)
	erase_all_data = (
		"Сбросить все данные",
		"Reset all data",
	)
	copying = (
		"Копирование",
		"Copying",
	)
	copying_file_count = (
		"{current} из {total}",
		"{current} from {total}",
	)
	date_from = (
		"С {date}",
		"From {date}",
	)
	date_to = (
		"По {date}",
		"To {date}",
	)
	date_from_to = (
		"С {date_start} по {date_end}",
		"From {date_start} to {date_end}",
	)
	copying_in = (
		"Копирование в {dest}",
		"Copying to {dest}",
	)
	copy_file = (
		"Копировать файл (⌘ + C)",
		"Copy file (⌘ + C)",
	)
	copy_files = (
		"Копировать файлы (⌘ + C)",
		"Copy files (⌘ + C)",
	)
	copy = (
		"Cкопировать (⌘ + C)",
		"Copy (⌘ + C)",
	)
	copy_all = (
		"Копировать все",
		"Copy all",
	)
	add_to_favorites = (
		"Добавить в избранное",
		"Add to favorites",
	)
	remove_from_favorites = (
		"Удалить из избранного",
		"Remove from favorites",
	)
	copy_filepath = (
		"Скопировать путь к файлу",
		"Copy filepath",
	)
	copy_path = (
		"Скопировать путь",
		"Copy path",
	)
	copy_filepaths = (
		"Скопировать пути к файлам",
		"Copy file paths",
	)
	add = (
		"Добавить",
		"Add",
	)
	add_connection = (
		"Добавить подключение",
		"Add connection",
	)
	search_in_catalog = (
		"Поиск в каталоге",
		"Search in catalog",
	)
	search_in_mf_alias = (
		'Поиск в "{mf_alias}"',
		'Search in "{mf_alias}"',
	)
	indexing_files = (
		'Индексация файлов {current} из {total}',
		'Indexing files {current} of {total}',
	)
	changed = (
		"Изменен",
		"Changed",
	)
	changed_short = (
		"Изм.",
		"Mod.",
	)
	file_name = (
		"Имя файла",
		"File name",
	)
	about_app = (
		"О приложении",
		"About the app",
	)
	image = (
		"Изображение",
		"Image",
	)
	sort_by_mod = (
		"По дате изменения",
		"Date modified",
	)
	sort_by_recent = (
		"По дате добавления",
		"Date added",
	)
	preparing = (
		"Подготовка",
		"Preparing",
	)
	without_subfolders = (
		"Без вложенных папок",
		"Without subfolders",
	)
	hide_digits = (
		"Скрыть нумерацию",
		"Hide numbering",
	)
	show_digits = (
		"Показать нумерацию",
		"Show numbering",
	)
	expand_all = (
		"Развернуть всё",
		"Expand All",
	)
	collapse_all = (
		"Свернуть всё",
		"Collapse All",
	)
	data_size = (
		"Общий объем данных",
		"Total data size",
	)
	repair_errors = (
		"Исправить ошибки",
		"Repair errors",
	)
	delete_catalog = (
		"Удалить каталог",
		"Delete catalog",
	)
	location = (
		"Расположение",
		"Location",
	)
	connect_to_server = (
		"Подключение к серверу (⌘ + K)",
		"Connect to server (⌘ + K)",
	)
	connect = (
		"Подключиться",
		"Connect",
	)
	connections = (
		"Подключения",
		"Connections",
	)
	server_adress = (
		"Адрес сервера",
		"Server address",
	)
	login = (
		"Логин",
		"Username",
	)
	password = (
		"Пароль",
		"Password",
	)
	upload = (
		"Загрузить",
		"Upload",
	)
	clockwise = (
		"Повернуть по часовой стрелке (⌘ + →)",
		"Rotate clockwise (⌘ + →)",
	)
	counter_clockwise = (
		"Повернуть против часовой стрелки (⌘ + ←)",
		"Rotate counterclockwise (⌘ + ←)",
	)
	replace = (
		"Замена",
		"Replace",
	)
	replace_all = (
		"Заменить все",
		"Replace all",
	)
	apply_to_all_files = (
		"Применить ко всем файлам",
		"Apply to all files",
	)
	file_exists = (
		"Файл с таким именем уже существует",
		"A file with this name already exists",
	)
	copy_file_error = (
		"Произошла ошибка при копировании. Пожалуйста, попробуйте ещё раз.",
		"An error occurred while copying. Please try again.",
	)
	error = (
		"Ошибка",
		"Error",
	)
	next_search = (
		"Поиск новых изображений через",
		"Search new images in",
	)
	string_limit = (
		"Длина имени должна составлять от {minim} до {maxim} символов.",
		"The name must be between {minim} and {maxim} characters long.",
	)
	folder_name_full = (
		"Уникальное имя от {minim} до {maxim} символов.",
		"A unique name, {minim}–{maxim} characters.",
	)
	update_image = (
		"Обновить изображение",
		"Update image",
	)
	update_images = (
		"Обновить изображения",
		"Update images",
	)
	edit = (
		"Редактировать",
		"Edit",
	)
	edit_short = (
		"Ред.",
		"Edit",
	)
	edit_connection = (
		"Редактировать подключение",
		"Edit connection",
	)
	confirm_delete_server = (
		"Вы уверены, что хотите удалить данные этого сервера?",
		"Are you sure you want to delete this server's data?",
	)
	confirm = (
		"Подтвердить",
		"Confirm",
	)
	go_to_folder = (
		"Перейти к папке",
		"Go to folder",
	)
	hide_digits_descr = (
		"Скрывает числовые префиксы только у папок первого уровня. Нумерация вложенных подпапок сохраняется.",
		"Hides numeric prefixes for top-level folders only. Numbering of nested subfolders remains unchanged.",
	)
	image_search = (
		"Поиск изображений",
		"Image search",
	)
	drop_color_image_here = (
		"Перетащите сюда цветное изображение.",
		"Drop a color image here.",
	)
	close = (
		"Закрыть",
		"Close",
	)
	accuracy = (
		"Точность",
		"Accuracy",
	)
	show_together = (
		"Показать вместе",
		"Show together",
	)
	find_catalog = (
		"Найти каталог",
		"Find folder",
	)
	suggest_free_name = (
		"Подобрать имя",
		"Suggest a name",
	)
	period = (
		"Период",
		"Period",
	)
	selected_dates = (
		"Выбранные даты",
		"Selected dates",
	)
	all_time = (
		"За все время",
		"All time",
	)
	all_images = (
		"Все изображения",
		"All images",
	)
	not_selected = (
		"Не выбрано",
		"Not selected",
	)
	selected = (
		"Выбрано",
		"Selected",
	)
	preset_today = (
		"Сегодня",
		"Today",
	)
	preset_yesterday = (
		"Вчера",
		"Yesterday",
	)
	preset_week = (
		"За неделю",
		"Past week",
	)
	preset_two_weeks = (
		"За две недели",
		"Past two weeks",
	)
	preset_month = (
		"За месяц",
		"Past month",
	)
	preset_year = (
		"За год",
		"Past year",
	)
	no = (
		"Нет",
		"No",
	)
	sort = (
		"Сортировка",
		"Sort",
	)
	updating = (
		"Обновление",
		"Updating",
	)
	apply = (
		"Применить",
		"Apply",
	)
	tag_management = (
		"Управление тегами",
		"Tag Management",
	)
	dates_management = (
		"Управление датами",
		"Date management",
	)
	remove_tag_question = (
		'Вы уверены, что хотите удалить тег "{tag}" из приложения навсегда?',
		'Are you sure you want to permanently delete tag "{tag}" from the app?',
	)
	remove_tag_confirm = (
		"Удалить тег",
		"Remove tag",
	)
	new_tag = (
		"Новый тег",
		"New tag",
	)
	input_text = (
		"Введите текст",
		"Enter text",
	)
	choose_tag_name = (
		"Придумайте название для нового тега",
		"Choose a name for the new tag",
	)
	standart_tags = (
		"Стандартные теги",
		"Standard tags",
	)
	user_tags = (
		"Пользовательские теги",
		"User tags",
	)
	enhance_text = (
		"Улучшить текст",
		"Enhance text",
	)
	text_search_descr = (
		"Поиск изображений по имени файла. Чтобы найти несколько, перечислите имена через запятую или с новой строки.",
		"Find images by file name. To find several, list the names separated by commas or line breaks.",
	)
	text_search = (
		"Текстовый поиск",
		"Text editor",
	)
	find_matches = (
		"Найти совпадения",
		"Find matches",
	)
	image_search_descr = (
		"Поиск по цветовой гистограмме.",
		"Color histogram search.",
	)
	accuracy_descr = (
		"Чем выше точность, тем меньше результатов.",
		"Higher accuracy returns fewer results.",
	)
	please_wait = (
		"Пожалуйста, подождите.",
		"Please wait.",
	)
	hide = (
		"Скрыть",
		"Hide",
	)
	done = (
		"Готово",
		"Done",
	)
	start_date = (
		"Дата начала",
		"Start date",
	)
	end_date = (
		"Дата окончания",
		"End date",
	)
	skip = (
		"Пропустить",
		"Skip",
	)
	files_will_uploaded_to = (
		"Файлы загрузятся в папку:",
		"Files will be uploaded to:",
	)
	upload_files = (
		"Загрузка файлов",
		"Upload files",
	)
	keep_both = (
		"Оставить оба",
		"Keep both",
	)
	keep_all = (
		"Оставить все",
		"Keep all",
	)
	server_alias_placeholder = (
		"Подключение 1",
		"Connection 1",
	)
	ignore_list_descr_short = (
		"Папки из игнор-листа не индексируются: их изображения не кешируются и не отображаются. Добавлять и удалять папки можно в левом меню или через кнопку «Открыть список».",
		"Folders in the ignore list are not indexed: their images are not cached or shown. You can add and remove folders in the left menu or via the «Open list» button.",
	)
	list_empty = (
		"Список пуст",
		"The list is empty",
	)
	servers_description = (
		"Добавляйте и сохраняйте данные SMB-серверов так же, как в macOS. "
		"Выберите сервер и нажмите «Подключиться» для быстрого монтирования диска. "
		"Поддерживаются только SMB-подключения.",

		"Add and save SMB server details just like in macOS. "
		"Select a server and click “Connect” to quickly mount the disk. "
		"Only SMB connections are supported.",
	)
	enter_text_to_search = (
		"Введите текст для поиска",
		"Enter text to search",
	)
	# Режим отображения миниатюр: подписи под изображением
	captions_on = (
		"С подписями",
		"With captions",
	)
	captions_off = (
		"Без подписей",
		"Without captions",
	)
	catalog_reindex_warning = (
		"Информация о каталоге будет очищена, изображения будут заново проиндексированы. Это может занять время.",
		"The catalog information will be cleared, and images will be re-indexed. This may take some time.",
	)
	catalog_delete_warning = (
		"Каталог будет полностью удален из приложения. Файлы на диске останутся без изменений.",
		"The catalog will be completely removed from the application. Files on disk will remain unchanged.",
	)
	unsaved_changes = (
		"Есть несохраненные изменения",
		"There are unsaved changes",
	)
	open_thumb = (
		"Открыть миниатюру",
		"Open thumbnail",
	)
	reveal_thumb = (
		"Показать миниатюру в Finder",
		"Reveal thumbnail in Finder",
	)
	unsaved_changes_confirm = (
		"Есть несохраненные изменения.",
		"There are unsaved changes.",
	)
	keep_editing = (
		"Продолжить редактирование",
		"Keep editing",
	)
	do_not_save = (
		"Не сохранять",
		"Do not save",
	)
	name_is_free = (
		"Имя свободно.",
		"Name is free.",
	)
	name_is_taken = (
		"Имя занято",
		"Name is taken",
	)
	alias_taken_long = (
		'Каталог "{mf_alias}" уже есть. Укажите другое имя для импортируемого каталога.',
		'The directory "{mf_alias}" already exists. Please specify a different name for the imported directory.',
	)
	add_ignore_list = (
		"Добавить в игнор лист",
		"Add to ignore list",
	)
	remove_from_ignore_list = (
		"Удалить из игнор листа",
		"Remove from ignore list",
	)
	folder_in_ignore_list = (
		"Папка в игнор листе",
		"Folder in ignore list",
	)
	stop_list_updated = (
		"Игнор лист обновлен. Пожалуйста, подождите, пока изображения будут проиндексированы.",
		"Ignore list updated. Please wait while the images are indexed.",
	)
	mf_created = (
		'Каталог "{mf_alias}" создан. Пожалуйста, подождите, пока изображения будут проиндексированы.',
		'Catalog "{mf_alias}" created. Please wait while the images are indexed.',
	)
	catalog_was_moved = (
		"Каталог с изображениями был перемещен, переименован или диск с каталогом был отключен.",
		"The image catalog was moved, renamed, or the drive containing it was disconnected.",
	)
	catalog_was_found = (
		"Найден каталог с изображениями. Убедитесь, что путь к каталогу указан правильно.",
		"An image catalog was found. Make sure the catalog path is correct.",
	)
	remove_catalog_warn = (
		"Каталог будет удалён из приложения. Файлы на диске не будут затронуты.",
		"The catalog will be removed from the app. Files on disk will not be affected.",
	)
	catalog_mismatch_text = (
		"Вы уверены, что правильно указали каталог? Все изображения в каталоге будут удалены и заново проиндексированы. Это может занять время.",
		"Are you sure you specified the correct catalog? All images in the catalog will be deleted and re-indexed. This may take some time.",
	)
	partial_reset_title = (
		"Частичный сброс",
		"Partial reset",
	)
	rescan_folder_description = (
		"Каталог будет просканирован заново. Используйте, если часть изображений не отображается.",
		"The folder will be scanned again. Use this if some images are missing.",
	)
	reset_cache_title = (
		"Полный сброс",
		"Full reset",
	)
	reset_cache_description = (
		"Все кешированные изображения будут проиндексированы заново. Используйте при серьёзных ошибках.",
		"All cached images will be re-indexed. Use this if there are serious errors.",
	)
	reset_all_description = (
		"Будут удалены все настройки приложения, а также все каталоги и кэшированные изображения. Изображения на диске не будут тронуты.",
		"All app settings, all catalogs and cached images will be deleted. Images on disk will not be touched.",
	)
	search_window = (
		"Окно поиска",
		"Search window",
	)
	choose_another_image = (
		"Выбрать другое изображение",
		"Choose another image",
	)
	press_choose_catalog = (
		"Нажмите, чтобы найти каталог.",
		"Click to find a catalog.",
	)
	new_mf_confirm = (
		"Создание каталога может занять время: все изображения будут проиндексированы.",
		"Creating the catalog may take a while: all images will be indexed.",
	)
	repair_failed = (
		"Не удалось выполнить восстановление каталога",
		"Failed to restore the catalog",
	)
	reindex_warning = (
		"Восстановление запущено. Индексация изображений может занять время, пока она идёт, часть изображений может отсутствовать.",
		"Repair started. Image indexing may take a while, and some images may be missing until it finishes.",
	)
	general_settings = (
		"Основные настройки",
		"General settings",
	)
	select_item_to_remove = (
		"Выберите из списка, чтобы удалить",
		"Select an item from the list to remove",
	)
	catalog_removed = (
		'Каталог "{mf_alias}" удалён.',
		'Catalog "{mf_alias}" removed.',
	)
	data_storage_title = (
		"Данные и память",
		"Data and Storage",
	)
	data_storage_descr = (
		"Размер каталогов с индексированными изображениями.",
		"Size of directories containing indexed images.",
	)
	free_space = (
		"Свободное место",
		"Free space",
	)
	reclaimable_space = (
		"Можно очистить",
		"Can be freed",
	)
	clean_space = (
		"Освободить место",
		"Free up space",
	)
	clean_space_confirm = (
		"Освободить место ({size})? Это безопасно и не затронет данные.",
		"Free up space ({size})? This is safe and won't affect your data.",
	)
	catalog_sort = (
		"Сортировка каталогов",
		"Catalog order",
	)
	drag_to_change_order = (
		"Перетащите, чтобы изменить порядок",
		"Drag to change their order",
	)
	sort_alphabetically = (
		"По алфавиту",
		"Alphabetical",
	)
	changes_saved = (
		"Изменения сохранены",
		"Changes saved",
	)
	import_progress = (
		"Импорт каталога",
		"Importing catalog",
	)
	import_error = (
		"Ошибка импорта",
		"Import error",
	)
	rename_catalog_confirm = (
		"Переименовать каталог?",
		"Rename the catalog?",
	)
	new_name_catalog = (
		"Новое имя каталога",
		"New directory name",
	)
	new_name_catalog_descr = (
		"Придумайте новое имя для каталога изображений. Имя не может совпадать с уже существующими каталогами.",
		"Enter a new name for the image directory. The name cannot match existing directories.",
	)
	rename_error = (
		"Не могу переименовать каталог.",
		"Unable to rename the directory.",
	)
	rename = (
		"Переименовать",
		"Rename",
	)
	removing_catalog = (
		"Удаление каталога",
		"Catalog is removing",
	)
	renaming_catalog = (
		"Переименование каталога",
		"Renaming catalog",
	)
	show_root_name = (
		"Показывать название каталога под датой",
		"Show catalog name below the date",
	)
	on = (
		"Вкл.",
		"On",
	)
	off = (
		"Выкл.",
		"Off",
	)
	choose = (
		"Выбрать",
		"Choose",
	)
	yes = (
		"Да",
		"Yes",
	)
	connected = (
		"Подключено",
		"Connected",
	)
	catalog_path_is_correct = (
		"Каталог указан правильно",
		"The catalog path is correct",
	)
	change_catalog_path = (
		"Изменить путь к каталогу",
		"Change catalog path",
	)
	x_new_images = (
		"{count} новых, нажмите, чтобы показать",
		"{count} new, click to show",
	)
	new = (
		"Новые",
		"New",
	)
	close_settings = (
		"Закрыть настройки",
		"Close settings"
	)
	close_filters = (
		"Закрыть фильтры",
		"Close filters"
	)
	close_calendar = (
		"Закрыть календарь",
		"Close calendar"
	)
	exit = (
		"Выход",
		"Exit"
	)
	exit_the_application = (
		"Выйти из приложения?",
		"Exit the application?",
	)
	auto_updates_on = (
		"Автообновление включено",
		"Auto-update enabled"
	)
	auto_updates_off = (
		"Автообновление выключено",
		"Auto-update disabled"
	)
	auto_updates_descr = (
		'Новые изображения ищутся и индексируются автоматически. '
		'Чтобы проверить наличие новых изображений вручную, откройте '
		'каталог и нажмите "Искать новые изображения" на свободном '
		'месте.',
		'New images are searched for and indexed automatically. '
		'To check for new images manually, open the folder and click '
		'"Search for new images" in an empty area.'
	)
	scan_all_catalogs = (
		"Сканировать все каталоги",
		"Scan all catalogs",
	)

	scan_current_catalog = (
		"Сканировать текущий каталог",
		"Scan current catalog",
	)
	new_images_count = (
		"Новые изображения ({count})",
		"New images ({count})",
	)
	not_found = (
		"Не найдено",
		"Not found"
	)
	not_found_descr = (
		"Эти слова не совпали ни с одним файлом в текущей папке",
		"These words did not match any file in the current folder"
	)
	not_found_count = (
		"Не найдено ({count})",
		"Not found ({count})"
	)
	start_search = (
		"Начать поиск",
		"Start searching"
	)
	list_view = (
		"Список",
		"List view"
	)
	grid_one = (
		"Сетка 1",
		"Grid 1"
	)
	grid_two = (
		"Сетка 2",
		"Grid 2"
	)