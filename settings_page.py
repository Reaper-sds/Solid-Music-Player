import sys

import flet as ft

from config import save_settings
from theme import ACCENTS, THEME_MODES, apply_theme

REPLAYGAIN_LABELS = {"no": "Выкл", "track": "По треку", "album": "По альбому"}
MIN_DURATION_RANGE = (0, 120)
VOLUME_LIMIT_RANGE = (10, 130)

EXCLUSIVE_HINT = "Плеер забирает устройство вывода себе: другие программы не смогут воспроизводить через него звук"
EXCLUSIVE_MODES = {
	"win32": ("Эксклюзивный режим WASAPI", EXCLUSIVE_HINT),
	"darwin": ("Эксклюзивный режим Core Audio", EXCLUSIVE_HINT),
	"linux": ("Эксклюзивный режим PipeWire", "Плеер занимает устройство вывода только при выводе через PipeWire"),
}


def section(title: str, icon: str, controls: list) -> ft.Container:
	return ft.Container(
		padding=16,
		border_radius=12,
		bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
		content=ft.Column(
			spacing=14,
			controls=[
				ft.Row([ft.Icon(icon, color=ft.Colors.PRIMARY),
						ft.Text(title, size=16, weight=ft.FontWeight.BOLD)], spacing=10),
				*controls,
			],
		),
	)


def setting_row(title: str, subtitle: str, control: ft.Control) -> ft.Row:
	return ft.Row(
		alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
		vertical_alignment=ft.CrossAxisAlignment.CENTER,
		controls=[
			ft.Column([ft.Text(title), ft.Text(subtitle, size=12, opacity=0.6)], spacing=2, expand=True),
			control,
		],
	)


def seconds_text(value: float) -> str:
	return "Выкл" if value == 0 else f"{int(value)} с"


