# modules/gamemode_select.py
"""
Module 2: Gamemode + Map + Act selection.
Story's and Raids' map/act/difficulty selection is entirely vision-driven - every
click finds its target's artwork or icon on screen first (see
click_map/click_act/click_difficulty/click_raid/click_raid_difficulty below), rather
than clicking a fixed point measured on one reference screen. That's what keeps it
working across different resolutions and aspect ratios without per-machine
recalibration. Challenges still uses fixed coordinates for its categories/slots and
hasn't been converted yet.
"""
import time
import cv2
from vision import capture_screen, find_template
from input_controller import click_at, scroll_maps_right, scroll_maps_left
from modules.prompts import dismiss_click_anywhere_if_present, recover_from_leftover_party
from modules.polling import poll_until, target, settle_match
from modules import health
import config

def _wait_and_click(template_path, step_name, clicks=1, recover_leftover_party=False):
    """
    Shared poll-until-found-then-click. Bounded by config.TIMEOUT_SECONDS, so a
    missing button here is a normal negative result (the caller decides what it
    means) rather than a fault - which is why no stuck limit is layered on top.

    recover_leftover_party=True adds prompts.recover_from_leftover_party() as this
    poll's custom_check, re-clicking Play if it fires - only meaningful for the step
    right after click_play(), which is the one that can land on a stray party screen
    instead of the cards it expects.

    Returns True / False / "RECONNECTED".
    """
    custom_check = (lambda shot: recover_from_leftover_party(shot, click_play)) if recover_leftover_party else None
    result = poll_until(
        # debug_label makes find_template report its best confidence even on a failed
        # match. Without it a navigation step that never finds its button says only
        # "TIMEOUT", which cannot distinguish a stale template from a slightly strict
        # threshold from the window being scaled wrong - the three causes that look
        # identical from the outside and need completely different fixes.
        [target(template_path, True, click=True, clicks=clicks, debug_label=step_name)],
        interval=config.POLL_INTERVAL,
        label=step_name,
        timeout=config.TIMEOUT_SECONDS,
        stuck_timeout=None,
        custom_check=custom_check,
    )
    if result == "TIMEOUT":
        # Saved before any fallback scrolls the screen away: without this picture, a player's
        # report of "it can't select the mode" says nothing about what was actually showing.
        path = health.save_debug_screenshot(f"timeout_{step_name}")
        print(f"[{step_name}] TIMEOUT: template not found (screen saved: {path}).")
        return False
    return result

# Any one of these being on screen means the mode-card chooser is already up - see
# click_play()'s own tolerance for reaching it a different way (Change Gamemode,
# from the run queue - see modules/lobby.return_to_lobby()) below.
_MODE_CARD_TEMPLATES = (config.STORY_CARD, config.RAID_CARD, config.CHALLENGE_CARD, config.EXPEDITIONS_CARD,
                        config.BOSSRUSH_CARD)


def click_play():
    """
    Double-clicked: this is the very first click after leaving the GUI window, and the
    first click into an unfocused Roblox window often just focuses it instead of
    registering.

    Skipped entirely when the mode-card chooser is already open - the run queue can
    land here via Change Gamemode instead of a raw Play click (see
    modules/lobby.return_to_lobby()), and there is no Play button left to find at
    that point; clicking Play a second time from on top of the chooser has no target
    and would just waste this step's whole timeout before failing.
    """
    shot = capture_screen()
    if any(find_template(shot, t, config.MATCH_THRESHOLD) for t in _MODE_CARD_TEMPLATES):
        print("[click_play] The mode cards are already showing - not clicking Play again.")
        return True
    return _wait_and_click(config.PLAY_BTN, "click_play", clicks=2)

def click_play_small():
    """
    The Play button shown after backing out of a match via the victory-screen Exit
    button looks different (smaller) from the lobby's normal Play button.
    """
    return _wait_and_click(config.PLAY_SMALL_BTN, "click_play_small", clicks=2)

