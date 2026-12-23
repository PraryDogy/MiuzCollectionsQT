# верх system/multiprocess.py
import errno
import os
import traceback
from dataclasses import dataclass
from enum import Enum, auto
from multiprocessing import Process, Queue
from pathlib import Path
from queue import Empty
from time import sleep
from typing import Literal

from cfg import Static

from .items import ImageArrayItem, Mf
from system.display_profile import get_display_color


class BaseProcessWorker:
	_registry = []

	def __init__(self, target: callable, args: tuple):
		super().__init__()
		self.process = Process(target=target, args=(*args, ))
		self._queues: list[Queue] = [a for a in args if hasattr(a, 'put')]
		BaseProcessWorker._registry.append(self)

	def start(self):
		self.process.start()

	def is_alive(self):
		return self.process.is_alive()

	def _is_running(self) -> bool:
		# pid is None, пока процесс не запущен через start()
		return self.process.pid is not None and self.process.is_alive()

	def terminate_join(self):
		"""Корректно останавливает процесс и закрывает очереди."""
		if self._is_running():
			self.process.terminate()
			self.process.join(timeout=0.2)

		if self._is_running():
			self.process.kill()
			self.process.join(timeout=0.2)

		for queue in self._queues:
			queue.close()
			queue.cancel_join_thread()

		if self in BaseProcessWorker._registry:
			BaseProcessWorker._registry.remove(self)

	@staticmethod
	def stop_all():
		for worker in BaseProcessWorker._registry.copy():
			worker.terminate_join()


class ProcessWorker(BaseProcessWorker):
	"""Передает в BaseProcessWorker args + self.proc (Queue)"""
	def __init__(self, target: callable, args: tuple):
		self.process_queue = Queue()
		super().__init__(target, (*args, self.process_queue))



class ImageArrayItemLoader:
	@staticmethod
	def start(src: str, size: int | None, queue: Queue):
		array_item = ImageArrayItem(src)
		array_item.load()
		if array_item.image_array is not None:
			array_item.image_array = get_display_color().srgb_to_display(array_item.image_array)
		if size:
			array_item.resize(size)
		array_item.load_shared_memory()
		queue.put(array_item)
		array_item.shm.close()


class OneFileInfo:
	@staticmethod
	def start(path: str, process_queue: Queue):
		"""Быстрые данные: stat и имя. Выполняется в подпроцессе."""
		try:
			process_queue.put(OneFileInfo._gather_info(path))
		except Exception:
			print("multiprocess one file info error:\n", traceback.format_exc())
			process_queue.put(None)

	@staticmethod
	def start_res(path: str, process_queue: Queue):
		"""Медленное разрешение: отдельный процесс, чтобы не задерживать остальные данные."""
		try:
			image_path = Path(path)
			array_item = ImageArrayItem(image_path)
			array_item.load()
			res = array_item.get_img_res()
			process_queue.put(res)
		except Exception:
			print("multiprocess one file res error:\n", traceback.format_exc())
			process_queue.put(None)

	@staticmethod
	def _gather_info(path: str) -> tuple:
		name = os.path.basename(path)
		_, ext = os.path.splitext(name)
		stats = os.stat(path)

		return (
			name,
			ext.lstrip(".").lower(),
			stats.st_size,
			stats.st_mtime
		)


@dataclass(slots=True)
class CopyTaskItem:
	dst_dir: str
	src_urls: list[str]
	current_percent: int
	copied_bytes: int
	total_bytes: int
	current_file_count: int
	total_file_count: int
	dst_urls: list[str]
	msg: Literal["none", "error", "need_replace", "finished"]
	error_traceback: str = ""


class CopyCommand(Enum):
	REPLACE_ONE = auto()
	REPLACE_ALL = auto()
	SKIP = auto()
	CANCEL = auto()
	KEEP_BOTH = auto()
	KEEP_ALL = auto()


class CopyTaskWorker(BaseProcessWorker):
	def __init__(self, target, args):
		self.process_queue = Queue()
		self.gui_queue = Queue()
		super().__init__(
			target, (*args, self.process_queue, self.gui_queue)
		)

	def replace_one(self):
		self.gui_queue.put(CopyCommand.REPLACE_ONE)

	def replace_all(self):
		self.gui_queue.put(CopyCommand.REPLACE_ALL)

	def skip(self):
		self.gui_queue.put(CopyCommand.SKIP)

	def cancel(self):
		self.gui_queue.put(CopyCommand.CANCEL)

	def keep_both(self):
		self.gui_queue.put(CopyCommand.KEEP_BOTH)

	def keep_all(self):
		self.gui_queue.put(CopyCommand.KEEP_ALL)


