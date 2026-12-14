"""Primitivas de áudio: ruído, filtros, reverberação, fades, limitador e exportação.

Tudo aqui é independente da interface gráfica. O áudio é sempre processado em
blocos (streaming) para que durações longas (60 min ou mais) não consumam
memória e para permitir progresso real e cancelamento.
"""
from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import threading
import wave
from pathlib import Path

import numpy as np
from scipy.signal import butter, fftconvolve, lfilter, sosfilt

from settings import app_dir

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


# ---------------------------------------------------------------------------
# Erros
# ---------------------------------------------------------------------------
class AudioError(Exception):
    """Erro com mensagem já legível para o utilizador."""


class Cancelled(AudioError):
    """Geração cancelada pelo utilizador."""


class FFmpegNotFound(AudioError):
    pass


class EncodeError(AudioError):
    pass


# ---------------------------------------------------------------------------
# FFmpeg
# ---------------------------------------------------------------------------
def find_ffmpeg(custom: str = "") -> str | None:
    """Procura o FFmpeg: caminho manual, pasta da app, imageio-ffmpeg, PATH."""
    candidates: list[Path] = []
    if custom:
        candidates.append(Path(custom))
    base = app_dir()
    candidates += [base / "ffmpeg" / "ffmpeg.exe", base / "ffmpeg.exe", base / "bin" / "ffmpeg.exe"]
    for c in candidates:
        if c.is_file():
            return str(c)
    try:
        import imageio_ffmpeg  # binário estático incluído via pip (sem compilação)

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).is_file():
            return exe
    except Exception:
        pass
    return shutil.which("ffmpeg")


FFMPEG_HELP = (
    "O FFmpeg não foi encontrado, por isso não é possível criar MP3.\n"
    "Execute install.bat (instala o pacote 'imageio-ffmpeg' automaticamente), "
    "ou indique o caminho do ffmpeg.exe no separador Configurações."
)

_DUR_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


