# config.py
"""
Global Configuration & State Management
"""

# Bumped by hand on every release. Compared against GitHub's latest release tag by
# modules/update_check.py - see its own module docstring for the full scheme.
APP_VERSION = "3.11.2"

# Flow Control
STOP_REQUESTED = False
TIMEOUT_SECONDS = 10.0
POLL_INTERVAL = 0.5
MATCH_THRESHOLD = 0.85

# Autoclicker live state - flipped by the global keybind or the mode page's toggle
# (UI thread) and read every tick by modules.autoclicker (engine thread), the same
# cross-thread-flag pattern STOP_REQUESTED above already uses. AUTOCLICKER_POS is a
# reference-space (x, y) set via the Locate button, or None until the player picks one.
AUTOCLICKER_ENABLED = False
AUTOCLICKER_POS = None
AUTOCLICKER_INTERVAL = None
AUTOCLICKER_DEFAULT_INTERVAL = 2.0

# Per-template overrides of MATCH_THRESHOLD, consulted by vision.find_template().
# One global threshold has to serve every template at once, so tuning it for the one
# flaky template loosens matching for all ~25 of them - and a false positive on
# victory.png or defeat.png now misroutes the whole match-end decision. Put a template
# here to give it its own threshold instead: raise it for big high-contrast art that
# should never match loosely, lower it for small text or animated elements that sit
# just under the global. Anything absent uses whatever the caller passed.
#   Example: TEMPLATE_THRESHOLDS = {VICTORY_TEXT: 0.92, AVAILABLE_IN_TEXT: 0.78}
TEMPLATE_THRESHOLDS = {
    # The Challenge and Expedition card titles. The game changes the art behind them, and the
    # old crops had enough of it in them to fall to 0.79 and 0.70 on the 2026-11 card screen,
    # against bars of 0.78 and 0.85: "the macro can't select these modes". Re-cut from a
    # 1919-wide capture and rescaled (originals in _original_1919x1079/), cut close to the
    # letters so the art counts less: 0.86-0.96 on four different backgrounds, up to 0.42
    # anywhere else. Those frames were rescaled too. Rescaled text against the real 1600x900
    # render scores lower (Boss Rush below: 0.63-0.68), so the bar leaves room for that. A
    # Locked Expedition card also clears it, then the next step fails with a screenshot.
    # Replace with crops taken at 1600x900 (tools/template_capture.py) when possible.
    "assets/templates/challenge_card.png": 0.60,
    "assets/templates/expeditions/Expeditions_Card.png": 0.60,
    # The Challenges panel's category titles, rescaled the same way: 0.91-0.99 on the 2026-11
    # panel, 0.56 at most on each other's titles. A miss only falls back to the fixed point.
    "assets/templates/challenge_regular.png": 0.60,
    "assets/templates/challenge_daily.png": 0.60,
    "assets/templates/challenge_weekly.png": 0.60,
    # "Available in" on a challenge on cooldown: 0.825 on the 2026-11 screen against the 0.85
    # default, so a cooldown could go unnoticed and the run stopped waiting for Select Stage.
    # 0.56 on the slot list, so 0.72 sits clear of both.
    "assets/templates/available_in.png": 0.72,

    # Boss Rush card, rescaled down from a 1919-wide capture (see BOSSRUSH_DIR): shrunk
    # text can't score like a same-size capture (see tools/retemplate.py). Measured live
    # 2026-09-26: 0.63-0.68 while on screen, 0.25-0.30 when absent, so 0.55 sits clear of
    # both. Replace with a crop taken at 1600x900 (tools/template_capture.py) and this
    # entry can go.
    "assets/templates/bossrush/bossrush_card.png": 0.55,

    # Flaming Monastery's title crop was captured from a 1919-wide window (1.2x too big;
    # its letters were 31px tall against 25px for the other maps') and rescaled by
    # 1600/1919, so shrunk text scores lower than a true 1600x900 capture. Its worst
    # look-alike among the other map titles is 0.49. Re-capture it with
    # tools/template_capture.py while pinned and this entry can go.
    "assets/templates/story/map_flaming_monastery.png": 0.60,

    # More Boss Rush crops rescaled from the 1919-wide capture (same shrunk-text penalty).
    # pick_card: measured 0.79 live while on screen, <= 0.22 on every other frame.
    # continue: <= 0.43 on every frame without it. gate: the label text is generic, so it
    # gets a higher bar (0.63 seen on unrelated screens). No longer used to detect the
    # hub: the labels grow as the camera gets closer, so they only match once anchored -
    # BOSSRUSH_MAP_HUD does that job now.
    "assets/templates/bossrush/pick_card.png": 0.60,
    "assets/templates/bossrush/continue.png": 0.65,
    # Re-cropped from a real 1600x900 hub frame (the old rescaled one scored 0.55 on it): 0.94-1.0
    # on the labels of a real frame, no false hit on any other screenshot at 0.72.
    "assets/templates/bossrush/gate.png": 0.80,
    # enter_gate: the E prompt scored 0.68 live while plainly on screen on gate 2 (0.34-0.46
    # on every frame without it). BossRushRunner._enter_gate also presses E blind if missed.
    "assets/templates/bossrush/enter_gate.png": 0.60,
    # crimson_captain: the boss's HUD nameplate at the top of the hub. Measured 2026-09-28:
    # 0.74 on a tester's real hub frame (even after two lossy rescales of that screenshot),
    # <= 0.34 on all 48 other screenshots in the repo (lobby, menus, stages, results).
    "assets/templates/bossrush/crimson_captain.png": 0.60,
    # Cropped from real 1600x900 frames on 2026-09-29 (the earlier 1919-wide crops scored
    # 0.51 against a real gear - Roblox's UI does NOT scale like the window does, so a
    # 1600/1919 rescale of a UI icon is the wrong size). All score >= 0.99 on their own
    # screen; nothing else in the repo's ~70 screenshots reaches these bars.
    "assets/templates/settings.png": 0.85,
    # Roblox's own menus (disconnect popup's Leave, the app's Home / Search / Play) - plain
    # flat buttons, measured only on the user's own crops; the log prints what they reach.
    "assets/templates/Roblox/leave.png": 0.75,
    "assets/templates/Roblox/home.png": 0.75,
    "assets/templates/Roblox/search.png": 0.75,
    "assets/templates/Roblox/play.png": 0.75,
    "assets/templates/teleport_spawn.png": 0.85,
    "assets/templates/close_x.png": 0.85,
    "assets/templates/close_settings.png": 0.55,
    "assets/templates/search_Bar.png": 0.85,

    # Story's difficulty buttons and the Act 1 tile were measured across every
    # reference screenshot in Images_For_Claude: present-but-not-selected they score
    # as low as 0.822-0.843 (a subtle glow/highlight shifts depending on which
    # difficulty or act is currently active), while absent they never clear 0.55. 0.8
    # sits well inside that gap. Re-measure with tools/template_check.py if a game
    # update restyles these.
    "assets/templates/story/difficulty_normal.png": 0.8,
    "assets/templates/story/difficulty_hard.png": 0.8,
    "assets/templates/story/act_1.png": 0.8,

    # Next Stage and Select Stage are both plain green pill buttons with bold white
    # text, similar enough in shape/colour that Next Stage read 0.862 confidence
    # against the Story entrance screen's Select Stage button in testing - just
    # over the 0.85 default. Raised well above that false reading; the genuine match
    # (Victory screen) scores 1.000, so 0.93 costs nothing real.
    "assets/templates/next_stage.png": 0.93,

    # The raid difficulty tiles used to be listed here at 0.8/0.68/0.72. Those figures
    # were measured against crops of the WHOLE tile, whose selected (red) vs unselected
    # (grey) styling is what dragged their present-scores down to 0.766-0.835 in the
    # first place. They now have same-size captures cropped tight to just the number,
    # which excludes almost all of that styling - so the loose thresholds no longer buy
    # anything and are an active liability at this crop size: 0.68 against a ~36x26
    # glyph is easily reachable by an unrelated digit elsewhere on screen, and a false
    # match here silently plays the WRONG difficulty. Left on the 0.85 default (0.789
    # at the embedded scale) with the rest. If one of them misses, the log prints the
    # confidence it did reach - tune from that number rather than guessing.

    # Both now HAVE same-size captures at the embedded scale, so these entries are
    # currently no-ops (a template with a variant already gets the mild relief).
    # They stay as a safety net for the case where a variant is missing - at some
    # other client size, or before one has been recaptured after a game update.
    # Both were measured scoring high on screens where they are absent: play_small
    # reads 0.639 against empty lobby ground, and reconnect_btn 0.732 against a
    # portal pre-start screen. Without these entries the large shrink relief would
    # drop the bar to 0.605 and turn both into standing false positives - and a
    # false reconnect_btn is the expensive one, since it makes the loop abandon a
    # live match to "reconnect" from a disconnect that never happened.
    "assets/templates/play_small.png": 0.85,
    # Roblox's own Reconnect button scored 0.829 on a real "Disconnected" popup (live 2026-11-06,
    # error 277) against 0.85, so it sat there unclicked until the run gave up after 10 minutes.
    # 0.78 catches that and stays clear of the 0.732 false positive above.
    "assets/templates/reconnect_btn.png": 0.78,
}

# Templates that must look like an ACTUAL rendering of the button, not merely the
# same shape - see vision._looks_exact() for the mechanism and why NCC alone can't
# tell the difference. Value is the max mean-per-pixel absolute difference (0-255)
# allowed between the matched region and the template; anything looser than that is
# treated as no match at all, even though it cleared MATCH_THRESHOLD on shape.
#
# GAME_RESULTS_BTN is the one confirmed case: it renders directly underneath
# Portals' 3-portal reward cards at reduced opacity, and that dimmed duplicate
# scored 0.85-0.95 there - well past threshold on shape alone - while doing nothing
# useful when clicked, since the real interactive thing was the cards on top of it.
# Confirmed live 2026-09-12: six repeated recovery-button clicks in a row against
# that exact screen, none of which had any effect. 40 sits comfortably between an
# undimmed real match (single digits - same render, same compression) and a
# meaningfully dimmed duplicate (60-100+, from a ~30-50% opacity/brightness cut).
#
# Deliberately NOT applied to every template: most SHOULD tolerate the minor
# brightness/exposure drift a different map background or lighting causes behind
# them, and this check would make matching needlessly brittle for those. Opt a
# template in here only when it has a KNOWN dimmed/overlaid duplicate elsewhere on
# screen, the same way TEMPLATE_THRESHOLDS above is tuned per-template rather than
# globally.
EXACT_MATCH_TEMPLATES = {
    "assets/templates/game_results_btn.png": 40,
    # The text-only Repeat Stage / Select Portal crops (see REPEAT_STAGE_BTN): small
    # white text matches a dimmed copy just as well as the real button (1.00 at 55%
    # brightness), which would click through whatever is covering it. Measured mean
    # difference: 0.0 on the real buttons, 56-61 on a 55%-dimmed copy.
    "assets/templates/repeat_stage_text.png": 35,
    "assets/templates/select_portal_text.png": 35,
}

# How much of the match threshold to give back as the screen shrinks (see SCALE).
# Downscaling a template genuinely costs confidence - fine detail and edges are
# averaged away by the resize, so a perfect match no longer scores 1.0 - which means a
# fixed threshold silently gets stricter the smaller the screen is. Measured across
# every template in assets/templates, the worst case falls to ~0.93 at 1366x768 and
# ~0.83 at 1280x720, so the relief is scaled to the shortfall rather than guessed:
#     effective = threshold - (1 - SCALE) * SCALE_THRESHOLD_RELIEF
# At SCALE 1.0 this subtracts exactly nothing, so a full-size screen behaves as before.
SCALE_THRESHOLD_RELIEF = 0.15

# The relief above was measured for MILD downscaling (1366x768, 1280x720). Embedded
# play is far more aggressive - SCALE 0.59 - and at that size the relief is nowhere
# near enough, because resizing is not what the game does. Roblox re-renders its text
# at the smaller size with its own hinting and antialiasing; cv2.resize just averages
# pixels. The two never look the same, so text-heavy templates collapse: story_card
# measured 0.632 against a 0.789 requirement while plainly on screen.
#
# The real fix for a template is a same-size capture in assets/templates@WxH (see
# tools/retemplate.py) - those are matched unresized and need no relief at all. This
# is the fallback for the ones not captured yet, sized so a 0.85 default lands near
# 0.60 at the embedded scale: low, but the alternative for those templates is not
# matching at all, ever.
SHRUNK_THRESHOLD_RELIEF = 0.60


def effective_threshold(template_path, base, shrunk=False):
    """
    The threshold to actually require for this template right now.

    Three cases, because how much slack a template needs depends entirely on whether
    it is being resized:

    - An explicit TEMPLATE_THRESHOLDS entry was measured by hand against real
      present/absent readings, and several exist specifically to sit ABOVE a known
      false positive (next_stage vs. select_stage). Those keep the mild relief only -
      relaxing them further would reopen the exact confusion they were added to stop.
    - No same-size variant: the template is being shrunk, so it cannot score normally
      and gets the large relief.
    - A same-size variant exists: it is matched at its captured size, so it needs
      only the mild relief. Not zero: a variant is a crop taken at a predicted
      position, so it can be a pixel or two off even when correct, and these are
      matching fine today at exactly this figure - tightening them to buy strictness
      nobody asked for would risk breaking what already works.

    Never relaxes below 0.5 - past that, matching stops being meaningful and a false
    positive becomes likelier than a real miss.
    """
    override = TEMPLATE_THRESHOLDS.get(template_path)
    if override is not None:
        threshold = override
        relief = SCALE_THRESHOLD_RELIEF
    else:
        threshold = base
        relief = SHRUNK_THRESHOLD_RELIEF if shrunk else SCALE_THRESHOLD_RELIEF

    if SCALE < 1.0 and relief:
        threshold -= (1.0 - SCALE) * relief
    return max(0.5, threshold)

# How many losses in a row before the loop gives up and stops.
# Story/Raids and Portals both repeat the stage after a defeat, so without a cap a
# preset that simply can't win retries forever. In Portals that's not just wasted
# time: each loss costs one of the portal's 3 hearts, and the third destroys the
# portal - so 4 consecutive losses means one portal was burned through completely and
# the next is going the same way, which is the point where it's the preset at fault
# and not variance.
MAX_CONSECUTIVE_DEFEATS = 4

# The limit actually in force for the current run: MAX_CONSECUTIVE_DEFEATS is only the
# default. Set from Settings > Run behavior by the GUI; 0 = never stop on defeats.
STOP_AFTER_DEFEATS = MAX_CONSECUTIVE_DEFEATS


def defeat_limit_reached(consecutive_defeats):
    """True when this many defeats in a row should stop the run (never, if disabled)."""
    return STOP_AFTER_DEFEATS > 0 and consecutive_defeats >= STOP_AFTER_DEFEATS

