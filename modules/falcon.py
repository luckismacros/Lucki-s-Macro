# modules/falcon.py
"""
Broken Falcon Farm (Others page, added 2026-12-22): farm the Eclipse story stage for Sacrificed
and/or Redeemed Souls, then hand 150 of a kind in at the Broken Falcon NPC on Crimson Shore Act 1.

As described by the player (2026-12-22):
  Farming: Play -> Story -> the map whose card carries the "Eclipse" tag (alone, or smaller next to an
  Infernal tag) -> the moon tile -> Select Stage -> Start -> Auto Play on -> Start Game. Every 5 waves
  one upgrade card is picked: Sacrifice Upgrade fills the left meter, Redemption Upgrade the right
  one. A full meter ends the match (40-45 waves, 5-8 minutes) and pays 10 souls of that kind. Then
  the game repeats the stage itself (Auto Retry), or Repeat Stage is clicked.
  Both kinds picked: 150 Sacrificed first, then 150 Redeemed, then one trip to the NPC.
  The NPC: Crimson Shore Act 1, NOT started: fix the camera, the recorded walk, E. Its Redemption /
  Sacrifice buttons are grey until there are 150. Click one -> a click on the screen -> the dialogue
  -> done. E again -> dialogue -> Restart Quest -> a click -> dialogue -> close the quest window. With
  both kinds, E again shows the buttons for the other one. Both grey again = back to farming.

How it keeps track: the souls are READ from the Items window (search, first result, "Owned 50x")
at the start of every match, so matches the game restarted by itself, defeats and souls from before
all count right. +10 a match is only the stand-in until the next reading.

The NPC's part is not a fixed list of clicks: _npc_session() looks at what's on screen and does the
one thing that fits it, so an extra or missing dialogue line doesn't derail it.
"""
import json
import os
import time

import cv2
import numpy as np
import pydirectinput

import config
import settings
from vision import capture_screen, score_template
from input_controller import (anchor_camera, click_at, mark_input, scroll_maps_left, scroll_maps_right, type_text)
from modules import health, progress
from modules.autoplay import ensure_autoplay_enabled
from modules.bossrush import BossRushRunner
from modules.digits import read_route_label
from modules.gamemode_select import (click_play, click_map, click_act, _find_within, _carousel_anchor, _frames_differ,
                                     CAROUSEL_STEP_NOTCHES, CAROUSEL_MAX_STEPS)
from modules.match_start import click_start_party
from modules.polling import (poll_until, target, click_until_gone, settle_match, click_stage_button,
                             leave_for_new_server)
from modules.prompts import recover_from_leftover_party, dismiss_click_anywhere_if_present
from modules.raid import _step, STEP_ATTEMPTS
from modules.reconnect import handle_disconnect_if_present
from modules.sho import (_find, _find_any, _any_up, _click_found, _wait_for_menu, _press_e, _halt, _map_templates,
                         _CLOSES, _PLAY_SMALLS, _CHANGE_GAMEMODES, _REPEATS, _STORY_CARDS, _SELECT_STAGE,
                         _PARTY_STARTS, _DIALOGUES)
from modules.stage_player import play_preset, wait_for_start_game, click_start_game
from modules.stats import SESSION

TAG = "Falcon"
MIN_MATCH = 25.0                # end screens this soon are the last match's
AFTER_MATCH_WAIT = 60.0
PARTY_NUDGE_SECONDS = 8.0
OFF_STAGE_LIMIT = 300.0
RUNNING_AFTER_LOOKS = 5         # Start Game gone this many looks in a row = the match runs (see sho.py)
# Matches take 5-8 minutes. One this long ended without the macro seeing it: the souls are counted again.
OVERDUE_SECONDS = 20 * 60.0
# A meter that got this far, then nearly empty again = the game finished the match and started the next
# (one card can add 30%, so the last thing seen may be well short of full).
METER_STARTED = 0.30
# A "Defeat" with the meter this far along isn't counted as one.
METER_DONE = 0.65
METER_EMPTY = 0.10
# Only the other kind of upgrade card on offer for this long: it's taken, so the match can't hang on it.
OTHER_CARD_AFTER = 8.0          # the game picks one by itself after about 25s
# Matches in a row whose souls didn't go up: this many = find the Eclipse stage again (it may have
# moved to another map), that many = stop.
NO_GAIN_REJOIN = 2
NO_GAIN_STOP = 5

NPC_ATTEMPTS = 3
NPC_SECONDS = 180.0             # one visit's limit, dialogue and all
NPC_IDLE_CLICK = 2.5            # nothing known on screen: click the screen once...
NPC_IDLE_E = 5.0                # ...then press E again
NPC_MAX_E = 4

_ECLIPSE_TAGS = (config.FALCON_ECLIPSE_TAG, config.FALCON_ECLIPSE_TAG_MID, config.SHO_ECLIPSE_TAG_SMALL)

# Souls owned, by kind (None = never read). At module level so a Never Stop restart keeps it; also on disk.
_STATE = {"loaded": False, "sacrifice": None, "redemption": None}


def _state_file():
    return os.path.join(settings.base_dir(), "falcon_farm.json")


def _load_state():
    if _STATE["loaded"]:
        return
    _STATE["loaded"] = True
    try:
        with open(_state_file(), encoding="utf-8") as f:
            data = json.load(f)
        for soul in config.FALCON_SOULS:
            if data.get(soul) is not None:
                _STATE[soul] = max(0, int(data[soul]))
    except Exception:
        pass


def _save_state():
    try:
        with open(_state_file(), "w", encoding="utf-8") as f:
            json.dump({soul: _STATE[soul] for soul in config.FALCON_SOULS}, f)
    except Exception as e:
        print(f"[{TAG}] Couldn't save the soul count ({e}).")


_digits = {}


def _soul_digits():
    """The Items window's digits (assets/digits_souls), as read_route_label() wants them."""
    if not _digits:
        for ch in "0123456789x":
            img = cv2.imread(f"assets/digits_souls/{ch}.png", cv2.IMREAD_GRAYSCALE)
            if img is not None:
                _digits[ch] = img.astype(np.float32)
    return _digits


def _crop(shot, x0, y0, x1, y1):
    """A reference-space rectangle of the frame."""
    s = config.render_scale()
    return shot[max(0, int(y0 * s)):int(y1 * s), max(0, int(x0 * s)):int(x1 * s)]


def _find_in(template, area, shot):
    """_find() in one part of the screen only: small pictures are slow to look for in a whole frame."""
    part = _crop(shot, *area)
    found = score_template(part, template) if part.size else None
    if not found or found[2] < config.TEMPLATE_THRESHOLDS.get(template, config.MATCH_THRESHOLD):
        return None
    return area[0] + found[0], area[1] + found[1], found[2]


