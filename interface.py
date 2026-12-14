"""Interface gráfica (PySide6): criação, biblioteca, configurações e player."""
from __future__ import annotations

import logging
import re
import shutil
import threading
import traceback
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QObject, Qt, QThread, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPixmap, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame,
    QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QProgressBar, QPushButton, QScrollArea, QSlider, QSplitter, QTableWidget,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from audio_engine import AudioError, Cancelled, find_ffmpeg
from library import Library, LibraryError, Track
from focus_layers import BRAIN_BANDS
from music_generator import CATEGORIES, ENVIRONMENTS, GenerationSpec, format_duration, generate
from player import LOOP_ALL, LOOP_OFF, LOOP_ONE, AudioPlayer
from settings import (
    APP_FULL_NAME, APP_NAME, APP_VERSION, BITRATES, DURATION_PRESETS, FREQUENCY_PRESETS,
    SAMPLE_RATES, Settings,
)

log = logging.getLogger("music_studio")

QSS_BASE = """
* { font-family: "Segoe UI", "Inter", sans-serif; font-size: 10pt; color: #d7e6e8; }
QMainWindow, QWidget#root { background: #0a1519; }
QWidget { background: transparent; }
QToolTip { background: #12262e; color: #d7e6e8; border: 1px solid #2a5663; padding: 6px; }
QLabel#title { font-size: 20pt; font-weight: 700; letter-spacing: 3px; color: #3ddc97; }
QLabel#subtitle { color: #7f9aa1; font-size: 9pt; }
QLabel#muted, QLabel#hint { color: #7f9aa1; font-size: 9pt; }
QLabel#disclaimer { color: #9d8bd8; font-size: 8.5pt; }
QLabel#status { color: #9fd9cf; }
QLabel#trackname { font-size: 11pt; font-weight: 600; color: #e7f3f4; }
QTabWidget::pane { border: 1px solid #1d3a44; border-radius: 10px; background: #0e1d23; top: -1px; }
QTabBar::tab { background: #0e1d23; color: #7f9aa1; padding: 9px 22px; margin-right: 3px;
  border: 1px solid #1d3a44; border-bottom: none; border-top-left-radius: 8px; border-top-right-radius: 8px; }
QTabBar::tab:selected { color: #3ddc97; background: #143039; border-color: #2a5663; }
QTabBar::tab:hover:!selected { color: #d7e6e8; }
QGroupBox { background: #112229; border: 1px solid #1d3a44; border-radius: 10px; margin-top: 14px; padding: 14px 10px 10px 10px; }
QGroupBox::title { subcontrol-origin: margin; left: 14px; padding: 0 8px; color: #46c2b5; font-weight: 600; }
QCheckBox { spacing: 8px; padding: 3px 2px; }
QCheckBox::indicator { width: 16px; height: 16px; border-radius: 4px; border: 1px solid #2f6270; background: #0a1519; }
QCheckBox::indicator:hover { border-color: #3ddc97; }
QCheckBox::indicator:checked { background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #3ddc97, stop:1 #46c2b5); border-color: #3ddc97; }
QCheckBox:disabled { color: #4f666c; }
QPushButton { background: #173642; border: 1px solid #2a5663; border-radius: 8px; padding: 7px 16px; }
QPushButton:hover { background: #1d4452; border-color: #3ddc97; }
QPushButton:pressed { background: #123039; }
QPushButton:disabled { color: #4f666c; border-color: #1d3a44; background: #0f2128; }
QPushButton#primary { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #1f9f8e, stop:1 #7c5cd6);
  border: none; font-weight: 700; font-size: 11pt; padding: 11px 20px; color: white; }
QPushButton#primary:hover { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #27b8a5, stop:1 #906ef0); }
QPushButton#primary:disabled { background: #17303a; color: #4f666c; }
QPushButton#danger:hover { border-color: #e0627c; color: #ff8aa0; }
QPushButton#transport { padding: 6px 10px; min-width: 56px; }
QLineEdit, QComboBox, QDoubleSpinBox { background: #0a1519; border: 1px solid #2a5663; border-radius: 7px; padding: 6px 8px; selection-background-color: #7c5cd6; }
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus { border-color: #3ddc97; }
QLineEdit:disabled, QComboBox:disabled, QDoubleSpinBox:disabled { color: #4f666c; border-color: #1d3a44; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView { background: #0f2229; border: 1px solid #2a5663; selection-background-color: #7c5cd6; outline: 0; }
QSlider::groove:horizontal { height: 6px; border-radius: 3px; background: #1a3640; }
QSlider::sub-page:horizontal { border-radius: 3px; background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #1fb59f, stop:1 #7c5cd6); }
QSlider::handle:horizontal { width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; background: #b79cff; border: 2px solid #0a1519; }
QSlider::handle:horizontal:hover { background: #d2c0ff; }
QProgressBar { background: #0a1519; border: 1px solid #2a5663; border-radius: 8px; text-align: center; height: 20px; color: #e7f3f4; }
QProgressBar::chunk { border-radius: 7px; background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #1fb59f, stop:1 #7c5cd6); }
QTableWidget { background: #0a1519; alternate-background-color: #0e1d23; border: 1px solid #1d3a44; border-radius: 8px;
  gridline-color: transparent; selection-background-color: #26405f; selection-color: #ffffff; }
QTableWidget::item { padding: 5px 8px; }
QHeaderView::section { background: #143039; color: #9fd9cf; border: none; border-right: 1px solid #0a1519; padding: 7px 8px; font-weight: 600; }
QScrollArea { border: none; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #2a5663; border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #3a7686; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QFrame#playerbar { background: #0f2229; border: 1px solid #2a5663; border-radius: 12px; }
QSplitter::handle { background: transparent; }
QMessageBox, QInputDialog, QFileDialog { background: #0e1d23; }
"""


def build_qss(scale: int = 100) -> str:
    """Folha de estilo com os tamanhos de letra escalados (scale em %)."""
    k = max(70, min(140, scale)) / 100.0
    return re.sub(r"(\d+(?:\.\d+)?)pt", lambda m: f"{float(m.group(1)) * k:.1f}pt", QSS_BASE)


