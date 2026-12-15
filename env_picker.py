"""Seletor de ambientes: cartões com ícone, descrição e BPM, agrupados por categoria (recolhíveis) + pesquisa."""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy,
    QVBoxLayout, QWidget,
)

CAT_COLORS = {
    "Paz e Bem-estar": "#46c2b5", "Natureza e Água": "#3ddc97", "Ruídos": "#8fa9b3",
    "Música": "#b79cff", "Foco e Trabalho": "#f2c94c", "Treino e Energia": "#ff7a59",
}
ENV_ICONS = {
    "paz": "🕊", "harmonia": "🎶", "meditacao": "🧘", "sono": "🌙", "relaxamento": "🛁",
    "natureza": "🌳", "chuva": "🌧", "ondas": "🌊", "floresta": "🐦",
    "white": "⚪", "pink": "🌸", "brown": "🟤", "noise_music": "📻",
    "ambient": "🌌", "piano": "🎹", "synth": "🎛", "espiritual": "✨", "cinematico": "🎬",
    "concentracao": "🎯", "estudo": "📚", "trabalho": "💼", "foco_gamma": "⚡", "criatividade": "💡", "lofi": "☕",
    "ginastica": "🏋", "cardio": "🏃", "hardcore": "🔥", "energia": "🎷",
}
BPM_CATEGORIES = {"Foco e Trabalho", "Treino e Energia"}


