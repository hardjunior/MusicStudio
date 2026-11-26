"""Biblioteca musical: lista, pesquisa, renomeia e elimina os ficheiros gerados."""
from __future__ import annotations

import json
import os
import re
import sys
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from audio_engine import find_ffmpeg, probe_duration
from music_generator import safe_filename

AUDIO_EXTS = {".mp3", ".wav"}
INDEX_NAME = ".music_studio_index.json"


class LibraryError(Exception):
    """Erro com mensagem legível."""


@dataclass
class Track:
    path: Path
    name: str
    duration: float
    created: float
    environments: str
    fmt: str

    @property
    def created_text(self) -> str:
        return datetime.fromtimestamp(self.created).strftime("%d/%m/%Y %H:%M")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.casefold()).strip()


class Library:
    def __init__(self, folder: Path | str, ffmpeg_path: str = ""):
        self.folder = Path(folder)
        self.ffmpeg_path = ffmpeg_path
        self._index: dict = {}
        self._loaded_for: Path | None = None

    # ---- índice ---------------------------------------------------------
    @property
    def _index_path(self) -> Path:
        return self.folder / INDEX_NAME

    def _load_index(self) -> None:
        if self._loaded_for == self.folder:
            return
        try:
            data = json.loads(self._index_path.read_text(encoding="utf-8"))
            self._index = data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            self._index = {}
        self._loaded_for = self.folder

    def _save_index(self) -> None:
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            tmp = self._index_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._index, indent=1, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self._index_path)
        except OSError:
            pass

    def set_folder(self, folder: Path | str) -> None:
        self.folder = Path(folder)
        self._loaded_for = None

    # ---- operações ------------------------------------------------------
    def scan(self) -> list[Track]:
        """Lê a pasta (ficheiros .mp3/.wav) e devolve as faixas, mais recentes primeiro."""
        self._load_index()
        if not self.folder.is_dir():
            return []
        ffmpeg = find_ffmpeg(self.ffmpeg_path)
        tracks, changed, seen = [], False, set()
        try:
            entries = list(os.scandir(self.folder))
        except OSError:
            return []
        for e in entries:
            p = Path(e.path)
            if p.suffix.lower() not in AUDIO_EXTS or not e.is_file():
                continue
            st = e.stat()
            seen.add(p.name)
            meta = self._index.get(p.name, {})
            if meta.get("size") != st.st_size or abs(meta.get("mtime", 0) - st.st_mtime) > 1 or not meta.get("duration"):
                meta = dict(meta)
                meta.update(size=st.st_size, mtime=st.st_mtime, duration=probe_duration(p, ffmpeg))
                meta.setdefault("created", st.st_mtime)
                self._index[p.name] = meta
                changed = True
            tracks.append(Track(p, p.stem, float(meta.get("duration", 0.0)), float(meta.get("created", st.st_mtime)),
                                meta.get("environments", ""), p.suffix.lower().lstrip(".").upper()))
        for stale in [k for k in self._index if k not in seen]:
            del self._index[stale]
            changed = True
        if changed:
            self._save_index()
        tracks.sort(key=lambda t: t.created, reverse=True)
        return tracks

    def register(self, path: Path, environments: str, duration: float, created: float | None = None) -> None:
        self._load_index()
        path = Path(path)
        try:
            st = path.stat()
        except OSError:
            return
        self._index[path.name] = dict(size=st.st_size, mtime=st.st_mtime, duration=duration,
                                      created=created or st.st_mtime, environments=environments)
        self._save_index()

    @staticmethod
    def search(tracks: list[Track], text: str) -> list[Track]:
        q = _norm(text)
        if not q:
            return list(tracks)
        words = q.split(" ")
        return [t for t in tracks if all(w in _norm(f"{t.name} {t.environments} {t.fmt}") for w in words)]

    def rename(self, track: Track, new_name: str) -> Path:
        new_stem = safe_filename(new_name)
        if not new_name.strip():
            raise LibraryError("O nome não pode ficar vazio.")
        self._load_index()
        # renomeia também o "irmão" (mesmo nome, outra extensão) para manter o par MP3/WAV junto
        moves = []
        for ext in AUDIO_EXTS:
            src = track.path.with_suffix(ext)
            if src.exists():
                moves.append((src, src.with_name(new_stem + ext)))
        for src, dst in moves:
            if dst.exists() and dst != src and dst.name.casefold() != src.name.casefold():
                raise LibraryError(f"Já existe um ficheiro chamado “{dst.name}”.")
        done = []
        try:
            for src, dst in moves:
                if src != dst:
                    os.rename(src, dst)
                    done.append((src, dst))
        except PermissionError as exc:
            for src, dst in reversed(done):
                os.rename(dst, src)
            raise LibraryError("O ficheiro está em uso (a ser reproduzido?). Pare a reprodução e tente de novo.") from exc
        except OSError as exc:
            for src, dst in reversed(done):
                os.rename(dst, src)
            raise LibraryError(f"Não foi possível renomear: {exc}") from exc
        for src, dst in done:
            if src.name in self._index:
                self._index[dst.name] = self._index.pop(src.name)
        self._save_index()
        return track.path.with_name(new_stem + track.path.suffix)

    def delete(self, track: Track) -> None:
        self._load_index()
        try:
            track.path.unlink()
        except FileNotFoundError:
            pass
        except PermissionError as exc:
            raise LibraryError("O ficheiro está em uso (a ser reproduzido?). Pare a reprodução e tente de novo.") from exc
        except OSError as exc:
            raise LibraryError(f"Não foi possível eliminar: {exc}") from exc
        self._index.pop(track.path.name, None)
        self._save_index()

    def open_folder(self) -> None:
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            if sys.platform == "win32":
                os.startfile(str(self.folder))  # noqa: S606
            else:
                subprocess.Popen(["xdg-open", str(self.folder)])
        except OSError as exc:
            raise LibraryError(f"Não foi possível abrir a pasta: {exc}") from exc
