# modules/rift.py
"""
The hourly Rift. It opens in the lobby on the hour (Join Rift prompt, press E, Start) and can be
played twice before the next one, starting no later than X:15. Losing is normal, so results are never
judged. After two rifts, past X:15, or when Repeat Stage does nothing, it is back to the lobby.

Two ways in, both through visit():
  - Rift page, "Do the rifts every hour": engine.BotEngine interrupts the run at X:59:30, calls
    visit(), and the run then carries on from the lobby.
  - Started as a mode of its own (engine.run_rift): visit() every hour, waiting in the lobby.

Hours are counted in UTC: some countries are half an hour off, and the game's servers aren't.
"""
import time

import config
from input_controller import anchor_camera, click_at
from vision import capture_screen, score_template
from modules import health
from modules.autoplay import ensure_autoplay_enabled
from modules.bossrush import BossRushRunner
from modules.polling import click_until_gone, poll_until, target
from modules.reconnect import handle_disconnect_if_present, leave_and_rejoin, restore_window
from modules.sho import _REPEATS, _any_up, _find, _find_any, _press_e
from modules.stage_player import click_start_game, play_preset
from modules.stats import SESSION

TAG = "Rift"
HOUR = 3600
LEAVE_BEFORE = 30           # seconds before the hour the run is interrupted
LATE_LIMIT = 180            # a rift this long after the hour is still worth going for
RIFTS_PER_HOUR = 2
OPEN_FOR = 15 * 60          # the game starts no rift later than this after the hour
VISIT_LIMIT = 55 * 60       # out of the rift by then: the next one is about to open
WALKS = 3
PROMPT_WAIT = 12.0          # at the end of the walk, for the prompt
STAGE_WAIT = 120.0
NOT_STARTED_LOOKS = 4       # stage up without a Start Game this many looks in a row = already running
NO_REPEAT_WAIT = 20.0       # end screen up, but no Repeat Stage on it
REFUSED_CLICKS = 3
NEXT_START_AFTER = 45.0     # Start Game again this long after it was pressed = the next rift
TOO_SHORT = 20.0            # an end screen this soon after Repeat Stage is the old one, not a new match


def slot(now):
    """The hour (UTC timestamp) whose rift is due at `now`, or None."""
    into = now % HOUR
    if into >= HOUR - LEAVE_BEFORE:
        return int(now - into + HOUR)
    if into < LATE_LIMIT:
        return int(now - into)
    return None


def next_hour(now):
    return int(now - now % HOUR + HOUR)


def on_rift_stage(shot):
    """The stage's name on the right starts with a blue "Rift" and ends in "- Rift"."""
    return bool(_find(config.RIFT_STAGE_TAG, shot) or _find(config.RIFT_STAGE_NAME_END, shot))


def _ended(shot):
    return bool(_find(config.VICTORY_TEXT, shot) or _find(config.DEFEAT_TEXT, shot) or _any_up(_REPEATS, shot))


def restart_match(tag):
    """Top bar's gear -> the restart icon -> Restart. True / None (couldn't) / "RECONNECTED"."""
    for _ in range(8):
        if config.STOP_REQUESTED:
            return None
        shot = capture_screen()
        if handle_disconnect_if_present(shot):
            return "RECONNECTED"
        template, confirm = _first((config.SHARKFANG_RESTART_CONFIRM_BTN, config.WINTER_RESTART_CONFIRM_BTN), shot)
        if confirm:
            if click_until_gone(template, confirm, "restart_confirm"):
                print(f"[{tag}] Match restarted.")
                time.sleep(2.0)
                return True
            continue
        _, icon = _first((config.SHARKFANG_RESTART_BTN, config.WINTER_RESTART_BTN), shot)
        gear = None if icon else _first((config.SETTINGS_BTN, config.SHARKFANG_SETTINGS_BTN,
                                         config.WINTER_SETTINGS_BTN), shot)[1]
        if icon or gear:
            click_at(*(icon or gear)[:2])
        time.sleep(1.2)
    path = health.save_debug_screenshot(f"{tag.lower()}_restart_failed")
    print(f"[{tag}] Couldn't restart the match (screen saved: {path}) - playing it as it is.")
    BossRushRunner(None, None, {})._close_settings()
    return None


