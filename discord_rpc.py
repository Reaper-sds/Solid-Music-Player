import difflib
import json
import queue
import re
import sys
import threading
import time
import urllib.parse
import urllib.request

def _normalize_text(value: str) -> str:
	return re.sub(r"[^\w]+", " ", str(value or "").casefold()).strip()


def _similarity(left: str, right: str) -> float:
	left_norm = _normalize_text(left)
	right_norm = _normalize_text(right)
	if not left_norm or not right_norm:
		return 0.0
	return difflib.SequenceMatcher(None, left_norm, right_norm).ratio()


def _lookup_artwork_url(artist: str, album: str, title: str) -> str | None:
	artist = str(artist or "").strip()
	album = str(album or "").strip()
	title = str(title or "").strip()
	if _normalize_text(artist) in {"неизвестный исполнитель", "unknown artist"}:
		artist = ""
	if _normalize_text(album) in {"неизвестный альбом", "unknown album"}:
		album = ""

	searches = []
	if artist and album:
		searches.append(("album", f"{artist} {album}"))
	if artist and title:
		searches.append(("song", f"{artist} {title}"))
	elif title:
		searches.append(("song", title))
	elif album:
		searches.append(("album", album))

	best_url = None
	best_score = 0.0

	for entity, term in searches:
		params = urllib.parse.urlencode({
			"term": term,
			"entity": entity,
			"media": "music",
			"limit": 15,
			"country": "nl",
		})
		request = urllib.request.Request(
			f"https://itunes.apple.com/search?{params}",
			headers={"User-Agent": "SolidMusicPlayer/1.0"},
		)
		try:
			with urllib.request.urlopen(request, timeout=5) as response:
				payload = json.loads(response.read().decode("utf-8"))
		except Exception as exc:
			print(f"[discord-rpc] Поиск обложки через iTunes не удался: {exc}")
			continue

		for result in payload.get("results", []):
			artwork = result.get("artworkUrl100") or result.get("artworkUrl60")
			if not artwork:
				continue

			candidate_artist = result.get("artistName", "")
			candidate_album = result.get("collectionName", "")
			candidate_title = result.get("trackName", "")
			artist_score = _similarity(artist, candidate_artist) if artist else 0.5

			if album:
				album_score = _similarity(album, candidate_album)
			else:
				album_score = 0.5
			if title:
				title_score = _similarity(title, candidate_title)
			else:
				title_score = 0.5

			if entity == "album":
				score = 0.58 * artist_score + 0.42 * album_score
			else:
				score = 0.48 * artist_score + 0.27 * album_score + 0.25 * title_score

			if score > best_score:
				best_score = score
				artwork = artwork.replace("http://", "https://", 1)
				artwork = artwork.replace("100x100bb", "600x600bb")
				artwork = artwork.replace("60x60bb", "600x600bb")
				best_url = artwork

	return best_url if best_score >= 0.48 else None


def _set_picture(activity: dict, artwork_cache: dict):
	query = activity.pop("_artwork_query", None)
	fallback_image = activity.pop("_fallback_large_image", None)
	artwork_url = None

	if query:
		artist = str(query.get("artist") or "")
		album = str(query.get("album") or "")
		title = str(query.get("title") or "")
		cache_key = (artist.casefold(), album.casefold(), title.casefold())
		if cache_key not in artwork_cache:
			artwork_cache[cache_key] = _lookup_artwork_url(artist, album, title)
			result = "найдена" if artwork_cache[cache_key] else "не найдена"
			print(f"[discord-rpc] Обложка {result}: {artist} — {album or title}")
		artwork_url = artwork_cache[cache_key]

	if artwork_url or fallback_image:
		activity["large_image"] = artwork_url or fallback_image

def _close_client(client):
	if client is None:
		return
	try:
		client.clear()
	except Exception:
		pass
	try:
		client.close()
	except Exception:
		pass


