# ui_qt/main_window.py
"""
The Qt main window: sidebar (what to farm, setup, ready check, Start), the docked
game, and the strip under it (right now, stats, activity).

It is the `ui` that engine.BotEngine talks to - the same seven methods gui.py
implements - so the bot runs identically under either window. Everything the
engine calls arrives on the bot thread and is handed to the UI thread through Qt
signals; focus_and_pin() additionally waits for the UI thread to finish docking,
because the run cannot continue until the game is where the engine expects it.
"""
import atexit
import os
import threading
import time

import win32con
import win32gui

from PySide6.QtCore import Qt, QObject, Signal, QTimer, QPoint
from PySide6.QtGui import QColor, QGuiApplication, QPixmap, QIcon
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QFrame, QVBoxLayout, QHBoxLayout, QStackedWidget,
    QListWidget, QListWidgetItem, QPlainTextEdit, QApplication, QLabel,
)

import config
import settings
import logger
from engine import BotEngine
from vision import clear_template_cache as vision_cache_clear
from modules.stage_recorder import StageRecorder
from modules.stats import SESSION, format_duration
from modules import health, notify, preset_core, lobby, progress
from input_controller import (
    focus_roblox_window, roblox_is_running, recover_orphaned_pin, roblox_answers,
)

from . import theme, dialogs, docking, phases, brand
from .pages import PAGE_CLASSES, OthersPage
from .widgets import (
    Button, IconButton, StatusPill, Card, FixRow, StatCard, SwapColumn, FadeStack,
    Toast, PulseDot, VScroll, label, icon_pixmap, add_shadow,
)
from .art import ArtBanner
from .home import PickView, RunView, SlideStack, Guide, pick_for

NAV = [
    ("story", "Story", "story"), ("raids", "Raids", "raids"), ("challenges", "Challenges", "challenges"),
    ("portals", "Portals", "portals"), ("expeditions", "Expeditions", "expeditions"),
    ("bossrush", "Boss Rush", "bossrush"), ("monsterclash", "Monster Clash", "monsterclash"),
    ("events", "Events", "events"),
    ("rift", "Rift", "clock"),
    ("queue", "Queue", "list"),
    ("others", "Others", "others"),
]
SIDEBAR_WIDTH = 320
STRIP_HEIGHT = 180
ACTIVITY_MAX = 150
LOG_MAX = 600


class Bridge(QObject):
    log = Signal(str, bool)
    phase = Signal(str, str)
    reset = Signal()
    call = Signal(object)
    f7 = Signal()
    autoclicker = Signal()
    pause_state = Signal(bool)


# ----------------------------------------------------------------------------- game area

class GameSlot(QWidget):
    """
    The space the game docks into. A native child window so its on-screen rectangle
    can be read from Windows in physical pixels. Its own content (a placeholder) is
    only ever visible while the game isn't there.
    """
    resized = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_NativeWindow)
        self.setAttribute(Qt.WA_StyledBackground)
        self.setStyleSheet(f"background: {theme.BG_APP};")
        outer = QVBoxLayout(self)
        outer.setAlignment(Qt.AlignCenter)
        self.card = Card("dashed", margins=(40, 34, 40, 34), spacing=10)
        self.card.setFixedWidth(460)
        top = QHBoxLayout()
        top.setAlignment(Qt.AlignCenter)
        self.dot = PulseDot(theme.WARNING, True, size=26, dot=12)
        top.addWidget(self.dot)
        self.card.body.addLayout(top)
        self.title = label("Waiting for Roblox", "big")
        self.title.setAlignment(Qt.AlignCenter)
        self.card.body.addWidget(self.title)
        self.text = label("", "muted", wrap=True)
        self.text.setAlignment(Qt.AlignCenter)
        self.card.body.addWidget(self.text)
        self.action = Button("Connect Roblox", "accent", icon="monitor", height=38)
        self.action.setFixedWidth(200)
        row = QHBoxLayout()
        row.setAlignment(Qt.AlignCenter)
        row.addWidget(self.action)
        self.card.body.addLayout(row)
        outer.addWidget(self.card, 0, Qt.AlignCenter)

    def show_state(self, title, text, color, pulsing, action_text=None):
        self.title.setText(title)
        self.text.setText(text)
        self.dot.set_state(color, pulsing)
        self.action.setVisible(bool(action_text))
        if action_text:
            self.action.setText(action_text)
        self.card.show()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resized.emit()


class RecordingBar(QWidget):
    """Floats over the top of the game while recording: timer, steps so far, Stop."""

    def __init__(self, on_stop):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 16)
        card = QFrame()
        card.setObjectName("recCard")
        card.setStyleSheet(f"#recCard {{ background: rgba(21,21,31,245); border: 1px solid {theme.rgba(theme.DANGER, 0.55)}; border-radius: 22px; }}")
        row = QHBoxLayout(card)
        row.setContentsMargins(14, 7, 8, 7)
        row.setSpacing(12)
        row.addWidget(PulseDot(theme.DANGER, True, size=18, dot=9))
        t = label("Recording")
        t.setStyleSheet(f"font-weight: 700; color: {theme.DANGER_TEXT};")
        row.addWidget(t)
        row.addWidget(label("Place your units in Roblox now - every unit you pick and spot you click is saved.", "muted"))
        self.clock = label("00:00")
        self.clock.setStyleSheet("font-weight: 700; font-family: Consolas;")
        row.addWidget(self.clock)
        self.count = label("0 steps", "hint")
        row.addWidget(self.count)
        stop = Button("Stop", "danger", icon="stop", key_hint="F8", height=32, font_px=12, glow=False)
        stop.clicked.connect(on_stop)
        row.addWidget(stop)
        outer.addWidget(card)
        add_shadow(card, blur=30, alpha=0.55, dy=8)

    def update_status(self, seconds, steps):
        self.clock.setText(f"{int(seconds) // 60:02d}:{int(seconds) % 60:02d}")
        self.count.setText(f"{steps} step{'s' if steps != 1 else ''}")


# ----------------------------------------------------------------------------- main window