def click_story_card():
    return _wait_and_click(config.STORY_CARD, "click_story_card", recover_leftover_party=True)

# The map list, the act panel and the difficulty buttons slide in after the click that
# opens them. One look the instant after that click lost the race on slower PCs - the
# tile simply wasn't drawn yet - and failed the whole trip through the menus (Gem Farm's
# King's Tomb / Master especially). Each now gets this long to show up.
APPEAR_WAIT_SECONDS = 4.0


def _find_within(template, debug_label, seconds=APPEAR_WAIT_SECONDS):
    """find_template, looking again for up to `seconds` until it shows. Match or None."""
    deadline = time.time() + seconds
    while not config.STOP_REQUESTED:
        last = time.time() >= deadline
        # The best-confidence report only on the last look, not on every miss.
        match = find_template(capture_screen(), template, config.MATCH_THRESHOLD,
                              debug_label=debug_label if last else None)
        if match or last:
            return match
        time.sleep(0.3)
    return None

# One sweep step, in wheel notches. Smaller than a full page on purpose: the point is
# to never step over an entry, and the sweep stops itself the moment the list stops
# moving, so an over-small step costs a little time and an over-large one costs a map.
CAROUSEL_STEP_NOTCHES = 6
# Hard cap on sweep steps, so a carousel that somehow keeps changing can't loop forever.
CAROUSEL_MAX_STEPS = 12
# Mean per-pixel difference between two frames above which the screen is judged to
# have actually changed. Comfortably above camera/animation jitter, far below a real
# scroll.
CAROUSEL_MOVED_THRESHOLD = 1.0


def _frames_differ(before, after):
    if before is None or after is None or before.shape != after.shape:
        return True
    return float(cv2.absdiff(before, after).mean()) > CAROUSEL_MOVED_THRESHOLD


def _carousel_anchor(entries, exclude_key):
    """
    A REFERENCE-space point to park the cursor on before wheel-scrolling: the position
    of any OTHER entry's card that is currently on screen.

    The wheel goes to whatever is under the cursor, so this has to be over the
    carousel itself or the scroll does nothing at all. A card we can actually see is
    over it by definition, which a hand-measured constant only is until the game moves
    the row - that constant (config.MAP_CAROUSEL_HOVER_X/Y) is the fallback for when
    nothing at all is recognised, not the first choice.
    """
    shot = capture_screen()
    for key, data in entries.items():
        if key == exclude_key or not data.get("enabled"):
            continue
        hit = find_template(shot, data["template"], config.MATCH_THRESHOLD)
        if hit:
            return (hit[0], hit[1])
    return None


def _sweep_carousel(template, debug_label, entries, key):
    """
    Looks for `template` across the whole carousel: rewinds to the start, then steps
    towards the end, checking after every step.

    Replaces an earlier "scroll all the way one way, then all the way the other"
    which assumed exactly two pages - with a third page (or an entry sitting mid-way
    between the two extremes) the middle of the list was never looked at, and the
    only symptom was a plain "could not find" on a map that was simply off-view.

    Stops early when a scroll leaves the screen unchanged, which is what hitting the
    end of the list looks like from here - there's no scrollbar to read.
    Returns the match tuple, or None.
    """
    anchor = _carousel_anchor(entries, key)
    if anchor:
        print(f"[{debug_label}] Not in view - scrolling the carousel (cursor over a card at {anchor}).")
    else:
        anchor = (config.MAP_CAROUSEL_HOVER_X, config.MAP_CAROUSEL_HOVER_Y)
        print(f"[{debug_label}] Not in view, and no other card recognised either - scrolling with the "
              f"configured hover point {anchor}. If nothing scrolls, that point is the thing to "
              f"re-measure (tools/coord_finder.py).")

    scroll_maps_left(hover=anchor, notches=CAROUSEL_STEP_NOTCHES * CAROUSEL_MAX_STEPS)
    previous = capture_screen()

    for step in range(CAROUSEL_MAX_STEPS):
        match = find_template(previous, template, config.MATCH_THRESHOLD, debug_label=debug_label)
        if match:
            return match

        scroll_maps_right(hover=anchor, notches=CAROUSEL_STEP_NOTCHES)
        current = capture_screen()
        if not _frames_differ(previous, current):
            # Either the end of the list, or the wheel isn't reaching the carousel at
            # all - the two look identical from here, so say both.
            print(f"[{debug_label}] Carousel stopped moving after {step + 1} step(s) - either the end "
                  f"of the list, or the scroll isn't reaching it (cursor was at {anchor}).")
            return None
        previous = current

    return find_template(previous, template, config.MATCH_THRESHOLD, debug_label=debug_label)


