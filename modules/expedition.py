# modules/expedition.py
"""
Expeditions: lobby navigation, the pre-start routine, and the in-run loop.

The flow, as described by the player (2026-09-13):

  Lobby:     Play -> Expeditions card -> expedition map card -> Increase Difficulty
             (difficulty - 1 clicks, on the spot found before the first click, since
             the button's background changes colour once clicked) -> Select Stage ->
             Start. Repeat Stage keeps the difficulty, so this only runs from the lobby.

  Pre-start: Expedition Map -> pick the route for the chosen material -> Back ->
             anchor camera -> unit macro ONCE -> Start Game -> Continue, Continue.

  In run:    react to whatever appears -
               Select an upgrade!   -> click the middle of the screen (cards barely matter)
               Continue popup       -> first one after Start Game: Continue.
                                       Checkpoint (Extract visible): Continue, or Extract
                                       at config.EXPEDITION_EXTRACT_AT_CHECKPOINT.
                                       Encounter (no Extract / Encounter signal): Continue.
                                       Each is followed by a second confirm button.
               Start Game           -> (defense nodes) if unit cards are in the hotbar,
                                       replay the macro once; then click it
               Repeat Stage         -> run over; back to pre-start

Units: the macro plays once before the run starts. Reaching a defense point can remove
some placed units - they go back into the hotbar - so before every later Start Game the
hotbar is checked for unit cards (their "Lvl" tag) and the macro replays only if any
are there. Replaying unconditionally worked but cost ~40s per defense for nothing when
every unit was still on the field (the macro replays at its recorded pace).

The check looks only at the thin row where the cards' "Lvl" tags sit, and counts them. It used
to search the whole bottom of the screen, where the "Payload Lvl 4" text under an EMPTY hotbar
scored 0.64-0.68 and passed for a unit: the macro then replayed twice before every Start Game.

Every non-user failure path goes through _halt(), which sets config.STUCK_DETECTED -
the rule that stops a real problem from being reported as a clean "Run finished".
"""
import time

import cv2

import config
from vision import capture_screen, find_template, _load_template
from input_controller import click_at, anchor_camera
from modules.polling import poll_until, target, settle_match, click_until_gone, click_stage_button
from modules.gamemode_select import click_play, _wait_and_click, _run_steps, _sweep_carousel
from modules.match_start import click_start_party
from modules.stage_player import play_preset
from modules.stats import SESSION
from modules import expedition_map, health

# A Continue popup seen again, with no frame in between that lacked one, is the SAME
# popup (the click didn't register, or it is fading out) and must not be counted twice.
# The "no frame in between" part is what decides it - see play_run() and
# _on_quiet_tick(), which forget the last popup the moment any other screen shows. A
# time window alone was tried first and was wrong: a scripted run showed a fast
# encounter right after the start popup being mistaken for it, which would have shifted
# every checkpoint by one. This is only the outer bound for that memory.
SAME_POPUP_SECONDS = 60.0

# Debug screenshots of Continue popups, per kind ("start"/"checkpoint"/"encounter"),
# per session - see _handle_continue_popup().
POPUP_DEBUG_MAX_PER_KIND = 3
_popup_debug_saved = {}

# Hotbar unit check (see the module docstring). Measured at 1600x900: the tags sit at y 766-769 and
# score 0.84-0.89 at 0.80-0.85 of the sample's size; an empty bar gives 0.50 at most in that row.
UNIT_TAG_MIN_CONFIDENCE = 0.72
UNIT_TAG_SCALES = (0.80, 0.85, 0.90, 1.00)
UNIT_TAG_ROW = (300, 755, 1300, 800)   # x0, y0, x1, y1 - stops above the "Payload Lvl" text (y 864)
UNIT_SLOT_PITCH = 96                   # px from one card to the next
UNIT_CHECK_LOOKS = 4              # captures at most, until two in a row agree
# A reading this close to the line saves the frame (at most UNIT_CHECK_DEBUG_MAX per
# session) so the threshold can be tuned from what the bot actually saw.
UNIT_CHECK_DEBUG_ZONE = (0.60, 0.80)
UNIT_CHECK_DEBUG_MAX = 10
# Units still in the hotbar before Start Game: the macro is replayed this many times at most, and
# only for as long as each replay places something.
UNIT_REPLAYS_MAX = 2
# Start Game: how long to wait for it before a run, and how many times it's clicked and checked.
START_GAME_WAIT = 20.0
START_ROUNDS = 3
# Waiting for the stage with only its Auto Play toggle up this long: the run began by itself.
AUTO_START_WAIT = 40.0
# Nothing at all seen for this long during a run: the middle of the screen is clicked once, which
# picks an upgrade card if one is up that wasn't recognised. Again no sooner than this.
QUIET_RESCUE_SECONDS = 180.0
# Nothing recognised AND the wave / enemies / units counters not moving for this long: stuck. A long
# wave keeps those counters moving, so it isn't mistaken for this.
FROZEN_SECONDS = 480.0
# A button that keeps being seen while no click on it works, for this long: stuck.
REFUSED_SECONDS = 180.0
HUD_REGION = (520, 18, 1080, 48)       # x0, y0, x1, y1 - the counters along the top
HUD_TIME_X = (800, 935)                # the clock among them: it ticks regardless, so it's ignored
HUD_MIN_CHANGED = 8                    # pixels of white text that must differ to count as moving


