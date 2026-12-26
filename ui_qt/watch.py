# ui_qt/watch.py
"""
Notices when the macro's own window stops answering and writes WHERE it is stuck to the log.
Windows only shows a white "Not responding" window and the macro can't log anything from the
thread that is stuck, so without this a freeze leaves no trace at all.
"""
import sys
import threading
import time
import traceback

from PySide6.QtCore import QTimer

STUCK_LOOKS = 6          # seconds without a sign of life


class WindowWatch:
    def __init__(self, parent, log=print):
        self._log = log
        self._beats = 0
        self._stopped = False
        self._ui_thread = threading.main_thread().ident
        self._timer = QTimer(parent)
        self._timer.timeout.connect(self._beat)
        self._timer.start(500)
        threading.Thread(target=self._watch, daemon=True, name="window-watch").start()

    def _beat(self):
        self._beats += 1

    def stop(self):
        self._stopped = True

    def _watch(self):
        seen, quiet, reported = -1, 0, False
        while not self._stopped:
            # Counted in looks, not clock time: after the PC slept, one look isn't a freeze.
            time.sleep(1.0)
            if self._beats != seen:
                if reported:
                    self._log(f"[window] The macro's window is answering again after about {quiet}s.")
                seen, quiet, reported = self._beats, 0, False
                continue
            quiet += 1
            if quiet >= STUCK_LOOKS and not reported and not self._stopped:
                reported = True
                self._report(quiet)

    def _report(self, quiet):
        try:
            from modules import health
            frame = sys._current_frames().get(self._ui_thread)
            where = "".join(traceback.format_stack(frame)[-6:]).rstrip() if frame else "(unknown)"
            self._log(f"[window] The macro's window hasn't answered for {quiet}s (Windows shows it as Not responding). "
                      f"{health.memory_line()} It is stuck here:\n{where}")
        except Exception as e:
            self._log(f"[window] The macro's window hasn't answered for {quiet}s ({e}).")
