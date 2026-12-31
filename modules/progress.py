"""
How far the run is, for the progress bar on the Running screen: "Wave 14 of 28".
A mode calls show(), with goal 0 when there is no end to count to; the window reads get() once a second. Display only - nothing depends on it.
"""
_now = None


def show(what, now, goal):
    global _now
    _now = (what, int(now), int(goal))


def clear():
    global _now
    _now = None


def get():
    """(what, now, goal) or None."""
    return _now