# --- Anti-idle ---
# Roblox kicks a player who sends no input for ~20 minutes. A long Auto Play match is
# genuinely input-free for exactly that kind of stretch, so a harmless double-click is
# sent if nothing else has touched the game in this long. The point is one confirmed
# to be inert during a match - it must not place a unit, open the Roblox menu, or hit
# any UI, so don't move it without re-verifying in-game.
ANTI_IDLE_SECONDS = 300.0
ANTI_IDLE_X = 841
ANTI_IDLE_Y = 279

# --- Stuck detection ---
# Every poll loop waits for a template that is normally about to appear. When one
# never does - a game update moved a button, an unhandled screen is up, the client
# died - the loop has no way to tell "still loading" from "will wait forever", and
# silently stalls until someone notices. These bound that wait: exceeding one means
# something is wrong, so the run stops with a screenshot saved to DEBUG_DIR rather
# than hanging.
#
# Split because menu waits and match waits differ by orders of magnitude. Navigation
# resolves in seconds. A match is minutes - and Infinite has no end condition at all,
# so it gets its own much longer bound; a single global value would have to exceed the
# longest Infinite run and would then be far too slack to ever catch a stuck menu.
STUCK_TIMEOUT_MENU = 180.0        # navigation/menu waits
STUCK_TIMEOUT_MATCH = 900.0       # a normal match (longest observed ~7 min)
STUCK_TIMEOUT_MATCH_INFINITE = 10800.0  # Infinite acts: 1h+ is normal, so 3h

# How long stage_player.wait_for_start_game() will keep waiting when the stage panel
# is up but was never seen to disappear - i.e. it cannot tell a genuinely-running
# match from the previous match's UI still on screen after a restart.
#
# Must comfortably exceed a real map load, because that is the case being protected:
# a portal re-select shows the OLD stage panel for a few seconds, and concluding
# "already running" from it skips the wait for the real Start Game button and leaves
# the match unstarted. Measured cold-entry loads here run ~24s, so this sits well past
# that - it only ever costs time in the genuine resume-into-a-live-match case, where
# waiting a little is harmless.
START_GAME_LINGER_GRACE = 45.0

# Set by modules/polling.py when it halts a run for a reason that isn't the user
# pressing Stop - holds the short phase name to show ("STUCK", "ROBLOX CLOSED"), or
# None for a normal stop. Read and cleared by the GUI.
STUCK_DETECTED = None

# Saves a screenshot of every traitless hover-check into DEBUG_DIR, named with the
# slot and the confidence it read. Diagnostic for the case where the check runs and
# reports a confidence but never actually sees the tooltip - a stable, never-varying
# confidence means the tooltip isn't in the captured frame at all, and the only way to
# tell whether it failed to render, rendered somewhere unexpected, or was simply
# restyled by a game update is to look at what was on screen at that moment.
# Costs one PNG write per reward slot checked; turn off once traitless works.
# Turned off now that traitless is confirmed working in-game (verified 2026-09-05:
# a traitless portal was detected and skipped, the next clean one picked). Flip back
# to True to capture a PNG of every hover-check if it ever misbehaves again.
DEBUG_TRAITLESS = False

# Where stuck-detection screenshots and other post-mortem artifacts are written.
DEBUG_DIR = "debug"


def match_stuck_timeout(act_key=None):
    """
    The stuck limit for waiting out a match. Infinite acts have no end condition and
    routinely run past an hour, so they get their own far longer bound - a single
    value would have to exceed the longest Infinite run and would then be far too
    slack to catch anything stuck in any other mode.
    """
    if act_key == "infinite":
        return STUCK_TIMEOUT_MATCH_INFINITE
    return STUCK_TIMEOUT_MATCH

# Every coordinate and template PNG in this file was captured with Roblox's client
# area filling exactly this much of the screen, starting at the screen's top-left.
# capture_screen() (vision.py) grabs the whole primary monitor from (0,0), so every
# hardcoded coordinate here is implicitly relative to that same origin - which only
# lines up with what's actually on screen if Roblox's window is pinned to exactly
# this size at (0,0). input_controller.pin_roblox_window() does that pinning (called
# from focus_roblox_window()), which is what lets this whole file work unmodified on
# a different machine's monitor instead of only by accident on this one.
#
# Changed from 1920x1080 to 1600x900 on 2026-09-12, when every template in
# assets/templates/ was recaptured native at 1600x900 (a deliberate choice - that is
# also DOCK_GAME_WIDTH/HEIGHT below, the size the bot actually docks Roblox to on
# every real run). Every hardcoded coordinate in this file was rescaled by the same
# ratio (x1600/1920, unrelated to config.SCALE, done once by hand at the same time)
# to keep meaning the same relative point in the frame.
#
# The effect of REFERENCE now equalling DOCK_GAME_WIDTH/HEIGHT: SCALE (below) is 1.0
# on every normal run, since the client is always pinned to exactly this size before
# anything is matched or clicked - see set_client_rect(). Nothing shrinks any more,
# and vision.py's assets/templates@WxH/ same-size-variant mechanism sits unused
# unless a monitor is too small to fit this and DOCK_GAME_MIN_WIDTH's fallback
# kicks in (see the DOCK_GAME_WIDTH block) - that is the one case SCALE still moves.
REFERENCE_WIDTH = 1600
REFERENCE_HEIGHT = 900

# --- Resolution scaling ---
# Ratio of Roblox's actual pinned client width to REFERENCE_WIDTH, set by
# input_controller.pin_roblox_window() once it knows what it could actually achieve.
# 1.0 on any monitor with room for the full reference size, which is the common case
# and leaves every number below meaning exactly what it says.
#
# On a smaller screen (a laptop) the client physically cannot be 1920x1080, so it gets
# pinned to the largest 16:9 box that fits and this drops below 1.0. Everything in this
# codebase - every coordinate here, every preset on disk, every match reported by
# vision.py - stays in REFERENCE space regardless. The conversion happens at exactly two
# boundaries: vision.find_template() divides its results back down into reference space,
# and input_controller's mouse helpers multiply back up to real pixels before moving.
# Keeping the middle of the program in one coordinate system is what makes this safe to
# retrofit: no navigation logic, no config value and no recorded preset has to change,
# and presets stay portable between machines with different screens.
SCALE = 1.0

# How much bigger Roblox is drawing its own UI than the templates were captured at, as
# a multiplier on SCALE. 1.0 means the two machines agree and this whole mechanism is
# inert, which is the normal case.
#
# SCALE alone assumes that a client of a given pixel size always renders the same UI at
# the same size. That held across every machine tested until a laptop rendered the exact
# same 1136x639 client with every UI element 1.10x larger - same artwork, same English
# text, same 16:9 viewport, just bigger. Roblox picks its UI scale from more than the
# viewport (Windows' Accessibility text size is the usual culprit, and it is a separate
# setting from Display scaling), so a machine can be pinned perfectly and still draw a
# UI no template matches.
#
# Kept apart from SCALE rather than folded into it because they are measured differently
# and fail differently: SCALE is known exactly from the window rect, while this can only
# be observed from a frame. Multiplying them together at the point of use keeps the
# window geometry honest while still letting matching and coordinates follow the UI.
# Set by health.measure_ui_scale() via set_ui_scale(); see there for how it is derived.
UI_SCALE = 1.0

# How much longer to wait for Roblox to notice the mouse on this PC, as a multiplier on
# click_at()'s hover/press timings. 1.0 on a normal PC. Set at startup from
# health.measure_machine_speed() (an old laptop measured slow enough that fixed timings
# let clicks fall between Roblox's frames), or forced by Settings > Runs > This PC.
SLOWNESS = 1.0


def low_power():
    """
    True on a PC measured (or set in Settings > Runs > This PC) as slow: the macro then checks
    the screen less often and more cheaply, so it takes less CPU away from Roblox. A normal PC
    never changes behaviour, and "Fast PC" in Settings turns it off.
    """
    return SLOWNESS > 1.05

# Coarse-to-fine template matching (vision.match_best). False = the old full-frame match
# everywhere - identical results, several times slower. Kept as a switch for diagnosis.
FAST_MATCHING = True

# Where Roblox's client area actually sits on screen, and how big it actually is.
# Set by input_controller.pin_roblox_window() from the real window, never assumed.
#
# Everything is measured relative to this rather than to the desktop, because the
# window cannot be relied on to be at (0, 0). Windows refuses to put a title bar
# fully off the top of the screen, so asking for a client at (0, 0) on a windowed
# Roblox gets silently nudged down - observed here as a client at (0, 23) sized
# 1920x1009 when 1920x1080 at (0, 0) was requested. Absolute desktop coordinates are
# wrong by that offset, and a screenshot of the whole desktop is wrong by that much
# plus the vertical squash. Capturing and clicking relative to the client makes the
# window's position and its chrome irrelevant.
CLIENT_ORIGIN = (0, 0)
CLIENT_SIZE = None  # (w, h), or None to fall back to the whole primary monitor


# --- Docked layout ---
# The GUI reserves an empty slot in its own layout (sidebar | game slot | controls,
# with the status bar underneath) and the borderless Roblox window is positioned
# exactly over that slot, kept above this window in z-order. The result looks like
# the game is embedded inside the macro - the InformaalFrog-style reference layout -
# without the game ever actually becoming a child window.
#
# That distinction matters: genuinely embedding it (SetParent, making Roblox a
# WS_CHILD of a container frame) was prototyped and tested live, and Roblox's
# anti-cheat kills the client within a fraction of a second of the reparent, twice,
# reproducibly. Stripping the window's OWN chrome was then tested in isolation and
# is NOT detected - it survives indefinitely. So: borderless + positioned over a
# hole, never reparented.
#
# Borderless is also what makes the geometry exact. With no chrome, the client rect
# IS the window rect, so asking for a window at (x, y) sized WxH gives a client at
# exactly (x, y) sized exactly WxH - no title-bar nudge, no border padding, no
# per-machine delta. Same request, same client geometry, every monitor - which is
# what makes one set of coordinates portable instead of per-screen recalibration.
#
# 16:9 is preserved throughout so the uniform SCALE below stays valid. It is
# non-negotiable even though template matching itself tested flat down to 720x405:
# every template was captured on a 16:9 client, and a non-16:9 client makes Roblox
# re-lay-out its UI rather than uniformly scale it (bottom-anchored UI moves relative
# to top-anchored UI), which no single SCALE can correct for.
#
# --- Why 1600x900 ---
# The binding constraint is the soul-count tooltip ("95x / 150x Owned"), which the
# farming loop has to READ rather than merely recognise. Simulating that text at each
# candidate width against the digit reader: 1472 fails (its '5' scores 0.638 against a
# 0.70 bar), 1536 scrapes through at 0.703, 1568 fails outright at 0.008 because the
# glyphs merge at that resample ratio, and 1600 clears it at 0.850 - the widest margin
# of anything tried, and non-fragile in a way the sizes just below it are not. Since
# REFERENCE_WIDTH is now 1600 too (see above), that text is captured and read at this
# same size natively - no shrink is layered on top any more, so this margin can only
# be better than the figure above, which was measured WITH one.
#
# The cost is vertical: a 900-tall game leaves ~148px of a 1080 screen for the strip
# under it, which is why the controls moved below the game instead of beside it.
#
# --- What this size means for template matching ---
# 1600 is both REFERENCE_WIDTH and DOCK_GAME_WIDTH, so on every normal run SCALE is
# 1.0: assets/templates/ is matched exactly as captured, with no resize step at all.
# That sidesteps the whole reason assets/templates@WxH/ same-size variants exist in
# the first place (Roblox re-renders small text with its own hinting rather than
# drawing a shrunken copy of the big glyphs, so a shrunk template never lines up with
# it - see vision._load_template()'s docstring) - there is simply nothing to shrink
# from any more for the size this bot actually runs at.
#
# That mechanism still matters for the one case where the client ISN'T this size: a
# monitor too small to fit 1600x900, where dock_game_size() falls back towards
# DOCK_GAME_MIN_WIDTH (1136, see below). assets/templates@1136x639/ already holds a
# full set of real captures taken at exactly that size for that reason, and nothing
# about them depends on what REFERENCE_WIDTH is defined as - only on their own pixel
# content, so that fallback keeps working unchanged.
#
# --- The floor ---
# 1136x639 is the SMALLEST 16:9 size that works, and it is a hard floor set by Roblox
# itself, not a preference. Probed directly against the live client: any request below
# 816x638 of client area is silently clamped up to 816x638 (asking for 960x540 gives
# 960x638; asking for 640x360 gives 816x638). Since the height can't go below 638 and
# 16:9 has to hold, the narrowest legal panel is 638*16/9 = 1134, and 1136x639 was
# confirmed to be honoured exactly.
DOCK_GAME_WIDTH = 1600
DOCK_GAME_HEIGHT = 900
# The sidebar and controls column flanking the game inside the docked window. The
# earlier "panel needs 600px" measurement counted the sidebar INSIDE that width, so
# the controls column alone only ever needed ~350; these keep margin over that while
# staying tight, since every px here is a px of screen the window doesn't give back.
# 1920 - 1600 game = 320 of width that has to go somewhere. Spent on the sidebar
# rather than left as an empty margin: at 140 the leftover sat beside the game as a
# dead strip, and because the game slot is painted in the transparent key colour, dead
# strip next to it reads as a hole through the panel onto the desktop.
DOCK_SIDEBAR_WIDTH = 300

# The controls don't sit BESIDE the game (that cost 370px of width the game needed
# to reach 1600 - width being the dimension the soul-count tooltip depends on), and
# as of 2026-09 they don't sit in a strip UNDER it either - they moved into the
# sidebar column instead (see gui.BotGUI._build_content_area()), which was already
# full window height and had unused space below its nav buttons. The strip under the
# game is now the log/status area alone, full width.
#
# DOCK_CONTENT_WIDTH stays at 0 (nothing beside the game) for the same reason it was
# already 0 before this move - it was never about the strip's split, only about
# whether anything sits to the SIDE of the game eating into its width, which is
# still no. DOCK_CONTROLS_WIDTH is now read only by _size_window_for_game() to keep
# an internal column split summing correctly - see the comment there - not to size
# anything a person actually sees, since nothing is rendered at that split any more.
DOCK_CONTENT_WIDTH = 0          # nothing beside the game any more
DOCK_CONTROLS_WIDTH = 640       # legacy split point; see _size_window_for_game()
# 140 rather than 150: the rows carry ~18px of their own padding, and at 150 the panel
# came to fractionally more than a 1080 screen, which clipped whatever sat at the very
# bottom of the sidebar.
DOCK_STRIP_HEIGHT = 140         # height of the controls+log strip beneath the game


def panel_size(game_w, game_h):
    """
    The window size needed to hold a game_w x game_h game, as (width, height).

    Every caller that needs this number goes through here. It used to be written out
    by hand in three places - the window sizer, the does-it-fit check, and the game
    size chooser - and they disagreed: two of them carried a +24 and +60 padding for
    window borders that stopped existing when the panel went fullscreen. The check
    then computed 1924 for a layout that really needed 1900, decided it would not fit
    on a 1920 screen, and silently dropped to un-embedded mode with the game pinned
    off the edge. One definition means the three can never disagree again.
    """
    return DOCK_SIDEBAR_WIDTH + game_w, game_h + DOCK_STRIP_HEIGHT + 30
