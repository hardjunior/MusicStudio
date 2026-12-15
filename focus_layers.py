"""Foco, trabalho, treino e energia — camadas e ambientes extra.

Inspirado nas técnicas dos projetos open source focusmusic (camadas pad/arp/beat/textura, escalas
e baterias), OpenBinauralBeats e binaural-generator (batidas binaurais por banda, ruídos coloridos).
Tudo é síntese local com NumPy: não usa IA nem serviços externos, por isso gerar não gasta tokens.

As batidas binaurais/isocrónicas são uma opção criativa de composição; não se promete efeito
médico ou terapêutico.
"""
from __future__ import annotations

import numpy as np

import music_generator as mg
from audio_engine import fold_frequency, taper

TWO_PI = 2.0 * np.pi

# banda → (rótulo, batida em Hz)
BRAIN_BANDS = {
    "delta": ("Delta · 2 Hz (calma profunda, sono)", 2.0),
    "theta": ("Theta · 6 Hz (meditação, criatividade)", 6.0),
    "alpha": ("Alpha · 10 Hz (relaxamento)", 10.0),
    "beta": ("Beta · 18 Hz (foco, trabalho)", 18.0),
    "gamma": ("Gamma · 40 Hz (foco intenso)", 40.0),
    "custom": ("Personalizada…", 10.0),
}


class BrainBeatLayer(mg.Layer):
    """Batida binaural (L/R com diferença de frequência, auscultadores) ou isocrónica (pulsos, colunas).

    ``path`` = [(segundos, Hz), ...] com interpolação linear (ex.: descer de alpha para theta);
    a fase é acumulada, por isso as transições nunca fazem cliques.
    """

    def setup(self, mode="binaural", beat=10.0, carrier=200.0, path=None):
        self.mode = mode
        self.carrier = float(carrier)
        pts = path or [(0.0, float(beat))]
        self.t_pts = np.array([p[0] for p in pts], dtype=np.float64)
        self.b_pts = np.array([p[1] for p in pts], dtype=np.float64)
        self.ph = np.zeros(2)
        self.phb = 0.0

    def raw(self, s0, n):
        t = np.arange(s0, s0 + n, dtype=np.float64) / self.sr
        b = np.interp(t, self.t_pts, self.b_pts)
        w = TWO_PI / self.sr
        if self.mode == "isochronic":
            pb = self.phb + np.cumsum(b) * w
            self.phb = float(pb[-1] % TWO_PI)
            pc = self.ph[0] + self.carrier * w * np.arange(1, n + 1)
            self.ph[0] = float(pc[-1] % TWO_PI)
            gate = (0.5 + 0.5 * np.sin(pb - np.pi / 2)) ** 1.6      # pulso suave, sem cliques
            y = np.sin(pc) * gate
            return np.stack([y, y], axis=1)
        out = np.empty((n, 2))
        for c, sign in ((0, -1.0), (1, 1.0)):
            p = self.ph[c] + np.cumsum(self.carrier + sign * b / 2.0) * w
            self.ph[c] = float(p[-1] % TWO_PI)
            out[:, c] = np.sin(p)
        return out


# ---------------------------------------------------------------------------
# Bateria sintética
# ---------------------------------------------------------------------------
def _kick(sr, f0, f1, decay, drive):
    n = int(0.6 * sr)
    t = np.arange(n) / sr
    f = f1 + (f0 - f1) * np.exp(-t / 0.035)
    y = np.sin(TWO_PI * np.cumsum(f) / sr) * np.exp(-t / decay)
    a = int(0.002 * sr)
    y[:a] *= np.linspace(0.0, 1.0, a)
    y += 0.35 * np.sin(TWO_PI * 1800 * t) * np.exp(-t / 0.004)
    if drive > 0:
        g = 1.0 + drive * 8.0
        y = np.tanh(y * g) / np.tanh(g)
    return taper(y, sr, 0.08)