def _first(templates, shot):
    for t in templates:
        m = _find(t, shot)
        if m:
            return t, m
    return None, None


class RiftRunner:
    def __init__(self, walk_preset_name, set_phase=None, count_matches=False):
        self.walk_preset_name = walk_preset_name
        self.set_phase = set_phase
        self.count_matches = count_matches      # as a mode of its own: matches count for the run limit
        self.played = 0
        self._spawn = BossRushRunner(None, None, {}, set_phase=set_phase)

    def _phase(self, text, color="#7e57c2"):
        if self.set_phase:
            self.set_phase(text, color)

    # --- one hour's rifts ----------------------------------------------------------------------
    def visit(self, hour, limit_reached=None):
        """
        Everything for the rift that opens at `hour`: lobby, wait, walk, play, back to the lobby.
        Returns how many rifts were played. Never stops the run: a rift that can't be reached is skipped.
        """
        self.played = 0
        end_by = hour + VISIT_LIMIT
        inside = on_rift_stage(capture_screen())
        joined_before = inside
        while not config.STOP_REQUESTED and time.time() < end_by:
            if not inside:
                if time.time() >= hour + OPEN_FOR or self.played >= RIFTS_PER_HOUR:
                    print(f"[{TAG}] {'Both rifts are done' if self.played >= RIFTS_PER_HOUR else 'It is past X:15'} - "
                          f"no rift to join until the next hour.")
                    break
                result = self._join(hour, walks=1 if joined_before else WALKS)
                if result == "RECONNECTED":
                    continue
                if not result:
                    break
            result = self._play_all(hour, end_by, fresh=not inside, limit_reached=limit_reached)
            joined_before, inside = True, False
            if result != "RECONNECTED":
                break
            print(f"[{TAG}] Lost the rift (disconnect or sent back) - checking whether it can still be joined.")
        if config.STOP_REQUESTED:
            return self.played
        self._to_lobby()
        return self.played

    # --- getting there --------------------------------------------------------------------------
    def _to_lobby(self):
        """Lobby from anywhere, a running match included. True / False."""
        from modules.lobby import at_lobby, return_to_lobby
        self._phase("GOING TO THE LOBBY FOR THE RIFT" if not self.played else "LEAVING THE RIFT")
        shot = capture_screen()
        if at_lobby(shot):
            return True
        if self._leave_by_door(shot):
            return True
        if config.STOP_REQUESTED:
            return False
        if return_to_lobby(timeout=30.0 * min(2.0, config.SLOWNESS)):
            return True
        if config.STOP_REQUESTED:
            return False
        print(f"[{TAG}] No way to the lobby from this screen - leaving the game and rejoining.")
        ok, message = leave_and_rejoin()
        print(f"[{TAG}] {message}")
        if ok:
            restore_window()
        return ok

    def _leave_by_door(self, shot):
        """
        The door in the top bar, then Return to Lobby: the way out of any stage, from a running match
        and from the end screen alike. True once in the lobby, False to try the usual ways instead.
        """
        from modules.lobby import at_lobby
        on_stage = _ended(shot) or any(_find(t, shot) for t in (config.BACK_TO_LOBBY_BTN, config.AUTOPLAY_ON_BTN,
                                                               config.AUTOPLAY_OFF_BTN, config.EXIT_CONFIRM_BTN))
        if not on_stage:
            return False
        for _ in range(2):
            confirm = _find(config.EXIT_CONFIRM_BTN)
            if not confirm:
                print(f"[{TAG}] Leaving the stage through the door in the top bar.")
                door = _find(config.BACK_TO_LOBBY_BTN)
                click_at(*(door[:2] if door else config.TOP_BAR_DOOR_POS))
                seen = poll_until([target(config.EXIT_CONFIRM_BTN, True, debug_label="return_to_lobby")],
                                  interval=0.7, label="rift_leave", timeout=5.0, stuck_timeout=None, anti_idle=False,
                                  game_results=False)
                if seen in (False, "RECONNECTED"):
                    return bool(seen)
                confirm = _find(config.EXIT_CONFIRM_BTN)
            if confirm and click_until_gone(config.EXIT_CONFIRM_BTN, confirm, "rift_leave"):
                seen = poll_until([], interval=1.0, label="rift_to_lobby", timeout=45.0, stuck_timeout=None,
                                  anti_idle=False, game_results=False,
                                  custom_check=lambda s: "LOBBY" if at_lobby(s) else None)
                if seen in ("LOBBY", "RECONNECTED"):
                    print(f"[{TAG}] Back at the lobby.")
                    return True
                return False
            if config.STOP_REQUESTED:
                return False
        return False

    def wait_until(self, when, why):
        """Sits in the lobby until `when`. True / False / "RECONNECTED"."""
        left = when - time.time()
        if left <= 0:
            return not config.STOP_REQUESTED
        print(f"[{TAG}] {why} - {int(left // 60)}m {int(left % 60):02d}s to go.")
        while not config.STOP_REQUESTED and time.time() < when:
            left = when - time.time()
            result = poll_until([], interval=min(5.0, max(0.5, left / 4)), label="rift_wait", stuck_timeout=None,
                                custom_check=lambda shot: "NOW" if time.time() >= when else None)
            if result == "RECONNECTED":
                return result
            if result != "NOW":
                return False
        return not config.STOP_REQUESTED

    def _join(self, hour, walks):
        """Lobby -> the rift's own Start pressed. True / False (not reachable) / "RECONNECTED"."""
        if not self._to_lobby():
            return False
        self._phase("WAITING FOR THE RIFT")
        result = self.wait_until(hour + 2, "In the lobby, waiting for the rift to open")
        if result is not True:
            return result
        for walk in range(1, walks + 1):
            if config.STOP_REQUESTED:
                return False
            result = self._walk(first=walk == 1)
            if result in (False, "RECONNECTED"):
                return result
            prompt = self._wait_prompt()
            if prompt == "RECONNECTED":
                return prompt
            if prompt or walk == walks:
                # The last try presses E even if the prompt wasn't recognised: only a Start counts.
                if not prompt:
                    self._report_no_prompt()
                result = self._press_and_start()
                if result is not None:
                    return result
            else:
                self._report_no_prompt()
        path = health.save_debug_screenshot("rift_not_joined")
        print(f"[{TAG}] Couldn't join the rift this hour (screen saved: {path}). If the character doesn't end up at the "
              f"rift, record the walk again on the Rift page (in the lobby, Fix camera first).")
        return False

    def _walk(self, first):
        """The recorded walk from the lobby's spawn. True / False / "RECONNECTED"."""
        self._phase("WALKING TO THE RIFT")
        if first:
            anchor_camera()
            time.sleep(0.5)
        else:
            print(f"[{TAG}] Not at the rift - back to spawn and walking again.")
            result = self._spawn._reset_to_spawn(halt=False)
            if result in (False, "RECONNECTED"):
                return result
            if result is None:
                # No Teleport To Spawn here: a fresh join puts the character on the spawn as well.
                print(f"[{TAG}] Couldn't teleport to spawn - rejoining the game to get back to it.")
                ok, message = leave_and_rejoin()
                print(f"[{TAG}] {message}")
                if not ok:
                    return False
                restore_window()
                anchor_camera()
                time.sleep(0.5)
        print(f"[{TAG}] Walking to the rift (recording '{self.walk_preset_name}')...")
        result = play_preset(config.RIFT_PRESET_LOCATION, config.RIFT_WALK_VARIANT, self.walk_preset_name,
                             movement_only=True)
        if result is False and not config.STOP_REQUESTED:
            print(f"[{TAG}] The walk '{self.walk_preset_name}' is missing or empty - record it on the Rift page.")
        return result

    def _wait_prompt(self):
        found = poll_until([target(config.RIFT_JOIN_PROMPT, True, debug_label="rift_join_prompt")], interval=0.7,
                           label="rift_prompt", timeout=PROMPT_WAIT, stuck_timeout=None, anti_idle=False,
                           game_results=False)
        return found if found in (True, "RECONNECTED") else None

    @staticmethod
    def _report_no_prompt():
        score = score_template(capture_screen(), config.RIFT_JOIN_PROMPT)
        path = health.save_debug_screenshot("rift_no_prompt")
        print(f"[{TAG}] No Join Rift prompt at the end of the walk (best {score[2] if score else 0:.2f}, screen "
              f"saved: {path}).")

    def _press_and_start(self):
        """E, then the green Start. True / None (nothing opened) / False / "RECONNECTED"."""
        self._phase("JOINING THE RIFT")
        for attempt in range(1, 4):
            if config.STOP_REQUESTED:
                return False
            print(f"[{TAG}] Pressing E{f' (attempt {attempt}/3)' if attempt > 1 else ''}.")
            _press_e()
            seen = poll_until([target(config.START_PARTY_BTN, True, debug_label="rift_start")], interval=0.7,
                              label="rift_start", timeout=6.0, stuck_timeout=None, anti_idle=False, game_results=False,
                              custom_check=lambda shot: "INSIDE" if on_rift_stage(shot) else None)
            if seen in (False, "RECONNECTED"):
                return seen
            if seen == "INSIDE":
                return True
            if seen is not True:
                continue
            start = _find(config.START_PARTY_BTN)
            if start is None or click_until_gone(config.START_PARTY_BTN, start, "rift_start", attempts=5):
                return False if config.STOP_REQUESTED else True
        return None

    # --- inside ----------------------------------------------------------------------------------
    def _wait_stage(self):
        """"START" / "RUNNING" / "TIMEOUT" / False / "RECONNECTED"."""
        looks = [0]

        def check(shot):
            up = on_rift_stage(shot)
            looks[0] = looks[0] + 1 if up else 0
            return "RUNNING" if looks[0] >= NOT_STARTED_LOOKS else None
        return poll_until([target(config.START_GAME_BTN, "START", debug_label="start_game_btn")], interval=1.0,
                          label="rift_stage", timeout=STAGE_WAIT, stuck_timeout=None, custom_check=check,
                          lobby_grace=30.0)

    def _play_all(self, hour, end_by, fresh, limit_reached=None):
        """Every rift this hour still allows. "DONE" / False / "RECONNECTED"."""
        if fresh:
            self._phase("WAITING FOR THE RIFT STAGE")
            state = self._wait_stage()
            if state in (False, "RECONNECTED"):
                return state
            if state == "TIMEOUT":
                path = health.save_debug_screenshot("rift_stage_missing")
                print(f"[{TAG}] The rift's stage never came up (screen saved: {path}).")
                return "DONE"
            if not ensure_autoplay_enabled():
                print(f"[{TAG}] WARNING: couldn't find the Auto Play button - continuing anyway.")
            if state == "RUNNING" and not _find(config.START_GAME_BTN):
                print(f"[{TAG}] No Start Game: the match is already running - restarting it.")
                if self._restart() == "RECONNECTED":
                    return "RECONNECTED"
        self._match_begins()
        began, quick_ends = time.time(), 0
        while not config.STOP_REQUESTED:
            result = self._wait_end(end_by)
            if result in (False, "RECONNECTED"):
                return result
            if result == "TIME_UP":
                print(f"[{TAG}] The next hour is close - leaving the rift.")
                return "DONE"
            short = time.time() - began < TOO_SHORT and self.played > 1
            quick_ends = quick_ends + 1 if short else 0
            if short:
                self.played -= 1                     # the same end screen again: that match never began
                if quick_ends >= 2:
                    print(f"[{TAG}] Repeat Stage only brings the end screen back - no rifts left this hour.")
                    return "DONE"
            else:
                self._count(result)
                if limit_reached and limit_reached():
                    return "DONE"
            if self.played >= RIFTS_PER_HOUR or time.time() >= hour + OPEN_FOR:
                print(f"[{TAG}] {'Both rifts are done' if self.played >= RIFTS_PER_HOUR else 'It is past X:15'} - "
                      f"nothing to repeat until the next hour.")
                return "DONE"
            again = self._repeat()
            if again != "AGAIN":
                return again
            self._match_begins()
            began = time.time()
        return False

    def _match_begins(self):
        self.played += 1
        self._phase(f"IN THE RIFT ({self.played})")
        print(f"[{TAG}] Rift {self.played} of this hour.")

    def _count(self, result):
        won = result == "VICTORY"
        SESSION.rift()
        print(f"[{TAG}] Rift {self.played} is over ({'won' if won else 'lost or not read'}).")
        if self.count_matches:
            SESSION.match_started()
            SESSION.victory() if won else SESSION.defeat()

    def _wait_end(self, end_by):
        """"VICTORY" / "DEFEAT" / "SCREEN" / "TIME_UP" / False / "RECONNECTED"."""
        pressed = [0.0]
        started = [0.0]              # when this rift's Start Game was pressed

        def check(shot):
            if _any_up(_REPEATS, shot):
                return "SCREEN"
            if time.time() >= end_by:
                return "TIME_UP"
            if time.time() - pressed[0] >= 5.0 and _find(config.START_GAME_BTN, shot):
                pressed[0] = time.time()
                if started[0] and pressed[0] - started[0] >= NEXT_START_AFTER:
                    # The end screen went by between two looks and the stage was started over.
                    print(f"[{TAG}] Start Game is back - that rift ended without its end screen being seen.")
                    self._count(None)
                    self._match_begins()
                    started[0] = 0.0
                if click_start_game() and not started[0]:
                    started[0] = time.time()
            return None
        return poll_until([target(config.VICTORY_TEXT, "VICTORY", debug_label="victory"),
                           target(config.DEFEAT_TEXT, "DEFEAT", debug_label="defeat")],
                          interval=1.5, label="rift_match", stuck_timeout=None, custom_check=check, lobby_grace=10.0)

    def _repeat(self):
        """After a match: "AGAIN" / "DONE" (Repeat Stage gone or refused) / False / "RECONNECTED"."""
        self._phase("REPEATING THE RIFT")
        for _ in (1, 2):                             # twice only if the button is gone when looked at again
            seen = poll_until([target(t, "REPEAT") for t in _REPEATS], interval=1.0, label="rift_repeat",
                              timeout=NO_REPEAT_WAIT, stuck_timeout=None, lobby_grace=15.0,
                              custom_check=lambda shot: "NEXT" if not _ended(shot) and (
                                  _find(config.START_GAME_BTN, shot) or on_rift_stage(shot)) else None)
            if seen in (False, "RECONNECTED"):
                return seen
            if seen == "NEXT":
                return "AGAIN"                       # the game's Auto Retry was quicker
            if seen != "REPEAT":
                print(f"[{TAG}] No Repeat Stage on the end screen - no rifts left this hour.")
                return "DONE"
            time.sleep(1.0)
            template, match = _find_any(_REPEATS)
            if match is None:
                continue
            print(f"[{TAG}] Clicking Repeat Stage.")
            if click_until_gone(template, match, "rift_repeat", attempts=REFUSED_CLICKS):
                time.sleep(2.0)
                return "AGAIN" if not config.STOP_REQUESTED else False
            if config.STOP_REQUESTED:
                return False
            break
        print(f"[{TAG}] Repeat Stage doesn't do anything any more - no rifts left this hour.")
        return "DONE"

    def _restart(self):
        self._phase("RESTARTING THE RIFT")
        return restart_match(TAG)