def click_map(map_key):
    """
    Finds the map's card on the carousel and clicks it - no page/slot math, so the
    carousel can be reordered or start on any page without breaking this.
    """
    if config.STOP_REQUESTED:
        return False

    map_data = config.MAPS.get(map_key)
    if not map_data or not map_data["enabled"]:
        print(f"[click_map] Map '{map_key}' not enabled.")
        return False

    template = map_data["template"]
    debug_label = f"map_{map_key}"
    match = _find_within(template, debug_label, seconds=2.5)

    if not match:
        match = _sweep_carousel(template, debug_label, config.MAPS, map_key)

    if not match:
        print(f"[click_map] Could not find '{map_key}' on screen.")
        health.report_missing_template(capture_screen(), debug_label, template)
        return False

    # The carousel glides after a scroll - click where the card stops, not where it passed.
    match = settle_match(template, match, debug_label) or match
    x, y, confidence = match
    print(f"[click_map] Found '{map_key}' at ({x}, {y}), confidence={confidence:.2f} - clicking.")
    click_at(x, y)
    time.sleep(0.5)
    return True

# --- the act list ----------------------------------------------------------------
ACT_SCROLL_NOTCHES = 4           # per step: under a page, so no tile is stepped over
ACT_SCROLL_STEPS = 10
ACT_TO_END_NOTCHES = 40          # more than the whole list: lands on its end


def _act_looks(act_key):
    """The pictures one act tile can have: the usual one, and the selected look where it differs."""
    looks = [config.ACT_TEMPLATES[act_key]]
    selected = config.ACT_SELECTED_TEMPLATES.get(act_key)
    return looks + [selected] if selected else looks


def _find_act(looks, shot, debug_label=None):
    """(x, y, confidence, template) for the first of these pictures on screen, or None."""
    for template in looks:
        found = find_template(shot, template, config.MATCH_THRESHOLD, debug_label=debug_label)
        if found:
            return found + (template,)
    return None


def _act_anchor(shot, exclude):
    """A point on the act list to put the cursor on: any other act tile that's on screen."""
    for key, path in config.ACT_TEMPLATES.items():
        if key != exclude:
            hit = find_template(shot, path, config.MATCH_THRESHOLD)
            if hit:
                return (hit[0], hit[1])
    return config.ACT_LIST_HOVER


def _sweep_acts(act_key, looks, debug_label):
    """
    Scrolls the act list until the tile shows. The cursor goes on one of the list's own tiles,
    because the wheel goes to what's under it. Infinite and Master are at the end of the list, so
    those start from its end, the others from its start. Match or None.
    """
    anchor = _act_anchor(capture_screen(), act_key)
    to_end = act_key in ("infinite", "master")
    print(f"[{debug_label}] Not in view - scrolling the act list (cursor at {anchor}).")
    for forward in ((True, False) if to_end else (False, True)):
        (scroll_maps_right if forward else scroll_maps_left)(hover=anchor, notches=ACT_TO_END_NOTCHES)
        time.sleep(0.4 * config.SLOWNESS)
        previous = capture_screen()
        for _ in range(ACT_SCROLL_STEPS):
            if config.STOP_REQUESTED:
                return None
            match = _find_act(looks, previous)
            if match:
                return match
            # Away from the end it started at, a step at a time.
            (scroll_maps_left if forward else scroll_maps_right)(hover=anchor, notches=ACT_SCROLL_NOTCHES)
            time.sleep(0.3 * config.SLOWNESS)
            current = capture_screen()
            if not _frames_differ(previous, current):
                break                       # the other end of the list
            previous = current
        match = _find_act(looks, previous, debug_label=debug_label)
        if match:
            return match
    return None