# Floor for the 16:9 shrink in input_controller.dock_game_size(). This is the hard
# floor described above - Roblox won't render a client shorter than 638px, so there is
# no smaller legal 16:9 size to fall back to. On a screen too small to fit even this
# plus the chrome, the window is simply bigger than the screen and has to be moved by
# hand; shrinking further would break the aspect ratio and take every template with it.
#
# Note this is well below DOCK_GAME_WIDTH, so a small monitor really can land here -
# and at 1136 wide (SCALE 1136/1600 = 0.71) the reference templates DO need a
# same-size variant set to keep matching. See the DOCK_GAME_WIDTH block.
DOCK_GAME_MIN_WIDTH = 1136


# Set True/False to decide by hand; None means "work it out" via
# _embedded_templates_ready().
#
# Forced ON: the embedded layout is the point of this app, so it stays on.
#
# At the current DOCK_GAME_WIDTH this override costs nothing at all: DOCK_GAME_WIDTH/
# HEIGHT now EQUALS REFERENCE_WIDTH/HEIGHT, so a normal run docks to exactly the size
# assets/templates/ was captured at - SCALE is 1.0, nothing is shrunk, and
# _embedded_templates_ready() returns True immediately without needing a same-size
# variant folder at all (see below). The gate only does real work on the smaller sizes
# a cramped monitor can fall back to (DOCK_GAME_MIN_WIDTH), where a shrink really does
# happen and text-bearing templates need a same-size capture to survive it.
#
# It stays forced rather than going back to None because None makes the gate
# all-or-nothing in the wrong direction: adding ONE new template (a new map, a new
# portal) leaves it briefly without a variant, which would flip embedding off and
# change the client size out from under every coordinate calibrated at the docked
# size. One template on the shrink path is a small, local problem; the whole layout
# silently switching is not.
DOCK_FORCE = True

def _embedded_templates_ready():
    """
    True once every template can be matched at the embedded (docked) size.

    This gate exists because docking to a size the templates can't be shrunk to is
    exactly the failure that broke everything before: the game shrinks, vision.py falls
    back to shrinking reference-resolution templates, and every text-bearing one stops
    matching - the bot then sits in the lobby recognising nothing.

    Trivially True whenever DOCK_GAME_WIDTH/HEIGHT equals REFERENCE_WIDTH/HEIGHT - the
    current, common case. There is nothing to shrink from in that case (SCALE is 1.0
    when docked), so no same-size variant folder is needed, and requiring one would be
    asking assets/templates@1600x900/ to exist and be a byte-for-byte match of
    assets/templates/ for no reason - which is exactly the confusion a bogus copy of
    that folder caused once already (see vision._variant_is_native()'s docstring).

    Below that size (a monitor too small for DOCK_GAME_WIDTH, falling back towards
    DOCK_GAME_MIN_WIDTH) a real shrink does happen, and this checks for a REAL variant
    at that smaller size - not just a file at the right path. A file existing there was
    the entire test once, and copying assets/templates/ wholesale into a same-named
    folder passed it completely while providing nothing: every "variant" was reference-
    resolution artwork under a new name, too big to ever match at 1:1, and the gate
    reported a full set anyway. Checking the size (via vision._variant_is_native())
    closes that off - a variant only counts if it is dimensioned like a capture taken
    at that client.

    Produce the variants with tools/retemplate.py.
    """
    if (DOCK_GAME_WIDTH, DOCK_GAME_HEIGHT) == (REFERENCE_WIDTH, REFERENCE_HEIGHT):
        return True

    import glob as _glob
    import os as _os
    base = [p.replace(_os.sep, "/") for p in _glob.glob("assets/templates/**/*.png", recursive=True)]
    if not base:
        return False  # wrong working directory - assume not ready rather than guess

    # Imported here rather than at module scope: vision imports config, so a top-level
    # import would be circular, and this is called once at startup.
    import vision as _vision

    # The scale the DOCKED client will run at, passed explicitly: this is called while
    # config is still being imported, so the live SCALE is 1.0 and would make the
    # size check pass unconditionally.
    dock_scale = float(DOCK_GAME_WIDTH) / float(REFERENCE_WIDTH)

    variant_dir = f"assets/templates@{DOCK_GAME_WIDTH}x{DOCK_GAME_HEIGHT}"
    for path in base:
        rel = _os.path.relpath(path, "assets/templates")
        variant = _os.path.join(variant_dir, rel)
        if not _os.path.exists(variant):
            return False
        if not _vision._variant_is_native(variant.replace(_os.sep, "/"), path, dock_scale):
            return False
    return True

DOCK_ENABLED = DOCK_FORCE if DOCK_FORCE is not None else _embedded_templates_ready()


def set_client_rect(origin, size):
    """
    Records the client area the bot should work against, and derives SCALE from it.
    Returns the scale.
    """
    global CLIENT_ORIGIN, CLIENT_SIZE, SCALE
    CLIENT_ORIGIN = (int(origin[0]), int(origin[1]))
    CLIENT_SIZE = (int(size[0]), int(size[1]))
    SCALE = float(size[0]) / float(REFERENCE_WIDTH)
    return SCALE


def set_scale(client_width):
    """Scale only, for callers that have no rect (the offline tools)."""
    global SCALE
    SCALE = float(client_width) / float(REFERENCE_WIDTH)
    return SCALE


def set_ui_scale(multiplier):
    """Records how much larger than expected Roblox is drawing its UI. See UI_SCALE."""
    global UI_SCALE
    UI_SCALE = float(multiplier)
    return UI_SCALE


def render_scale():
    """
    The size reference artwork actually appears at on screen: SCALE x UI_SCALE.

    Every place that converts between reference space and pixels goes through this
    rather than reading SCALE directly, so that a UI scale discovered at runtime
    reaches template sizes and click coordinates together. Splitting them - fixing
    matching but not coordinates - would be worse than not adapting at all: the bot
    would confidently find a button and then click somewhere it isn't.
    """
    return SCALE * UI_SCALE


def to_screen(x, y):
    """
    Reference-space point -> real desktop pixels, for moving the mouse.

    Adds CLIENT_ORIGIN: vision.capture_screen() crops to exactly the client rect, so
    every coordinate here - including everything vision.find_template() returns -
    is client-relative, and needs the client's actual on-screen position added back
    to become a point pydirectinput can move to. tools/coord_finder.py's own
    calibration points are captured the matching way (client-relative, origin
    already subtracted at capture time - see its own to_reference() call), so this
    is symmetric for hand-measured coordinates too.

    CLIENT_ORIGIN is normally (0, 0) or close to it (see pin_roblox_window() - a
    windowed Roblox can land a few pixels off due to Windows refusing to push its
    title bar off the top of the screen), so this is usually a near no-op - but it
    reflects wherever the client actually is, whatever that turns out to be.
    """
    s = render_scale()
    if s == 1.0:
        return int(round(x)) + CLIENT_ORIGIN[0], int(round(y)) + CLIENT_ORIGIN[1]
    return int(round(x * s)) + CLIENT_ORIGIN[0], int(round(y * s)) + CLIENT_ORIGIN[1]


def to_reference(x, y):
    """
    A point read out of a captured frame -> reference space.
    Frames come from capture_screen(), which grabs the client area, so these are
    already client-relative and only need the scale removed - no origin shift.
    """
    s = render_scale()
    if s == 1.0:
        return int(x), int(y)
    return int(round(x / s)), int(round(y / s))


def fit_reference_size(monitor_width, monitor_height):
    """
    Largest 16:9 box no bigger than the reference resolution that fits this monitor.

    Aspect ratio is preserved deliberately: a single uniform scale factor is only
    correct if both axes shrink by the same amount, and template matching would fail
    outright against a non-uniformly squashed image. On a 16:10 or ultrawide monitor
    this simply leaves unused desktop beside or below the client, which costs nothing -
    the client is still pinned at (0, 0) and everything is measured from there.
    """
    width = min(REFERENCE_WIDTH, monitor_width)
    height = int(round(width * REFERENCE_HEIGHT / REFERENCE_WIDTH))
    if height > monitor_height:
        height = monitor_height
        width = int(round(height * REFERENCE_WIDTH / REFERENCE_HEIGHT))
    return width, height

# Template Paths
PLAY_BTN = "assets/templates/play_btn.png"
PLAY_SMALL_BTN = "assets/templates/play_small.png"
STORY_CARD = "assets/templates/story_card.png"
SELECT_STAGE_BTN = "assets/templates/select_stage_btn.png"
START_GAME_BTN = "assets/templates/start_game.png"
# Just the "Repeat Stage" TEXT, not the whole button. The button's width changes with
# how many buttons share its row: Portals' defeat screen fits four (Repeat Stage, Select
# Portal, View Party, leave), so it is narrower there, and the old whole-button crop
# (repeat_stage.png) scored 0.588 against it - which ended an 8-hour run on a single
# defeat (2026-09-14 02:05). The text is drawn the same size either way: 1.00 on that
# defeat screen, 1.00 on the old wide button, <= 0.69 on every other button.
REPEAT_STAGE_BTN = "assets/templates/repeat_stage_text.png"
NEXT_STAGE_BTN = "assets/templates/next_stage.png"
AUTOPLAY_ON_BTN = "assets/templates/autoplay_on.png"
AUTOPLAY_OFF_BTN = "assets/templates/autoplay_off.png"
RECONNECT_BTN = "assets/templates/reconnect_btn.png"

# --- Rejoining through Roblox's home screen -------------------------------------------
# Reconnect doesn't always work (live 2026-10-08: clicked every ~11s for over 2 hours).
# After RECONNECT_TRIES_BEFORE_REJOIN clicks the bot leaves instead: Leave (on the same
# popup) -> Roblox's Home -> Search -> "Anime Expeditions" -> the first result (a fixed
# spot, ROBLOX_SEARCH_RESULT_POS) -> Play -> the lobby. Crops taken at 1600x900.
ROBLOX_LEAVE_BTN = "assets/templates/Roblox/leave.png"
ROBLOX_HOME_BTN = "assets/templates/Roblox/home.png"
ROBLOX_SEARCH_BAR = "assets/templates/Roblox/search.png"
ROBLOX_PLAY_BTN = "assets/templates/Roblox/play.png"
ROBLOX_GAME_SEARCH = "Anime Expeditions"
ROBLOX_SEARCH_RESULT_POS = (168, 203)
# The search page since December 2026: the first result is a big tile with its own Play bar right
# under it, so there's no details page to open first. This is the middle of that tile.
ROBLOX_SEARCH_TILE_POS = (400, 360)
# Roblox's blue Play bar (BGR). Its width differs per page (551 px in the search results, 234 on a
# game's own page), which a picture can't match, so it's found by colour and shape.
ROBLOX_PLAY_BLUE = (255, 95, 51)
RECONNECT_TRIES_BEFORE_REJOIN = 3
# How long the game may take to load from Play to the lobby before the rejoin is retried.
ROBLOX_REJOIN_LOAD_TIMEOUT = 240.0
CLICK_ANYWHERE_TEXT = "assets/templates/click_anywhere_to_continue.png"

# Recovery-only button: shows up when the Victory/Defeat/reward popup gets closed
# before it's been read (e.g. a stray click lands on its own close button), leaving
# the match-end HUD frozen with no Victory/Defeat/reward text anywhere on screen for
# any wait to find - every gamemode's match-end wait would otherwise stall until its
# stuck timeout. Checked every poll tick (see modules/polling.poll_until()), the same
# way "Click anywhere to continue" and a disconnect popup are - it can turn up while
# waiting for anything, not just a match result.
GAME_RESULTS_BTN = "assets/templates/game_results_btn.png"

# Recovery-only button, same idea as GAME_RESULTS_BTN but for a different stuck
# screen: clicking Play resumes an existing party directly instead of showing the
# gamemode cards, if one was left sitting around from a previous manual session in
# a DIFFERENT gamemode (e.g. manually entered Raids, backed out without disbanding,
# then started the Story loop - Play lands back on that Raid party screen, which has
# no Story card for click_story_card() to find). Shared between Story and Raids -
# confirmed 1.000 confidence against both party screens - see
# modules/gamemode_select._recover_from_leftover_party().
DISBAND_BTN = "assets/templates/disband_btn.png"

VICTORY_TEXT = "assets/templates/victory.png"
DEFEAT_TEXT = "assets/templates/defeat.png"

# Max times to click the "Click anywhere to continue" prompt before giving up on it.
CLICK_ANYWHERE_MAX_CLICKS = 12
RAID_CARD = "assets/templates/raid_card.png"
CHALLENGE_CARD = "assets/templates/challenge_card.png"
CHANGE_GAMEMODE_BTN = "assets/templates/change_gamemode.png"

# Same button, its own crop - used by the run queue when return_to_lobby() finds
# itself stuck on a specific gamemode's own screen (reached via Play Small) instead
# of the general mode-card chooser. Clicking it lands on the same screen clicking
# Play does (the cards), which is why click_play() also treats those cards already
# being up as "nothing left to click" - see modules/lobby.py and
# modules/gamemode_select.click_play().
CHANGE_GAMEMODE_QUEUE_BTN = "assets/templates/change_gamemode_queue.png"
AVAILABLE_IN_TEXT = "assets/templates/available_in.png"
ITEMS_SMALL_BTN = "assets/templates/items_small.png"

# A generic "X" close button on a post-match summary/result card. Used by the run
# queue when moving from one mode's finished match into the next mode's own entry
# point - see modules/lobby.return_to_lobby(). Not needed by any single-mode run
# loop; those already have their own specific way off the result screen.
CLOSE_BTN = "assets/templates/close.png"

# A generic "Back" button - shows up (sometimes more than once in a row) leaving a
# Challenges pass that ended without playing anything (every selected slot was on
# cooldown - "Available in..."), on the way back out to either the raw lobby or the
# next queue step's own entry point. Same run-queue-only scope as CLOSE_BTN above.
BACK_BTN = "assets/templates/back.png"

# The Portals re-entry picker's own hard escape hatch: a small icon that leaves the
# picker outright, followed by a "Return to Lobby" confirmation. Added for a confirmed
# in-game bug (reported live 2026-09-27): clicking "Select Portal" (PORTAL_SELECT_BTN)
# can silently do nothing and leave the player stuck on the Items panel instead of
# reopening the picker - none of BACK_BTN/CLOSE_BTN/DISBAND_BTN above are on that
# screen, so modules.lobby.return_to_lobby() couldn't get out of it until these two
# were added to its own checks. See engine.BotEngine._reenter_portal().
BACK_TO_LOBBY_BTN = "assets/templates/back_to_lobby.png"
RETURN_TO_LOBBY_BTN = "assets/templates/return_to_lobby.png"
# The red Return to Lobby on "Exit Confirmation", which the top bar's door (BACK_TO_LOBBY_BTN is
# that door's icon) opens in any stage. The one above doesn't match it: 0.31 (live 2026-12-26).
EXIT_CONFIRM_BTN = "assets/templates/exit_confirm.png"

