"""Definições persistentes do Music Studio (JSON em %APPDATA%\\MusicStudio)."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

APP_NAME = "Music Studio"
APP_FULL_NAME = "MUSIC STUDIO – Ambient, Relaxation & Instrumental Generator"
APP_VERSION = "1.2.0"

DURATION_PRESETS = [1, 5, 10, 15, 20, 30, 45, 60]          # minutos
FREQUENCY_PRESETS = [174, 396, 432, 528, 639, 741, 852]     # Hz
BITRATES = [128, 192, 256, 320]
SAMPLE_RATES = [44100, 48000]


def app_dir() -> Path:
    """Pasta da aplicação (funciona também dentro de um .exe do PyInstaller)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def config_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    path = Path(base) / "MusicStudio"
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_output_dir() -> Path:
    return Path.home() / "Music" / "Music Studio"


@dataclass
class Settings:
    output_dir: str = ""
    environments: list = field(default_factory=lambda: ["paz"])
    duration_minutes: int = 10
    use_custom_duration: bool = False
    custom_duration_minutes: float = 12.0
    auto_frequencies: bool = True
    frequencies: list = field(default_factory=lambda: [432])
    use_custom_frequency: bool = False
    custom_frequency: float = 432.0
    volume: int = 80            # volume de geração (%)
    intensity: int = 50         # intensidade dos sons (%)
    bitrate: int = 192
    sample_rate: int = 44100
    export_wav: bool = False
    track_name: str = ""
    autoplay_after_generation: bool = True
    player_volume: int = 70
    loop_mode: str = "off"      # off | one | all
    continuous: bool = True
    ffmpeg_path: str = ""
    audio_device: str = ""      # "" = predefinido do Windows
    brain_enabled: bool = False
    brain_band: str = "alpha"
    brain_custom: float = 10.0
    brain_mode: str = "binaural"      # binaural | isochronic
    brain_level: int = 50
    ui_scale: int = 90          # tamanho da interface (%)
    audio_backend: str = "windows"   # windows (nativo) | ffmpeg

    # ------------------------------------------------------------------
    @staticmethod
    def path() -> Path:
        return config_dir() / "settings.json"

    @classmethod
    def load(cls) -> "Settings":
        s = cls()
        try:
            data = json.loads(cls.path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if isinstance(data, dict):
            for f in fields(cls):
                if f.name in data and isinstance(data[f.name], type(getattr(s, f.name))):
                    setattr(s, f.name, data[f.name])
        s._sanitize()
        return s

    def _sanitize(self) -> None:
        if not self.output_dir:
            self.output_dir = str(default_output_dir())
        self.bitrate = self.bitrate if self.bitrate in BITRATES else 192
        self.sample_rate = self.sample_rate if self.sample_rate in SAMPLE_RATES else 44100
        self.volume = max(5, min(100, int(self.volume)))
        self.intensity = max(0, min(100, int(self.intensity)))
        self.player_volume = max(0, min(100, int(self.player_volume)))
        self.custom_duration_minutes = max(0.5, min(240.0, float(self.custom_duration_minutes)))
        self.custom_frequency = max(20.0, min(2000.0, float(self.custom_frequency)))
        self.brain_custom = max(0.5, min(60.0, float(self.brain_custom)))
        self.brain_level = max(0, min(100, int(self.brain_level)))
        if self.brain_mode not in ("binaural", "isochronic"):
            self.brain_mode = "binaural"
        self.ui_scale = max(70, min(140, int(self.ui_scale)))
        if self.audio_backend not in ("windows", "ffmpeg"):
            self.audio_backend = "windows"
        if self.loop_mode not in ("off", "one", "all"):
            self.loop_mode = "off"

    def save(self) -> None:
        try:
            tmp = self.path().with_suffix(".tmp")
            tmp.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.path())
        except OSError:
            pass  # falha ao guardar preferências nunca deve impedir a utilização