def click_act(map_key, act_key):
    """
    Finds the act's numbered tile in the act list and clicks it. The template is
    cropped above the star row, so it matches the tile at any completion level -
    but it still requires the tile to actually be on screen, which a locked act
    normally is (just without stars yet), so this doesn't distinguish locked from
    unlocked. A locked act simply won't advance past this click; the Select Stage
    wait downstream will time out and report the failure.
    """
    if config.STOP_REQUESTED:
        return False

    template = config.ACT_TEMPLATES.get(act_key)
    if not template:
        print(f"[click_act] Unknown act key: '{act_key}'")
        return False

    debug_label = f"act_{act_key}"
    looks = _act_looks(act_key)
    match = _find_act(looks, capture_screen())
    if not match:
        # A quest adds Eclipse and Infernal tiles above Act 1, which pushes the end of the list
        # (Infinite, Master) off the panel: it has to be scrolled to.
        match = _find_act(looks, capture_screen()) or _sweep_acts(act_key, looks, debug_label)
    if not match:
        print(f"[click_act] Could not find '{act_key}' tile on screen.")
        health.report_missing_template(capture_screen(), debug_label, template)
        return False

    template = match[3]
    match = settle_match(template, match[:3], debug_label) or match[:3]
    x, y, confidence = match
    print(f"[click_act] Found '{act_key}' at ({x}, {y}), confidence={confidence:.2f} - clicking.")
    click_at(x, y)
    return True

def click_difficulty(difficulty):
    """Story stages only - finds and clicks the Normal or Hard difficulty button."""
    if config.STOP_REQUESTED:
        return False

    template = config.HARD_DIFFICULTY_TEMPLATE if difficulty == "hard" else config.NORMAL_DIFFICULTY_TEMPLATE
    debug_label = f"difficulty_{difficulty}"
    match = _find_within(template, debug_label)
    if not match:
        print(f"[click_difficulty] Could not find '{difficulty}' button on screen.")
        health.report_missing_template(capture_screen(), debug_label, template)
        return False

    match = settle_match(template, match, debug_label) or match
    x, y, confidence = match
    print(f"[click_difficulty] Found '{difficulty}' at ({x}, {y}), confidence={confidence:.2f} - clicking.")
    click_at(x, y)
    return True

def click_select_stage():
    return _wait_and_click(config.SELECT_STAGE_BTN, "click_select_stage")

def run_flow(map_key, act_key, difficulty="normal"):
    """Story flow. Returns True/False/"RECONNECTED" (propagated from any step that detects a disconnect)."""
    steps = [
        click_play,
        click_story_card,
        lambda: click_map(map_key),
        lambda: click_act(map_key, act_key),
        lambda: click_difficulty(difficulty),
        click_select_stage,
    ]
    return _run_steps(steps)

def click_raid_card():
    return _wait_and_click(config.RAID_CARD, "click_raid_card", recover_leftover_party=True)

