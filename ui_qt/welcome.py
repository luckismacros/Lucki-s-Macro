# ui_qt/welcome.py
"""
The first-run guide. Three short pages: how it works, connecting Roblox, and making a recording.

Shown once on first launch; Help in the sidebar opens it again any time.
"""
from PySide6.QtCore import Qt, QRectF, QTimer
from PySide6.QtGui import QPainter, QColor, QPen, QFont
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
)

from input_controller import roblox_is_running
from . import theme
from .dialogs import FloatingDialog
from .widgets import Button, FadeStack, PulseDot, Card, VScroll, ToggleRow, label, icon_pixmap
import settings



def info_row(icon, title, text, color=None):
    """An icon badge with a bold title and a sentence or two under it."""
    w = QWidget()
    row = QHBoxLayout(w)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(12)
    badge = QLabel()
    badge.setFixedSize(34, 34)
    badge.setAlignment(Qt.AlignCenter)
    badge.setStyleSheet(f"background: {theme.BG_ELEVATED}; border-radius: 9px;")
    badge.setPixmap(icon_pixmap(icon, color or theme.accent(), 17))
    row.addWidget(badge, 0, Qt.AlignTop)
    col = QVBoxLayout()
    col.setSpacing(2)
    col.addWidget(label(title, "title"))
    col.addWidget(label(text, "muted", wrap=True))
    row.addLayout(col, 1)
    return w


def key_chip(key):
    k = QLabel(key)
    k.setAlignment(Qt.AlignCenter)
    k.setFixedSize(46, 28)
    k.setStyleSheet(f"background: {theme.BG_ELEVATED}; border: 1px solid {theme.BORDER_STRONG}; "
                    f"border-radius: 7px; font-weight: 700;")
    return k