QSS = build_qss(100)


def make_icon() -> QIcon:
    pm = QPixmap(128, 128)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    g = QLinearGradient(0, 0, 128, 128)
    g.setColorAt(0, QColor("#1fb59f"))
    g.setColorAt(1, QColor("#7c5cd6"))
    p.setBrush(g)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(4, 4, 120, 120, 28, 28)
    p.setPen(QColor("white"))
    f = QFont("Segoe UI Symbol", 64)
    f.setBold(True)
    p.setFont(f)
    p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, "♪")
    p.end()
    return QIcon(pm)


class NumItem(QTableWidgetItem):
    """Item ordenável pelo valor numérico guardado em UserRole."""

    def __lt__(self, other):
        a, b = self.data(Qt.ItemDataRole.UserRole), other.data(Qt.ItemDataRole.UserRole)
        try:
            return float(a) < float(b)
        except (TypeError, ValueError):
            return super().__lt__(other)


# ---------------------------------------------------------------------------
# Geração em segundo plano
# ---------------------------------------------------------------------------
class GenerationWorker(QObject):
    progress = Signal(float, str)
    finished = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, spec: GenerationSpec):
        super().__init__()
        self.spec = spec
        self.cancel_event = threading.Event()

    @Slot()
    def run(self) -> None:
        try:
            res = generate(self.spec, lambda f, m: self.progress.emit(f, m), self.cancel_event)
        except Cancelled:
            self.cancelled.emit()
        except AudioError as exc:
            self.failed.emit(str(exc))
        except MemoryError:
            self.failed.emit("Memória insuficiente para esta geração. Experimente uma duração menor ou menos ambientes.")
        except Exception as exc:  # noqa: BLE001
            log.error("Erro inesperado na geração:\n%s", traceback.format_exc())
            self.failed.emit(f"Ocorreu um erro inesperado: {exc}\n(Detalhes no ficheiro de registo.)")
        else:
            self.finished.emit(res)


# ---------------------------------------------------------------------------
# Barra do player
# ---------------------------------------------------------------------------
class PlayerBar(QFrame):
    def __init__(self, player: AudioPlayer, settings: Settings, parent=None):
        super().__init__(parent)
        self.setObjectName("playerbar")
        self.player, self.settings = player, settings
        self._seeking = False
        self._duration = 0

        self.lbl_track = QLabel("Nenhuma faixa selecionada")
        self.lbl_track.setObjectName("trackname")
        self.lbl_track.setMinimumWidth(200)
        self.btn_prev = QPushButton("⏮")
        self.btn_play = QPushButton("▶ Play")
        self.btn_pause = QPushButton("⏸ Pause")
        self.btn_resume = QPushButton("⏯ Resume")
        self.btn_stop = QPushButton("⏹ Stop")
        self.btn_next = QPushButton("⏭")
        for b in (self.btn_play, self.btn_pause, self.btn_resume, self.btn_stop):
            b.setObjectName("transport")
        for b in (self.btn_prev, self.btn_next):
            b.setFixedWidth(40)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 0)
        self.lbl_pos = QLabel("0:00")
        self.lbl_dur = QLabel("0:00")
        self.lbl_pos.setMinimumWidth(52)
        self.lbl_dur.setMinimumWidth(52)
        self.lbl_dur.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.vol = QSlider(Qt.Orientation.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(settings.player_volume)
        self.vol.setFixedWidth(110)
        self.lbl_vol = QLabel("🔊")
        self.loop = QComboBox()
        self.loop.addItem("Sem loop", LOOP_OFF)
        self.loop.addItem("🔂 Repetir faixa", LOOP_ONE)
        self.loop.addItem("🔁 Repetir todas", LOOP_ALL)
        self.loop.setCurrentIndex(max(0, self.loop.findData(settings.loop_mode)))
        self.chk_cont = QCheckBox("Contínuo")
        self.chk_cont.setToolTip("Passa automaticamente para a música seguinte da biblioteca")
        self.chk_cont.setChecked(settings.continuous)

        top = QHBoxLayout()
        top.addWidget(self.lbl_track, 1)
        top.addWidget(self.loop)
        top.addWidget(self.chk_cont)
        mid = QHBoxLayout()
        for b in (self.btn_prev, self.btn_play, self.btn_pause, self.btn_resume, self.btn_stop, self.btn_next):
            mid.addWidget(b)
        mid.addStretch(1)
        mid.addWidget(self.lbl_vol)
        mid.addWidget(self.vol)
        seek = QHBoxLayout()
        seek.addWidget(self.lbl_pos)
        seek.addWidget(self.slider, 1)
        seek.addWidget(self.lbl_dur)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 8, 14, 10)
        lay.setSpacing(6)
        lay.addLayout(top)
        lay.addLayout(seek)
        lay.addLayout(mid)

        # ligações
        self.btn_play.clicked.connect(self.player.play)
        self.btn_pause.clicked.connect(self.player.pause)
        self.btn_resume.clicked.connect(self.player.resume)
        self.btn_stop.clicked.connect(self.player.stop)
        self.btn_next.clicked.connect(self.player.next)
        self.btn_prev.clicked.connect(self.player.previous)
        self.slider.sliderPressed.connect(lambda: setattr(self, "_seeking", True))
        self.slider.sliderReleased.connect(self._seek_released)
        self.slider.sliderMoved.connect(lambda v: self.lbl_pos.setText(format_duration(v / 1000)))
        self.vol.valueChanged.connect(self._volume_changed)
        self.loop.currentIndexChanged.connect(self._loop_changed)
        self.chk_cont.toggled.connect(self._cont_changed)
        player.stateChanged.connect(self._state)
        player.trackChanged.connect(self._track)
        player.positionChanged.connect(self._position)
        player.durationChanged.connect(self._duration_changed)

        player.set_volume(settings.player_volume)
        player.loop_mode = settings.loop_mode
        player.continuous = settings.continuous
        self._state("stopped")

    def _seek_released(self) -> None:
        self._seeking = False
        self.player.seek(self.slider.value())

    def _volume_changed(self, v: int) -> None:
        self.player.set_volume(v)
        self.settings.player_volume = v
        self.lbl_vol.setText("🔇" if v == 0 else "🔊")

    def _loop_changed(self) -> None:
        mode = self.loop.currentData()
        self.player.loop_mode = mode
        self.settings.loop_mode = mode

    def _cont_changed(self, on: bool) -> None:
        self.player.continuous = on
        self.settings.continuous = on

    def _state(self, state: str) -> None:
        self.btn_pause.setEnabled(state == "playing")
        self.btn_resume.setEnabled(state == "paused")
        self.btn_stop.setEnabled(state != "stopped")
        if state == "stopped":
            self.slider.setValue(0)
            self.lbl_pos.setText("0:00")

    def _track(self, path: str) -> None:
        self.lbl_track.setText(Path(path).stem if path else "Nenhuma faixa selecionada")
        if not path:
            self.slider.setRange(0, 0)
            self.lbl_dur.setText("0:00")

    def _position(self, ms: int) -> None:
        if not self._seeking:
            self.slider.setValue(ms)
            self.lbl_pos.setText(format_duration(ms / 1000))

    def _duration_changed(self, ms: int) -> None:
        self._duration = ms
        self.slider.setRange(0, max(ms, 0))
        self.lbl_dur.setText(format_duration(ms / 1000))