def _px(value):
    """Reference px -> pixels in the current screenshot."""
    return int(round(value * config.render_scale()))


def _count_unit_tags(screenshot):
    """(cards still in the hotbar, best "Lvl" tag score) - one tag per card, in the tags' row only."""
    try:
        tag = _load_template(config.EXP_UNIT_LVL_TAG)
    except FileNotFoundError:
        print(f"[Expedition] Missing template {config.EXP_UNIT_LVL_TAG}.")
        return 0, 0.0
    x0, y0, x1, y1 = (_px(v) for v in UNIT_TAG_ROW)
    row = screenshot[y0:y1, x0:x1]
    best, counted = 0.0, 0
    for scale in UNIT_TAG_SCALES:
        t = tag if scale == 1.0 else cv2.resize(tag, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        if t.shape[0] > row.shape[0] or t.shape[1] > row.shape[1]:
            continue
        columns = cv2.matchTemplate(row, t, cv2.TM_CCOEFF_NORMED).max(axis=0)
        best = max(best, float(columns.max()))
        found = 0
        while columns.max() >= UNIT_TAG_MIN_CONFIDENCE:
            found += 1
            x = int(columns.argmax())
            half = _px(UNIT_SLOT_PITCH * 0.6)
            columns[max(0, x - half):x + half] = 0.0
        counted = max(counted, found)
    return counted, best


def _hud_text(screenshot):
    """The white text of the wave / enemies / units counters, as a mask without the clock."""
    x0, y0, x1, y1 = (_px(v) for v in HUD_REGION)
    mask = screenshot[y0:y1, x0:x1].min(axis=2) > 200
    mask[:, _px(HUD_TIME_X[0]) - x0:_px(HUD_TIME_X[1]) - x0] = False
    return mask


def _halt(reason):
    """Stops the run as a fault (not a user stop), unless the user already stopped it."""
    if not config.STOP_REQUESTED:
        config.STUCK_DETECTED = reason
    config.STOP_REQUESTED = True
    return False


def _find(template, screenshot=None, debug_label=None):
    shot = screenshot if screenshot is not None else capture_screen()
    return find_template(shot, template, config.MATCH_THRESHOLD, debug_label=debug_label)


# --- Lobby navigation ----------------------------------------------------------------

# Scroll anchors for click_expeditions_card()'s carousel-sweep fallback: any OTHER
# mode card that's actually on screen (see gamemode_select._carousel_anchor()).
# Expeditions was added to this row after Story/Raid/Challenge and can sit further
# along it - a smaller window or a different card order can leave it scrolled out of
# view by default, which those three were never seen to need a sweep for.
_MODE_CARD_ANCHORS = {
    "story": {"template": config.STORY_CARD, "enabled": True},
    "raid": {"template": config.RAID_CARD, "enabled": True},
    "challenge": {"template": config.CHALLENGE_CARD, "enabled": True},
    "bossrush": {"template": config.BOSSRUSH_CARD, "enabled": True},
}


def click_expeditions_card():
    """
    The lobby's Expeditions mode card. Same _wait_and_click every other mode card
    uses; if that plain check times out, falls back to sweeping the mode-card row
    the same way click_map()/click_raid() sweep their own carousels, in case
    Expeditions simply isn't scrolled into view on this screen. Reported live as
    "presses Play and does nothing else" - the same symptom a card sitting off the
    right edge of the row would produce.
    """
    result = _wait_and_click(config.EXPEDITIONS_CARD, "click_expeditions_card", recover_leftover_party=True)
    if result is not False or config.STOP_REQUESTED:
        return result

    print("[Expedition] Expeditions card not found where expected - checking whether it needs scrolling into view...")
    match = _sweep_carousel(config.EXPEDITIONS_CARD, "click_expeditions_card", _MODE_CARD_ANCHORS, "expeditions")
    if not match:
        health.report_missing_template(capture_screen(), "click_expeditions_card", config.EXPEDITIONS_CARD)
        return False

    match = settle_match(config.EXPEDITIONS_CARD, match, "click_expeditions_card") or match
    x, y, conf = match
    print(f"[Expedition] Found the Expeditions card at ({x}, {y}) after scrolling, confidence={conf:.2f} - clicking.")
    click_at(x, y)
    time.sleep(0.8)
    return True


def click_expedition(expedition_key):
    data = config.EXPEDITIONS.get(expedition_key)
    if not data or not data["enabled"]:
        print(f"[Expedition] Unknown or disabled expedition '{expedition_key}'.")
        return False

    template, label = data["template"], f"expedition_{expedition_key}"
    result = poll_until([target(template, "FOUND", debug_label=label)],
                        interval=0.5, label=label, timeout=5.0, stuck_timeout=None)
    if result in ("RECONNECTED", False):
        return result

    match = _find(template) if result == "FOUND" else None
    if not match:
        match = _sweep_carousel(template, label, config.EXPEDITIONS, expedition_key)
    if not match:
        print(f"[Expedition] Could not find the '{data['label']}' card.")
        health.report_missing_template(capture_screen(), label, template)
        return False

    match = settle_match(template, match, label) or match
    x, y, conf = match
    print(f"[Expedition] Clicking '{data['label']}' at ({x}, {y}), confidence={conf:.2f}.")
    click_at(x, y)
    time.sleep(0.8)
    return True


def set_difficulty(difficulty):
    """
    Difficulty N = N-1 clicks on Increase Difficulty. The button is located ONCE and
    that same spot is clicked each time: its background changes colour after a click,
    which can make a fresh match miss it.
    """
    clicks = max(0, int(difficulty) - 1)
    if clicks == 0:
        return True

    result = poll_until([target(config.EXP_INCREASE_DIFFICULTY, "FOUND", debug_label="increase_difficulty")],
                        interval=0.5, label="increase_difficulty", timeout=6.0, stuck_timeout=None)
    if result in ("RECONNECTED", False):
        return result
    match = _find(config.EXP_INCREASE_DIFFICULTY) if result == "FOUND" else None
    if not match:
        print("[Expedition] Could not find the Increase Difficulty button.")
        health.report_missing_template(capture_screen(), "increase_difficulty", config.EXP_INCREASE_DIFFICULTY)
        return False

    # Settled before the first click only - after that the same spot is reused on purpose.
    match = settle_match(config.EXP_INCREASE_DIFFICULTY, match, "increase_difficulty") or match
    x, y, conf = match
    print(f"[Expedition] Increase Difficulty at ({x}, {y}), confidence={conf:.2f} - "
          f"clicking {clicks}x for difficulty {difficulty}.")
    for _ in range(clicks):
        if config.STOP_REQUESTED:
            return False
        click_at(x, y)
        time.sleep(0.5)
    return True


def click_expedition_select_stage():
    return _wait_and_click(config.EXP_SELECT_STAGE_BTN, "click_expedition_select_stage")


def click_expedition_start():
    """The party screen's Start - same button as Story/Raids/Portals."""
    result = poll_until([target(config.START_PARTY_BTN, True, debug_label="start_party_btn")],
                        interval=0.5, label="expedition_start", timeout=config.TIMEOUT_SECONDS,
                        stuck_timeout=None)
    if result in ("RECONNECTED", False):
        return result
    if result == "TIMEOUT":
        print("[Expedition] The Start button never appeared after Select Stage.")
        return False
    return click_start_party()


def run_expedition_flow(expedition_key, difficulty):
    """Lobby -> party screen -> Start. True / False / "RECONNECTED"."""
    return _run_steps([
        click_play,
        click_expeditions_card,
        lambda: click_expedition(expedition_key),
        lambda: set_difficulty(difficulty),
        click_expedition_select_stage,
        click_expedition_start,
    ])


# --- The run -------------------------------------------------------------------------

class ExpeditionRunner:
    def __init__(self, expedition_key, difficulty, material, preset_name, set_phase=None,
                 zoom_out_steps=None):
        self.expedition_key = expedition_key
        self.zoom_out_steps = zoom_out_steps
        self.difficulty = difficulty
        self.material = material
        self.preset_name = preset_name
        self.set_phase = set_phase
        self.consecutive_defeats = 0
        self._unit_debug_saved = 0
        self._reset_run_state()

    def _reset_run_state(self):
        self.checkpoints = 0
        self.start_popup_pending = False
        self.extracted = False
        self.defeat_counted = False
        self._last_popup_at = 0.0
        self._last_popup_kind = None
        # Last time a click actually took (or a run event was handled). The per-poll stuck
        # timer restarts every time a popup is seen, so a button that is seen but never
        # responds would otherwise be retried forever - see play_run().
        self._last_progress = time.time()
        self._last_rescue = time.time()
        self._last_moving = time.time()      # last time the counters at the top changed
        self._hud = None
        self._refused_since = None           # since when a button has been up that no click works on

    def _phase(self, text, color="#4fc3f7"):
        if self.set_phase:
            self.set_phase(text, color)

    # State detection when the bot is started somewhere other than the lobby.
    def detect_state(self, screenshot):
        if find_template(screenshot, config.PLAY_BTN, config.MATCH_THRESHOLD):
            return "LOBBY"
        if find_template(screenshot, config.EXP_REPEAT_STAGE_BTN, config.MATCH_THRESHOLD):
            return "REPEAT"
        if (find_template(screenshot, config.START_GAME_BTN, config.MATCH_THRESHOLD)
                and find_template(screenshot, config.EXP_MAP_BTN, config.MATCH_THRESHOLD)):
            return "PRESTART"
        return "INRUN"

    def click_repeat_if_present(self):
        """True once Repeat Stage is confirmed gone (clicked, or was never there to begin with -
        nothing to do isn't a failure). "RECONNECTED" after leaving a server that wouldn't repeat
        it. False if neither worked."""
        match = _find(config.EXP_REPEAT_STAGE_BTN)
        if not match:
            return True
        clicked = click_stage_button(config.EXP_REPEAT_STAGE_BTN, match, "expedition_repeat", clicks=2)
        time.sleep(1.0)
        return clicked

    def navigate(self):
        self._phase("NAVIGATING MENUS")
        label = config.EXPEDITIONS[self.expedition_key]["label"]
        print(f"[Expedition] Navigating to {label} (difficulty {self.difficulty})...")
        return run_expedition_flow(self.expedition_key, self.difficulty)

    # --- units ---------------------------------------------------------------------
    def _units_left(self):
        """How many unit cards are still in the hotbar."""
        # A card takes a moment to leave the bar after the last placement.
        time.sleep(0.4 * config.SLOWNESS)
        previous, count, best, shot = None, 0, 0.0, None
        for _ in range(UNIT_CHECK_LOOKS):
            shot = capture_screen()
            count, best = _count_unit_tags(shot)
            if count == previous:
                break
            previous = count
            time.sleep(0.3)

        print(f"[Expedition] Unit cards in the hotbar: {count} "
              f"(Lvl tag confidence {best:.2f}, need {UNIT_TAG_MIN_CONFIDENCE:.2f}).")
        if (UNIT_CHECK_DEBUG_ZONE[0] <= best <= UNIT_CHECK_DEBUG_ZONE[1]
                and self._unit_debug_saved < UNIT_CHECK_DEBUG_MAX):
            self._unit_debug_saved += 1
            path = health.save_debug_screenshot(f"expedition_unit_check_{best:.2f}", shot)
            print(f"[Expedition] That reading is close to the line - saved the frame for tuning: {path}")
        return count

    def _play_unit_macro(self):
        """Plays the unit macro once. True / False / "RECONNECTED"."""
        self._phase("PLACING UNITS", "#2e7d32")
        print(f"[Expedition] Playing unit macro '{self.preset_name}'.")
        result = play_preset(config.EXPEDITION_PRESET_LOCATION, config.EXPEDITION_PRESET_VARIANT,
                             self.preset_name)
        if result == "RECONNECTED" or result is True:
            return result
        if config.STOP_REQUESTED:
            return False
        print(f"[Expedition] The unit macro '{self.preset_name}' is missing or empty - "
              f"record it first (F8 in-game).")
        return _halt("UNIT MACRO MISSING")

    def _ensure_units_placed(self):
        """
        Before Start Game: units still in the hotbar get the macro replayed, up to UNIT_REPLAYS_MAX
        times. A replay that places nothing is the last one (no money, or the spot is taken: playing
        the same clicks again changes nothing) and the run starts with the units it has.
        True / False / "RECONNECTED".
        """
        left = self._units_left()
        for replay in range(1, UNIT_REPLAYS_MAX + 1):
            if config.STOP_REQUESTED:
                return False
            if not left:
                return True
            print(f"[Expedition] {left} unit card(s) still in the hotbar - replaying the macro "
                  f"({replay}/{UNIT_REPLAYS_MAX}).")
            outcome = self._play_unit_macro()
            if outcome is not True:
                return outcome
            before, left = left, self._units_left()
            if left >= before:
                print("[Expedition] The replay placed nothing new - not repeating it.")
                break
        if left:
            path = health.save_debug_screenshot("expedition_units_not_placed")
            print(f"[Expedition] WARNING: {left} unit card(s) couldn't be placed (screen saved: {path}) - "
                  f"starting anyway.")
        return True

    @staticmethod
    def _stage_running(shot):
        """True if the stage's Auto Play toggle is up with no pre-start button: the run has begun."""
        pre_start = _find(config.EXP_MAP_BTN, shot) or _find(config.START_GAME_BTN, shot)
        on_stage = _find(config.AUTOPLAY_ON_BTN, shot) or _find(config.AUTOPLAY_OFF_BTN, shot)
        return bool(on_stage and not pre_start)

    def _click_start_game(self, timeout):
        """
        Waits for Start Game and clicks it, checking each time that it went away and trying again
        up to START_ROUNDS times. True / False / "RECONNECTED" / "TIMEOUT" (never seen) / "NOT_TAKEN".
        """
        result = poll_until([target(config.START_GAME_BTN, True, debug_label="start_game_btn")],
                            interval=0.5, label="expedition_start_game", timeout=timeout, stuck_timeout=None)
        if result is not True:
            return result
        for attempt in range(1, START_ROUNDS + 1):
            match = _find(config.START_GAME_BTN)
            if not match:
                return True                       # gone: it took (or the game began by itself)
            match = settle_match(config.START_GAME_BTN, match, "expedition_start_game") or match
            click_until_gone(config.START_GAME_BTN, match, "expedition_start_game", clicks=2 if attempt == 1 else 1)
            if config.STOP_REQUESTED:
                return False
            time.sleep(1.0 * config.SLOWNESS)
            if not _find(config.START_GAME_BTN):
                return True
            print(f"[Expedition] Start Game is still up after clicking (try {attempt}/{START_ROUNDS}).")
        path = health.save_debug_screenshot("expedition_start_not_taken")
        print(f"[Expedition] Start Game still won't take (screen saved: {path}) - carrying on, "
              f"the run loop presses it again whenever it sees it.")
        return "NOT_TAKEN"

    # --- pre-start -----------------------------------------------------------------
    def prepare_and_start(self):
        """Stage load -> route -> camera -> units -> Start Game. True / False / "RECONNECTED"."""
        self._reset_run_state()

        self._phase("WAITING FOR STAGE")
        print("[Expedition] Waiting for the stage to load (Expedition Map button)...")
        # With the game's Auto Start on, the run begins by itself: the pre-start buttons come and
        # go, or never show. The stage's Auto Play toggle up with neither of them says it began.
        started = {"streak": 0, "gone": False, "since": time.time()}

        def auto_started(shot):
            on_stage = _find(config.AUTOPLAY_ON_BTN, shot) or _find(config.AUTOPLAY_OFF_BTN, shot)
            if not on_stage:
                started["gone"], started["streak"] = True, 0      # the old stage's UI left: loading
                return None
            started["streak"] += 1
            # After a Repeat Stage the old UI never leaves, so a long wait counts too.
            long_wait = time.time() - started["since"] >= AUTO_START_WAIT
            return "AUTO_STARTED" if started["streak"] >= 3 and (started["gone"] or long_wait) else None

        result = poll_until([target(config.EXP_MAP_BTN, "PRESTART", debug_label="expedition_map_btn"),
                             target(config.START_GAME_BTN, "PRESTART", debug_label="expedition_start_up")],
                            interval=1.0, label="expedition_stage_load", custom_check=auto_started,
                            stuck_timeout=config.STUCK_TIMEOUT_MENU, lobby_grace=25.0)
        if result not in ("PRESTART", "AUTO_STARTED"):
            return result
        auto = result == "AUTO_STARTED"
        if auto:
            print("[Expedition] The stage is already running (the game's Auto Start is on) - placing the "
                  "units now.")
        time.sleep(1.0)

        if auto:
            print("[Expedition] Skipping the route (the run began before it could be picked).")
        elif self.material != config.EXPEDITION_RANDOM_MATERIAL:
            self._phase("PICKING ROUTE", "#2e7d32")
            opened = expedition_map.open_map()
            if opened in ("RECONNECTED", False):
                return opened
            if opened == "NOT_OPENED":
                path = health.save_debug_screenshot("expedition_map_not_opened")
                print(f"[Expedition] WARNING: the Expedition Map didn't open - playing the default "
                      f"route this run (screen saved: {path}).")
            else:
                if not expedition_map.choose_route(self.material):
                    return False
                if not expedition_map.close_map():
                    health.save_debug_screenshot("expedition_map_stuck_open")
                    print("[Expedition] The Expedition Map wouldn't close.")
                    return _halt("EXPEDITION MAP WOULD NOT CLOSE")
        else:
            print("[Expedition] Material is Random - skipping route picking.")

        if config.STOP_REQUESTED:
            return False
        self._phase("ANCHORING CAMERA")
        anchor_camera(zoom_out_steps=self.zoom_out_steps)

        result = self._play_unit_macro()
        if result is not True:
            return result
        result = self._ensure_units_placed()
        if result is not True:
            return result

        self._phase("STARTING RUN")
        result = self._click_start_game(timeout=3.0 if auto else START_GAME_WAIT)
        if result in ("RECONNECTED", False):
            return result
        if result == "TIMEOUT":
            shot = capture_screen()
            if self._stage_running(shot):
                print("[Expedition] No Start Game to press - the run has begun (Auto Start, or the macro "
                      "pressed it).")
            else:
                path = health.save_debug_screenshot("expedition_no_start_game")
                print(f"[Expedition] WARNING: Start Game never appeared (screen saved: {path}) - carrying on "
                      f"and watching the run; the run loop presses it if it shows up.")
        elif result is True:
            print("[Expedition] Start Game clicked.")

        SESSION.match_started()
        self.start_popup_pending = True
        return True

    # --- in run --------------------------------------------------------------------
    def _on_extracted(self):
        if self.extracted:
            return
        self.extracted = True
        self.consecutive_defeats = 0
        SESSION.victory()
        print("[Expedition] Extracted - run complete.")

    def _press(self, button_template, match, confirm_template, name, on_confirmed=None):
        """
        Clicks a popup button, then its second confirm button - each only once it has
        stopped moving, and each re-clicked if the click didn't take.
        """
        if click_until_gone(button_template, match, f"expedition_{name}", success_template=confirm_template):
            self._last_progress = time.time()
        if config.STOP_REQUESTED:
            return False

        result = poll_until([target(confirm_template, True, debug_label=f"after_{name}")],
                            interval=0.3, label=f"expedition_after_{name}", timeout=6.0, stuck_timeout=None)
        if result in ("RECONNECTED", False):
            return result
        if result == "TIMEOUT":
            key = f"no_confirm_after_{name}"
            path = None
            if _popup_debug_saved.get(key, 0) < POPUP_DEBUG_MAX_PER_KIND:
                _popup_debug_saved[key] = _popup_debug_saved.get(key, 0) + 1
                path = health.save_debug_screenshot(f"expedition_{key}")
            print(f"[Expedition] No second '{name}' button appeared"
                  + (f" (screen saved: {path})" if path else "")
                  + " - the run loop will click it if it shows up late.")
        else:
            confirm = _find(confirm_template)
            if confirm is None or click_until_gone(confirm_template, confirm, f"expedition_after_{name}"):
                # Confirmed, so this popup is finished: the next Continue seen is a new
                # popup even if it shows up immediately. A scripted run had a checkpoint
                # right after an encounter's confirm, and without this it was taken for
                # that same encounter - which shifts every later checkpoint by one.
                self._last_popup_kind = None
                self._last_progress = time.time()
            if config.STOP_REQUESTED:
                return False
            if on_confirmed:
                on_confirmed()
        time.sleep(1.0)
        return True

    def _handle_continue_popup(self):
        shot = capture_screen()
        cont = _find(config.EXP_CONTINUE_BTN, shot)
        if not cont:
            return True
        extract = _find(config.EXP_EXTRACT_BTN, shot)
        encounter = _find(config.EXP_ENCOUNTER_SIGNAL, shot) or _find(config.EXP_ENCOUNTER_BAR, shot)
        now = time.time()

        same_popup = bool(self._last_popup_kind and now - self._last_popup_at < SAME_POPUP_SECONDS)
        if same_popup:
            kind = self._last_popup_kind          # same popup as a moment ago - don't recount
        elif self.start_popup_pending:
            self.start_popup_pending = False
            kind = "start"
        elif extract and not encounter:
            self.checkpoints += 1
            kind = "checkpoint"
        else:
            kind = "encounter"
        self._last_popup_kind, self._last_popup_at = kind, now

        # What each popup was read as, and why - an encounter that got stuck (reported
        # 2026-09-28, no log of it) can't be diagnosed without this. The first few of
        # each kind also save the screen.
        if not same_popup:
            path = None
            if _popup_debug_saved.get(kind, 0) < POPUP_DEBUG_MAX_PER_KIND:
                _popup_debug_saved[kind] = _popup_debug_saved.get(kind, 0) + 1
                path = health.save_debug_screenshot(f"expedition_popup_{kind}")
            print(f"[Expedition] Continue popup read as '{kind}' (Extract button: {'yes' if extract else 'no'}, "
                  f"encounter signal: {'yes' if encounter else 'no'})"
                  + (f" - screen saved: {path}" if path else "") + ".")
        else:
            print(f"[Expedition] Same '{kind}' popup still up - pressing Continue again.")

        if kind == "checkpoint" and extract and self.checkpoints >= config.EXPEDITION_EXTRACT_AT_CHECKPOINT:
            print(f"[Expedition] Checkpoint {self.checkpoints} - extracting.")
            self._phase("EXTRACTING", "#2e7d32")
            return self._press(config.EXP_EXTRACT_BTN, extract, config.EXP_AFTER_EXTRACT_BTN, "extract",
                               on_confirmed=self._on_extracted)

        if kind == "checkpoint":
            print(f"[Expedition] Checkpoint {self.checkpoints} - continuing "
                  f"(extracting at {config.EXPEDITION_EXTRACT_AT_CHECKPOINT}).")
        elif kind == "start":
            print("[Expedition] Run start popup - continuing.")
        else:
            print("[Expedition] Encounter - continuing.")
        return self._press(config.EXP_CONTINUE_BTN, cont, config.EXP_AFTER_CONTINUE_BTN, "continue")

    def _on_quiet_tick(self, screenshot):
        """
        poll_until custom_check. It only runs on a tick where no target matched - so no
        Continue popup is up, and the next one seen is a new popup. Ends the poll with "RESCUE"
        (try a click in the middle) or "FROZEN" (stuck).
        """
        self._last_popup_kind = None
        self._refused_since = None
        now = time.time()
        hud = _hud_text(screenshot)
        if self._hud is None or self._hud.shape != hud.shape or (self._hud != hud).sum() >= HUD_MIN_CHANGED:
            self._hud, self._last_moving = hud, now
        if now - max(self._last_progress, self._last_moving) >= FROZEN_SECONDS:
            return "FROZEN"
        # Quiet for a long while: a screen may be up that no picture here recognises (an upgrade
        # card pick that changed look). The middle of the screen picks a card and does nothing else.
        if time.time() - max(self._last_progress, self._last_rescue) >= QUIET_RESCUE_SECONDS:
            return "RESCUE"
        return None

    def play_run(self):
        """
        Runs until Repeat Stage is clicked. Returns "REPEAT" / False / "RECONNECTED".
        """
        self._phase("RUNNING EXPEDITION", "#2e7d32")
        self._last_progress = self._last_moving = time.time()
        self._hud = self._refused_since = None
        seen_at, progress_then = None, 0.0      # when the last button was seen, and the progress so far
        targets = [
            target(config.EXP_SELECT_UPGRADE_TEXT, "UPGRADE"),
            target(config.EXP_CLOSE_BTN, "CLOSE"),
            target(config.EXP_CONTINUE_BTN, "CONTINUE"),
            target(config.EXP_AFTER_EXTRACT_BTN, "AFTER_EXTRACT"),
            target(config.EXP_AFTER_CONTINUE_BTN, "AFTER_CONTINUE"),
            target(config.START_GAME_BTN, "START_GAME"),
            target(config.EXP_REPEAT_STAGE_BTN, "REPEAT"),
            target(config.DEFEAT_TEXT, "DEFEAT"),
        ]

        while not config.STOP_REQUESTED:
            if time.time() - self._last_progress > config.EXPEDITION_STUCK_TIMEOUT:
                path = health.save_debug_screenshot("expedition_no_progress")
                print(f"[Expedition] Nothing has worked for {int(config.EXPEDITION_STUCK_TIMEOUT // 60)} "
                      f"minutes - buttons keep being seen but no click takes. Stopping "
                      f"(screen saved: {path}).")
                return _halt("STUCK - BUTTONS NOT RESPONDING")
            if seen_at is not None:
                # The last round saw a button. Did anything come of it?
                if self._last_progress != progress_then:
                    self._refused_since = None
                elif self._refused_since is None:
                    self._refused_since = seen_at
                elif time.time() - self._refused_since > REFUSED_SECONDS:
                    path = health.save_debug_screenshot("expedition_buttons_refused")
                    print(f"[Expedition] A button has been up for {REFUSED_SECONDS / 60:.0f} minutes and no click "
                          f"on it works (screen saved: {path}).")
                    return _halt("STUCK - BUTTONS NOT RESPONDING")
            result = poll_until(targets, interval=1.0, label="expedition_run",
                                stuck_timeout=config.EXPEDITION_STUCK_TIMEOUT,
                                custom_check=self._on_quiet_tick, lobby_grace=8.0)
            if result in (False, "RECONNECTED"):
                return result
            if result != "CONTINUE":
                self._last_popup_kind = None  # a different screen: the old popup is gone
            seen_at, progress_then = None if result == "RESCUE" else time.time(), self._last_progress

            if result == "FROZEN":
                path = health.save_debug_screenshot("expedition_frozen")
                print(f"[Expedition] Nothing recognised and the wave/enemy counters haven't moved for "
                      f"{FROZEN_SECONDS / 60:.0f} minutes (screen saved: {path}).")
                return _halt("STUCK - EXPEDITION NOT MOVING")

            if result == "RESCUE":
                self._last_rescue = time.time()
                print(f"[Expedition] Nothing recognised for {QUIET_RESCUE_SECONDS / 60:.0f} minutes - "
                      f"clicking the middle of the screen in case an upgrade card is waiting.")
                click_at(config.REFERENCE_WIDTH // 2, config.REFERENCE_HEIGHT // 2)
                time.sleep(0.5)

            elif result == "UPGRADE":
                match = _find(config.EXP_SELECT_UPGRADE_TEXT)
                if match:
                    print("[Expedition] Upgrade cards - clicking the middle of the screen.")
                    if click_until_gone(config.EXP_SELECT_UPGRADE_TEXT, match, "expedition_upgrade",
                                        point=(config.REFERENCE_WIDTH // 2, config.REFERENCE_HEIGHT // 2)):
                        self._last_progress = time.time()
                    time.sleep(0.5)

            elif result == "CLOSE":
                match = _find(config.EXP_CLOSE_BTN)
                if match:
                    if click_until_gone(config.EXP_CLOSE_BTN, match, "expedition_close"):
                        self._last_progress = time.time()
                    time.sleep(0.5)

            elif result == "CONTINUE":
                outcome = self._handle_continue_popup()
                if outcome is not True:
                    return outcome
                self._phase("RUNNING EXPEDITION", "#2e7d32")

            elif result in ("AFTER_CONTINUE", "AFTER_EXTRACT"):
                template = config.EXP_AFTER_EXTRACT_BTN if result == "AFTER_EXTRACT" else config.EXP_AFTER_CONTINUE_BTN
                match = _find(template)
                if match:
                    if click_until_gone(template, match, f"expedition_{result.lower()}"):
                        self._last_progress = time.time()
                    if result == "AFTER_EXTRACT" and not config.STOP_REQUESTED:
                        self._on_extracted()
                    time.sleep(1.0)

            elif result == "START_GAME":
                # A Start Game after the run began (a defense node): reaching it can
                # remove placed units, which go back to the hotbar. Put them back
                # before the wave starts - but only if there is anything to put back.
                # Not again while the same Start Game is up refusing clicks.
                if self._refused_since is None:
                    outcome = self._ensure_units_placed()
                    if outcome is not True:
                        return outcome
                outcome = self._click_start_game(timeout=8.0)
                if outcome in (False, "RECONNECTED"):
                    return outcome
                if outcome != "NOT_TAKEN":
                    self._last_progress = time.time()
                self._phase("RUNNING EXPEDITION", "#2e7d32")

            elif result == "DEFEAT":
                if not self.defeat_counted:
                    self.defeat_counted = True
                    self._last_progress = time.time()
                    self.consecutive_defeats += 1
                    SESSION.defeat()
                    print(f"[Expedition] Defeat ({self.consecutive_defeats} in a row).")
                    if config.defeat_limit_reached(self.consecutive_defeats):
                        health.save_debug_screenshot("too_many_defeats")
                        print(f"[Expedition] {self.consecutive_defeats} defeats in a row - stopping; the "
                              f"unit macro can't hold this difficulty.")
                        return _halt("TOO MANY DEFEATS")
                time.sleep(2.0)

            elif result == "REPEAT":
                match = _find(config.EXP_REPEAT_STAGE_BTN)
                if match:
                    if not self.extracted and not self.defeat_counted:
                        print("[Expedition] Run ended without an extraction being seen.")
                    print("[Expedition] Repeat Stage available.")
                    # Deliberately NOT clicked here - see click_repeat_if_present() and
                    # engine.run_expedition()'s own comment on why. Clicking on the spot
                    # used to start loading a brand new stage before the run's own match
                    # limit was even checked - a Queue step whose limit landed right on
                    # this exact tick would then stop with that half-loaded stage still
                    # on screen, which modules/lobby.return_to_lobby() has no way to
                    # recognise (Repeat Stage - the one button it DOES know how to Exit
                    # from - was already gone, clicked out from under it). Leaving the
                    # click to the caller means a stopped run leaves Repeat Stage
                    # genuinely still there to be seen and exited normally.
                    return "REPEAT"

        return False
