"""Auto-teste do motor (sem interface): python main.py --selftest [pasta]"""
from __future__ import annotations

import sys
import tempfile
import time
import wave
from pathlib import Path

import logging

import numpy as np

from audio_engine import find_ffmpeg, probe_duration
from music_generator import ENVIRONMENTS, GenerationSpec, generate


def say(msg: str) -> None:
    """Imprime e regista (o .exe não tem consola; ver music_studio.log)."""
    print(msg)
    logging.getLogger("music_studio").info(msg)


def run(argv: list[str] | None = None) -> int:
    argv = argv or []
    out = Path(argv[0]) if argv else Path(tempfile.mkdtemp(prefix="music_studio_test_"))
    ffmpeg = find_ffmpeg()
    say(f"FFmpeg: {ffmpeg}")
    if not ffmpeg:
        say("FALHA: FFmpeg não encontrado")
        return 1
    failures = 0
    for key in ENVIRONMENTS:
        spec = GenerationSpec([key], 8, str(out), 44100, 128, 0.8, 0.5, export_wav=True, name=f"teste_{key}", seed=1)
        t0 = time.time()
        res = generate(spec)
        with wave.open(str(res.wav), "rb") as w:
            frames = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").reshape(-1, 2)
        peak = np.abs(frames).max() / 32768
        rms = float(np.sqrt(np.mean((frames / 32768.0) ** 2)))
        mp3_dur = probe_duration(res.mp3, ffmpeg)
        ok = abs(mp3_dur - 8) < 0.2 and 0.05 < peak < 1.0 and rms > 0.005 and res.mp3.stat().st_size > 2000
        failures += not ok
        say(f"{'OK ' if ok else 'ERRO'} {key:12s} pico={peak:.2f} rms={rms:.3f} mp3={mp3_dur:.2f}s  {time.time() - t0:.1f}s")
    say(f"Ficheiros em: {out}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