def _label(soul):
    return config.FALCON_SOULS[soul]["label"]


# --- Reading the screen --------------------------------------------------------------------

def _colour_kind(shot, x, y):
    """Which soul is drawn at this spot: both have the same shape, Redeemed is blue and Sacrificed is red."""
    b, _, r = _crop(shot, x - 14, y - 6, x + 14, y + 20).reshape(-1, 3).mean(axis=0)
    return "redemption" if b > r else "sacrifice"


def find_card(shot, soul):
    """This kind's card in the Items window's list, or None. The two pictures match each other's cards too."""
    card = _find_any([d["card"] for d in config.FALCON_SOULS.values()], shot)[1]
    return card if card and _colour_kind(shot, card[0], card[1]) == soul else None


def read_badge(shot, card):
    """The number in the corner of a soul's card ("20x"), or None. No need to open the card for it."""
    strip = _crop(shot, card[0] - 72, card[1] - 78, card[0] + 25, card[1] - 45)
    return read_route_label(strip, config.render_scale(), _soul_digits())[0]


def find_upgrade(shot, soul):
    """
    This kind's upgrade card on the Pick Card screen, as (x, y, confidence), or None. "Sacrifice Upgrade" keeps
    shifting between red and purple, so its picture can score too low: the card itself is found by colour then.
    """
    found = _find_in(config.FALCON_SOULS[soul]["upgrade"], config.FALCON_UPGRADE_AREA, shot)
    if found or soul != "sacrifice":
        return found
    s = config.render_scale()
    b, g, r = [c.astype(int) for c in cv2.split(_crop(shot, 150, 310, 1450, 430))]
    red = ((r > 35) & (g * 3 < r) & (b < r * 1.6)).mean(axis=0) > 0.45
    red = cv2.morphologyEx(red.astype(np.uint8).reshape(1, -1), cv2.MORPH_CLOSE, np.ones((1, int(60 * s) | 1), np.uint8))[0]
    edges = np.flatnonzero(np.diff(np.concatenate(([0], red, [0]))))
    for start, end in zip(edges[::2], edges[1::2]):
        if 170 * s <= end - start <= 290 * s:
            return int(150 + (start + end) / 2 / s), 455, 0.5
    return None


def read_owned(shot):
    """The number on the item panel's "Owned ... 50x" row, or None."""
    row = _find(config.FALCON_OWNED, shot)
    if not row:
        return None
    strip = _crop(shot, row[0] + 170, row[1] - 13, row[0] + 285, row[1] + 13)
    return read_route_label(strip, config.render_scale(), _soul_digits())[0]


def read_meter(shot, soul):
    """How full this kind's meter at the bottom is, 0.0-1.0, or None when the meters aren't on screen."""
    found = _find_in(config.FALCON_SOULS[soul]["meter"], config.FALCON_METER_AREA, shot)
    if not found:
        return None
    left = soul == "sacrifice"
    # The names keep their place at each end of the meters - found elsewhere is something else.
    cx, cy = found[0], found[1]
    if abs(cx - (521 if left else 1066)) > 25:
        return None
    # While cards are up the whole screen is tinted and an empty meter looks lit. The names' black outline
    # shows it: not black = can't be read now.
    name = _crop(shot, cx - 30, cy - 9, cx + 30, cy + 9)
    if name.size == 0 or int(name.max(axis=2).min()) > 30:
        return None
    s = config.render_scale()
    y = int((cy + config.FALCON_METER_DY) * s)
    if y >= shot.shape[0]:
        return None
    start = cx - 61 if left else cx + 76
    filled = dark = 0
    for d in range(14, config.FALCON_METER_LENGTH, 3):      # from just inside its rounded end
        x = int((start + d if left else start - d) * s)
        if not 0 <= x < shot.shape[1]:
            break
        if int(shot[y, x].max()) > 40:
            filled, dark = d, 0
        else:
            dark += 1
            if dark >= 4:            # thinner dark lines are the meter's own markings
                break
    return filled / config.FALCON_METER_LENGTH


def on_eclipse_stage(shot):
    return bool(_find_in(config.FALCON_STAGE_NAME, config.FALCON_NAME_AREA, shot)) or any(read_meter(shot, s) is not None
                                                              for s in config.FALCON_SOULS)


def read_buttons(shot):
    """
    The NPC's two buttons: {soul: ("ready" / "grey", (x, y))}, empty when they aren't up. Each is found by
    its flame (or from its neighbour); ready or not is its colour - grey is flat and dark, as on Sho's Turn In.
    """
    spots = {}
    for data in config.FALCON_SOULS.values():
        flame = _find(data["flame"], shot)
        if flame:
            spots[_colour_kind(shot, flame[0], flame[1])] = (flame[0] + config.FALCON_BUTTON_DX, flame[1])
    # The Leave button is always next to them; a flame alone also matched the loading screen.
    if not spots or not _find(config.SHO_LEAVE_BTN, shot):
        return {}
    if "sacrifice" not in spots:
        x, y = spots["redemption"]
        spots["sacrifice"] = (x + config.FALCON_BUTTON_PITCH, y)
    if "redemption" not in spots:
        x, y = spots["sacrifice"]
        spots["redemption"] = (x - config.FALCON_BUTTON_PITCH, y)
    out = {}
    for soul, (x, y) in spots.items():
        strip = _crop(shot, x - 70, y - 20, x + 45, y - 15)       # above the text
        if strip.size == 0:
            continue
        b, g, r = (float(v) for v in np.median(strip.reshape(-1, 3), axis=0))
        grey = (max(b, g, r) <= config.SHO_GREY_MAX_BRIGHTNESS
                and max(b, g, r) - min(b, g, r) <= config.SHO_GREY_MAX_SPREAD)
        out[soul] = ("grey" if grey else "ready", (x, y))
    return out


def _panel_close(shot):
    """The Items window's X, only where that window has it."""
    for template in _CLOSES:
        m = _find(template, shot)
        if m and abs(m[0] - config.FALCON_PANEL_CLOSE[0]) < 45 and abs(m[1] - config.FALCON_PANEL_CLOSE[1]) < 45:
            return template, m
    return None


# --- The run -------------------------------------------------------------------------------

