import ctypes.util
import os
from pathlib import Path
import sys

import flet as ft

if getattr(sys, "frozen", False):
    BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
else:
    BASE_DIR = Path(__file__).resolve().parent

_search_dirs = (BASE_DIR / "lib", BASE_DIR)

for _d in _search_dirs:
    if _d.is_dir():
        os.environ["PATH"] = str(_d) + os.pathsep + os.environ.get("PATH", "")
        if hasattr(os, "add_dll_directory"):
            os.add_dll_directory(str(_d))


def _use_bundled_libmpv():
    names = {
        "win32": ("libmpv-2.dll", "mpv-2.dll", "mpv-1.dll"),
        "linux": ("libmpv.so.2", "libmpv.so.1", "libmpv.so"),
        "darwin": ("libmpv.2.dylib", "libmpv.dylib"),
    }.get(sys.platform, ())

    for directory in _search_dirs:
        for name in names:
            library = directory / name
            if library.is_file():
                original = ctypes.util.find_library
                ctypes.util.find_library = (
                    lambda wanted, lib=str(library): lib if wanted == "mpv" else original(wanted)
                )
                return

_use_bundled_libmpv()

from app import PlayerApp


def main(page: ft.Page):
    PlayerApp(page)


if __name__ == "__main__":
    ft.run(main)