# "View Party" - one of the buttons on a challenge's own victory screen (alongside
# Repeat Stage / Select Portal / Leave, depending on gamemode). Confirmed live: this
# is what actually gets off that screen towards Change Gamemode, no separate Exit or
# Play Small click needed first - see gamemode_select.click_view_party().
VIEW_PARTY_BTN = "assets/templates/view_party.png"

# The transient "Game Started!" banner shown for a couple of seconds right when a
# match begins - see stage_player.press_start_after_macro(). Its own on-screen
# window is short, so it is only trusted right after a macro finishes playing, not
# polled continuously.
GAME_STARTED_TEXT = "assets/templates/game_started.png"

# Captured WHILE the wave counter reads exactly "0" - the "0" glyph is baked into
# this crop, so once a wave is actually under way the live counter no longer looks
# like this at all (a different digit is drawn, not this one redrawn smaller). That
# makes plain template matching enough to answer "has a wave started?" without
# reading the number at all - see stage_player.press_start_after_macro().
WAVE_ZERO_TEXT = "assets/templates/waves.png"

# Gamemode categories. Only "story", "raids" and "challenges" are actually wired up
# right now - the rest are listed so they're visible in the GUI, but starting the loop
# on one of them gives a clear "not implemented yet" error instead of silently doing nothing.
GAMEMODES = {
    "story":       {"label": "Story",       "enabled": True},
    "raids":       {"label": "Raids",       "enabled": True},
    "challenges":  {"label": "Challenges",  "enabled": True},
    "expeditions": {"label": "Expeditions", "enabled": True},
    "portals":     {"label": "Portals",     "enabled": True},
    "bossrush":    {"label": "Boss Rush",   "enabled": True},
    "monsterclash": {"label": "Monster Clash", "enabled": True, "hidden": True},   # past event
    "events":      {"label": "Events",      "enabled": True},     # Winter (modules/winter.py); Halloween is hidden
    "rift":        {"label": "Rift",        "enabled": True},     # hourly, alone or between farming (modules/rift.py)
    "others":      {"label": "Others",      "enabled": True},     # Gem Farm / Sharkfang / Sho / Falcon (gem_farm.py, sharkfang.py, sho.py, falcon.py)
}

# Past events: everything about them stays in place, they just aren't offered in the app or on
# Discord. To bring one back, take "hidden" off its line above, or its name out of this list.
HIDDEN_FARMS = ("sharkfang", "halloween")      # inside the Others and Events pages


def mode_hidden(key):
    return bool(GAMEMODES.get(key, {}).get("hidden"))


# How often to click Reconnect on the disconnect popup while waiting to get back in.
RECONNECT_POLL_INTERVAL = 10.0

# Reserved preset name that triggers the game's built-in Auto Play toggle instead of a
# recorded timeline. Always shown in the preset dropdown, never stored as a preset file.
AUTO_PLAY_PRESET_NAME = "Auto Play"

# Fixed Coordinates
# Start Party (Story) and Start (Raids) turned out to be the exact same button
# graphic - confirmed by testing config.START_PARTY_BTN against both screens at
# 1.000 confidence each - just rendered at whatever position that screen's party
# panel happens to land it, which varies with how much content (rewards, party
# slots) sits above it. One shared template covers both; see
# modules/match_start.py's click_start_party()/click_raid_start().
START_PARTY_BTN = "assets/templates/start_party_btn.png"

# Where the Start button actually is, measured with tools/coord_finder.py against the
# real embedded geometry. The template above still decides WHETHER we're on a party
# screen, but this decides WHERE to click, because the match's centre was landing
# just under the button and doing nothing: a same-size variant is a crop taken at a
# predicted position, and if that crop sits a few pixels low then every match made
# from it is low by the same few pixels, forever. A measured point has no such drift.
#
# Story, Raids and Challenges all put the button here once a mode is chosen.
START_BTN_X = 941
START_BTN_Y = 608

# How far the live match may sit from the point above before the match wins instead.
# The point covers the normal case; a party screen carrying unusual reward/party
# content above the button genuinely moves it, and that is a real relocation rather
# than the few-pixel crop drift this is here to cancel out.
START_BTN_MAX_DRIFT = 75

# Raids' OWN Start point - a Raid party holds 6 players (3 rows) where Story/
# Portals/Challenges hold 4 (2 rows), which pushes Start noticeably further down
# than START_BTN_Y above: confirmed live, the button sits ~82 reference-px lower
# there, just past START_BTN_MAX_DRIFT - right on the edge of the "has this moved"
# check, which is what made it land low inconsistently rather than reliably either
# way. Not hand-measured against the embedded geometry like START_BTN_X/Y - there
# was no live game to measure against, so this was extracted from a single
# reference screenshot (Images_For_Claude/Raids/Start_Raid.png, a raw screen
# capture, not a template_capture.py grab) by template-matching START_PARTY_BTN
# against it and scaling the match centre by that screenshot's own size to
# REFERENCE_WIDTH/HEIGHT. Re-measure with tools/coord_finder.py against the real
# embedded window once that's possible - this is a best-effort stand-in until then.
RAID_START_BTN_X = 950
RAID_START_BTN_Y = 690

# Difficulty Selection (Story stages only). Found by vision rather than a fixed
# point - see modules/gamemode_select.click_difficulty(). Template-based clicks don't
# care what resolution or aspect ratio the client is running at, unlike a coordinate
# measured once against one screen.
NORMAL_DIFFICULTY_TEMPLATE = "assets/templates/story/difficulty_normal.png"
HARD_DIFFICULTY_TEMPLATE = "assets/templates/story/difficulty_hard.png"

# Act Selection (Story stages). Each act tile is found by matching its number badge
# rather than clicking a fixed point - see modules/gamemode_select.click_act(). The
# templates are cropped to the number only, above the row of stars, so the same
# template matches the tile whether it has 0, 1, 2 or 3 stars earned.
ACT_TEMPLATES = {
    "act_1":    "assets/templates/story/act_1.png",
    "act_2":    "assets/templates/story/act_2.png",
    "act_3":    "assets/templates/story/act_3.png",
    "act_4":    "assets/templates/story/act_4.png",
    "act_5":    "assets/templates/story/act_5.png",
    "infinite": "assets/templates/story/act_infinite.png",
    "master":   "assets/templates/story/act_master.png",
}
# Master's tile looks different once it's the selected one (blue): the usual picture scores 0.46 on
# it. This is just its letter, cut from a live 1919-wide capture and rescaled: 0.98 on the tile and
# 0.51 at most anywhere else - including the selected "1" tile, which the whole tile scored 0.70 on
# and would have been clicked instead.
ACT_SELECTED_TEMPLATES = {"master": "assets/templates/story/act_master_selected.png"}
TEMPLATE_THRESHOLDS["assets/templates/story/act_master_selected.png"] = 0.78
# Where to put the cursor to scroll the act list when none of its tiles can be seen (reference px).
ACT_LIST_HOVER = (345, 320)

# Raids - same vision-driven approach as Story: the raid card is found by its own
# artwork (see modules/gamemode_select.click_raid()). A second raid means the
# carousel can now scroll past one page, so click_raid() got the same
# scroll-search fallback click_map() already had for Story's maps.
RAIDS = {
    "spirit_city": {"label": "Spirit City", "enabled": True, "template": "assets/templates/raids/map_spirit_city.png"},
    "snowy_castle": {"label": "Snowy Castle", "enabled": True, "template": "assets/templates/raids/map_snowy_castle.png"},
}

# Raid difficulty tiles (1/2/3) - same number-badge matching as Story's acts, see
# modules/gamemode_select.click_raid_difficulty(). difficulty_1.png was cropped from
# its *selected* (red) appearance rather than unselected (grey) like 2 and 3 - unlike
# Story's acts, testing showed it happened to generalize to both states far better
# that way (0.835-1.000 present either way vs 0.486 worst false - see the threshold
# override below), which matters here because a raid's difficulty 1 starts
# pre-selected on a fresh entry the same way Story's Act 1 does.
RAID_DIFFICULTY_TEMPLATES = {
    "1": "assets/templates/raids/difficulty_1.png",
    "2": "assets/templates/raids/difficulty_2.png",
    "3": "assets/templates/raids/difficulty_3.png",
}

# Challenges
# End-of-match "Exit" button (victory screen) - used to advance to the next challenge
# instead of repeating the same one.
CHALLENGE_EXIT_X = 1296
CHALLENGE_EXIT_Y = 166

# "Back" button shown on an already-completed ("Available in...") challenge's info screen
CHALLENGE_BACK_X = 606
CHALLENGE_BACK_Y = 696

# Challenges' own Start button (distinct from Story's Start Party and Raids' Start).
# Used on a cold entry - the first challenge of a run, reached straight from the lobby.
CHALLENGE_START_X = 941
CHALLENGE_START_Y = 608

# The same button sits ~43px higher (~36px at this resolution) once you've finished a
# challenge and picked the next stage, because that screen is laid out differently
# from the first-entry one. Measured in-game. Clicking the cold-entry point there
# lands below the button and the match never starts, which shows up as an endless
# wait for Start Game rather than as an error - nothing reports a click that hit
# nothing.
CHALLENGE_START_AFTER_MATCH_X = 1000
CHALLENGE_START_AFTER_MATCH_Y = 588

# When looping Challenges and an entire pass finds nothing playable (everything on
# cooldown), how long to wait before trying the whole sequence again. Regular
# Challenges refresh individually every ~10 minutes, so this doesn't need to be long -
# it just avoids hammering through Back-clicks nonstop while nothing has changed.
CHALLENGE_LOOP_WAIT_SECONDS = 60.0

CHALLENGE_CATEGORIES = {
    "regular": {"label": "Regular Challenge", "x": 384, "y": 257, "template": "assets/templates/challenge_regular.png"},
    "daily":   {"label": "Daily Challenge",   "x": 384, "y": 394, "template": "assets/templates/challenge_daily.png"},
    "weekly":  {"label": "Weekly Challenge",  "x": 384, "y": 534, "template": "assets/templates/challenge_weekly.png"},
}
# How far (reference px) a category's title may be from its fixed point and still be trusted.
# The titles look alike, and less than the gap between two categories (~137) rules out the
# wrong one.
CHALLENGE_CATEGORY_REACH = 100

CHALLENGE_SLOTS = {
    "regular_1": {"label": "Regular Challenge 1", "category": "regular", "x": 663, "y": 314},
    "regular_2": {"label": "Regular Challenge 2", "category": "regular", "x": 643, "y": 484},
    "regular_3": {"label": "Regular Challenge 3", "category": "regular", "x": 643, "y": 649},
    "daily":     {"label": "Daily Challenge",     "category": "daily",   "x": 663, "y": 314},
    "weekly":    {"label": "Weekly Challenge",    "category": "weekly",  "x": 663, "y": 314},
}

# --- Portals ---
ITEMS_BTN = "assets/templates/items.png"
PORTALS_TAB_X = 363
PORTALS_TAB_Y = 278
ACTIVATE_PORTAL_BTN = "assets/templates/activate_portal.png"
# Portal's own Start button is config.START_PARTY_BTN - see match_start.click_portal_start().

# Best-guess pause between Activate Portal registering and clicking Start - the screen
# transition needs a moment, otherwise the Start click can land before the button is
# actually there yet. Needs live tuning.
PORTAL_ACTIVATE_TO_START_DELAY = 0.8

# The portal list's search box, and the first result under it.
#
# Portals are picked by TYPING, not by scrolling and recognising cards. Searching
# "Sum" filters the list down to the Summer portals and puts the best one you own at
# the top, so clicking the first result always enters the highest tier available -
# without the bot needing to know anything about tiers, card artwork, or how far down
# the list something sits. It also can't run out: as the reward screen keeps handing
# you portals, the top result just keeps being whatever the best one currently is.
PORTAL_SEARCH_BOX_X = 1028
PORTAL_SEARCH_BOX_Y = 173
PORTAL_FIRST_RESULT_X = 532
PORTAL_FIRST_RESULT_Y = 268

# The post-reward re-entry picker (opened by clicking "Select Portal") uses the same
# search box as the lobby's Items -> Portals screen, but its results list sits shifted
# slightly to the LEFT of where the lobby's does. Clicking the lobby's first-result
# point there was landing just past the first card and hitting the SECOND result
# instead - the wrong portal, every time. This is that screen's own first-result
# point instead.
PORTAL_RESELECT_FIRST_RESULT_X = 396
PORTAL_RESELECT_FIRST_RESULT_Y = 266

# The search box is DOUBLE-clicked before typing so any previous term is selected and
# gets replaced, rather than the new one being appended to it ("SumSum" matches
# nothing). Then a pause to let the list filter before the first result is clicked -
# clicking too early hits whatever was in that slot before the filter applied.
PORTAL_SEARCH_TYPE_DELAY = 0.05   # between keystrokes
PORTAL_SEARCH_FILTER_DELAY = 0.8  # after typing, before clicking the first result

PORTALS = {
    "summer":    {"label": "Summer Portal",         "enabled": True, "search": "Sum"},
    "skyruins":  {"label": "Sky Ruin's Portal",     "enabled": True, "search": "Sky"},
    "sovereign": {"label": "Sovereign Portal",      "enabled": True, "search": "Sov"},
    "lightning": {"label": "Lightning God's Portal","enabled": True, "search": "Lig"},
    # Auto Play only, like Sky Ruin's - no fishing walk (see PORTAL_WALK_CATEGORIES in gui.py
    # / PORTAL_FISH_CATEGORIES in ui_qt/pages.py, which list only the portals that fish).
    "infernal":  {"label": "Infernal Portal",       "enabled": True, "search": "Inf"},
}

# Fishing
FISHING_BTN = "assets/templates/fishing.png"

# The fishing rank badge that sits bottom-right while a rod is actively fishing. Six
# ranks exist and a player shows exactly one, so these are alternatives: any of them
# matching means "still fishing", none matching means the badge is gone.
#
# What this is FOR matters, because a badge check like this was removed once before
# for good reason. It is a gate on the periodic re-CAST only - never on re-equipping.
# The old removed logic re-clicked the fishing button when it thought the rod was
# unequipped, so a false negative actively un-equipped a working session. Gating a
# cast is the harmless direction: a false negative just skips one click and tries
# again a few seconds later.
#
# The gate exists because the cast is otherwise a blind timer that keeps firing after
# the match has ended, straight into the post-match screens - which is exactly how a
# won Portals match could end up with its Victory/Select Portal screen clicked past
# before the loop ever got to read it. The badge disappears when the match does, so
# it's the signal that says "a match is still live, casting is safe".
# Only rank 1. The game cycles six rank badges and a player shows exactly one of them,
# so the other five were never going to match on this account - they only cost five
# template matches per tick to rule out, every tick. The other five crops are parked in
# _quarantine/ rather than deleted, since a different account would need them back.
FISHING_RANK_TEMPLATES = ["assets/templates/fishing/1.png"]

