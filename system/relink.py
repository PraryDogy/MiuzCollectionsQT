import os
import re

from .identity import MATCH_THRESHOLD, CatalogIdentity
from .items import Mf

VOLUMES_ROOT = "/Volumes"
MAX_INDEX = 9
SEPARATORS = ("-", " ", "_")
_SUFFIX_RE = re.compile(r"^(?P<base>.+?)(?:[ _-]\d+)?$")


def volume_variants(volume: str) -> list[str]:
	"""'Shares-1' -> 'Shares', 'Shares 1', 'Shares_1', 'Shares-2' ... Текущее имя не включается."""
	m = _SUFFIX_RE.match(volume)
	base = m.group("base") if m else volume
	variants = [base]
	for k in range(1, MAX_INDEX + 1):
		variants += [f"{base}{sep}{k}" for sep in SEPARATORS]
	return [v for v in variants if v != volume]


def candidate_roots(mf_path: str) -> list[str]:
	"""Тот же внутренний путь на других вариантах тома, которые существуют на диске."""
	parts = mf_path.split(os.sep)   # '/Volumes/Shares/Gallery' -> ['', 'Volumes', 'Shares', 'Gallery']
	if len(parts) < 3 or parts[1] != "Volumes":
		return []
	volume, rest = parts[2], parts[3:]
	result = []
	for variant in volume_variants(volume):
		candidate = os.path.join(VOLUMES_ROOT, variant, *rest)
		if os.path.isdir(candidate):
			result.append(candidate)
	return result


def find_relinked_root(alias: str, mf_path: str, engine) -> tuple[str, int] | None:
	"""
	Новый корень каталога или None. Работает только если текущий путь недоступен.
	Критерий тот же, что у сканера: выборка изображений из БД на кандидате.
	"""
	if os.path.isdir(mf_path):
		return None
	candidates = candidate_roots(mf_path)
	if not candidates:
		return None
	sample = CatalogIdentity.sample_db_images(engine, alias)
	if not sample:
		return None   # пустая БД: сравнивать не с чем, иначе любой путь получит 100%
	for candidate in candidates:
		probe = Mf(mf_alias=alias, mf_paths=[candidate], mf_stop_list=[])   # только для проверки
		percent = CatalogIdentity.match_percent(probe, sample)
		if percent >= MATCH_THRESHOLD:
			return candidate, percent
	return None