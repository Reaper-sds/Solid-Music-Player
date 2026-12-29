import copy
import json
import os
import sys
from pathlib import Path

if sys.platform == "win32":
    base_dir = Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
elif sys.platform == "darwin":
    base_dir = Path.home() / "Library" / "Application Support"
else:
    base_dir = Path(os.getenv("XDG_CONFIG_HOME", Path.home() / ".config"))

CONFIG_FILE = base_dir / "Solid" / "conf.json"

DEFAULTS = {
	"folders": [],
	"recursive_scan": True,
	"min_duration_sec": 10,
	"audio_device": "auto",
	"wasapi_exclusive": False,
	"gapless": True,
	"replaygain": "no",
	"volume_limit": 100,
	"theme_mode": "dark",
	"accent_color": "blue",
	"show_tech_info": True,
	"show_visualizer": True,
	"discord_client_id": "1584085505643905056",
	"discord_asset_key": "",
}


def load_settings() -> dict:
	settings = copy.deepcopy(DEFAULTS)
	try:
		saved = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
		if isinstance(saved, dict):
			settings.update(saved)
	except (OSError, ValueError):
		pass
	valid_accents = {"blue", "teal", "green", "orange", "red", "pink", "purple", "grey"}
	if settings.get("accent_color") not in valid_accents:
		settings["accent_color"] = DEFAULTS["accent_color"]
	settings["discord_client_id"] = DEFAULTS["discord_client_id"]
	return settings


def save_settings(settings: dict):
	CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
	CONFIG_FILE.write_text(json.dumps(settings, ensure_ascii=False, indent=4), encoding="utf-8")