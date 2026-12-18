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


def find_relinked_root_with_sample(
	alias: str,
	mf_path: str,
	sample: list[tuple[str, int]],
) -> tuple[str, int] | None:
	"""
	Новый корень каталога или None. Выборка передаётся готовой: один запрос к БД на каталог.
	Недоступный путь проверяется здесь же, чтобы не искать тома для рабочего каталога.
	"""
	if not sample or os.path.isdir(mf_path):
		return None
	for candidate in candidate_roots(mf_path):
		probe = Mf(mf_alias=alias, mf_paths=[candidate], mf_stop_list=[])
		if not CatalogIdentity.passes_probe(probe, sample):
			continue
		percent = CatalogIdentity.match_percent(probe, sample)
		if percent >= MATCH_THRESHOLD:
			return candidate, percent
	return None