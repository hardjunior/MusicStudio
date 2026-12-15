"""Motor de composição: ambientes, camadas sonoras e geração em streaming.

Cada ambiente é uma receita de camadas (pads, piano digital, ruídos, chuva,
ondas, vento, pássaros, taças…). As frequências escolhidas servem de notas
raiz criativas para as camadas tonais; não têm qualquer pretensão terapêutica.

Convenção de níveis: camadas contínuas são calibradas para um RMS = ``level``;
camadas de eventos (piano, taças, pássaros…) para um pico = ``level``.
A mistura final é normalizada (pico/RMS medidos nos primeiros segundos) e
protegida por um limitador suave.
"""
from __future__ import annotations

import math
import re
import secrets
import shutil
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np
from scipy.signal import iirpeak, lfilter

from audio_engine import (
    AudioError, Cancelled, ColorNoise, DCBlocker, FFMPEG_HELP, FFmpegNotFound, Mp3Sink,
    SOSFilter, StereoReverb, WavSink, design_sos, fade_envelope, find_ffmpeg, fold_frequency,
    pan_gains, slow_lfo, soft_limit, taper, to_pcm16,
)

CHUNK_SECONDS = 10.0
ANALYSIS_SECONDS = 40.0
CAL_SECONDS = 12.0

PENTATONIC = (1.0, 9 / 8, 5 / 4, 3 / 2, 5 / 3)          # escala pentatónica maior (entoação justa)
MINOR_PENTA = (1.0, 6 / 5, 4 / 3, 3 / 2, 9 / 5)


@dataclass
class Ctx:
    sr: int
    intensity: float
    freqs: tuple
    bpm: float
    seed: int

    @property
    def density(self) -> float:      # densidade de eventos
        return 0.4 + 1.2 * self.intensity

    @property
    def texture(self) -> float:      # peso das texturas naturais
        return 0.6 + 0.8 * self.intensity