# Auto Play has no macro of its own to carry a walk in, so fishing there plays this
# separately recorded one first, to get the character near water - recorded the
# normal way (this portal's own "My macro" slot, i.e. presets/portal_{category}_
# {this name}.json - see stage_player.play_preset), just under this reserved name
# instead of one the player picks in the UI. Played once per fresh entry, then cast
# at the Portals page's configured spot (PORTAL_AUTOPLAY_FISH_X/Y_DEFAULT below,
# unless changed) rather than wherever the cursor happens to be - see
# modules.fishing.start_fishing. If it hasn't been recorded for a given portal
# category yet, fishing still goes ahead and casts at that same spot from wherever
# Auto Play already is - see run_portal().
#
# Correctly spelled. PORTAL_AUTOPLAY_WALK_PRESET_LEGACY below is the original name
# (missing the "n") this app's shipped placeholder used, and told players to record
# over verbatim - a real player recorded a perfectly good walk under the CORRECT
# spelling instead, and the bot silently went on playing the old placeholder forever,
# since nothing ever looked for the new file. See engine.py's
# _autoplay_walk_preset_name(), which checks both so neither past nor future
# instructions relying on either spelling can go silently unused again.
PORTAL_AUTOPLAY_WALK_PRESET = "autoplay_movement"
PORTAL_AUTOPLAY_WALK_PRESET_LEGACY = "autoplay_movemet"

# Cast point for fishing, always used now rather than wherever the cursor happens to
# be left (see modules.fishing.start_fishing) - the option under Fishing in the
# Portals page. These are just the pre-filled starting values, measured against the
# bundled PORTAL_AUTOPLAY_WALK_PRESET recording for Summer; the Portals page keeps
# its OWN value per portal category (ui_qt/pages.py's PortalsPage), since Summer and
# Sovereign are different maps with this spot in a different place on screen - a
# single shared value would be right for whichever one it was measured on and
# silently wrong for the other.
PORTAL_AUTOPLAY_FISH_X_DEFAULT = 666
PORTAL_AUTOPLAY_FISH_Y_DEFAULT = 389

# Post-match 3-portal reward choice + traitless-avoidance
REWARD_SELECT_TEXT = "assets/templates/auto_select.png"  # signals the 3-portal reward screen is up
TRAITLESS_TEXT = "assets/templates/traitless.png"
PORTAL_REWARD_SLOTS = [(349, 471), (804, 496), (1202, 493)]

# Moved to between checking each reward slot's trait, so the game genuinely
# registers a mouseover leave/enter transition instead of a stale tooltip from the
# previous slot lingering into the next slot's screenshot (jumping straight between
# two hover targets can skip the leave event entirely). Well below the reward cards.
PORTAL_REWARD_NEUTRAL_POINT = (573, 227)

# Two different buttons in the re-selection flow, despite the similar names/text:
#   PORTAL_SELECT_BTN         "Select Portal" - clicked right after picking a reward,
#                             to reopen the portal picker.
#   PORTAL_CONFIRM_SELECT_BTN "Select" (green) - clicked after the searched-for
#                             portal is chosen in that picker, to confirm it and
#                             restart the match. Reusing PORTAL_SELECT_BTN here too
#                             was the bug: that text never appears a second time, so
#                             the confirm click silently timed out and the portal
#                             search result sat clicked but never confirmed.
# Text-only for the same reason as REPEAT_STAGE_BTN: the old whole-button crop
# (select_portal.png) is the wide victory-screen button and read 0.705 on the narrower
# defeat-screen one. The text: 1.00 on both, <= 0.56 on every other button.
PORTAL_SELECT_BTN = "assets/templates/select_portal_text.png"
PORTAL_CONFIRM_SELECT_BTN = "assets/templates/portal_select.png"

# Neutral point to hover the cursor over the map carousel while scroll-wheeling pages
MAP_CAROUSEL_HOVER_X = 533
MAP_CAROUSEL_HOVER_Y = 333

# Camera Anchor Tuning (adjust by eye in-game if the zoom/pitch overshoots or undershoots)
CAMERA_ZOOM_IN_STEPS = 28    # scroll-up notches; kept just short of forcing first-person (avoids pitch flip)
CAMERA_PITCH_STEPS = 15      # number of right-drag pitch pulses
CAMERA_PITCH_STEP_SIZE = 30  # mickeys per pulse; lower = less risk of overshooting past top-down
CAMERA_ZOOM_OUT_STEPS = 30   # scroll-down notches to reach max camera distance

# Extra scroll-down notches sent past CAMERA_ZOOM_OUT_STEPS (and past any custom
# zoom_out_steps a caller passes) as a safety margin against dropped/coalesced scroll
# events on a slow machine - see anchor_camera()'s own comment. Zoom-out has a hard
# max-distance clamp, so overshooting it is a no-op; undershooting it is the bug this
# exists to prevent (a tester's camera stopped half zoomed-out, confirmed live 2026-09-27).
CAMERA_ZOOM_OUT_OVERSHOOT_STEPS = 6

def _default_acts():
    """Returns a fresh acts dict so each map owns its own copy (not a shared reference)."""
    return {
        "act_1":    {"label": "Act 1",    "enabled": True},
        "act_2":    {"label": "Act 2",    "enabled": True},
        "act_3":    {"label": "Act 3",    "enabled": True},
        "act_4":    {"label": "Act 4",    "enabled": True},
        "act_5":    {"label": "Act 5",    "enabled": True},
        "infinite": {"label": "Infinite", "enabled": True},
        "master":   {"label": "Master",   "enabled": True},
    }

# Each map is identified by the distinctive island artwork on its carousel card
# rather than a page/slot position - see modules/gamemode_select.click_map(). That
# artwork doesn't move if the carousel is reordered or the list scrolls to a
# different starting point, which a fixed slot index would silently get wrong.
MAPS = {
    "school_grounds":    {"label": "School Grounds",    "enabled": True, "template": "assets/templates/story/map_school_grounds.png", "acts": _default_acts()},
    "flower_forest":     {"label": "Flower Forest",     "enabled": True, "template": "assets/templates/story/map_flower_forest.png", "acts": _default_acts()},
    "rose_kingdom":      {"label": "Rose Kingdom",      "enabled": True, "template": "assets/templates/story/map_rose_kingdom.png", "acts": _default_acts()},
    "fairy_king_forest": {"label": "Fairy King Forest", "enabled": True, "template": "assets/templates/story/map_fairy_king_forest.png", "acts": _default_acts()},
    "kings_tomb":        {"label": "King's Tomb",       "enabled": True, "template": "assets/templates/story/map_kings_tomb.png", "acts": _default_acts()},
    "east_town":         {"label": "East Town",         "enabled": True, "template": "assets/templates/story/map_east_town.png", "acts": _default_acts()},
    "crimson_shore":     {"label": "Crimson Shore",     "enabled": True, "template": "assets/templates/story/map_crimson_shore.png", "acts": _default_acts()},
    "flaming_monastery": {"label": "Flaming Monastery", "enabled": True, "template": "assets/templates/story/map_flaming_monastery.png", "acts": _default_acts()},
    "hollow_desert":     {"label": "Hollow Desert",     "enabled": True, "template": "assets/templates/story/map_hollow_desert.png", "acts": _default_acts()},
}

# The linear campaign order Auto Next climbs through: Act 1-5 of one map, then Act 1
# of the next map, in MAPS' own dict order (which matches the carousel's left-to-right
# page order). Infinite and Master are deliberately excluded - they're side content
# reached by picking them explicitly, not part of the story's main progression, and
# there's no confirmed evidence of what (if anything) "Next Stage" does after Master.
STORY_AUTO_NEXT_ACTS = ["act_1", "act_2", "act_3", "act_4", "act_5"]


def next_story_stage(map_key, act_key):
    """
    The (map_key, act_key) that comes after this one in the Auto Next chain, or None
    if this was the last act of the last map - Auto Next stops cleanly there rather
    than guessing at Infinite/Master or looping back to the start.
    """
    map_keys = list(MAPS.keys())
    if map_key not in map_keys or act_key not in STORY_AUTO_NEXT_ACTS:
        return None

    act_index = STORY_AUTO_NEXT_ACTS.index(act_key)
    if act_index + 1 < len(STORY_AUTO_NEXT_ACTS):
        return map_key, STORY_AUTO_NEXT_ACTS[act_index + 1]

    map_index = map_keys.index(map_key)
    if map_index + 1 < len(map_keys):
        return map_keys[map_index + 1], STORY_AUTO_NEXT_ACTS[0]

    return None


# --- Expeditions ---
# Play -> Expeditions card -> one of four expedition maps -> Increase Difficulty (0-2
# clicks) -> Select Stage -> Start. In the stage: open the Expedition Map and route
# through the nodes that give the most of the chosen material, anchor the camera,
# place units with a recorded macro (this mode has no Auto Play), then Start Game.
# During the run the bot answers whatever pops up (upgrade cards, encounters,
# checkpoints, Start Game at defense nodes) and extracts at the second checkpoint.
# See modules/expedition.py and modules/expedition_map.py.
EXPEDITION_DIR = "assets/templates/expeditions"
_EXP_MAP_DIR = f"{EXPEDITION_DIR}/Expedition_Map"

EXPEDITIONS_CARD = f"{EXPEDITION_DIR}/Expeditions_Card.png"
EXP_INCREASE_DIFFICULTY = f"{EXPEDITION_DIR}/Increase_Difficulty.png"
EXP_SELECT_STAGE_BTN = f"{EXPEDITION_DIR}/Select_Stage.png"
EXP_MAP_BTN = f"{EXPEDITION_DIR}/Expedition_Map.png"
EXP_CONTINUE_BTN = f"{EXPEDITION_DIR}/Continue_Button.png"
EXP_AFTER_CONTINUE_BTN = f"{EXPEDITION_DIR}/After_Continue.png"
EXP_EXTRACT_BTN = f"{EXPEDITION_DIR}/Extract.png"
EXP_AFTER_EXTRACT_BTN = f"{EXPEDITION_DIR}/After_Extract.png"
EXP_REPEAT_STAGE_BTN = f"{EXPEDITION_DIR}/Repeat_Stage.png"
EXP_SELECT_UPGRADE_TEXT = f"{EXPEDITION_DIR}/Select_An_Upgrade.png"
# It scored 0.40 at most on 103 saved screens without the cards, so a lower bar loses nothing: the
# cards' look can drift with the game, and a miss leaves the run waiting.
TEMPLATE_THRESHOLDS[EXP_SELECT_UPGRADE_TEXT] = 0.65
EXP_ENCOUNTER_SIGNAL = f"{EXPEDITION_DIR}/Encounter_Signal.png"
# A second "this popup is an encounter" signal: the small "!" icon on the encounter bar
# (2026-09-28). Captured at 1919 wide and rescaled by 1600/1919 (originals in
# encounters/_original_1919x1079/). Kept at the default strict bar on purpose: this small
# icon scored up to 0.68 on unrelated screens, and a false hit would make a real
# checkpoint read as an encounter (so it never extracts). The encounter's own buttons
# in that folder turned out to be the same buttons as EXP_CONTINUE_BTN /
# EXP_AFTER_CONTINUE_BTN (0.96 / 0.87 once rescaled), so those two still do the clicking.
EXP_ENCOUNTER_BAR = f"{EXPEDITION_DIR}/encounters/encounter_bar.png"
# The "Lvl" tag every unit card in the hotbar carries, whatever the unit - cropped from
# Full_Units_Bar.png. Found = units are still waiting to be placed. See
# modules/expedition.py (_units_in_bar) for how it is searched and the measured scores.
EXP_UNIT_LVL_TAG = f"{EXPEDITION_DIR}/Unit_Lvl_Tag.png"
EXP_BACK_BTN = f"{_EXP_MAP_DIR}/Back_Button.png"
EXP_CLOSE_BTN = f"{_EXP_MAP_DIR}/Close_Button.png"
# The teal skull under the boss node. Only used to find (and ignore) the boss's own
# reward strip, which carries the same material icons as real nodes.
EXP_BOSS_SKULL = f"{_EXP_MAP_DIR}/Boss_Skull.png"

EXPEDITIONS = {
    "school_grounds": {"label": "School Grounds", "enabled": True, "material": "cursed_timber",
                       "template": f"{EXPEDITION_DIR}/School_Grounds.png"},
    "flower_forest":  {"label": "Flower Forest",  "enabled": True, "material": "lush_dirt",
                       "template": f"{EXPEDITION_DIR}/Flower_Forest.png"},
    "rose_kingdom":   {"label": "Rose Kingdom",   "enabled": True, "material": "aqua_shard",
                       "template": f"{EXPEDITION_DIR}/Rose_Kingdom.png"},
    "east_town":      {"label": "East Town",      "enabled": True, "material": "mechanical_scrap",
                       "template": f"{EXPEDITION_DIR}/East_Town.png"},
}
# On the 2026-11 screen these score 0.87-0.93 against the 0.85 default: too close for the card
# that's highlighted as selected. The next map along is 0.44 at most, so 0.75 is safe.
for _exp in EXPEDITIONS.values():
    TEMPLATE_THRESHOLDS.setdefault(_exp["template"], 0.75)

# "icons" are the small reward icons above map nodes. A node's icon box is tinted by
# rarity (green, pink, teal, blue...), and colour matching is what keeps Fuel Cell and
# Aqua Shard apart (both blue crystals), so Fuel Cell - which appears on every map in
# every tint - carries one crop per tint seen. "card" is the artwork of that material's
# card in the Route Rewards bar, used to find the card before reading its count.
EXPEDITION_MATERIALS = {
    "cursed_timber":    {"label": "Cursed Timber",
                         "icons": [f"{_EXP_MAP_DIR}/Cursed_Timber_Icon.png"],
                         "card": f"{_EXP_MAP_DIR}/Route_Cards/cursed_timber.png"},
    "lush_dirt":        {"label": "Lush Dirt",
                         "icons": [f"{_EXP_MAP_DIR}/Lush_Dirt_Icon.png"],
                         "card": f"{_EXP_MAP_DIR}/Route_Cards/lush_dirt.png"},
    "aqua_shard":       {"label": "Aqua Shard",
                         "icons": [f"{_EXP_MAP_DIR}/Aqua_Shard_Icon.png"],
                         "card": f"{_EXP_MAP_DIR}/Route_Cards/aqua_shard.png"},
    "mechanical_scrap": {"label": "Mechanical Scrap",
                         "icons": [f"{_EXP_MAP_DIR}/Mechanical_Scrap_Icon.png"],
                         "card": f"{_EXP_MAP_DIR}/Route_Cards/mechanical_scrap.png"},
    "fuel_cell":        {"label": "Fuel Cell",
                         "icons": [f"{_EXP_MAP_DIR}/Fuel_Cell_Icon.png",
                                   f"{_EXP_MAP_DIR}/Icon_Variants/Fuel_Cell_green.png",
                                   f"{_EXP_MAP_DIR}/Icon_Variants/Fuel_Cell_pink.png",
                                   f"{_EXP_MAP_DIR}/Icon_Variants/Fuel_Cell_teal.png",
                                   f"{_EXP_MAP_DIR}/Icon_Variants/Fuel_Cell_lime.png"],
                         "card": f"{_EXP_MAP_DIR}/Route_Cards/fuel_cell.png"},
}
EXPEDITION_RANDOM_MATERIAL = "random"