def click_raid(raid_key):
    """
    Finds the raid's card art and clicks it - same approach as Story's click_map(),
    including the scroll-search: with a second raid now in the game, the carousel
    can scroll past one page just like Story's map list.
    """
    if config.STOP_REQUESTED:
        return False

    raid_data = config.RAIDS.get(raid_key)
    if not raid_data or not raid_data["enabled"]:
        print(f"[click_raid] Raid '{raid_key}' not enabled.")
        return False

    dismiss_click_anywhere_if_present(capture_screen())
    template = raid_data["template"]
    debug_label = f"raid_{raid_key}"
    match = find_template(capture_screen(), template, config.MATCH_THRESHOLD, debug_label=debug_label)

    if not match:
        match = _sweep_carousel(template, debug_label, config.RAIDS, raid_key)

    if not match:
        print(f"[click_raid] Could not find '{raid_key}' on screen.")
        health.report_missing_template(capture_screen(), debug_label, template)
        return False

    match = settle_match(template, match, debug_label) or match
    x, y, confidence = match
    print(f"[click_raid] Found '{raid_key}' at ({x}, {y}), confidence={confidence:.2f} - clicking.")
    click_at(x, y)
    return True

def click_raid_difficulty(difficulty):
    """Finds and clicks a raid's difficulty tile (1/2/3) - same approach as Story's click_act()."""
    if config.STOP_REQUESTED:
        return False

    template = config.RAID_DIFFICULTY_TEMPLATES.get(difficulty)
    if not template:
        print(f"[click_raid_difficulty] Unknown difficulty: '{difficulty}'")
        return False

    dismiss_click_anywhere_if_present(capture_screen())
    debug_label = f"raid_difficulty_{difficulty}"
    match = find_template(capture_screen(), template, config.MATCH_THRESHOLD, debug_label=debug_label)
    if not match:
        print(f"[click_raid_difficulty] Could not find difficulty '{difficulty}' tile on screen.")
        health.report_missing_template(capture_screen(), debug_label, template)
        return False

    match = settle_match(template, match, debug_label) or match
    x, y, confidence = match
    print(f"[click_raid_difficulty] Found difficulty '{difficulty}' at ({x}, {y}), confidence={confidence:.2f} - clicking.")
    click_at(x, y)
    return True

def _run_steps(steps):
    for step in steps:
        if config.STOP_REQUESTED:
            return False
        result = step()
        if result == "RECONNECTED":
            return "RECONNECTED"
        if not result:
            return False
    return True

def click_view_party():
    """
    "View Party" on the challenge's own victory screen - used to advance to a
    different challenge instead of repeating the same one.

    Confirmed live: clicked directly from the victory screen, this is what actually
    leads to Change Gamemode - no separate Exit/Close or Play Small click needed
    first. That two-step Exit-then-Play-Small route (and, before it, a blind fixed-
    coordinate "Exit" click) is what left both the standalone Challenges loop and
    the run queue unable to get past a finished challenge at all.
    """
    return _wait_and_click(config.VIEW_PARTY_BTN, "click_view_party")

def click_change_gamemode():
    """
    The button that returns from a specific gamemode's own screen to the general
    mode-card chooser. Two crops of it exist - config.CHANGE_GAMEMODE_BTN (the
    original) and config.CHANGE_GAMEMODE_QUEUE_BTN (captured later, for the run
    queue's own transition - see modules/lobby.return_to_lobby()) - tried together
    here since either one is the same button and whichever actually matches on a
    given screen should still get the click through.
    """
    result = poll_until(
        [target(config.CHANGE_GAMEMODE_BTN, True, click=True, debug_label="click_change_gamemode"),
         target(config.CHANGE_GAMEMODE_QUEUE_BTN, True, click=True, debug_label="click_change_gamemode_queue")],
        interval=config.POLL_INTERVAL, label="click_change_gamemode",
        timeout=config.TIMEOUT_SECONDS, stuck_timeout=None,
    )
    if result == "TIMEOUT":
        print("[click_change_gamemode] TIMEOUT: template not found.")
        return False
    return result

# Other mode cards to park the cursor on while scrolling for the Challenge card - see
# _carousel_anchor().
_CHALLENGE_CARD_ANCHORS = {
    "story": {"template": config.STORY_CARD, "enabled": True},
    "raid": {"template": config.RAID_CARD, "enabled": True},
    "bossrush": {"template": config.BOSSRUSH_CARD, "enabled": True},
    "expeditions": {"template": config.EXPEDITIONS_CARD, "enabled": True},
}


