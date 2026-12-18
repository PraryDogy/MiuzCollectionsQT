import os

import sqlalchemy

from .database import Thumbs
from .items import Mf

MATCH_THRESHOLD = 80
SAMPLE_SIZE = 500


class CatalogIdentity:
	"""
	Проверка, тот ли это каталог, что был сохранён в БД.
	Берётся случайная выборка изображений из БД, их относительные пути
	проверяются на новом корне, и сравниваются размеры файлов.
	"""

	@staticmethod
	def sample_db_images(engine: sqlalchemy.Engine, mf_alias: str) -> list[tuple[str, int]]:
		stmt = (
			sqlalchemy.select(Thumbs.rel_img_path, Thumbs.size)
			.where(Thumbs.mf_alias == mf_alias)
			.order_by(sqlalchemy.func.random())
			.limit(SAMPLE_SIZE)
		)
		with engine.connect() as conn:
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