def _dispose_failed_client(client):
	if client is None:
		return
	writer = getattr(client, "sock_writer", None)
	if writer is not None:
		try:
			writer.close()
		except Exception:
			pass
	loop = getattr(client, "loop", None)
	if loop is not None and not loop.is_closed():
		try:
			loop.close()
		except Exception:
			pass


def _connect_client(Presence, client_id: str):
	if sys.platform == "win32":
		import pypresence.baseclient as baseclient

		baseclient.get_ipc_path = lambda pipe=None: (
			rf"\\?\pipe\discord-ipc-{0 if pipe is None else int(pipe)}"
		)
		pipe_ids = range(10)
	else:
		pipe_ids = (None,)

	errors = []
	for pipe_id in pipe_ids:
		kwargs = {"pipe": pipe_id} if pipe_id is not None else {}
		candidate = Presence(client_id, connection_timeout=3, response_timeout=5, **kwargs)
		try:
			candidate.connect()
			return candidate, pipe_id
		except Exception as exc:
			pipe_name = f"discord-ipc-{pipe_id}" if pipe_id is not None else "автоопределение"
			errors.append(f"{pipe_name}: {type(exc).__name__}: {exc}")
			_dispose_failed_client(candidate)

	details = " | ".join(errors)
	raise RuntimeError(f"Не удалось подключиться ни к одному Discord IPC. {details}")

class DiscordRPCWorker:
	def __init__(self):
		self._commands: queue.Queue = queue.Queue()
		self._thread = threading.Thread(
			target=self._run,
			name="SolidDiscordRPC",
			daemon=True,
		)
		self._thread.start()

	def update(self, client_id: str, activity: dict):
		self._commands.put(("update", str(client_id), dict(activity)))

	def clear(self):
		self._commands.put(("clear",))

	def close(self):
		self._commands.put(("stop",))
		if threading.current_thread() is not self._thread:
			self._thread.join(timeout=3)

	def _run(self):
		try:
			from pypresence import Presence
			from pypresence.types import ActivityType
		except ImportError:
			print("[discord-rpc] Не установлен pypresence. Выполните: pip install -r requirements.txt")
			return

		client = None
		connected_client_id = None
		pending = None
		retry_at = 0.0
		stopping = False
		artwork_cache: dict[tuple[str, str, str], str | None] = {}

		while not stopping:
			timeout = 0.25
			if pending is not None and retry_at > time.monotonic():
				timeout = min(timeout, retry_at - time.monotonic())

			try:
				command = self._commands.get(timeout=max(timeout, 0.01))
			except queue.Empty:
				command = None

			if command:
				action = command[0]
				if action == "stop":
					stopping = True
					continue
				if action == "clear":
					pending = None
					retry_at = 0.0
					if client is not None:
						try:
							client.clear()
						except Exception as exc:
							print(f"[discord-rpc] Не удалось очистить статус: {exc}")
							_close_client(client)
							client = None
							connected_client_id = None
					continue
				if action == "update":
					_, requested_client_id, requested_activity = command
					if connected_client_id and connected_client_id != requested_client_id:
						_close_client(client)
						client = None
						connected_client_id = None
					pending = (requested_client_id, requested_activity)

			if pending is None or time.monotonic() < retry_at:
				continue

			requested_client_id, activity = pending
			try:
				if client is None:
					client, pipe_id = _connect_client(Presence, requested_client_id)
					connected_client_id = requested_client_id
					pipe_label = f"discord-ipc-{pipe_id}" if pipe_id is not None else "автоопределение"
					print(f"[discord-rpc] Подключено к Discord через {pipe_label}")

				update_args = dict(activity)
				_set_picture(update_args, artwork_cache)

				activity_type = update_args.get("activity_type")
				if activity_type == "LISTENING":
					update_args["activity_type"] = ActivityType.LISTENING
				client.update(**update_args)
				pending = None
			except Exception as exc:
				print(f"[discord-rpc] Не удалось обновить статус: {exc}")
				_close_client(client)
				client = None
				connected_client_id = None
				retry_at = time.monotonic() + 15

		_close_client(client)