class EnvCard(QAbstractButton):
    def __init__(self, env, color: str, parent=None):
        super().__init__(parent)
        self.env, self.color = env, QColor(color)
        self.icon_txt = ENV_ICONS.get(env.key, "♪")
        self.show_bpm = env.category in BPM_CATEGORIES
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(env.summary())
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(70)
        self.setMaximumHeight(70)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._hover = False
        self.matched = True              # False quando a pesquisa o esconde

    def sizeHint(self) -> QSize:
        return QSize(230, 70)

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        on = self.isChecked()
        bg = QColor("#173642") if on else QColor("#142a33" if self._hover else "#0f2027")
        border = QColor(self.color) if on else QColor("#2a4b57" if self._hover else "#1d3a44")
        p.setPen(QPen(border, 1.6 if on else 1.0))
        p.setBrush(bg)
        p.drawRoundedRect(r, 10, 10)
        # barra de cor da categoria
        bar = QColor(self.color)
        bar.setAlpha(255 if on else 90)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bar)
        p.drawRoundedRect(QRectF(r.left() + 6, r.top() + 12, 4, r.height() - 24), 2, 2)
        # ícone
        f = QFont("Segoe UI Emoji", 17)
        p.setFont(f)
        p.setPen(QColor("#e7f3f4") if on else QColor("#b9d2d6"))
        p.drawText(QRectF(r.left() + 16, r.top(), 36, r.height()), Qt.AlignmentFlag.AlignCenter, self.icon_txt)
        # título
        x = r.left() + 56
        right_pad = 52 if self.show_bpm else 14
        w = r.width() - (x - r.left()) - right_pad
        tf = QFont(self.font())
        tf.setPointSizeF(9.6)
        tf.setBold(True)
        p.setFont(tf)
        p.setPen(QColor("#ffffff") if on else QColor("#dcebed"))
        title = QFontMetrics(tf).elidedText(self.env.label, Qt.TextElideMode.ElideRight, int(w))
        p.drawText(QRectF(x, r.top() + 8, w, 20), Qt.AlignmentFlag.AlignVCenter, title)
        # descrição (máx. 2 linhas)
        df = QFont(self.font())
        df.setPointSizeF(7.8)
        p.setFont(df)
        p.setPen(QColor("#9bbcc3") if on else QColor("#7f9ea6"))
        fm = QFontMetrics(df)
        dw = r.width() - (x - r.left()) - 30
        desc = fm.elidedText(self.env.description, Qt.TextElideMode.ElideRight, int(dw * 2 - 40))
        p.drawText(QRectF(x, r.top() + 28, dw, r.height() - 32),
                   int(Qt.AlignmentFlag.AlignTop) | int(Qt.TextFlag.TextWordWrap), desc)
        # BPM + visto
        if self.show_bpm:
            bf = QFont(self.font())
            bf.setPointSizeF(7.4)
            bf.setBold(True)
            p.setFont(bf)
            p.setPen(QColor(self.color) if on else QColor("#6f8f97"))
            p.drawText(QRectF(r.right() - 52, r.top() + 8, 46, 18), Qt.AlignmentFlag.AlignRight, f"♪ {int(self.env.bpm)}")
        if on:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.color)
            cx, cy = r.right() - 16, r.bottom() - 16
            p.drawEllipse(QRectF(cx - 8, cy - 8, 16, 16))
            p.setPen(QPen(QColor("#06161b"), 2))
            p.drawLine(int(cx - 3.5), int(cy), int(cx - 1), int(cy + 3))
            p.drawLine(int(cx - 1), int(cy + 3), int(cx + 4), int(cy - 3))
        if self.hasFocus():
            p.setPen(QPen(QColor("#b79cff"), 1, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(2, 2, -2, -2), 8, 8)


class CategorySection(QWidget):
    MIN_CARD = 210

    def __init__(self, name: str, color: str, envs: list, parent=None):
        super().__init__(parent)
        self.name, self.color = name, color
        self.cards: list[EnvCard] = [EnvCard(e, color) for e in envs]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        head = QHBoxLayout()
        self.btn = QPushButton()
        self.btn.setCheckable(True)
        self.btn.setChecked(True)
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setStyleSheet(
            f"QPushButton{{text-align:left; border:none; background:transparent; color:{color};"
            f"font-weight:700; padding:4px 2px; font-size:10.5pt;}} QPushButton:hover{{color:#ffffff;}}")
        self.btn.toggled.connect(self._toggle)
        self.b_all = QPushButton("todos")
        self.b_none = QPushButton("nenhum")
        for b, val in ((self.b_all, True), (self.b_none, False)):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet("QPushButton{border:none;background:transparent;color:#6f8f97;padding:2px 6px;"
                            "font-size:8.5pt;} QPushButton:hover{color:#ffffff;}")
            b.clicked.connect(lambda _=False, v=val: self.set_all(v))
        head.addWidget(self.btn, 1)
        head.addWidget(self.b_all)
        head.addWidget(self.b_none)
        lay.addLayout(head)
        self.body = QWidget()
        self.grid = QGridLayout(self.body)
        self.grid.setContentsMargins(0, 0, 0, 6)
        self.grid.setSpacing(8)
        lay.addWidget(self.body)
        line = QWidget()
        line.setFixedHeight(1)
        line.setStyleSheet("background:#1d3a44;")
        lay.addWidget(line)
        self._cols = 0
        self.any_match = True
        for c in self.cards:
            c.toggled.connect(self.update_title)
        self._relayout(2)
        self.update_title()

    def set_all(self, on: bool) -> None:
        for c in self.cards:
            if c.matched:
                c.setChecked(on)

    def _toggle(self, open_: bool) -> None:
        self.body.setVisible(open_)
        self.update_title()

    def update_title(self) -> None:
        n = sum(c.isChecked() for c in self.cards)
        arrow = "▾" if self.btn.isChecked() else "▸"
        extra = f"   ·   {n}/{len(self.cards)}" if n else f"   ·   {len(self.cards)}"
        self.btn.setText(f"{arrow}  {self.name}{extra}")

    def _relayout(self, cols: int) -> None:
        if cols == self._cols:
            return
        self._cols = cols
        for c in self.cards:
            self.grid.removeWidget(c)
        vis = [c for c in self.cards if c.matched]
        for i, c in enumerate(vis):
            self.grid.addWidget(c, i // cols, i % cols)
        for k in range(cols):
            self.grid.setColumnStretch(k, 1)

    def relayout_for(self, width: int) -> None:
        cols = max(1, min(3, width // self.MIN_CARD))
        self._cols = 0
        self._relayout(cols)

    def apply_filter(self, text: str) -> None:
        t = text.strip().lower()
        any_vis = False
        for c in self.cards:
            hit = (not t) or t in c.env.label.lower() or t in c.env.description.lower() or t in self.name.lower()
            c.matched = hit
            c.setVisible(hit)
            any_vis |= hit
        self.any_match = any_vis
        self.relayout_for(self.width())
        self.setVisible(any_vis)


class EnvPicker(QWidget):
    """Contém a pesquisa e as secções. ``cards`` mapeia chave → cartão (checkable, como um QCheckBox)."""

    def __init__(self, categories, environments, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍  Pesquisar ambiente ou estilo (ex.: treino, piano, chuva…)")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        lay.addWidget(self.search)
        self.sections: list[CategorySection] = []
        self.cards: dict[str, EnvCard] = {}
        for cat, keys in categories:
            sec = CategorySection(cat, CAT_COLORS.get(cat, "#46c2b5"), [environments[k] for k in keys])
            for k, c in zip(keys, sec.cards):
                self.cards[k] = c
            self.sections.append(sec)
            lay.addWidget(sec)
        self.empty = QLabel("Nenhum ambiente corresponde à pesquisa.")
        self.empty.setObjectName("hint")
        self.empty.hide()
        lay.addWidget(self.empty)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        for s in self.sections:
            s.relayout_for(self.width())

    def _filter(self, text: str) -> None:
        for s in self.sections:
            s.apply_filter(text)
        self.empty.setVisible(not any(s.any_match for s in self.sections))
