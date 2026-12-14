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
		CALLBACKS.append(weakref.WeakMethod(callback))
		callback()

	@classmethod
	def _update_widgets(cls):
		alive = []
		for callback_ref in CALLBACKS:
			callback = callback_ref()
			if callback is None:
				continue
			try:
				callback()
				alive.append(callback_ref)
			except RuntimeError:
				pass
		CALLBACKS[:] = alive

	file_size = ("Размер", "Size")
	info = ("Инфо", "Info")
	loading = ("Загрузка...", "Loading...")
	file_loading = ("Загрузка файлов", "Loading files")
	no_photo = ("Нет фотографий", "No photos")
	open_settings_window = ("Открыть настройки", "Open settings window")
	paste = ("Вставить (⌘ + V)", "Paste (⌘ + V)")
	scan_folder = (
		"Искать изображения в каталоге",
		"Scan catalog for images"
	)
	update_grid = ("Обновить", "Update")
	reset = ("Сбросить", "Reset")
	reset_all = ("Сбросить всё", "Reset all")
	resol = ("Разрешение", "Resolution")
	reveal_in_finder = ("Показать в Finder", "Reveal in Finder")
	save_to_downloads = ("Сохранить в папку «Загрузки»", "Save to Downloads")
	search = ("Поиск", "Search")
	settings = ("Настройки", "Settings")
	catalog_settings = ("Настройки каталога", "Catalog settings")
	total_files = ("Всего файлов", "Total files")
	type_ = ("Тип", "Type")
	open = ("Открыть", "Open")
	delete = ("Удалить", "Remove")
	copy_name = ("Скопировать имя", "Copy filename")
	copy_names = ("Скопировать имена объектов", "Copy object names")
	attention = ("Внимание!", "Warning!")
	remove_file_title = ("Безвозвратное удаление", "Permanent deletion")
	remove_file_question = ("Вы действительно хотите безвозвратно удалить этот файл?", "Are you sure you want to permanently delete this file?")
	remove_files_question = ("Вы действительно хотите безвозвратно удалить выбранные файлы?", "Are you sure you want to permanently delete these files?")
	theme = (
		"Тема оформления",   # ru
		"Appearance",        # en
	)
	theme_dark = ("Тёмная", "Dark")
	theme_light = ("Светлая", "Light")
	theme_auto = ("Авто", "Auto")
	cut = ("Вырезать (⌘ + X)", "Cut (⌘ + X)")
	filters = ("Фильтры", "Filters")
	catalog = ("Каталог", "Catalog")
	folder = ("Каталог изображений", "Image catalog")
	catalog_unavailable = (
		"Каталог не найден",   # ru, индекс 0
		"Catalog not found",   # en, индекс 1
	)
	catalog_available = (
		"Каталог найден",   # ru, индекс 0
		"Catalog found",   # en, индекс 1
	)
	open_default = ("Открыть по умолчанию", "Open by default")
	default_setting = ("Настройки по умолчанию", "Default settings")
	open_in = ("Открыть в приложении", "Open in application")
	alias_immutable = (
		"Имя каталога",
		"Catalog name"
	)
	save = ("Сохранить", "Save")
	save_changes_text = ("Сохранить изменения", "Save changes")
	new_catalog = ("Новый каталог", "New catalog")
	catalog_name = ("Имя", "Catalog")
	enter_alias_warning = (
		"Пожалуйста, введите имя. Это поле не может быть пустым.",
		"Please enter a name. This field cannot be left blank."
	)
	select_catalog_path = (
		"Для продолжения работы необходимо указать путь к каталогу.",
		"Specify a catalog path to continue.",
	)
	catalog_folder = (
		"Расположение каталога",
		"Catalog location"
	)
	general = ("Основные", "General")
	at_least_one_folder_required = (
		"Нужен хотя бы один каталог с изображениями",
		"At least one image catalog is required"
	)
	images = ("Изображения", "Images")
	menu = ("Меню", "Menu")
	calendar = ("Календарь", "Calendar")
	favorites = ("Избранное", "Favorites")
	connections_list = ("Список подключений", "Connections list")
	servers = ("Серверы", "Servers")
	cancel = ("Отмена", "Cancel")
	confirmation = ("Подтверждение", "Confirmation")
	no_connection = ("Нет подключения", "No connection")
	no_connection_descr = (
		"Каталог недоступен. Подключите сетевой диск или укажите новый путь.\nНедоступные каталоги:",
		"The folder is unavailable. Connect the network drive or specify a new path.\nUnavailable folders:"
	)
	ok = ("ОК", "OK")
	alias = ("Имя", "Name")
	ignore_list = ("Игнор лист", "Ignore list")
	export_catalog = ("Экспортировать каталог", "Export catalog")
	export = ("Экспорт", "Export")
	export_descr = (
		"Экспорт каталога со всеми настройками и индексированными изображениями.",
		"Export the catalog with all settings and indexed images.",
	)
	export_confirm = (
		"Каталог будет экспортирован в \"Загрузки\" в формате zip.",
		"The catalog will be exported to Downloads as a zip file.",
	)
	import_catalog = ("Импортировать каталог", "Import catalog")
	minutes = ("минут", "minutes")
	search_interval = ("Интервал поиска новых изображений", "Interval for checking new images")
	show_system_files = ("Системные файлы в Finder", "System files in Finder")
	lng_menu_rus = ("Русский (Russian)", "Russian (Русский)")
	lng_menu_eng = ("Английский (English)", "English (Английский)")
	language_max = ("Сменить язык (Change language)", "Change language (Сменить язык)")
	erase_data = ("Сбросить все данные", "Reset all data")
	copying = ("Копирование", "Copying")
	text_copied = ("Текст скопирован", "Text copied")
	from_ = ("из", "from")
	in_ = ("в", "in")
	copy_file = ("Копировать файл (⌘ + C)", "Copy file (⌘ + C)")
	copy_files = ("Копировать файлы (⌘ + C)", "Copy files (⌘ + C)")
	copy = ("Cкопировать (⌘ + C)", "Copy (⌘ + C)")
	copy_text = ("Скопировать текст", "Copy text")
	copy_all = ("Копировать все", "Copy all")
	add_to_favorites = ("Добавить в избранное", "Add to favorites")
	remove_from_favorites = ("Удалить из избранного", "Remove from favorites")
	copy_filepath = ("Скопировать путь к файлу", "Copy filepath")
	copy_dirpath = ("Скопировать путь", "Copy path")
	copy_filepaths = ("Скопировать пути к файлам", "Copy file paths")
	add = ("Добавить", "Add")
	add_connection = ("Добавить подключение", "Add connection")
	search_in_catalog = ("Поиск в каталоге", "Search in catalog")
	search_in_mf_alias = ("Поиск в \"{mf_alias}\"", "Search in \"{mf_alias}\"")
	indexing_files = ("Индексация файлов", "Indexing files")
	indexing = ("Индексация", "Indexing")
	changed = ("Изменен", "Changed")
	change = ("Изменить", "Change")
	changed_short = ("Изм.", "Mod.")
	file_name = ("Имя файла", "File name")
	show_about = ("О приложении", "About the app")
	alias_already_exists = (
		"Каталог с таким именем уже существует. Пожалуйста, выберите другое.",
		"A catalog with this name already exists. Please choose a different one."
	)
	image = ("Изображение", "Image")
	sort_by_mod = ("По дате изменения", "Date modified")
	sort_by_recent = ("По дате добавления", "Date added")
	preparing = ("Подготовка", "Preparing")
	save_text_long = (
		"Изменения сохранены. Приложение будет перезапущено.",
		"Changes saved. The application will restart."
	)
	filters_descr = (
		"Фильтры:\n"
		"• Показывают файлы, путь которых содержит указанный текст.\n"
		"• Каждый фильтр вводится с новой строки.\n"
		"Пример:\n"
		"• Добавьте фильтр \".jpg\" и нажмите \"Сохранить\".\n"
		"• В приложении выберите фильтр \".jpg\" — будут показаны все .jpg файлы.",
		"Filters:\n"
		"• Show files whose path contains the specified text.\n"
		"• Enter each filter on a new line.\n"
		"Example:\n"
		"• Add the filter \".jpg\" and click \"Save\".\n"
		"• In the app, select the \".jpg\" filter — all .jpg files will be displayed."
	)
	without_subfolders = ("Без вложенных папок", "Without subfolders")
	hide_digits = ("Скрыть нумерацию", "Hide numbering")
	show_digits = ("Показать нумерацию", "Show numbering")
	expand_all = ("Развернуть всё", "Expand All")
	collapse_all = ("Свернуть всё", "Collapse All")
	data_size = ("Общий объем данных", "Total data size")
	calculating = ("Вычисление", "Calculating")
	repair_errors = (
		"Исправить ошибки",
		"Repair errors"
	)
	app_will_restarted = (
		"Приложение будет перезапущено.",
		"The application will restart."
	)
	remove_folder = (
		"Удалить каталог",
		"Delete catalog"
	)
	reset_filters = (
		"Фильтры по умолчанию",
		"Default filters"
	)
	reset_filters_long = (
		"Фильтры будут сброшены к значениям по умолчанию",
		"All filters will be reset to their default values",
	)
	erase_data_long = (
		"Все кэшированные изображения будут удалены, а настройки приложения "
		"сброшены до значений по умолчанию.",
		"All cached images will be deleted and app settings will be reset "
		"to defaults."
	)
	location = ("Расположение", "Location")
	modified = ("Изменен", "Modified")
	statistic = ("Статистика данных", "Data statistics")
	connect_to_server = ("Подключение к серверу (⌘ + K)", "Connect to server (⌘ + K)")
	connect_to_server_title = ("Подключение к серверу", "Connect to server")
	connect_short = ("Подкл.", "Connect")
	connect = ("Подключиться", "Connect")
	connections = ("Подключения", "Connections")
	server = ("Адрес сервера", "Server address")
	# server_favs = ("Избранные серверы", "Favorites")
	login = ("Логин", "Username")
	password = ("Пароль", "Password")
	upload = ("Загрузить", "Upload")
	clockwise = ("Повернуть по часовой стрелке (⌘ + →)", "Rotate clockwise (⌘ + →)")
	counter_clockwise = ("Повернуть против часовой стрелки (⌘ + ←)", "Rotate counterclockwise (⌘ + ←)")

	replace = ("Замена", "Replace")
	replace_one = ("Заменить", "Replace")
	replace_all = ("Заменить все", "Replace all")
	apply_to_all_files = ("Применить ко всем файлам", "Apply to all files")
	stop = ("Стоп", "Stop")
	replace_existing_files = ("Заменить существующие файлы?", "Replace existing files?")
	file_exists = (
		"Файл с таким именем уже существует", 
		"A file with this name already exists",
	)
	copy_error = (
		"Произошла ошибка при копировании. Пожалуйста, попробуйте ещё раз.",
		"An error occurred while copying. Please try again."
	)
	error = ("Ошибка", "Error")
	next_search = ("Поиск новых изображений через", "Search new images in")
	string_limit = (
		"Длина имени должна составлять от {minim} до {maxim} символов.",
		"The name must be between {minim} and {maxim} characters long.",
	)
	valid_message = (
		"Имя может содержать только русские и английские буквы, "
		"цифры и пробелы.",
		"The name may contain only Russian and English letters, "
		"digits, and spaces.",
	)
	folder_name_full = (
		"Уникальное имя от {minim} до {maxim} символов.",
		"A unique name, {minim}–{maxim} characters.",
	)
	update_thumb = (
		"Обновить изображение",
		"Update image"
	)
	update_thumbs = (
		"Обновить изображения",
		"Update images"
	)
	edit = (
		"Редактировать",
		"Edit"
	)
	edit_connection = (
		"Редактировать подключение",
		"Edit connection"
	)
	confirm_delete = (
		"Вы уверены, что хотите удалить данные этого сервера?",
		"Are you sure you want to delete this server's data?",
	)
	confirm = (
		"Подтвердить",
		"Confirm"
	)
	show_in_folder = (
		"Перейти к папке",
		"Go to folder"
	)
	path_hint_texts = (
		"Перетащите папку сюда или выберите её вручную.",
		"Drag a folder here or choose one manually."
	)
	access_error_text = (
		"Нет доступа к папке с изображениями.",
		"Unable to access the image folder."  # Более технически точно
	)
	network_error_text = (
		"Нет подключения к диску или указан неверный путь к каталогу.",
		"The drive is unavailable or the catalog path is invalid."
	)
	hide_digits_full = (
		"Скрывает числовые префиксы только у папок первого уровня. Нумерация вложенных подпапок сохраняется.",
		"Hides numeric prefixes for top-level folders only. Numbering of nested subfolders remains unchanged."
	)
	confirm_mf_path = (
		"Вы уверены, что указали правильный путь?"
		"\nНеверный путь приведёт к удалению всего каталога.",
		"Are you sure you specified the path correctly?"
		"\nAn incorrect path will result in the deletion of the entire directory.",
	)
	progress = (
		"Прогресс",
		"Progress"
	)
	image_search = (
		"Поиск изображений",
		"Image search"
	)
	start = (
		"Старт",
		"Start"
	)
	image_search_drop = (
		"Перетащите сюда цветное изображение.",
		"Drop a color image here."
	)
	close = (
		"Закрыть",
		"Close"
	)
	got_it = (
		"Понятно",
		"Got it"
	)
	only_color = (
		"Поддерживаются только цветные изображения.",
		"Only color images are supported."
	)
	accuracy = (
		"Точность",
		"Accuracy"
	)
	upload_list = (
		"Список загружаемых файлов",
		"Upload list"
	)
	dest_folder = (
		"Папка назначения",
		"Destination folder",
	)
	allow = (
		"Разрешить",
		"Allow"
	)

	deny = (
		"Запретить",
		"Deny"
	)
	dangerous_text = (
		# [0] Русская версия
		"Мы обнаружили подозрительные действия.\n"
		"Будет удалено {} изображений.\n"
		"Вероятно, путь к каталогу указан неправильно.\n"
		"• Нажмите \"Запретить\", если вы изменили путь к каталогу изображений.\n"
		"• Нажмите \"Разрешить\", если вы не совершали никаких действий.\n"
		"Для вопросов свяжитесь с нами:\n"
		"- Telegram: @evlosh\n"
		"- Email: evlosh@gmail.com",

		# [1] Английская версия
		"Suspicious activity detected.\n"
		"{} images will be deleted.\n"
		"The directory path is likely incorrect.\n"
		"• Click \"Deny\" if you have changed the image directory path.\n"
		"• Click \"Allow\" if you have not taken any action.\n"
		"If you have any questions, please contact us:\n"
		"- Telegram: @evlosh\n"
		"- Email: evlosh@gmail.com"
	)

	sort_standart = (
		"Стандартная сортировка",
		"Default sorting"
	)
	sort_alphabet = (
		"Сортировка по алфавиту",
		"Alphabetical sorting"
	)
	show_together = (
		"Показать вместе",
		"Show together"
	)

	app_lang = (
		"Язык приложения",
		"Application language"
	)
	rus = (
		"Русский",
		"Russian"
	)
	eng = (
		"Английский",
		"English"
	)
	choose_period = ("Выбрать период", "Choose period")
	find_catalog = ("Найти каталог", "Find folder")
	choose_folder = ("Выбрать папку", "Choose folder")
	chosen_folder = ("Выбранная папка", "Chosen folder")
	no_catalog_path = ("Папка не выбрана", "Folder not selected")
	ok_catalog_path = ("Папка выбрана", "Folder selected")
	auto_name = ("Подобрать свободное имя", "Suggest a free name")
	period = ("Период", "Period")
	selected_dates = ("Выбранные даты", "Selected dates")
	all_time = ("За все время", "All time")
	all_images = ("Все изображения", "All images")
	from_text = ("С", "From")
	to_text = ("По", "To")
	not_selected = ("Не выбрано", "Not set")
	selected = ("Выбрано", "Selected")

	# Пресеты меню
	preset_today = ("Сегодня", "Today")
	preset_yesterday = ("Вчера", "Yesterday")
	preset_week = ("За неделю", "Past week")
	preset_two_weeks = ("За две недели", "Past two weeks")
	preset_month = ("За месяц", "Past month")
	preset_year = ("За год", "Past year")
	active_filters = ("Активные фильтры", "Active filters")
	no = ("Нет", "No")
	folders = (
		"Папки",
		"Folders"
	)
	sort = (
		"Сортировка",
		"Sort"
	)
	updating = (
		"Обновление",
		"Updating"
	)
	clear_tags = (
		"Очистить все",
		"Clear all"
	)
	apply = (
		"Применить",
		"Apply"
	)
	tag_management = (
		"Управление тегами",
		"Tag Management",
	)
	dates_management = (
		"Управление датами",
		"Date management"
	)
	remove_tag_question = (
		"Вы уверены, что хотите удалить этот тег из приложения навсегда?",
		"Are you sure you want to permanently delete this tag from the app?"
	)
	remove_tag_confirm = (
		"Удалить тег",
		"Remove tag"
	)
	new_tag = (
		"Новый тег",
		"New tag"
	)
	input_text = (
		"Введите текст",
		"Enter text"
	)
	new_tag_desc = (
		"Придумайте название для нового тега",
		"Choose a name for the new tag"
	)
	recover_tags = (
		"Восстановить теги",
		"Restore default tags"
	)
	standart_tags = (
		"Стандартные теги",
		"Standard tags"
	)
	user_tags = (
		"Пользовательские теги",
		"User tags"
	)
	enhance = (
		"Улучшить",
		"Enhance"
	)
	enhance_text = (
		"Улучшить текст",
		"Enhance text"
	)
	text_search_descr = (
		"Поиск изображений по имени файла. Чтобы найти несколько, перечислите имена через запятую или с новой строки.",
		"Find images by file name. To find several, list the names separated by commas or line breaks."
	)
	text_search = (
		"Текстовый поиск",
		"Text editor"
	)
	find_matches = (
		"Найти совпадения",
		"Find matches"
	)
	image_search_descr = (
			"Поиск по цветовой гистограмме.",
			"Color histogram search."
		)
	accuracy_descr = (
			"Чем выше точность, тем меньше результатов.",
			"Higher accuracy returns fewer results."
	)
	please_wait = (
		"Пожалуйста, подождите.",
		"Please wait."
	)
	hide = (
		"Скрыть",
		"Hide"
	)
	done = (
		"Готово",
		"Done"
	)
	start_date = (
		"Дата начала",
		"Start date",
	)

	end_date = (
		"Дата окончания",
		"End date",
	)
	text_input = (
		"Ввод текста",
		"Text input"
	)
	skip = (
		"Пропустить",
		"Skip"
	)
	upload_files_description = (
		"Файлы загрузятся в папку:",
		"Files will be uploaded to:",
	)
	upload_files = (
		"Загрузка файлов",
		"Upload files"
	)
	# 1 файл (например: 1, 21, 31, 101)
	chosen_x_files = (
		"Выбран {files_count} файл",
		"{files_count} file selected",
	)

	# 2-4 файла (например: 2, 3, 4, 22, 33)
	chosen_xx_files = (
		"Выбрано {files_count} файла",
		"{files_count} files selected",
	)

	# 5-20 файлов (например: 0, 5, 11, 19, 20, 25)
	chosen_xxx_files = (
		"Выбрано {files_count} файлов",
		"{files_count} files selected",
	)
	keep_both = (
		"Оставить оба",
		"Keep both"
	)
	keep_all = (
		"Оставить все",
		"Keep all"
	)
	server_alias_placeholder = (
		"Подключение 1",
		"Connection 1",
	)
	active = (
		"Активен",
		"Active"
	)
	inactive = (
		"Неактивен",
		"Inactive"
	)
	folder_name = (
		"Имя папки",
		"Folder name"
	)
	ignore_list_descr_short = (
		"Папки из игнор-листа не индексируются: их изображения не кешируются и не отображаются. Добавлять и удалять папки можно в левом меню или через кнопку «Открыть список».",
		"Folders in the ignore list are not indexed: their images are not cached or shown. You can add and remove folders in the left menu or via the «Open list» button."
	)
	list_empty = (
		"Список пуст",
		"The list is empty",
	)
	ignore_list_remove_confirm = (
		"Удалить этот элемент из игнор листа?",
		"Remove this item from the ignore list?",
	)
	servers_description = (
		"Добавляйте и сохраняйте данные SMB-серверов так же, как в macOS. "
		"Выберите сервер и нажмите «Подключиться» для быстрого монтирования диска. "
		"Поддерживаются только SMB-подключения.",

		"Add and save SMB server details just like in macOS. "
		"Select a server and click “Connect” to quickly mount the disk. "
		"Only SMB connections are supported.",
	)
	search_placeholder_texts = (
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
	view = (
		"Вид",
		"View"
	)
	# «Выделено N объект(ов)»: префикс и три формы для русского, две для английского
	selected_prefix = (
		"Выделено",
		"Selected",
	)
	selected_objects_one = (
		"объект",
		"object",
	)
	selected_objects_few = (
		"объекта",
		"objects",
	)
	selected_objects_many = (
		"объектов",
		"objects",
	)
	add_folder = (
		"Добавить папку",
		"Add folder"
	)
	catalog_reindex_warning = (
		"Информация о каталоге будет очищена, изображения будут заново проиндексированы. Это может занять время.",
		"The catalog information will be cleared, and images will be re-indexed. This may take some time."
	)
	catalog_delete_warning = (
		"Каталог будет полностью удален из приложения. Файлы на диске останутся без изменений.",
		"The catalog will be completely removed from the application. Files on disk will remain unchanged."
	)
	unsaved_changes = (
		"Есть несохраненные изменения",
		"There are unsaved changes"
	)
	status_no_changes = (
		"Изменений нет",
		"No changes"
	)
	open_thumb = (
		"Открыть миниатюру",
		"Open thumbnail"
	)
	reveal_thumb = (
		"Показать миниатюру в Finder",
		"Reveal thumbnail in Finder"
	)
	unsaved_changes_confirm = (
		"Есть несохраненные изменения.",  # ru
		"There are unsaved changes.",  # en
	)
	cancel_changes = (
		"Отменить изменения",  # ru
		"Cancel changes",  # en
	)
	go_back = (
		"Вернуться",  # ru
		"Go back",  # en
	)
	keep_editing = (
		"Продолжить редактирование",
		"Keep editing"
	)
	do_not_save = (
		"Не сохранять",  # ru
		"Do not save",  # en
	)
	alias_ok = (
		"Имя свободно.",
		"Name is free."
	)
	alias_taken = (
		"Имя занято",
		"Name is taken"
	)
	alias_taken_long = (
		'Каталог "{mf_alias}" уже есть. Укажите другое имя для импортируемого каталога.',
		'The directory "{mf_alias}" already exists. Please specify a different name for the imported directory.',
	)
	open_list = (
		"Открыть список",
		"Open list"
	)
	add_ignore_list = (
		"Добавить в игнор лист",
		"Add to ignore list"
	)
	remove_from_ignore_list = (
		"Удалить из игнор листа",
		"Remove from ignore list"
	)
	folder_in_ignore_list = (
		"Папка в игнор листе",
		"Folder in ignore list"
	)
	stop_list_updated = (
		"Игнор лист обновлен. Пожалуйста, подождите, пока изображения будут проиндексированы.",
		"Ignore list updated. Please wait while the images are indexed."
	)
	mf_created = (
		"Каталог \"{mf_alias}\" создан. Пожалуйста, подождите, пока изображения будут проиндексированы.",
		"Catalog \"{mf_alias}\" created. Please wait while the images are indexed."
	)
	catalog_was_moved = (
		"Каталог с изображениями был перемещен, переименован или диск с каталогом был отключен.",
		"The image catalog was moved, renamed, or the drive containing it was disconnected."
	)
	catalog_was_found = (
		"Найден каталог с изображениями. Убедитесь, что путь к каталогу указан правильно, или укажите другой путь к каталогу.",
		"An image catalog was found. Make sure the catalog path is correct, or specify a different catalog path."
	)
	make_sure_path = (
		"Убедитесь, что вы указали тот же каталог. Если каталог указан неправильно, все кэшированные изображения будут удалены и добавлены новые из другого каталога.",
		"Make sure you specify the same directory. If the directory is wrong, all cached images will be deleted and new ones added from the other directory.",
	)
	repair_catalog_warn = (
		"Изображения в каталоге будут проиндексированы заново. Это может занять некоторое время. Приложение перезапустится.",
		"Images in the catalog will be re-indexed. This may take some time. The app will restart.",
	)
	remove_catalog_warn = (
		"Каталог будет удалён из приложения. Файлы на диске не будут затронуты.",
		"The catalog will be removed from the app. Files on disk will not be affected.",
	)

	catalog_mismatch_text = (
		"Вы уверены, что правильно указали каталог? Все изображения в каталоге будут удалены и заново проиндексированы. Это может занять время.",
		"Are you sure you specified the correct catalog? All images in the catalog will be deleted and re-indexed. This may take some time."
	)
	partial_reset_title = ("Частичный сброс", "Partial reset")
	rescan_folder_description = (
		"Каталог будет просканирован заново. Используйте, если часть изображений не отображается.",
		"The folder will be scanned again. Use this if some images are missing.",
	)
	reset_cache_title = ("Полный сброс", "Full reset")
	reset_cache_description = (
		"Все кешированные изображения будут проиндексированы заново. Используйте при серьёзных ошибках.",
		"All cached images will be re-indexed. Use this if there are serious errors.",
	)
	reset_all_description = (
		"Будут удалены все настройки приложения, а также все каталоги и кэшированные изображения. Изображения на диске не будут тронуты.",   # ru, индекс 0
		"All app settings, all catalogs and cached images will be deleted. Images on disk will not be touched.",   # en, индекс 1
	)
	search_window = (
		"Окно поиска",
		"Search window"
	)
	choose_another_image = (
		"Выбрать другое изображение",
		"Choose another image"
	)
	press_choose_catalog = (
		"Нажмите, чтобы найти каталог.",   # ru
		"Click to find a catalog.", 
	)
	new_mf_confirm = (
		"Создание каталога может занять время: все изображения будут проиндексированы.",
		"Creating the catalog may take a while: all images will be indexed."
	)
	remove_catalog_failed = (
		"Не удалось удалить каталог",
		"Remove catalog failed"
	)
	repair_failed = (
		"Не удалось выполнить восстановление каталога",
		"Failed to restore the catalog"
	)
	reindex_warning = (
		"Восстановление запущено. Индексация изображений может занять время, пока она идёт, часть изображений может отсутствовать.",
		"Repair started. Image indexing may take a while, and some images may be missing until it finishes."
	)
	upload_win = (
		"Окно загрузки",
		"Upload window"
	)
	general_settings = (
		"Основные настройки",
		"General settings"
	)
	new_catalog_descr = (
			"Каталог с изображениями будет проиндексирован для быстрого поиска и просмотра.",
			"The image catalog will be indexed for fast searching and browsing.",
		)
	settings_saved = (
		"Настройки сохранены",   # ru
		"Settings saved",        # en
	)
	select_item_to_remove = (
		"Выберите из списка, чтобы удалить",   # ru
		"Select an item from the list to remove",   # en
	)

	catalog_removed = (
		"Каталог \"{mf_alias}\" удалён.",   # ru
		"Catalog \"{mf_alias}\" removed.",  # en
	)
	data_storage_title = (
			"Данные и память",
			"Data and Storage"
		)
	data_storage_descr = (
		"Размер каталогов с индексированными изображениями.",
		"Size of directories containing indexed images."
	)
	free_space = (
		"Свободное место",
		"Free space"
	)
	reclaimable_space = (
		"Можно очистить",
		"Can be freed"
	)
	clean_space = (
		"Освободить место",
		"Free up space"
	)
	clean_space_confirm = (
		"Освободить место ({size})? Это безопасно и не затронет данные.",
		"Free up space ({size})? This is safe and won't affect your data.",
	)
	catalog_sort = (
		"Сортировка каталогов",
		"Catalog order",
	)

	catalog_sort_descr = (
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
	success = (
		"Успешно",
		"Success"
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
		"Rename the catalog?"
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
	rename_catalog = (
		"Переименовать каталог",
		"Rename catalog"
	)
	rename = (
		"Переименовать",
		"Rename"
	)
	removing_catalog = (
		"Удаление каталога",
		"Catalog is removing"
	)
	renaming_catalog = (
		"Переименование каталога",
		"Renaming catalog"
	)
	advanced_info = (
		"Дополнительная информация",
		"Advanced info"
	)
	advanced_info = (
		"Показывать название каталога под датой",
		"Show catalog name below the date",
	)
	show = (
		"Вкл.",
		"On"
	)
	not_show = (
		"Выкл.",
		"Off"
	)
	choose = (
		"Выбрать",
		"Choose"
	)
	rescan_all = (
		"Искать изображения",
		"Find images"
	)
	rescan_all_descr = (
		"Ищу новые изображения во всех каталогах",
		"Searching for new images in all catalogs",
	)
	yes = (
		"Да",
		"Yes"
	)
	connected = (
		"Подключено",
		"Connected"
	)
	catalog_path_is_correct = (
		"Каталог указан правильно",
		"The catalog path is correct"
	)
	change_path = (
		"Изменить путь к каталогу",
		"Change catalog path"
	)
	catalog_path_empty = (
		"Путь к каталогу не указан",
		"The catalog path is not specified"
	)
	x_new_images = (
			"{count} новых, нажмите, чтобы показать",
			"{count} new, click to show"
		)
	new = (
		"Новые",
		"New"
	)