class MainWindow(QMainWindow):
    def __init__(self, dpi_result="", log_path=None, preview=False):
        super().__init__()
        self.preview = preview
        self.dpi_result = dpi_result
        self.setWindowTitle("Lucki's Macro")
        self.setWindowFlag(Qt.FramelessWindowHint, True)
        self.user_settings = settings.load()
        # Starter recordings shipped in assets/default_presets - each copied in once, so a
        # deleted default stays deleted and an edited one is never overwritten.
        if not preview:
            try:
                done = list(self.user_settings.get("defaults_installed") or [])
                new = preset_core.install_default_presets(done)
                if new:
                    self.user_settings["defaults_installed"] = done + new
                    settings.save(self.user_settings)
            except Exception as e:
                print(f"[defaults] Couldn't install default recordings: {e}")
        theme.load_from_settings(self.user_settings)
        QApplication.instance().setStyleSheet(theme.stylesheet())

        self.bridge = Bridge()
        self.bridge.log.connect(self._on_log)
        self.bridge.phase.connect(self._on_phase)
        self.bridge.reset.connect(self._on_run_ended)
        self.bridge.call.connect(lambda fn: fn())
        self.bridge.f7.connect(self.toggle_run)
        self.bridge.autoclicker.connect(self.toggle_autoclicker)
        self.bridge.pause_state.connect(self._on_pause_state)

        # Autoclicker's position/interval persist across launches; "enabled" never
        # restores true on its own - see settings.py's own comment on autoclicker_pos.
        pos = self.user_settings.get("autoclicker_pos")
        config.AUTOCLICKER_POS = tuple(pos) if pos else None
        config.AUTOCLICKER_INTERVAL = self.user_settings.get("autoclicker_interval")
        config.AUTOCLICKER_ENABLED = False

        self.engine = BotEngine(self)
        self.recorder = StageRecorder(
            f7_callback=self.bridge.f7.emit,
            autoclicker_callback=self.bridge.autoclicker.emit,
            start_stop_key=self.user_settings.get("keybind_start_stop", "f7"),
            record_key=self.user_settings.get("keybind_record", "f8"),
            autoclicker_key=self.user_settings.get("keybind_autoclicker", "f9"),
        )
        self.dock_state = docking.DockState()
        self.compact = False
        self._ui_scale_checked = False
        self._was_recording = False
        self._reopen_editor = None
        self._test_thread = None
        self._toasts = []
        self._phase_code = "IDLE"
        self._last_run_outcome = None
        self._update_info = None
        self._updating = False
        self._time_limit_hit = False

        self._build()
        self.setWindowOpacity(float(self.user_settings.get("window_opacity", 1.0)))

        if not preview:
            self.recorder.start()
            logger.set_gui_sink(lambda line: self.bridge.log.emit(line, False))
            if log_path:
                self.log(f"Logging to {log_path}")
            self._log_display_environment()
            if recover_orphaned_pin():
                self.log("Roblox was left borderless by a previous session - its title bar is back.")
            atexit.register(self._undock_quietly)
            threading.Thread(target=self._measure_speed, daemon=True).start()
        self.apply_notification_settings(self.user_settings.get("discord_webhook", ""))
        # Remote control from Discord (modules/discord_bot.py) - off until a token and the
        # owner's user ID are saved in Settings > Discord.
        from modules.discord_bot import DiscordBot
        self._bot_lock = threading.Lock()      # one state-changing Discord command at a time
        self._bot_busy_with = None
        self.discord_bot = DiscordBot(self)
        if not self.preview:
            self.apply_bot_settings()

        self._save_timer = QTimer(self, singleShot=True, interval=800)
        self._save_timer.timeout.connect(self._save_ui_state)
        self._restore_ui_state()

        self._tick = QTimer(self)
        self._tick.timeout.connect(self._every_second)
        self._tick.start(1000)
        self._rec_timer = QTimer(self)
        self._rec_timer.timeout.connect(self._poll_recorder)
        self._rec_timer.start(250)
        if not preview:
            self._dock_timer = QTimer(self)
            self._dock_timer.timeout.connect(self._auto_dock)
            self._dock_timer.start(2000)
            self._redock_timer = QTimer(self, singleShot=True, interval=200)
            self._redock_timer.timeout.connect(self._redock)
            self.slot.resized.connect(lambda: self.dock_state.docked and self._redock_timer.start())
        self.refresh_ready()
        self.refresh_stats()
        from .watch import WindowWatch
        self._window_watch = WindowWatch(self)

    # ------------------------------------------------------------------ build

    def _build(self):
        root = QWidget()
        root.setObjectName("appRoot")
        self.setCentralWidget(root)
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self._build_sidebar())
        self.game_area = QWidget()
        v = QVBoxLayout(self.game_area)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.slot = GameSlot()
        self.slot.action.clicked.connect(self.dock_again)
        v.addWidget(self.slot, 1)
        v.addWidget(self._build_strip())
        h.addWidget(self.game_area, 1)
        self._update_slot_placeholder()

    def _build_sidebar(self):
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(SIDEBAR_WIDTH)
        col = QVBoxLayout(side)
        col.setContentsMargins(16, 16, 16, 12)
        col.setSpacing(10)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = QLabel()
        logo.setFixedSize(30, 30)
        logo.setAlignment(Qt.AlignCenter)
        logo.setPixmap(icon_pixmap("logo", theme.on_accent(), 14))
        self.logo = logo
        brand.addWidget(logo)
        brand.addWidget(label("Lucki's Macro", "brand"), 1)
        self.pill = StatusPill()
        brand.addWidget(self.pill)
        col.addLayout(brand)
        self._style_logo()

        # Three screens in the same place: pick a mode, set it up, watch it run (home.py).
        self.nav = PickView()
        self.nav.changed.connect(self._on_nav)
        self.nav.picked.connect(self._on_pick)
        self.setup_view = self._build_setup()
        self.run_view = RunView()
        self.run_view.leave.connect(self._leave_run_view)
        self.now_title, self.now_detail = self.run_view.title, self.run_view.detail
        self.now_dot, self.now_bar = self.run_view.dot, self.run_view.sweep
        self.views = SlideStack()
        for view in (self.nav, self.setup_view, self.run_view):
            self.views.add(view)
        col.addSpacing(2)
        col.addWidget(self.views, 1)

        self.start_hint = label("", "hint", wrap=True)
        self.start_hint.setAlignment(Qt.AlignCenter)
        col.addWidget(self.start_hint)
        self.start_btn = Button("Start", "success", icon="play", key_hint="F7", height=50, font_px=15)
        self.start_btn.setToolTip("F7 starts and stops it from anywhere - even while you're clicked into Roblox")
        self.start_btn.clicked.connect(self.toggle_run)
        # Pause / Resume - only while a run is going (see BotEngine.pause).
        self.pause_btn = Button("Pause", "ghost", icon="pause", height=50, font_px=15)
        self.pause_btn.setToolTip("Stops for a moment so you can use the game. "
                                  "Resume carries on from wherever the game is.")
        self.pause_btn.clicked.connect(self.toggle_pause)
        self.pause_btn.hide()
        self.run_row = QWidget()
        run_row = QHBoxLayout(self.run_row)
        run_row.setContentsMargins(0, 0, 0, 0)
        run_row.setSpacing(8)
        run_row.addWidget(self.start_btn, 3)
        run_row.addWidget(self.pause_btn, 2)
        col.addWidget(self.run_row)

        foot = QHBoxLayout()
        foot.setSpacing(2)
        for icon, text, fn, tip in (
            ("settings", "Settings", lambda: self.open_settings(), "Limits, Discord, colours and more"),
            ("help", "Help", lambda: self.open_welcome(), "Show the quick guide again"),
            ("release", "Free game", lambda: self.release_roblox(), "Lets go of the Roblox window without closing the macro"),
        ):
            b = IconButton(icon, text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            foot.addWidget(b, 1)
        quit_btn = IconButton("quit", "", danger=True)
        quit_btn.setFixedWidth(34)
        quit_btn.setToolTip("Quit Lucki's Macro (gives Roblox its window back)")
        quit_btn.clicked.connect(self.close)
        foot.addWidget(quit_btn)
        col.addLayout(foot)
        return side

    def _build_setup(self):
        view = QWidget()
        col = QVBoxLayout(view)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(10)
        back = Button("All farms", "ghost", icon="chevron_left", height=34)
        back.clicked.connect(lambda: self.show_view(self.nav))
        col.addWidget(back)
        self.setup_banner = ArtBanner(76)
        col.addWidget(self.setup_banner)
        self.setup_name = label("", "h2")
        col.addWidget(self.setup_name)
        self.setup_line = label("", "muted", wrap=True)
        col.addWidget(self.setup_line)

        scroll = VScroll()
        inner = QWidget()
        inner_col = QVBoxLayout(inner)
        inner_col.setContentsMargins(0, 0, 4, 0)
        inner_col.setSpacing(12)
        # Only what still needs doing. Everything fine = nothing here.
        self.ready_card = Card("cardSunken", margins=(12, 11, 12, 11), spacing=9)
        self.ready_rows = {}
        self.ready_card.hide()
        inner_col.addWidget(self.ready_card)
        self.page_stack = SwapColumn()
        self.pages = {}
        for key, cls in PAGE_CLASSES.items():
            page = cls(self)
            page.changed.connect(self._on_page_changed)
            self.page_stack.addWidget(page)
            self.pages[key] = page
        inner_col.addWidget(self.page_stack)
        inner_col.addStretch(1)
        scroll.setWidget(inner)
        self.setup_scroll = scroll
        col.addWidget(scroll, 1)
        return view

    def show_view(self, view):
        """Slides to the Pick, Set up or Running screen."""
        self.views.go(view)
        picking = view is self.nav
        self.run_row.setVisible(not picking)
        self.start_hint.setVisible(view is self.setup_view)
        self.guide.set_step(0 if picking else 1 if self._blocking() else 2)

    def _leave_run_view(self):
        if self.engine.running or (getattr(self, "_queue", None) or {}).get("active"):
            return
        self._phase_code = "IDLE"
        self._show_idle()

    def _show_header(self, page):
        pick = pick_for(page)
        category, key = pick.art or ("", "")
        self.setup_banner.set_art(category, key, pick.title)
        self.setup_name.setText(pick.title)
        self.setup_name.setVisible(not pick.art)
        self.setup_line.setText(pick.line + ".")
        self.nav.mark(pick)

    def _on_pick(self, pick):
        """A card on the Pick screen: its page, with that page's own choice made."""
        page = self.pages[pick.page]
        if pick.sub and page.mode.value() != pick.sub:
            page.mode.set_value(pick.sub, emit=True, animate=False)
        self.nav.select(pick.page, emit=True)

    def _style_logo(self):
        pix = QPixmap(brand.LOGO_PATH)
        if pix.isNull():
            self.logo.setStyleSheet(f"background: {theme.accent()}; border-radius: 9px;")
            self.logo.setPixmap(icon_pixmap("logo", theme.on_accent(), 14))
            return
        from PySide6.QtGui import QPainter, QPainterPath
        size = 60
        out = QPixmap(size, size)
        out.fill(Qt.transparent)
        p = QPainter(out)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(2, 2, size - 4, size - 4, 16, 16)
        p.setClipPath(path)
        p.drawPixmap(0, 0, pix.scaled(size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
        p.end()
        out.setDevicePixelRatio(2.0)
        self.logo.setStyleSheet(f"border: 1.5px solid {theme.accent()}; border-radius: 9px;")
        self.logo.setPixmap(out)

    def _build_strip(self):
        strip = QFrame()
        strip.setObjectName("strip")
        strip.setFixedHeight(STRIP_HEIGHT)
        row = QHBoxLayout(strip)
        row.setContentsMargins(14, 14, 14, 14)
        row.setSpacing(12)

        self.stats = {}
        numbers = QWidget()
        nrow = QHBoxLayout(numbers)
        nrow.setContentsMargins(0, 0, 0, 0)
        nrow.setSpacing(12)
        for key, title in (("time", "Running for"), ("matches", "Matches"), ("wl", "Won / lost"), ("rate", "Win rate")):
            card = StatCard(title)
            card.setMinimumWidth(128)
            nrow.addWidget(card, 1)
            self.stats[key] = card
        self.guide = Guide()
        self.strip_stack = FadeStack()
        self.strip_stack.addWidget(self.guide)
        self.strip_stack.addWidget(numbers)
        self._numbers = numbers
        row.addWidget(self.strip_stack, 3)

        act = Card("card", margins=(14, 12, 10, 10), spacing=6)
        act.setMinimumWidth(260)
        ahead = QHBoxLayout()
        ahead.addWidget(label("What happened", "section"), 1)
        self.log_toggle = IconButton("log", "Details")
        self.log_toggle.setFixedHeight(24)
        self.log_toggle.clicked.connect(self._toggle_log)
        ahead.addWidget(self.log_toggle)
        act.body.addLayout(ahead)
        self.feed_stack = QStackedWidget()
        self.activity = QListWidget()
        self.activity.setStyleSheet("QListWidget::item { padding: 2px 0; }")
        self.activity.setWordWrap(False)
        self.activity_empty = label("Nothing yet. What the macro does shows up here.", "hint", wrap=True)
        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName("logView")
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(LOG_MAX)
        self.feed_stack.addWidget(self.activity_empty)
        self.feed_stack.addWidget(self.activity)
        self.feed_stack.addWidget(self.log_view)
        act.body.addWidget(self.feed_stack, 1)
        row.addWidget(act, 2)
        self._strip = strip
        return strip

    # ------------------------------------------------------------------ window placement

    def launch(self):
        """Opens fullscreen on the saved monitor (or wherever Windows puts it)."""
        self.winId()
        self.move_to_screen(self.user_settings.get("dock_screen") or "", first=True)
        if not self.user_settings.get("welcome_done"):
            QTimer.singleShot(900, self.open_welcome)
        QTimer.singleShot(600, self._auto_dock)
        QTimer.singleShot(2000, lambda: self.check_for_updates(silent=True))
        # Did the last run end without stopping properly (crash, killed, PC slept)? Says so
        # in the log and on Discord - see modules/crash_report.py.
        QTimer.singleShot(1500, self._check_previous_session)
        QTimer.singleShot(1200, self._after_self_update)
        # Long runs never restart the app, so the launch check alone would never see a
        # release sent while the laptop farms for days. Toast only - never interrupts a run.
        self._update_timer = QTimer(self)
        self._update_timer.timeout.connect(lambda: self.check_for_updates(silent=True))
        self._update_timer.start(3 * 60 * 60 * 1000)

    def _after_self_update(self):
        """Just restarted by the updater: say so, and carry on with the run it interrupted."""
        from modules import self_update
        try:
            result = self_update.finish_on_startup()
        except Exception as e:
            print(f"[update] Couldn't read the last update's result: {e}")
            return
        if not result:
            return
        if not result.get("ok"):
            self.log(f"The update to v{result.get('to')} didn't work ({result.get('error')}) - still on "
                     f"v{config.APP_VERSION}. Details: logs/update.log")
            self.toast("Update didn't work", f"Still on v{config.APP_VERSION} - nothing was lost. "
                       "See logs/update.log.", "warning", 10000)
            notify.send(f"The update to v{result.get('to')} didn't work: {result.get('error')}. "
                        f"Still on v{config.APP_VERSION}, nothing lost.", category="problems",
                        title="Update failed", good=False)
            return
        self.log(f"Updated: v{result.get('from')} -> v{config.APP_VERSION}.")
        self.toast("Updated", f"Now on v{config.APP_VERSION}.", "success", 8000)
        resume = result.get("resume")
        notify.send(f"Updated from v{result.get('from')} to **v{config.APP_VERSION}**."
                    + (" Carrying on with the run." if resume else ""),
                    category="lifecycle", title="Updated", good=True)
        if resume and resume in self.pages:
            self.log(f"Carrying on with the run the update interrupted ({resume}) in 10s...")
            # Docking and Roblox need a moment after a fresh start, same as a normal launch.
            QTimer.singleShot(10000, lambda: threading.Thread(
                target=lambda: self.bot_mode(resume), daemon=True).start())

    def _check_previous_session(self):
        from modules import crash_report
        try:
            crash_report.check_previous_session()
        except Exception as e:
            print(f"[crash_report] Couldn't check the previous session: {e}")

    def check_for_updates(self, silent=True):
        """
        Checks GitHub Releases for a newer build (modules.update_check). silent=True
        (launch) only toasts when something's actually found; silent=False (the
        Settings button) always tells the player something, including "up to date".

        Runs on a background thread the same way every other network call here does
        (modules.notify) - a slow/offline check must never freeze the window.
        """
        from modules import update_check

        def run():
            info = update_check.check_for_update()
            self.bridge.call.emit(lambda: self._on_update_checked(info, silent))

        threading.Thread(target=run, daemon=True).start()

    def _on_update_checked(self, info, silent):
        from modules import self_update
        already_known = bool(self._update_info) and info and self._update_info.get("version") == info.get("version")
        self._update_info = info
        if info:
            if already_known and silent:
                return
            self.log(f"Update available: v{info['version']} (this is v{config.APP_VERSION}).")
            can_install = self_update.supported() and info.get("download_url")
            if can_install and not self.engine.running and not self._updating:
                if dialogs.confirm(self, f"Update to v{info['version']}?",
                                   f"You're on v{config.APP_VERSION}. The macro downloads the update, closes, "
                                   "installs it and opens again by itself - about a minute. Your settings, "
                                   "recordings and presets stay as they are.",
                                   ok_text="Update now", cancel_text="Later"):
                    self.install_update(info)
                return
            how = ("Settings > Advanced > Install update, or /update on Discord" if can_install
                   else "Settings > Advanced to open the release page")
            self.toast("Update available", f"v{info['version']} is out - this is v{config.APP_VERSION}. {how}.",
                       "info", 10000)
        elif not silent:
            self.toast("Up to date", f"You're on v{config.APP_VERSION}, the latest.", "success")

    def install_update(self, info, resume=None):
        """
        Downloads the update in the background, then hands over to the installer and
        closes (modules/self_update.py). Called from the UI thread.
        """
        if self._updating:
            return
        self._updating = True
        self.log(f"Downloading v{info['version']} ({(info.get('size') or 0) / 1e6:.0f} MB)...")
        self.toast("Downloading update", f"v{info['version']} - the macro restarts by itself when it's ready.",
                   "info", 8000)

        def run():
            ok, msg = self.stage_update(info)
            if ok:
                self.bridge.call.emit(lambda: self.restart_into_update(resume))
            else:
                self.bridge.call.emit(lambda: (self.log(f"Update failed: {msg}"),
                                               self.toast("Update failed", msg, "warning", 10000)))

        threading.Thread(target=run, daemon=True).start()

    def stage_update(self, info):
        """Downloads + extracts (any thread). (ok, message). Sets self._staged_update."""
        from modules import self_update
        shown = [0]

        def progress(fraction):
            step = int(fraction * 4)          # a log line every 25%
            if step > shown[0]:
                shown[0] = step
                self.bridge.call.emit(lambda: self.log(f"Update download: {step * 25}%"))

        try:
            self._staged_update = (self_update.download_and_stage(info, progress), info["version"])
        except Exception as e:
            self._updating = False
            return False, str(e)
        return True, f"v{info['version']} downloaded."

    def restart_into_update(self, resume=None):
        """UI thread: start the installer and close. resume = page key to carry on with."""
        from modules import self_update
        staged, version = self._staged_update
        if resume is None and self.engine.running:
            # Closing stops the run (closeEvent); the updated app starts it again.
            resume = getattr(getattr(self, "_last_run_page", None), "key", None)
        try:
            self_update.launch_installer(staged, config.APP_VERSION, resume=resume)
        except Exception as e:
            self._updating = False
            self.log(f"Couldn't start the installer: {e}")
            self.toast("Update failed", f"Couldn't start the installer: {e}", "warning", 10000)
            return
        self.log(f"Installing v{version} - closing, back in a moment.")
        QTimer.singleShot(500, self.close)

    def _screen_by_name(self, name):
        for s in QGuiApplication.screens():
            if s.name() == name:
                return s
        return None

    def current_screen_name(self):
        s = self.screen()
        return s.name() if s else ""

    def move_to_screen(self, name, first=False):
        screen = self._screen_by_name(name) or (None if first else self.screen()) or QGuiApplication.primaryScreen()
        was_docked = self.dock_state.docked
        if self.compact:
            self._leave_compact()
        if was_docked:
            docking.fill_hole(self._hwnd())
        self.showNormal()
        handle = self.windowHandle()
        if handle is not None:
            handle.setScreen(screen)
        self.setGeometry(screen.geometry())
        self.showFullScreen()
        self.dock_state.last_target = None
        if not first:
            self.log(f"Moved to {screen.name()}.")
            if was_docked or roblox_is_running():
                QTimer.singleShot(350, self._redock)

    def _hwnd(self):
        return int(self.winId())

    def apply_topmost(self):
        topmost = (self.dock_state.docked and not self.compact) or bool(self.user_settings.get("always_on_top"))
        try:
            win32gui.SetWindowPos(self._hwnd(), win32con.HWND_TOPMOST if topmost else win32con.HWND_NOTOPMOST,
                                  0, 0, 0, 0, win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE)
        except Exception:
            pass

    def _enter_compact(self):
        """Screen too small to hold the game plus the panels: the panel becomes a slim window on the right."""
        if self.compact:
            return
        self.compact = True
        docking.fill_hole(self._hwnd())
        self.game_area.hide()
        screen = self.screen() or QGuiApplication.primaryScreen()
        g = screen.availableGeometry()
        self.showNormal()
        self.centralWidget().layout().activate()      # or the hidden game area still counts for the width
        self.layout().activate()
        self.setGeometry(g.right() - SIDEBAR_WIDTH - 8, g.top() + 8, SIDEBAR_WIDTH, g.height() - 16)
        self.log("This screen is too small to show the game inside the panel, so the panel is a slim "
                 "window on the right and Roblox is its own window. Everything still works.")

    def _leave_compact(self):
        self.compact = False
        self.game_area.show()

    # ------------------------------------------------------------------ docking

    def _dock_now(self):
        """UI thread. Returns the client (w, h) or None."""
        if self.preview or not roblox_is_running():
            return None
        if self.isMinimized():
            self.showFullScreen()
            QApplication.processEvents()
        if not self.compact:
            try:
                sl, st, sr, sb = docking.window_rect(int(self.slot.winId()))
            except Exception as e:
                # "Invalid window handle" (1400) - seen 16 times in real logs, mostly right at
                # launch: the slot's native window isn't there yet / is being re-created. Its
                # size from Qt (in physical pixels) answers the same question.
                dpr = self.slot.devicePixelRatioF() or 1.0
                print(f"[dock] Couldn't measure the game slot from Windows ({e}) - using Qt's size instead.")
                sl, st, sr, sb = 0, 0, round(self.slot.width() * dpr), round(self.slot.height() * dpr)
            _, fits = docking.fit_game_size(sr - sl, sb - st)
            if not fits:
                self._enter_compact()
                QApplication.processEvents()
        client = docking.dock(self._hwnd(), int(self.slot.winId()), self.dock_state, self.log, compact=self.compact)
        self.apply_topmost()
        self._update_slot_placeholder()
        self.refresh_ready()
        return client

    def _auto_dock(self):
        if self.preview or self.engine.running:
            return
        state = self.dock_state
        if state.docked and not roblox_is_running():
            state.docked = False
            state.last_target = None
            docking.fill_hole(self._hwnd())
            self.apply_topmost()
            self.log("Roblox closed.")
            self._update_slot_placeholder()
            self.refresh_ready()
            return
        if state.docked or state.released or not roblox_is_running():
            self._update_slot_placeholder()
            return
        client = self._dock_now()
        if client:
            self.log(f"Roblox docked at {client[0]}x{client[1]}.")
            self.toast("Roblox connected", "Pick what to farm, then press Start.", "success")

    def _redock(self):
        if self.dock_state.docked or roblox_is_running():
            self.dock_state.last_target = None
            self._dock_now()

    def dock_again(self):
        self.dock_state.released = False
        if not roblox_is_running():
            self.toast("Roblox isn't open", "Open Roblox and join the game. It connects by itself.", "warning")
            return
        client = self._dock_now()
        if client:
            self.log(f"Roblox docked at {client[0]}x{client[1]}.")

    def release_roblox(self):
        if self.engine.running and not self.engine.pause_reached:
            if self.engine.paused:
                self.toast("Still pausing", "Wait a moment - the current step is finishing.", "warning")
            else:
                self.toast("Pause or stop the run first", "Roblox can't be released while the bot is using it.",
                           "warning")
            return
        if roblox_is_running() and not roblox_answers():
            self.toast("Roblox isn't responding", "It can't be released until it answers again - try in a moment.",
                       "warning")
            return
        restored = docking.undock(self._hwnd(), self.dock_state)
        self.dock_state.released = True
        if self.compact:
            self._leave_compact()
            self.showFullScreen()
        self.apply_topmost()
        self._update_slot_placeholder()
        self.refresh_ready()
        self.log("Roblox released - it's a normal window again." if restored
                 else "Roblox wasn't docked, so there was nothing to release.")

    def _update_slot_placeholder(self):
        state = self.dock_state
        if state.docked:
            self.slot.card.hide()
            return
        if state.released:
            self.slot.show_state("Roblox is released", "It's a normal window again, so you can play yourself. "
                                 "Connect it again when you want to farm. Start does it too.",
                                 theme.TEXT_DIM, False, "Connect Roblox")
        elif roblox_is_running():
            self.slot.show_state("Connecting to Roblox…", "Found the game. It will move into this space.",
                                 theme.accent(), True, "Connect now")
        else:
            self.slot.show_state("Waiting for Roblox", "Open Roblox and join the game. It snaps into this space "
                                 "by itself - no dragging windows around.", theme.WARNING, True)

    def _undock_quietly(self):
        try:
            if self.dock_state.docked:
                docking.undock(self._hwnd(), self.dock_state)
        except Exception:
            pass

    # ------------------------------------------------------------------ BotEngine ui protocol

    def log(self, message, to_file=True):
        if to_file:
            logger.log_to_file(message)
        self.bridge.log.emit(str(message), True)

    def set_phase(self, text, color="#a8a8a8"):
        self.bridge.phase.emit(str(text), str(color))

    def reset_buttons(self):
        self.bridge.reset.emit()

    def get_user_settings(self):
        return self.user_settings

    def rift_options(self):
        """(do the rifts every hour, the walk's name or None) - plain values, safe from the bot's thread."""
        page = self.pages.get("rift")
        return page.options if page is not None else (False, None)

    def run_on_ui(self, fn, timeout=10.0):
        if threading.current_thread() is threading.main_thread():
            return fn()
        result = {}
        done = threading.Event()

        def wrapper():
            try:
                result["value"] = fn()
            finally:
                done.set()

        self.bridge.call.emit(wrapper)
        done.wait(timeout)
        return result.get("value")

    def focus_and_pin(self):
        focused, _ = focus_roblox_window(pin=False)
        if not focused:
            self.log("ERROR: Could not find or focus the Roblox window. Is Roblox running?")
            self.set_phase("NO ROBLOX WINDOW", "#ff1744")
            config.STOP_REQUESTED = True
            config.STUCK_DETECTED = "NO ROBLOX WINDOW"
            return False

        if not roblox_answers():
            self.log("Roblox isn't responding right now - waiting up to a minute for it...")
            deadline = time.time() + 60.0
            while time.time() < deadline and not config.STOP_REQUESTED and not roblox_answers():
                time.sleep(1.0)

        def dock():
            self.dock_state.released = False
            return self._dock_now()

        client = None
        for attempt in range(1, 4):
            client = self.run_on_ui(dock)
            if client is not None or config.STOP_REQUESTED:
                break
            # The panel's window handle can be briefly invalid (seen in real logs), or
            # Roblox still settling after a resize - a second go usually just works.
            self.log(f"Couldn't place the Roblox window (attempt {attempt}/3) - trying again...")
            time.sleep(2.0)
        if client is None:
            self.log("ERROR: Couldn't place the Roblox window. Every position this bot clicks assumes a known "
                     "window size, so it would click the wrong places. The log file has the exact reason.")
            self.set_phase("WINDOW PIN FAILED", "#ff1744")
            config.STOP_REQUESTED = True
            config.STUCK_DETECTED = "WINDOW PIN FAILED"
            return False
        self._apply_saved_ui_scale(client)
        w, h = client
        if config.SCALE == 1.0:
            self.log(f"Roblox pinned to {w}x{h}.")
        else:
            self.log(f"Roblox pinned to {w}x{h} - every coordinate and template is scaled by {config.SCALE:.3f} to match.")
        return True

    def _apply_saved_ui_scale(self, client):
        saved = (self.user_settings.get("ui_scale_by_client") or {}).get(f"{client[0]}x{client[1]}")
        if isinstance(saved, (int, float)) and abs(float(saved) - config.UI_SCALE) > 0.001:
            config.set_ui_scale(float(saved))
            vision_cache_clear()
            if abs(float(saved) - 1.0) >= 0.02:
                self.log(f"Using this PC's remembered game UI size ({float(saved):.3f}x) - no need to measure it again.")

    def _measure_speed(self):
        try:
            factor, per_match = health.measure_machine_speed()
        except Exception as e:
            print(f"[speed] Couldn't measure this PC's speed: {e}")
            factor, per_match = 1.0, 0.0
        self._measured_slowness = factor
        print(f"[speed] One full-screen match takes {per_match * 1000:.0f} ms here - slowness factor {factor:.2f}.")
        self.apply_speed_mode(log=True)

    def apply_speed_mode(self, log=False):
        mode = self.user_settings.get("slow_pc_mode", "auto")
        measured = getattr(self, "_measured_slowness", 1.0)
        config.SLOWNESS = {"off": 1.0, "on": max(2.0, measured)}.get(mode, measured)
        try:
            # Matching normally spreads over every core at once, which is a stutter in the game on a
            # small laptop: there, half of them stay free for Roblox.
            import cv2
            if not hasattr(self, "_all_cv_threads"):
                self._all_cv_threads = cv2.getNumThreads()
            cv2.setNumThreads(max(1, self._all_cv_threads // 2) if config.low_power() else self._all_cv_threads)
        except Exception as e:
            print(f"[speed] Couldn't set how many cores matching uses: {e}")
        if log and config.SLOWNESS > 1.05:
            self.log(f"This PC is on the slower side, so clicks wait {config.SLOWNESS:.1f}x longer for Roblox "
                     f"to notice them. Change it in Settings › Runs › This PC.")

    def calibrate_ui_scale(self, screenshot):
        """Same as gui.BotGUI.calibrate_ui_scale - see there for the full reasoning."""
        if self._ui_scale_checked:
            return False
        measured = health.measure_ui_scale(screenshot, [config.PLAY_BTN, config.ITEMS_BTN, config.STORY_CARD])
        if measured is None:
            return False
        self._ui_scale_checked = True
        # Remembered per client size, so this PC only pays for the measuring sweep once -
        # on an old laptop it took most of a minute at every single run start.
        saved = self.user_settings.setdefault("ui_scale_by_client", {})
        key = f"{screenshot.shape[1]}x{screenshot.shape[0]}"
        if abs(measured - 1.0) < 0.02:
            changed = config.UI_SCALE != 1.0
            if changed:
                config.set_ui_scale(1.0)
                vision_cache_clear()
            saved[key] = 1.0
            settings.save(self.user_settings)
            return changed
        config.set_ui_scale(measured)
        vision_cache_clear()
        saved[key] = round(measured, 4)
        settings.save(self.user_settings)
        self.log(f"This machine draws the game UI {measured:.3f}x larger than the templates expect - "
                 f"adapting every template and coordinate to match.")
        self.log("That usually means Windows' text size (Settings > Accessibility > Text size) is above 100% "
                 "here. Setting it to 100% and restarting Roblox removes the guesswork, but the bot works either way.")
        return True

    def report_unrecognised_screen(self, screenshot, label_text, looking_for):
        """Same as gui.BotGUI.report_unrecognised_screen."""
        path = health.save_debug_screenshot(label_text, screenshot)
        self.log(f"Couldn't find {looking_for} on screen. Screen is {screenshot.shape[1]}x{screenshot.shape[0]}, "
                 f"scale {config.SCALE:.4f}.")
        if path:
            self.log(f"Saved what it actually saw to: {path}")
        self.log("Checking whether these templates would match at a different size...")
        for tpl, best_scale, best_conf, cur_conf in health.probe_scales(
                screenshot, [config.PLAY_BTN, config.ITEMS_BTN, config.STORY_CARD]):
            verdict = ""
            if best_conf >= 0.85 and abs(best_scale - config.SCALE) > 0.015:
                verdict = f"  <-- would MATCH at scale {best_scale:.3f}, not {config.SCALE:.3f}"
            elif best_conf < 0.6:
                verdict = "  <-- no size matches; template is stale or it isn't on screen"
            self.log(f"   {os.path.basename(tpl):<18} now {cur_conf:.3f} | best {best_conf:.3f} "
                     f"@ scale {best_scale:.3f}{verdict}")

    def _log_display_environment(self):
        for i, s in enumerate(QGuiApplication.screens()):
            g, dpr = s.geometry(), s.devicePixelRatio()
            self.log(f"Screen {i + 1} ({s.name()}): {round(g.width() * dpr)}x{round(g.height() * dpr)} "
                     f"at {round(dpr * 100)}% scaling{' (main)' if s == QGuiApplication.primaryScreen() else ''}")
        self.log(f"DPI awareness: {self.dpi_result}")
        if isinstance(self.dpi_result, str) and self.dpi_result.startswith("FAILED"):
            self.log("WARNING: DPI awareness could not be set. If a screen isn't at 100% scaling, matching "
                     "and clicks will both be wrong.")

    # ------------------------------------------------------------------ Discord bot (remote control)
    # Called on the bot's worker thread (modules/discord_bot.py runs each command via
    # asyncio.to_thread), so anything touching widgets goes through run_on_ui().

    def apply_bot_settings(self):
        s = self.user_settings
        if s.get("discord_bot_enabled") and s.get("discord_bot_token") and s.get("discord_owner_id"):
            self.discord_bot.start(s["discord_bot_token"], s["discord_owner_id"])
            self.log("Discord bot: connecting...")
        else:
            self.discord_bot.stop()

    def _to_lobby_any_way(self, next_mode=None, timeout=60.0):
        """
        Back to the lobby, whatever the game is showing. lobby.return_to_lobby() knows the
        result / party / summary screens; a run that ends mid-stage (Monster Clash Farm and
        Gem Farm repeat by themselves, so there's often no result screen at all) has none of
        those, and used to stop the queue with COULD NOT RETURN TO LOBBY. Then: leave the
        game and rejoin through Roblox's home screen, which always ends at the lobby.
        """
        if lobby.return_to_lobby(timeout=timeout, log=self.log, next_mode=next_mode):
            return True
        if config.STOP_REQUESTED:
            return False
        from modules import reconnect
        self.log("The usual way back to the lobby didn't work from this screen - leaving the game and "
                 "rejoining instead.")
        ok, msg = reconnect.leave_and_rejoin()
        self.log(f"Back to the lobby: {msg}")
        return ok

    def _bot_action(self, name, fn):
        """
        Runs a state-changing command (start/stop/restart/lobby/reset) - one at a time. Two
        overlapping (a /start while /lobby is still clicking its way out) would fight over
        the mouse and the game.
        """
        lock = self._bot_lock
        if not lock.acquire(blocking=False):
            return False, f"Busy with /{self._bot_busy_with or '?'} - try again when it's done (or /stop it)."
        self._bot_busy_with = name
        outside_engine = name in ("lobby", "reset")
        if outside_engine:
            # These click and press keys with no run going, so the window would look idle:
            # show it as busy, and make its Stop button (and /stop) abort them.
            self.run_on_ui(lambda: self._set_running_ui(True))
        try:
            return fn()
        except Exception as e:
            print(f"[DiscordBot] /{name} failed: {type(e).__name__}: {e}")
            return False, f"/{name} hit an error: {type(e).__name__}: {e}"
        finally:
            self._bot_busy_with = None
            lock.release()
            if outside_engine and not self.engine.running:
                config.STOP_REQUESTED = False
                self.run_on_ui(lambda: self._set_running_ui(False))

    def _wait_until_stopped(self, timeout=120.0):
        deadline = time.time() + timeout
        while self.engine.running and time.time() < deadline:
            time.sleep(0.5)
        return not self.engine.running

    def bot_update(self):
        return self._bot_action("update", self._bot_update)

    def _bot_update(self):
        """
        Discord /update: download the newest version while the run carries on, then stop
        the run, install and restart - and start the same run again afterwards. The
        restart itself is bot_update_restart(), called once the reply is sent.
        """
        from modules import self_update, update_check
        if not self_update.supported():
            return False, "Updating itself only works in the built app, not when running from source."
        if self._updating:
            return False, "An update is already being installed."
        info = update_check.check_for_update()
        if not info:
            return False, f"Already on the newest version (v{config.APP_VERSION})."
        if not info.get("download_url"):
            return False, f"v{info['version']} is out, but its release has no app zip to install."
        self._updating = True
        self.log(f"Discord: update to v{info['version']} requested - downloading...")
        ok, msg = self.stage_update(info)
        if not ok:
            return False, f"Couldn't download v{info['version']}: {msg}"
        resume = None
        if self.engine.running:
            page = getattr(self, "_last_run_page", None)
            resume = getattr(page, "key", None)
            self.log("Discord: stopping the run for the update.")
            self.run_on_ui(self.stop_bot)
            if not self._wait_until_stopped():
                self._updating = False
                return False, "Downloaded, but the run is still finishing a step - try /update again in a moment."
        self._pending_update_resume = resume
        return True, (f"v{info['version']} downloaded - installing now (this is v{config.APP_VERSION}). "
                      f"Back in about a minute" + (", carrying on with the same run." if resume else "."))

    def bot_update_restart(self):
        self.run_on_ui(lambda: self.restart_into_update(getattr(self, "_pending_update_resume", None)))

    def bot_status(self):
        running = bool(self.engine.running)
        fields = []
        if running or SESSION.started_at:
            if self.engine.mode_label:
                fields.append(("Mode", self.engine.mode_label))
            if running and self.engine.phase_text:
                fields.append(("Doing", self.engine.phase_text))
            if SESSION.started_at:
                fields.append(("Running for" if running else "Last run", format_duration(SESSION.elapsed)))
            fields.append(("Matches", SESSION.matches))
            if SESSION.victories or SESSION.defeats:
                fields.append(("Won / Lost", f"{SESSION.victories} / {SESSION.defeats}"))
            if SESSION.rifts:
                fields.append(("Rifts", SESSION.rifts))
            if SESSION.disconnects:
                fields.append(("Reconnects", SESSION.disconnects))
            if SESSION.restarts:
                fields.append(("Auto-restarts", SESSION.restarts))
        if running:
            summary = "The macro is running."
        else:
            summary = "Nothing is running."
            if config.STUCK_DETECTED:
                summary += f" Last stop: {config.STUCK_DETECTED}"
            if getattr(self, "_last_run_page", None) is not None:
                summary += f"\n/start would run: {self._last_run_page.summary()}"
        return {"running": running, "summary": summary, "fields": fields}

    def bot_screenshot(self):
        try:
            return health.jpg_bytes()
        except Exception as e:
            print(f"[DiscordBot] Screenshot failed: {e}")
            return None

    def bot_log(self, lines=25):
        return "\n".join(logger.recent_lines(int(lines)))

    def bot_logfile(self):
        """The log files + newest debug screenshots as one zip (bytes), for Discord /logfile."""
        from modules import crash_report
        try:
            return crash_report.bundle_for_sharing()
        except Exception as e:
            print(f"[DiscordBot] Couldn't bundle the logs: {type(e).__name__}: {e}")
            return None

    def bot_stop(self):
        # Never behind the lock: /stop must be able to interrupt a long /reset or /lobby.
        busy = self._bot_busy_with
        if busy in ("lobby", "reset"):
            self.log(f"Discord: stopping /{busy}.")
            config.STOP_REQUESTED = True
            deadline = time.time() + 60.0
            while self._bot_busy_with == busy and time.time() < deadline:
                time.sleep(0.5)
            return (True, f"/{busy} stopped.") if self._bot_busy_with != busy else \
                (False, f"Asked /{busy} to stop - it's finishing its current step.")
        return self._bot_stop()

    def _bot_stop(self):
        if not self.engine.running:
            return False, "Nothing is running."
        self.log("Discord: stop requested.")
        self.run_on_ui(self.stop_bot)
        if self._wait_until_stopped():
            return True, "The run has stopped." + (f"\n{SESSION.line()}" if SESSION.started_at else "")
        return False, "Stop requested - it's still finishing a step (check /status in a moment)."

    def bot_start(self):
        return self._bot_action("start", self._bot_start)

    def _bot_start(self, page=None):
        if self.engine.running:
            return False, "A run is already going - use /restart to start it over."
        page = page or getattr(self, "_last_run_page", None)
        self.log("Discord: start requested.")
        def start_it():
            self._bot_starting = True
            try:
                return self.start_bot(page=page)
            finally:
                self._bot_starting = False
        result = self.run_on_ui(start_it, timeout=15.0)
        if result is None:
            return False, "The window didn't respond."
        ok, msg = result
        if not ok:
            return result
        # A run that dies in its first seconds (no Roblox window, window couldn't be placed)
        # must not be reported as started.
        for _ in range(10):
            time.sleep(0.5)
            if not self.engine.running:
                reason = config.STUCK_DETECTED or "it stopped right away - see /log"
                return False, f"Started, but it stopped again: {reason}"
        return True, msg

    def bot_restart(self):
        return self._bot_action("restart", self._bot_restart)

    def _bot_restart(self):
        if self.engine.running:
            self.log("Discord: restart requested - stopping first.")
            self.run_on_ui(self.stop_bot)
            if not self._wait_until_stopped():
                return False, "It's still finishing a step after 2 minutes - try again in a moment."
            time.sleep(2.0)
        return self._bot_start()

    def bot_lobby(self):
        return self._bot_action("lobby", self._bot_lobby)

    def _bot_lobby(self):
        if self.engine.running:
            self.log("Discord: back to the lobby requested - stopping first.")
            self.run_on_ui(self.stop_bot)
            if not self._wait_until_stopped():
                return False, "It's still finishing a step after 2 minutes - try again in a moment."
        config.STOP_REQUESTED = False
        config.STUCK_DETECTED = None
        if not self.focus_and_pin():
            return False, "Couldn't find/focus the Roblox window - is Roblox running?"
        if lobby.at_lobby():
            return True, "Already at the lobby."
        ok = self._to_lobby_any_way(timeout=120.0)
        if ok:
            return True, "Back at the lobby."
        if config.STOP_REQUESTED:
            return False, "Stopped."
        return False, "Couldn't get back to the lobby within 2 minutes - see the screenshot."

    # Modes /mode can start: every page with a run of its own.
    BOT_MODES = [(key, {"others": "Others (" + " / ".join(text for _, text in OthersPage.shown_modes()) + ")",
                        "events": "Events (Winter)"}.get(key, label))
                 for key, label, _ in NAV if not config.mode_hidden(key)]

    def bot_mode(self, key, monster_clash_mode=None):
        return self._bot_action("mode", lambda: self._bot_mode(key, monster_clash_mode))

    def _bot_mode(self, key, monster_clash_mode):
        """
        Discord /mode: start a specific mode with whatever that page is set to in the app
        (map, act, recordings...). Stops the current run first. Monster Clash can also be
        switched between Farm and Rift hunt here.
        """
        page = self.pages.get(key)
        if page is None or config.mode_hidden(key):
            return False, f"Unknown mode '{key}'."
        if self.engine.running:
            self.log(f"Discord: switching to {key} - stopping the current run first.")
            self.run_on_ui(self.stop_bot)
            if not self._wait_until_stopped():
                return False, "The current run is still finishing a step after 2 minutes - try again in a moment."
            time.sleep(2.0)

        def show():
            self.nav.select(key, emit=True)
            if key == "monsterclash" and monster_clash_mode in config.MONSTER_CLASH_MODES:
                page.mode.set_value(monster_clash_mode, emit=True, animate=False)
            return True
        self.run_on_ui(show)
        self.log(f"Discord: starting {key}.")
        return self._bot_start(page=page)

    def bot_reset(self, start_after=True):
        return self._bot_action("reset", lambda: self._bot_reset(start_after))

    def _bot_reset(self, start_after):
        """
        Leave the game server and come back in through Roblox's home screen (Discord /reset):
        the cure for a game that's stuck in a way nothing inside it can fix. Restarts the run
        afterwards if one was going (and start_after).
        """
        from modules import reconnect
        was_running = bool(self.engine.running)
        if was_running:
            self.log("Discord: reset requested - stopping the run first.")
            self.run_on_ui(self.stop_bot)
            if not self._wait_until_stopped():
                return False, "It's still finishing a step after 2 minutes - try again in a moment."
        config.STOP_REQUESTED = False
        config.STUCK_DETECTED = None
        self.log("Discord: resetting - leaving the game and rejoining.")
        ok, msg = reconnect.full_reset(self.focus_and_pin)
        self.log(f"Reset: {msg}")
        if not ok:
            return False, msg
        if was_running and start_after:
            started, start_msg = self._bot_start()
            return started, f"{msg}\nRun restarted: {start_msg}" if started else f"{msg}\nBut the run didn't restart: {start_msg}"
        return True, msg

    # ------------------------------------------------------------------ run control

    def current_page(self):
        return self.page_stack.currentWidget()

    def toggle_run(self):
        busy = getattr(self, "_bot_busy_with", None)
        if busy in ("lobby", "reset"):
            # A Discord /reset or /lobby is driving the game - the Stop button stops it.
            self.log(f"Stopping the Discord /{busy}...")
            config.STOP_REQUESTED = True
            return
        queue = getattr(self, "_queue", None)
        if queue and queue.get("active") and not self.engine.running:
            queue["active"] = False
            self.log("Queue cancelled.")
            self._show_idle()
            self._update_pill()
            return
        if self._test_thread is not None and self._test_thread.is_alive():
            config.STOP_REQUESTED = True
            return
        if self.engine.running:
            self.stop_bot()
        else:
            self.start_bot()

    def start_bot(self, page=None):
        """Starts the open page's run (or `page`'s). Returns (started, message) - the
        Discord bot reports the message back; the Start button ignores it."""
        if self.engine.running:
            return False, "A run is already going."
        if getattr(self, "_bot_busy_with", None) in ("lobby", "reset") and \
                threading.current_thread() is threading.main_thread() and not getattr(self, "_bot_starting", False):
            return False, f"A Discord /{self._bot_busy_with} is still running."
        if self.recorder.is_recording:
            self.toast("Still recording", "Press F8 to finish the recording before starting.", "warning")
            return False, "A recording is in progress - finish it with F8 first."
        page = page or self.current_page()
        if page.key == "queue":
            self._last_run_page = page
            self.start_queue()
            return True, "Queue started."
        try:
            method, args, fields = page.run_spec()
        except ValueError as e:
            self.log(f"Can't start yet: {e}")
            self.toast("Not ready yet", str(e), "warning")
            self.refresh_ready(flash=True)
            return False, f"Not ready yet: {e}"
        if not notify.is_configured():
            fields = None
        self._time_limit_hit = False
        self._limit_text = ""
        self._last_run_outcome = None
        self.engine.match_limit = page.run_limit()
        self.engine.start(getattr(self.engine, method), args, notify_fields=fields)
        self.log(f"Started: {page.summary()} - {page.runs.describe() if page.runs else 'forever'}.")
        hourly, walk = self.rift_options()
        if hourly and page.key != "rift":
            self.log("The hourly rift is on: just before each hour it leaves to play the rift, then comes back."
                     if walk else "The hourly rift is on, but the walk to it isn't recorded, so rifts are skipped.")
        self._last_run_page = page
        self._set_running_ui(True)
        self.refresh_stats()
        return True, f"{page.summary()} - {page.runs.describe() if page.runs else 'forever'}."

    def stop_bot(self):
        if not self.engine.running:
            return
        self.engine.stop()
        self.start_btn.setText("Stopping…")
        self.start_btn.setEnabled(False)
        self._on_phase_display("Stopping", "Finishing what it was doing first.", "wait")

    # ------------------------------------------------------------------ pause

    def toggle_pause(self):
        if not self.engine.running or self.engine.user_stop_requested:
            return
        if self.engine.paused:
            if not self.engine.pause_reached:
                return                       # still winding down - Resume is offered once it's paused
            # Released or undocked while paused: back into its slot before the bot looks at it.
            if not self.dock_state.docked or self.dock_state.released:
                if not roblox_is_running():
                    self.toast("Roblox isn't open", "Open Roblox and join the game, then press Resume.", "warning")
                    return
                self.dock_again()
                if not self.dock_state.docked:
                    self.toast("Couldn't connect to Roblox", "Press Connect Roblox where the game goes, then press Resume.",
                               "warning")
                    return
            self.engine.resume()
            self.pause_btn.setEnabled(False)
            self.pause_btn.setText("Resuming…")
            return
        if self.engine.pause():
            self.pause_btn.setEnabled(False)
            self.pause_btn.setText("Pausing…")
            self._on_phase_display("Pausing", "Finishing what it was doing first.", "wait")

    def on_pause_state(self, paused):
        """Engine thread -> UI: the run is now paused (True) or carrying on again (False)."""
        self.bridge.pause_state.emit(bool(paused))

    def _on_pause_state(self, paused):
        if not self.engine.running:
            return
        self.pause_btn.setEnabled(True)
        self.pause_btn.setText("Resume" if paused else "Pause")
        self.pause_btn.set_kind("success" if paused else "ghost")
        self.pause_btn.icon_name = "play" if paused else "pause"
        self.pause_btn.update()
        if paused:
            self._on_phase_display("Paused", "The game is yours. Press Resume when you want the macro to carry on.", "idle")
        self._update_pill()

    def _set_running_ui(self, running):
        self.pause_btn.setVisible(running)
        self.pause_btn.setEnabled(True)
        self.pause_btn.setText("Pause")
        self.pause_btn.set_kind("ghost")
        self.pause_btn.icon_name = "pause"
        self.start_btn.setEnabled(True)
        self.start_btn.setText("Stop" if running else "Start")
        self.start_btn.set_kind("danger" if running else "success")
        self.start_btn.icon_name = "stop" if running else "play"
        self.start_btn.update()
        for key, page in self.pages.items():
            page.set_locked(running)
        if running:
            queue = getattr(self, "_queue", None) or {}
            step = queue.get("page") if queue.get("active") else None
            self.run_view.set_page(step or getattr(self, "_last_run_page", None) or self.current_page())
            self.run_view.set_progress(None)
            self.show_view(self.run_view)
        self.run_view.back.setVisible(not running)
        self._update_pill()

    def _on_run_ended(self):
        self._set_running_ui(False)
        queue = getattr(self, "_queue", None)
        if queue and queue.get("active"):
            stuck_reason = config.STUCK_DETECTED
            step_ok = (not self.engine.user_stop_requested and not stuck_reason
                       and not self._time_limit_hit)
            # "Skip a step that gets stuck" (Queue page) only covers a genuine stuck
            # failure - a deliberate Stop or a time limit still always ends/pauses the
            # queue, since those are the player's own decision, not a problem to route
            # around.
            skip_stuck = (stuck_reason and queue.get("skip_stuck")
                         and not self.engine.user_stop_requested and not self._time_limit_hit)
            if step_ok or skip_stuck:
                if skip_stuck:
                    sentence, _, _ = phases.describe(stuck_reason)
                    self.log(f"Queue step {queue['index'] + 1} got stuck ({sentence}) - skipping to the "
                             f"next step ('Skip a step that gets stuck' is on).")
                    config.STUCK_DETECTED = None
                queue["index"] += 1
                self._on_phase_display("Next queue step coming up",
                                       "Press Stop or F7 now to cancel the rest of the queue.", "work")
                QTimer.singleShot(3000, self._run_queue_step)
                self._update_pill()
                return
            queue["active"] = False
        reason = config.STUCK_DETECTED
        stats = SESSION.line()
        if self._time_limit_hit:
            self.toast(self._limit_text or "Limit reached", f"Stopped at the limit you set. {stats}", "info")
            self._last_run_outcome = "time"
        elif self.engine.user_stop_requested:
            self.toast("Stopped", stats, "info")
            self._last_run_outcome = "user"
            self._show_idle()
        elif reason:
            sentence, _, _ = phases.describe(reason)
            self.toast("The run stopped by itself", f"{sentence}. The reason is under What happened.", "error", 12000)
            self._last_run_outcome = "problem"
            self._beep()
        else:
            self.toast("Run finished", stats, "success")
            self._last_run_outcome = "finished"
            self._beep()
        self.refresh_stats()
        self.refresh_ready()

    def _beep(self):
        if self.user_settings.get("sound_on_stop", True):
            try:
                import winsound
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            except Exception:
                pass

    def test_preset(self, loc, var, name):
        if self.engine.running or (self._test_thread and self._test_thread.is_alive()):
            self.toast("Busy", "Stop the current run before testing a recording.", "warning")
            return
        from modules.stage_player import play_preset

        def run():
            config.STOP_REQUESTED = False
            config.STUCK_DETECTED = None
            try:
                self.set_phase("TESTING RECORDING", "#2e7d32")
                if self.focus_and_pin():
                    result = play_preset(loc, var, name)
                    self.log("Test finished - that's exactly what a run will do." if result is True
                             else "Test stopped.")
            except Exception as e:
                self.log(f"ERROR: The test crashed - {e}")
            finally:
                config.STOP_REQUESTED = False
                self.set_phase("IDLE", "#a8a8a8")
                self.bridge.call.emit(self._test_finished)

        self._test_thread = threading.Thread(target=run, daemon=True)
        self._test_thread.start()
        self.start_btn.setText("Stop test")
        self.start_btn.set_kind("danger")
        self.start_btn.icon_name = "stop"
        self.log(f"Testing '{name.replace('_', ' ')}' - press F7 or Stop test to cancel.")

    def _test_finished(self):
        self._test_thread = None
        self._set_running_ui(False)

    # ------------------------------------------------------------------ queue

    def add_to_queue(self, page):
        try:
            page.run_spec()  # refuse a step that couldn't start, now rather than mid-queue
        except ValueError as e:
            self.toast("Can't add that yet", str(e), "warning")
            return
        # A queue step can't be "Forever" - the step after it would then never play. Only
        # the whole QUEUE (the "Start again from the top" toggle on the Queue page) is
        # allowed to run forever; each step needs its own real number of runs first.
        if page.run_limit() == 0:
            self.toast("Pick a number of runs first",
                      "A queue step can't be set to Forever, or the steps after it would never play. "
                      "Choose 50, 999 or Custom under How many matches, then add it.", "warning")
            return
        item = {"mode": page.key, "state": page.full_state(), "runs": page.run_limit(),
                "runs_text": page.runs.describe() if page.runs else "forever", "summary": page.summary()}
        self.pages["queue"].add_item(item)
        count = len(self.pages["queue"].items)
        self.toast("Added to the queue", f"Step {count}: {item['summary']} - {item['runs_text']}. "
                                         f"Open Queue on the first screen to see or reorder it.", "success")
        self.log(f"Queue step {count} added: {item['summary']} - {item['runs_text']}.")
        self._save_timer.start()

    def start_queue(self):
        page = self.pages["queue"]
        try:
            page.run_spec()
        except ValueError as e:
            self.toast("Queue is empty", str(e), "warning")
            return
        self._queue = {"items": [dict(i) for i in page.items], "index": 0, "active": True,
                       "repeat": page.repeat.isChecked(), "skip_stuck": page.skip_stuck.isChecked(),
                       "started_any": False}
        self.log(f"Queue started: {page.summary()}.")
        self._run_queue_step()

    def _queue_done(self, title, body, kind="success"):
        if getattr(self, "_queue", None):
            self._queue["active"] = False
        self.toast(title, body, kind, 9000)
        self.log(f"{title}. {body}")
        self._beep()
        self._show_idle()
        self._update_pill()

    def _run_queue_step(self):
        queue = getattr(self, "_queue", None)
        if not queue or not queue.get("active") or self.engine.running:
            return
        if queue["index"] >= len(queue["items"]):
            if queue["repeat"]:
                queue["index"] = 0
            else:
                self._queue_done("Queue finished", f"All {len(queue['items'])} steps played.")
                return
        item = queue["items"][queue["index"]]
        # A private copy of the mode's page, set up exactly as the step was saved - the
        # visible sidebar page is never touched.
        step_page = PAGE_CLASSES[item["mode"]](self)
        step_page.full_restore(item.get("state") or {})
        try:
            method, args, fields = step_page.run_spec()
        except ValueError as e:
            self._queue_done("Queue stopped", f"Step {queue['index'] + 1} can't start: {e}", "error")
            return
        if method == "run_challenges":
            # A standalone Challenges run always waits out a cooldown to recheck
            # later (see engine.run_challenges()'s own docstring) - a queue step's
            # job is "make progress, then let the next step run", so a pass that
            # finds nothing playable at all ends the step immediately instead of
            # camping here for as long as CHALLENGE_LOOP_WAIT_SECONDS keeps resetting,
            # holding up everything queued after it.
            args = (*args, True)
        queue["page"] = step_page
        run = getattr(self.engine, method)
        needs_lobby = queue["started_any"]
        queue["started_any"] = True

        def step(*a):
            if needs_lobby:
                self.set_phase("RETURNING TO LOBBY", "#4fc3f7")
                self.log("Queue: heading back to the lobby for the next step...")
                if not self._to_lobby_any_way(next_mode=item["mode"]):
                    if not config.STOP_REQUESTED:
                        config.STUCK_DETECTED = "COULD NOT RETURN TO LOBBY"
                    self.engine._cleanup()
                    return
            run(*a)

        if not notify.is_configured():
            fields = None
        self.engine.match_limit = int(item.get("runs") or 0)
        self.log(f"Queue step {queue['index'] + 1}/{len(queue['items'])}: {item['summary']} - {item['runs_text']}.")
        self._time_limit_hit = False
        self.engine.start(step, args, notify_fields=fields)
        self._set_running_ui(True)
        self.refresh_stats()

    # ------------------------------------------------------------------ recording

    def toggle_recording(self, picker=None):
        """
        picker: which PresetPicker to record into. Every page but Boss Rush has
        exactly one (page.picker), which is why this used to be inferred from the
        page alone - Boss Rush has 8 (gate, boss, 6 walks), so each one's Record
        button now passes itself explicitly instead of relying on a page-level
        singleton that a multi-picker page has no single value for.
        """
        rec = self.recorder
        if rec.is_recording:
            rec.stop_recording()
            return
        if self.engine.running:
            self.toast("The macro is running", "Stop it before recording.", "warning")
            return
        page = self.current_page()
        picker = picker or page.picker
        if picker is None or picker.uses_auto() or not picker.recording_name():
            self.toast("Pick a recording first", "Switch to My recording and click New to make one.", "warning")
            return
        self._active_picker = picker
        picker.sync_recorder()
        rec.start_recording()
        if not self.dock_state.docked:
            self.log("Recording - note Roblox isn't docked, so spots are saved relative to wherever the game window is.")

    def _poll_recorder(self):
        rec = self.recorder
        recording = rec.is_recording
        if recording != self._was_recording:
            self._was_recording = recording
            picker = getattr(self, "_active_picker", None) or self.current_page().picker
            if picker is not None:
                picker.set_recording(recording)
            if recording:
                self._rec_bar = getattr(self, "_rec_bar", None) or RecordingBar(self.toggle_recording)
                self._rec_bar.adjustSize()
                self._rec_bar.update_status(0, 0)
                self._place_rec_bar()
                self._rec_bar.show()
                self.log("Recording started - place your units in Roblox. Press F8 when you're done.")
            else:
                if getattr(self, "_rec_bar", None) is not None:
                    self._rec_bar.hide()
                n = len(rec.actions)
                if getattr(rec, "last_save_skipped", False):
                    self.log("Nothing was recorded - your existing recording was kept as it was.")
                    self.toast("Nothing recorded", "No unit keys, clicks or walking were captured, "
                               "so your existing recording was kept.", "warning")
                else:
                    self.log(f"Recording saved: {n} action{'s' if n != 1 else ''}.")
                    self.toast("Recording saved", f"{n} actions. Open Edit to check every spot.", "success")
                if picker is not None:
                    picker.refresh_list(force=True)
                self._active_picker = None
                if self._reopen_editor:
                    args, self._reopen_editor = self._reopen_editor, None
                    QTimer.singleShot(300, lambda: self.open_editor(*args))
                self.refresh_ready()
            self._update_pill()
        elif recording and getattr(self, "_rec_bar", None) is not None:
            steps = sum(1 for a in rec.actions if a.get("type") == "click")
            self._rec_bar.update_status(time.time() - rec.start_time, steps)

    def _place_rec_bar(self):
        bar = self._rec_bar
        bar.adjustSize()
        if self.compact or not self.slot.isVisible():
            geo = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()
            bar.move(geo.center().x() - bar.width() // 2, geo.top() + 12)
        else:
            top = self.slot.mapToGlobal(QPoint(self.slot.width() // 2, 10))
            bar.move(top.x() - bar.width() // 2, top.y())

    # ------------------------------------------------------------------ dialogs

    def open_settings(self, tab="runs"):
        dialogs.SettingsSheet(self, tab).exec()
        self.refresh_ready()
        self.refresh_stats()

    def open_welcome(self):
        from .welcome import WelcomeDialog
        dlg = WelcomeDialog(self)
        first = not self.user_settings.get("welcome_done")
        dlg.exec()
        self.user_settings["welcome_done"] = True
        settings.save(self.user_settings)
        if first and not self.engine.running:
            self.show_view(self.nav)

    def open_editor(self, loc, var, name, picker=None):
        if self.engine.running:
            self.toast("The macro is running", "Stop it before editing a recording.", "warning")
            return
        from .editor import UnitPlacementEditor, screenshot_pixmap, RESULT_RECORD, RESULT_TEST
        pix = screenshot_pixmap() if self.dock_state.docked else QPixmap()
        if loc == config.EXPEDITION_PRESET_LOCATION:
            context = "Used by all four expeditions"
        elif loc in config.MAPS:
            context = f"{config.MAPS[loc]['label']} - {config.MAPS[loc]['acts'].get(var, {}).get('label', var)}"
        elif loc in config.RAIDS:
            context = f"{config.RAIDS[loc]['label']} - Act {var}"
        else:
            context = ""
        dlg = UnitPlacementEditor(self, loc, var, name, context, pix)
        result = dlg.exec()
        picker = picker or self.current_page().picker
        if picker is not None:
            picker.refresh_list(force=True)
        self.refresh_ready()
        if result == RESULT_RECORD:
            self._reopen_editor = (loc, var, name)
            self.toggle_recording(picker)
        elif result == RESULT_TEST:
            self.test_preset(loc, var, name)

    # ------------------------------------------------------------------ settings hooks

    def apply_notification_settings(self, webhook_url):
        self.user_settings["discord_webhook"] = (webhook_url or "").strip()
        notify.configure(self.user_settings["discord_webhook"], {
            "lifecycle": self.user_settings.get("notify_run_lifecycle", True),
            "problems": self.user_settings.get("notify_problems", True),
            "milestones": self.user_settings.get("notify_milestones", True),
            # Was "match" - didn't match the "every_match" category every send() call
            # and the _EMOJI table actually use, so this toggle never took effect at
            # all: _categories.get("every_match", True) always fell through to its own
            # default (True) since the key it was actually looking for was never set.
            "every_match": self.user_settings.get("notify_every_match", False),
        })
        self.refresh_ready()

    def apply_theme(self):
        theme.load_from_settings(self.user_settings)
        QApplication.instance().setStyleSheet(theme.stylesheet())
        self._style_logo()
        for w in QApplication.allWidgets():
            if isinstance(w, Button):
                w.set_kind(w.kind)
            w.update()
        settings.save(self.user_settings)

    # ------------------------------------------------------------------ pages, ready check, stats

    def _restore_ui_state(self):
        ui = self.user_settings.get("ui_state") or {}
        pages = dict(ui.get("pages") or {})
        others, events = pages.get("others"), pages.get("events")
        # Halloween was on the Others page until the Events page existed.
        if "events" not in pages and isinstance(others, dict) and others.get("mode") == "halloween":
            pages["events"] = others
            if ui.get("mode") == "others":
                ui = dict(ui, mode="events")
        # Sharkfang was on the Events page in 3.7 only - it's back on Others.
        if isinstance(events, dict) and events.get("mode") == "sharkfang":
            pages["others"] = dict(others if isinstance(others, dict) else {}, mode="sharkfang",
                                   rod=events.get("rod", False), fish=events.get("fish"))
            pages["events"] = dict(events, mode="halloween")
            if ui.get("mode") == "events":
                ui = dict(ui, mode="others")
        for key, data in pages.items():
            if key in self.pages and isinstance(data, dict):
                try:
                    self.pages[key].full_restore(data)
                except Exception as e:
                    print(f"[ui] Couldn't restore the {key} page: {e}")
        mode = ui.get("mode")
        if mode not in self.pages or config.mode_hidden(mode) or not config.GAMEMODES.get(mode, {"enabled": True}).get("enabled"):
            mode = "portals"
        self.nav.select(mode, emit=False, animate=False)
        self._show_page(mode)
        # Someone new starts by picking; everyone else is back where they left off, one press from Start.
        new = not self.user_settings.get("welcome_done") and not ui
        self.show_view(self.nav if new else self.setup_view)

    def _save_ui_state(self):
        self.user_settings["ui_state"] = {
            "mode": self.nav._current,
            "pages": {k: p.full_state() for k, p in self.pages.items()},
        }
        settings.save(self.user_settings)

    def _on_nav(self, key):
        self._show_page(key)
        if not self.engine.running:
            self._phase_code = "IDLE"
            self.show_view(self.setup_view)
        self._save_timer.start()

    def _show_page(self, key):
        page = self.pages[key]
        self.page_stack.set_current(page)
        page.on_shown()
        self._show_header(page)
        self.setup_scroll.verticalScrollBar().setValue(0)
        self.refresh_ready()

    def _on_page_changed(self):
        if self.sender() is self.current_page():
            self._show_header(self.current_page())
            self.refresh_ready()
        self._save_timer.start()

    def _blocking(self):
        page = self.current_page()
        return [(t, d) for t, s, d in (page.checks() if page else []) if s == "bad"]

    def refresh_ready(self, flash=False):
        """What still needs doing before Start, each with a button that sorts it when there is one."""
        rows = []
        page = self.current_page()
        if not self.dock_state.docked and not (not self.preview and roblox_is_running()):
            rows.append(("Roblox", "warn", "Open Roblox and join the game first.", None, None))
        if page is not None and page.needs_auto_start and not self.user_settings.get("game_settings_confirmed"):
            rows.append(("Auto Start", "warn", "In the game's settings, turn on Auto Start and Auto Retry.",
                         "They're on", self._confirm_game_settings))
        for text, st, detail in (page.checks() if page is not None else []):
            if st in ("bad", "warn"):
                rows.append((text, st, f"{text}: {detail}.", None, None))
        hourly, walk = self.rift_options()
        if hourly and not walk and page is not None and page.key != "rift":
            rows.append(("Hourly rift", "warn", "The hourly rift is on, but the walk to it isn't recorded.",
                         "Open Rift", lambda: self.nav.select("rift", emit=True)))

        seen = set()
        for key, st, sentence, button, action in rows:
            row = self.ready_rows.get(key)
            if row is None:
                row = self.ready_rows[key] = FixRow(button, action)
                self.ready_card.body.addWidget(row)
            row.set_state(st, sentence)
            row.show()
            seen.add(key)
        for key, row in self.ready_rows.items():
            if key not in seen:
                row.hide()
        self.ready_card.setVisible(bool(rows))
        if flash:
            self.ready_card.setStyleSheet(f"QFrame#cardSunken {{ border: 1.5px solid {theme.DANGER}; }}")
            self.setup_scroll.verticalScrollBar().setValue(0)
            QTimer.singleShot(1400, lambda: self.ready_card.setStyleSheet(""))

        self._show_start_hint()
        if not self.engine.running and self._phase_code in ("IDLE",):
            self._show_idle()
        self._update_pill()

    def _confirm_game_settings(self):
        self.user_settings["game_settings_confirmed"] = True
        settings.save(self.user_settings)
        self.refresh_ready()

    def _show_start_hint(self):
        page = self.current_page()
        blocked = bool(self._blocking())
        self.start_hint.setText("Finish the step above first." if blocked else
                                "Press Start to play the steps in order." if page is not None and page.key == "queue" else
                                "Go to the game's lobby, then press Start.")
        if self.views.current() is self.setup_view:
            self.guide.set_step(1 if blocked else 2)

    def _show_idle(self):
        """Nothing is going on: off the Running screen, back to the setup."""
        self.now_bar.set_active(False)
        self.now_dot.set_state(theme.TEXT_DIM, False)
        self._show_start_hint()
        if self.views.current() is self.run_view:
            self.show_view(self.setup_view)

    def _update_pill(self):
        if self.recorder.is_recording:
            self.pill.set_state("Recording", theme.DANGER_TEXT, True)
        elif self.engine.running:
            if self.engine.paused:
                self.pill.set_state("Paused", theme.WARNING, False)
            elif self.engine.restart_pending:
                self.pill.set_state("Restarting", theme.WARNING, True)
            else:
                queue = getattr(self, "_queue", None)
                if queue and queue.get("active"):
                    self.pill.set_state(f"Queue {queue['index'] + 1}/{len(queue['items'])}", theme.SUCCESS_TEXT, True)
                else:
                    self.pill.set_state("Running", theme.SUCCESS_TEXT, True)
        elif self._test_thread is not None:
            self.pill.set_state("Testing", theme.SUCCESS_TEXT, True)
        else:
            self.pill.set_state("Idle", theme.TEXT_DIM, False)

    def refresh_stats(self):
        s = SESSION
        started = s.started_at is not None
        self.strip_stack.set_current(self._numbers if started else self.guide)
        self.run_view.set_results(s.victories if started else 0, s.defeats if started else 0)
        if not started:
            return
        since = f"since {time.strftime('%H:%M', time.localtime(s.started_at))}"
        if s.restarts:
            since += f", restarted {s.restarts}x"
        self.stats["time"].set_value(format_duration(s.elapsed), since)
        self.stats["matches"].set_value(s.matches, f"about {format_duration(s.avg_match)} each" if s.avg_match else "")
        extra = f"reconnected {s.disconnects}x" if s.disconnects else ""
        self.stats["wl"].set_value(f"{s.victories} / {s.defeats}", extra)
        total = s.victories + s.defeats
        if total:
            rate = round(100 * s.victories / total)
            color = theme.SUCCESS_TEXT if rate >= 80 else theme.WARNING if rate >= 50 else theme.DANGER_TEXT
            sub = f"{s.rewards_picked} rewards picked" if s.rewards_picked else ""
            self.stats["rate"].set_value(f"{rate}%", sub, color)
        else:
            self.stats["rate"].set_value("-", "")
        self.run_view.set_progress(self._progress() if self.engine.running else None)

    def _progress(self):
        """How far the run is: the mode's own count (waves), or matches out of the number picked."""
        found = progress.get()
        if found:
            return found
        limit = int(self.engine.match_limit or 0)
        return ("Match", min(SESSION.victories + SESSION.defeats, limit), limit) if limit else None

    def _every_second(self):
        if self.engine.running:
            self.refresh_stats()
            hours = float(self.user_settings.get("stop_after_hours") or 0)
            max_matches = int(self.user_settings.get("stop_after_matches") or 0)
            finished = SESSION.victories + SESSION.defeats
            if hours > 0 and SESSION.elapsed >= hours * 3600 and not self.engine.user_stop_requested:
                self._time_limit_hit = True
                self._limit_text = "Time limit reached"
                self.log(f"Time limit reached ({hours:g} h) - stopping.")
                self.stop_bot()
            elif max_matches > 0 and finished >= max_matches and not self.engine.user_stop_requested:
                self._time_limit_hit = True
                self._limit_text = "Match limit reached"
                self.log(f"Played {finished} matches - the limit you set. Stopping.")
                self.stop_bot()
            self._update_pill()
        elif not self.recorder.is_recording and self.isVisible():
            picker = self.current_page().picker
            if picker is not None and int(time.time()) % 3 == 0:
                picker.refresh_list()
                self.refresh_ready()

    # ------------------------------------------------------------------ phase & activity

    def _on_phase(self, code, color):
        self._phase_code = code
        sentence, detail, tone = phases.describe(code, color)
        if code == "IDLE":
            self._show_idle()
            return
        if not detail and self.engine.running:
            detail = (getattr(self, "_last_run_page", None) or self.current_page()).summary()
        self._on_phase_display(sentence, detail, tone)

    def _on_phase_display(self, sentence, detail, tone):
        color = phases.TONE_COLORS.get(tone, theme.TEXT_MUTED)
        self.now_title.setText(sentence)
        self.now_title.setStyleSheet(f"color: {theme.TEXT if tone in ('idle', 'work', 'play') else color};")
        self.now_detail.setText(detail)
        moving = tone in ("work", "play", "wait")
        self.now_dot.set_state(color, moving)
        self.now_bar.set_active(moving)
        # Something is happening (a run, a test, a Discord command) or just ended: that's the screen to be on.
        if tone != "idle" and self.views.current() is not self.run_view:
            self.run_view.set_page(self.current_page())
            self.run_view.back.setVisible(not self.engine.running)
            self.show_view(self.run_view)

    def _on_log(self, message, from_engine):
        stamp = time.strftime("%H:%M:%S")
        self.log_view.appendPlainText(f"{stamp}  {message}")
        if not from_engine:
            return
        text = message.strip()
        if not text or message.startswith("   ") or text.startswith(("Session summary", "Matches played", "Won / Lost",
                                                                        "Win rate", "Average match", "Portal rewards")):
            return
        low = text.lower()
        if text.startswith("ERROR") or "stopped -" in low or "crash" in low:
            color = theme.DANGER_TEXT
        elif text.startswith("WARNING") or "never stop" in low or "restart" in low:
            color = theme.WARNING
        elif any(w in low for w in ("victory", "won", "reward", "docked", "saved", "finished", "started")):
            color = theme.SUCCESS_TEXT
        else:
            color = theme.TEXT_MUTED
        item = QListWidgetItem(f"{stamp[:5]}   {text}")
        item.setToolTip(text)
        dot = QPixmap(10, 10)
        dot.fill(Qt.transparent)
        from PySide6.QtGui import QPainter
        p = QPainter(dot)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(1, 1, 8, 8)
        p.end()
        item.setIcon(QIcon(dot))
        item.setForeground(QColor(theme.TEXT_SOFT if color == theme.TEXT_MUTED else color))
        self.activity.insertItem(0, item)
        while self.activity.count() > ACTIVITY_MAX:
            self.activity.takeItem(self.activity.count() - 1)
        if self.feed_stack.currentWidget() is self.activity_empty:
            self.feed_stack.setCurrentWidget(self.activity)

    def _toggle_log(self):
        showing_log = self.feed_stack.currentWidget() is self.log_view
        if showing_log:
            self.feed_stack.setCurrentWidget(self.activity if self.activity.count() else self.activity_empty)
            self.log_toggle.setText("Details")
        else:
            self.feed_stack.setCurrentWidget(self.log_view)
            self.log_view.verticalScrollBar().setValue(self.log_view.verticalScrollBar().maximum())
            self.log_toggle.setText("Simple view")
        self.log_toggle.update()

    # ------------------------------------------------------------------ troubleshooting

    def fix_camera(self):
        """Debug tool: replays the same camera anchor a real run starts with, without
        needing a whole mode set up or a match running."""
        if self.engine.running or (self._test_thread and self._test_thread.is_alive()):
            self.toast("Busy", "Stop the current run before using this.", "warning")
            return

        def run():
            from input_controller import anchor_camera
            try:
                if not self.focus_and_pin():
                    self.bridge.call.emit(lambda: self.toast("Couldn't find Roblox", "Connect Roblox first.", "warning"))
                    return
                anchor_camera()
                self.bridge.call.emit(lambda: self.toast(
                    "Camera fixed", "That's the view a real run lines up before placing units.", "success"))
            except Exception as e:
                msg = str(e)
                self.bridge.call.emit(lambda: self.toast("Camera fix failed", msg, "error"))

        self.toast("Fixing the camera…", "Don't touch the mouse for a moment.", "info", 4000)
        threading.Thread(target=run, daemon=True).start()

    def _pick_screen_position(self, on_picked, prompt="Hover the spot in Roblox, then press Space. Esc cancels."):
        """
        Hover a spot in the docked game, press Space, get its reference-space (x, y) -
        the same numbers config.py and every preset use. on_picked(x, y) is called on
        the Qt thread once picked; on_picked(None) if cancelled or Roblox isn't docked.

        Used by the Coordinate finder debug tool, where you often want a point you
        deliberately do NOT click through (something on a live match's HUD, say).
        The Autoclicker and fishing-spot Locate buttons use _pick_screen_click()
        instead (below) - a real click doubles as "use this spot", which is what
        those two actually want.
        """
        if self.engine.running or (self._test_thread and self._test_thread.is_alive()):
            self.toast("Busy", "Stop the current run before using this.", "warning")
            on_picked(None)
            return
        if not self.dock_state.docked:
            self.toast("Connect Roblox first", "A coordinate only works once the game is connected.",
                      "warning")
            on_picked(None)
            return

        from pynput import keyboard
        from input_controller import cursor_position
        result = {}
        done = threading.Event()

        def on_press(key):
            if key == keyboard.Key.space:
                result["pos"] = cursor_position()
                done.set()
                return False
            if key == keyboard.Key.esc:
                done.set()
                return False

        listener = keyboard.Listener(on_press=on_press)
        listener.start()
        self.toast("Locate", prompt, "info", 8000)

        def run():
            done.wait(30.0)
            listener.stop()
            if "pos" not in result:
                self.bridge.call.emit(lambda: (self.toast("Cancelled", "No point was picked.", "info"), on_picked(None)))
                return
            sx, sy = result["pos"]
            x, y = config.to_reference(sx - config.CLIENT_ORIGIN[0], sy - config.CLIENT_ORIGIN[1])
            self.log(f"[Locate] {x}, {y}")
            self.bridge.call.emit(lambda: on_picked((x, y)))

        threading.Thread(target=run, daemon=True).start()

    def _pick_screen_click(self, on_picked, prompt="Click the spot in Roblox. Esc cancels."):
        """
        Click a spot in the docked game to capture its reference-space (x, y) -
        used by the Autoclicker and fishing-spot Locate buttons, where the point
        being picked is one the bot is going to click anyway, so a real click there
        to pick it is harmless (unlike _pick_screen_position's hover+Space, which
        exists specifically to avoid clicking through). on_picked((x, y)) is called
        on the Qt thread once picked; on_picked(None) if cancelled, busy, or Roblox
        isn't docked.
        """
        if self.engine.running or (self._test_thread and self._test_thread.is_alive()):
            self.toast("Busy", "Stop the current run before using this.", "warning")
            on_picked(None)
            return
        if not self.dock_state.docked:
            self.toast("Connect Roblox first", "A position only works once the game is connected.",
                      "warning")
            on_picked(None)
            return

        from pynput import mouse, keyboard
        result = {}
        done = threading.Event()

        def on_click(x, y, button, pressed):
            if button == mouse.Button.left and pressed:
                result["pos"] = (x, y)
                done.set()
                return False

        def on_key(key):
            if key == keyboard.Key.esc:
                done.set()
                return False

        mouse_listener = mouse.Listener(on_click=on_click)
        key_listener = keyboard.Listener(on_press=on_key)
        mouse_listener.start()
        key_listener.start()
        self.toast("Locate", prompt, "info", 8000)

        def run():
            done.wait(30.0)
            mouse_listener.stop()
            key_listener.stop()
            if "pos" not in result:
                self.bridge.call.emit(lambda: (self.toast("Cancelled", "No point was picked.", "info"), on_picked(None)))
                return
            sx, sy = result["pos"]
            x, y = config.to_reference(sx - config.CLIENT_ORIGIN[0], sy - config.CLIENT_ORIGIN[1])
            self.log(f"[Locate] {x}, {y}")
            self.bridge.call.emit(lambda: on_picked((x, y)))

        threading.Thread(target=run, daemon=True).start()

    def _pick_keybind(self, on_picked, exclude=()):
        """
        Captures the next single key press anywhere, for rebinding a global hotkey
        (Settings > Window > Keybinds). on_picked(key_string) is called on the Qt
        thread; on_picked(None) if cancelled (Esc), reserved (Esc/Space - the picker
        flows above already use those), or already assigned to another action
        (`exclude`, the other current bindings).
        """
        from pynput import keyboard
        from modules.keybinds import key_to_string, RESERVED
        result = {}
        done = threading.Event()

        def on_press(key):
            if key == keyboard.Key.esc:
                done.set()
                return False
            result["key"] = key_to_string(key)
            done.set()
            return False

        listener = keyboard.Listener(on_press=on_press)
        listener.start()
        self.toast("Press a key", "Press the new key now. Esc cancels.", "info", 8000)

        def run():
            done.wait(15.0)
            listener.stop()
            value = result.get("key")
            if not value:
                self.bridge.call.emit(lambda: on_picked(None))
                return
            if value in RESERVED:
                self.bridge.call.emit(lambda: (
                    self.toast("Can't use that key", "Esc and Space are reserved for these picker prompts.", "warning"),
                    on_picked(None)))
                return
            if value in exclude:
                self.bridge.call.emit(lambda: (
                    self.toast("Already in use", f"'{value.upper()}' is bound to another action.", "warning"),
                    on_picked(None)))
                return
            self.bridge.call.emit(lambda: on_picked(value))

        threading.Thread(target=run, daemon=True).start()

    def toggle_autoclicker(self):
        if not config.AUTOCLICKER_POS:
            self.toast("No position set", "Locate a click position first - Settings > Window > Autoclicker.",
                      "warning")
            return
        config.AUTOCLICKER_ENABLED = not config.AUTOCLICKER_ENABLED
        state = "ON" if config.AUTOCLICKER_ENABLED else "OFF"
        self.log(f"Autoclicker: {state}.")
        self.toast("Autoclicker", f"Now {state}.", "success" if config.AUTOCLICKER_ENABLED else "info")

    def find_coordinate(self):
        """Debug tool: hover a spot in the docked game, press Space, get its
        reference-space (x, y) - the same numbers config.py and every preset use."""
        self._pick_screen_position(
            lambda pos: self.toast("Coordinate", f"{pos[0]}, {pos[1]}  -  also written to the log.", "success")
            if pos else None)

    def debug_screenshot(self):
        """Debug tool: saves exactly what the bot currently sees, on demand."""
        try:
            from vision import capture_screen
            shot = capture_screen()
            path = health.save_debug_screenshot("manual", shot)
            self.log(f"Debug screenshot saved: {path}")
            self.toast("Screenshot saved", path or "Saved to the debug folder.", "success")
        except Exception as e:
            self.toast("Couldn't capture", str(e), "error")

    def bring_over_data(self):
        """
        Settings › Bring over data from another folder: copies an older install's recordings,
        walks, challenge links and settings into this one (modules/migrate.py), then reloads
        the settings in place. True if something was brought over.
        """
        from PySide6.QtWidgets import QFileDialog
        from modules import migrate
        if self.engine.running:
            self.toast("The macro is running", "Stop it before bringing data over.", "warning")
            return False
        start = (migrate.find_previous_installs() or [{"path": os.path.dirname(settings.base_dir())}])[0]["path"]
        folder = QFileDialog.getExistingDirectory(self, "Pick your old Lucki's Macro folder", start)
        if not folder:
            return False
        if os.path.normcase(os.path.abspath(folder)) == os.path.normcase(os.path.abspath(settings.base_dir())):
            dialogs.message(self, "Bring over data", "That's this copy's own folder - pick the OLD one.")
            return False
        if not migrate._has_data(folder):
            dialogs.message(self, "Bring over data", "That folder has no Lucki's Macro data in it (no settings.json "
                                                    "or presets folder). Pick the folder the old exe is in.")
            return False
        replace = dialogs.confirm(self, "Recordings you already have here",
                                  "If a recording exists in both folders, use the OLD folder's copy?\n\n"
                                  "No keeps the ones here and only adds what's missing.", "Use the old ones")
        try:
            result = migrate.copy_data_from(folder, replace_recordings=replace, replace_settings=True)
        except OSError as e:
            dialogs.message(self, "Bring over data", f"Couldn't copy the files: {e}")
            return False
        # The copied settings.json replaces what's in memory (same dict object, so every page
        # and dialog holding it sees the new values), then everything that reads it re-applies.
        fresh = settings.load()
        self.user_settings.clear()
        self.user_settings.update(fresh)
        self.apply_notification_settings(self.user_settings.get("discord_webhook", ""))
        self.apply_bot_settings()
        self._restore_ui_state()
        for page in self.pages.values():
            page.on_shown()
        msg = (f"{result['recordings']} recording(s) brought over"
               + (f", {result['skipped']} kept as they were" if result["skipped"] else "")
               + (", settings" if result["settings"] else "") + (", challenge links" if result["links"] else "") + ".")
        self.log(f"Brought data over from {folder}: {msg}")
        self.toast("Data brought over", msg, "success", 8000)
        return True

    def restore_my_data(self):
        result = dialogs.restore_backup(self)
        if result is None:
            return
        written, kept = result
        self.log(f"Restore: {written} file(s) restored" + (f", {kept} of yours kept." if kept else "."))
        self.toast("Restored", f"{written} file(s) restored" + (f", kept {kept} of yours." if kept else "."),
                   "success", 7000)
        for page in self.pages.values():
            page.on_shown()

    def backup_my_data(self):
        """
        Zips presets/, movement_presets/, challenge_links.json and settings.json
        (webhook stripped, same trick as make_report()'s safe dict) to the Desktop -
        a one-click safety net before updating, reinstalling Windows, or trying
        something risky. Separate from make_report(): that one is for troubleshooting
        (logs + debug shots, no config), this one is for restoring your setup
        (config, no logs/debug).

        Matters most right now because updating is still a manual "download the new
        zip and extract it" - see modules.update_check's own docstring. The new zip
        never contains these files, so extracting it OVER the existing folder leaves
        them untouched; this backup only matters if someone deletes the old folder
        first instead. Once there's a real auto-updater this becomes optional rather
        than the only safety net.
        """
        import json
        import subprocess
        import zipfile
        base = settings.base_dir()
        desktop = os.path.join(os.path.expanduser("~"), "Desktop")
        if not os.path.isdir(desktop):
            desktop = base
        dest = os.path.join(desktop, f"Lucki's Macro backup {time.strftime('%Y-%m-%d %H-%M')}.zip")
        # Secrets stay out (settings.SECRET_KEYS: the webhook and the Discord bot's token).
        safe = settings.without_secrets(self.user_settings)
        try:
            with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("settings_without_webhook.json", json.dumps(safe, indent=2))
                for folder in ("presets", "movement_presets"):
                    src = os.path.join(base, folder)
                    if not os.path.isdir(src):
                        continue
                    for root, _dirs, files in os.walk(src):
                        for name in files:
                            path = os.path.join(root, name)
                            z.write(path, os.path.join(folder, os.path.relpath(path, src)))
                links = os.path.join(base, "challenge_links.json")
                if os.path.isfile(links):
                    z.write(links, "challenge_links.json")
        except Exception as e:
            self.toast("Couldn't make the backup", str(e), "error")
            return None
        self.log(f"Backup saved: {dest}")
        self.toast("Backup ready", "Your recordings and settings are saved to your Desktop. Your Discord link "
                  "isn't included - if you use one, you'll need to paste it in again after restoring.",
                  "success", 9000)
        try:
            subprocess.Popen(["explorer", "/select,", dest])
        except Exception:
            pass
        return dest

    def make_report(self):
        """
        Zips what's needed to work out a problem - logs, the newest debug screenshots,
        screen/scale info and settings - onto the Desktop. The Discord webhook is left
        out: the report is meant to be sent to someone.
        """
        import glob
        import json
        import subprocess
        import zipfile
        base = settings.base_dir()
        desktop = os.path.join(os.path.expanduser("~"), "Desktop")
        if not os.path.isdir(desktop):
            desktop = base
        dest = os.path.join(desktop, f"Lucki's Macro report {time.strftime('%Y-%m-%d %H-%M')}.zip")
        # No secrets in something meant to be sent to someone (settings.SECRET_KEYS: the
        # webhook and the Discord bot's token - whoever has that controls this PC).
        safe = settings.without_secrets(self.user_settings)
        lines = [f"Created {time.strftime('%Y-%m-%d %H:%M:%S')}",
                 f"DPI awareness: {self.dpi_result}",
                 f"Game size: {self.dock_state.game_size}, docked: {self.dock_state.docked}, compact: {self.compact}",
                 f"SCALE {config.SCALE:.4f}, UI_SCALE {config.UI_SCALE:.4f}, SLOWNESS {config.SLOWNESS:.2f}"]
        for i, s in enumerate(QGuiApplication.screens()):
            g, dpr = s.geometry(), s.devicePixelRatio()
            lines.append(f"Screen {i + 1}: {round(g.width() * dpr)}x{round(g.height() * dpr)} at {round(dpr * 100)}%")
        preset_dir = os.path.join(base, "presets")
        lines.append("Recordings: " + (", ".join(sorted(os.listdir(preset_dir))) if os.path.isdir(preset_dir) else "none"))
        try:
            with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("about.txt", "\n".join(lines))
                z.writestr("settings_without_webhook.json", json.dumps(safe, indent=2))
                for path in glob.glob(os.path.join(base, "logs", "*.log*")):
                    z.write(path, os.path.join("logs", os.path.basename(path)))
                shots = sorted(glob.glob(os.path.join(base, "debug", "*")), key=os.path.getmtime)[-12:]
                for path in shots:
                    z.write(path, os.path.join("debug", os.path.basename(path)))
        except Exception as e:
            self.toast("Couldn't make the report", str(e), "error")
            return None
        self.log(f"Troubleshooting report saved: {dest}")
        self.toast("Report ready", "Saved to your Desktop - send that zip file. It doesn't include your Discord link.",
                   "success", 9000)
        try:
            subprocess.Popen(["explorer", "/select,", dest])
        except Exception:
            pass
        return dest

    # ------------------------------------------------------------------ toasts

    def toast(self, title, body, kind="success", timeout_ms=6000):
        if self.preview:
            return
        def alive(w):
            # A toast deletes itself when it fades out; asking a deleted one anything
            # raises instead of returning False (this crashed the run-ended handler).
            try:
                return w.isVisible()
            except RuntimeError:
                return False

        self._toasts = [t for t in self._toasts if alive(t)]
        t = Toast(title, body, kind, timeout_ms)
        if self.compact or not self.slot.isVisible():
            geo = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()
            anchor = QPoint(geo.right() - SIDEBAR_WIDTH - 20, geo.top() + 16)
        else:
            anchor = self.slot.mapToGlobal(QPoint(self.slot.width() - 12, 12))
        y = anchor.y()
        for other in self._toasts:
            if alive(other):
                y += other.height() - 8
        t.show_at(QPoint(anchor.x(), y))
        self._toasts.append(t)

    # ------------------------------------------------------------------ closing

    def closeEvent(self, event):
        self._window_watch.stop()
        self.engine.user_stop_requested = True
        config.STOP_REQUESTED = True
        self._save_ui_state()
        if self.engine.bot_thread is not None and self.engine.bot_thread.is_alive():
            self.engine.bot_thread.join(timeout=3.0)
        try:
            self.discord_bot.stop()
        except Exception:
            pass
        # Closing the window mid-run is a normal way to end it, not a crash.
        from modules import crash_report
        crash_report.run_ended()
        if self._test_thread is not None and self._test_thread.is_alive():
            self._test_thread.join(timeout=2.0)
        if not self.preview:
            try:
                docking.undock(self._hwnd(), self.dock_state)
            except Exception:
                pass
            try:
                self.recorder.mouse_listener.stop()
                self.recorder.keyboard_listener.stop()
            except Exception:
                pass
        for t in list(self._toasts):
            try:
                t.close()
            except RuntimeError:
                pass
        if getattr(self, "_rec_bar", None) is not None:
            self._rec_bar.close()
        event.accept()
        QApplication.instance().quit()
