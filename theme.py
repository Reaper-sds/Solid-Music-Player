import flet as ft

ACCENTS = {
	"blue": ("Синий", ft.Colors.BLUE),
	"teal": ("Бирюзовый", ft.Colors.TEAL),
	"green": ("Зелёный", ft.Colors.GREEN),
	"orange": ("Оранжевый", ft.Colors.ORANGE),
	"red": ("Красный", ft.Colors.RED),
	"pink": ("Розовый", ft.Colors.PINK),
	"purple": ("Фиолетовый", ft.Colors.PURPLE),
	"grey": ("Серый", "#808080"),
}

THEME_MODES = {
	"dark": ("Тёмная", ft.ThemeMode.DARK, ft.Icons.DARK_MODE),
	"light": ("Светлая", ft.ThemeMode.LIGHT, ft.Icons.LIGHT_MODE),
	"system": ("Системная", ft.ThemeMode.SYSTEM, ft.Icons.BRIGHTNESS_AUTO),
}


def _neutral_grey_scheme(dark: bool) -> ft.ColorScheme:
	if dark:
		return ft.ColorScheme(
			primary="#D0D0D0",
			on_primary="#202020",
			primary_container="#454545",
			on_primary_container="#F2F2F2",
			secondary="#BDBDBD",
			on_secondary="#202020",
			secondary_container="#3C3C3C",
			on_secondary_container="#EEEEEE",
			tertiary="#AFAFAF",
			on_tertiary="#202020",
			tertiary_container="#383838",
			on_tertiary_container="#EEEEEE",
			surface_tint="#808080",
			surface="#121212",
			surface_container="#1E1E1E",
		)
	return ft.ColorScheme(
		primary="#606060",
		on_primary="#FFFFFF",
		primary_container="#E5E5E5",
		on_primary_container="#202020",
		secondary="#686868",
		on_secondary="#FFFFFF",
		secondary_container="#E8E8E8",
		on_secondary_container="#202020",
		tertiary="#707070",
		on_tertiary="#FFFFFF",
		tertiary_container="#ECECEC",
		on_tertiary_container="#202020",
		surface_tint="#808080",
		surface="#FFFFFF",
		surface_container="#F2F2F2",
	)


def make_theme(seed, dark: bool) -> ft.Theme:
	inactive_track = "#555555" if dark else "#D2D2D2"
	slider = ft.SliderTheme(
		track_height=4,
		active_track_color=seed,
		inactive_track_color=inactive_track,
		disabled_active_track_color=seed,
		disabled_inactive_track_color=inactive_track,
	)

	options = {"color_scheme_seed": seed, "slider_theme": slider}
	new_flet = hasattr(ft, "ThemeSurfaces")
	if new_flet:
		options["surfaces"] = ft.ThemeSurfaces.NEUTRAL

	if seed == "#808080":
		options["color_scheme"] = _neutral_grey_scheme(dark)
	elif dark and not new_flet:
		options["color_scheme"] = ft.ColorScheme(surface="#121212", surface_container="#1E1E1E")

	return ft.Theme(**options)


def apply_theme(page: ft.Page, settings: dict):
	accent_key = settings.get("accent_color", "blue")
	if accent_key not in ACCENTS:
		accent_key = "blue"
		settings["accent_color"] = accent_key

	seed = ACCENTS[accent_key][1]
	page.theme = make_theme(seed, dark=False)
	page.dark_theme = make_theme(seed, dark=True)
	page.theme_mode = THEME_MODES.get(settings.get("theme_mode"), THEME_MODES["dark"])[1]