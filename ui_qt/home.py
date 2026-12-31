"""
The side panel's three screens: Pick (picture cards), Set up (one mode's choices) and Running.

PICKS is every card on the Pick screen. A card opens a page of pages.py; `sub` sets that page's own
choice first, so Gem Farm, Sho and Falcon each have a card although they share a page.
"""
from collections import namedtuple

from PySide6.QtCore import Qt, Signal, QRectF, QPoint, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QPainter, QPainterPath, QPixmap, QLinearGradient, QColor, QFont, QPen
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QAbstractButton, QFrame

import config
from . import theme
from .art import ArtBanner, art_pixmap, draw_cover
from .widgets import VScroll, Button, PulseDot, ActivityBar, Card, label, mix, icon_pixmap

Pick = namedtuple("Pick", "id title line group page sub art icon")
PICKS = [
    Pick("story", "Story", "Plays a story map over and over", "Farm", "story", None, ("story_maps", "school_grounds"), "story"),
    Pick("raids", "Raids", "Plays a raid over and over", "Farm", "raids", None, ("raids", "spirit_city"), "raids"),
    Pick("portals", "Portals", "Opens your portals one after another", "Farm", "portals", None,
         ("portals", "summer"), "portals"),
    Pick("challenges", "Challenges", "Regular, daily and weekly", "Farm", "challenges", None,
         ("story_maps", "fairy_king_forest"), "challenges"),
    Pick("expeditions", "Expeditions", "Runs an expedition and leaves with the loot", "Farm", "expeditions", None,
         ("expeditions", "rose_kingdom"), "expeditions"),
    Pick("bossrush", "Boss Rush", "Clears the 6 gates, then the boss", "Farm", "bossrush", None,
         ("story_maps", "hollow_desert"), "bossrush"),
    Pick("monsterclash", "Monster Clash", "Plays the event stage", "Events", "monsterclash", None, None, "monsterclash"),
    Pick("winter", "Winter Event", "Plays the event over and over", "Events", "events", "winter",
         ("raids", "snowy_castle"), "events"),
    Pick("halloween", "Halloween", "Buys the Final Boss, then repeats", "Events", "events", "halloween", None, "events"),
    Pick("rift", "Hourly Rift", "Joins the rift every hour", "Events", "rift", None, ("portals", "skyruins"), "clock"),
    Pick("gem", "Gem Farm", "About 100 gems every 45 seconds", "Special farms", "others", "gem",
         ("story_maps", "kings_tomb"), "others"),
    Pick("sho", "Sho", "Collects Torn Photos and trades them", "Special farms", "others", "sho",
         ("story_maps", "flaming_monastery"), "others"),
    Pick("falcon", "Broken Falcon", "Collects souls and hands them in", "Special farms", "others", "falcon",
         ("story_maps", "crimson_shore"), "others"),
    Pick("sharkfang", "Sharkfang", "Fishes for the Sharkfang", "Special farms", "others", "sharkfang", None, "others"),
    Pick("queue", "Queue", "Plays several farms in a row", "Special farms", "queue", None, None, "list"),
]


def shown_picks():
    return [p for p in PICKS if not config.mode_hidden(p.page) and p.sub not in config.HIDDEN_FARMS
            and config.GAMEMODES.get(p.page, {}).get("enabled", True)]


def pick_for(page):
    """The card that stands for `page` as it is set up now."""
    mode = getattr(page, "mode", None)
    sub = mode.value() if mode is not None and page.key in ("others", "events") else None
    options = [p for p in PICKS if p.page == page.key]
    return next((p for p in options if p.sub == sub), options[0])


# ----------------------------------------------------------------------------- moving between screens

