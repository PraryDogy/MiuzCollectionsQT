#!/usr/bin/env python3
"""
Проверяет, что все обращения Lng.<имя> в файлах widgets/ есть в классе Lng.

Запуск из корня проекта:
    python check_lng.py
    python check_lng.py --lng system/lang.py --widgets widgets
"""
import argparse
import ast
import sys
from pathlib import Path


def load_lng(lng_path: Path) -> tuple[dict[str, int], set[str]]:
	"""
	Читает класс Lng без импорта.
	Возвращает:
	- strings: {имя: количество языков в кортеже}
	- service: методы и служебные атрибуты класса (не строки)
	"""
	tree = ast.parse(lng_path.read_text(encoding="utf-8"), filename=str(lng_path))
	cls = next(
		(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Lng"),
		None,
	)
	if cls is None:
		raise SystemExit(f"Класс Lng не найден в {lng_path}")

	strings: dict[str, int] = {}
	service: set[str] = set()

	for node in cls.body:
		if isinstance(node, ast.Assign):
			for target in node.targets:
				if not isinstance(target, ast.Name):
					continue
				if isinstance(node.value, ast.Tuple):
					strings[target.id] = len(node.value.elts)
				else:
					service.add(target.id)
		elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
			service.add(node.target.id)
		elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
			service.add(node.name)

	return strings, service


class LngUsageVisitor(ast.NodeVisitor):
	"""Собирает обращения к Lng в одном файле."""

	def __init__(self):
		self.direct: list[tuple[str, int]] = []      # Lng.name
		self.by_getattr: list[tuple[str, int]] = []  # getattr(Lng, "name")
		self.dynamic: list[int] = []                 # getattr(Lng, <выражение>)

	def visit_Attribute(self, node: ast.Attribute):
		if isinstance(node.value, ast.Name) and node.value.id == "Lng":
			self.direct.append((node.attr, node.lineno))
		self.generic_visit(node)

	def visit_Call(self, node: ast.Call):
		is_getattr = (
			isinstance(node.func, ast.Name)
			and node.func.id == "getattr"
			and len(node.args) >= 2
			and isinstance(node.args[0], ast.Name)
			and node.args[0].id == "Lng"
		)
		if is_getattr:
			arg = node.args[1]
			if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
				self.by_getattr.append((arg.value, node.lineno))
			else:
				self.dynamic.append(node.lineno)
		self.generic_visit(node)


def main() -> int:
	parser = argparse.ArgumentParser(description="Проверка ключей Lng в widgets/")
	parser.add_argument("--lng", default="system/lang.py", help="путь к файлу с классом Lng")
	parser.add_argument("--widgets", default="widgets", help="папка с интерфейсом")
	args = parser.parse_args()

	lng_path = Path(args.lng)
	widgets_dir = Path(args.widgets)
	if not lng_path.is_file():
		print(f"Не найден файл: {lng_path}")
		return 2
	if not widgets_dir.is_dir():
		print(f"Не найдена папка: {widgets_dir}")
		return 2

	strings, service = load_lng(lng_path)
	problems = 0
	used: set[str] = set()

	# 1. Кортежи должны быть на всех языках одинаковой длины
	lengths = set(strings.values())
	if len(lengths) > 1:
		print(f"{lng_path}: строки с разным количеством языков: {sorted(lengths)}")
		problems += 1

	# 2. Обращения из widgets/
	for py in sorted(widgets_dir.rglob("*.py")):
		try:
			tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
		except SyntaxError as e:
			print(f"{py}: синтаксическая ошибка: {e}")
			problems += 1
			continue

		visitor = LngUsageVisitor()
		visitor.visit(tree)

		for name, line in visitor.direct + visitor.by_getattr:
			used.add(name)
			if name in strings or name in service:
				continue
			print(f"{py}:{line}: Lng.{name} отсутствует в {lng_path.name}")
			problems += 1

		for line in visitor.dynamic:
			print(f"{py}:{line}: getattr(Lng, <вычисляемое имя>), проверить вручную")

	# 3. Строки, которые нигде не используются (только информация)
	unused = sorted(set(strings) - used)
	if unused:
		print(f"\nНе используются в widgets/ ({len(unused)}). Могут использоваться в других папках:")
		for name in unused:
			print(f"  {name}")

	print(f"\nПроблем: {problems}")
	return 1 if problems else 0


if __name__ == "__main__":
	sys.exit(main())