def click_challenge_card():
    """
    The Challenge mode card. The card list scrolls and the game adds to it, so a card that
    isn't in view is scrolled for, the way the Expedition and Boss Rush cards already were.
    Without this a card off screen just ended the run with a timeout.
    """
    result = _wait_and_click(config.CHALLENGE_CARD, "click_challenge_card", recover_leftover_party=True)
    if result is not False or config.STOP_REQUESTED:
        return result

    print("[click_challenge_card] Challenge card not found where expected - checking whether it needs "
          "scrolling into view...")
    match = _sweep_carousel(config.CHALLENGE_CARD, "click_challenge_card", _CHALLENGE_CARD_ANCHORS, "challenge")
    if not match:
        health.report_missing_template(capture_screen(), "click_challenge_card", config.CHALLENGE_CARD)
        return False

    match = settle_match(config.CHALLENGE_CARD, match, "click_challenge_card") or match
    x, y, confidence = match
    print(f"[click_challenge_card] Found the Challenge card at ({x}, {y}) after scrolling, "
          f"confidence={confidence:.2f} - clicking.")
    click_at(x, y)
    time.sleep(0.8)
    return True

def click_challenge_category(category_key):
    if config.STOP_REQUESTED:
        return False

    category_data = config.CHALLENGE_CATEGORIES.get(category_key)
    if not category_data:
        print(f"[click_challenge_category] Unknown category: '{category_key}'")
        return False

    # Waits for the panel: this used to click the instant after the Challenge card, and on a
    # slow PC the panel may not be up yet. The fixed point stays as the fallback, so a title
    # that doesn't match never stops the run.
    target_x, target_y = category_data["x"], category_data["y"]
    template = category_data["template"]
    label = f"challenge_{category_key}"
    match = _find_within(template, label)
    if config.STOP_REQUESTED:
        return False
    if match and abs(match[1] - target_y) <= config.CHALLENGE_CATEGORY_REACH:
        match = settle_match(template, match, label) or match
        print(f"[click_challenge_category] Found '{category_key}' at ({match[0]}, {match[1]}), "
              f"confidence={match[2]:.2f} - clicking.")
        target_x, target_y = match[0], match[1]
    else:
        print(f"[click_challenge_category] '{category_key}' title not recognised - clicking its usual "
              f"place ({target_x}, {target_y}).")
    click_at(target_x, target_y)
    time.sleep(0.4 * config.SLOWNESS)     # the slot list redraws before the slot click
    return True

def click_challenge_slot(slot_key):
    if config.STOP_REQUESTED:
        return False

    slot_data = config.CHALLENGE_SLOTS.get(slot_key)
    if not slot_data:
        print(f"[click_challenge_slot] Unknown slot: '{slot_key}'")
        return False

    target_x, target_y = slot_data["x"], slot_data["y"]
    print(f"[click_challenge_slot] Clicking '{slot_key}' at ({target_x}, {target_y})")
    click_at(target_x, target_y)
    return True

def click_challenge_back():
    if config.STOP_REQUESTED:
        return False
    print(f"[click_challenge_back] Clicking Back at ({config.CHALLENGE_BACK_X}, {config.CHALLENGE_BACK_Y})")
    click_at(config.CHALLENGE_BACK_X, config.CHALLENGE_BACK_Y)
    return True

# After clicking a challenge: how long its screen gets to show "Available in" or Select Stage.
CHALLENGE_SLOT_SCREEN_WAIT = 6.0


def _category_slot_count(category_key):
    return sum(1 for v in config.CHALLENGE_SLOTS.values() if v["category"] == category_key)