class FalconRunner:
    def __init__(self, souls, walk_preset_name, set_phase=None):
        _load_state()
        self.souls = [s for s in config.FALCON_SOULS if s in souls] or ["sacrifice"]
        self.walk_preset_name = walk_preset_name
        self.set_phase = set_phase
        self.consecutive_defeats = 0
        self.match_stuck_timeout = config.match_stuck_timeout()
        self.resumed = False
        self._match_started_at = 0.0
        self._last_result = None
        self._counted = set()           # kinds read from the Items window in this run
        self._read = {}                 # the last number really read, by kind (_STATE also holds the +10 guesses)
        self._since_check = 0           # matches played since the Items window was last read
        self._check_now = True          # the count may be off: read it before the next match
        self._auto_start = False        # the last match started by itself (the game's Auto Start)
        self._before_match = None       # (soul, count) read before the match that just ended
        self._no_gain = 0
        self._trust_guess = True        # leave for the NPC on the +10 guess, without reading the count first
        self._rejoin = False            # go through the menus again even though a stage is up
        self._tag_missing = False
        self._quest_trips = 0           # trips made because no map had the Eclipse tag, since the last match
        self._looked_again = False
        self._spawn = BossRushRunner(None, None, {}, set_phase=set_phase)
        print(f"[{TAG}] Farming {' and '.join(_label(s) for s in self.souls)}. Last known: {self._progress()}.")

    def _phase(self, text, color="#4fc3f7"):
        if self.set_phase:
            self.set_phase(text, color)

    def _progress(self):
        return ", ".join(f"{_label(s)} {'?' if _STATE[s] is None else _STATE[s]}/{config.FALCON_SOULS_NEEDED}"
                         for s in self.souls)

    def _target(self):
        """The kind to farm now, or None once there are enough of every picked kind."""
        for soul in self.souls:
            if (_STATE[soul] or 0) < config.FALCON_SOULS_NEEDED:
                return soul
        return None

    # --- counting the souls ---------------------------------------------------------------
    def _count_souls(self, souls):
        """
        Reads how many of `souls` there are from the Items window (the lobby's button or the small one
        on a stage). A kind that can't be read keeps its last known count. True / False / "RECONNECTED".
        """
        self._phase("COUNTING SOULS", "#f9a825")
        shot = capture_screen()
        if handle_disconnect_if_present(shot):
            return "RECONNECTED"
        if not _panel_close(shot):
            template, button = _find_any((config.ITEMS_BTN, config.ITEMS_SMALL_BTN), shot)
            if not button:
                print(f"[{TAG}] No Items button here - going by the last known count.")
                return True
            for _ in range(3):
                click_at(button[0], button[1])
                if self._wait_panel(True):
                    break
                if config.STOP_REQUESTED:
                    return False
            else:
                path = health.save_debug_screenshot("falcon_items_not_open")
                print(f"[{TAG}] The Items window didn't open (screen saved: {path}) - going by the last known count.")
                return True
        for soul in souls:
            if config.STOP_REQUESTED:
                return False
            self._count_one(soul)
        _save_state()
        self._close_items()
        print(f"[{TAG}] {self._progress()}.")
        return not config.STOP_REQUESTED

    def _wait_panel(self, is_open, seconds=3.0):
        deadline = time.time() + seconds
        while not config.STOP_REQUESTED:
            if bool(_panel_close(capture_screen())) == is_open:
                return True
            if time.time() >= deadline:
                return False
            time.sleep(0.3)
        return False

    def _close_items(self):
        for _ in range(4):
            found = _panel_close(capture_screen())
            if not found or config.STOP_REQUESTED:
                return
            click_at(found[1][0], found[1][1])
            self._wait_panel(False, 2.0)
        path = health.save_debug_screenshot("falcon_items_wont_close")
        print(f"[{TAG}] The Items window won't close (screen saved: {path}).")

    def _count_one(self, soul):
        data = config.FALCON_SOULS[soul]
        # Nothing found = none owned. Only souls already seen in this run get a second search, in case a
        # letter got lost while typing.
        for _ in range(2 if self._read.get(soul) else 1):
            # Keys typed into the game itself would be hotkeys: only ever with the window open.
            if not _panel_close(capture_screen()) or config.STOP_REQUESTED:
                return
            click_at(*config.FALCON_ITEMS_TAB)
            time.sleep(0.4)
            click_at(config.PORTAL_SEARCH_BOX_X, config.PORTAL_SEARCH_BOX_Y, clicks=2)
            time.sleep(0.2)
            for _ in range(12):
                pydirectinput.press("backspace")
            mark_input()
            type_text(data["search"], config.PORTAL_SEARCH_TYPE_DELAY)
            time.sleep(config.PORTAL_SEARCH_FILTER_DELAY)
            card, looks = None, 0
            deadline = time.time() + 2.0
            # Two looks at least: on a slow PC one can take longer than the whole wait.
            while not card and (looks < 2 or time.time() < deadline) and not config.STOP_REQUESTED:
                card = find_card(capture_screen(), soul)
                looks += 1
                time.sleep(0.2)
            if config.STOP_REQUESTED:
                return
            if not card:
                continue
            last = None
            for _ in range(4):
                shot = capture_screen()
                card = find_card(shot, soul) or card
                number = read_badge(shot, card)
                if number is not None and number == last:       # two looks that agree
                    _STATE[soul] = self._read[soul] = number
                    self._counted.add(soul)
                    return
                last = number
                time.sleep(0.2)
            # The corner can't be read: open the card, its "Owned" row has the number too.
            click_at(card[0], card[1])
            time.sleep(0.5)
            last = None
            for _ in range(8):
                number = read_owned(capture_screen())
                if number is not None and number == last:       # two looks that agree
                    _STATE[soul] = self._read[soul] = number
                    self._counted.add(soul)
                    return
                last = number
                time.sleep(0.25)
            path = health.save_debug_screenshot("falcon_owned_unreadable")
            print(f"[{TAG}] Couldn't read how many {data['label']} there are (screen saved: {path}).")
            return
        if self._read.get(soul):
            path = health.save_debug_screenshot(f"falcon_no_{soul}_card")
            print(f"[{TAG}] There were {self._read[soul]} {data['label']} before and none now (screen saved: {path}).")
        # Whatever the +10 guesses or an old count say.
        _STATE[soul] = self._read[soul] = 0
        self._counted.add(soul)
        print(f"[{TAG}] No {data['label']} in the Items window - counting 0.")

    # --- getting around ---------------------------------------------------------------------
    def _map_list_proof(self):
        return _map_templates() + list(_ECLIPSE_TAGS) + [config.FALCON_STAGE_ICON]

    def _click_story_card(self):
        recover_from_leftover_party(capture_screen(), click_play)
        return _click_found(_STORY_CARDS, "falcon_story_card")

    def _to_maps(self):
        """
        To Story's map list from anywhere: Play -> Story in the lobby; on a stage the panel's X -> small Play
        -> Change Map. If that fails the lobby, and if that fails leaving the game and rejoining.
        True / False / "RECONNECTED".
        """
        from modules.lobby import at_lobby, return_to_lobby
        shot = capture_screen()
        if handle_disconnect_if_present(shot):
            return "RECONNECTED"
        if _any_up(self._map_list_proof(), shot):
            return True
        if not at_lobby(shot) and not _any_up(_STORY_CARDS, shot):
            self._phase("LEAVING THE STAGE")
            leave = _find(config.SHO_LEAVE_BTN, shot)
            if leave:
                click_until_gone(config.SHO_LEAVE_BTN, leave, "falcon_leave_npc")
                time.sleep(0.8)
            template, close = _find_any(_CLOSES)
            if close:
                click_until_gone(template, close, "falcon_close_panel")
                time.sleep(0.8)
            ways = [config.FALCON_CHANGE_MAP_BTN] + list(_CHANGE_GAMEMODES)
            shot = capture_screen()
            if not _any_up(ways, shot) and _any_up(_PLAY_SMALLS, shot):
                result = _step("play_small", lambda: _click_found(_PLAY_SMALLS, "falcon_play_small", clicks=2),
                               ways + list(_STORY_CARDS), tag=TAG)
                if result == "RECONNECTED":
                    return result
            if _find(config.FALCON_CHANGE_MAP_BTN):
                result = _step("change_map",
                               lambda: _click_found((config.FALCON_CHANGE_MAP_BTN,), "falcon_change_map"),
                               self._map_list_proof(), tag=TAG)
                if result in (True, "RECONNECTED"):
                    return result
            if _any_up(_CHANGE_GAMEMODES, capture_screen()):
                result = _step("change_gamemode", lambda: _click_found(_CHANGE_GAMEMODES, "falcon_change_gamemode"),
                               list(_STORY_CARDS), tag=TAG)
                if result == "RECONNECTED":
                    return result
            if config.STOP_REQUESTED:
                return False
            if not _any_up(_STORY_CARDS, capture_screen()):
                # A running match has no small Play: this is also the way out of one.
                if not return_to_lobby(timeout=30.0, next_mode="story"):
                    if config.STOP_REQUESTED:
                        return False
                    return leave_for_new_server("falcon", why="Broken Falcon Farm needs to leave this match.",
                                                lobby_wait=5.0)
        if not _any_up(_STORY_CARDS, capture_screen()):
            result = _step("click_play", click_play, list(_STORY_CARDS) + [config.DISBAND_BTN], tag=TAG)
            if result is not True:
                return result
        return _step("story_card", self._click_story_card, self._map_list_proof(), tag=TAG)

    def _close_act_panel(self):
        template, close = _find_any(_CLOSES)
        if close:
            print(f"[{TAG}] Another map's act list is open over the maps - closing it.")
            click_until_gone(template, close, "falcon_close_act_panel")
            time.sleep(0.8)

    def _sweep_for_tag(self):
        """The map list from its start to its end, looking for the Eclipse tag at either size."""
        anchor = _carousel_anchor(config.MAPS, None) or (config.MAP_CAROUSEL_HOVER_X, config.MAP_CAROUSEL_HOVER_Y)
        print(f"[{TAG}] The Eclipse tag isn't in view - scrolling the map list (cursor at {anchor}).")
        scroll_maps_left(hover=anchor, notches=CAROUSEL_STEP_NOTCHES * CAROUSEL_MAX_STEPS)
        time.sleep(0.4)
        previous = capture_screen()
        for _ in range(CAROUSEL_MAX_STEPS):
            if config.STOP_REQUESTED:
                return None, None
            found = _find_any(_ECLIPSE_TAGS, previous)
            if found[1]:
                return found
            scroll_maps_right(hover=anchor, notches=CAROUSEL_STEP_NOTCHES)
            time.sleep(0.4)
            current = capture_screen()
            if not _frames_differ(previous, current):
                break
            previous = current
        return _find_any(_ECLIPSE_TAGS)

    def _pick_eclipse(self):
        """The map with the Eclipse tag, then its moon tile. True / False."""
        if not _find(config.FALCON_STAGE_ICON):
            template, match = _find_any(_ECLIPSE_TAGS)
            if not match:
                self._close_act_panel()
                deadline = time.time() + 2.5
                while not match and time.time() < deadline and not config.STOP_REQUESTED:
                    time.sleep(0.3)
                    template, match = _find_any(_ECLIPSE_TAGS)
            if not match:
                template, match = self._sweep_for_tag()
            self._tag_missing = not match
            if not match:
                path = health.save_debug_screenshot("falcon_no_eclipse_tag")
                print(f"[{TAG}] No map card with the Eclipse tag (screen saved: {path}).")
                return False
            match = settle_match(template, match, "falcon_eclipse_tag") or match
            print(f"[{TAG}] The Eclipse stage is the map at ({match[0]}, {match[1]}), confidence={match[2]:.2f}.")
            click_at(match[0], match[1] + config.FALCON_NAME_DY)
            time.sleep(0.6)
        icon = _find_within(config.FALCON_STAGE_ICON, "falcon_stage_icon")
        if not icon:
            print(f"[{TAG}] The moon tile isn't in the act list.")
            return False
        icon = settle_match(config.FALCON_STAGE_ICON, icon, "falcon_stage_icon") or icon
        for _ in range(3):
            click_at(icon[0], icon[1])
            time.sleep(0.8)
            # Picked, the tile turns blue and stops looking like its grey crop.
            still = _find(config.FALCON_STAGE_ICON)
            if not still or abs(still[0] - icon[0]) > 20 or abs(still[1] - icon[1]) > 20:
                break
        return True

    def _select_and_start(self):
        """Select Stage -> the party screen's Start. True / False / "RECONNECTED"."""
        result = _step("select_stage", lambda: _click_found(_SELECT_STAGE, "falcon_select_stage"),
                       list(_PARTY_STARTS) + [config.DISBAND_BTN], tag=TAG)
        if result is not True:
            return result
        print(f"[{TAG}] On the party screen - pressing Start.")
        return self._press_party_start()

    @staticmethod
    def _press_party_start():
        template, match = _find_any(_PARTY_STARTS)
        if not match:
            return False
        if template == config.START_PARTY_BTN:
            return click_start_party()
        match = settle_match(template, match, "falcon_start") or match
        return click_until_gone(template, match, "falcon_start")

    def _join(self):
        """Onto the Eclipse stage. True / False / "RECONNECTED"."""
        self._phase("GOING TO THE ECLIPSE STAGE")
        result = self._to_maps()
        if result is not True:
            return result
        missing = 0
        for attempt in range(1, STEP_ATTEMPTS + 1):
            if config.STOP_REQUESTED:
                return False
            self._tag_missing = False
            if self._pick_eclipse():
                time.sleep(0.6)
                result = self._select_and_start()
                if result is True:
                    self.resumed = False
                    self._rejoin = False
                return result
            missing += self._tag_missing
            print(f"[{TAG}] Eclipse stage not picked (attempt {attempt}/{STEP_ATTEMPTS}).")
            time.sleep(1.0)
        if missing < STEP_ATTEMPTS:
            return False
        # No Eclipse tag anywhere: like Sho's Infernal stage, it probably needs the quest running.
        if self._quest_trips:
            print(f"[{TAG}] Still no Eclipse tag after a visit to the Broken Falcon - stopping. Check in the game that "
                  f"the Falcon Questline is running and that a Story map shows the Eclipse tag.")
            return _halt("FALCON NO ECLIPSE STAGE")
        self._quest_trips += 1
        print(f"[{TAG}] No Eclipse tag on any map - the quest may need restarting. Going to the Broken Falcon.")
        result = self._npc_trip()
        return self._join() if result is True else result

    def navigate(self):
        """Onto the Eclipse stage from wherever the game is, by way of the NPC when it's time."""
        from modules.lobby import at_lobby
        shot = capture_screen()
        if handle_disconnect_if_present(shot):
            return "RECONNECTED"
        if _panel_close(shot) and _find(config.FALCON_OWNED, shot):
            self._close_items()
            shot = capture_screen()

        in_lobby = at_lobby(shot)
        if in_lobby and not set(self.souls) <= self._counted:
            result = self._count_souls(self.souls)
            if result is not True:
                return result
            self._since_check, self._check_now = 0, not set(self.souls) <= self._counted
        if self._target() is None:
            result = self._npc_trip()
            return self._join() if result is True else result
        if self._rejoin or in_lobby or _any_up(_STORY_CARDS, shot) or _any_up(self._map_list_proof(), shot):
            return self._join()
        if _any_up(_REPEATS, shot) or _find(config.VICTORY_TEXT, shot) or _find(config.DEFEAT_TEXT, shot):
            print(f"[{TAG}] A match's end screen is up - joining the Eclipse stage from here.")
            return self._join()
        start_up = _find(config.START_GAME_BTN, shot)
        if start_up or _find(config.AUTOPLAY_ON_BTN, shot) or _find(config.AUTOPLAY_OFF_BTN, shot):
            if on_eclipse_stage(shot):
                print(f"[{TAG}] Already on the Eclipse stage.")
                self._match_started_at = time.time()
                return True
            print(f"[{TAG}] On another stage (or the Broken Falcon's) - leaving it.")
            return self._join()
        if _any_up(_PARTY_STARTS, shot) or _any_up(_CHANGE_GAMEMODES, shot) \
                or _find(config.FALCON_CHANGE_MAP_BTN, shot) or _find(config.SHO_LEAVE_BTN, shot):
            return self._join()

        print(f"[{TAG}] Nothing recognisable on screen - giving it a moment (loading?)...")
        seen = _wait_for_menu([config.PLAY_BTN, config.START_GAME_BTN, config.AUTOPLAY_ON_BTN, config.AUTOPLAY_OFF_BTN]
                              + list(_PARTY_STARTS) + list(_REPEATS) + list(_STORY_CARDS), 20.0)
        if seen == "RECONNECTED":
            return seen
        if seen and not self._looked_again:
            self._looked_again = True
            try:
                return self.navigate()
            finally:
                self._looked_again = False
        return False if config.STOP_REQUESTED else self._join()

    # --- the match --------------------------------------------------------------------------
    def _wait_for_stage(self):
        last_nudge = [time.time()]

        def nudge(shot):
            if time.time() - last_nudge[0] < PARTY_NUDGE_SECONDS:
                return
            if _any_up(_PARTY_STARTS, shot):
                last_nudge[0] = time.time()
                print(f"[{TAG}] Still on the party screen - pressing Start again.")
                self._press_party_start()
            elif _any_up(_REPEATS, shot):
                last_nudge[0] = time.time()
                self._click_repeat()

        return wait_for_start_game(resumed=self.resumed, nudge=nudge)

    def prepare_and_start(self):
        """
        Stage loaded -> Auto Play on -> count the souls -> Start Game. "LOST" when navigate() should take
        over (enough souls, or a stage that stopped paying).
        """
        self._phase("WAITING FOR START GAME")
        loaded = self._wait_for_stage()
        if loaded in (False, "RECONNECTED") or not loaded:
            return loaded or False
        running = loaded == "ALREADY_STARTED"
        self.resumed = True
        time.sleep(0.4)
        self._phase("CHECKING AUTO PLAY", "#2e7d32")
        if not ensure_autoplay_enabled():
            print(f"[{TAG}] WARNING: couldn't find the Auto Play button - continuing anyway.")

        # The kind being farmed; every picked kind the first time.
        souls = [s for s in self.souls if s not in self._counted]
        farmed = self._before_match[0] if self._before_match else self._target()
        if farmed and farmed not in souls:
            souls.append(farmed)
        if self._check_due(farmed) or len(souls) > (1 if farmed else 0):
            result = self._count_souls(souls)
            if result is not True:
                return result
            matches, self._since_check, self._check_now = self._since_check, 0, False
            if not self._check_gain(matches):
                return False
        else:
            left = config.FALCON_CHECK_EVERY - self._since_check
            print(f"[{TAG}] About {self._progress()} - checking the Items window in {left} more match(es).")
        if self._target() is None:
            print(f"[{TAG}] Enough souls ({self._progress()}) - off to the Broken Falcon.")
            return "LOST"
        if self._rejoin:
            return "LOST"

        if not running:
            self._phase("STARTING MATCH", "#2e7d32")
            if not click_start_game():
                print(f"[{TAG}] Start Game wasn't there to click - the match is probably already running.")
        SESSION.match_started()
        self._match_started_at = time.time()
        self._last_result = None
        self._auto_start = running
        soul = self._target()
        if self._before_match is None or self._before_match[0] != soul:
            self._before_match = (soul, _STATE[soul]) if soul in self._counted else None
        print(f"[{TAG}] Playing for {_label(soul)}.")
        return True

    def _check_due(self, soul):
        """Look in the Items window now? Every few matches, and always when close to enough or unsure."""
        return (self._check_now or soul is None or soul not in self._counted or self._no_gain > 0
                or self._since_check >= config.FALCON_CHECK_EVERY
                or (_STATE[soul] or 0) >= config.FALCON_CHECK_ALWAYS_FROM)

    def _check_gain(self, matches):
        """After counting: did the last `matches` bring souls? False only when the run has to stop."""
        if not self._before_match:
            return True
        soul, before = self._before_match
        self._before_match = None
        if not matches:
            return True
        if _STATE[soul] is None or _STATE[soul] > before:
            self._no_gain = 0
            self._trust_guess = True
            self._quest_trips = 0
            return True
        earlier, self._no_gain = self._no_gain, self._no_gain + matches
        print(f"[{TAG}] No new {_label(soul)} from the last {self._no_gain} match(es).")
        if self._no_gain >= NO_GAIN_STOP:
            health.save_debug_screenshot("falcon_no_new_souls")
            print(f"[{TAG}] {self._no_gain} matches in a row without a new soul - stopping. The team may not last until "
                  f"the meter is full, or the upgrade cards aren't being picked.")
            return _halt("FALCON NO NEW SOULS")
        if earlier < NO_GAIN_REJOIN <= self._no_gain:
            print(f"[{TAG}] The Eclipse stage may have moved to another map - finding it again.")
            self._rejoin = True
        return True

    def _pick_card(self, shot, soul, seen_at):
        """One look for upgrade cards. True when one was clicked. seen_at: [when only others showed up]."""
        if not _find_in(config.FALCON_SELECT_UPGRADE, config.FALCON_CARDS_AREA, shot):
            seen_at[0] = None
            return False
        pick = soul
        card = find_upgrade(shot, soul)
        if not card:
            other = "redemption" if soul == "sacrifice" else "sacrifice"
            card = find_upgrade(shot, other)
            if not card:
                return False
            seen_at[0] = seen_at[0] or time.time()
            if time.time() - seen_at[0] < OTHER_CARD_AFTER:
                return False
            path = health.save_debug_screenshot("falcon_only_other_cards")
            print(f"[{TAG}] No {soul} card on offer (screen saved: {path}) - taking the other so the match goes on.")
            pick = other
        seen_at[0] = None
        for _ in range(8):                       # the cards slide in: wait until this one holds still
            time.sleep(0.15)
            now = find_upgrade(capture_screen(), pick)
            if config.STOP_REQUESTED or not now:
                return False
            still = abs(now[0] - card[0]) <= 6 and abs(now[1] - card[1]) <= 12
            card = now
            if still:
                break
        how = "by its colour" if card[2] == 0.5 else f"confidence={card[2]:.2f}"
        print(f"[{TAG}] Picking the {pick} upgrade at ({card[0]}, {card[1]}), {how}.")
        for attempt in range(4):
            # Then the card's own "Select Upgrade" bar, under it.
            click_at(card[0], card[1] if attempt < 2 else card[1] + 165)
            deadline = time.time() + 1.5 * config.SLOWNESS
            while time.time() < deadline and not config.STOP_REQUESTED:
                time.sleep(0.25)
                if not find_upgrade(capture_screen(), pick):
                    return True
            if config.STOP_REQUESTED:
                return True
            print(f"[{TAG}] The card is still there - clicking again.")
        return True

    def play_match(self):
        """Picks the upgrade cards until the match ends. "ENDED" / False / "RECONNECTED"."""
        soul = self._target() or self.souls[-1]
        self._phase(f"FARMING {_label(soul).upper()}", "#4fc3f7")
        started = self._match_started_at or time.time()
        running = [False]
        gone_looks = [0]
        last_press = [0.0]
        last_results = [0.0]
        stage_seen = [time.time()]
        other_cards = [None]
        fullest = [0.0]
        empty_looks = [0]
        logged = [0]

        def watch(shot):
            now = time.time()
            if self._pick_card(shot, soul, other_cards) or other_cards[0]:
                stage_seen[0] = time.time()      # cards up: nothing else can be read behind them
                return None
            start_up = _find(config.START_GAME_BTN, shot)
            gone_looks[0] = 0 if start_up else gone_looks[0] + 1
            if gone_looks[0] >= RUNNING_AFTER_LOOKS:
                running[0] = True
            level = read_meter(shot, soul)
            if start_up or level is not None or _find(config.AUTOPLAY_ON_BTN, shot) \
                    or _find(config.AUTOPLAY_OFF_BTN, shot):
                stage_seen[0] = now
            elif now - stage_seen[0] >= OFF_STAGE_LIMIT:
                return "OFF_STAGE"
            if now - started < MIN_MATCH:
                return None
            if level is not None:
                # Full, then empty 3 looks in a row: the game went on to the next match by itself.
                empty_looks[0] = empty_looks[0] + 1 if level <= METER_EMPTY else 0
                if fullest[0] >= METER_STARTED and empty_looks[0] >= 3 and not start_up:
                    return "RESTARTED"
                fullest[0] = max(fullest[0], level)
                if int(fullest[0] * 4) > logged[0]:
                    logged[0] = int(fullest[0] * 4)
                    print(f"[{TAG}] The {soul} meter is at about {fullest[0] * 100:.0f}%.")
            if _any_up(_REPEATS, shot):
                return "SCREEN"
            results = _find(config.GAME_RESULTS_BTN, shot)
            if results and running[0] and now - last_results[0] > 6.0:
                last_results[0] = now
                print(f"[{TAG}] The results were closed - reopening them (Game Results).")
                click_at(results[0], results[1])
                return None
            if now - started >= OVERDUE_SECONDS:
                return "OVERDUE"
            if start_up:
                if running[0]:
                    return "RETRIED"
                if now - last_press[0] >= 5.0:
                    last_press[0] = now
                    click_start_game()
            return None

        print(f"[{TAG}] Waiting for the match to end...")
        result = poll_until([target(config.VICTORY_TEXT, "VICTORY", debug_label="victory"),
                             target(config.DEFEAT_TEXT, "DEFEAT", debug_label="defeat")],
                            interval=1.0, label="falcon_match", stuck_timeout=None, custom_check=watch,
                            lobby_grace=8.0, game_results=False)
        if result in (False, "RECONNECTED"):
            self._before_match, self._check_now = None, True
            return result
        self._since_check += 1
        if result == "OFF_STAGE":
            self._check_now = True
            path = health.save_debug_screenshot("falcon_off_stage")
            print(f"[{TAG}] The stage hasn't been on screen for {OFF_STAGE_LIMIT / 60:.0f} minutes (screen saved: {path}).")
            self._before_match = None
            return "RECONNECTED"
        if result == "OVERDUE" or fullest[0] < METER_DONE:
            self._check_now = True               # the meter wasn't seen getting far: this match may not have paid
        if result == "OVERDUE":
            path = health.save_debug_screenshot("falcon_match_overdue")
            print(f"[{TAG}] No end of match seen in {OVERDUE_SECONDS / 60:.0f} minutes (screen saved: {path}) - counting "
                  f"the souls to see whether it went on by itself.")
        elif result == "SCREEN":
            result = "DEFEAT" if _find(config.DEFEAT_TEXT) else "VICTORY"
        self._last_result = result
        if result == "DEFEAT" and fullest[0] < METER_DONE:
            self.consecutive_defeats += 1
            SESSION.defeat()
            print(f"[{TAG}] Defeat ({self.consecutive_defeats} in a row).")
            if config.defeat_limit_reached(self.consecutive_defeats):
                health.save_debug_screenshot("falcon_too_many_defeats")
                return _halt("TOO MANY DEFEATS (FALCON)")
        elif result != "OVERDUE":
            self.consecutive_defeats = 0
            SESSION.victory()
            _STATE[soul] = (_STATE[soul] or 0) + config.FALCON_SOULS_PER_MATCH
            _save_state()
            progress.show("Soul", min(_STATE[soul], config.FALCON_SOULS_NEEDED), config.FALCON_SOULS_NEEDED)
            print(f"[{TAG}] Match done - about {self._progress()}.")
        return "ENDED"

    def _click_repeat(self, leave_if_refused=False):
        time.sleep(1.0)
        template, match = _find_any(_REPEATS)
        if not match:
            return True
        print(f"[{TAG}] Clicking Repeat Stage.")
        if leave_if_refused:
            return click_stage_button(template, match, "falcon_repeat", clicks=1)
        return click_until_gone(template, match, "falcon_repeat", clicks=1)

    def after_match(self):
        """Repeat Stage, unless the game does it or it's time for the NPC. "START" / "LOST" / False / "RECONNECTED"."""
        result, self._last_result = self._last_result, None
        self.resumed = True
        if result in ("RETRIED", "RESTARTED", "OVERDUE"):
            return "START"                  # the next match is up: prepare_and_start() counts and decides
        self._phase("AFTER THE MATCH")
        seen = poll_until([target(t, "REPEAT") for t in _REPEATS] + [target(config.START_GAME_BTN, "START")],
                          interval=1.0, label="falcon_repeat_wait", timeout=AFTER_MATCH_WAIT, stuck_timeout=None,
                          lobby_grace=25.0, custom_check=self._already_repeated())
        if seen in (False, "RECONNECTED", "START"):
            return seen
        if seen != "REPEAT":
            path = health.save_debug_screenshot("falcon_no_repeat")
            print(f"[{TAG}] No Repeat Stage after the match (screen saved: {path}) - working out where we are.")
            return "LOST"
        # Only an estimate. Without Auto Start the next stage waits, so it's checked there first.
        if self._target() is None and self._trust_guess and self._auto_start:
            # From here the small Play is one click away; from a running match it isn't.
            print(f"[{TAG}] That should be enough souls - off to the Broken Falcon.")
            self._before_match = None
            return "LOST"
        clicked = self._click_repeat(leave_if_refused=True)
        if clicked == "RECONNECTED":
            return clicked
        return "START" if clicked else "LOST"

    @staticmethod
    def _already_repeated():
        """For after_match(): the end screen went by before it could be clicked and the next match runs."""
        looks = [0]

        def check(shot):
            up = on_eclipse_stage(shot) and not _any_up(_REPEATS, shot) and not _find(config.VICTORY_TEXT, shot) \
                and not _find(config.DEFEAT_TEXT, shot) and not _find(config.GAME_RESULTS_BTN, shot)
            looks[0] = looks[0] + 1 if up else 0
            return "START" if looks[0] >= 8 else None
        return check

    # --- the Broken Falcon --------------------------------------------------------------------
    def _npc_trip(self):
        """
        Crimson Shore Act 1 -> the walk -> hand in what's ready and restart the quest.
        True (still on Crimson Shore, carry on from there) / False / "RECONNECTED".
        """
        self._phase("GOING TO THE BROKEN FALCON", "#f9a825")
        print(f"[{TAG}] Going to the Broken Falcon ({self._progress()}).")
        result = self._to_maps()
        if result is not True:
            return result
        if _find(config.FALCON_STAGE_ICON) or not _any_up(_map_templates(), capture_screen()):
            self._close_act_panel()
        for attempt in range(1, STEP_ATTEMPTS + 1):
            if config.STOP_REQUESTED:
                return False
            if click_map("crimson_shore"):
                time.sleep(0.6)
                if click_act("crimson_shore", "act_1"):
                    break
            print(f"[{TAG}] Crimson Shore Act 1 not picked (attempt {attempt}/{STEP_ATTEMPTS}).")
            self._close_act_panel()
        else:
            path = health.save_debug_screenshot("falcon_crimson_shore_failed")
            print(f"[{TAG}] Couldn't pick Crimson Shore Act 1 (screen saved: {path}).")
            return False
        time.sleep(0.6)
        result = self._select_and_start()
        if result is not True:
            return result
        self._phase("WAITING FOR THE STAGE")
        loaded = wait_for_start_game()              # only waits: Start Game is never clicked here
        if loaded in (False, "RECONNECTED"):
            return loaded
        time.sleep(1.0)
        for attempt in range(1, NPC_ATTEMPTS + 1):
            if config.STOP_REQUESTED:
                return False
            result = self._walk(first=attempt == 1)
            if result is not True:
                return result
            prompt = _find_within(config.FALCON_INTERACT, "falcon_interact", seconds=2.0)
            print(f"[{TAG}] {'At the Broken Falcon' if prompt else 'No Interact prompt seen'} - pressing E "
                  f"(attempt {attempt}/{NPC_ATTEMPTS}).")
            _press_e()
            result = self._npc_session()
            if result is not None:
                return result
        path = health.save_debug_screenshot("falcon_npc_no_answer")
        print(f"[{TAG}] The Broken Falcon never answered after {NPC_ATTEMPTS} walks (screen saved: {path}). If the "
              f"character doesn't end up next to it, record the walk again (Fix camera first, then walk from the spawn).")
        return False

    def _walk(self, first):
        if first:
            self._phase("FIXING THE CAMERA")
            anchor_camera()
            time.sleep(0.5)
        else:
            print(f"[{TAG}] Teleporting to spawn and walking again.")
            result = self._spawn._reset_to_spawn(halt=False)
            if result in (False, "RECONNECTED"):
                return result
            if result is None:
                anchor_camera()
                time.sleep(0.5)
        self._phase("WALKING TO THE BROKEN FALCON", "#f9a825")
        print(f"[{TAG}] Walking to the Broken Falcon (recording '{self.walk_preset_name}')...")
        result = play_preset(config.FALCON_PRESET_LOCATION, config.FALCON_WALK_VARIANT, self.walk_preset_name,
                             movement_only=True)
        if result == "RECONNECTED" or (result is False and config.STOP_REQUESTED):
            return result
        if result is not True:
            print(f"[{TAG}] The walk '{self.walk_preset_name}' is missing or empty - record it on the Others page "
                  f"(Falcon).")
            return _halt("FALCON NPC WALK MISSING")
        time.sleep(0.4)
        return True

    def _npc_session(self):
        """
        After E: does whatever the screen asks for until the NPC's buttons show nothing left to hand in.
        True (done) / None (the NPC never answered) / False (stuck) / "RECONNECTED".
        """
        self._phase("AT THE BROKEN FALCON", "#f9a825")
        deadline = time.time() + NPC_SECONDS
        last_seen = time.time()
        answered = clicked_blind = False
        presses = 0
        handed = []
        tries = {}
        while not config.STOP_REQUESTED and time.time() < deadline:
            shot = capture_screen()
            if handle_disconnect_if_present(shot):
                return "RECONNECTED"

            acted = True
            restart = _find(config.FALCON_RESTART_QUEST_BTN, shot)
            buttons = {} if restart else read_buttons(shot)
            if restart:
                print(f"[{TAG}] Restarting the quest.")
                click_until_gone(config.FALCON_RESTART_QUEST_BTN, restart, "falcon_restart_quest")
            elif buttons:
                time.sleep(0.5)                         # the buttons fade in: judge their colour once settled
                buttons = read_buttons(capture_screen())
                if not buttons:
                    continue
                ready = [s for s in self.souls if buttons.get(s, ("grey",))[0] == "ready"]
                if not ready:
                    return self._leave_npc(handed)
                soul = ready[0]
                tries[soul] = tries.get(soul, 0) + 1
                if tries[soul] > 3:
                    path = health.save_debug_screenshot("falcon_hand_in_failed")
                    print(f"[{TAG}] Handing in the {_label(soul)} doesn't work (screen saved: {path}).")
                    return False
                x, y = buttons[soul][1]
                print(f"[{TAG}] Handing in the {_label(soul)} at ({x}, {y}).")
                click_at(x, y)
                time.sleep(1.2)
                if not read_buttons(capture_screen()):
                    handed.append(soul)
                    tries[soul] = 0
                    self._handed_in(soul)
            elif self._advance_dialogue(shot):
                pass
            elif dismiss_click_anywhere_if_present(shot):
                pass
            elif _find(config.SHO_OBTAINED_TITLE, shot):
                click_at(config.ANTI_IDLE_X, config.ANTI_IDLE_Y)
            elif answered and _find_any(_CLOSES, shot)[1]:
                template, close = _find_any(_CLOSES, shot)
                print(f"[{TAG}] Closing the quest window.")
                click_until_gone(template, close, "falcon_close_quests")
            else:
                acted = False

            if acted:
                answered = True
                clicked_blind = False
                presses = 0
                last_seen = time.time()
                time.sleep(0.6)
                continue
            idle = time.time() - last_seen
            if answered and not clicked_blind and idle >= NPC_IDLE_CLICK:
                # "Click anywhere" after a hand-in or a restart.
                clicked_blind = True
                click_at(config.ANTI_IDLE_X, config.ANTI_IDLE_Y)
            elif idle >= NPC_IDLE_E:
                if presses >= (NPC_MAX_E if answered else 1):
                    break
                presses += 1
                last_seen = time.time()
                print(f"[{TAG}] Pressing E again.")
                _press_e()
            time.sleep(0.4)
        if config.STOP_REQUESTED:
            return False
        if not answered:
            return None
        path = health.save_debug_screenshot("falcon_npc_stuck")
        print(f"[{TAG}] The Broken Falcon stopped answering (screen saved: {path}).")
        # Handed in: the souls are counted again anyway and the next visit restarts the quest.
        return True if handed else False

    @staticmethod
    def _advance_dialogue(shot):
        line = _find_any(_DIALOGUES, shot)[1]
        if not line:
            return False
        click_at(line[0], line[1])
        return True

    def _handed_in(self, soul):
        _STATE[soul] = max(0, (_STATE[soul] or 0) - config.FALCON_SOULS_NEEDED)
        _save_state()
        self._read[soul] = _STATE[soul]
        self._check_now = True
        self._counted.discard(soul)
        self._before_match = None
        SESSION.falcon_quest()
        print(f"[{TAG}] {config.FALCON_SOULS_NEEDED} {_label(soul)} HANDED IN! ({SESSION.falcons} this run)")
        try:
            from modules import notify
            notify.send(f"{config.FALCON_SOULS_NEEDED} {_label(soul)} handed in at the Broken Falcon.",
                        category="milestones", title="Falcon quest done", good=True,
                        image_bytes=health.jpg_bytes(capture_screen()))
        except Exception as e:
            print(f"[notify] Couldn't send the Falcon message: {e}")

    def _leave_npc(self, handed):
        """Nothing (more) to hand in: Leave. Counts the souls again if the NPC disagreed with the count."""
        leave = _find(config.SHO_LEAVE_BTN)
        if leave:
            click_until_gone(config.SHO_LEAVE_BTN, leave, "falcon_leave_npc")
            time.sleep(0.8)
        if handed or self._target() is not None:
            print(f"[{TAG}] Both buttons are grey - back to farming.")
            return True
        path = health.save_debug_screenshot("falcon_not_enough_souls")
        print(f"[{TAG}] The buttons are grey although the count says {self._progress()} (screen saved: {path}) - "
              f"counting again.")
        self._trust_guess = False
        self._counted.clear()
        result = self._count_souls(self.souls)
        if result is not True:
            return result
        if self._target() is not None:
            return True
        print(f"[{TAG}] The Items window shows enough souls but the Broken Falcon's buttons read as grey - stopping "
              f"instead of going back and forth. Please send the falcon_not_enough_souls screenshot.")
        return _halt("FALCON BUTTONS STAY GREY")