# The zoom of the map each icon crop above was taken from (the map zooms to fit its
# node layout - see modules/expedition_map.py). Measured with the boss skull on each
# source map. A crop is resized by live_map_zoom / its zoom before matching. A new
# icon crop needs its own entry here; anything missing is assumed 1.0.
EXPEDITION_ICON_NATIVE_ZOOM = {
    f"{_EXP_MAP_DIR}/Cursed_Timber_Icon.png": 0.89,
    f"{_EXP_MAP_DIR}/Lush_Dirt_Icon.png": 1.02,
    f"{_EXP_MAP_DIR}/Aqua_Shard_Icon.png": 1.02,
    f"{_EXP_MAP_DIR}/Mechanical_Scrap_Icon.png": 1.02,
    f"{_EXP_MAP_DIR}/Fuel_Cell_Icon.png": 1.02,
    f"{_EXP_MAP_DIR}/Icon_Variants/Fuel_Cell_green.png": 0.89,
    f"{_EXP_MAP_DIR}/Icon_Variants/Fuel_Cell_pink.png": 0.89,
    f"{_EXP_MAP_DIR}/Icon_Variants/Fuel_Cell_teal.png": 0.89,
    f"{_EXP_MAP_DIR}/Icon_Variants/Fuel_Cell_lime.png": 1.02,
}

# The unit macro is shared by all four maps - the payload is the same everywhere - so
# it lives in one preset slot: presets/expedition_payload_<name>.json.
# Portal macros are saved per portal kind: presets/portal_<category>_<name>.json
PORTAL_PRESET_LOCATION = "portal"
EXPEDITION_PRESET_LOCATION = "expedition"
EXPEDITION_PRESET_VARIANT = "payload"

# Continue at the first checkpoint, Extract at this one (the checkpoint after the boss).
EXPEDITION_EXTRACT_AT_CHECKPOINT = 2

# Longest a run may go without ANY recognised popup/button before it counts as stuck.
# Longer than a normal match's limit: a single defense node can run for many minutes.
EXPEDITION_STUCK_TIMEOUT = 1500.0

# Camera zoom-out for Expeditions, in wheel notches (0 = stay zoomed in close, 30 = the
# full zoom-out every other mode uses, CAMERA_ZOOM_OUT_STEPS). This is only the
# DEFAULT: the slider in the Expeditions panel overrides it and is saved in
# settings.json, so it can be changed without rebuilding. Re-record the unit macro
# after changing it - the macro's clicks assume the camera it was recorded with.
EXPEDITION_CAMERA_ZOOM_OUT_STEPS = 13


# --- Boss Rush ---
# Play -> Boss Rush card -> Select Stage -> Start -> Start Game -> the hub map with 6
# gates. Clear all 6 (always the same map and units - see modules/bossrush.py's hotbar
# check, the same one Expeditions uses, for why the unit macro only actually plays when
# there's something left to place), each cleared gate returning to the same fixed hub
# spot to pick another, until a final Start Game offers the boss fight - its own
# separate macro. Beating the boss offers the common Repeat Stage button, then another
# Start Game, which starts the 6 gates over from gate 1.
#
# No autoplay at all in this mode - every fight (gate or boss) is a recorded macro the
# player makes themselves (F8 in-game). See modules/bossrush.py.
BOSSRUSH_DIR = "assets/templates/bossrush"

# Every crop in this folder must be at the bot's 1600x900 reference scale. The originals
# were captured from a 1919x1079 window (1.2x too big, so nothing matched) and were
# rescaled by 1600/1919; the untouched originals are in bossrush/_original_1919x1079/.
# New crops: capture them with tools/template_capture.py while Roblox is pinned.
BOSSRUSH_CARD = f"{BOSSRUSH_DIR}/bossrush_card.png"
BOSSRUSH_MAP_TILE = f"{BOSSRUSH_DIR}/bossrush_template.png"    # the "Boss Rush - District 7" tile on the stage screen
BOSSRUSH_SELECT_STAGE_BTN = f"{BOSSRUSH_DIR}/select_stage.png"
BOSSRUSH_START_BTN = f"{BOSSRUSH_DIR}/start_button.png"       # the party screen's Start, before the run begins
# Entering the hub, a gate, or the boss - the same green button every other mode uses, so
# its proper 1600x900 capture is used rather than the rescaled crop in bossrush/ (which
# scored only 0.24-0.45 live: shrunk text, see BOSSRUSH_DIR above).
BOSSRUSH_START_GAME_BTN = START_GAME_BTN
BOSSRUSH_ENTER_GATE_BTN = f"{BOSSRUSH_DIR}/enter_gate.png"
BOSSRUSH_GATE = f"{BOSSRUSH_DIR}/gate.png"                    # the "Gate" labels over the hub - steering target once the camera is anchored (their size depends on zoom)
BOSSRUSH_SELECT_CARD = f"{BOSSRUSH_DIR}/pick_card.png"       # "Pick Card / Select a card!" header (select_card.png is a full screenshot)
BOSSRUSH_CONTINUE_BTN = f"{BOSSRUSH_DIR}/continue.png"
# The "Crimson Captain" boss nameplate in the hub's HUD. HUD, not a label in the world,
# so unlike BOSSRUSH_GATE it's the same size whatever the camera is doing - it's what
# proves "we're on the Boss Rush map" before the camera has been anchored. Needed
# because the hub's Start Game button doesn't always show: a tester's hub (2026-09-27)
# had none at all (most likely the game's own Auto Start setting took it), and the
# bot, waiting only for that button, sat there until it timed out.
BOSSRUSH_MAP_HUD = f"{BOSSRUSH_DIR}/crimson_captain.png"
# Once the hub HUD is up, how long Start Game still gets to appear before the run
# carries on without it (Auto Start mode - see BossRushRunner._enter_hub).
BOSSRUSH_START_GAME_GRACE = 12.0

# --- Getting to a gate when the recorded walk falls short -----------------------------
# A recorded walk is blind: one late key-up and the character stops short of the gate
# with no "Enter Gate" prompt (live 2026-09-29: 5 perfect runs, then run 6's gate-4
# walk ended off the prompt and the bot pressed E at nothing 4 times and stopped).
# Fallback 1 - steer by sight: find the "Gate" labels (BOSSRUSH_GATE; all six score
# >= 0.90 on the anchored hub, nothing else in the repo reaches the bar), pick the
# closest, and walk at it in short WASD pulses (jumping when a pulse doesn't move the
# picture) until the prompt shows. The character sits at the middle of the frame -
# the camera follows it.
BOSSRUSH_PLAYER_POS = (800, 450)
# Where a gate's label sits relative to the character when the prompt is up. A guess
# until the first good walk to each gate - the runner then learns the real offset per
# gate from the frame where the prompt was seen (BossRushRunner._learn_gate_offset).
BOSSRUSH_GATE_LABEL_OFFSET = (0, -40)
BOSSRUSH_SEEK_TIMEOUT = 25.0          # seconds of steering before giving up on it
BOSSRUSH_SEEK_MAX_PULSE = 0.35        # longest single key press while steering
BOSSRUSH_SEEK_START_SPEED = 150.0     # px/s guess for walking speed; measured as it goes
# Fallback 2 - start over: Settings (the gear in the top bar) -> Teleport to Spawn puts
# the character back where every walk was recorded from, and the walk is played again.
# All three cropped from real 1600x900 frames (the gear in the top bar, the "Teleport To
# Spawn" button in the Settings panel, the panel's red X). The panel's own buttons sit at
# fixed spots: gear (274, 34), Teleport (862, 470), X (1316, 167).
SETTINGS_BTN = "assets/templates/settings.png"
TELEPORT_SPAWN_BTN = "assets/templates/teleport_spawn.png"
SETTINGS_CLOSE_BTN = "assets/templates/close_x.png"
# The user's own crop of the same X (bigger, with the panel's edge around it, so it scores
# lower - 0.62 on a real frame, right position). Only ever accepted near (1316, 167).
CLOSE_SETTINGS_BTN = "assets/templates/close_settings.png"
# The panel's search box (empty state, "Search..."). Reset-to-spawn types "teleport" into it
# so the Teleport To Spawn row is the first result wherever the list happens to be scrolled.
SETTINGS_SEARCH_BAR = "assets/templates/search_Bar.png"
SETTINGS_SEARCH_POS = (934, 175)
BOSSRUSH_GATE_RESETS = 3              # teleport-and-rewalk rounds before the run stops
# A gate normally clears in 60-75s. Past this with no card, the fight is stuck (units
# never placed, a fight that can't be won) - much sooner than BOSSRUSH_STUCK_TIMEOUT.
BOSSRUSH_GATE_FIGHT_TIMEOUT = 480.0
# A restart within this long of the last cleared gate picks the cycle up where it was
# (BossRushRunner._resume_mid_cycle) instead of walking gate 1 again. Never Stop waits
# at most 300s before a restart, so this covers every restart it makes.
BOSSRUSH_RESUME_WINDOW = 900.0

# Gate-clear and boss macros are shared across all 6 gates / every cycle (same map,
# same units every time) - one preset slot each, not one per gate:
# presets/bossrush_gate_<name>.json, presets/bossrush_boss_<name>.json.
#
# Reaching a gate is a SEPARATE, walk-only preset per gate (the hub camera/position
# resets to the same fixed spot after every gate clear, confirmed live 2026-09-26) -
# its own preset slot too, one per gate: presets/bossrush_walk_gate{N}_<name>.json.
# Each gate's slot is picked with the same New/Record widget as every other macro in
# the app (see ui_qt/pages.py BossRushPage) rather than a hardcoded single recording,
# so a user can keep more than one walk per gate if they ever want to.
BOSSRUSH_PRESET_LOCATION = "bossrush"
BOSSRUSH_GATE_VARIANT = "gate"
BOSSRUSH_BOSS_VARIANT = "boss"
BOSSRUSH_TOTAL_GATES = 6


def bossrush_walk_variant(gate_number):
    return f"walk_gate{gate_number}"

# Boss Rush shares Expeditions' "Lvl" hotbar tag check (config.EXP_UNIT_LVL_TAG) rather
# than needing its own crop - it's the same UI element in the same game.

# Longest a single gate/boss fight may run with no recognised popup/button before it
# counts as stuck. Same order of magnitude as Expeditions' defense nodes - a boss fight
# especially could run long.
BOSSRUSH_STUCK_TIMEOUT = 1500.0

# --- Monster Clash (event) ---
# Lobby -> Events -> Monster Clash -> Play Event -> Play - Choose Stage -> Select Stage
# -> Start, then the game's Auto Play does the fighting. Two ways to run it (see
# modules/monster_clash.py):
#   "farm" - the game's Auto Start + Auto Retry ON: the stage repeats by itself, so the
#            bot only keeps the run alive (reconnects, anti-AFK, a Start Game / Repeat
#            Stage click if one ever shows).
#   "rift" - Auto Start + Auto Retry OFF (the rift can only spawn then): walk to the spot
#            before each match; at the end, E at "Start Rift" if it showed, else Repeat
#            Stage. The rift's own end (victory panel) is left via its X and the in-game
#            small Events button, which leads into the same menus.
#
# The crops were captured at 1920x1080-ish and rescaled by 1600/1919 - measured: this
# game's UI in those captures is drawn 1.20-1.22x the bot's 1600x900 frame (Auto Play
# and Game Results, both already-correct 1600x900 crops, matched best at that size).
# Choose Stage fit best at 0.86 on a real frame and was cut at that. The untouched
# captures are in monster_clash/_original_1920x1080/.
MONSTER_CLASH_DIR = "assets/templates/monster_clash"
MONSTER_CLASH_EVENTS_BTN = f"{MONSTER_CLASH_DIR}/events.png"           # the lobby's Events button (left column)
MONSTER_CLASH_EVENTS_SMALL_BTN = f"{MONSTER_CLASH_DIR}/events_small.png"  # the same, as an icon in the in-game bottom bar
MONSTER_CLASH_CARD = f"{MONSTER_CLASH_DIR}/monster_clash.png"          # "Battle Event / Monster Clash" card
MONSTER_CLASH_PLAY_EVENT_BTN = f"{MONSTER_CLASH_DIR}/play_event.png"
MONSTER_CLASH_CHOOSE_STAGE_BTN = f"{MONSTER_CLASH_DIR}/choose_stage.png"
MONSTER_CLASH_SELECT_STAGE_BTN = f"{MONSTER_CLASH_DIR}/select_stage.png"
MONSTER_CLASH_START_BTN = f"{MONSTER_CLASH_DIR}/start.png"             # the party screen's Start
# "E / Monster's Rift / Start Rift" - the helicopter's prompt at the end of a match.
# 0.99 on its own screen, <= 0.33 on every other frame checked.
MONSTER_CLASH_START_RIFT = f"{MONSTER_CLASH_DIR}/start_rift.png"
# The red X on the rift's victory panel.
MONSTER_CLASH_CLOSE_GUI_BTN = f"{MONSTER_CLASH_DIR}/close_gui.png"

for _path in (MONSTER_CLASH_EVENTS_BTN, MONSTER_CLASH_EVENTS_SMALL_BTN, MONSTER_CLASH_CARD,
              MONSTER_CLASH_PLAY_EVENT_BTN, MONSTER_CLASH_CHOOSE_STAGE_BTN, MONSTER_CLASH_SELECT_STAGE_BTN,
              MONSTER_CLASH_START_BTN, MONSTER_CLASH_START_RIFT, MONSTER_CLASH_CLOSE_GUI_BTN):
    # Rescaled crops: real sightings 0.79-0.99, nothing else checked reached 0.50 (the
    # green menu buttons look alike crop-to-crop, up to 0.76 - see _next_is_up).
    TEMPLATE_THRESHOLDS.setdefault(_path, 0.70)

# Per-button bars from the real scores of a 16-hour run (2026-10-08), each well above
# what look-alikes reach and below what the real button scored. Start's old 0.70 let a
# different green button on the stage-select screen through at 0.71: Select Stage was
# skipped and every rejoin after a rift stalled on the party screen.
TEMPLATE_THRESHOLDS.update({
    MONSTER_CLASH_START_BTN: 0.85,           # real 0.97, wrong button 0.71
    MONSTER_CLASH_SELECT_STAGE_BTN: 0.78,    # real 0.87
    MONSTER_CLASH_CHOOSE_STAGE_BTN: 0.80,    # real 0.89-0.90
    MONSTER_CLASH_EVENTS_SMALL_BTN: 0.85,    # real 0.97
    MONSTER_CLASH_CLOSE_GUI_BTN: 0.85,       # real 0.94
    # Live 0.788-0.798 (2026-10-08 - a rift was lost at 0.80: the prompt sat just under the bar for a
    # minute); 0.99 was only on the screenshot the crop was cut from. Nothing else tops 0.31.
    MONSTER_CLASH_START_RIFT: 0.70,
    MONSTER_CLASH_EVENTS_BTN: 0.78,          # real 0.88-0.89
})

MONSTER_CLASH_MODES = {
    "farm": "Farm (Auto Retry on)",
    "rift": "Rift hunt (Auto Retry off)",
}