# ---------------------------------------------------------------------------
# Janela principal
# ---------------------------------------------------------------------------
class MainWindow(QMainWindow):
    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self.setWindowTitle(f"{APP_NAME} – Ambient, Relaxation & Instrumental Generator")
        self.setWindowIcon(make_icon())
        avail = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1240, int(avail.width() * 0.88)), min(860, int(avail.height() * 0.88)))
        self.setMinimumSize(820, 520)

        self.library = Library(settings.output_dir, settings.ffmpeg_path)
        self.player = AudioPlayer(self)
        self._tracks: list[Track] = []
        self._thread: QThread | None = None
        self._worker: GenerationWorker | None = None
        self._last_result = None
        self._pending_play: Path | None = None

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(10)

        head = QHBoxLayout()
        col = QVBoxLayout()
        t = QLabel("MUSIC STUDIO")
        t.setObjectName("title")
        s = QLabel("Ambient · Relaxation · Instrumental · Noise Generator")
        s.setObjectName("subtitle")
        col.addWidget(t)
        col.addWidget(s)
        head.addLayout(col)
        head.addStretch(1)
        lay.addLayout(head)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_create_tab(), "🎛  Criar")
        self.tabs.addTab(self._build_library_tab(), "📚  Biblioteca")
        self.tabs.addTab(self._build_settings_tab(), "⚙  Configurações")
        lay.addWidget(self.tabs, 1)

        self.playerbar = PlayerBar(self.player, settings)
        lay.addWidget(self.playerbar)

        self.player.errorOccurred.connect(self._player_error)
        self.player.trackChanged.connect(self._highlight_current)

        self.watcher = QFileSystemWatcher(self)
        self.watcher.directoryChanged.connect(lambda _p: self._debounce.start())
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(700)
        self._debounce.timeout.connect(self.refresh_library)

        self._apply_settings_to_ui()
        idx = self.cmb_device.findData(settings.audio_device)
        self.cmb_device.setCurrentIndex(max(0, idx))
        self.cmb_backend.setCurrentIndex(max(0, self.cmb_backend.findData(settings.audio_backend)))
        self.player.set_output_device(self.cmb_device.currentData() or "")
        self._update_audio_label()
        self._watch_folder()
        self.refresh_library()
        self._update_ffmpeg_status()

    # ---- construção: criar ---------------------------------------------
    def _build_create_tab(self) -> QWidget:
        # coluna esquerda: ambientes
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(4, 4, 8, 4)
        bar = QHBoxLayout()
        lbl = QLabel("Ambientes e estilos (seleção múltipla)")
        lbl.setStyleSheet("font-weight:600; color:#e7f3f4;")
        b_all, b_none = QPushButton("Todos"), QPushButton("Nenhum")
        b_all.clicked.connect(lambda: self._set_all_envs(True))
        b_none.clicked.connect(lambda: self._set_all_envs(False))
        bar.addWidget(lbl, 1)
        bar.addWidget(b_all)
        bar.addWidget(b_none)
        ll.addLayout(bar)
        self.env_checks: dict[str, QCheckBox] = {}
        for cat, keys in CATEGORIES:
            box = QGroupBox(cat)
            g = QGridLayout(box)
            for i, k in enumerate(keys):
                env = ENVIRONMENTS[k]
                cb = QCheckBox(env.label)
                cb.setToolTip(env.summary())
                cb.toggled.connect(self._update_selection_label)
                self.env_checks[k] = cb
                g.addWidget(cb, i // 2, i % 2)
            ll.addWidget(box)
        self.lbl_selection = QLabel("")
        self.lbl_selection.setObjectName("hint")
        self.lbl_selection.setWordWrap(True)
        ll.addWidget(self.lbl_selection)
        ll.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(left)
        scroll.setMinimumWidth(250)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        # coluna direita: parâmetros
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(8, 4, 4, 4)

        gb = QGroupBox("Duração")
        h = QHBoxLayout(gb)
        self.cmb_duration = QComboBox()
        for m in DURATION_PRESETS:
            self.cmb_duration.addItem(f"{m} minuto{'s' if m > 1 else ''}", m)
        self.cmb_duration.addItem("Personalizada…", -1)
        self.spin_duration = QDoubleSpinBox()
        self.spin_duration.setRange(0.5, 240.0)
        self.spin_duration.setSingleStep(0.5)
        self.spin_duration.setDecimals(1)
        self.spin_duration.setSuffix(" min")
        self.cmb_duration.currentIndexChanged.connect(self._duration_mode_changed)
        h.addWidget(self.cmb_duration, 1)
        h.addWidget(self.spin_duration)
        rl.addWidget(gb)

        gb = QGroupBox("Frequências (opções criativas de composição)")
        v = QVBoxLayout(gb)
        self.chk_auto_freq = QCheckBox("Automático — escolhida conforme o ambiente")
        self.chk_auto_freq.toggled.connect(self._freq_mode_changed)
        v.addWidget(self.chk_auto_freq)
        grid = QGridLayout()
        self.freq_checks: dict[int, QCheckBox] = {}
        for i, f in enumerate(FREQUENCY_PRESETS):
            cb = QCheckBox(f"{f} Hz")
            self.freq_checks[f] = cb
            grid.addWidget(cb, i // 4, i % 4)
        v.addLayout(grid)
        h = QHBoxLayout()
        self.chk_custom_freq = QCheckBox("Personalizada:")
        self.chk_custom_freq.toggled.connect(self._freq_mode_changed)
        self.spin_freq = QDoubleSpinBox()
        self.spin_freq.setRange(20.0, 2000.0)
        self.spin_freq.setDecimals(1)
        self.spin_freq.setSuffix(" Hz")
        h.addWidget(self.chk_custom_freq)
        h.addWidget(self.spin_freq, 1)
        v.addLayout(h)
        d = QLabel("As frequências são apenas notas-raiz para composição sonora criativa; "
                   "não têm efeito médico ou terapêutico comprovado.")
        d.setObjectName("disclaimer")
        d.setWordWrap(True)
        v.addWidget(d)
        rl.addWidget(gb)

        gb = QGroupBox("Mistura")
        g = QGridLayout(gb)
        self.sld_volume, self.lbl_volume = self._slider(5, 100)
        self.sld_intensity, self.lbl_intensity = self._slider(0, 100)
        g.addWidget(QLabel("Volume de geração"), 0, 0)
        g.addWidget(self.sld_volume, 0, 1)
        g.addWidget(self.lbl_volume, 0, 2)
        g.addWidget(QLabel("Intensidade dos sons"), 1, 0)
        g.addWidget(self.sld_intensity, 1, 1)
        g.addWidget(self.lbl_intensity, 1, 2)
        rl.addWidget(gb)

        gb = QGroupBox("Batidas binaurais / isocrónicas (opcional)")
        g = QGridLayout(gb)
        self.chk_brain = QCheckBox("Adicionar camada de batida à mistura")
        self.chk_brain.toggled.connect(self._brain_changed)
        self.cmb_band = QComboBox()
        for key, (label, _hz) in BRAIN_BANDS.items():
            self.cmb_band.addItem(label, key)
        self.cmb_band.currentIndexChanged.connect(self._brain_changed)
        self.spin_beat = QDoubleSpinBox()
        self.spin_beat.setRange(0.5, 60.0)
        self.spin_beat.setDecimals(1)
        self.spin_beat.setSuffix(" Hz")
        self.cmb_brain_mode = QComboBox()
        self.cmb_brain_mode.addItem("Binaural (use auscultadores)", "binaural")
        self.cmb_brain_mode.addItem("Isocrónico (funciona em colunas)", "isochronic")
        self.sld_brain, self.lbl_brain = self._slider(0, 100)
        d = QLabel("Opção criativa de composição sonora, sem efeito médico ou terapêutico comprovado. "
                   "A batida binaural só se percebe com auscultadores estéreo.")
        d.setObjectName("disclaimer")
        d.setWordWrap(True)
        g.addWidget(self.chk_brain, 0, 0, 1, 3)
        g.addWidget(QLabel("Banda"), 1, 0)
        g.addWidget(self.cmb_band, 1, 1)
        g.addWidget(self.spin_beat, 1, 2)
        g.addWidget(QLabel("Modo"), 2, 0)
        g.addWidget(self.cmb_brain_mode, 2, 1, 1, 2)
        g.addWidget(QLabel("Nível"), 3, 0)
        g.addWidget(self.sld_brain, 3, 1)
        g.addWidget(self.lbl_brain, 3, 2)
        g.addWidget(d, 4, 0, 1, 3)
        g.setColumnStretch(1, 1)
        rl.addWidget(gb)

        gb = QGroupBox("Qualidade e exportação")
        g = QGridLayout(gb)
        self.cmb_bitrate = QComboBox()
        for b in BITRATES:
            self.cmb_bitrate.addItem(f"MP3 {b} kbps", b)
        self.cmb_rate = QComboBox()
        for r in SAMPLE_RATES:
            self.cmb_rate.addItem(f"{r / 1000:g} kHz · estéreo", r)
        self.chk_wav = QCheckBox("Exportar também WAV (sem perdas)")
        g.addWidget(QLabel("Formato"), 0, 0)
        g.addWidget(self.cmb_bitrate, 0, 1)
        g.addWidget(QLabel("Amostragem"), 1, 0)
        g.addWidget(self.cmb_rate, 1, 1)
        g.addWidget(self.chk_wav, 2, 0, 1, 2)
        rl.addWidget(gb)

        gb = QGroupBox("Saída")
        g = QGridLayout(gb)
        self.edt_name = QLineEdit()
        self.edt_name.setPlaceholderText("Nome (opcional — automático se vazio)")
        self.edt_dir = QLineEdit()
        self.edt_dir.setReadOnly(True)
        b_dir = QPushButton("Escolher…")
        b_dir.clicked.connect(self._choose_folder)
        g.addWidget(QLabel("Nome"), 0, 0)
        g.addWidget(self.edt_name, 0, 1, 1, 2)
        g.addWidget(QLabel("Pasta"), 1, 0)
        g.addWidget(self.edt_dir, 1, 1)
        g.addWidget(b_dir, 1, 2)
        rl.addWidget(gb)

        rl.addStretch(1)
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setWidget(right)
        right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        # bloco de geração sempre visível (fora da área com scroll)
        self.chk_autoplay = QCheckBox("Reproduzir automaticamente ao terminar")
        self.btn_generate = QPushButton("✨  GERAR MÚSICA")
        self.btn_generate.setObjectName("primary")
        self.btn_generate.clicked.connect(self.start_generation)
        self.btn_cancel = QPushButton("Cancelar")
        self.btn_cancel.setObjectName("danger")
        self.btn_cancel.clicked.connect(self.cancel_generation)
        self.btn_cancel.setEnabled(False)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.lbl_status = QLabel("Pronto.")
        self.lbl_status.setObjectName("status")
        self.lbl_status.setWordWrap(True)
        gen = QWidget()
        gl = QVBoxLayout(gen)
        gl.setContentsMargins(8, 0, 4, 0)
        gl.addWidget(self.chk_autoplay)
        row = QHBoxLayout()
        row.addWidget(self.btn_generate, 1)
        row.addWidget(self.btn_cancel)
        gl.addLayout(row)
        gl.addWidget(self.progress)
        gl.addWidget(self.lbl_status)
        rcol = QWidget()
        rcl = QVBoxLayout(rcol)
        rcl.setContentsMargins(0, 0, 0, 0)
        rcl.addWidget(right_scroll, 1)
        rcl.addWidget(gen)
        rcol.setMinimumWidth(300)

        split = self.split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(scroll)
        split.addWidget(rcol)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setSizes([620, 460])
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(10, 10, 10, 10)
        pl.addWidget(split)
        return page

    def _slider(self, lo: int, hi: int):
        s = QSlider(Qt.Orientation.Horizontal)
        s.setRange(lo, hi)
        lab = QLabel("0%")
        lab.setMinimumWidth(42)
        s.valueChanged.connect(lambda v, l=lab: l.setText(f"{v}%"))
        return s, lab

    # ---- construção: biblioteca ----------------------------------------
    def _build_library_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(14, 14, 14, 14)
        top = QHBoxLayout()
        self.edt_search = QLineEdit()
        self.edt_search.setPlaceholderText("🔎  Pesquisar por nome ou ambiente…")
        self.edt_search.setClearButtonEnabled(True)
        self.edt_search.textChanged.connect(self._apply_filter)
        top.addWidget(self.edt_search, 1)
        for text, slot in (("▶ Reproduzir", self._lib_play), ("✎ Renomear", self._lib_rename),
                           ("🗑 Eliminar", self._lib_delete), ("📂 Abrir pasta", self._lib_open),
                           ("⟳ Atualizar", self.refresh_library)):
            b = QPushButton(text)
            if "Eliminar" in text:
                b.setObjectName("danger")
            b.clicked.connect(slot)
            top.addWidget(b)
        lay.addLayout(top)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Nome", "Ambientes", "Duração", "Criada em", "Formato"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setSortingEnabled(True)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for c in (2, 3, 4):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        hdr.sortIndicatorChanged.connect(lambda *_: QTimer.singleShot(0, self._sync_playlist))
        self.table.cellDoubleClicked.connect(lambda *_: self._lib_play())
        lay.addWidget(self.table, 1)
        self.lbl_lib = QLabel("")
        self.lbl_lib.setObjectName("hint")
        lay.addWidget(self.lbl_lib)
        return page

    # ---- construção: configurações -------------------------------------
    def _build_settings_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(14, 14, 14, 14)
        gb = QGroupBox("FFmpeg (conversão para MP3)")
        g = QGridLayout(gb)
        self.edt_ffmpeg = QLineEdit()
        self.edt_ffmpeg.setPlaceholderText("Automático (imageio-ffmpeg / pasta da app / PATH)")
        b = QPushButton("Procurar…")
        b.clicked.connect(self._choose_ffmpeg)
        self.lbl_ffmpeg = QLabel("")
        self.lbl_ffmpeg.setWordWrap(True)
        self.edt_ffmpeg.editingFinished.connect(self._ffmpeg_edited)
        g.addWidget(self.edt_ffmpeg, 0, 0)
        g.addWidget(b, 0, 1)
        g.addWidget(self.lbl_ffmpeg, 1, 0, 1, 2)
        lay.addWidget(gb)

        gb = QGroupBox("Aspeto")
        g = QGridLayout(gb)
        self.cmb_scale = QComboBox()
        for v in (80, 90, 100, 110, 120):
            self.cmb_scale.addItem(f"Tamanho da interface: {v}%", v)
        self.cmb_scale.setCurrentIndex(max(0, self.cmb_scale.findData(self.settings.ui_scale)))
        self.cmb_scale.currentIndexChanged.connect(self._scale_changed)
        g.addWidget(self.cmb_scale, 0, 0)
        lay.addWidget(gb)

        gb = QGroupBox("Áudio do player")
        g = QGridLayout(gb)
        self.cmb_device = QComboBox()
        self.cmb_device.addItem("Predefinido do Windows (recomendado)", "")
        for name in AudioPlayer.output_devices():
            self.cmb_device.addItem(name, name)
        self.cmb_device.currentIndexChanged.connect(self._device_changed)
        self.cmb_backend = QComboBox()
        self.cmb_backend.addItem("Windows nativo (recomendado)", "windows")
        self.cmb_backend.addItem("FFmpeg (alternativo)", "ffmpeg")
        self.cmb_backend.currentIndexChanged.connect(self._backend_changed)
        self.lbl_audio = QLabel("")
        self.lbl_audio.setObjectName("muted")
        self.lbl_audio.setWordWrap(True)
        g.addWidget(QLabel("Saída de áudio"), 0, 0)
        g.addWidget(self.cmb_device, 0, 1)
        g.addWidget(QLabel("Motor de reprodução"), 1, 0)
        g.addWidget(self.cmb_backend, 1, 1)
        g.addWidget(self.lbl_audio, 2, 0, 1, 2)
        g.setColumnStretch(1, 1)
        lay.addWidget(gb)

        gb = QGroupBox("Geração")
        v = QVBoxLayout(gb)
        n = QLabel("A geração corre sempre em segundo plano: pode continuar a usar o player e a biblioteca "
                   "enquanto a música é criada, e cancelar a qualquer momento.")
        n.setWordWrap(True)
        n.setObjectName("muted")
        v.addWidget(n)
        lay.addWidget(gb)

        gb = QGroupBox("Sobre")
        v = QVBoxLayout(gb)
        a = QLabel(f"{APP_FULL_NAME}\nVersão {APP_VERSION}\n\n"
                   "Todo o áudio é sintetizado localmente (NumPy/SciPy) e codificado com FFmpeg. "
                   "As frequências de composição são uma escolha criativa e não constituem tratamento médico.")
        a.setWordWrap(True)
        a.setObjectName("muted")
        v.addWidget(a)
        lay.addWidget(gb)
        lay.addStretch(1)
        return page

    # ---- estado ⇄ UI ------------------------------------------------------
    def _apply_settings_to_ui(self) -> None:
        s = self.settings
        for k, cb in self.env_checks.items():
            cb.setChecked(k in s.environments)
        if not any(cb.isChecked() for cb in self.env_checks.values()):
            self.env_checks["paz"].setChecked(True)
        i = self.cmb_duration.findData(s.duration_minutes)
        self.cmb_duration.setCurrentIndex(self.cmb_duration.count() - 1 if s.use_custom_duration or i < 0 else i)
        self.spin_duration.setValue(s.custom_duration_minutes)
        self._duration_mode_changed()
        self.chk_auto_freq.setChecked(s.auto_frequencies)
        for f, cb in self.freq_checks.items():
            cb.setChecked(f in s.frequencies)
        self.chk_custom_freq.setChecked(s.use_custom_frequency)
        self.spin_freq.setValue(s.custom_frequency)
        self._freq_mode_changed()
        self.sld_volume.setValue(s.volume)
        self.sld_intensity.setValue(s.intensity)
        self.cmb_bitrate.setCurrentIndex(max(0, self.cmb_bitrate.findData(s.bitrate)))
        self.cmb_rate.setCurrentIndex(max(0, self.cmb_rate.findData(s.sample_rate)))
        self.chk_wav.setChecked(s.export_wav)
        self.chk_brain.setChecked(s.brain_enabled)
        self.cmb_band.setCurrentIndex(max(0, self.cmb_band.findData(s.brain_band)))
        self.spin_beat.setValue(s.brain_custom)
        self.cmb_brain_mode.setCurrentIndex(max(0, self.cmb_brain_mode.findData(s.brain_mode)))
        self.sld_brain.setValue(s.brain_level)
        self._brain_changed()
        self.edt_name.setText(s.track_name)
        self.edt_dir.setText(s.output_dir)
        self.chk_autoplay.setChecked(s.autoplay_after_generation)
        self.edt_ffmpeg.setText(s.ffmpeg_path)
        self._update_selection_label()

    def _collect_settings(self) -> None:
        s = self.settings
        s.environments = [k for k, cb in self.env_checks.items() if cb.isChecked()]
        d = self.cmb_duration.currentData()
        s.use_custom_duration = d == -1
        if d != -1:
            s.duration_minutes = int(d)
        s.custom_duration_minutes = self.spin_duration.value()
        s.auto_frequencies = self.chk_auto_freq.isChecked()
        s.frequencies = [f for f, cb in self.freq_checks.items() if cb.isChecked()]
        s.use_custom_frequency = self.chk_custom_freq.isChecked()
        s.custom_frequency = self.spin_freq.value()
        s.volume = self.sld_volume.value()
        s.intensity = self.sld_intensity.value()
        s.bitrate = int(self.cmb_bitrate.currentData())
        s.sample_rate = int(self.cmb_rate.currentData())
        s.export_wav = self.chk_wav.isChecked()
        s.brain_enabled = self.chk_brain.isChecked()
        s.brain_band = self.cmb_band.currentData()
        if s.brain_band == "custom":
            s.brain_custom = self.spin_beat.value()
        s.brain_mode = self.cmb_brain_mode.currentData()
        s.brain_level = self.sld_brain.value()
        s.track_name = self.edt_name.text()
        s.autoplay_after_generation = self.chk_autoplay.isChecked()
        s.ffmpeg_path = self.edt_ffmpeg.text().strip()

    def _brain_changed(self) -> None:
        on = self.chk_brain.isChecked()
        band = self.cmb_band.currentData()
        if band != "custom":
            self.spin_beat.setValue(BRAIN_BANDS[band][1])
        for w in (self.cmb_band, self.cmb_brain_mode, self.sld_brain):
            w.setEnabled(on)
        self.spin_beat.setEnabled(on and band == "custom")

    def _brain_spec(self) -> dict | None:
        s = self.settings
        if not s.brain_enabled:
            return None
        beat = s.brain_custom if s.brain_band == "custom" else BRAIN_BANDS[s.brain_band][1]
        return dict(mode=s.brain_mode, beat=beat, carrier=200.0 if s.brain_mode == "binaural" else 220.0,
                    level=0.03 + 0.09 * s.brain_level / 100.0)

    def _set_all_envs(self, on: bool) -> None:
        for cb in self.env_checks.values():
            cb.setChecked(on)

    def _update_selection_label(self) -> None:
        sel = [ENVIRONMENTS[k].label for k, cb in self.env_checks.items() if cb.isChecked()]
        self.lbl_selection.setText(f"{len(sel)} selecionado(s): " + ", ".join(sel) if sel else "Nenhum ambiente selecionado.")

    def _duration_mode_changed(self) -> None:
        self.spin_duration.setEnabled(self.cmb_duration.currentData() == -1)

    def _freq_mode_changed(self) -> None:
        manual = not self.chk_auto_freq.isChecked()
        for cb in self.freq_checks.values():
            cb.setEnabled(manual)
        self.chk_custom_freq.setEnabled(manual)
        self.spin_freq.setEnabled(manual and self.chk_custom_freq.isChecked())

    def _choose_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Pasta de destino", self.edt_dir.text())
        if d:
            self.settings.output_dir = d
            self.edt_dir.setText(d)
            self.library.set_folder(d)
            self._watch_folder()
            self.refresh_library()

    def _choose_ffmpeg(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "Localizar ffmpeg.exe", "", "FFmpeg (ffmpeg.exe);;Todos (*)")
        if f:
            self.edt_ffmpeg.setText(f)
            self._ffmpeg_edited()

    def _ffmpeg_edited(self) -> None:
        self.settings.ffmpeg_path = self.edt_ffmpeg.text().strip()
        self.library.ffmpeg_path = self.settings.ffmpeg_path
        self._update_ffmpeg_status()

    def _device_changed(self) -> None:
        name = self.cmb_device.currentData() or ""
        self.settings.audio_device = name
        self.player.set_output_device(name)
        self._update_audio_label()

    def _backend_changed(self) -> None:
        self.settings.audio_backend = self.cmb_backend.currentData()
        self._update_audio_label(restart=True)

    def _update_audio_label(self, restart: bool = False) -> None:
        txt = f"A tocar em: {self.player.device_name or AudioPlayer.default_device_name()}."
        if restart:
            txt += " A mudança de motor aplica-se ao reiniciar a aplicação."
        self.lbl_audio.setText(txt)

    def _update_ffmpeg_status(self) -> None:
        exe = find_ffmpeg(self.settings.ffmpeg_path)
        if exe:
            self.lbl_ffmpeg.setText(f"✔ FFmpeg encontrado: {exe}")
            self.lbl_ffmpeg.setStyleSheet("color:#3ddc97;")
        else:
            self.lbl_ffmpeg.setText("✖ FFmpeg não encontrado — execute install.bat ou indique o ffmpeg.exe acima.")
            self.lbl_ffmpeg.setStyleSheet("color:#ff8aa0;")

    # ---- geração ---------------------------------------------------------
    def _build_spec(self) -> GenerationSpec | None:
        self._collect_settings()
        s = self.settings
        envs = s.environments
        if not envs:
            QMessageBox.warning(self, APP_NAME, "Selecione pelo menos um ambiente.")
            return None
        freqs = None
        if not s.auto_frequencies:
            freqs = list(s.frequencies)
            if s.use_custom_frequency:
                freqs.append(s.custom_frequency)
            if not freqs:
                QMessageBox.warning(self, APP_NAME, "Selecione pelo menos uma frequência ou ative o modo automático.")
                return None
        minutes = s.custom_duration_minutes if s.use_custom_duration else s.duration_minutes
        return GenerationSpec(
            environments=envs, duration_s=minutes * 60.0, output_dir=s.output_dir, sample_rate=s.sample_rate,
            bitrate=s.bitrate, volume=s.volume / 100.0, intensity=s.intensity / 100.0, frequencies=freqs,
            export_wav=s.export_wav, name=s.track_name, ffmpeg=s.ffmpeg_path,
            brain_beat=self._brain_spec())

    def _is_generating(self) -> bool:
        return self._thread is not None and self._thread.isRunning()

    def start_generation(self) -> None:
        if self._is_generating():
            return
        spec = self._build_spec()
        if spec is None:
            return
        if find_ffmpeg(spec.ffmpeg) is None:
            QMessageBox.critical(self, "FFmpeg em falta",
                                 "O FFmpeg não foi encontrado, por isso não é possível criar MP3.\n\n"
                                 "Execute install.bat (instala o pacote imageio-ffmpeg) ou indique o ffmpeg.exe "
                                 "no separador Configurações.")
            self.tabs.setCurrentIndex(2)
            return
        self.settings.save()
        self._set_generating(True)
        self.progress.setValue(0)
        self.lbl_status.setText("A iniciar…")
        self._thread = QThread(self)
        self._worker = GenerationWorker(spec)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self._worker.cancelled.connect(self._on_cancelled)
        for sig in (self._worker.finished, self._worker.failed, self._worker.cancelled):
            sig.connect(self._thread.quit)
        self._thread.finished.connect(self._thread_done)
        self._thread.start()

    def cancel_generation(self) -> None:
        if self._worker:
            self._worker.cancel_event.set()
            self.btn_cancel.setEnabled(False)
            self.lbl_status.setText("A cancelar…")

    def _set_generating(self, on: bool) -> None:
        self.btn_generate.setEnabled(not on)
        self.btn_cancel.setEnabled(on)

    def _thread_done(self) -> None:
        if self._worker:
            self._worker.deleteLater()
        if self._thread:
            self._thread.deleteLater()
        self._worker = self._thread = None
        self._set_generating(False)

    @Slot(float, str)
    def _on_progress(self, frac: float, msg: str) -> None:
        self.progress.setValue(int(frac * 1000))
        self.progress.setFormat(f"{frac * 100:.0f}%")
        self.lbl_status.setText(msg)

    @Slot(object)
    def _on_finished(self, res) -> None:
        self.progress.setValue(1000)
        self.progress.setFormat("100%")
        self.lbl_status.setText(f"✔ Concluído em {format_duration(res.elapsed_s)}: {res.mp3.name}")
        for p in res.files:
            self.library.register(p, res.labels, res.duration_s)
        self.refresh_library()
        QApplication.alert(self)
        if self.settings.autoplay_after_generation and res.mp3:
            self.player.play_path(res.mp3)
            self._select_in_table(res.mp3)

    @Slot(str)
    def _on_failed(self, msg: str) -> None:
        self.progress.setValue(0)
        self.progress.setFormat("%p%")
        self.lbl_status.setText("✖ Falhou.")
        QMessageBox.critical(self, "Erro na geração", msg)

    @Slot()
    def _on_cancelled(self) -> None:
        self.progress.setValue(0)
        self.progress.setFormat("%p%")
        self.lbl_status.setText("Geração cancelada. Nenhum ficheiro foi criado.")

    # ---- biblioteca ------------------------------------------------------
    def _watch_folder(self) -> None:
        if self.watcher.directories():
            self.watcher.removePaths(self.watcher.directories())
        d = Path(self.settings.output_dir)
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError:
            return
        self.watcher.addPath(str(d))

    def refresh_library(self) -> None:
        if Path(self.settings.output_dir) != self.library.folder:
            self.library.set_folder(self.settings.output_dir)
        self._tracks = self.library.scan()
        self._apply_filter()

    def _apply_filter(self) -> None:
        keep = self._selected_path()
        visible = Library.search(self._tracks, self.edt_search.text())
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(visible))
        for r, t in enumerate(visible):
            items = [
                QTableWidgetItem(t.name),
                QTableWidgetItem(t.environments or "—"),
                NumItem(format_duration(t.duration) if t.duration else "—"),
                NumItem(t.created_text),
                QTableWidgetItem(t.fmt),
            ]
            items[0].setData(Qt.ItemDataRole.UserRole + 1, str(t.path))
            items[2].setData(Qt.ItemDataRole.UserRole, t.duration)
            items[3].setData(Qt.ItemDataRole.UserRole, t.created)
            for c, it in enumerate(items):
                self.table.setItem(r, c, it)
        self.table.setSortingEnabled(True)
        hdr = self.table.horizontalHeader()
        sec = hdr.sortIndicatorSection()
        if sec >= 0:
            self.table.sortItems(sec, hdr.sortIndicatorOrder())
        else:
            self.table.sortItems(3, Qt.SortOrder.DescendingOrder)
        total = sum(t.duration for t in self._tracks)
        self.lbl_lib.setText(f"{len(visible)} de {len(self._tracks)} música(s) · duração total {format_duration(total)} · "
                             f"pasta: {self.settings.output_dir}")
        self._sync_playlist()
        if keep:
            self._select_in_table(keep)
        self._highlight_current(str(self.player.current_path or ""))

    def _row_path(self, row: int) -> Path | None:
        it = self.table.item(row, 0)
        return Path(it.data(Qt.ItemDataRole.UserRole + 1)) if it else None

    def _selected_path(self) -> Path | None:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        return self._row_path(rows[0].row()) if rows else None

    def _select_in_table(self, path: Path) -> None:
        for r in range(self.table.rowCount()):
            if self._row_path(r) == Path(path):
                self.table.selectRow(r)
                self.table.scrollToItem(self.table.item(r, 0))
                return

    def _sync_playlist(self) -> None:
        paths = [p for p in (self._row_path(r) for r in range(self.table.rowCount())) if p]
        self.player.set_playlist(paths)

    def _highlight_current(self, path: str) -> None:
        for r in range(self.table.rowCount()):
            cur = bool(path) and str(self._row_path(r)) == path
            for c in range(self.table.columnCount()):
                it = self.table.item(r, c)
                if it:
                    f = it.font()
                    f.setBold(cur)
                    it.setFont(f)
                    it.setForeground(QColor("#3ddc97") if cur else QColor("#d7e6e8"))

    def _track_for(self, path: Path | None) -> Track | None:
        return next((t for t in self._tracks if t.path == path), None)

    def _lib_play(self) -> None:
        p = self._selected_path()
        if p is None:
            QMessageBox.information(self, APP_NAME, "Selecione uma música na lista.")
            return
        self._sync_playlist()
        self.player.play_path(p)

    def _release_if_current(self, path: Path) -> None:
        cur = self.player.current_path
        if cur is not None and cur.with_suffix("") == path.with_suffix(""):
            self.player.release()

    def _lib_rename(self) -> None:
        t = self._track_for(self._selected_path())
        if t is None:
            QMessageBox.information(self, APP_NAME, "Selecione uma música na lista.")
            return
        name, ok = QInputDialog.getText(self, "Renomear música", "Novo nome:", text=t.name)
        if not ok or not name.strip() or name.strip() == t.name:
            return
        self._release_if_current(t.path)
        try:
            new_path = self.library.rename(t, name.strip())
        except LibraryError as exc:
            QMessageBox.warning(self, "Renomear", str(exc))
            return
        self.refresh_library()
        self._select_in_table(new_path)

    def _lib_delete(self) -> None:
        t = self._track_for(self._selected_path())
        if t is None:
            QMessageBox.information(self, APP_NAME, "Selecione uma música na lista.")
            return
        r = QMessageBox.question(self, "Eliminar música",
                                 f"Eliminar definitivamente “{t.path.name}”?\nEsta ação não pode ser desfeita.",
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                 QMessageBox.StandardButton.No)
        if r != QMessageBox.StandardButton.Yes:
            return
        self._release_if_current(t.path)
        try:
            self.library.delete(t)
        except LibraryError as exc:
            QMessageBox.warning(self, "Eliminar", str(exc))
            return
        self.refresh_library()

    def _lib_open(self) -> None:
        try:
            self.library.open_folder()
        except LibraryError as exc:
            QMessageBox.warning(self, APP_NAME, str(exc))

    # ---- diversos --------------------------------------------------------
    def _player_error(self, msg: str) -> None:
        self.lbl_status.setText("Erro no player — ver mensagem.")
        QMessageBox.warning(self, "Player", msg)

    def resizeEvent(self, ev) -> None:
        """Layout responsivo: em janelas estreitas as colunas empilham-se."""
        super().resizeEvent(ev)
        want = Qt.Orientation.Vertical if self.width() < 0 else Qt.Orientation.Horizontal
        if hasattr(self, "split") and self.split.orientation() != want:
            self.split.setOrientation(want)
            self.split.setSizes([1, 1])

    def _scale_changed(self) -> None:
        v = int(self.cmb_scale.currentData())
        self.settings.ui_scale = v
        QApplication.instance().setStyleSheet(build_qss(v))

    def closeEvent(self, ev) -> None:
        if self._is_generating():
            r = QMessageBox.question(self, APP_NAME, "Há uma geração em curso. Cancelar e sair?",
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if r != QMessageBox.StandardButton.Yes:
                ev.ignore()
                return
            self.cancel_generation()
            if self._thread:
                self._thread.quit()
                self._thread.wait(15000)
        self._collect_settings()
        self.settings.save()
        self.player.release()
        ev.accept()
