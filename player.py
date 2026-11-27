"""Player integrado (Qt Multimedia): Play, Pause, Resume, Stop, seek, volume, loop e lista contínua."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QAudio, QAudioOutput, QMediaDevices, QMediaPlayer

LOOP_OFF, LOOP_ONE, LOOP_ALL = "off", "one", "all"


class AudioPlayer(QObject):
    stateChanged = Signal(str)          # "playing" | "paused" | "stopped"
    trackChanged = Signal(str)          # caminho da faixa atual ("" = nenhuma)
    positionChanged = Signal(int)       # ms
    durationChanged = Signal(int)       # ms
    errorOccurred = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._player = QMediaPlayer(self)
        self._audio = QAudioOutput(self)
        self._player.setAudioOutput(self._audio)
        self._playlist: list[Path] = []
        self._index = -1
        self._loop_mode = LOOP_OFF
        self.continuous = True
        self._want_play = False
        self._device_name = ""          # "" = dispositivo predefinido do Windows (acompanha mudanças)
        self._audio.setMuted(False)
        self.set_volume(70)
        self._devices = QMediaDevices(self)
        self._devices.audioOutputsChanged.connect(self._refresh_device)

        self._player.playbackStateChanged.connect(self._on_state)
        self._player.mediaStatusChanged.connect(self._on_status)
        self._player.positionChanged.connect(lambda v: self.positionChanged.emit(int(v)))
        self._player.durationChanged.connect(lambda v: self.durationChanged.emit(int(v)))
        self._player.errorOccurred.connect(self._on_error)

    # ---- dispositivo de saída -------------------------------------------
    @staticmethod
    def output_devices() -> list[str]:
        return [d.description() for d in QMediaDevices.audioOutputs()]

    @staticmethod
    def default_device_name() -> str:
        return QMediaDevices.defaultAudioOutput().description()

    @property
    def device_name(self) -> str:
        return self._device_name

    def set_output_device(self, name: str) -> None:
        """name == "" → dispositivo predefinido do sistema (segue as mudanças do Windows)."""
        self._device_name = name
        self._refresh_device()

    def _refresh_device(self) -> None:
        target = QMediaDevices.defaultAudioOutput()
        if self._device_name:
            target = next((d for d in QMediaDevices.audioOutputs() if d.description() == self._device_name), target)
        if self._audio.device().id() != target.id():
            self._audio.setDevice(target)

    # ---- estado ---------------------------------------------------------
    @property
    def loop_mode(self) -> str:
        return self._loop_mode

    @loop_mode.setter
    def loop_mode(self, mode: str) -> None:
        """Loop de uma faixa usa o loop nativo do Qt (sem lacunas, sem reentrância)."""
        self._loop_mode = mode
        self._player.setLoops(QMediaPlayer.Loops.Infinite if mode == LOOP_ONE else QMediaPlayer.Loops.Once)

    @property
    def current_path(self) -> Path | None:
        return self._playlist[self._index] if 0 <= self._index < len(self._playlist) else None

    @property
    def state(self) -> str:
        s = self._player.playbackState()
        if s == QMediaPlayer.PlaybackState.PlayingState:
            return "playing"
        if s == QMediaPlayer.PlaybackState.PausedState:
            return "paused"
        return "stopped"

    # ---- lista ----------------------------------------------------------
    def set_playlist(self, paths: list[Path]) -> None:
        """Atualiza a lista mantendo a faixa atual (se ainda existir)."""
        cur = self.current_path
        self._playlist = [Path(p) for p in paths]
        self._index = self._playlist.index(cur) if cur in self._playlist else -1
        if cur is not None and self._index < 0 and self.state != "stopped":
            pass  # faixa eliminada/renomeada fora da app: continua a tocar até acabar

    # ---- controlos ------------------------------------------------------
    def play_path(self, path: Path | str) -> None:
        path = Path(path)
        if path not in self._playlist:
            self._playlist.append(path)
        self._index = self._playlist.index(path)
        self._load_current(autoplay=True)

    def _load_current(self, autoplay: bool) -> None:
        p = self.current_path
        if p is None:
            return
        if not p.is_file():
            self.errorOccurred.emit(f"O ficheiro já não existe:\n{p}")
            return
        self._want_play = autoplay
        self._player.setSource(QUrl.fromLocalFile(str(p)))
        self.trackChanged.emit(str(p))
        if autoplay:
            self._player.play()

    def play(self) -> None:
        """Toca a faixa atual desde o início (ou a primeira da lista)."""
        if self.current_path is None:
            if not self._playlist:
                return
            self._index = 0
        if self.state == "paused":
            self._player.setPosition(0)
            self._player.play()
        elif self._player.source().isEmpty() or self._player.source() != QUrl.fromLocalFile(str(self.current_path)):
            self._load_current(autoplay=True)
        else:
            self._player.setPosition(0)
            self._player.play()

    def pause(self) -> None:
        if self.state == "playing":
            self._player.pause()

    def resume(self) -> None:
        if self.state == "paused":
            self._player.play()

    def stop(self) -> None:
        self._want_play = False
        self._player.stop()

    def next(self) -> None:
        self._advance(+1, wrap=True)

    def previous(self) -> None:
        if self._player.position() > 3000:
            self._player.setPosition(0)
        else:
            self._advance(-1, wrap=True)

    def seek(self, ms: int) -> None:
        self._player.setPosition(max(0, int(ms)))

    def set_volume(self, percent: int) -> None:
        lin = QAudio.convertVolume(max(0, min(100, percent)) / 100.0,
                                   QAudio.VolumeScale.LogarithmicVolumeScale,
                                   QAudio.VolumeScale.LinearVolumeScale)
        self._audio.setVolume(lin)

    def release(self) -> None:
        """Larga o ficheiro (necessário no Windows antes de renomear/eliminar)."""
        self._want_play = False
        self._player.stop()
        self._player.setSource(QUrl())
        self._index = -1
        self.trackChanged.emit("")

    # ---- internos -------------------------------------------------------
    def _advance(self, step: int, wrap: bool) -> bool:
        if not self._playlist:
            return False
        i = self._index + step
        if i < 0 or i >= len(self._playlist):
            if not wrap:
                return False
            i %= len(self._playlist)
        self._index = i
        self._load_current(autoplay=True)
        return True

    def _after_end(self) -> None:
        """Fim da faixa (fora do callback do Qt, para evitar reentrância no backend)."""
        if self.loop_mode == LOOP_ONE:
            self._load_current(autoplay=True)        # só chega aqui se o loop nativo não atuou
        elif self.loop_mode == LOOP_ALL or self.continuous:
            if not self._advance(+1, wrap=self.loop_mode == LOOP_ALL):
                self._player.stop()
        else:
            self._player.stop()

    def _on_state(self, _state) -> None:
        self.stateChanged.emit(self.state)

    def _on_status(self, status) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            QTimer.singleShot(0, self._after_end)
        elif status == QMediaPlayer.MediaStatus.LoadedMedia and self._want_play:
            self._player.play()
        elif status == QMediaPlayer.MediaStatus.InvalidMedia:
            self.errorOccurred.emit("Não foi possível reproduzir este ficheiro (formato inválido ou corrompido).")

    def _on_error(self, error, text: str = "") -> None:
        if error == QMediaPlayer.Error.NoError:
            return
        self.errorOccurred.emit(
            "Erro de reprodução: " + (text or str(error)) +
            "\nVerifique se existe um dispositivo de áudio ativo e se o ficheiro não está corrompido.")