# Rift hunt's walk to the helicopter's landing spot - walk only, recorded from the stage's
# spawn: presets/monsterclash_heli_walk_<name>.json (shipped default: monster_rush_default).
MONSTER_CLASH_PRESET_LOCATION = "monsterclash"
MONSTER_CLASH_WALK_VARIANT = "heli_walk"

# Rift hunt, after a match: how long to watch for "Start Rift" before taking Repeat Stage.
MONSTER_CLASH_RIFT_WAIT = 12.0
# The rift's arrival cutscene: after a match with no Repeat Stage and no Game Results on
# screen, how long to wait (hands off) for "Start Rift" to show.
MONSTER_CLASH_CUTSCENE_WAIT = 180.0
# A Start Game seen this soon after starting a match is that match's own button fading out.
MONSTER_CLASH_MIN_MATCH = 20.0

# --- Sharkfang Farm (Others page, limited Tidal Siege event - remove when it ends) ------
# Captured at 1920x1080 and rescaled 1600/1919 like Monster Clash's (originals kept
# locally in sharkfang/_original_1920x1080/). See modules/sharkfang.py.
SHARKFANG_DIR = "assets/templates/sharkfang"
SHARKFANG_EVENTS_BTN = f"{SHARKFANG_DIR}/events.png"                 # the lobby's Events button
SHARKFANG_TIDAL_SIEGE_CARD = f"{SHARKFANG_DIR}/tidal_siege.png"      # "Summer Event / Tidal Siege" card
SHARKFANG_EVENT_GAMEMODE_BTN = f"{SHARKFANG_DIR}/event_gamemode.png"
# Mode Selection, after Event Gamemode: the Event Mode card's label ("Event Mode / Infinite &
# Fishing Gamemode!") - the card's art moves (0.69), the label doesn't (0.995 on two captures,
# 0.41 on Portal Mode's).
SHARKFANG_EVENT_MODE_CARD = f"{SHARKFANG_DIR}/event_mode.png"
SHARKFANG_SELECT_STAGE_BTN = f"{SHARKFANG_DIR}/select_stage.png"
SHARKFANG_START_BTN = f"{SHARKFANG_DIR}/start.png"                   # the party screen's Start
SHARKFANG_SETTINGS_BTN = f"{SHARKFANG_DIR}/settings.png"             # in-match gear
SHARKFANG_RESTART_BTN = f"{SHARKFANG_DIR}/restart.png"
SHARKFANG_RESTART_CONFIRM_BTN = f"{SHARKFANG_DIR}/restart_confirm.png"
SHARKFANG_EMPTY_BAR = f"{SHARKFANG_DIR}/empty_bar.png"               # the 6 catch slots, all empty
# Each empty slot on its own (inset from its frame). On the rescaled bar a slot's own crop
# scores 0.92-0.97 at its own spot and at most 0.88 at a neighbour's.
SHARKFANG_SLOTS = [f"{SHARKFANG_DIR}/slot_{n}.png" for n in range(1, 7)]
SHARKFANG_BIN_BTN = f"{SHARKFANG_DIR}/bin.png"
SHARKFANG_TOOTH = f"{SHARKFANG_DIR}/tooth.png"                       # Sharktooth Conch in a slot
# The storm dial at the moment to use the tooth: the inside of the dial only (no map behind
# it), purple quarter at the top right. Finds the dial; whether the quarter is exactly there
# is SHARKFANG_STORM_POINTS' job.
SHARKFANG_STORM = f"{SHARKFANG_DIR}/storm.png"
SHARKFANG_OBTAINED = f"{SHARKFANG_DIR}/sharkfang_obtained.png"       # the Sharkfang card on Obtained Rewards
# The popup's title. Other rewards can show it too, so it only counts right after the tooth.
SHARKFANG_OBTAINED_TITLE = f"{SHARKFANG_DIR}/obtained_title.png"

for _path in (SHARKFANG_EVENTS_BTN, SHARKFANG_TIDAL_SIEGE_CARD, SHARKFANG_EVENT_GAMEMODE_BTN,
              SHARKFANG_EVENT_MODE_CARD, SHARKFANG_SELECT_STAGE_BTN, SHARKFANG_RESTART_CONFIRM_BTN):
    # Rescaled crops, as Monster Clash's menu buttons (real sightings there 0.79-0.99).
    TEMPLATE_THRESHOLDS.setdefault(_path, 0.75)
TEMPLATE_THRESHOLDS.update({
    SHARKFANG_START_BTN: 0.85,               # the green buttons look alike - see MONSTER_CLASH_START_BTN
    SHARKFANG_SETTINGS_BTN: 0.80,            # small icon
    SHARKFANG_RESTART_BTN: 0.78,
    SHARKFANG_BIN_BTN: 0.75,
    SHARKFANG_TOOTH: 0.75,
    SHARKFANG_STORM: 0.80,                   # real dial 0.98; turned 10 degrees 0.67, 25 degrees 0.55
    SHARKFANG_OBTAINED: 0.75,
    SHARKFANG_OBTAINED_TITLE: 0.75,
    SHARKFANG_EMPTY_BAR: 0.80,
})
for _path in SHARKFANG_SLOTS:
    TEMPLATE_THRESHOLDS[_path] = 0.80        # only ever checked at that slot's own spot
# Points around the dial's rim, as (x, y) inside storm.png, and the colour each must be -
# all of them, or the tooth isn't used. Purple from just past 12 to just before 3 o'clock,
# gold just outside both edges and on the left: the purple quarter has to be exactly at the
# top right - 10 degrees too wide or too narrow at either edge fails. (The
# lower half is the "Storm" icon, so nothing is read there.) Measured on storm.png: purple
# about BGR (107, 31, 38), gold about (55, 114, 140).
SHARKFANG_STORM_SIZE = 67                    # storm.png is 67x67
SHARKFANG_STORM_POINTS = [((37, 10), "purple"), ((42, 12), "purple"), ((52, 18), "purple"), ((59, 30), "purple"),
                          ((59, 34), "purple"), ((59, 42), "gold"), ((58, 46), "gold"), ((6, 44), "gold"),
                          ((9, 23), "gold"), ((23, 12), "gold"), ((28, 10), "gold")]

# Where the 6 slot centres sit from the empty bar's centre (reference px, measured on
# empty_bar.png): first slot 241 left of it, then every 96.7.
SHARKFANG_FIRST_SLOT_DX = -241.0
SHARKFANG_SLOT_PITCH = 96.7
SHARKFANG_SLOT_DY = 1.0
SHARKFANG_SLOT_HALF = 45                     # half a slot's width/height

# The bar isn't empty when a match starts: the first clear-out is this long after fishing
# starts, then the bar is checked (and cleared if needed) every SHARKFANG_BAR_CHECK_SECONDS -
# every 3 minutes let it sit full in between (live 2026-10-20), and a full bar stops fishing.
SHARKFANG_BAR_FIRST_CHECK_SECONDS = 180.0
SHARKFANG_BAR_CHECK_SECONDS = 30.0
# A slot whose tooth score is at least this, but under the tooth's own bar, is left alone:
# binning the tooth by mistake costs far more than leaving one piece of junk.
SHARKFANG_TOOTH_CAUTION = 0.55
# An empty slot is dark and flat (measured on empty_bar.png: brightness 56 on average, under
# 1% of it bright); items are bright and colourful (the tooth: 154, 48% bright). The empty-
# slot pictures alone missed real empty slots 2, 3 and 5 on a live run (2026-10-20), so a
# slot this dark also counts as empty.
SHARKFANG_EMPTY_MAX_BRIGHTNESS = 90
SHARKFANG_EMPTY_MAX_BRIGHT_SHARE = 0.04
# The reward popup closes on a click anywhere; this far below the Sharkfang card is its own
# "(Click anywhere to close)" line (measured on obtainment_example.png).
SHARKFANG_OBTAINED_CLOSE_DY = 109
# No tooth this long into a match -> restart it (about wave 70). With a tooth, the match
# goes on until the storm comes and the tooth is used, however long that takes.
SHARKFANG_MATCH_LIMIT_SECONDS = 18 * 60.0
# After pressing the tooth: how long to watch for the Sharkfang reward before giving up on it.
SHARKFANG_OBTAIN_WAIT = 300.0
# The Summer portal's map, so its Auto Play fishing walk is the one played.
SHARKFANG_WALK_CATEGORY = "summer"

# --- Sho Farm (Others page) ------------------------------------------------------------
# The Infernal story stage (the map card with the "Infernal" tag - it changes over time)
# farmed for Torn Photos; 16 of them are turned in at an NPC on Flaming Monastery Act 1
# for Sho. Captured at 1920x1080 and rescaled 1600/1919 like Sharkfang's (originals and the
# player's example screens kept locally in Others/Sho/_original_1920x1080/). See
# modules/sho.py.
SHO_DIR = "assets/templates/Others/Sho"
SHO_STORY_CARD = f"{SHO_DIR}/Story_Card.png"              # its own crop of the Story mode card
SHO_INFERNAL_TAG = f"{SHO_DIR}/Infernal.png"              # the tag above the map's name on its card
# The same tag drawn smaller, when it shares the card with the Eclipse tag (Both_Tags.png
# shows the pair). Cropped from a live 1600x900 frame (King's Tomb, 2026-11-01): 1.00 on it,
# at most 0.45 anywhere else; the big tag above only reached 0.73 on it.
SHO_INFERNAL_TAG_SMALL = f"{SHO_DIR}/Infernal_Small.png"
# Its Eclipse neighbour, cropped from the same frame - not used yet (Griffith Farm will).
SHO_ECLIPSE_TAG_SMALL = f"{SHO_DIR}/Eclipse_Small.png"
SHO_STAGE_ICON = f"{SHO_DIR}/Stage_Icon.png"              # the fire tile at the top of the act list
SHO_SELECT_STAGE_BTN = f"{SHO_DIR}/Select_Stage.png"
SHO_START_BTN = f"{SHO_DIR}/Start_Stage.png"              # the party screen's Start
SHO_REPEAT_STAGE_BTN = f"{SHO_DIR}/Repeat_Stage.png"
SHO_CLOSE_BTN = f"{SHO_DIR}/Close_Button.png"             # the victory panel's red X
SHO_PLAY_SMALL_BTN = f"{SHO_DIR}/Play_Small.png"
SHO_CHANGE_GAMEMODE_BTN = f"{SHO_DIR}/Change_Gamemode.png"
SHO_FLAMING_MONASTERY = f"{SHO_DIR}/Flaming_Monastery.png"  # the map's name on its card
SHO_ACT_1 = f"{SHO_DIR}/Act_1.png"                        # Act 1's tile, selected (blue)
SHO_SELECT_STAGE_FLAMING_BTN = f"{SHO_DIR}/Select_Stage_Flaming.png"
SHO_START_FLAMING_BTN = f"{SHO_DIR}/Start_Flaming.png"
# The Torn Photo reward card on the victory panel, by its picture and name only - two looks:
# at the limit (greyed photo on yellow, cut from Example_Limit_Exceeded.png) and normal (cream
# photo on green, cut from a live 1600x900 victory panel, 2026-11-01). Each scores 0.99-1.00
# on its own look, ~0.76 on the other's and at most 0.45 on anything else - hence 0.70.
SHO_TORN_PHOTO = f"{SHO_DIR}/Torn_Photo.png"
SHO_TORN_PHOTO_NORMAL = f"{SHO_DIR}/Torn_Photo_Normal.png"
# The red warning triangle in the card's top right corner = the photo limit is reached
# (the card also gets a red outline). 0.97 on it, 0.49 on the Angel Blade card's corner.
# Only ever looked for at that corner of a found Torn Photo card.
SHO_LIMIT_WARNING = f"{SHO_DIR}/Limit_Warning.png"
SHO_LIMIT_EXCEEDED = f"{SHO_DIR}/Limit_Exceeded.png"      # the whole card, warning and all (kept for reference)
# The NPC's panel: the Turn In button greyed out (not enough photos)...
SHO_NO_TURN_IN = f"{SHO_DIR}/No_Turn_in.png"
# ...and the Torn Photo icon on that button, which is drawn the same whether the button
# is grey or not - it finds the button in either state (0.99 on No_Turn_in.png).
SHO_TURN_IN_PHOTO = f"{SHO_DIR}/Turn_In_Photo.png"
# The Turn In button when it CAN be pressed. Not captured yet - when this file exists it is
# used first; until then "the button is there and doesn't look like No_Turn_in" decides.
SHO_TURN_IN_BTN = f"{SHO_DIR}/Turn_In.png"
# "Obtained Rewards" - the popup with the new unit (a copy of Sharkfang's obtained_title).
SHO_OBTAINED_TITLE = f"{SHO_DIR}/Obtained_Title.png"
# The NPC's dialogue box: its bottom edge with the "next" arrow. Clicked to move the dialogue
# on (a click anywhere else doesn't). After the unit, E again -> dialogue -> Accept Quest ->
# more dialogue: the quest for the next Sho has to be accepted.
SHO_DIALOGUE_BTN = f"{SHO_DIR}/Dialogue_Click.png"
# The same arrow cropped tighter from a live 1600x900 frame: the box grows with its text, so
# the full-width crop above (its ornaments at the edges) scored only 0.53 on a longer line.
# 1.00 there, at most 0.58 on every other saved frame.
SHO_DIALOGUE_ARROW = f"{SHO_DIR}/Dialogue_Arrow.png"
SHO_ACCEPT_QUEST_BTN = f"{SHO_DIR}/Accept_Quest.png"
# Offered by the NPC once the quest is accepted: opens the Infernal stage's Select Stage
# straight away - no menus, no looking for the tag.
SHO_INFERNAL_STAGE_BTN = f"{SHO_DIR}/Infernal_Stage.png"
# The NPC panel's Leave button (next to Turn In / View Info). The panel hides the stage's own
# buttons, small Play included, until it's left. Cropped from a live 1600x900 frame.
SHO_LEAVE_BTN = f"{SHO_DIR}/Leave.png"

for _path in (SHO_STORY_CARD, SHO_SELECT_STAGE_BTN, SHO_REPEAT_STAGE_BTN, SHO_PLAY_SMALL_BTN,
              SHO_CHANGE_GAMEMODE_BTN, SHO_SELECT_STAGE_FLAMING_BTN, SHO_OBTAINED_TITLE):
    TEMPLATE_THRESHOLDS.setdefault(_path, 0.75)   # rescaled crops, as Sharkfang's menu buttons