class SlideStack(QWidget):
    """Shows one screen at a time; the next one slides in while the old one slides away."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pages, self._current, self._old = [], None, None
        self._dir = 1
        self._anim = QVariantAnimation(self)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.valueChanged.connect(self._move)
        self._anim.finished.connect(self._settle)

    def add(self, widget):
        widget.setParent(self)
        self._pages.append(widget)
        widget.hide()

    def current(self):
        return self._current

    def go(self, widget):
        if widget is self._current:
            return
        self._anim.stop()
        self._settle()
        old, self._current = self._current, widget
        self._dir = 1 if old is None or self._pages.index(widget) > self._pages.index(old) else -1
        widget.setGeometry(self.rect())
        widget.show()
        widget.raise_()
        if old is None or theme.reduce_motion() or not self.isVisible():
            if old is not None:
                old.hide()
            return
        self._old = old
        self._move(0.0)
        self._anim.setDuration(theme.dur(260))
        self._anim.start()

    def _move(self, t):
        w = self.width()
        if self._current is not None:
            self._current.move(QPoint(int(self._dir * w * (1.0 - float(t))), 0))
        if self._old is not None:
            self._old.move(QPoint(int(-self._dir * w * float(t)), 0))

    def _settle(self):
        if self._old is not None:
            self._old.hide()
            self._old = None
        if self._current is not None:
            self._current.setGeometry(self.rect())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._anim.stop()
        self._settle()


# ----------------------------------------------------------------------------- pick

class PickCard(QAbstractButton):
    """A picture with the mode's name on it. The picture grows a little under the mouse."""

    def __init__(self, pick, parent=None):
        super().__init__(parent)
        self.pick = pick
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(82)
        self.setToolTip(pick.line)
        self.setAccessibleName(pick.title)
        self._hover = 0.0
        self._cache, self._cache_size = QPixmap(), None
        self._anim = QVariantAnimation(self)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(lambda v: (setattr(self, "_hover", float(v)), self.update()))

    def _to(self, value):
        self._anim.stop()
        self._anim.setDuration(theme.dur(180))
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(value)
        self._anim.start()

    def enterEvent(self, e):
        self._to(1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._to(0.0)
        super().leaveEvent(e)

    def _art(self):
        """The picture cut to the card once, so hovering doesn't resize a big image every frame."""
        size = self.size()
        if self._cache_size != size:
            self._cache_size, self._cache = size, QPixmap()
            pix = art_pixmap(*self.pick.art) if self.pick.art else QPixmap()
            if not pix.isNull():
                out = QPixmap(size * 2)
                out.fill(Qt.transparent)
                p = QPainter(out)
                p.setRenderHint(QPainter.SmoothPixmapTransform)
                draw_cover(p, QRectF(out.rect()), pix)
                p.end()
                self._cache = out
        return self._cache

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        h = self._hover
        inset = 1.5 + (1.5 if self.isDown() else 0.0)
        r = QRectF(self.rect()).adjusted(inset, inset, -inset, -inset)
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        p.setClipPath(path)
        art = self._art()
        if art.isNull():
            back = QLinearGradient(r.topLeft(), r.bottomRight())
            back.setColorAt(0, mix(theme.BG_ELEVATED, theme.accent(), 0.30 + 0.15 * h))
            back.setColorAt(1, QColor(theme.BG_SUNKEN))
            p.fillRect(r, back)
            p.setOpacity(0.35 + 0.25 * h)
            p.drawPixmap(int(r.right()) - 42, int(r.top()) + 10, icon_pixmap(self.pick.icon, theme.TEXT, 30))
            p.setOpacity(1.0)
        else:
            grow = 0.035 * h
            p.setOpacity(0.80 + 0.20 * max(h, float(self.isChecked())))
            p.drawPixmap(r.adjusted(-r.width() * grow, -r.height() * grow, r.width() * grow, r.height() * grow),
                         art, QRectF(art.rect()))
            p.setOpacity(1.0)
        shade = QLinearGradient(0, r.top() + r.height() * 0.25, 0, r.bottom())
        shade.setColorAt(0, QColor(0, 0, 0, 0))
        shade.setColorAt(1, QColor(5, 5, 10, 225))
        p.fillRect(r, shade)
        f = QFont(theme.FONT_FAMILY)
        f.setPixelSize(14)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("#ffffff"))
        p.drawText(r.adjusted(11, 0, -8, -9 - 2 * h), Qt.AlignLeft | Qt.AlignBottom, self.pick.title)
        p.setClipping(False)
        ring = 1.0 if self.isChecked() or self.hasFocus() else 0.0
        p.setPen(QPen(mix(theme.BORDER, theme.accent(), max(ring, 0.6 * h)), 2 if ring else 1.2))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(r, 12, 12)
        p.end()


