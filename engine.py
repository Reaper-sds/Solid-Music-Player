import ctypes.util
import os
import sys
import time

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

import mpv


class AudioEngine:
    def __init__(self, settings: dict):
        self._mpv = mpv.MPV(video=False, ytdl=False, idle=True)
        self._device = "auto"
        self._volume_limit = 100
        self._has_next = False
        self._started = 0.0

        self.set_replaygain(settings["replaygain"])
        self.set_gapless(settings["gapless"])
        self.set_volume_limit(settings["volume_limit"])
        self.set_exclusive(settings["wasapi_exclusive"])
        self.set_audio_device(settings["audio_device"])

    def _set(self, name: str, value) -> str | None:
        if isinstance(value, bool):
            value = "yes" if value else "no"
        try:
            self._mpv.command("set", name, str(value))
            return None
        except Exception as exc:
            return str(exc) or exc.__class__.__name__

    def terminate(self):
        try:
            self._mpv.terminate()
        except Exception:
            pass

    def list_devices(self) -> list[tuple[str, str]]:
        devices = []
        try:
            for d in self._mpv.audio_device_list or []:
                devices.append((d["name"], d.get("description") or d["name"]))
        except Exception:
            pass
        if not any(name == "auto" for name, _ in devices):
            devices.insert(0, ("auto", "Автовыбор"))
        return devices

    def set_audio_device(self, name: str) -> str | None:
        error = self._set("audio-device", name)
        if error is None:
            self._device = name
        return error

    def set_exclusive(self, enabled: bool) -> str | None:
        error = self._set("audio-exclusive", enabled)
        if error is None:
            self._set("audio-device", self._device)
        return error

    def set_gapless(self, enabled: bool) -> str | None:
        error = self._set("gapless-audio", enabled)
        self._set("prefetch-playlist", enabled)
        return error

    def set_replaygain(self, mode: str) -> str | None:
        return self._set("replaygain", mode)

    def set_volume_limit(self, limit: int) -> str | None:
        self._volume_limit = limit
        error = self._set("volume-max", max(100, limit))
        if self.volume > limit:
            self.volume = limit
        return error

    def play(self, path: str, next_path: str | None = None):
        self._mpv.play(path)
        self._mpv.pause = False
        self._started = time.monotonic()
        self._has_next = False
        if next_path:
            self._queue(next_path)

    def set_next(self, path: str | None):
        if not self.is_loaded:
            return
        if self._has_next:
            if self._mpv.playlist_pos != 0:
                return
            self._mpv.playlist_remove(1)
            self._has_next = False
        if path:
            self._queue(path)

    def _queue(self, path: str):
        self._mpv.playlist_append(path)
        self._has_next = True

    def moved_to_next(self) -> bool:
        if not self._has_next:
            return False
        try:
            if self._mpv.playlist_pos != 1:
                return False
            self._mpv.playlist_remove(0)
        except Exception:
            return False
        self._has_next = False
        return True

    def finished(self) -> bool:
        if time.monotonic() - self._started < 0.8:
            return False
        try:
            return bool(self._mpv.idle_active)
        except Exception:
            return False

    @property
    def is_loaded(self) -> bool:
        try:
            return not self._mpv.idle_active
        except Exception:
            return False

    @property
    def paused(self) -> bool:
        return bool(self._mpv.pause)

    @paused.setter
    def paused(self, value: bool):
        self._mpv.pause = value

    @property
    def volume(self) -> float:
        return float(self._mpv.volume or 0)

    @volume.setter
    def volume(self, value: float):
        self._mpv.volume = max(0, min(self._volume_limit, int(value)))

    @property
    def time_pos(self) -> float | None:
        return self._mpv.time_pos

    @property
    def duration(self) -> float | None:
        return self._mpv.duration

    def seek(self, seconds: float):
        if self._mpv.duration is not None:
            self._mpv.seek(seconds, reference="absolute")
