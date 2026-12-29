import base64
import os
import sys
from pathlib import Path

from tinytag import TinyTag, TinyTagException

AUDIO_FORMATS = {".mp3", ".flac", ".ogg", ".wav", ".m4a"}
COVER_FILES = ("cover.jpg", "cover.png", "folder.jpg", "front.jpg")
IGNORE_CASE = sys.platform in ("win32", "darwin")


def format_time(seconds: float | None) -> str:
	minutes, secs = divmod(max(0, int(seconds or 0)), 60)
	return f"{minutes}:{secs:02d}"


def tech_string(extension: str, tag: TinyTag) -> str:
	parts = [extension.lstrip(".").upper()]
	if tag.samplerate:
		parts.append(f"{tag.samplerate / 1000:g} кГц")
	if tag.bitdepth:
		parts.append(f"{tag.bitdepth} бит")
	if tag.bitrate:
		parts.append(f"{round(tag.bitrate)} кбит/с")
	if tag.channels:
		parts.append({1: "моно", 2: "стерео"}.get(tag.channels, f"{tag.channels} кан."))
	return " · ".join(parts)


def scan_library(folders: list[str], recursive: bool, min_duration_sec: int) -> list[dict]:
	tracks = []
	seen = set()

	for folder in folders:
		if not os.path.isdir(folder):
			continue

		for root, dirs, files in os.walk(os.path.normpath(folder)):
			dirs.sort(key=str.lower)
			real_root = os.path.realpath(root)

			for name in sorted(files, key=str.lower):
				title, extension = os.path.splitext(name)
				if extension.lower() not in AUDIO_FORMATS:
					continue

				file_path = os.path.join(root, name)
				if os.path.islink(file_path):
					key = os.path.realpath(file_path)
				else:
					key = os.path.join(real_root, name)
				if IGNORE_CASE:
					key = key.lower()
				if key in seen:
					continue
				seen.add(key)

				try:
					tag = TinyTag.get(file_path, image=False)
				except (TinyTagException, OSError):
					continue

				duration = int(tag.duration or 0)
				if duration < min_duration_sec:
					continue

				tracks.append({
					"path": file_path,
					"title": tag.title or title,
					"artist": tag.artist or "Неизвестный исполнитель",
					"album": tag.album or "Неизвестный альбом",
					"duration_sec": duration,
					"duration_str": format_time(duration),
					"tech": tech_string(extension, tag),
				})

			if not recursive:
				break

	return tracks


def find_cover_file(folder: Path) -> Path | None:
	try:
		files = {item.name.lower(): item for item in folder.iterdir() if item.is_file()}
	except OSError:
		return None
	return next((files[name] for name in COVER_FILES if name in files), None)


def get_cover(file_path: str) -> str | None:
	image_bytes, mime_type = None, "image/jpeg"

	try:
		image = TinyTag.get(file_path, image=True).images.any
		if image and image.data:
			image_bytes = image.data
			mime_type = image.mime_type or mime_type
	except (TinyTagException, OSError):
		pass

	if not image_bytes:
		cover_file = find_cover_file(Path(file_path).parent)
		if cover_file:
			image_bytes = cover_file.read_bytes()
			mime_type = "image/png" if cover_file.suffix.lower() == ".png" else "image/jpeg"

	if not image_bytes:
		return None
	return f"data:{mime_type};base64,{base64.b64encode(image_bytes).decode('ascii')}"