class PickView(QWidget):
    """Every mode as a picture card. `changed` carries the page to open."""
    changed = Signal(str)
    picked = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._current = None
        self.cards = {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(8)
        outer.addWidget(label("What do you want to farm?", "h2", wrap=True))
        scroll = VScroll()
        inner = QWidget()
        col = QVBoxLayout(inner)
        col.setContentsMargins(0, 0, 4, 0)
        col.setSpacing(8)
        groups = {}
        for pick in shown_picks():
            groups.setdefault(pick.group, []).append(pick)
        for name, picks in groups.items():
            col.addSpacing(4)
            col.addWidget(label(name, "section"))
            grid = QGridLayout()
            grid.setSpacing(8)
            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(1, 1)
            for i, pick in enumerate(picks):
                card = PickCard(pick)
                card.clicked.connect(lambda _=False, p=pick: self.picked.emit(p))
                grid.addWidget(card, i // 2, i % 2)
                self.cards[pick.id] = card
            col.addLayout(grid)
        col.addStretch(1)
        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)

    def select(self, key, emit=False, animate=True):
        self._current = key
        if emit:
            self.changed.emit(key)

    def mark(self, pick):
        """Rings the card of what's set up now."""
        for pid, card in self.cards.items():
            card.setChecked(pid == pick.id)


# ----------------------------------------------------------------------------- running

class ProgressBar(QWidget):
    """A bar that glides to its new value."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(8)
        self._value = 0.0
        self._target = None
        self._anim = QVariantAnimation(self)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(lambda v: (setattr(self, "_value", float(v)), self.update()))

    def set_value(self, value):
        value = max(0.0, min(1.0, float(value)))
        if value == self._target:
            return
        self._target = value
        self._anim.stop()
        self._anim.setDuration(theme.dur(450))
        self._anim.setStartValue(self._value)
        self._anim.setEndValue(value)
        self._anim.start()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.BG_SUNKEN))
        p.drawRoundedRect(QRectF(self.rect()), 4, 4)
        w = self.width() * self._value
        if w >= 1:
            p.setBrush(QColor(theme.accent()))
            p.drawRoundedRect(QRectF(0, 0, max(8.0, w), self.height()), 4, 4)
        p.end()


class RunView(QWidget):
    """What the macro is doing now, how far it is, and wins and losses."""
    leave = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(12)
        self.banner = ArtBanner(110)
        col.addWidget(self.banner)
        self.name = label("", "h2", wrap=True)
        col.addWidget(self.name)

        head = QHBoxLayout()
        head.setSpacing(8)
        self.dot = PulseDot(theme.TEXT_DIM, False, size=16, dot=8)
        dot = QVBoxLayout()
        dot.setContentsMargins(0, 6, 0, 0)
        dot.addWidget(self.dot)
        dot.addStretch(1)
        head.addLayout(dot)
        self.title = label("", "big", wrap=True)
        head.addWidget(self.title, 1)
        col.addSpacing(4)
        col.addLayout(head)
        self.detail = label("", "muted", wrap=True)
        col.addWidget(self.detail)

        self.sweep = ActivityBar()
        col.addWidget(self.sweep)
        self.progress = QWidget()
        pcol = QVBoxLayout(self.progress)
        pcol.setContentsMargins(0, 4, 0, 0)
        pcol.setSpacing(6)
        self.progress_text = label("", "title")
        pcol.addWidget(self.progress_text)
        self.bar = ProgressBar()
        pcol.addWidget(self.bar)
        col.addWidget(self.progress)
        self.progress.hide()

        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        self.wins, wins = self._tile("Wins", theme.SUCCESS_TEXT)
        self.losses, losses = self._tile("Losses", theme.TEXT)
        tiles.addWidget(wins)
        tiles.addWidget(losses)
        col.addSpacing(4)
        col.addLayout(tiles)
        col.addStretch(1)
        self.back = Button("Back to setup", "ghost", icon="chevron_left", height=40)
        self.back.clicked.connect(self.leave.emit)
        self.back.hide()
        col.addWidget(self.back)

    @staticmethod
    def _tile(text, color):
        card = Card("card", margins=(14, 10, 14, 10), spacing=0)
        value = label("0", "stat")
        value.setStyleSheet(f"color: {color};")
        card.body.addWidget(value)
        card.body.addWidget(label(text, "muted"))
        return value, card

    def set_page(self, page):
        pick = pick_for(page)
        category, key = pick.art or ("", "")
        self.banner.set_art(category, key, pick.title)
        self.name.setText(pick.title)
        self.name.setVisible(not self.banner.isVisibleTo(self))

    def set_progress(self, data):
        """(what, now, goal) or None for "no end in sight"."""
        self.progress.setVisible(bool(data))
        if data:
            what, now, goal = data
            self.progress_text.setText(f"{what} {now} of {goal}" if goal else f"{what} {now}")
            self.bar.setVisible(bool(goal))
            if goal:
                self.bar.set_value(now / goal)

    def set_results(self, wins, losses):
        self.wins.setText(str(wins))
        self.losses.setText(str(losses))


# ----------------------------------------------------------------------------- how it works

class Guide(QWidget):
    """Under the game until the first run: the three steps, with the one you're on lit up."""
    STEPS = (("1", "Pick", "Choose what to farm on the left."),
             ("2", "Set up", "Only a few choices. Press ? if you're not sure."),
             ("3", "Start", "Go to the game's lobby, then press Start."))

    def __init__(self, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        self.cards = []
        for number, title, text in self.STEPS:
            card = Card("guide", margins=(18, 14, 18, 14), spacing=4)
            card.setFrameShape(QFrame.NoFrame)
            head = QHBoxLayout()
            head.setSpacing(10)
            num = label(number, "stat")
            head.addWidget(num)
            head.addWidget(label(title, "h2"), 1)
            card.body.addLayout(head)
            card.body.addWidget(label(text, "muted", wrap=True))
            card.body.addStretch(1)
            row.addWidget(card, 1)
            self.cards.append((card, num))
        self.set_step(0)

    def set_step(self, step):
        for i, (card, num) in enumerate(self.cards):
            on = i == step
            card.setStyleSheet(f"QFrame#guide {{ background: {theme.BG_RAISED}; border-radius: 12px; border: 1.5px solid "
                               f"{theme.accent() if on else 'transparent'}; }}")
            num.setStyleSheet(f"color: {theme.accent() if on else theme.TEXT_DIM};")
