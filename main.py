import flet as ft
import os
import sys
import ctypes.util

from app import PlayerApp

from config import BASE_DIR

_dll_dir = BASE_DIR / "lib"
os.environ["PATH"] = str(_dll_dir) + os.pathsep + os.environ.get("PATH", "")
if hasattr(os, "add_dll_directory") and _dll_dir.is_dir():
	os.add_dll_directory(str(_dll_dir))


def _use_bundled_libmpv():
	names = {
		"win32": ("libmpv-2.dll", "mpv-2.dll", "mpv-1.dll"),
		"linux": ("libmpv.so.2", "libmpv.so.1", "libmpv.so"),
		"darwin": ("libmpv.2.dylib", "libmpv.dylib"),
	}.get(sys.platform, ())

	for name in names:
		library = _dll_dir / name
		if library.is_file():
			original = ctypes.util.find_library
			ctypes.util.find_library = (
				lambda wanted: str(library) if wanted == "mpv" else original(wanted)
			)
			return

_use_bundled_libmpv()

from engine import AudioEngine

def main(page: ft.Page):
	PlayerApp(page)


if __name__ == "__main__":
	ft.run(main)