def _hat(sr, dur, rng):
    n = int(dur * sr)
    t = np.arange(n) / sr
    metal = sum(np.sign(np.sin(TWO_PI * 205.3 * r * t)) for r in (2.0, 3.0, 4.16, 5.43, 6.79, 8.21))
    y = (np.diff(rng.standard_normal(n + 1)) * 0.7 + np.diff(metal, prepend=0.0) * 0.25) * np.exp(-t / (dur / 5.0))
    return taper(y / (np.max(np.abs(y)) + 1e-9), sr, 0.01)


def _snare(sr, rng):
    n = int(0.25 * sr)
    t = np.arange(n) / sr
    noise = np.diff(rng.standard_normal(n + 1)) * np.exp(-t / 0.07)
    tone = np.sin(TWO_PI * 190 * t) * np.exp(-t / 0.05) * 0.6
    y = noise / (np.max(np.abs(noise)) + 1e-9) * 0.8 + tone
    return taper(y / (np.max(np.abs(y)) + 1e-9), sr, 0.03)


def _clap(sr, rng):
    n = int(0.3 * sr)
    t = np.arange(n) / sr
    noise = np.diff(rng.standard_normal(n + 1))
    env = np.zeros(n)
    for off in (0.0, 0.012, 0.024):
        m = t >= off
        env[m] += np.exp(-(t[m] - off) / 0.012)
    env += np.exp(-t / 0.09) * 0.6
    y = noise * env
    return taper(y / (np.max(np.abs(y)) + 1e-9), sr, 0.04)


# kick = (f_inicial, f_final, decaimento, distorção)
KITS = {
    "minimal": dict(k="x.......x.......", s="................", h="..x...x...x...x.",
                    kick=(120, 50, 0.20, 0.0), hat_lev=0.25),
    "lofi": dict(k="x.....x...x.....", s="....x.......x...", h="x.x.x.x.x.x.x.x.",
                 kick=(110, 45, 0.22, 0.0), hat_lev=0.30, snare_lev=0.55, swing=0.18),
    "house": dict(k="x...x...x...x...", s="....x.......x...", h="..o...o...o...o.",
                  kick=(150, 48, 0.26, 0.15), hat_lev=0.32, clap=True, snare_lev=0.6),
    "techno": dict(k="x...x...x...x...", s="....x.......x...", h="x.x.x.x.x.x.x.x.",
                   kick=(170, 45, 0.28, 0.35), hat_lev=0.28, clap=True),
    "funk": dict(k="x..x..x...x..x..", s="....x.......x..x", h="x.x.x.x.x.x.x.x.",
                 kick=(135, 52, 0.20, 0.1), hat_lev=0.28, snare_lev=0.7, swing=0.08),
    "edm": dict(k="x...x...x...x...", s="....x.......x...", h="x.o.x.o.x.o.x.o.",
                kick=(165, 46, 0.24, 0.25), hat_lev=0.30, clap=True, snare_lev=0.65),
    "power": dict(k="x..x..x...x..x..", s="....x.......x...", h="x.x.x.x.x.x.x.x.",
                  kick=(190, 44, 0.30, 0.55), hat_lev=0.30, clap=True, snare_lev=0.7),
    "hardcore": dict(k="x...x...x...x...", s="....x.......x...", h="x.x.x.x.x.x.x.x.",
                     kick=(240, 42, 0.36, 0.92), hat_lev=0.30, snare_lev=0.75),
}