class CopyTask:
	@staticmethod
	def start(
		copy_item: CopyTaskItem,
		process_queue: Queue,
		gui_queue: Queue,
	):
		try:
			src_dst_urls = CopyTask.get_another_dir_urls(copy_item)

			copy_item.dst_urls = []
			copy_item.total_bytes = sum(
				src.stat().st_size
				for src, _ in src_dst_urls
				if src.exists()
			)
			copy_item.total_file_count = len(src_dst_urls)

			replace_all = False
			keep_all = False

			for count, (src, dest) in enumerate(src_dst_urls, start=1):
				if src.resolve() == dest.resolve():
					dest = CopyTask.set_count_name(dest)

				if dest.exists() and src.name == dest.name:
					if keep_all:
						dest = CopyTask.set_count_name(dest)

					elif not replace_all:
						copy_item.current_file_count = count
						copy_item.msg = "need_replace"
						process_queue.put(copy_item)

						command = CopyTask.wait_command(gui_queue)

						if command == CopyCommand.CANCEL:
							return

						if command == CopyCommand.SKIP:
							continue

						elif command == CopyCommand.REPLACE_ALL:
							replace_all = True

						elif command == CopyCommand.KEEP_ALL:
							keep_all = True
							dest = CopyTask.set_count_name(dest)

						elif command == CopyCommand.KEEP_BOTH:
							dest = CopyTask.set_count_name(dest)

						elif command != CopyCommand.REPLACE_ONE:
							return

				copy_item.current_file_count = count
				copy_item.msg = "none"
				copy_item.error_traceback = ""
				result = CopyTask.copy_file_with_progress(
					process_queue,
					gui_queue,
					copy_item,
					src,
					dest,
				)

				if result == CopyCommand.CANCEL:
					return

				copy_item.dst_urls.append(str(dest))

			copy_item.current_percent = 100
			copy_item.msg = "finished"
			process_queue.put(copy_item)

		except Exception:
			CopyTask.report_error(copy_item, process_queue)

	@staticmethod
	def report_error(
		copy_item: CopyTaskItem,
		process_queue: Queue,
	):
		copy_item.msg = "error"
		copy_item.error_traceback = traceback.format_exc()
		process_queue.put(copy_item)

	@staticmethod
	def wait_command(gui_queue: Queue):
		while True:
			try:
				return gui_queue.get(timeout=0.1)
			except Empty:
				continue

	@staticmethod
	def check_command(gui_queue: Queue):
		try:
			while True:
				command = gui_queue.get_nowait()

				if command == CopyCommand.CANCEL:
					return command

		except Empty:
			return None

	@staticmethod
	def copy_file_with_progress(
		process_queue: Queue,
		gui_queue: Queue,
		copy_item: CopyTaskItem,
		src: Path,
		dest: Path,
	):
		block = 4 * 1024 * 1024
		# временный файл в той же папке: os.replace атомарен только в пределах одного тома
		tmp = dest.with_name(f".{dest.name}.part")
		written = 0  # сколько байт этого файла уже учтено в copied_bytes

		try:
			with open(src, "rb") as fsrc, open(tmp, "wb") as fdst:
				while True:
					command = CopyTask.check_command(gui_queue)
					if command == CopyCommand.CANCEL:
						raise InterruptedError("Копирование отменено")

					buf = fsrc.read(block)
					if not buf:
						break

					fdst.write(buf)
					written += len(buf)
					copy_item.copied_bytes += len(buf)

					if copy_item.total_bytes:
						percent = (copy_item.copied_bytes * 100) // copy_item.total_bytes
						if percent > copy_item.current_percent:
							copy_item.current_percent = percent
							process_queue.put(copy_item)

				fdst.flush()
				os.fsync(fdst.fileno())

			stat = src.stat()
			os.utime(tmp, ns=(stat.st_atime_ns, stat.st_mtime_ns))
			os.replace(tmp, dest)
			return None  # успех

		except InterruptedError:
			# отмена пользователем: прерываем всю задачу
			CopyTask.remove_tmp(tmp)
			return CopyCommand.CANCEL

		except Exception:
			# ошибка только этого файла: откатываем его байты в прогрессе и идём дальше
			copy_item.copied_bytes -= written
			error = traceback.format_exc()
			cleanup_error = CopyTask.remove_tmp(tmp)
			if cleanup_error:
				error += "\nОшибка удаления временного файла:\n" + cleanup_error

			copy_item.msg = "file_error"
			copy_item.error_traceback = f"Файл: {src}\n{error}"
			process_queue.put(copy_item)

			error = traceback.format_exc()
			print(f"[COPY ERROR] {src} -> {tmp}\n{error}", flush=True)

			return CopyCommand.FILE_ERROR

	@staticmethod
	def remove_tmp(tmp: Path):
		try:
			if tmp.exists():
				tmp.unlink()
		except OSError:
			return traceback.format_exc()
		return None

	@staticmethod
	def get_another_dir_urls(copy_item: CopyTaskItem):
		dst_dir = Path(copy_item.dst_dir)

		return [
			(Path(src), dst_dir / Path(src).name)
			for src in copy_item.src_urls
		]

	@staticmethod
	def set_count_name(path: Path):
		counter = 2
		filename, ext = os.path.splitext(path.name)
		parent = path.parent

		while path.exists():
			path = parent / f"{filename} ({counter}){ext}"
			counter += 1

		return path