# ---------------------------------------------------------------------------
# Camadas
# ---------------------------------------------------------------------------
class Layer:
    wet_default = False
    scales = False          # o nível acompanha a intensidade

    def __init__(self, ctx: Ctx, rng: np.random.Generator, level: float = 0.1,
                 wet: bool | None = None, evolve: float = 0.3, arr: str | None = None,
                 arr_bars: int = 4, duck: float = 0.0, **params):
        self.ctx, self.sr, self.rng = ctx, ctx.sr, rng
        self.level = level * (ctx.texture if self.scales else 1.0)
        self.wet = self.wet_default if wet is None else wet
        self.evolve = evolve
        self.arr, self.arr_bars, self.duck = arr, arr_bars, duck
        self.evo = [(rng.uniform(45, 110), rng.random()), (rng.uniform(90, 210), rng.random())]
        self.gain = 1.0
        self.setup(**params)

    def setup(self) -> None:
        pass

    def raw(self, s0: int, n: int) -> np.ndarray:
        raise NotImplementedError

    def calibrate(self) -> float:
        y = self.raw(0, int(CAL_SECONDS * self.sr))[self.sr // 2:]
        rms = float(np.sqrt(np.mean(y ** 2)))
        return self.level / rms if rms > 1e-9 else 0.0

    def render(self, s0: int, n: int) -> np.ndarray:
        y = self.raw(s0, n) * self.gain
        if self.evolve > 0:
            (p1, f1), (p2, f2) = self.evo
            env = 1.0 - self.evolve * (0.6 * slow_lfo(s0, n, self.sr, p1, f1)
                                       + 0.4 * slow_lfo(s0, n, self.sr, p2, f2))
            y = y * env[:, None]
        if self.arr or self.duck > 0:
            y = y * self.groove_env(s0, n)[:, None]
        return y

    def groove_env(self, s0: int, n: int) -> np.ndarray:
        """Arranjo por secções (arr: 1 dígito 0-9 por secção de arr_bars compassos) e side-chain
        (duck) sincronizados com a grelha da bateria (começa aos 0,5 s)."""
        beat = 60.0 / self.ctx.bpm
        bar = 4.0 * beat
        g = 256
        gi = np.arange(s0 // g, (s0 + n) // g + 2, dtype=np.float64) * g
        t = gi / self.sr - 0.5
        env = np.ones_like(t)
        if self.arr:
            sec = self.arr_bars * bar
            levels = np.array([int(c) / 9.0 for c in self.arr])
            pos = t / sec
            idx = np.floor(pos).astype(int)
            frac = pos - idx
            cur, nxt = levels[idx % len(levels)], levels[(idx + 1) % len(levels)]
            ramp = beat / sec                                   # transição de 1 tempo antes da secção seguinte
            x = np.clip((frac - (1.0 - ramp)) / ramp, 0.0, 1.0)
            env *= cur + (nxt - cur) * (x * x * (3.0 - 2.0 * x))
        if self.duck > 0:
            env *= 1.0 - self.duck * np.exp(-(np.mod(t, beat) / beat) * 5.0)
        return np.interp(np.arange(s0, s0 + n, dtype=np.float64), gi, env)


class NoiseLayer(Layer):
    scales = True

    def setup(self, color="pink", lp=None, hp=None, band=None, order=2, am=0.0, am_period=20.0):
        self.noise = ColorNoise(color, self.rng, sr=self.sr)
        self.filt = SOSFilter(design_sos(self.sr, lp=lp, hp=hp, band=band, order=order))
        self.am, self.am_period = am, am_period
        self.am_ph = self.rng.random(2)

    def raw(self, s0, n):
        y = self.filt(self.noise(n))
        if self.am > 0:
            for c in (0, 1):
                y[:, c] *= 1.0 - self.am * slow_lfo(s0, n, self.sr, self.am_period * (1 + 0.07 * c), self.am_ph[c])
        return y


class DropsLayer(Layer):
    """Gotas de chuva / água: impulsos aleatórios através de ressonadores."""
    scales = True

    def setup(self, density=40.0, f0=2500.0, q=4.0, spread=(0.6, 1.0, 1.7)):
        self.density = density
        self.res = []
        for k in spread:
            b, a = iirpeak(min(f0 * k, self.sr * 0.42), q, fs=self.sr)
            self.res.append([b, a, np.zeros((2, 2))])

    def raw(self, s0, n):
        cnt = int(self.rng.poisson(self.density * self.ctx.density * n / self.sr))
        pos = self.rng.integers(0, n, cnt)
        amp = np.minimum(self.rng.gamma(3.0, 1.0 / 3.0, cnt), 2.0)
        band = self.rng.integers(0, len(self.res), cnt)
        pan = self.rng.random(cnt)
        out = np.zeros((n, 2))
        for i, r in enumerate(self.res):
            x = np.zeros((n, 2))
            m = band == i
            np.add.at(x[:, 0], pos[m], amp[m] * (1 - pan[m]))
            np.add.at(x[:, 1], pos[m], amp[m] * pan[m])
            y, r[2] = lfilter(r[0], r[1], x, axis=0, zi=r[2])
            out += y
        return out


class WavesLayer(Layer):
    scales = True

    def setup(self, period=11.0, foam=0.4, lp=1100.0):
        self.period, self.foam = period, foam
        self.nb = ColorNoise("pink", self.rng)
        self.nf = ColorNoise("pink", self.rng)
        self.fb = SOSFilter(design_sos(self.sr, lp=lp))
        self.ff = SOSFilter(design_sos(self.sr, hp=1800.0))
        self.ph = self.rng.random((2, 2))

    def raw(self, s0, n):
        body, foam = self.fb(self.nb(n)), self.ff(self.nf(n))
        for c in (0, 1):
            p = self.period * (1 + 0.11 * c)
            s = 0.65 * slow_lfo(s0, n, self.sr, p, self.ph[c, 0]) + 0.35 * slow_lfo(s0, n, self.sr, p * 0.61, self.ph[c, 1])
            sf = 0.65 * slow_lfo(s0, n, self.sr, p, self.ph[c, 0] + 0.1) + 0.35 * slow_lfo(s0, n, self.sr, p * 0.61, self.ph[c, 1] + 0.1)
            body[:, c] *= 0.08 + 0.92 * s ** 2
            foam[:, c] *= sf ** 4
        return body + self.foam * foam


class WindLayer(Layer):
    scales = True

    def setup(self, lo=200.0, hi=1400.0, gust=13.0, order=2):
        self.noise = ColorNoise("pink", self.rng)
        self.filt = SOSFilter(design_sos(self.sr, band=(lo, hi), order=order))
        self.gust = gust
        self.ph = self.rng.random((2, 2))

    def raw(self, s0, n):
        y = self.filt(self.noise(n))
        for c in (0, 1):
            g = 0.55 * slow_lfo(s0, n, self.sr, self.gust * (1 + 0.1 * c), self.ph[c, 0]) \
                + 0.45 * slow_lfo(s0, n, self.sr, self.gust * 0.37, self.ph[c, 1])
            y[:, c] *= 0.2 + 0.8 * g ** 1.6
        return y


class PadLayer(Layer):
    """Pad atmosférico / drone: vozes sinusoidais com desafinação estéreo e respiração lenta."""
    wet_default = True

    def setup(self, chord=(1.0, 1.5, 2.0), lo=130.0, hi=260.0, detune=7.0, harmonics=(1.0, 0.25, 0.1),
              depth=0.5, lfo=(16.0, 48.0), max_voices=8):
        freqs = set()
        for root in self.ctx.freqs:
            base = fold_frequency(root, lo, hi)
            for r in chord:
                if base * r < 2500.0:
                    freqs.add(round(base * r, 3))
        freqs = sorted(freqs)
        if len(freqs) > max_voices:
            freqs = [freqs[i] for i in np.linspace(0, len(freqs) - 1, max_voices).round().astype(int)]
        self.harm = harmonics
        self.depth = depth
        self.voices = []
        for f in freqs:
            for c in (0, 1):
                self.voices.append(dict(
                    f=f * 2 ** (self.rng.uniform(-detune, detune) / 1200), ch=c, ph=self.rng.random(),
                    per=self.rng.uniform(*lfo), lph=self.rng.random(), w=self.rng.uniform(0.6, 1.0)))

    def raw(self, s0, n):
        t = np.arange(s0, s0 + n, dtype=np.float64) / self.sr
        out = np.zeros((n, 2), dtype=np.float32)
        two_pi = np.float32(2 * np.pi)
        for v in self.voices:
            ph = ((v["f"] * t + v["ph"]) % 1.0).astype(np.float32)
            sig = np.sin(two_pi * ph)
            for h, a in enumerate(self.harm[1:], 2):
                if v["f"] * h < self.sr * 0.45:
                    sig += np.float32(a) * np.sin(np.float32(2 * np.pi * h) * ph)
            am = 1.0 - self.depth * (1.0 - slow_lfo(s0, n, self.sr, v["per"], v["lph"]))
            out[:, v["ch"]] += sig * (am * v["w"]).astype(np.float32)
        return out.astype(np.float64)


class ScaleWalker:
    """Caminha por uma escala; muda lentamente de raiz (progressão harmónica suave)."""

    def __init__(self, ctx: Ctx, rng, lo, hi, octaves, scale, hold=(30.0, 70.0)):
        self.rng, self.hold = rng, hold
        self.pools = []
        for root in ctx.freqs:
            base = fold_frequency(root, lo, hi)
            pool = sorted({round(base * o * r, 3) for o in octaves for r in scale})
            self.pools.append([f for f in pool if f < 3500])
        self.cur = int(rng.integers(len(self.pools)))
        self.idx = len(self.pools[self.cur]) // 2
        self.until = 0.0

    def next(self, t: float, steps=(-2, -1, -1, 1, 1, 2)) -> float:
        if t >= self.until:
            self.cur = int(self.rng.integers(len(self.pools)))
            self.until = t + self.rng.uniform(*self.hold)
        pool = self.pools[self.cur]
        i = self.idx + int(self.rng.choice(steps))
        if i < 0 or i >= len(pool):
            i = self.idx - (i - self.idx)          # reflete nos extremos
        self.idx = int(np.clip(i, 0, len(pool) - 1))
        return pool[self.idx]


class EventLayer(Layer):
    """Camada de eventos esparsos; as caudas atravessam blocos através de ``carry``."""
    tail_s = 8.0

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.tail = int(self.tail_s * self.sr)
        self.carry = np.zeros((self.tail, 2))
        self.next_t = float(self.rng.uniform(0.2, 2.0) * self.sr)

    def make_event(self) -> tuple[np.ndarray, float]:
        raise NotImplementedError

    def raw(self, s0, n):
        buf = np.zeros((n + self.tail, 2))
        buf[: self.tail] += self.carry
        while self.next_t < s0 + n:
            wave_, gap = self.make_event()
            off = max(int(self.next_t - s0), 0)
            m = min(len(wave_), len(buf) - off)
            buf[off: off + m] += wave_[:m]
            self.next_t += max(gap, 0.02) * self.sr
        self.carry = buf[n: n + self.tail].copy()
        return buf[:n]

    def calibrate(self) -> float:
        peaks = [float(np.max(np.abs(self.make_event()[0]))) for _ in range(8)]
        p = float(np.mean(peaks))
        return self.level / p if p > 1e-9 else 0.0

    def stereo(self, mono: np.ndarray, pan: float) -> np.ndarray:
        l, r = pan_gains(pan)
        return np.stack([mono * l, mono * r], axis=1).astype(np.float64)

    @property
    def now(self) -> float:
        return self.next_t / self.sr


def piano_tone(f: float, sr: int, vel: float, rng, dur=6.0, decay=3.0) -> np.ndarray:
    """Piano digital: parciais ligeiramente inarmónicos, decaimento por parcial, batimento de cordas."""
    n = int(dur * sr)
    t = np.arange(n, dtype=np.float32) / sr
    out = np.zeros(n, dtype=np.float32)
    tau0 = float(np.clip(decay * (260.0 / f) ** 0.35, 1.2, 6.0))
    beat = rng.uniform(0.15, 0.7)
    for k in range(1, 11):
        fk = k * f * math.sqrt(1 + 0.0004 * k * k)
        if fk > min(9000.0, sr * 0.42):
            break
        a = (k ** -1.15) * (vel ** (0.6 * (k - 1)))
        env = np.exp(-t / (tau0 / (1 + 0.5 * (k - 1))))
        part = np.sin(np.float32(2 * np.pi * fk) * t + np.float32(rng.uniform(0, 0.6)))
        if k <= 3:
            part *= np.float32(0.8) + np.float32(0.2) * np.cos(np.float32(2 * np.pi * beat * k) * t)
        out += np.float32(a) * env * part
    out *= 1.0 - np.exp(-t / 0.003)
    return taper(out, sr, 0.6)


class PianoLayer(EventLayer):
    wet_default = True
    tail_s = 7.0

    def setup(self, lo=130.0, hi=260.0, octaves=(1, 2, 4), scale=PENTATONIC, rest=0.18,
              chord_p=0.15, vel=(0.45, 1.0), decay=3.0):
        self.walker = ScaleWalker(self.ctx, self.rng, lo, hi, octaves, scale)
        self.beat = 60.0 / self.ctx.bpm
        self.rest, self.chord_p, self.vel, self.decay = rest, chord_p, vel, decay

    def make_event(self):
        f = self.walker.next(self.now)
        vel = float(self.rng.uniform(*self.vel))
        pan = float(self.rng.uniform(-0.5, 0.5))
        mono = piano_tone(f, self.sr, vel, self.rng, dur=self.tail_s - 1, decay=self.decay)
        if self.rng.random() < self.chord_p:
            mono += 0.6 * piano_tone(f * 1.5, self.sr, vel * 0.8, self.rng, dur=self.tail_s - 1, decay=self.decay)
        gap = self.beat * float(self.rng.choice([1, 1.5, 2, 2, 3, 4])) / self.ctx.density
        if self.rng.random() < self.rest:
            gap *= self.rng.uniform(2.5, 5.0)
        return self.stereo(mono, pan), gap


class SynthLayer(EventLayer):
    """Synth ambiente: notas suaves em arpejo com eco ping-pong."""
    wet_default = True
    tail_s = 10.0

    def setup(self, lo=260.0, hi=520.0, octaves=(1, 2), scale=PENTATONIC, rest=0.25,
              decay=1.8, bright=0.35, step=0.5, dur=5.0, echo=True):
        self.walker = ScaleWalker(self.ctx, self.rng, lo, hi, octaves, scale)
        self.beat = 60.0 / self.ctx.bpm
        self.rest, self.decay, self.bright, self.step = rest, decay, bright, step
        self.dur, self.echo = dur, echo

    def make_event(self):
        f = self.walker.next(self.now, steps=(-2, -1, 1, 1, 2, 3))
        n = int(self.dur * self.sr)
        t = np.arange(n, dtype=np.float32) / self.sr
        env = (1 - np.exp(-t / 0.025)) * np.exp(-t / self.decay)
        chans = []
        for det in (0.9975, 1.0025):
            fc = f * det
            s = np.sin(np.float32(2 * np.pi * fc) * t)
            s += np.float32(self.bright) * np.sin(np.float32(4 * np.pi * fc) * t) * np.exp(-t / (self.decay * 0.6))
            s += np.float32(0.12) * np.sin(np.float32(6 * np.pi * fc) * t) * np.exp(-t / (self.decay * 0.35))
            chans.append(s * env)
        wave_ = np.stack(chans, axis=1)
        delay = int(self.beat * 0.75 * self.sr)
        total = np.zeros((n + 3 * delay, 2))
        total[:n] += wave_
        for k in range(1, 4 if self.echo else 1):                # eco ping-pong
            seg = wave_[:, ::-1] if k % 2 else wave_
            total[k * delay: k * delay + n] += seg * (0.5 ** k)
        total = taper(total, self.sr, 0.6)
        gap = self.beat * self.step / self.ctx.density
        if self.rng.random() < self.rest:
            gap *= self.rng.uniform(2.0, 6.0)
        return total, gap


class BowlLayer(EventLayer):
    """Taças tibetanas / sinos: parciais inarmónicos de longo decaimento."""
    wet_default = True
    tail_s = 22.0

    def setup(self, lo=180.0, hi=360.0, gap=(9.0, 20.0), ratios=(1.0, 2.76, 5.4, 8.93),
              amps=(1.0, 0.5, 0.22, 0.1), taus=(9.0, 6.0, 3.5, 2.0), mult=(1.0, 1.5, 2.0)):
        self.lo, self.hi, self.gap = lo, hi, gap
        self.ratios, self.amps, self.taus, self.mult = ratios, amps, taus, mult

    def make_event(self):
        root = float(self.rng.choice(self.ctx.freqs))
        f = fold_frequency(root, self.lo, self.hi) * float(self.rng.choice(self.mult))
        n = int((self.tail_s - 1) * self.sr)
        t = np.arange(n, dtype=np.float32) / self.sr
        out = np.zeros(n, dtype=np.float32)
        for i, (r, a, tau) in enumerate(zip(self.ratios, self.amps, self.taus)):
            fk = f * r
            if fk > self.sr * 0.42:
                break
            part = np.sin(np.float32(2 * np.pi * fk) * t + np.float32(self.rng.uniform(0, 6.28)))
            part *= np.float32(0.85) + np.float32(0.15) * np.cos(np.float32(2 * np.pi * self.rng.uniform(0.3, 1.4) * (i + 1) ** 0.5) * t)
            out += np.float32(a) * np.exp(-t / tau) * part
        out *= 1.0 - np.exp(-t / 0.02)
        out = taper(out, self.sr, 2.0)
        gap = float(self.rng.uniform(*self.gap)) / self.ctx.density
        return self.stereo(out, float(self.rng.uniform(-0.6, 0.6))), gap


class BirdsLayer(EventLayer):
    wet_default = True
    tail_s = 4.0

    def setup(self, gap=(3.0, 9.0), fmin=2600.0, fmax=5600.0):
        self.gap, self.fmin, self.fmax = gap, fmin, fmax

    def _chirp(self, f0, f1, dur, curve, vib):
        n = int(dur * self.sr)
        x = np.linspace(0, 1, n, endpoint=False)
        f = f0 + (f1 - f0) * x ** curve + vib * np.sin(2 * np.pi * 38 * x * dur)
        ph = 2 * np.pi * np.cumsum(f) / self.sr
        return np.sin(ph) * np.sin(np.pi * x) ** 1.4

    def make_event(self):
        rng = self.rng
        buf = np.zeros(int(2.6 * self.sr))
        pos = 0
        if rng.random() < 0.3:                                    # trinado
            f0 = rng.uniform(self.fmin, self.fmax)
            for _ in range(int(rng.integers(6, 13))):
                c = self._chirp(f0, f0 + rng.uniform(-300, 500), 0.05, 1.0, 40)
                buf[pos: pos + len(c)] += c * rng.uniform(0.6, 1.0)
                pos += int(0.085 * self.sr)
        else:
            for _ in range(int(rng.integers(2, 6))):
                f0 = rng.uniform(self.fmin, self.fmax)
                c = self._chirp(f0, f0 + rng.uniform(-1000, 1200), rng.uniform(0.08, 0.22),
                                rng.uniform(0.6, 1.6), rng.uniform(0, 160))
                buf[pos: pos + len(c)] += c * rng.uniform(0.6, 1.0)
                pos += len(c) + int(rng.uniform(0.07, 0.2) * self.sr)
        buf = buf[: max(pos, 1)]
        gap = float(rng.uniform(*self.gap)) / self.ctx.density
        return self.stereo(buf, float(rng.uniform(-0.8, 0.8))), gap


LAYER_KINDS = {
    "noise": NoiseLayer, "drops": DropsLayer, "waves": WavesLayer, "wind": WindLayer,
    "pad": PadLayer, "piano": PianoLayer, "synth": SynthLayer, "bowl": BowlLayer, "birds": BirdsLayer,
}
LAYER_LABELS = {
    "noise": "ruído", "drops": "gotas", "waves": "ondas", "wind": "vento", "pad": "pads atmosféricos",
    "piano": "piano digital", "synth": "synth", "bowl": "taças/sinos", "birds": "pássaros",
}


def build_layer(kind: str, params: dict, ctx: Ctx, index: int) -> Layer:
    cls = LAYER_KINDS[kind]
    twin = cls(ctx, np.random.default_rng([ctx.seed, index, 2]), **params)
    layer = cls(ctx, np.random.default_rng([ctx.seed, index, 1]), **params)
    layer.gain = twin.calibrate()
    return layer


# ---------------------------------------------------------------------------
# Ambientes
# ---------------------------------------------------------------------------
def L(kind: str, **p):
    return (kind, p)


@dataclass(frozen=True)
class Environment:
    key: str
    label: str
    category: str
    description: str
    frequency: float
    bpm: float
    reverb: float
    layers: tuple

    def summary(self) -> str:
        kinds = []
        for k, _ in self.layers:
            if LAYER_LABELS[k] not in kinds:
                kinds.append(LAYER_LABELS[k])
        return (f"{self.description}\nFrequência base: {self.frequency:g} Hz · Andamento: {self.bpm:g} BPM · "
                f"Reverb: {int(self.reverb * 100)}%\nCamadas: {', '.join(kinds)}")


CAT_PEACE, CAT_NATURE, CAT_NOISE, CAT_MUSIC = "Paz e Bem-estar", "Natureza e Água", "Ruídos", "Música"

_ENVS = [
    Environment("paz", "Paz e Tranquilidade", CAT_PEACE, "Pads suaves, piano esparso e um grave calmo.", 432, 52, 0.55, (
        L("pad", level=0.10, chord=(1, 1.5, 2)),
        L("pad", level=0.07, chord=(1,), lo=55, hi=110, harmonics=(1, 0.15), depth=0.3),
        L("piano", level=0.22),
        L("noise", level=0.02, color="pink", lp=1200, evolve=0.5))),
    Environment("harmonia", "Harmonia", CAT_PEACE, "Acordes abertos, arpejos de synth e taças distantes.", 528, 60, 0.6, (
        L("pad", level=0.10, chord=(1, 1.25, 1.5, 2)),
        L("pad", level=0.06, chord=(1,), lo=55, hi=110, harmonics=(1, 0.2), depth=0.3),
        L("synth", level=0.14, rest=0.35),
        L("bowl", level=0.12, gap=(14, 26)))),
    Environment("meditacao", "Meditação", CAT_PEACE, "Taças tibetanas, drone profundo e respiração lenta.", 396, 40, 0.65, (
        L("bowl", level=0.28, gap=(8, 16)),
        L("pad", level=0.09, chord=(1, 1.5), depth=0.6),
        L("pad", level=0.07, chord=(1,), lo=55, hi=110, harmonics=(1, 0.2), depth=0.3),
        L("noise", level=0.03, color="brown", lp=350))),
    Environment("sono", "Sono Profundo", CAT_PEACE, "Graves muito lentos, ruído castanho suave e quase nenhum evento.", 174, 30, 0.6, (
        L("pad", level=0.12, chord=(1, 1.5), lo=70, hi=140, harmonics=(1, 0.2), depth=0.5, lfo=(30, 80)),
        L("pad", level=0.08, chord=(1, 2), lo=43, hi=86, harmonics=(1, 0.1), depth=0.4, lfo=(40, 90)),
        L("noise", level=0.10, color="brown", lp=500),
        L("noise", level=0.03, color="pink", lp=900),
        L("bowl", level=0.10, gap=(25, 45), lo=120, hi=240))),
    Environment("relaxamento", "Relaxamento", CAT_PEACE, "Piano suave, ondas distantes e pads calorosos.", 432, 56, 0.55, (
        L("pad", level=0.09, chord=(1, 1.5, 2)),
        L("pad", level=0.05, chord=(1,), lo=55, hi=110, harmonics=(1, 0.15), depth=0.3),
        L("piano", level=0.20, rest=0.25),
        L("waves", level=0.06, period=13))),
    Environment("natureza", "Natureza", CAT_NATURE, "Vento, ribeiro, pássaros e um pad discreto.", 432, 50, 0.3, (
        L("wind", level=0.06),
        L("birds", level=0.22, gap=(4, 10)),
        L("noise", level=0.035, color="pink", band=(500, 5000), am=0.3, am_period=31),
        L("drops", level=0.03, density=20, f0=900, q=18),
        L("pad", level=0.05, chord=(1, 1.5)))),
    Environment("chuva", "Chuva e Água", CAT_NATURE, "Chuva contínua, gotas, trovão distante e água a pingar.", 396, 40, 0.25, (
        L("noise", level=0.08, color="pink", band=(700, 9000), am=0.15, am_period=31),
        L("drops", level=0.06, density=70, f0=3000, q=4),
        L("noise", level=0.04, color="brown", lp=300, am=0.4, am_period=47),
        L("drops", level=0.03, density=5, f0=800, q=20),
        L("wind", level=0.03))),
    Environment("ondas", "Ondas do Mar", CAT_NATURE, "Ondas que sobem e recuam, espuma e brisa.", 396, 40, 0.3, (
        L("waves", level=0.14, period=11),
        L("noise", level=0.03, color="pink", lp=3500),
        L("wind", level=0.03, lo=100, hi=600, gust=17),
        L("pad", level=0.04, chord=(1,), lo=55, hi=110, harmonics=(1, 0.2), depth=0.3))),
    Environment("floresta", "Floresta e Pássaros", CAT_NATURE, "Coro de pássaros, folhagem ao vento e gotas de orvalho.", 528, 50, 0.35, (
        L("birds", level=0.25, gap=(2.5, 7)),
        L("birds", level=0.15, gap=(5, 12), fmin=1800, fmax=3500),
        L("wind", level=0.05, lo=150, hi=900),
        L("drops", level=0.03, density=10, f0=2000, q=6),
        L("pad", level=0.05, chord=(1, 1.5)))),
    Environment("white", "White Noise", CAT_NOISE, "Ruído branco: energia igual em todas as frequências.", 432, 60, 0.0, (
        L("noise", level=0.10, color="white", evolve=0.0),)),
    Environment("pink", "Pink Noise", CAT_NOISE, "Ruído rosa: mais grave e natural que o branco.", 432, 60, 0.0, (
        L("noise", level=0.10, color="pink", evolve=0.0),)),
    Environment("brown", "Brown Noise", CAT_NOISE, "Ruído castanho: grave e profundo, como uma cascata distante.", 432, 60, 0.0, (
        L("noise", level=0.10, color="brown", evolve=0.0),)),
    Environment("noise_music", "Noise Music", CAT_NOISE, "Bandas de ruído que respiram e se cruzam, com drone inarmónico.", 432, 60, 0.4, (
        L("noise", level=0.08, color="brown", lp=400, am=0.4, am_period=40),
        L("noise", level=0.06, color="pink", band=(150, 700), am=0.8, am_period=17),
        L("noise", level=0.045, color="pink", band=(700, 3000), am=0.85, am_period=23),
        L("noise", level=0.03, color="white", band=(3000, 9000), am=0.9, am_period=29),
        L("pad", level=0.06, chord=(1, 1.414, 2.718), depth=0.6))),
    Environment("ambient", "Ambient Music", CAT_MUSIC, "Camadas harmónicas longas, piano, synth e taças com muita reverberação.", 432, 58, 0.75, (
        L("pad", level=0.10, chord=(1, 1.5, 2, 2.5)),
        L("pad", level=0.06, chord=(1, 2, 3), lo=260, hi=520, harmonics=(1, 0.1), depth=0.7),
        L("piano", level=0.15),
        L("synth", level=0.10),
        L("bowl", level=0.08))),
    Environment("piano", "Instrumental Piano", CAT_MUSIC, "Melodia de piano digital em escala pentatónica sobre um véu de pad.", 432, 60, 0.4, (
        L("piano", level=0.30, rest=0.12, chord_p=0.2),
        L("pad", level=0.035, chord=(1, 1.5), depth=0.6))),
    Environment("synth", "Ambient Synth", CAT_MUSIC, "Arpejos de synth com eco, pads ricos e drone.", 432, 68, 0.7, (
        L("synth", level=0.20, rest=0.2),
        L("synth", level=0.12, lo=130, hi=260, step=1.0),
        L("pad", level=0.11, chord=(1, 1.5, 2), harmonics=(1, 0.45, 0.3, 0.2, 0.12)),
        L("pad", level=0.06, chord=(1,), lo=55, hi=110, harmonics=(1, 0.2), depth=0.3))),
    Environment("espiritual", "Música Espiritual", CAT_MUSIC, "Taças, drone sagrado e vozes de pad etéreas.", 528, 44, 0.8, (
        L("bowl", level=0.26, gap=(7, 15)),
        L("pad", level=0.09, chord=(1, 1.5, 2)),
        L("pad", level=0.07, chord=(1,), lo=55, hi=110, harmonics=(1, 0.2), depth=0.3),
        L("pad", level=0.05, chord=(1, 1.5), lo=260, hi=520, harmonics=(1, 0.5, 0.35, 0.2), depth=0.8),
        L("wind", level=0.02))),
    Environment("cinematico", "Música Cinematográfica Relaxante", CAT_MUSIC, "Cordas sintéticas amplas, sub-grave e piano solitário.", 432, 48, 0.85, (
        L("pad", level=0.12, chord=(1, 1.5, 2), lo=100, hi=200, harmonics=(1, 0.6, 0.4, 0.3, 0.2, 0.1), depth=0.75, lfo=(28, 70)),
        L("pad", level=0.09, chord=(1,), lo=32, hi=64, harmonics=(1, 0.3), depth=0.4),
        L("piano", level=0.22, lo=110, hi=220, octaves=(1, 2), rest=0.3),
        L("noise", level=0.02, color="pink", lp=700))),
]
ENVIRONMENTS = {e.key: e for e in _ENVS}
CATEGORIES: list[tuple[str, list[str]]] = []
for _e in _ENVS:
    if not CATEGORIES or CATEGORIES[-1][0] != _e.category:
        CATEGORIES.append((_e.category, []))
    CATEGORIES[-1][1].append(_e.key)


# ---------------------------------------------------------------------------
# Composição e geração
# ---------------------------------------------------------------------------
@dataclass
class GenerationSpec:
    environments: list
    duration_s: float
    output_dir: str
    sample_rate: int = 44100
    bitrate: int = 192
    volume: float = 0.8              # 0.05..1
    intensity: float = 0.5           # 0..1
    frequencies: list | None = None  # None = automático (por ambiente)
    brain_beat: dict | None = None   # {"mode","beat","carrier","level"} — camada binaural/isocrónica opcional
    export_wav: bool = False
    name: str = ""
    seed: int | None = None
    ffmpeg: str = ""


@dataclass
class GenerationResult:
    name: str
    mp3: Path | None
    wav: Path | None
    duration_s: float
    environments: list
    labels: str
    seed: int
    elapsed_s: float = 0.0

    @property
    def files(self) -> list:
        return [p for p in (self.mp3, self.wav) if p]


MASTER_FACTORY = None          # definido por focus_layers: cadeia de masterização para música de treino
MASTER_KEYS: set = set()


class Composition:
    def __init__(self, spec: GenerationSpec, seed: int, cancel: threading.Event | None = None):
        self.layers: list[Layer] = []
        revs = []
        idx = 0
        for key in spec.environments:
            env = ENVIRONMENTS[key]
            freqs = tuple(float(f) for f in spec.frequencies) if spec.frequencies else (env.frequency,)
            ctx = Ctx(spec.sample_rate, spec.intensity, freqs, env.bpm, seed)
            for kind, params in env.layers:
                if cancel is not None and cancel.is_set():
                    raise Cancelled("Geração cancelada.")
                self.layers.append(build_layer(kind, params, ctx, idx))
                idx += 1
            revs.append(env.reverb)
        if spec.brain_beat:
            bb = dict(spec.brain_beat)
            ctx = Ctx(spec.sample_rate, spec.intensity, (432.0,), 60.0, seed)
            self.layers.append(build_layer("brainbeat", dict(
                level=float(bb.get("level", 0.06)), evolve=0.0, mode=bb.get("mode", "binaural"),
                beat=float(bb.get("beat", 10.0)), carrier=float(bb.get("carrier", 200.0))), ctx, idx))
            idx += 1
        self.rev_mix = float(np.mean(revs)) if revs else 0.0
        self.has_wet = any(l.wet for l in self.layers) and self.rev_mix > 0.01
        self.reverb = StereoReverb(spec.sample_rate, 2.0 + 3.0 * self.rev_mix, seed=seed % 100000) if self.has_wet else None
        self.dc = DCBlocker()
        self.master = (MASTER_FACTORY(spec.sample_rate)
                       if MASTER_FACTORY and any(k in MASTER_KEYS for k in spec.environments) else None)

    def render(self, s0: int, n: int) -> np.ndarray:
        dry = np.zeros((n, 2))
        wet = np.zeros((n, 2)) if self.has_wet else None
        for layer in self.layers:
            y = layer.render(s0, n)
            dry += y
            if wet is not None and layer.wet:
                wet += y
        if wet is not None:
            dry += self.reverb.process(wet) * (self.rev_mix * 1.1)
        dry = self.dc(dry)
        if self.master is not None:
            dry = self.master(dry)
        return dry.astype(np.float32)


def format_duration(seconds: float) -> str:
    s = int(round(seconds))
    h, m, sec = s // 3600, (s % 3600) // 60, s % 60
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def safe_filename(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return name[:120] or "Musica"


def default_track_name(spec: GenerationSpec) -> str:
    labels = [ENVIRONMENTS[k].label for k in spec.environments]
    base = " + ".join(labels[:2]) + (f" +{len(labels) - 2}" if len(labels) > 2 else "")
    mins = spec.duration_s / 60
    dur = f"{mins:g}min" if mins >= 1 else f"{int(spec.duration_s)}s"
    return f"{base} - {dur} - {datetime.now():%Y-%m-%d_%H%M%S}"


def unique_stem(folder: Path, stem: str) -> str:
    cand, i = stem, 2
    while any((folder / f"{cand}{ext}").exists() for ext in (".mp3", ".wav")):
        cand = f"{stem} ({i})"
        i += 1
    return cand


def validate_spec(spec: GenerationSpec) -> None:
    if not spec.environments:
        raise AudioError("Selecione pelo menos um ambiente.")
    for k in spec.environments:
        if k not in ENVIRONMENTS:
            raise AudioError(f"Ambiente desconhecido: {k}")
    if spec.duration_s < 5:
        raise AudioError("A duração mínima é de 5 segundos.")
    if spec.sample_rate not in (44100, 48000):
        raise AudioError("A frequência de amostragem deve ser 44,1 kHz ou 48 kHz.")
    if spec.frequencies is not None and not spec.frequencies:
        raise AudioError("Selecione pelo menos uma frequência ou use o modo automático.")
    if spec.brain_beat and not (0.5 <= float(spec.brain_beat.get("beat", 10)) <= 60):
        raise AudioError("A batida binaural deve estar entre 0,5 Hz e 60 Hz.")
    if spec.frequencies and any(not (20 <= f <= 2000) for f in spec.frequencies):
        raise AudioError("As frequências devem estar entre 20 Hz e 2000 Hz.")


def generate(spec: GenerationSpec, progress=None, cancel: threading.Event | None = None) -> GenerationResult:
    """Gera a música em streaming e escreve MP3 (e WAV opcional). Bloqueante: corre numa thread."""
    t_start = time.monotonic()
    progress = progress or (lambda frac, msg: None)
    cancel = cancel or threading.Event()
    validate_spec(spec)

    ffmpeg = find_ffmpeg(spec.ffmpeg)
    if ffmpeg is None:
        raise FFmpegNotFound(FFMPEG_HELP)

    out_dir = Path(spec.output_dir)
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise AudioError(f"Não foi possível criar a pasta de destino:\n{out_dir}\n({exc})") from exc

    sr = spec.sample_rate
    total = int(round(spec.duration_s * sr))
    need = int(spec.duration_s * sr * 4 * (2 if spec.export_wav else 1)) + 50_000_000
    try:
        if shutil.disk_usage(out_dir).free < need:
            raise AudioError("Não há espaço livre suficiente na pasta de destino para esta duração.")
    except OSError:
        pass

    seed = spec.seed if spec.seed is not None else secrets.randbits(32)
    progress(0.0, "A preparar as camadas sonoras…")
    comp = Composition(spec, seed, cancel)

    stem = unique_stem(out_dir, safe_filename(spec.name.strip() or default_track_name(spec)))
    labels = ", ".join(ENVIRONMENTS[k].label for k in spec.environments)
    freq_txt = ("automático" if not spec.frequencies else ", ".join(f"{f:g}" for f in spec.frequencies)) + " Hz"
    comment = f"Music Studio | {labels} | frequências criativas: {freq_txt}"

    sinks, finals = [], []
    mp3 = wav = None
    try:
        mp3 = out_dir / f"{stem}.mp3"
        sinks.append(Mp3Sink(ffmpeg, mp3, sr, spec.bitrate, stem, comment))
        if spec.export_wav:
            wav = out_dir / f"{stem}.wav"
            sinks.append(WavSink(wav, sr))

        dither = np.random.default_rng()
        chunk = int(CHUNK_SECONDS * sr)
        analysis_len = int(ANALYSIS_SECONDS * sr)
        fade_in = min(int(4 * sr), total // 8)
        fade_out = min(int(8 * sr), total // 6)
        vol = max(0.05, min(1.0, spec.volume))

        state = {"gain": None, "last_report": 0.0}

        def emit(block: np.ndarray, start: int) -> None:
            y = soft_limit(block * np.float32(state["gain"]))
            y = y * fade_envelope(start, len(y), total, fade_in, fade_out)[:, None]
            pcm = to_pcm16(y, dither)
            for s in sinks:
                s.write(pcm)

        stored: list[tuple[int, np.ndarray]] = []
        stored_n = 0
        s0 = 0
        while s0 < total:
            if cancel.is_set():
                raise Cancelled("Geração cancelada.")
            n = min(chunk, total - s0)
            block = comp.render(s0, n)
            if state["gain"] is None:                       # fase de análise → normalização
                stored.append((s0, block))
                stored_n += n
                if stored_n >= analysis_len or s0 + n >= total:
                    allv = np.concatenate([b for _, b in stored])
                    mag = np.abs(allv[::2])
                    # pico "robusto": ignora picos isolados (gotas de chuva), que o limitador suave trata
                    peak = max(float(np.percentile(mag, 99.95)), 0.4 * float(mag.max())) + 1e-9
                    rms = float(np.sqrt(np.mean(allv ** 2))) + 1e-9
                    state["gain"] = min(0.9 * vol * 0.85 / peak, 0.30 * vol / rms)
                    del allv
                    for st, b in stored:
                        emit(b, st)
                    stored = []
            else:
                emit(block, s0)
            s0 += n
            now = time.monotonic()
            if now - state["last_report"] > 0.2 or s0 >= total:
                state["last_report"] = now
                frac = s0 / total
                done = format_duration(s0 / sr)
                progress(0.97 * frac, f"A gerar áudio… {int(frac * 100)}%  ({done} de {format_duration(spec.duration_s)})")

        progress(0.97, "A finalizar o ficheiro MP3…")
        for s in sinks:
            s.close()
            finals.append(s.final)
    except BaseException:
        for s in sinks:
            try:
                s.abort()
            except Exception:
                pass
        for f in finals:
            try:
                f.unlink(missing_ok=True)
            except OSError:
                pass
        raise

    progress(1.0, "Concluído.")
    return GenerationResult(stem, mp3, wav, spec.duration_s, list(spec.environments), labels, seed,
                            time.monotonic() - t_start)


import focus_layers  # noqa: E402,F401  (regista camadas e ambientes de foco/treino)
