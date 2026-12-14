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
    if drive > 0:
        g = 1.0 + drive * 8.0
        y = np.tanh(y * g) / np.tanh(g)
    return taper(y, sr, 0.08)


def _hat(sr, dur, rng):
    n = int(dur * sr)
    t = np.arange(n) / sr
    y = np.diff(rng.standard_normal(n + 1)) * np.exp(-t / (dur / 5.0))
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
    "power": dict(k="x..x..x...x..x..", s="....x.......x...", h="x.x.x.x.x.x.x.x.",
                  kick=(190, 44, 0.30, 0.55), hat_lev=0.30, clap=True, snare_lev=0.7),
    "hardcore": dict(k="x...x...x...x...", s="....x.......x...", h="x.x.x.x.x.x.x.x.",
                     kick=(240, 42, 0.36, 0.92), hat_lev=0.30, snare_lev=0.75),
}


class BeatLayer(mg.EventLayer):
    """Bateria programada em 16 passos; sincronizada com o andamento (BPM) do ambiente."""
    tail_s = 1.0

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.next_t = 0.5 * self.sr          # grelha comum com o baixo

    def setup(self, kit="house"):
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

        def put(w, g):
            m = min(len(w), len(buf))
            buf[:m] += w[:m] * g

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

    def setup(self, pattern="..x...x...x...x.", lo=41.0, hi=82.0, drive=0.3, fifth_p=0.0, length=1.6):
        self.pattern, self.lo, self.hi, self.drive = pattern, lo, hi, drive
        self.fifth_p, self.length = fifth_p, length
        self.step = 60.0 / self.ctx.bpm / 4.0
        self.i = 0
        self.cur = fold_frequency(self.ctx.freqs[0], lo, hi)

    def make_event(self):
        s = self.i % 16
        self.i += 1
        if s == 0:
            self.cur = fold_frequency(float(self.rng.choice(self.ctx.freqs)), self.lo, self.hi)
            if self.rng.random() < self.fifth_p:
                self.cur *= 1.5
        if self.pattern[s] != "x":
            return np.zeros((1, 2)), self.step
        d = self.step * self.length
        n = int(d * self.sr)
        t = np.arange(n) / self.sr
        y = np.sin(TWO_PI * self.cur * t)
        if self.drive > 0:
            g = 1.0 + self.drive * 4.0
            y = np.tanh(y * g) / np.tanh(g)
        y *= (1 - np.exp(-t / 0.004)) * np.exp(-t / (d * 0.6))
        y = taper(y, self.sr, min(0.03, d / 3))
        return np.stack([y, y], axis=1), self.step

    def calibrate(self):
        p = max(float(np.max(np.abs(self.make_event()[0]))) for _ in range(16))
        return self.level / p if p > 1e-9 else 0.0


mg.LAYER_KINDS.update({"brainbeat": BrainBeatLayer, "beat": BeatLayer, "bass": BassLayer})
mg.LAYER_LABELS.update({"brainbeat": "batida binaural/isocrónica", "beat": "bateria", "bass": "baixo"})

# ---------------------------------------------------------------------------
# Ambientes
# ---------------------------------------------------------------------------
L = mg.L
CAT_FOCUS, CAT_ENERGY = "Foco e Trabalho", "Treino e Energia"
_MINOR = mg.MINOR_PENTA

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
                   "Piano calmo, ruído castanho baixo e batida alfa (10 Hz) suave.",
                   432, 60, 0.45, (
                       L("pad", level=0.07, chord=(1, 1.5, 2)),
                       L("piano", level=0.18, rest=0.3),
                       L("brainbeat", level=0.045, evolve=0.0, mode="binaural", carrier=200, beat=10),
                       L("noise", level=0.04, color="brown", lp=600))),
    mg.Environment("trabalho", "Trabalho Produtivo", CAT_FOCUS,
                   "Lo-fi suave com piano, pad quente e pulso constante para manter o ritmo.",
                   432, 84, 0.4, (
                       L("beat", level=0.14, kit="lofi"),
                       L("piano", level=0.15, rest=0.2, chord_p=0.3, octaves=(1, 2)),
                       L("pad", level=0.07, chord=(1, 1.5)),
                       L("synth", level=0.06, rest=0.4, step=1.0, decay=1.5),
                       L("noise", level=0.02, color="pink", lp=3000))),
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
                   "Batida lo-fi com swing, piano jazzístico, crepitar de vinil e ruído suave.",
                   432, 80, 0.35, (
                       L("beat", level=0.16, kit="lofi"),
                       L("piano", level=0.20, rest=0.2, chord_p=0.35, octaves=(1, 2)),
                       L("pad", level=0.05, chord=(1, 1.5)),
                       L("noise", level=0.012, color="pink", band=(3000, 9000)),
                       L("drops", level=0.006, density=10, f0=5000, q=2))),
    mg.Environment("ginastica", "Ginástica", CAT_ENERGY,
                   "House a 126 BPM com baixo, arpejos e pad para treinos moderados.",
                   432, 126, 0.3, (
                       L("beat", level=0.30, kit="house"),
                       L("bass", level=0.20, pattern="..x...x...x...x.", drive=0.3),
                       L("synth", level=0.12, step=0.5, scale=_MINOR, bright=0.6, decay=0.8, dur=2.0, rest=0.2),
                       L("pad", level=0.06, chord=(1, 1.5), lo=130, hi=260))),
    mg.Environment("cardio", "Cardio / Corrida", CAT_ENERGY,
                   "Techno a 140 BPM, baixo pulsante e stabs de synth para ritmo constante.",
                   432, 140, 0.25, (
                       L("beat", level=0.32, kit="techno"),
                       L("bass", level=0.22, pattern=".x.x.x.x.x.x.x.x", drive=0.4),
                       L("synth", level=0.12, step=0.5, scale=_MINOR, bright=0.8, decay=0.5, dur=1.5,
                         rest=0.3, echo=False),
                       L("pad", level=0.05, chord=(1, 1.5)))),
    mg.Environment("hardcore", "Hardcore", CAT_ENERGY,
                   "Kick distorcido a 175 BPM, baixo rolante e stabs agressivos. Volume alto — cuidado.",
                   432, 175, 0.2, (
                       L("beat", level=0.40, kit="hardcore"),
                       L("bass", level=0.25, pattern=".xxx.xxx.xxx.xxx", drive=0.8, length=1.0),
                       L("synth", level=0.14, step=0.25, scale=_MINOR, bright=0.9, decay=0.4, dur=1.2,
                         rest=0.15, echo=False, lo=130, hi=260),
                       L("noise", level=0.012, color="white", hp=6000, evolve=0.2))),
    mg.Environment("energia", "Energia Matinal", CAT_ENERGY,
                   "House luminoso a 112 BPM, arpejos maiores e pássaros para começar o dia.",
                   528, 112, 0.35, (
                       L("beat", level=0.26, kit="house"),
                       L("bass", level=0.16, pattern="x...x..x..x.x...", drive=0.2),
                       L("synth", level=0.14, step=0.5, bright=0.5, decay=1.0, dur=3.0, rest=0.2),
                       L("pad", level=0.07, chord=(1, 1.25, 1.5, 2)),
                       L("birds", level=0.08, gap=(5, 12)))),
]

for _env in _NEW:
    mg.ENVIRONMENTS[_env.key] = _env
for _cat in (CAT_FOCUS, CAT_ENERGY):
    mg.CATEGORIES.append((_cat, [e.key for e in _NEW if e.category == _cat]))