class LayoutDiagram(QWidget):
    """A small drawing of the window with its three areas numbered."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(170)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = min(self.width(), 420)
        x0 = (self.width() - w) / 2
        h = self.height() - 4
        outer = QRectF(x0, 2, w, h)
        p.setPen(QPen(QColor(theme.BORDER_STRONG), 1.2))
        p.setBrush(QColor(theme.BG_APP))
        p.drawRoundedRect(outer, 10, 10)
        side = QRectF(x0 + 6, 8, w * 0.2, h - 12)
        game = QRectF(side.right() + 6, 8, outer.right() - side.right() - 12, (h - 12) * 0.74)
        strip = QRectF(game.left(), game.bottom() + 6, game.width(), outer.bottom() - game.bottom() - 12)
        f = QFont(theme.FONT_FAMILY)
        for rect, fill, num, text in (
            (side, theme.BG_CARD, "1", "Pick a farm\n& Start"),
            (game, "#29292d", "2", "Roblox plays here"),
            (strip, theme.BG_CARD, "3", "Wins, time and what happened"),
        ):
            p.setPen(QPen(QColor(theme.BORDER), 1))
            p.setBrush(QColor(fill))
            p.drawRoundedRect(rect, 7, 7)
            c = QRectF(rect.left() + 8, rect.top() + 8, 20, 20)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.accent()))
            p.drawEllipse(c)
            f.setPixelSize(11)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(theme.on_accent()))
            p.drawText(c, Qt.AlignCenter, num)
            f.setBold(False)
            f.setPixelSize(11)
            p.setFont(f)
            p.setPen(QColor(theme.TEXT_SOFT))
            low = rect.height() < 60          # the strip: its text goes beside the number
            p.drawText(rect.adjusted(34, 0, -6, 0) if low else rect.adjusted(6, 30, -6, -4),
                       (Qt.AlignVCenter | Qt.AlignLeft) if low else Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, text)
        p.end()


class StepDots(QWidget):
    NAMES = ["How it works", "Roblox", "Recordings"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.current = 0
        self.setFixedHeight(34)

    def set_current(self, i):
        self.current = i
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        n = len(self.NAMES)
        w = self.width() / n
        f = QFont(theme.FONT_FAMILY)
        f.setPixelSize(12)
        for i, name in enumerate(self.NAMES):
            x = i * w
            done, cur = i < self.current, i == self.current
            if i > 0:
                p.setPen(QPen(QColor(theme.SUCCESS if done or cur else theme.BORDER), 2))
                p.drawLine(int(x - 10), 17, int(x + 4), 17)
            circle = QRectF(x + 8, 6, 22, 22)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.SUCCESS if done else theme.accent() if cur else theme.BORDER))
            p.drawEllipse(circle)
            if done:
                p.drawPixmap(int(circle.x() + 4), int(circle.y() + 4), icon_pixmap("check", theme.SUCCESS_INK, 14, 3))
            else:
                f.setBold(True)
                p.setFont(f)
                p.setPen(QColor(theme.on_accent() if cur else theme.TEXT_MUTED))
                p.drawText(circle, Qt.AlignCenter, str(i + 1))
            f.setBold(cur)
            p.setFont(f)
            p.setPen(QColor(theme.TEXT if cur else theme.TEXT_MUTED if done else theme.TEXT_DIM))
            p.drawText(QRectF(x + 36, 0, w - 44, 34), Qt.AlignVCenter, name)
        p.end()


class WelcomeDialog(FloatingDialog):
    def __init__(self, host):
        super().__init__(host, "", width=820, closable=True)
        self.host = host

        head = QVBoxLayout()
        head.setSpacing(4)
        self.head_title = label("Welcome to Lucki's Macro", "h1")
        head.addWidget(self.head_title)
        self.head_sub = label("Three quick pages, then it farms on its own.", "muted")
        head.addWidget(self.head_sub)
        self.body.addLayout(head)
        self.dots = StepDots()
        self.body.addWidget(self.dots)

        self.stack = FadeStack()
        self.pages = [self._page_intro(), self._page_connect(), self._page_units()]
        for pg in self.pages:
            self.stack.addWidget(pg)
        self.body.addWidget(self.stack, 1)

        foot = QHBoxLayout()
        skip = Button("Skip - I know my way around", "link", height=34, font_px=12, bold=False)
        skip.clicked.connect(self.reject)
        foot.addWidget(skip)
        foot.addStretch(1)
        self.back = Button("Back", "ghost", height=38)
        self.back.setMinimumWidth(90)
        self.back.clicked.connect(lambda: self._go(self.index - 1))
        foot.addWidget(self.back)
        self.next = Button("Next", "accent", icon="chevron_right", height=38)
        self.next.setMinimumWidth(140)
        self.next.clicked.connect(self._next)
        foot.addWidget(self.next)
        self.body.addLayout(foot)
        self.card.setMinimumHeight(640)
        self.index = 0
        self._go(0)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._poll_roblox)
        self._timer.start(1000)
        self._poll_roblox()

    # ------------------------------------------------------------------ pages

    def _scroll_page(self, build):
        scroll = VScroll()
        inner = QWidget()
        col = QVBoxLayout(inner)
        col.setContentsMargins(0, 8, 8, 4)
        col.setSpacing(14)
        build(col)
        col.addStretch(1)
        scroll.setWidget(inner)
        return scroll

    def _page_intro(self):
        def build(col):
            col.addWidget(label("Lucki's Macro plays for you: it joins, starts matches, places your units and goes again, for as long as you want.",
                                "muted", wrap=True))
            col.addWidget(LayoutDiagram())
            col.addWidget(info_row("list", "1 · Pick what to farm and press Start",
                                   "Choose a farm in the list, make a few choices, then go to the game's lobby and press Start. Not "
                                   "sure about something? Press the ? next to it."))
            col.addWidget(info_row("monitor", "2 · The game plays here, with your results under it",
                                   "Keep the mouse off the game while the macro runs. To use it yourself, press Pause."))
            col.addWidget(info_row("keyboard", "F7 starts and stops it",
                                   "It works even while you're in the game. F8 starts and stops a recording."))
        return self._scroll_page(build)

    def _page_connect(self):
        def build(col):
            col.addWidget(label("Open Roblox and join the game. The macro finds it and puts it next to the buttons.", "muted", wrap=True))
            card = Card("card", margins=(18, 16, 18, 16))
            row = QHBoxLayout()
            self.conn_dot = PulseDot(theme.WARNING, True, size=22, dot=10)
            row.addWidget(self.conn_dot)
            texts = QVBoxLayout()
            texts.setSpacing(2)
            self.conn_title = label("Looking for Roblox…", "title")
            self.conn_detail = label("", "hint", wrap=True)
            texts.addWidget(self.conn_title)
            texts.addWidget(self.conn_detail)
            row.addLayout(texts, 1)
            card.body.addLayout(row)
            col.addWidget(card)

            must = Card("card", margins=(18, 16, 18, 16), spacing=10)
            must.setStyleSheet(f"QFrame#card {{ border: 1px solid {theme.rgba(theme.WARNING, 0.55)}; }}")
            head = QHBoxLayout()
            head.setSpacing(12)
            warn = QLabel()
            warn.setFixedSize(34, 34)
            warn.setAlignment(Qt.AlignCenter)
            warn.setStyleSheet(f"background: {theme.rgba(theme.WARNING, 0.16)}; border-radius: 9px;")
            warn.setPixmap(icon_pixmap("alert", theme.WARNING, 18))
            head.addWidget(warn, 0, Qt.AlignTop)
            texts = QVBoxLayout()
            texts.setSpacing(2)
            texts.addWidget(label("Required: turn on Auto Start and Auto Retry in the game", "title"))
            texts.addWidget(label("In the game's settings, switch both ON. Without them, matches don't start or repeat by themselves.", "muted", wrap=True))
            head.addLayout(texts, 1)
            must.body.addLayout(head)
            done = ToggleRow("I've turned both on", None, bool(self.host.user_settings.get("game_settings_confirmed")))

            def on_done(v):
                self.host.user_settings["game_settings_confirmed"] = bool(v)
                settings.save(self.host.user_settings)
                self.host.refresh_ready()

            done.toggled.connect(on_done)
            must.body.addWidget(done)
            col.addWidget(must)

            col.addWidget(info_row("release", "Want to play yourself?",
                                   "Press Free game at the bottom left. Pressing Start connects it again."))
            col.addWidget(info_row("alert", "Leave the game's own size settings alone",
                                   "Don't change its UI scale or window while the macro runs."))
        return self._scroll_page(build)

    def _page_units(self):
        def build(col):
            col.addWidget(label("You can skip this. Story, Raids, Portals and Challenges can use the game's own Auto Play. "
                                "A recording repeats exactly how you place your units, which is often stronger.",
                                "muted", wrap=True))
            col.addWidget(label("How to make one", "section"))
            steps = Card("cardSunken", margins=(16, 14, 16, 14), spacing=10)
            for n, (title, text) in enumerate((
                ("Click New", "Pick your stage first, then give the recording a name."),
                ("Start the match in Roblox", "Get to the moment you'd normally place units."),
                ("Press F8", "If you need to walk somewhere, do that first with W/A/S/D."),
                ("Place your units", "Press a unit's number key, then click where it goes. Repeat."),
                ("Press F8 again", "It's saved. Edit shows every spot and lets you fix mistakes."),
            ), 1):
                row = QHBoxLayout()
                row.setSpacing(12)
                num = QLabel(str(n))
                num.setAlignment(Qt.AlignCenter)
                num.setFixedSize(24, 24)
                num.setStyleSheet(f"background: {theme.accent()}; color: {theme.on_accent()}; border-radius: 12px; "
                                  f"font-weight: 700; font-size: 12px;")
                row.addWidget(num, 0, Qt.AlignTop)
                texts = QVBoxLayout()
                texts.setSpacing(1)
                texts.addWidget(label(title, "title"))
                texts.addWidget(label(text, "hint", wrap=True))
                row.addLayout(texts, 1)
                steps.body.addLayout(row)
            col.addWidget(steps)
            col.addWidget(info_row("copy", "Reuse it",
                                   "Under More you can copy a recording to other acts of the same map, or send it to a friend."))
        return self._scroll_page(build)

    # ------------------------------------------------------------------ flow

    def _poll_roblox(self):
        state = self.host.dock_state
        if state.docked:
            self.conn_dot.set_state(theme.SUCCESS, False)
            self.conn_title.setText("Connected")
            self.conn_detail.setText("Roblox is ready.")
        elif roblox_is_running():
            self.conn_dot.set_state(theme.accent(), True)
            self.conn_title.setText("Found Roblox, connecting…")
            self.conn_detail.setText("This takes a moment.")
        else:
            self.conn_dot.set_state(theme.WARNING, True)
            self.conn_title.setText("Waiting for Roblox")
            self.conn_detail.setText("Open Roblox and join the game. You can carry on and do this later too.")

    def _go(self, i):
        self.index = max(0, min(len(self.pages) - 1, i))
        self.stack.set_current(self.pages[self.index])
        self.dots.set_current(self.index)
        self.back.setVisible(self.index > 0)
        last = self.index == len(self.pages) - 1
        self.next.setText("Let's farm" if last else "Next")
        self.next.icon_name = "check" if last else "chevron_right"
        self.next.update()

    def _next(self):
        if self.index == len(self.pages) - 1:
            self.accept()
        else:
            self._go(self.index + 1)
