# system/display_profile.py
import ctypes
import ctypes.util
import io
import os

import numpy as np
from PIL import Image, ImageCms

P3_FALLBACK = "/System/Library/ColorSync/Profiles/Display P3.icc"


def _load_frameworks():
	cg = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreGraphics"))
	cf = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreFoundation"))

	cg.CGMainDisplayID.restype = ctypes.c_uint32
	cg.CGDisplayCopyColorSpace.restype = ctypes.c_void_p
	cg.CGDisplayCopyColorSpace.argtypes = [ctypes.c_uint32]
	cg.CGColorSpaceCopyICCData.restype = ctypes.c_void_p
	cg.CGColorSpaceCopyICCData.argtypes = [ctypes.c_void_p]

	cf.CFDataGetLength.restype = ctypes.c_long
	cf.CFDataGetLength.argtypes = [ctypes.c_void_p]
	cf.CFDataGetBytePtr.restype = ctypes.c_void_p
	cf.CFDataGetBytePtr.argtypes = [ctypes.c_void_p]
	cf.CFRelease.argtypes = [ctypes.c_void_p]
	return cg, cf


def _read_main_display_icc() -> bytes | None:
	"""ICC-профиль главного дисплея через CoreGraphics. None, если не удалось."""
	try:
		cg, cf = _load_frameworks()
	except (OSError, TypeError):
		return None

	space = cg.CGDisplayCopyColorSpace(cg.CGMainDisplayID())
	if not space:
		return None
	try:
		data = cg.CGColorSpaceCopyICCData(space)
		if not data:
			return None
		try:
			length = cf.CFDataGetLength(data)
			ptr = cf.CFDataGetBytePtr(data)
			return ctypes.string_at(ptr, length)
		finally:
			cf.CFRelease(data)
	finally:
		cf.CFRelease(space)


def _read_fallback_icc() -> bytes | None:
	if os.path.exists(P3_FALLBACK):
		with open(P3_FALLBACK, "rb") as f:
			return f.read()
	return None


class DisplayColor:
	"""Хранит профиль экрана и кэшированные объекты ImageCms."""

	def __init__(self):
		self._srgb = ImageCms.createProfile("sRGB")
		self._icc: bytes | None = None
		self._dst = None
		self.source: str = "none"   # откуда взят профиль: coregraphics / fallback / none
		self.refresh()

	def refresh(self):
		"""Перечитать профиль (старт приложения, смена монитора)."""
		icc = _read_main_display_icc()
		if icc:
			self.source = "coregraphics"
		else:
			icc = _read_fallback_icc()
			self.source = "fallback" if icc else "none"

		self._icc = icc
		self._dst = ImageCms.ImageCmsProfile(io.BytesIO(icc)) if icc else None
		# print(f"display profile source: {self.source}", flush=True)

	@property
	def icc(self) -> bytes | None:
		return self._icc

	def srgb_to_display(self, arr: np.ndarray) -> np.ndarray:
		"""uint8 RGB в sRGB -> uint8 RGB в профиле экрана. Без профиля массив не меняется."""
		if self._dst is None:
			return arr
		out = ImageCms.profileToProfile(
			Image.fromarray(arr), self._srgb, self._dst, outputMode="RGB"
		)
		return np.asarray(out, dtype=np.uint8)


display_color = DisplayColor()