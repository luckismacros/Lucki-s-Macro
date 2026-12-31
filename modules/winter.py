"""
Winter Event (Events page) - a limited event.

Lobby > Events > Winter Event > Event Gamemode > Select Stage > Start, Auto Play on, Start Game.
The match is restarted (gear > yellow restart icon > Restart) a few waves after the picked one
(RESET_AT), so that wave's rewards are in. A match already running on arrival is restarted once first.

Without a wave (the default: the game itself can end the match at a wave the player sets) nothing is
restarted: Auto Play on, Start Game and Repeat Stage pressed when the game doesn't do it by itself.

The wave is READ: the number right of the blue compass in the counters at the top, with the game's own
digits (assets/digits_wave/, cut from 1600x900 frames).
"""
import os
import time

import cv2
import numpy as np

import config
from vision import capture_screen, find_template
from modules import health, progress
from modules.autoplay import ensure_autoplay_enabled
from modules.gamemode_select import _run_steps
from modules.match_start import click_start_party
from modules.monster_clash import _click_through
from modules.polling import click_stage_button, poll_until, target
from modules.reconnect import handle_disconnect_if_present, leave_and_rejoin, restore_window
from modules.rift import restart_match
from modules.sho import _REPEATS, _any_up, _find_any
from modules.stage_player import click_start_game, wait_for_start_game
from modules.stats import SESSION

TAG = "Winter"
RESET_AT = {25: 28, 50: 53, 75: 78, 100: 102}     # the picked wave: where the match is restarted
WAVES = tuple(RESET_AT)
READS_NEEDED = 2                # looks in a row at the reset wave or later
JUMP_READS_NEEDED = 6           # the same when the number leapt there: more likely a misread
MAX_JUMP = 6
DOWN_LOOKS = 3                  # looks in a row below the highest wave = the game started over
STALE_WAIT = 30.0               # the old wave may stay up this long after a restart
RESTART_TRIES = 3
RESTART_COOLDOWN = 10.0
UNREADABLE_AFTER = 120.0
MIN_MATCH = 15.0
START_PRESS_EVERY = 5.0
AFTER_MATCH_WAIT = 45.0
UNKNOWN_SCREEN_WAIT = 10.0

# Reference px: where the counters are, and how far right of the compass the number can reach.
HUD = (380, 8, 1220, 62)
COMPASS_MIN = 0.72
NUMBER_REACH = 46
DIGIT_MIN = 0.80
DIGIT_GAP = 4                   # px between two digits of one number; more is another text

DIGITS_DIR = "assets/digits_wave"
_digits = {}
_compass = [None]


def _find(template, shot=None):
    shot = shot if shot is not None else capture_screen()
    return find_template(shot, template, config.MATCH_THRESHOLD)


def _load():
    if not _digits:
        for ch in "0123456789":
            img = cv2.imread(os.path.join(DIGITS_DIR, f"{ch}.png"), cv2.IMREAD_GRAYSCALE)
            if img is not None:
                _digits[ch] = img.astype(np.float32)
        _compass[0] = cv2.imread(config.WINTER_COMPASS)
    return _digits


def read_wave(shot):
    """The wave number in the counters at the top, or None."""
    if not _load() or _compass[0] is None:
        return None
    s = config.render_scale()
    x0, y0, x1, y1 = (int(round(v * s)) for v in HUD)
    strip = shot[y0:y1, x0:x1]
    if strip.size == 0:
        return None
    if abs(s - 1.0) > 0.005:
        strip = cv2.resize(strip, (HUD[2] - HUD[0], HUD[3] - HUD[1]),
                           interpolation=cv2.INTER_AREA if s > 1 else cv2.INTER_LINEAR)
    ch_, cw = _compass[0].shape[:2]
    _, best, _, (cx, cy) = cv2.minMaxLoc(cv2.matchTemplate(strip, _compass[0], cv2.TM_CCOEFF_NORMED))
    if best < COMPASS_MIN:
        return None
    left = cx + cw + 1
    area = strip[max(0, cy - 4):cy + ch_ + 4, left:left + NUMBER_REACH].min(axis=2).astype(np.float32)
    hits = []
    for ch, tpl in _digits.items():
        th, tw = tpl.shape
        if th > area.shape[0] or tw > area.shape[1]:
            continue
        columns = cv2.matchTemplate(area, tpl, cv2.TM_CCOEFF_NORMED).max(axis=0)
        for x, v in enumerate(columns):
            if v >= DIGIT_MIN and v == columns[max(0, x - 2):x + 3].max():
                hits.append((float(v), x, tw, ch))
    hits.sort(reverse=True)
    kept = []
    for v, x, w, ch in hits:
        # The samples have a 1 px rim, so neighbours may share up to 3 px.
        if all(x + w <= kx + 3 or kx + kw <= x + 3 for _, kx, kw, _ in kept):
            kept.append((v, x, w, ch))
    kept.sort(key=lambda d: d[1])
    number, end = "", None
    for _, x, w, ch in kept:
        if end is None and x > 14:
            return None                 # the first digit wasn't recognised
        if end is not None and x - end > DIGIT_GAP:
            break
        number += ch
        end = x + w
    if not number or len(number) > 3:
        return None
    # Bright text right after the last digit that matched nothing: a digit is missing, so no reading.
    after = area[4:-4, end:end + 6]
    if after.size and (after > 170).sum() >= 8:
        return None
    return int(number)


