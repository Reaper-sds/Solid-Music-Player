from pathlib import Path

import flet as ft
import numpy as np

try:
	import miniaudio
except ImportError:
	miniaudio = None

SAMPLE_RATE = 22050
FPS = 30
N_FFT = 2048
BARS = 20
F_MIN, F_MAX = 40.0, 10000.0


class VisualizerError(Exception):
	pass

def _band_edges() -> list[int]:
	freqs = np.geomspace(F_MIN, F_MAX, BARS + 1)
	edges = np.round(freqs * N_FFT / SAMPLE_RATE).astype(int)
	for i in range(1, len(edges)):
		edges[i] = max(edges[i], edges[i - 1] + 1)
	return edges.tolist()


EDGES = _band_edges()


def analyze(path: str) -> np.ndarray:
	if miniaudio is None:
		raise VisualizerError("Не установлен miniaudio: pip install miniaudio")
	if Path(path).suffix.lower() == ".m4a":
		raise VisualizerError("Формат m4a не поддерживается визуализатором")

	try:
		data = Path(path).read_bytes()
		decoded = miniaudio.decode(
			data,
			output_format=miniaudio.SampleFormat.SIGNED16,
			nchannels=1,
			sample_rate=SAMPLE_RATE,
		)
	except OSError as exc:
		raise VisualizerError(f"Не удалось прочитать файл: {exc}") from exc
	except Exception as exc:
		raise VisualizerError(f"Не удалось декодировать файл: {exc}") from exc

	samples = np.asarray(decoded.samples, dtype=np.float32) / 32768.0
	hop = SAMPLE_RATE // FPS
	if len(samples) < N_FFT + hop:
		raise VisualizerError("Трек слишком короткий")

	frames = np.lib.stride_tricks.sliding_window_view(samples, N_FFT)[::hop]
	window = np.hanning(N_FFT).astype(np.float32)

	levels = np.empty((len(frames), BARS), dtype=np.float32)
	chunk = 1024
	for start in range(0, len(frames), chunk):
		spectrum = np.abs(np.fft.rfft(frames[start:start + chunk] * window, axis=1))
		for b in range(BARS):
			levels[start:start + chunk, b] = spectrum[:, EDGES[b]:EDGES[b + 1]].max(axis=1)

	db = 20.0 * np.log10(levels + 1e-6)
	low = np.percentile(db, 10, axis=0)
	high = np.percentile(db, 99, axis=0)
	normalized = np.clip((db - low) / np.maximum(high - low, 1e-3), 0.0, 1.0)
	return (normalized ** 1.8).astype(np.float32)


def frame_at(spectrum: np.ndarray, seconds: float) -> np.ndarray | None:
	index = int(seconds * FPS)
	return spectrum[index] if 0 <= index < len(spectrum) else None

BAR_WIDTH = 4
BAR_SPACING = 2
MIN_HEIGHT = 3
DECAY = 0.78


class BarsVisualizer:
	def __init__(self, height: int = 44, visible: bool = True):
		self.height = height
		self.levels = [0.0] * BARS
		self.bars = [
			ft.Container(width=BAR_WIDTH, height=MIN_HEIGHT, border_radius=2, bgcolor=ft.Colors.PRIMARY)
			for _ in range(BARS)
		]
		self.row = ft.Row(self.bars, spacing=BAR_SPACING, vertical_alignment=ft.CrossAxisAlignment.END)
		self.error_text = ft.Text("", size=10, color=ft.Colors.ERROR, max_lines=4,
								  overflow=ft.TextOverflow.ELLIPSIS, visible=False)
		self.control = ft.Container(
			content=ft.Column([self.error_text, self.row], spacing=0, alignment=ft.MainAxisAlignment.END),
			width=BARS * (BAR_WIDTH + BAR_SPACING),
			height=height,
			alignment=ft.Alignment.BOTTOM_CENTER,
			visible=visible,
		)

	def step(self, frame=None) -> bool:
		changed = False
		for i, bar in enumerate(self.bars):
			target = float(frame[i]) if frame is not None else 0.0
			old = self.levels[i]
			level = max(target, old * DECAY)
			if level < 0.01:
				level = 0.0
			if abs(level - old) > 0.01 or (level == 0.0 and old != 0.0):
				changed = True
			self.levels[i] = level
			bar.height = MIN_HEIGHT + level * (self.height - MIN_HEIGHT)
		return changed

	def set_error(self, message: str | None):
		self.error_text.value = message or ""
		self.error_text.visible = bool(message)
		self.row.visible = not message