def probe_duration(path: Path, ffmpeg: str | None) -> float:
    """Duração em segundos (0.0 se não for possível determinar)."""
    path = Path(path)
    if path.suffix.lower() == ".wav":
        try:
            with wave.open(str(path), "rb") as w:
                return w.getnframes() / float(w.getframerate())
        except (wave.Error, EOFError, OSError):
            pass
    if not ffmpeg:
        return 0.0
    try:
        proc = subprocess.run(
            [ffmpeg, "-hide_banner", "-i", str(path)],
            capture_output=True, text=True, errors="replace", timeout=30,
            creationflags=CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return 0.0
    m = _DUR_RE.search(proc.stderr or "")
    if not m:
        return 0.0
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


# ---------------------------------------------------------------------------
# DSP
# ---------------------------------------------------------------------------
def fold_frequency(f: float, lo: float, hi: float) -> float:
    """Leva f para o intervalo [lo, hi) por oitavas (mantém a nota/cor)."""
    for _ in range(32):
        if f >= hi:
            f /= 2.0
        elif f < lo:
            f *= 2.0
        else:
            break
    return min(max(f, lo), hi)


def pan_gains(pan: float) -> tuple[float, float]:
    """Panorâmica de potência constante, pan em [-1, 1]."""
    a = (max(-1.0, min(1.0, pan)) + 1.0) * math.pi / 4.0
    return math.cos(a), math.sin(a)


def slow_lfo(s0: int, n: int, sr: int, period: float, phase: float, grid: int = 512) -> np.ndarray:
    """LFO lento (0..1), contínuo entre blocos, calculado numa grelha e interpolado."""
    g0 = s0 // grid
    g1 = (s0 + n) // grid + 2
    gi = np.arange(g0, g1, dtype=np.float64) * grid
    vals = 0.5 + 0.5 * np.sin(2.0 * np.pi * (gi / sr / period + phase))
    return np.interp(np.arange(s0, s0 + n, dtype=np.float64), gi, vals)


def taper(wave_: np.ndarray, sr: int, seconds: float) -> np.ndarray:
    """Suaviza o fim de um evento para evitar cliques."""
    m = min(len(wave_), int(seconds * sr))
    if m > 1:
        env = (0.5 + 0.5 * np.cos(np.linspace(0.0, np.pi, m))).astype(wave_.dtype)
        wave_[-m:] *= env[:, None] if wave_.ndim == 2 else env
    return wave_


_PINK_B = np.array([0.049922035, -0.095993537, 0.050612699, -0.004408786])
_PINK_A = np.array([1.0, -2.494956002, 2.017265875, -0.522189400])


class ColorNoise:
    """Gerador de ruído branco/rosa/castanho em streaming (estéreo descorrelacionado)."""

    COLORS = ("white", "pink", "brown", "blue", "violet", "grey")

    def __init__(self, color: str, rng: np.random.Generator, channels: int = 2, sr: int = 44100):
        if color not in self.COLORS:
            raise ValueError(f"Cor de ruído desconhecida: {color}")
        self.color, self.rng, self.channels = color, rng, channels
        self.zi = {"white": None, "pink": np.zeros((3, channels)), "brown": np.zeros((1, channels)),
                   "blue": np.zeros((1, channels)), "violet": np.zeros((2, channels)), "grey": None}[color]
        # cinzento: branco com ênfase 1,5–6 kHz (aproximação da curva de igual sonoridade)
        self._grey = SOSFilter(design_sos(sr, band=(1500.0, 6000.0)), channels) if color == "grey" else None

    def __call__(self, n: int) -> np.ndarray:
        w = self.rng.standard_normal((n, self.channels))
        if self.color == "white":
            return w
        if self.color == "grey":
            return w + 2.5 * self._grey(w)
        if self.color == "blue":
            y, self.zi = lfilter([1.0, -1.0], [1.0], w, axis=0, zi=self.zi)
            return y
        if self.color == "violet":
            y, self.zi = lfilter([1.0, -2.0, 1.0], [1.0], w, axis=0, zi=self.zi)
            return y
        if self.color == "pink":
            y, self.zi = lfilter(_PINK_B, _PINK_A, w, axis=0, zi=self.zi)
        else:
            y, self.zi = lfilter([1.0], [1.0, -0.997], w, axis=0, zi=self.zi)
        return y


def design_sos(sr: int, lp: float | None = None, hp: float | None = None,
               band: tuple[float, float] | None = None, order: int = 2) -> np.ndarray | None:
    nyq = sr / 2.0 * 0.98
    parts = []
    if hp:
        parts.append(butter(order, min(hp, nyq), "highpass", fs=sr, output="sos"))
    if lp:
        parts.append(butter(order, min(lp, nyq), "lowpass", fs=sr, output="sos"))
    if band:
        lo, hi = band
        parts.append(butter(order, [min(lo, nyq * 0.9), min(hi, nyq)], "bandpass", fs=sr, output="sos"))
    return np.vstack(parts) if parts else None


class SOSFilter:
    """Filtro IIR com estado (contínuo entre blocos)."""

    def __init__(self, sos: np.ndarray | None, channels: int = 2):
        self.sos = sos
        self.zi = None if sos is None else np.zeros((sos.shape[0], 2, channels))

    def __call__(self, x: np.ndarray) -> np.ndarray:
        if self.sos is None:
            return x
        y, self.zi = sosfilt(self.sos, x, axis=0, zi=self.zi)
        return y


class DCBlocker:
    def __init__(self, r: float = 0.9995, channels: int = 2):
        self.r = r
        self.zi = np.zeros((1, channels))

    def __call__(self, x: np.ndarray) -> np.ndarray:
        y, self.zi = lfilter([1.0, -1.0], [1.0, -self.r], x, axis=0, zi=self.zi)
        return y


class StereoReverb:
    """Reverberação por convolução em streaming (overlap-add) com RI sintética estéreo."""

    def __init__(self, sr: int, seconds: float = 3.5, seed: int = 7, predelay: float = 0.025):
        rng = np.random.default_rng(seed)
        n = max(int(sr * seconds), 1024)
        t = np.arange(n) / sr
        ir = rng.standard_normal((n, 2)) * np.exp(-6.9 * t / seconds)[:, None]
        # cauda cada vez mais escura (absorção do ar)
        dark = np.linspace(0.15, 0.88, 8)
        out = np.zeros_like(ir)
        seg = n // len(dark) + 1
        for i, a in enumerate(dark):
            sl = slice(i * seg, min((i + 1) * seg, n))
            out[sl] = lfilter([1 - a], [1, -a], ir[sl], axis=0)
        ir = out
        pd = int(predelay * sr)
        ir[:pd] = 0.0
        ir /= np.sqrt(np.sum(ir ** 2, axis=0, keepdims=True)) + 1e-12
        self.ir = ir.astype(np.float32)
        self.tail = np.zeros((n - 1, 2), dtype=np.float64)

    def process(self, x: np.ndarray) -> np.ndarray:
        m = x.shape[0]
        out = np.empty((m, 2), dtype=np.float64)
        new_tail = np.empty_like(self.tail)
        for c in (0, 1):
            full = fftconvolve(x[:, c], self.ir[:, c])
            full[: len(self.tail)] += self.tail[:, c]
            out[:, c] = full[:m]
            new_tail[:, c] = full[m:]
        self.tail = new_tail
        return out


def soft_limit(x: np.ndarray, knee: float = 0.85) -> np.ndarray:
    """Limitador suave (tanh acima do joelho): nunca ultrapassa ±1, sem distorção dura."""
    ax = np.abs(x)
    over = ax > knee
    if over.any():
        head = 1.0 - knee
        x[over] = np.sign(x[over]) * (knee + head * np.tanh((ax[over] - knee) / head))
    return x


def fade_envelope(start: int, n: int, total: int, fade_in: int, fade_out: int) -> np.ndarray:
    """Envelope de fade-in/fade-out (cosseno) para o bloco [start, start+n)."""
    env = np.ones(n, dtype=np.float64)
    idx = np.arange(start, start + n, dtype=np.float64)
    if fade_in > 0 and start < fade_in:
        m = idx < fade_in
        env[m] *= 0.5 - 0.5 * np.cos(np.pi * idx[m] / fade_in)
    if fade_out > 0 and start + n > total - fade_out:
        rem = total - idx
        m = rem < fade_out
        env[m] *= 0.5 - 0.5 * np.cos(np.pi * np.clip(rem[m], 0, None) / fade_out)
    return env.astype(np.float32)


def to_pcm16(x: np.ndarray, rng: np.random.Generator) -> bytes:
    """Float estéreo → PCM 16-bit little-endian entrelaçado, com dither triangular."""
    d = (rng.random(x.shape, dtype=np.float32) - rng.random(x.shape, dtype=np.float32)) / 32768.0
    y = np.clip((x + d) * 32767.0, -32768.0, 32767.0)
    return np.rint(y).astype("<i2").tobytes()


# ---------------------------------------------------------------------------
# Saídas (MP3 via FFmpeg, WAV via módulo wave)
# ---------------------------------------------------------------------------
class Mp3Sink:
    """Codifica PCM recebido por pipe para MP3 (escreve em .part e renomeia no fim)."""

    def __init__(self, ffmpeg: str, final_path: Path, sr: int, bitrate: int, title: str, comment: str):
        self.final = Path(final_path)
        self.tmp = self.final.with_name(self.final.name + ".part")
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "s16le", "-ar", str(sr), "-ac", "2", "-i", "pipe:0",
            "-vn", "-c:a", "libmp3lame", "-b:a", f"{bitrate}k", "-ar", str(sr), "-ac", "2",
            "-id3v2_version", "3",
            "-metadata", f"title={title}", "-metadata", "artist=Music Studio",
            "-metadata", "genre=Ambient", "-metadata", f"comment={comment}",
            "-f", "mp3", str(self.tmp),
        ]
        try:
            self.proc = subprocess.Popen(
                cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                creationflags=CREATE_NO_WINDOW,
            )
        except OSError as exc:
            raise FFmpegNotFound(f"Não foi possível iniciar o FFmpeg ({exc}).\n{FFMPEG_HELP}") from exc
        self._err: list[bytes] = []
        self._drain = threading.Thread(target=self._read_stderr, daemon=True)
        self._drain.start()

    def _read_stderr(self) -> None:
        try:
            for line in self.proc.stderr:  # type: ignore[union-attr]
                self._err.append(line)
        except (OSError, ValueError):
            pass

    def _error_text(self) -> str:
        txt = b"".join(self._err).decode("utf-8", "replace").strip()
        return txt[-600:] if txt else "erro desconhecido"

    def write(self, pcm: bytes) -> None:
        try:
            self.proc.stdin.write(pcm)  # type: ignore[union-attr]
        except (BrokenPipeError, OSError, ValueError) as exc:
            self._drain.join(timeout=2)
            raise EncodeError(f"A conversão para MP3 falhou: {self._error_text()}") from exc

    def close(self) -> None:
        try:
            self.proc.stdin.close()  # type: ignore[union-attr]
        except OSError:
            pass
        rc = self.proc.wait()
        self._drain.join(timeout=5)
        if rc != 0:
            self._remove_tmp()
            raise EncodeError(f"A conversão para MP3 falhou (código {rc}): {self._error_text()}")
        try:
            os.replace(self.tmp, self.final)
        except OSError as exc:
            raise EncodeError(f"Não foi possível guardar o ficheiro MP3: {exc}") from exc

    def abort(self) -> None:
        try:
            self.proc.kill()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=5)
        except subprocess.SubprocessError:
            pass
        self._remove_tmp()

    def _remove_tmp(self) -> None:
        try:
            self.tmp.unlink(missing_ok=True)
        except OSError:
            pass


class WavSink:
    def __init__(self, final_path: Path, sr: int):
        self.final = Path(final_path)
        self.tmp = self.final.with_name(self.final.name + ".part")
        try:
            self.w = wave.open(str(self.tmp), "wb")
        except OSError as exc:
            raise AudioError(f"Não foi possível criar o ficheiro WAV: {exc}") from exc
        self.w.setnchannels(2)
        self.w.setsampwidth(2)
        self.w.setframerate(sr)

    def write(self, pcm: bytes) -> None:
        try:
            self.w.writeframes(pcm)
        except OSError as exc:
            raise AudioError(f"Falha ao escrever o WAV (disco cheio?): {exc}") from exc

    def close(self) -> None:
        self.w.close()
        os.replace(self.tmp, self.final)

    def abort(self) -> None:
        try:
            self.w.close()
        except Exception:
            pass
        try:
            self.tmp.unlink(missing_ok=True)
        except OSError:
            pass