class SettingsPage:
	def __init__(self, app):
		self.app = app
		self.page = app.page
		self.settings = app.settings
		self.engine = app.engine

		self.picker = ft.FilePicker()
		self.page.services.append(self.picker)

		self.build()

	def build(self):
		s = self.settings

		self.folders_column = ft.Column(spacing=0)
		self.recursive_switch = ft.Switch(value=s["recursive_scan"], on_change=self.on_recursive)
		self.min_duration_label = ft.Text(seconds_text(s["min_duration_sec"]), width=60,
										  text_align=ft.TextAlign.RIGHT)
		self.min_duration_slider = ft.Slider(
			min=MIN_DURATION_RANGE[0],
			max=MIN_DURATION_RANGE[1],
			divisions=(MIN_DURATION_RANGE[1] - MIN_DURATION_RANGE[0]) // 5,
			value=s["min_duration_sec"],
			width=220,
			on_change=self.on_min_duration_move,
			on_change_end=self.on_min_duration_end,
		)
		library_section = section("Библиотека", ft.Icons.LIBRARY_MUSIC, [
			ft.Row(
				alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
				controls=[
					ft.Column([ft.Text("Папки с музыкой"),
							   ft.Text("Треки из этих папок попадают в список", size=12, opacity=0.6)],
							  spacing=2, expand=True),
					ft.FilledTonalButton(content="Добавить папку", icon=ft.Icons.CREATE_NEW_FOLDER,
										 on_click=self.add_folder),
				],
			),
			self.folders_column,
			ft.Divider(height=8),
			setting_row("Сканировать подпапки", "Искать музыку во вложенных папках", self.recursive_switch),
			setting_row("Минимальная длительность", "Более короткие файлы не показываются",
						ft.Row([self.min_duration_slider, self.min_duration_label], spacing=4)),
		])

		self.status = ft.Text("", color=ft.Colors.ERROR, size=12, visible=False)
		self.device_dropdown = ft.Dropdown(value=s["audio_device"], options=[], width=340, dense=True,
										   on_select=self.on_device)
		exclusive_title, exclusive_hint = EXCLUSIVE_MODES.get(
			sys.platform, ("Эксклюзивный режим", "Не поддерживается на этой системе"))
		self.exclusive_switch = ft.Switch(value=s["wasapi_exclusive"] and sys.platform in EXCLUSIVE_MODES,
										  disabled=sys.platform not in EXCLUSIVE_MODES, on_change=self.on_exclusive)
		self.gapless_switch = ft.Switch(value=s["gapless"], on_change=self.on_gapless)
		self.replaygain_buttons = ft.SegmentedButton(
			selected=[s["replaygain"]],
			allow_empty_selection=False,
			segments=[ft.Segment(value=mode, label=ft.Text(label)) for mode, label in REPLAYGAIN_LABELS.items()],
			on_change=self.on_replaygain,
		)
		self.volume_limit_label = ft.Text(f"{s['volume_limit']}%", width=60, text_align=ft.TextAlign.RIGHT)
		self.volume_limit_slider = ft.Slider(
			min=VOLUME_LIMIT_RANGE[0],
			max=VOLUME_LIMIT_RANGE[1],
			divisions=(VOLUME_LIMIT_RANGE[1] - VOLUME_LIMIT_RANGE[0]) // 5,
			value=s["volume_limit"],
			width=220,
			on_change=self.on_volume_limit_move,
			on_change_end=self.on_volume_limit_end,
		)
		audio_section = section("Звук", ft.Icons.GRAPHIC_EQ, [
			setting_row("Устройство вывода", "Куда плеер отправляет звук", self.device_dropdown),
			setting_row(exclusive_title, exclusive_hint, self.exclusive_switch),
			setting_row("Воспроизведение без пауз", "Следующий трек начинается без промежутка (gapless)",
						self.gapless_switch),
			setting_row("ReplayGain", "Выравнивание громкости по тегам трека или альбома",
						self.replaygain_buttons),
			setting_row("Ограничение громкости", "Максимум ползунка громкости",
						ft.Row([self.volume_limit_slider, self.volume_limit_label], spacing=4)),
			self.status,
		])

		self.theme_buttons = ft.SegmentedButton(
			selected=[s["theme_mode"]],
			allow_empty_selection=False,
			segments=[ft.Segment(value=key, icon=ft.Icon(icon), label=ft.Text(label))
					  for key, (label, _mode, icon) in THEME_MODES.items()],
			on_change=self.on_theme_mode,
		)
		self.accent_row = ft.Row(spacing=10, wrap=True)
		self.tech_switch = ft.Switch(value=s["show_tech_info"], on_change=self.on_show_tech)
		self.visualizer_switch = ft.Switch(value=s["show_visualizer"], on_change=self.on_show_visualizer)
		appearance_section = section("Оформление", ft.Icons.PALETTE, [
			setting_row("Тема", "Тёмная, светлая или как в системе", self.theme_buttons),
			setting_row("Акцентный цвет", "Цвет кнопок, ползунков и выделения", self.accent_row),
			setting_row("Техническая информация", "Формат, частота, разрядность и битрейт текущего трека",
						self.tech_switch),
			setting_row("Визуализатор", "Полоски, прыгающие под музыку, на нижней панели",
						self.visualizer_switch),
		])

		self.content = ft.Column(
			expand=True,
			controls=[
				ft.Text("Настройки плеера", size=22, weight=ft.FontWeight.BOLD),
				ft.Divider(),
				ft.ListView(expand=True, spacing=12,
							controls=[library_section, audio_section, appearance_section]),
			],
		)

	def refresh(self):
		self.render_folders()
		self.render_devices()
		self.render_accents()
		self.show_status("", update=False)

	def render_folders(self, update: bool = False):
		folders = self.settings["folders"]
		if not folders:
			self.folders_column.controls = [ft.Text("Папки не выбраны", size=12, italic=True, opacity=0.6)]
		else:
			self.folders_column.controls = [
				ft.ListTile(
					leading=ft.Icon(ft.Icons.FOLDER_OUTLINED),
					title=ft.Text(path, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
					trailing=ft.IconButton(
						ft.Icons.DELETE_OUTLINE, tooltip="Убрать папку",
						on_click=lambda e, p=path: self.page.run_task(self.remove_folder, p),
					),
					dense=True,
					content_padding=ft.Padding.symmetric(horizontal=4),
				)
				for path in folders
			]
		if update:
			self.folders_column.update()

	def render_devices(self):
		devices = self.engine.list_devices()
		current = self.settings["audio_device"]
		if all(name != current for name, _ in devices):
			devices.append((current, f"{current} (недоступно)"))
		self.device_dropdown.options = [ft.DropdownOption(key=name, text=text) for name, text in devices]
		self.device_dropdown.value = current

	def render_accents(self, update: bool = False):
		current = self.settings["accent_color"]
		self.accent_row.controls = [
			ft.Container(
				width=36, height=36, border_radius=18, bgcolor=color, tooltip=name, ink=True,
				alignment=ft.Alignment.CENTER,
				border=ft.Border.all(3, ft.Colors.ON_SURFACE if key == current else ft.Colors.TRANSPARENT),
				content=ft.Icon(ft.Icons.CHECK, size=18, color=ft.Colors.WHITE) if key == current else None,
				on_click=lambda e, k=key: self.set_accent(k),
			)
			for key, (name, color) in ACCENTS.items()
		]
		if update:
			self.accent_row.update()

	def show_status(self, message: str, update: bool = True):
		self.status.value = message
		self.status.visible = bool(message)
		if update:
			self.status.update()

	def store(self, key: str, value):
		self.settings[key] = value
		save_settings(self.settings)

	def set_audio(self, key: str, value, error: str | None,
				  fail_text: str = "Не удалось применить настройку"):
		if error:
			self.restore_audio_controls()
			self.show_status(f"{fail_text}: {error}")
			return
		self.store(key, value)
		self.show_status("")

	def restore_audio_controls(self):
		s = self.settings
		self.device_dropdown.value = s["audio_device"]
		self.exclusive_switch.value = s["wasapi_exclusive"] and sys.platform in EXCLUSIVE_MODES
		self.gapless_switch.value = s["gapless"]
		self.replaygain_buttons.selected = [s["replaygain"]]
		for control in (self.device_dropdown, self.exclusive_switch, self.gapless_switch,
						self.replaygain_buttons):
			control.update()

	async def add_folder(self, e):
		path = await self.picker.get_directory_path(dialog_title="Выберите папку с музыкой")
		if not path or path in self.settings["folders"]:
			return
		self.store("folders", [*self.settings["folders"], path])
		self.render_folders()
		self.page.update()
		await self.app.rescan()

	async def remove_folder(self, path: str):
		self.store("folders", [p for p in self.settings["folders"] if p != path])
		self.render_folders(update=True)
		await self.app.rescan()

	async def on_recursive(self, e):
		self.store("recursive_scan", e.control.value)
		await self.app.rescan()

	def on_min_duration_move(self, e):
		self.min_duration_label.value = seconds_text(e.control.value)
		self.min_duration_label.update()

	async def on_min_duration_end(self, e):
		self.store("min_duration_sec", int(e.control.value))
		await self.app.rescan()

	def on_device(self, e):
		value = e.control.value
		error = self.engine.set_audio_device(value)
		self.set_audio("audio_device", value, error, "Не удалось переключиться на это устройство")

	def on_exclusive(self, e):
		value = e.control.value
		error = self.engine.set_exclusive(value)
		self.set_audio("wasapi_exclusive", value, error, "Эксклюзивный режим недоступен")

	def on_gapless(self, e):
		value = e.control.value
		error = self.engine.set_gapless(value)
		self.set_audio("gapless", value, error)
		self.app.queue_next()

	def on_replaygain(self, e):
		value = e.control.selected[0]
		error = self.engine.set_replaygain(value)
		self.set_audio("replaygain", value, error)

	def on_volume_limit_move(self, e):
		self.volume_limit_label.value = f"{int(e.control.value)}%"
		self.volume_limit_label.update()

	def on_volume_limit_end(self, e):
		limit = int(e.control.value)
		self.store("volume_limit", limit)
		self.app.set_volume_limit(limit)

	def on_theme_mode(self, e):
		self.store("theme_mode", e.control.selected[0])
		apply_theme(self.page, self.settings)
		self.page.update()

	def set_accent(self, key: str):
		self.store("accent_color", key)
		apply_theme(self.page, self.settings)
		self.page.update()
		self.render_accents(update=True)

	def on_show_tech(self, e):
		self.store("show_tech_info", e.control.value)
		self.app.set_tech_visible(e.control.value)

	def on_show_visualizer(self, e):
		self.store("show_visualizer", e.control.value)
		self.app.set_visualizer_visible(e.control.value)