import asyncio
import time
import traceback
import os

import flet as ft

from config import load_settings
from discord_rpc import DiscordRPCWorker
from engine import AudioEngine
from library import format_time, get_cover, scan_library
from settings_page import SettingsPage
from theme import apply_theme
from visualizer import BarsVisualizer, VisualizerError, analyze, frame_at

ROW_NORMAL = ft.Colors.TRANSPARENT
ROW_HOVER = ft.Colors.with_opacity(0.08, ft.Colors.ON_SURFACE)
ROW_ACTIVE = ft.Colors.with_opacity(0.16, ft.Colors.PRIMARY)

SIDEBAR_COLLAPSED = 56
SIDEBAR_EXPANDED = 190


class PlayerApp:
	def __init__(self, page: ft.Page):
		self.page = page
		self.page.window.title_bar_hidden = True
		self.page.window.title_bar_buttons_hidden = True
		self.page.window.on_event = self.on_window_event
		self.settings = load_settings()
		self.engine = AudioEngine(self.settings)

		self.discord_rpc_worker = DiscordRPCWorker()
		self.discord_rpc_last_update = 0.0
		self.discord_rpc_pending = False

		self.tracks: list[dict] = []
		self.current_index = -1
		self.current_path = None
		self.is_playing = False
		self.is_seeking = False
		self.spectrum = None
		self.scan_id = 0

		page.title = "Solid"
		apply_theme(page, self.settings)
		page.on_close = lambda e: self.shutdown()

		self.build_track_list()
		self.build_player_bar()
		self.settings_page = SettingsPage(self)
		
		self.maximize_btn = ft.IconButton(
			icon=ft.Icons.CROP_SQUARE,
			icon_size=16,
			width=40,
			height=40,
			margin=0,
			tooltip="Развернуть / Оконный режим",
			on_click=self.toggle_maximize,
			style=ft.ButtonStyle(
				shape=ft.RoundedRectangleBorder(radius=0),
				padding=0,
				overlay_color={ft.ControlState.HOVERED: ft.Colors.WHITE_10}
			)
		)
		self.search_field = ft.TextField(
			hint_text="Поиск...",
			width=220,
			height=30,
			text_size=13,
			content_padding=ft.Padding.only(
				left=10, right=10, top=0, bottom=8
			),
			margin=ft.Margin.only(right=12),
			filled=True,
			border_color=ft.Colors.WHITE_24,
			border_width=1,
			border_radius=6,
			focused_border_color=ft.Colors.WHITE_54,
			hint_style=ft.TextStyle(color=ft.Colors.GREY_400, size=13),
			prefix_icon=ft.Icon(ft.Icons.SEARCH, size=16, color=ft.Colors.GREY_400),
			on_change=self.on_search,
		)
		self.page.appbar = ft.AppBar(
			bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
			toolbar_height=40,
			title=ft.WindowDragArea(
				expand=True,
				content=ft.Container(
					bgcolor=ft.Colors.TRANSPARENT,
					height=40,
					alignment=ft.Alignment.CENTER_LEFT,
					content=ft.Text("Solid Music Player", size=14),
					padding=ft.Padding.only(left=15)
				)
			),
			actions=[
				self.search_field,
				ft.IconButton(
					icon=ft.Icons.REMOVE,
					icon_size=18,
					width=40,
					height=40,
					margin=0,
					tooltip="Свернуть",
					on_click=self.minimize_window,
					style=ft.ButtonStyle(
						shape=ft.RoundedRectangleBorder(radius=0),
						padding=0,
						overlay_color={ft.ControlState.HOVERED: ft.Colors.WHITE_10}
					)
				),
				self.maximize_btn,
				ft.IconButton(
					icon=ft.Icons.CLOSE,
					icon_size=18,
					width=40,
					height=40,
					margin=0,
					tooltip="Закрыть",
					hover_color=ft.Colors.RED_700,
					on_click=self.close_window,
					style=ft.ButtonStyle(
						shape=ft.RoundedRectangleBorder(radius=0),
						padding=0,
						overlay_color={ft.ControlState.HOVERED: ft.Colors.RED_700}
					)
				)
			]
		)
		page.bottom_appbar = self.player_bar
		self.build_sidebar()
		self.content_area = ft.Container(content=self.track_table, padding=10, expand=True)
		page.padding = 0
		page.add(
			ft.Row(
				[self.sidebar, ft.VerticalDivider(width=1, color=ft.Colors.OUTLINE_VARIANT), self.content_area],
				expand=True,
				spacing=0,
				vertical_alignment=ft.CrossAxisAlignment.STRETCH,
			)
		)

		page.run_task(self.progress_loop)
		page.run_task(self.visualizer_loop)
		page.run_task(self.rescan)

	def open_home(self, e=None):
		self.show_page("home")

	def open_settings(self, e=None):
		self.show_page("settings")

	def show_page(self, name: str):
		self.current_page = name
		if name == "settings":
			self.settings_page.refresh()
		self.content_area.content = self.track_table if name == "home" else self.settings_page.content
		self.search_field.visible = name == "home"
		for key, button in self.nav_buttons.items():
			self.style_nav_button(button, key == name)
		self.page.update()
		
	def minimize_window(self, e):
		self.page.window.minimized = True
		self.page.update
		
	def toggle_maximize(self, e):
		self.page.window.maximized = not self.page.window.maximized
		self.maximize_btn.icon = (
			ft.Icons.FILTER_NONE
			if self.page.window.maximized
			else ft.Icons.CROP_SQUARE
		)
		self.page.update
		
	async def close_window(self, e): 
		self.engine.terminate()
		await self.page.window.close()
		os._exit(0)
		
	def on_window_event(self, e):
		if e.data == "close":
			os._exit(0)

	def build_track_list(self):
		def header_text(text, **kwargs):
			return ft.Text(text, weight=ft.FontWeight.BOLD, color=ft.Colors.GREY_400, **kwargs)

		header = ft.Container(
			content=ft.Row([
				header_text("Исполнитель", expand=3),
				header_text("Название", expand=4),
				header_text("Время", width=60, text_align=ft.TextAlign.RIGHT),
			]),
			padding=ft.Padding.symmetric(horizontal=14, vertical=8),
		)

		self.rows: list[ft.Container] = []
		self.active_row: ft.Container | None = None
		self.list_view = ft.ListView(expand=True, spacing=2, padding=ft.Padding.only(top=4))

		self.loading_view = ft.Container(
			content=ft.Column(
				[ft.ProgressRing(), ft.Text("Сканирование папок…", color=ft.Colors.GREY_400)],
				horizontal_alignment=ft.CrossAxisAlignment.CENTER,
				alignment=ft.MainAxisAlignment.CENTER,
				spacing=16,
			),
			alignment=ft.Alignment.CENTER,
			expand=True,
		)
		self.empty_text = ft.Text("", color=ft.Colors.GREY_400, text_align=ft.TextAlign.CENTER)
		self.empty_view = ft.Container(
			content=ft.Column(
				[
					ft.Icon(ft.Icons.LIBRARY_MUSIC_OUTLINED, size=56, color=ft.Colors.GREY_600),
					self.empty_text,
					ft.FilledTonalButton(content="Открыть настройки", icon=ft.Icons.SETTINGS,
										 on_click=self.open_settings),
				],
				horizontal_alignment=ft.CrossAxisAlignment.CENTER,
				alignment=ft.MainAxisAlignment.CENTER,
				spacing=16,
			),
			alignment=ft.Alignment.CENTER,
			expand=True,
		)
		self.no_results_view = ft.Container(
			content=ft.Text("Ничего не найдено", color=ft.Colors.GREY_400),
			alignment=ft.Alignment.CENTER,
			expand=True,
		)
		self.list_body = ft.Container(content=self.loading_view, expand=True)

		self.track_table = ft.Column(
			[header, ft.Divider(height=1, color=ft.Colors.OUTLINE_VARIANT), self.list_body],
			expand=True,
			spacing=0,
		)

	def build_player_bar(self):
		self.default_cover = ft.Icon(ft.Icons.ALBUM, size=30, color=ft.Colors.GREY_400)
		self.cover = ft.Container(
			content=self.default_cover,
			width=48,
			height=48,
			alignment=ft.Alignment.CENTER,
			bgcolor=ft.Colors.SURFACE_CONTAINER,
			border_radius=8,
			clip_behavior=ft.ClipBehavior.HARD_EDGE,
		)
		self.title = ft.Text("", weight=ft.FontWeight.BOLD, size=14, max_lines=1,
							 overflow=ft.TextOverflow.ELLIPSIS)
		self.subtitle = ft.Text("", size=11, opacity=0.7, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
		self.tech = ft.Text("", size=10, opacity=0.5, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS,
							visible=self.settings["show_tech_info"])
		self.visualizer = BarsVisualizer(visible=self.settings["show_visualizer"])

		self.btn_prev = ft.IconButton(ft.Icons.SKIP_PREVIOUS, on_click=self.play_prev)
		self.btn_play = ft.IconButton(ft.Icons.PLAY_ARROW, icon_size=30, on_click=self.toggle_play_pause)
		self.btn_next = ft.IconButton(ft.Icons.SKIP_NEXT, on_click=self.play_next)
		self.duration_str = "0:00"
		self.seek_slider = ft.Slider(min=0, max=100, value=0, expand=True,
									 on_change_start=self.on_seek_start,
									 on_change=self.on_seek_move,
									 on_change_end=self.on_seek_end)
		self.time_text = ft.Text("0:00 / 0:00", size=12)

		limit = self.settings["volume_limit"]
		self.volume_slider = ft.Slider(min=0, max=limit, value=min(100, limit), width=100,
									   on_change=self.on_volume_change)

		self.player_bar = ft.BottomAppBar(
			visible=False,
			bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
			height=85,
			padding=ft.Padding.symmetric(horizontal=16, vertical=8),
			content=ft.Row(
				alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
				vertical_alignment=ft.CrossAxisAlignment.CENTER,
				controls=[
					ft.Row(
						width=420,
						spacing=10,
						vertical_alignment=ft.CrossAxisAlignment.CENTER,
						controls=[
							self.cover,
							ft.Column(spacing=1, alignment=ft.MainAxisAlignment.CENTER, expand=True,
									  controls=[self.title, self.subtitle, self.tech]),
							self.visualizer.control,
						],
					),
					ft.Row(
						expand=True,
						spacing=8,
						alignment=ft.MainAxisAlignment.CENTER,
						controls=[self.btn_prev, self.btn_play, self.btn_next, self.seek_slider, self.time_text],
					),
					ft.Row(spacing=4, controls=[ft.Icon(ft.Icons.VOLUME_UP, size=20), self.volume_slider]),
				],
			),
		)

	def build_sidebar(self):
		self.current_page = "home"
		self.nav_buttons = {
			"home": self.build_nav_button(ft.Icons.HOME, "Главная", self.open_home),
			"settings": self.build_nav_button(ft.Icons.SETTINGS, "Настройки", self.open_settings),
		}
		self.style_nav_button(self.nav_buttons["home"], True)

		self.sidebar = ft.Container(
			content=ft.Column(list(self.nav_buttons.values()), spacing=4),
			width=SIDEBAR_COLLAPSED,
			padding=ft.Padding.symmetric(horizontal=6, vertical=10),
			bgcolor=ft.Colors.SURFACE_CONTAINER,
			animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT),
			clip_behavior=ft.ClipBehavior.HARD_EDGE,
			on_hover=self.on_sidebar_hover,
		)

	def build_nav_button(self, icon, text: str, on_click) -> ft.Container:
		indicator = ft.Container(width=3, height=20, border_radius=2)
		label = ft.Text(text, size=14, expand=True, no_wrap=True, opacity=0,
						animate_opacity=150)
		button = ft.Container(
			content=ft.Row([indicator, ft.Icon(icon, size=20), label], spacing=9),
			height=40,
			border_radius=8,
			bgcolor=ROW_NORMAL,
			ink=True,
			on_click=on_click,
		)
		button.on_hover = lambda e, b=button: self.on_nav_hover(e, b)
		return button

	def style_nav_button(self, button: ft.Container, active: bool):
		indicator, icon, label = button.content.controls
		button.bgcolor = ROW_ACTIVE if active else ROW_NORMAL
		indicator.bgcolor = ft.Colors.PRIMARY if active else ft.Colors.TRANSPARENT
		icon.color = label.color = ft.Colors.PRIMARY if active else None

	def on_nav_hover(self, e: ft.HoverEvent, button: ft.Container):
		if button is not self.nav_buttons[self.current_page]:
			button.bgcolor = ROW_HOVER if e.data else ROW_NORMAL
			button.update()

	def on_sidebar_hover(self, e: ft.HoverEvent):
		self.sidebar.width = SIDEBAR_EXPANDED if e.data else SIDEBAR_COLLAPSED
		for button in self.nav_buttons.values():
			button.content.controls[2].opacity = 1 if e.data else 0
		self.sidebar.update()

	async def rescan(self):
		self.scan_id += 1
		my_scan = self.scan_id
		s = self.settings

		self.list_body.content = self.loading_view
		self.page.update()

		tracks = await asyncio.to_thread(
			scan_library, list(s["folders"]), s["recursive_scan"], s["min_duration_sec"]
		)
		if my_scan != self.scan_id:
			return

		self.tracks = tracks
		self.fill_track_list(has_folders=bool(s["folders"]))
		self.filter_rows()

		self.current_index = -1
		if self.engine.is_loaded:
			for index, track in enumerate(tracks):
				if track["path"] == self.current_path:
					self.current_index = index
					self.highlight(index)
					break
		self.queue_next()
		self.page.update()

	def fill_track_list(self, has_folders: bool):
		self.rows = []
		self.active_row = None
		self.list_view.controls = []

		for index, track in enumerate(self.tracks):
			row = ft.Container(
				content=ft.Row([
					ft.Text(track["artist"], size=14, expand=3, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
					ft.Text(track["title"], size=14, expand=4, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
					ft.Text(track["duration_str"], size=14, color=ft.Colors.GREY_400,
							width=60, text_align=ft.TextAlign.RIGHT),
				]),
				padding=ft.Padding.symmetric(horizontal=14, vertical=10),
				border_radius=8,
				bgcolor=ROW_NORMAL,
				animate=ft.Animation(150, ft.AnimationCurve.EASE_OUT),
				ink=True,
			)
			row.on_hover = lambda e, r=row: self.on_row_hover(e, r)
			row.on_click = lambda e, i=index: self.play_track(i)
			self.rows.append(row)
			self.list_view.controls.append(row)

		if self.tracks:
			self.list_body.content = self.list_view
		else:
			self.empty_text.value = (
				"Треки не найдены.\nПроверьте папки и минимальную длительность в настройках."
				if has_folders
				else "Папки с музыкой не выбраны.\nДобавьте их в настройках."
			)
			self.list_body.content = self.empty_view

	def on_search(self, e=None):
		self.filter_rows()
		self.page.update()

	def filter_rows(self):
		if self.list_body.content is self.loading_view or not self.tracks:
			return

		words = (self.search_field.value or "").casefold().split()
		found = False
		for track, row in zip(self.tracks, self.rows):
			text = f"{track['artist']} {track['title']}".casefold()
			row.visible = all(word in text for word in words)
			found = found or row.visible

		self.list_body.content = self.list_view if found else self.no_results_view

	def on_row_hover(self, e: ft.HoverEvent, row: ft.Container):
		if row is not self.active_row:
			row.bgcolor = ROW_HOVER if e.data else ROW_NORMAL
			row.update()

	def style_row(self, row: ft.Container, active: bool):
		artist, title, _duration = row.content.controls
		row.bgcolor = ROW_ACTIVE if active else ROW_NORMAL
		artist.color = title.color = ft.Colors.PRIMARY if active else None
		title.weight = ft.FontWeight.W_600 if active else ft.FontWeight.NORMAL

	def highlight(self, index: int):
		if self.active_row is not None:
			self.style_row(self.active_row, False)
		self.active_row = self.rows[index]
		self.style_row(self.active_row, True)

	def next_index(self) -> int:
		return (self.current_index + 1) % len(self.tracks)

	def next_path(self) -> str | None:
		if self.settings["gapless"] and self.tracks:
			return self.tracks[self.next_index()]["path"]
		return None

	def queue_next(self):
		self.engine.set_next(self.next_path())

	def play_track(self, index: int):
		self.show_track(index)
		self.engine.play(self.tracks[index]["path"], self.next_path())
		self.is_playing = True
		self.btn_play.icon = ft.Icons.PAUSE
		self.update_discord_rpc()
		self.page.update()

	def show_track(self, index: int):
		track = self.tracks[index]
		self.current_index = index
		self.current_path = track["path"]
		self.highlight(index)

		cover = get_cover(track["path"])
		self.player_bar.visible = True
		self.title.value = track["title"]
		self.subtitle.value = track["artist"]
		self.tech.value = track["tech"]
		self.cover.content = (
			ft.Image(src=cover, width=48, height=48, fit=ft.BoxFit.COVER) if cover else self.default_cover
		)
		self.duration_str = track["duration_str"]
		self.seek_slider.max = max(track["duration_sec"], 1)
		self.seek_slider.value = 0
		self.time_text.value = f"0:00 / {self.duration_str}"

		self.spectrum = None
		self.visualizer.set_error(None)
		if self.settings["show_visualizer"]:
			self.page.run_task(self.analyze_current, track["path"])

	def toggle_play_pause(self, e=None):
		self.is_playing = not self.is_playing
		self.engine.paused = not self.is_playing
		self.btn_play.icon = ft.Icons.PAUSE if self.is_playing else ft.Icons.PLAY_ARROW
		if self.is_playing:
			self.update_discord_rpc()
		else:
			self.clear_discord_presence()
		self.page.update()

	def play_next(self, e=None):
		if self.tracks:
			self.play_track(self.next_index())

	def play_prev(self, e=None):
		if not self.tracks:
			return
		position = self.engine.time_pos
		if position and position > 3:
			self.engine.seek(0)
			self.update_discord_rpc(position_override=0)
		else:
			self.play_track((self.current_index - 1) % len(self.tracks))

	def on_volume_change(self, e):
		self.engine.volume = int(e.control.value)

	def on_seek_start(self, e):
		self.is_seeking = True

	def on_seek_move(self, e):
		self.time_text.value = f"{format_time(e.control.value)} / {self.duration_str}"
		self.time_text.update()

	def on_seek_end(self, e):
		self.engine.seek(e.control.value)
		self.is_seeking = False
		if self.is_playing:
			self.update_discord_rpc(position_override=e.control.value)

	async def analyze_current(self, path: str):
		spectrum, error = None, None
		try:
			spectrum = await asyncio.to_thread(analyze, path)
		except VisualizerError as exc:
			error = str(exc)
			print(f"[visualizer] {path}: {error}")
		except Exception as exc:
			error = f"Ошибка анализа: {exc}"
			traceback.print_exc()

		if path != self.current_path:
			return
		self.spectrum = spectrum
		self.visualizer.set_error(error)
		self.visualizer.control.update()

	async def progress_loop(self):
		while True:
			try:
				if self.discord_rpc_pending:
					self.update_discord_rpc()
				if self.is_playing:
					self.check_track_change()
					if not self.is_seeking:
						self.update_progress()
			except Exception:
				traceback.print_exc()
			await asyncio.sleep(0.5)

	def check_track_change(self):
		if self.engine.moved_to_next():
			self.show_track(self.next_index())
			self.queue_next()
			self.update_discord_rpc()
			self.page.update()
		elif self.engine.finished():
			if self.tracks:
				self.play_next()
			else:
				self.is_playing = False
				self.btn_play.icon = ft.Icons.PLAY_ARROW
				self.clear_discord_presence()
				self.page.update()

	def update_progress(self):
		position, duration = self.engine.time_pos, self.engine.duration
		if position is None or not duration:
			return
		self.seek_slider.max = duration
		self.seek_slider.value = min(position, duration)
		self.time_text.value = f"{format_time(position)} / {self.duration_str}"
		self.seek_slider.update()
		self.time_text.update()

	def update_discord_rpc(self, position_override: float | None = None):
		client_id = str(self.settings.get("discord_client_id", "")).strip()
		if not client_id or not self.is_playing or self.current_index < 0:
			return

		now = time.monotonic()
		if now - self.discord_rpc_last_update < 4.1:
			self.discord_rpc_pending = True
			return

		track = self.tracks[self.current_index]
		position = position_override
		if position is None:
			position = self.engine.time_pos or 0.0
		duration = track.get("duration_sec") or self.engine.duration or 1
		position = max(0.0, min(float(position), float(duration)))

		start_ms = int((time.time() - position) * 1000)
		end_ms = start_ms + int(float(duration) * 1000)
		activity = {
			"activity_type": "LISTENING",
			"details": str(track.get("title") or "Неизвестный трек")[:128],
			"state": str(track.get("artist") or "Неизвестный исполнитель")[:128],
			"start": start_ms,
			"end": end_ms,
		}

		activity["_artwork_query"] = {
			"artist": str(track.get("artist") or ""),
			"album": str(track.get("album") or ""),
			"title": str(track.get("title") or ""),
		}
		asset_key = str(self.settings.get("discord_asset_key", "")).strip()
		if asset_key:
			activity["_fallback_large_image"] = asset_key
		activity["large_text"] = str(track.get("album") or track.get("title") or "Solid Music Player")[:128]

		self.discord_rpc_worker.update(client_id, activity)
		self.discord_rpc_last_update = now
		self.discord_rpc_pending = False

	def clear_discord_presence(self):
		self.discord_rpc_pending = False
		self.discord_rpc_worker.clear()
		self.discord_rpc_last_update = time.monotonic()

	async def visualizer_loop(self):
		while True:
			try:
				if self.settings["show_visualizer"] and self.player_bar.visible:
					frame = None
					if self.is_playing and self.spectrum is not None:
						position = self.engine.time_pos
						if position is not None:
							frame = frame_at(self.spectrum, position)
					if self.visualizer.step(frame):
						self.visualizer.control.update()
			except Exception:
				traceback.print_exc()
			await asyncio.sleep(1 / 30)

	def set_volume_limit(self, limit: int):
		self.engine.set_volume_limit(limit)
		self.volume_slider.max = limit
		self.volume_slider.value = min(self.volume_slider.value, limit)
		self.page.update()

	def set_tech_visible(self, visible: bool):
		self.tech.visible = visible
		self.page.update()

	def set_visualizer_visible(self, visible: bool):
		self.visualizer.control.visible = visible
		if visible and self.current_path and self.spectrum is None:
			self.page.run_task(self.analyze_current, self.current_path)
		self.page.update()

	def shutdown(self):
		self.discord_rpc_worker.close()
		self.engine.terminate()