class BeatLayer(mg.EventLayer):
    """Bateria programada em 16 passos; sincronizada com o andamento (BPM) do ambiente."""
    tail_s = 1.6

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.next_t = 0.5 * self.sr          # grelha comum com o baixo

    def setup(self, kit="house", fills=True):
        self.fills = fills
        self.crash = _hat(self.sr, 1.4, self.rng)
        self.k = KITS[kit]
        sr, rng = self.sr, self.rng
        self.kick = _kick(sr, *self.k["kick"])
        self.hat = _hat(sr, 0.06, rng)
        self.ohat = _hat(sr, 0.22, rng)
        self.snare = _clap(sr, rng) if self.k.get("clap") else _snare(sr, rng)
        self.step = 60.0 / self.ctx.bpm / 4.0
        self.swing = self.k.get("swing", 0.0)
        self.i = 0

    def make_event(self):
        k, s = self.k, self.i % 16
        self.i += 1
        buf = np.zeros(int(self.tail_s * self.sr))
        bar = (self.i - 1) // 16

        def put(w, g):
            m = min(len(w), len(buf))
            buf[:m] += w[:m] * g

        if self.fills and s == 0 and bar % 8 == 0 and bar > 0:
            put(self.crash, 0.55)                                   # prato a cada 8 compassos
        if self.fills and bar % 4 == 3 and s >= 12:                 # viragem de caixa no fim de cada 4 compassos
            put(self.snare, 0.45 + 0.15 * (s - 12))
            if s % 2 == 1:
                put(self.snare, 0.35)

        if k["k"][s] == "x":
            put(self.kick, 1.0)
        if k["s"][s] == "x":
            put(self.snare, k.get("snare_lev", 0.6))
        h = k["h"][s]
        if h == "x":
            put(self.hat, k.get("hat_lev", 0.3) * self.rng.uniform(0.7, 1.0))
        elif h == "o":
            put(self.ohat, k.get("hat_lev", 0.3))
        gap = self.step * (1 + self.swing) if s % 2 == 0 else self.step * (1 - self.swing)
        return np.stack([buf, buf], axis=1), gap

    def calibrate(self):
        p = max(float(np.max(np.abs(self.make_event()[0]))) for _ in range(16))
        return self.level / p if p > 1e-9 else 0.0