TEMPLATE_THRESHOLDS.update({
    SHO_START_BTN: 0.85,                      # the green buttons look alike - see MONSTER_CLASH_START_BTN
    SHO_START_FLAMING_BTN: 0.85,
    SHO_INFERNAL_TAG: 0.80,
    SHO_INFERNAL_TAG_SMALL: 0.80,
    SHO_ECLIPSE_TAG_SMALL: 0.80,
    SHO_DIALOGUE_BTN: 0.80,
    SHO_DIALOGUE_ARROW: 0.80,
    SHO_INFERNAL_STAGE_BTN: 0.75,
    SHO_ACCEPT_QUEST_BTN: 0.80,
    SHO_LEAVE_BTN: 0.85,
    SHO_STAGE_ICON: 0.80,                     # 0.96 on the tile, 0.24 on the numbered tiles
    SHO_CLOSE_BTN: 0.80,
    SHO_FLAMING_MONASTERY: 0.80,
    SHO_ACT_1: 0.80,
    SHO_TORN_PHOTO: 0.70,
    SHO_TORN_PHOTO_NORMAL: 0.70,
    SHO_LIMIT_WARNING: 0.80,
    SHO_TURN_IN_PHOTO: 0.75,
    SHO_TURN_IN_BTN: 0.80,
})
# Greyed out or not is decided by the button's COLOUR, not by how well No_Turn_in.png
# matches: template matching subtracts each colour's average, so the same button recoloured
# green still matched it (tested). A greyed out button is flat dark grey (BGR 41,41,41 on
# No_Turn_in.png); its centre, between "In" and the number, is bare background - this dark
# and this colourless there = greyed out.
SHO_GREY_MAX_BRIGHTNESS = 70
SHO_GREY_MAX_SPREAD = 18
# Reference px from the Turn In button's Torn Photo icon to the button's centre (measured on
# No_Turn_in.png) - how the button is found when it isn't greyed out.
SHO_TURN_IN_BTN_DX, SHO_TURN_IN_BTN_DY = -76, 2
# Reference px from a Torn Photo card's centre (as SHO_TORN_PHOTO finds it) to its warning
# triangle's centre (measured on Example_Limit_Exceeded.png).
SHO_LIMIT_WARNING_DX, SHO_LIMIT_WARNING_DY = 27.5, -34.5
# The map's name sits this far below its Infernal tag - the click lands on the name (29 live,
# 31 on the player's example).
SHO_INFERNAL_NAME_DY = 30
# Dialogue clicks before giving up on it (each waits for the next line to show).
SHO_DIALOGUE_MAX_CLICKS = 15
# 16 Torn Photos = 1 Sho. Wins are counted (a win always pays one photo); this many - or the
# limit warning on the reward, whichever comes first - sends the macro to the NPC.
SHO_PHOTOS_NEEDED = 16
# The walk from the Flaming Monastery spawn to the NPC (walk only, camera fixed first):
# presets/sho_npc_walk_<name>.json.
SHO_PRESET_LOCATION = "sho"
SHO_WALK_VARIANT = "npc_walk"
# Walk + E tries at the NPC before the trip counts as failed (each retry teleports to spawn).
SHO_NPC_ATTEMPTS = 3
# After E: how long the NPC's panel gets to show up.
SHO_NPC_PANEL_WAIT = 6.0
# Trips to the NPC in a row that may fail before the run stops (the walk needs re-recording).
SHO_TRIP_ATTEMPTS = 3

# --- Broken Falcon Farm (Others page) ----------------------------------------------------
# The Eclipse story stage farmed for Sacrificed / Redeemed Souls; 150 of a kind are handed in at
# the Broken Falcon NPC on Crimson Shore Act 1. Crops rescaled 1600/1919 (originals kept locally in
# Others/Falcon/_original_1919/). Buttons that look the same as Sho's reuse Sho's. See modules/falcon.py.
FALCON_DIR = "assets/templates/Others/Falcon"
FALCON_ECLIPSE_TAG = f"{FALCON_DIR}/Eclipse_Tag.png"          # the tag above the map's name (SHO_ECLIPSE_TAG_SMALL
                                                             # is the smaller one, next to an Infernal tag)
FALCON_ECLIPSE_TAG_MID = f"{FALCON_DIR}/Eclipse_Tag_Mid.png"  # the same tag on a card drawn a bit smaller
FALCON_STAGE_ICON = f"{FALCON_DIR}/Eclipse_Stage.png"         # the moon tile at the top of the act list
FALCON_STAGE_NAME = f"{FALCON_DIR}/Eclipsed_Infinite.png"     # "Eclipsed Infinite", the stage's name on the right
FALCON_CHANGE_MAP_BTN = f"{FALCON_DIR}/Change_Map.png"
FALCON_INTERACT = f"{FALCON_DIR}/Interact.png"                # the NPC's "E Interact" prompt
FALCON_RESTART_QUEST_BTN = f"{FALCON_DIR}/Restart_Quest.png"
FALCON_SELECT_UPGRADE = f"{FALCON_DIR}/Select_Upgrade.png"    # under every upgrade card
FALCON_OWNED = f"{FALCON_DIR}/Owned.png"                      # the item panel's "Owned ... 50x" row
# Everything that differs between the two kinds of soul.
FALCON_SOULS = {
    "sacrifice":  {"label": "Sacrificed Souls", "search": "sacri", "card": f"{FALCON_DIR}/Sacrificed_Soul.png",
                   "flame": f"{FALCON_DIR}/Sacrifice_Flame.png", "upgrade": f"{FALCON_DIR}/Sacrifice_Upgrade.png",
                   "meter": f"{FALCON_DIR}/Meter_Sacrifice.png"},
    "redemption": {"label": "Redeemed Souls", "search": "redeem", "card": f"{FALCON_DIR}/Redeemed_Soul.png",
                   "flame": f"{FALCON_DIR}/Redemption_Flame.png", "upgrade": f"{FALCON_DIR}/Redemption_Upgrade.png",
                   "meter": f"{FALCON_DIR}/Meter_Redemption.png"},
}
FALCON_SOULS_NEEDED = 150
FALCON_SOULS_PER_MATCH = 10                # usual pay, an estimate between two looks at the Items window
FALCON_CHECK_EVERY = 3                     # matches between two looks...
FALCON_CHECK_ALWAYS_FROM = 130             # ...and after every match from this many souls
TEMPLATE_THRESHOLDS.update({
    FALCON_ECLIPSE_TAG: 0.80, FALCON_ECLIPSE_TAG_MID: 0.80, FALCON_STAGE_ICON: 0.80, FALCON_STAGE_NAME: 0.70, FALCON_CHANGE_MAP_BTN: 0.80,
    FALCON_INTERACT: 0.65, FALCON_RESTART_QUEST_BTN: 0.80, FALCON_SELECT_UPGRADE: 0.80, FALCON_OWNED: 0.80,
})
for _soul in FALCON_SOULS.values():
    TEMPLATE_THRESHOLDS.update({_soul["card"]: 0.70, _soul["flame"]: 0.80, _soul["upgrade"]: 0.65, _soul["meter"]: 0.60})
# Reference px, measured on the player's screenshots.
FALCON_NAME_DY = 30                        # Eclipse tag -> the map's name (as SHO_INFERNAL_NAME_DY)
FALCON_BUTTON_DX = -73                     # the flame on the NPC's button -> that button's centre
FALCON_BUTTON_PITCH = 213                  # Redemption button -> Sacrifice button
FALCON_ITEMS_TAB = (363, 230)              # the Items panel's own "Items" tab
FALCON_PANEL_CLOSE = (1326, 167)           # the Items panel's X
# Where on the screen to look for these (a whole frame takes far longer). The meters' names, their length,
# and how far below a name's centre its meter is read.
FALCON_NAME_AREA = (1200, 290, 1600, 480)  # the stage's name, on the right
FALCON_CARDS_AREA = (150, 400, 1450, 850)  # the upgrade cards' Select Upgrade bars
FALCON_UPGRADE_AREA = (150, 380, 1450, 560)  # "Sacrifice Upgrade" / "Redemption Upgrade" on the cards
FALCON_METER_AREA = (440, 800, 1160, 900)
FALCON_METER_LENGTH = 328
FALCON_METER_DY = 12
# The walk from Crimson Shore's spawn to the NPC: presets/falcon_npc_walk_<name>.json.
FALCON_PRESET_LOCATION = "falcon"
FALCON_WALK_VARIANT = "npc_walk"

# --- Rift (its own page) --------------------------------------------------------------------
# Opens in the lobby every hour - modules/rift.py. Start, Repeat Stage, the gear and Restart are
# buttons the macro already knows (scores on the player's crops: 0.94, 0.92, 0.94, 0.83 / 0.93).
# --- Winter Event (modules/winter.py) - limited event. The lobby's Events button is Halloween's crop.
WINTER_DIR = "assets/templates/Winter"
WINTER_EVENT_CARD = f"{WINTER_DIR}/Winter_Event.png"             # "Major Event / Winter Event", the text only
WINTER_EVENT_GAMEMODE_BTN = f"{WINTER_DIR}/Event_Gamemode.png"
WINTER_SELECT_STAGE_BTN = f"{WINTER_DIR}/Select_Stage.png"
WINTER_START_BTN = f"{WINTER_DIR}/Start_Stage.png"
WINTER_COMPASS = f"{WINTER_DIR}/Compass.png"                     # the blue icon left of the wave number
WINTER_SETTINGS_BTN = f"{WINTER_DIR}/Settings.png"
WINTER_RESTART_BTN = f"{WINTER_DIR}/Restart.png"                 # the yellow icon in the settings
WINTER_RESTART_CONFIRM_BTN = f"{WINTER_DIR}/Restart_Confirm.png"
TEMPLATE_THRESHOLDS.update({WINTER_EVENT_CARD: 0.72, WINTER_EVENT_GAMEMODE_BTN: 0.75, WINTER_SELECT_STAGE_BTN: 0.75,
                            WINTER_START_BTN: 0.85, WINTER_SETTINGS_BTN: 0.80, WINTER_RESTART_BTN: 0.80,
                            WINTER_RESTART_CONFIRM_BTN: 0.80})

RIFT_DIR = "assets/templates/Others/Rift"
RIFT_JOIN_PROMPT = f"{RIFT_DIR}/Join_Rift.png"            # the prompt's "Join Rift" line: the map above it changes
RIFT_STAGE_TAG = f"{RIFT_DIR}/Stage_Tag.png"              # the blue "Rift" before the stage's name
RIFT_STAGE_NAME_END = f"{RIFT_DIR}/Stage_Name_End.png"    # "- Rift" after it
# Nothing on 29 other game screens tops 0.60 (prompt) or 0.48 (stage).
TEMPLATE_THRESHOLDS.update({RIFT_JOIN_PROMPT: 0.72, RIFT_STAGE_TAG: 0.68, RIFT_STAGE_NAME_END: 0.68})
TOP_BAR_DOOR_POS = (270, 35)               # the door in the top bar: asks "Return to Lobby", in any stage
# The walk from the lobby's spawn to the rift: presets/rift_lobby_walk_<name>.json.
RIFT_PRESET_LOCATION = "rift"
RIFT_WALK_VARIANT = "lobby_walk"

# --- Halloween Event (Events page) ---------------------------------------------------------
# LIMITED EVENT ("Ends Update 6") - when it ends, delete this block, modules/halloween.py,
# assets/templates/Halloween/, run_halloween() in engine.py and the Halloween option on the
# Events page. The player's crops were taken at 1919 px wide and rescaled to the 1600x900
# reference (originals in assets/templates/Halloween/_original_1919/).
HALLOWEEN_DIR = "assets/templates/Halloween"
HALLOWEEN_EVENTS_BTN = f"{HALLOWEEN_DIR}/Events.png"                # the lobby's Events button
# The card's "Major Event / Halloween Event" text, cropped from a live 1600x900 Events list:
# the player's crop of the whole card (Halloween_Event.png) scored 0.71 there - the card's
# art behind the text isn't the same. 1.00 on the card, 0.52 on anything else on that screen.
HALLOWEEN_EVENT_CARD = f"{HALLOWEEN_DIR}/Halloween_Event_Live.png"
HALLOWEEN_EVENT_GAMEMODE_BTN = f"{HALLOWEEN_DIR}/Event_Gamemode.png"
HALLOWEEN_SELECT_STAGE_BTN = f"{HALLOWEEN_DIR}/Select_Stage.png"
HALLOWEEN_START_BTN = f"{HALLOWEEN_DIR}/Start_Stage.png"            # the party screen's Start
HALLOWEEN_REPEAT_STAGE_BTN = f"{HALLOWEEN_DIR}/Repeat_Stage.png"
# The stage counter at the top (the circle left of "Heat Bars"): its look at each Heat the boss
# can be bought at (halloween.BOSS_HEATS) - a backup, the digit in it is what's read. The circle
# changes colour with the stage.
HALLOWEEN_HEAT_PICS = {heat: f"{HALLOWEEN_DIR}/Stage_{heat}.png" for heat in (5, 6, 7)}
HALLOWEEN_STAGE_X, HALLOWEEN_STAGE_Y = 571, 89                     # where that circle sits (reference px)
HALLOWEEN_STAGE_REACH = 70                                         # how far around it to look
HALLOWEEN_FORGE_BTN = f"{HALLOWEEN_DIR}/Forge.png"                  # bottom middle, above the money
# The Forge's Final Boss card: the whole card, and its name and text. Just those two, because the
# "Forging" label covers the top of the picture: with the picture in, the card fell to 0.77 against
# a 0.75 bar while forging (live 2026-11-06). 0.82-1.00 now, and 0.43 at most on other cards.
HALLOWEEN_FINAL_BOSS_CARD = f"{HALLOWEEN_DIR}/Final_Boss_Card.png"
HALLOWEEN_FINAL_BOSS_TITLE = f"{HALLOWEEN_DIR}/Final_Boss_Title.png"
# "Forging" over the card once it's bought. Cut from a live 1600x900 frame; only the word, because
# the countdown beside it changes. 0.97 or better on 30 frames, 0.50 at most without it.
HALLOWEEN_FORGING_TEXT = f"{HALLOWEEN_DIR}/Forging.png"
# "Buy 500" - every card has one, so it's only ever looked for below the Final Boss card's top.
HALLOWEEN_BUY_BTN = f"{HALLOWEEN_DIR}/Buy_Card.png"
# The same Buy before the boss can be bought (grey below Heat 5). Shape-wise the two match each
# other (0.79), so green vs grey is told by colour (halloween._buy_is_green), not by template.
HALLOWEEN_GREY_BUY_BTN = f"{HALLOWEEN_DIR}/Grey_Buy_Card.png"
# The Forge's X, closed after buying - the same X as Sho's panels (its crop is reused).
HALLOWEEN_CLOSE_BTN = SHO_CLOSE_BTN

for _path in (HALLOWEEN_EVENTS_BTN, HALLOWEEN_EVENT_CARD, HALLOWEEN_EVENT_GAMEMODE_BTN, HALLOWEEN_SELECT_STAGE_BTN,
              HALLOWEEN_REPEAT_STAGE_BTN, HALLOWEEN_FORGE_BTN, HALLOWEEN_FINAL_BOSS_CARD,
              HALLOWEEN_FINAL_BOSS_TITLE, HALLOWEEN_BUY_BTN, HALLOWEEN_GREY_BUY_BTN):
    TEMPLATE_THRESHOLDS.setdefault(_path, 0.75)   # rescaled crops, as Sho's and Sharkfang's
TEMPLATE_THRESHOLDS.update({
    HALLOWEEN_EVENT_CARD: 0.80,
    HALLOWEEN_START_BTN: 0.85,                # the green buttons look alike - see MONSTER_CLASH_START_BTN
    **{pic: 0.80 for pic in HALLOWEEN_HEAT_PICS.values()},
})
