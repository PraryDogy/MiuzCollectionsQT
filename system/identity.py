import os
import random

import sqlalchemy

from .database import Thumbs
from .items import Mf

MATCH_THRESHOLD = 80
SAMPLE_SIZE = 500
PROBE_SIZE = 20       # сколько файлов в пробе
PROBE_MARGIN = 30     # проба отбрасывает кандидата, если отстаёт от порога на столько


class CatalogIdentity:
	"""
	Проверка, тот ли это каталог, что был сохранён в БД.
	Сравниваются размеры файлов выборки из БД на новом корне.
	"""

	@staticmethod
	def sample_db_images(engine: sqlalchemy.Engine, mf_alias: str) -> list[tuple[str, int]]:
		"""Непрерывный кусок записей каталога в случайном месте. Без ORDER BY random()."""
		with engine.connect() as conn:
			total = conn.execute(
				sqlalchemy.select(sqlalchemy.func.count())
				.select_from(Thumbs.table)
				.where(Thumbs.mf_alias == mf_alias)
			).scalar_one()
			if total == 0:
				return []
			offset = random.randrange(max(1, total - SAMPLE_SIZE + 1))
			stmt = (
				sqlalchemy.select(Thumbs.rel_img_path, Thumbs.size)
				.where(Thumbs.mf_alias == mf_alias)
				.order_by(Thumbs.id)
				.offset(offset)
				.limit(SAMPLE_SIZE)
			)
			return [(rel, size) for rel, size in conn.execute(stmt)]

	@staticmethod
	def match_percent(mf: Mf, sample: list[tuple[str, int]]) -> int:
		if not sample:
			return 100
		matched = 0
		for rel_path, size in sample:
			try:
				st = os.stat(mf.create_abs_path(rel_path))
			except OSError:
				continue
			if int(st.st_size) == size:
				matched += 1
		return matched * 100 // len(sample)

	@staticmethod
	def passes_probe(mf: Mf, sample: list[tuple[str, int]]) -> bool:
		"""False, если по первым PROBE_SIZE файлам кандидат явно не подходит."""
		percent = CatalogIdentity.match_percent(mf, sample[:PROBE_SIZE])
		return percent >= MATCH_THRESHOLD - PROBE_MARGIN