class BassLayer(mg.EventLayer):
    """Linha de baixo em 16 passos sobre a nota-raiz (dobrada para o registo grave)."""
    tail_s = 1.0

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.next_t = 0.5 * self.sr

    def setup(self, pattern="..x...x...x...x.", lo=41.0, hi=82.0, drive=0.3, fifth_p=0.0, length=1.6,
              prog=None, bars_per_chord=2):
        self.prog = PROGS[prog] if prog else None
        self.bpc = bars_per_chord
        self.pattern, self.lo, self.hi, self.drive = pattern, lo, hi, drive
        self.fifth_p, self.length = fifth_p, length
        self.step = 60.0 / self.ctx.bpm / 4.0
        self.i = 0
        self.cur = fold_frequency(self.ctx.freqs[0], lo, hi)

    def make_event(self):
        s = self.i % 16
        self.i += 1
        if self.prog and s == 0:
            semi, _typ = self.prog[((self.i - 1) // 16 // self.bpc) % len(self.prog)]
            self.cur = fold_frequency(self.ctx.freqs[0] * 2 ** (semi / 12.0), self.lo, self.hi)
        elif s == 0:
            self.cur = fold_frequency(float(self.rng.choice(self.ctx.freqs)), self.lo, self.hi)
            if self.rng.random() < self.fifth_p:
                self.cur *= 1.5
        if self.pattern[s] != "x":
            return np.zeros((1, 2)), self.step
        d = self.step * self.length
        n = int(d * self.sr)
        t = np.arange(n) / self.sr
        y = (np.sin(TWO_PI * self.cur * t) + 0.45 * np.sin(TWO_PI * 2 * self.cur * t)
             + 0.30 * np.sin(TWO_PI * 3 * self.cur * t) + 0.12 * np.sin(TWO_PI * 4 * self.cur * t))
        if self.drive > 0:
            g = 1.0 + self.drive * 4.0
            y = np.tanh(y * g) / np.tanh(g)
        y *= (1 - np.exp(-t / 0.004)) * np.exp(-t / (d * 0.6))
        y = taper(y, self.sr, min(0.03, d / 3))
        return np.stack([y, y], axis=1), self.step

    def calibrate(self):
        p = max(float(np.max(np.abs(self.make_event()[0]))) for _ in range(16))
        return self.level / p if p > 1e-9 else 0.0


# ---------------------------------------------------------------------------
# Harmonia: acordes, arpejos, stabs, Rhodes e piano em progressões
# ---------------------------------------------------------------------------
CHORDS = {"maj": (0, 4, 7), "min": (0, 3, 7), "maj7": (0, 4, 7, 11), "min7": (0, 3, 7, 10), "dom7": (0, 4, 7, 10)}
PROGS = {
    "minor_epic": [(0, "min"), (8, "maj"), (3, "maj"), (10, "maj")],     # i – VI – III – VII
    "major_pop": [(0, "maj"), (7, "maj"), (9, "min"), (5, "maj")],       # I – V – vi – IV
    "lofi": [(2, "min7"), (7, "dom7"), (0, "maj7"), (9, "min7")],        # ii – V – I – vi
    "calm": [(0, "maj7"), (9, "min7"), (5, "maj7"), (7, "dom7")],
}


class LeadLayer(mg.EventLayer):
    """Acordes em progressão tocados como arpejo, stab ou comping, em 16 passos sincronizados com a bateria.

    timbre: saw (supersaw curta, EDM), rhodes (piano elétrico FM, lo-fi) ou piano.
    """
    tail_s = 3.0

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.next_t = 0.5 * self.sr

    def setup(self, prog="minor_epic", pattern="x.x.x.x.x.x.x.x.", mode="arp", timbre="saw", lo=130.0,
              hi=260.0, len_steps=1.5, bars_per_chord=2, swing=0.0, pluck=3.0):
        self.prog, self.pattern, self.mode, self.timbre = PROGS[prog], pattern, mode, timbre
        self.len_steps, self.bpc, self.swing, self.pluck = len_steps, bars_per_chord, swing, pluck
        self.tonic = fold_frequency(self.ctx.freqs[0], lo, hi)
        self.step = 60.0 / self.ctx.bpm / 4.0
        self.i = 0

    def _chord(self, bar):
        semi, typ = self.prog[(bar // self.bpc) % len(self.prog)]
        base = self.tonic * 2 ** (semi / 12.0)
        return [base * 2 ** (iv / 12.0) for iv in CHORDS[typ]]

    def _saw(self, f, d, vel):
        n = int(d * self.sr)
        t = np.arange(n) / self.sr
        h_max = max(1, min(14, int(6000 / f)))
        out = np.zeros((n, 2))
        for c, det in ((0, 2 ** (-7 / 1200)), (1, 2 ** (7 / 1200))):
            ph = self.rng.uniform(0, TWO_PI)
            y = np.zeros(n)
            for h in range(1, h_max + 1):
                y += np.sin(TWO_PI * f * det * h * t + ph * h) / h * np.exp(-t * (h - 1) * self.pluck)
            out[:, c] = y
        env = (1 - np.exp(-t / 0.004)) * np.exp(-t / (d * 0.9))
        return taper(out * env[:, None] * vel, self.sr, min(0.04, d / 3))

    def _rhodes(self, f, d, vel):
        n = int(d * self.sr)
        t = np.arange(n) / self.sr
        y = np.sin(TWO_PI * f * t + 1.3 * np.exp(-t / 0.3) * np.sin(TWO_PI * f * t)) * np.exp(-t / 0.9)
        y += 0.15 * np.sin(TWO_PI * 7.1 * f * t) * np.exp(-t / 0.05)
        y *= (1 - np.exp(-t / 0.003)) * vel
        pan = self.rng.uniform(-0.35, 0.35)
        l, r = np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)
        return taper(np.stack([y * l, y * r], axis=1), self.sr, min(0.1, d / 3))

    def _piano(self, f, d, vel):
        y = mg.piano_tone(f, self.sr, vel, self.rng, dur=d, decay=2.0).astype(np.float64)
        pan = self.rng.uniform(-0.3, 0.3)
        l, r = np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)
        return np.stack([y * l, y * r], axis=1)

    def make_event(self):
        k = self.i
        s, bar = k % 16, k // 16
        self.i += 1
        gap = self.step * (1 + self.swing) if s % 2 == 0 else self.step * (1 - self.swing)
        if self.pattern[s] != "x":
            return np.zeros((1, 2)), gap
        chord = self._chord(bar)
        vel = float(self.rng.uniform(0.75, 1.0))
        if self.mode == "arp":
            seq = chord + [f * 2 for f in chord]
            seq = seq + seq[-2:0:-1]
            freqs = [seq[k % len(seq)]]
        else:
            freqs = chord
        d = min(self.step * self.len_steps, self.tail_s - 0.2)
        voice = {"saw": self._saw, "rhodes": self._rhodes, "piano": self._piano}[self.timbre]
        wave_ = None
        for f in freqs:
            w = voice(f, d, vel)
            wave_ = w if wave_ is None else wave_ + w
        return wave_, gap

    def calibrate(self):
        p = max(float(np.max(np.abs(self.make_event()[0]))) for _ in range(32))
        return self.level / p if p > 1e-9 else 0.0


class SweepLayer(mg.Layer):
    """Riser de ruído que sobe até ao início do «drop» (termina em ``end_bar`` de cada ciclo)."""

    def setup(self, cycle=32, bars=4, end_bar=8, hp=3000.0):
        from audio_engine import ColorNoise, SOSFilter, design_sos
        self.noise = ColorNoise("white", self.rng, sr=self.sr)
        self.filt = SOSFilter(design_sos(self.sr, hp=hp))
        self.cycle, self.bars, self.end_bar = cycle, bars, end_bar
        self.bar_s = 240.0 / self.ctx.bpm

    def raw(self, s0, n):
        y = self.filt(self.noise(n))
        t = np.arange(s0, s0 + n, dtype=np.float64) / self.sr - 0.5
        ph = np.mod(t / self.bar_s, self.cycle)
        x = np.clip((ph - (self.end_bar - self.bars)) / self.bars, 0.0, 1.0)
        x[ph > self.end_bar] = 0.0
        return y * (x ** 2.2)[:, None]

    def calibrate(self):
        y = self.filt(self.noise(4 * self.sr))[self.sr // 2:]
        rms = float(np.sqrt(np.mean(y ** 2)))
        return self.level / rms if rms > 1e-9 else 0.0


class MasterChain:
    """Masterização leve: corte de subgraves, brilho, compressor de «cola» (bombeia com o kick) e saturação."""

    HOP = 64

    def __init__(self, sr, thr=0.30, ratio=4.0, att=0.006, rel=0.14, air=0.30):
        from audio_engine import SOSFilter, design_sos
        self.sr, self.thr, self.ratio, self.air = sr, thr, ratio, air
        self.hp = SOSFilter(design_sos(sr, hp=32.0))
        self.air_f = SOSFilter(design_sos(sr, hp=4500.0))
        self.a = float(np.exp(-self.HOP / (sr * att)))
        self.r = float(np.exp(-self.HOP / (sr * rel)))
        self.g = 1.0

    def __call__(self, x):
        n = len(x)
        x = self.hp(x)
        x = x + self.air * self.air_f(x)
        pad = (-n) % self.HOP
        p = np.abs(np.pad(x, ((0, pad), (0, 0)))).max(axis=1).reshape(-1, self.HOP).max(axis=1)
        tgt = np.where(p > self.thr, (self.thr / np.maximum(p, 1e-9)) ** (1.0 - 1.0 / self.ratio), 1.0)
        g, out, g0 = self.g, np.empty(len(tgt)), None
        for i, t in enumerate(tgt):
            c = self.a if t < g else self.r
            g = c * g + (1.0 - c) * t
            out[i] = g
        self.g = g
        gains = np.interp(np.arange(n), (np.arange(len(out)) + 0.5) * self.HOP, out)
        y = x * gains[:, None]
        return np.tanh(y * 1.25) / 1.25                              # saturação suave


mg.MASTER_FACTORY = MasterChain
mg.MASTER_KEYS.update({"ginastica", "cardio", "hardcore", "energia", "lofi", "trabalho"})

mg.LAYER_KINDS.update({"brainbeat": BrainBeatLayer, "beat": BeatLayer, "bass": BassLayer,
                       "lead": LeadLayer, "sweep": SweepLayer})
mg.LAYER_LABELS.update({"brainbeat": "batida binaural/isocrónica", "beat": "bateria", "bass": "baixo",
                        "lead": "acordes/arpejos", "sweep": "riser"})

# ---------------------------------------------------------------------------
# Ambientes
# ---------------------------------------------------------------------------
L = mg.L
CAT_FOCUS, CAT_ENERGY = "Foco e Trabalho", "Treino e Energia"
_MINOR = mg.MINOR_PENTA

# arranjo: 8 secções de 4 compassos (intro, build, drop, drop, breakdown, build, drop, drop)
ARR_BEAT, ARR_BASS = "99991999", "09990999"
ARR_LEAD, ARR_PAD = "05990599", "55559555"


_NEW = [
    mg.Environment("concentracao", "Concentração", CAT_FOCUS,
                   "Pad discreto, pulsos suaves, ruído rosa e batida beta (18 Hz) opcional.",
                   432, 72, 0.35, (
                       L("pad", level=0.08, chord=(1, 1.5), depth=0.35),
                       L("brainbeat", level=0.05, evolve=0.0, mode="binaural", carrier=200,
                         path=[(0, 12), (180, 16), (360, 18)]),
                       L("noise", level=0.03, color="pink", lp=2500),
                       L("beat", level=0.07, kit="minimal"),
                       L("synth", level=0.07, rest=0.5, step=1.0, decay=1.2, lo=200, hi=400))),
    mg.Environment("estudo", "Estudo e Leitura", CAT_FOCUS,
                   "Piano suave em acordes lentos sobre pad e ruído castanho, sem bateria, para ler e estudar.",
                   432, 60, 0.45, (
                       L("lead", level=0.16, prog="calm", mode="arp", timbre="piano", pattern="x...x...x...x...",
                         len_steps=6, bars_per_chord=2, lo=110, hi=220),
                       L("lead", level=0.07, prog="calm", mode="chord", timbre="piano",
                         pattern="x...............", len_steps=14, bars_per_chord=2, lo=110, hi=220),
                       L("pad", level=0.07, chord=(1, 1.5, 2), depth=0.4),
                       L("brainbeat", level=0.04, evolve=0.0, mode="binaural", carrier=200, beat=10),
                       L("noise", level=0.04, color="brown", lp=600))),
    mg.Environment("trabalho", "Trabalho Produtivo", CAT_FOCUS,
                   "Lo-fi com piano elétrico em acordes de jazz, baixo suave, batida com swing e crepitar de vinil.",
                   432, 84, 0.4, (
                       L("beat", level=0.14, kit="lofi"),
                       L("bass", level=0.14, pattern="x.....x...x.....", drive=0.0, lo=41, hi=82, length=2.4,
                         arr="99999999"),
                       L("lead", level=0.17, prog="lofi", mode="chord", timbre="rhodes",
                         pattern="x.....x.......x.", len_steps=4, bars_per_chord=2, swing=0.18, lo=130, hi=260),
                       L("pad", level=0.05, chord=(1, 1.5)),
                       L("noise", level=0.012, color="pink", band=(3000, 9000)))),
    mg.Environment("foco_gamma", "Foco Intenso (40 Hz)", CAT_FOCUS,
                   "Pulso isocrónico a 40 Hz com ruído violeta — funciona em colunas.",
                   432, 60, 0.25, (
                       L("brainbeat", level=0.07, evolve=0.0, mode="isochronic", carrier=220, beat=40),
                       L("noise", level=0.03, color="violet", lp=8000),
                       L("pad", level=0.06, chord=(1, 1.5), depth=0.3),
                       L("noise", level=0.02, color="pink", lp=1500))),
    mg.Environment("criatividade", "Criatividade", CAT_FOCUS,
                   "Batida theta (6–7,8 Hz), ruído azul, pads e notas soltas para ideias.",
                   432, 66, 0.55, (
                       L("brainbeat", level=0.05, evolve=0.0, mode="binaural", carrier=180,
                         path=[(0, 7.83), (300, 6.0)]),
                       L("noise", level=0.025, color="blue", lp=9000),
                       L("pad", level=0.08, chord=(1, 1.25, 1.5, 2)),
                       L("synth", level=0.08, rest=0.4),
                       L("piano", level=0.10, rest=0.35))),
    mg.Environment("lofi", "Lo-Fi Chill", CAT_FOCUS,
                   "Batida lo-fi, piano elétrico melódico em arpejo lento, baixo redondo e vinil.",
                   432, 76, 0.35, (
                       L("beat", level=0.15, kit="lofi"),
                       L("bass", level=0.13, pattern="x.....x.....x...", drive=0.0, length=2.4),
                       L("lead", level=0.15, prog="lofi", mode="arp", timbre="rhodes",
                         pattern="x.x...x.x.....x.", len_steps=2.5, bars_per_chord=2, swing=0.2, lo=130, hi=260),
                       L("pad", level=0.05, chord=(1, 1.5)),
                       L("noise", level=0.012, color="pink", band=(3000, 9000)),
                       L("drops", level=0.006, density=10, f0=5000, q=2))),
    mg.Environment("ginastica", "Ginástica", CAT_ENERGY,
                   "House de quatro por compasso: baixo em contratempo, acordes sincopados, hi-hat aberto e palmas.",
                   432, 128, 0.3, (
                       L("beat", level=0.36, kit="house", arr=ARR_BEAT),
                       L("bass", prog="major_pop", level=0.28, pattern="..x...x...x...x.", drive=0.35, length=1.4,
                         arr=ARR_BASS, duck=0.75),
                       L("lead", level=0.30, prog="major_pop", mode="chord", timbre="saw",
                         pattern="..x...x..x..x...", len_steps=2.2, bars_per_chord=2, lo=130, hi=260,
                         arr=ARR_LEAD, duck=0.6),
                       L("pad", level=0.06, chord=(1, 1.5), lo=130, hi=260, arr=ARR_PAD, duck=0.4),
                       L("sweep", level=0.08, cycle=16, bars=4, end_bar=8, hp=2500))),
    mg.Environment("cardio", "Cardio / Corrida", CAT_ENERGY,
                   "Techno/trance a 138 BPM: kick duro, baixo rolante em semicolcheias com bombeio e arpejo contínuo.",
                   432, 138, 0.3, (
                       L("beat", level=0.36, kit="techno", arr=ARR_BEAT),
                       L("bass", prog="minor_epic", level=0.28, pattern=".xxx.xxx.xxx.xxx", drive=0.55, length=0.95,
                         arr=ARR_BASS, duck=0.85),
                       L("lead", level=0.32, prog="minor_epic", mode="arp", timbre="saw",
                         pattern="xxxxxxxxxxxxxxxx", len_steps=1.2, pluck=6.0, lo=130, hi=260,
                         arr=ARR_LEAD, duck=0.6),
                       L("pad", level=0.07, chord=(1, 1.5), lo=130, hi=260, arr=ARR_PAD, duck=0.5),
                       L("sweep", level=0.10, cycle=16, bars=4, end_bar=8, hp=2500))),
    mg.Environment("hardcore", "Hardcore", CAT_ENERGY,
                   "Gabber a 172 BPM: kick distorcido, baixo colado ao kick, stabs de acordes e risers. Volume alto — cuidado.",
                   432, 172, 0.2, (
                       L("beat", level=0.36, kit="hardcore", arr=ARR_BEAT),
                       L("bass", prog="minor_epic", level=0.28, pattern="x.xxx.xxx.xxx.xx", drive=0.9, length=0.9,
                         arr=ARR_BASS, duck=0.7),
                       L("lead", level=0.32, prog="minor_epic", mode="chord", timbre="saw",
                         pattern="x..x..x...x..x..", len_steps=1.6, bars_per_chord=2, lo=130, hi=260,
                         arr=ARR_LEAD, duck=0.5),
                       L("sweep", level=0.09, cycle=16, bars=4, end_bar=8, hp=2500),
                       L("noise", level=0.010, color="white", hp=6000, evolve=0.2))),
    mg.Environment("energia", "Energia Funk", CAT_ENERGY,
                   "Groove funk/disco a 112 BPM: baixo sincopado, piano elétrico em acordes, caixa e hi-hat com swing.",
                   528, 112, 0.35, (
                       L("beat", level=0.34, kit="funk"),
                       L("bass", prog="major_pop", level=0.28, pattern="x..x..x...x.x..x", drive=0.15, length=1.1, fifth_p=0.25),
                       L("lead", level=0.32, prog="major_pop", mode="chord", timbre="rhodes",
                         pattern="x.x..x..x.x..x..", len_steps=1.6, bars_per_chord=1, swing=0.08, lo=130, hi=260),
                       L("lead", level=0.16, prog="major_pop", mode="arp", timbre="piano",
                         pattern="x.x.x.x.x.x.x.x.", len_steps=2, bars_per_chord=1, lo=260, hi=520),
                       L("pad", level=0.05, chord=(1, 1.25, 1.5)))),
]

for _env in _NEW:
    mg.ENVIRONMENTS[_env.key] = _env
for _cat in (CAT_FOCUS, CAT_ENERGY):
    mg.CATEGORIES.append((_cat, [e.key for e in _NEW if e.category == _cat]))


# ---------------------------------------------------------------------------
# Enriquecer ambientes existentes com progressões de acordes (melodia com harmonia real)
# ---------------------------------------------------------------------------
import dataclasses  # noqa: E402

_EXTRA = {
    "paz": [L("lead", level=0.10, prog="calm", mode="arp", timbre="piano", pattern="x...x...x...x...",
              len_steps=8, bars_per_chord=2, lo=110, hi=220)],
    "harmonia": [L("lead", level=0.10, prog="calm", mode="arp", timbre="rhodes", pattern="x...x...x...x...",
                   len_steps=7, bars_per_chord=2, lo=110, hi=220)],
    "relaxamento": [L("lead", level=0.10, prog="major_pop", mode="chord", timbre="piano",
                      pattern="x...............", len_steps=14, bars_per_chord=2, lo=110, hi=220)],
    "piano": [L("lead", level=0.14, prog="calm", mode="arp", timbre="piano", pattern="x.x.x.x.x.x.x.x.",
                len_steps=5, bars_per_chord=2, lo=110, hi=440)],
    "synth": [L("lead", level=0.10, prog="major_pop", mode="arp", timbre="saw", pattern="x...x...x...x...",
                len_steps=3, pluck=2.0, bars_per_chord=2, lo=130, hi=260)],
    "ambient": [L("lead", level=0.08, prog="calm", mode="chord", timbre="rhodes", pattern="x...............",
                  len_steps=14, bars_per_chord=2, lo=110, hi=220)],
    "espiritual": [L("lead", level=0.08, prog="calm", mode="chord", timbre="piano", pattern="x...............",
                     len_steps=14, bars_per_chord=2, lo=110, hi=220)],
    "cinematico": [L("lead", level=0.10, prog="minor_epic", mode="chord", timbre="saw", pattern="x...............",
                     len_steps=14, bars_per_chord=2, pluck=0.5, lo=110, hi=220, arr="2468", arr_bars=4)],
    "concentracao": [L("lead", level=0.08, prog="calm", mode="arp", timbre="rhodes", pattern="x...x...x...x...",
                       len_steps=6, bars_per_chord=2, lo=110, hi=220)],
    "criatividade": [L("lead", level=0.09, prog="major_pop", mode="arp", timbre="piano", pattern="x.x...x.x...x...",
                       len_steps=4, bars_per_chord=2, lo=110, hi=440)],
}
for _k, _extra in _EXTRA.items():
    _e = mg.ENVIRONMENTS[_k]
    mg.ENVIRONMENTS[_k] = dataclasses.replace(_e, layers=tuple(_e.layers) + tuple(_extra))