class FilesRemover:
	@staticmethod
	def _remove_with_retry(path: str, attempts: int = 5, delay: float = 0.5) -> bool:
		for attempt in range(attempts):
			try:
				os.remove(path)
				return True
			except FileNotFoundError:
				return True  # уже удалён, цель достигнута
			except OSError as e:
				# EBUSY (16) может пройти через несколько секунд
				if e.errno != errno.EBUSY or attempt == attempts - 1:
					print("FilesRemover error:", path, e)
					return False
				sleep(delay)
		return False

	@staticmethod
	def start(paths: list[str], queue: Queue):
		deleted_files = []
		for path in paths:
			if FilesRemover._remove_with_retry(path):
				deleted_files.append(path)
		queue.put(deleted_files)


class UpdateThumb:
	@staticmethod
	def start(mf: Mf, rel_img_paths: list[str], queue: Queue):

		import sqlalchemy

		from .database import Dbase, Properties, Thumbs
		from .utils import Utils
		
		def _write_thumb(abs_img_path: str, abs_thumb_path: str):
			image_item = ImageArrayItem(abs_img_path)
			image_item.load()
			image_item.resize(Static.THUMB_MAX_SIZE)

			result = Utils.write_thumbnail(image_item.image_array, abs_thumb_path)
			if result is None:
				broken_thumbnail = Utils.get_broken_thumbnail()
				Utils.write_thumbnail(broken_thumbnail, abs_thumb_path)
				return broken_thumbnail
			else:
				return image_item.image_array
		
		def _get_values(abs_img_path: str, rel_img_path: str, rel_thumb_path: str):
			try:
				stats = os.stat(abs_img_path)
				size = int(stats.st_size)
				mod = int(stats.st_mtime)
				root = os.path.dirname(rel_img_path)
			except Exception as e:
				print(traceback.format_exc())
				return None
				
			properties = (
				rel_img_path, rel_thumb_path, size, mod, root, mf.mf_alias
			)
			if None in properties:
				return None

			name_key = Utils.make_name_key(rel_img_path)
				
			return {
				Thumbs.rel_img_path.name: rel_img_path,
				Thumbs.rel_thumb_path.name: rel_thumb_path,
				Thumbs.size.name: size,
				Thumbs.birth.name: 0,
				Thumbs.mod.name: mod,
				Thumbs.root.name: root,
				Thumbs.name_key.name: name_key,
				Thumbs.fav.name: 0,
				Thumbs.mf_alias.name: mf.mf_alias
			}

		step = 10
		chunked_rel_img_paths = [
			rel_img_paths[i:i+step] for i in range(0, len(rel_img_paths), step)
		]
		
		for chunk_rel_img_paths in chunked_rel_img_paths:
			values_list: list[dict] = []
			
			for rel_img_path in chunk_rel_img_paths:
				abs_img_path = mf.create_abs_path(rel_img_path)
				abs_thumb_path = mf.create_abs_thumb_path(rel_img_path)
				rel_thumb_path = Mf.get_rel_thumb_path(abs_thumb_path)
				
				thumb = _write_thumb(abs_img_path, abs_thumb_path)
				if thumb is not None:
					result = _get_values(
						abs_img_path, rel_img_path, rel_thumb_path
					)
					if result:
						values_list.append(result)
						item = (rel_img_path, thumb)
						queue.put(item)

			engine = Dbase.create_engine()
			with engine.begin() as conn:
				if chunk_rel_img_paths:
					thumb_ids = (
						sqlalchemy.select(Thumbs.id)
						.where(Thumbs.mf_alias == mf.mf_alias)
						.where(Thumbs.rel_img_path.in_(chunk_rel_img_paths))
					)
					conn.execute(
						sqlalchemy.delete(Properties.table)
						.where(Properties.thumb_id.in_(thumb_ids))
					)
					conn.execute(
						sqlalchemy.delete(Thumbs.table)
						.where(Thumbs.mf_alias == mf.mf_alias)
						.where(Thumbs.rel_img_path.in_(chunk_rel_img_paths))
					)
				if values_list:
					stmt = sqlalchemy.insert(Thumbs.table).values(values_list)
					conn.execute(stmt)