def _halt(reason):
    if not config.STOP_REQUESTED:
        config.STUCK_DETECTED = reason
    config.STOP_REQUESTED = True
    return False


# --- Joining -------------------------------------------------------------------------------

_STARTS = (config.WINTER_START_BTN, config.START_PARTY_BTN)


def click_events():
    return _click_through(config.HALLOWEEN_EVENTS_BTN, "winter_events",
                          (config.WINTER_EVENT_CARD, config.WINTER_EVENT_GAMEMODE_BTN, config.WINTER_SELECT_STAGE_BTN))


def click_event_card():
    return _click_through(config.WINTER_EVENT_CARD, "winter_event",
                          (config.WINTER_EVENT_GAMEMODE_BTN, config.WINTER_SELECT_STAGE_BTN))


def click_event_gamemode():
    return _click_through(config.WINTER_EVENT_GAMEMODE_BTN, "winter_event_gamemode",
                          (config.WINTER_SELECT_STAGE_BTN,) + _STARTS)


def click_select_stage():
    return _click_through(config.WINTER_SELECT_STAGE_BTN, "winter_select_stage", _STARTS)


def click_start():
    if not _find(config.WINTER_START_BTN) and _find(config.START_PARTY_BTN):
        return click_start_party()
    return _click_through(config.WINTER_START_BTN, "winter_start")


_JOIN_STEPS = [click_events, click_event_card, click_event_gamemode, click_select_stage, click_start]
_RESUME_AT = [(config.WINTER_START_BTN, 4), (config.START_PARTY_BTN, 4), (config.WINTER_SELECT_STAGE_BTN, 3),
              (config.WINTER_EVENT_GAMEMODE_BTN, 2), (config.WINTER_EVENT_CARD, 1)]


def _ended(shot):
    return bool(_find(config.VICTORY_TEXT, shot) or _find(config.DEFEAT_TEXT, shot) or _any_up(_REPEATS, shot))


# --- The run -------------------------------------------------------------------------------