def run_challenge_slot_flow(slot_key, nav_context, previous_category=None):
    """
    Navigates to one challenge slot, then checks whether it's already on cooldown.
    nav_context controls how we get there - the screen you land on differs depending
    on what just happened:
      "cold"        - very first entry this run: Play -> Challenge Card -> category -> slot.
      "after_match" - just finished a match, still on its victory screen: View Party ->
                       Change Gamemode -> Challenge Card -> category -> slot. Lands
                       directly on the mode-card chooser - NOT the raw lobby.
      "after_skip"  - just clicked Back off an on-cooldown slot's info screen. Where that
                       lands depends on the category we just backed out of:
                         - multi-slot category (Regular, 3 slots): lands on THAT SAME
                           category's own slot list (confirmed). If the next slot is in
                           the same category, click it directly.
                         - single-slot category (Daily/Weekly, 1 slot): lands one level
                           up, on the Challenge Card's category picker (confirmed - this
                           is what was causing the loop to fail after checking Weekly).
                           Just needs a category click, not a full re-entry.
                       Crossing from a multi-slot category into a different category is
                       still untested territory - falls back to the "after_match" sequence
                       as a best guess, but that may need fixing once someone hits it.
    Returns:
      True          - reached the Select Stage screen for this slot, ready to click it.
      False         - navigation failed or was cancelled.
      "RECONNECTED" - a disconnect was detected and resolved; caller must retry from the lobby.
      "SKIP"        - this slot is on cooldown ("Available in..."); Back was already clicked.
    """
    slot_data = config.CHALLENGE_SLOTS.get(slot_key)
    if not slot_data:
        print(f"[run_challenge_slot_flow] Unknown challenge slot: '{slot_key}'")
        return False

    category = slot_data["category"]
    steps = []

    if nav_context == "after_skip" and category == previous_category and _category_slot_count(previous_category) > 1:
        pass  # Multi-slot category (Regular) - Back landed on this category's own slot list.
    elif nav_context == "after_skip":
        # Still inside the Challenges panel: Back landed either on the category picker
        # (after Daily/Weekly) or on Regular's slot list, which has the same category tabs
        # beside it. Either way the next category is one click away.
        #
        # Crossing from Regular into Daily used to fall through to the "after_match"
        # route below - Exit, then wait for the in-game Play button - which clicked Exit
        # on a panel that has none and then waited 13s for a button that was never going
        # to appear. That is what ended every Challenges loop whose second pass found all
        # three Regular challenges on cooldown (log 2026-09-14 20:41:48).
        steps.append(lambda: click_challenge_category(category))
    elif nav_context == "cold":
        steps.append(click_play)
        steps.append(click_challenge_card)
        steps.append(lambda: click_challenge_category(category))
    else:
        # "after_match", or "after_skip" crossing from a multi-slot category into a
        # different category (best-effort guess)
        steps.append(click_view_party)
        steps.append(click_change_gamemode)
        steps.append(click_challenge_card)
        steps.append(lambda: click_challenge_category(category))

    steps.append(lambda: click_challenge_slot(slot_key))

    result = _run_steps(steps)
    if result != True:
        return result

    if config.STOP_REQUESTED:
        return False

    # Whichever of the two shows first says which screen this is. A single look after a fixed
    # wait could come before the screen was drawn on a slow PC, and read as "not on cooldown".
    state = poll_until(
        [target(config.AVAILABLE_IN_TEXT, "COOLDOWN", debug_label="available_in"),
         target(config.SELECT_STAGE_BTN, "READY")],
        interval=config.POLL_INTERVAL, label="challenge_slot_screen",
        timeout=CHALLENGE_SLOT_SCREEN_WAIT, stuck_timeout=None,
    )
    if state in (False, "RECONNECTED"):
        return state
    if state == "COOLDOWN":
        print(f"[run_challenge_slot_flow] '{slot_key}' is on cooldown. Clicking Back.")
        time.sleep(0.3 * config.SLOWNESS)
        click_challenge_back()
        return "SKIP"

    return click_select_stage()