class WinterRunner:
    def __init__(self, wave=None, set_phase=None):
        self.wave = wave if wave in WAVES else None
        self.reset_at = RESET_AT.get(self.wave)      # None: the game ends the match
        self.set_phase = set_phase
        self.consecutive_defeats = 0
        self.resumed = False
        self._fresh = True              # restart a match found running, once per arrival
        self._leave = False             # this server won't restart the match: go to the lobby
        self._was_reset = False         # the last match ended by our own restart
        self._started_at = 0.0
        self._highest = 0

    def _phase(self, text, color="#4fc3f7"):
        if self.set_phase:
            self.set_phase(text, color)

    def _join(self, steps=None):
        self._phase("JOINING THE WINTER EVENT")
        print(f"[{TAG}] Joining the Winter Event...")
        result = _run_steps(steps or _JOIN_STEPS)
        if result is True:
            self.resumed = False
        return result

    def navigate(self):
        """Onto the stage from wherever the game is. True / "ENDED" / False / "RECONNECTED"."""
        from modules.lobby import at_lobby, return_to_lobby
        self._fresh = True
        for look in (1, 2):
            shot = capture_screen()
            if handle_disconnect_if_present(shot):
                return "RECONNECTED"
            if at_lobby(shot):
                self._leave = False
                return self._join()
            if self._leave:
                break
            for template, step in _RESUME_AT:
                if _find(template, shot):
                    return self._join(_JOIN_STEPS[step:])
            if _ended(shot):
                print(f"[{TAG}] A match's end screen is up.")
                self._was_reset = False
                return "ENDED"
            if (_find(config.START_GAME_BTN, shot) or _find(config.AUTOPLAY_ON_BTN, shot)
                    or _find(config.AUTOPLAY_OFF_BTN, shot) or read_wave(shot) is not None):
                print(f"[{TAG}] Already on a stage.")
                self.resumed = True
                return True
            if look == 1:
                print(f"[{TAG}] Nothing recognisable on screen - giving it a moment (loading?)...")
                time.sleep(UNKNOWN_SCREEN_WAIT)
                if config.STOP_REQUESTED:
                    return False
        print(f"[{TAG}] Going back to the lobby.")
        if not return_to_lobby(timeout=120.0):
            if config.STOP_REQUESTED:
                return False
            ok, message = leave_and_rejoin()
            print(f"[{TAG}] {message}")
            if not ok:
                return False
            restore_window()
        self._leave = False
        return self._join()

    def prepare_and_start(self):
        """Stage loaded -> Auto Play on -> Start Game, or a restart if it already runs. True / False / "RECONNECTED"."""
        self._phase("WAITING FOR START GAME")
        result = wait_for_start_game(resumed=self.resumed)
        if result in (False, "RECONNECTED"):
            return result
        self.resumed = True
        time.sleep(0.4)
        if result == "ALREADY_STARTED" and self._fresh and self.reset_at and not _find(config.START_GAME_BTN):
            self._fresh = False         # with Auto Start on it runs again right after: only once
            # Auto Play first, so it's already on when the match starts over.
            print(f"[{TAG}] The match is already running - Auto Play on, then restarting it.")
            self._phase("CHECKING AUTO PLAY", "#2e7d32")
            if not ensure_autoplay_enabled():
                print(f"[{TAG}] WARNING: couldn't find the Auto Play button - restarting anyway.")
            if config.STOP_REQUESTED:
                return False
            self._phase("RESTARTING THE MATCH")
            if restart_match(TAG) == "RECONNECTED":
                return "RECONNECTED"
            result = wait_for_start_game(resumed=True)
            if result in (False, "RECONNECTED"):
                return result
        self._fresh = False
        self._phase("CHECKING AUTO PLAY", "#2e7d32")
        if not ensure_autoplay_enabled():
            print(f"[{TAG}] WARNING: couldn't find the Auto Play button - carrying on.")
        if _find(config.START_GAME_BTN) and not click_start_game():
            print(f"[{TAG}] Start Game wasn't there to click - the match has probably started already.")
        SESSION.match_started()
        self._started_at = time.time()
        return not config.STOP_REQUESTED

    def play_match(self):
        """Up to the reset wave and restart, or the end screen. "ENDED" / False / "RECONNECTED"."""
        playing = f"PLAYING TO WAVE {self.reset_at}" if self.reset_at else "PLAYING"
        self._phase(playing)
        print(f"[{TAG}] Playing - " + (f"restart at wave {self.reset_at}." if self.reset_at else "the game ends the match."))
        reset_at = self.reset_at or 10 ** 6
        started = self._started_at or time.time()
        st = {"high": 0, "last": None, "reads": 0, "down": 0, "armed": False, "tries": 0, "next": 0.0,
              "read_at": time.time(), "saved": False, "pressed": 0.0}

        def watch(shot):
            now = time.time()
            if now - started >= MIN_MATCH and _any_up(_REPEATS, shot):
                return "SCREEN"
            if _find(config.START_GAME_BTN, shot):
                if not self.reset_at and st["high"] > 1 and now - started >= STALE_WAIT:
                    return "STARTED_OVER"          # the end screen went by between two looks
                st.update(armed=True, high=0, last=None, reads=0, down=0, read_at=now)
                if now - st["pressed"] >= START_PRESS_EVERY:
                    st["pressed"] = now
                    print(f"[{TAG}] Start Game is waiting to be pressed - pressing it.")
                    click_start_game()
                return None
            n = read_wave(shot)
            if n is None:
                if not st["saved"] and now - st["read_at"] >= UNREADABLE_AFTER:
                    st["saved"] = True
                    path = health.save_debug_screenshot("winter_wave_unreadable", shot)
                    print(f"[{TAG}] Can't read the wave number (screen saved: {path}) - still trying.")
                return None
            st["read_at"] = now
            # Right after a restart the last match's wave can still be up: it must not count again.
            if not st["armed"]:
                if n >= reset_at and now - started < STALE_WAIT:
                    return None
                st["armed"] = True
            if n != st["last"]:
                print(f"[{TAG}] Wave {n}.")
                progress.show("Wave", min(n, reset_at), self.reset_at or 0)
            repeated = n == st["last"]
            st["last"] = n
            st["down"] = st["down"] + 1 if n < st["high"] else 0
            if st["down"] >= DOWN_LOOKS:
                print(f"[{TAG}] The wave went back to {n} - the stage was started over.")
                ended = not self.reset_at and now - started >= STALE_WAIT
                if ended:
                    return "STARTED_OVER"          # the game's Auto Retry
                st.update(high=n, down=0, reads=0)
            if n < reset_at:
                st["reads"] = 0
                if repeated:
                    st["high"] = max(st["high"], n)
                    self._highest = st["high"]
                return None
            st["reads"] += 1
            leapt = n > max(st["high"], 1) + MAX_JUMP
            if st["reads"] < (JUMP_READS_NEEDED if leapt else READS_NEEDED) or now < st["next"]:
                return None
            if st["tries"] >= RESTART_TRIES:
                return "WONT_RESTART"
            st["tries"] += 1
            print(f"[{TAG}] Wave {n} reached - restarting the match.")
            self._phase("RESTARTING THE MATCH")
            done = restart_match(TAG)
            if done == "RECONNECTED":
                return done
            if done:
                return "RESET"
            st["next"] = time.time() + RESTART_COOLDOWN
            self._phase(playing)
            return None

        self._highest = 0
        # Many waves can take longer than an ordinary match: the Infinite acts' limit.
        result = poll_until([target(config.VICTORY_TEXT, "VICTORY", debug_label="victory"),
                             target(config.DEFEAT_TEXT, "DEFEAT", debug_label="defeat")],
                            interval=1.0, label="winter_match", stuck_timeout=config.match_stuck_timeout("infinite"),
                            custom_check=watch, lobby_grace=8.0, game_results=False)
        self._was_reset = result in ("RESET", "STARTED_OVER")      # the next match is already up
        if result in (False, "RECONNECTED"):
            return result
        if result == "WONT_RESTART":
            print(f"[{TAG}] The match won't restart - leaving for the lobby and joining again.")
            self._leave = True
            result = "RESET"
        if result == "SCREEN":
            result = "DEFEAT" if _find(config.DEFEAT_TEXT) else "VICTORY"
        if not self.reset_at and result in ("DEFEAT", "STARTED_OVER"):
            # Ended by the game at the player's wave: whatever its end screen says, getting to the first
            # reward is a good match. Ending before it is a loss.
            result = "VICTORY" if self._highest >= WAVES[0] - 2 else "DEFEAT"      # it can end as that wave begins
        if result == "DEFEAT":
            self.consecutive_defeats += 1
            SESSION.defeat()
            print(f"[{TAG}] Defeat before wave {self.reset_at or WAVES[0]} ({self.consecutive_defeats} in a row).")
            if config.defeat_limit_reached(self.consecutive_defeats):
                health.save_debug_screenshot("winter_too_many_defeats")
                return _halt("TOO MANY DEFEATS (WINTER)")
        else:
            self.consecutive_defeats = 0
            SESSION.victory()
            print(f"[{TAG}] {'Wave ' + str(self.wave) + ' done' if result == 'RESET' else 'Victory'} - counted as a win.")
        return "ENDED"

    def after_match(self):
        """"START" / "LOST" (navigate() takes over) / False / "RECONNECTED"."""
        if self._leave:
            return "LOST"
        self.resumed = True
        if self._was_reset:
            self._was_reset = False
            return "START"
        self._phase("NEXT MATCH")
        result = poll_until([target(t, "REPEAT") for t in _REPEATS] + [target(config.START_GAME_BTN, "START")],
                            interval=1.0, label="winter_next", timeout=AFTER_MATCH_WAIT, stuck_timeout=None,
                            lobby_grace=25.0,
                            custom_check=lambda s: "START" if not _ended(s) and read_wave(s) is not None else None)
        if result in (False, "RECONNECTED", "START"):
            return result
        if result != "REPEAT":
            path = health.save_debug_screenshot("winter_no_repeat")
            print(f"[{TAG}] No Repeat Stage after the match (screen saved: {path}) - working out where we are.")
            return "LOST"
        time.sleep(1.0)
        template, match = _find_any(_REPEATS)
        if match:
            print(f"[{TAG}] Clicking Repeat Stage.")
            clicked = click_stage_button(template, match, "winter_repeat", clicks=1)
            if clicked == "RECONNECTED":
                return clicked
            if clicked is not True:
                return "LOST"
        return "START"
