"""
The farm list in the side panel: every farm under its own name, with its picture.

A row opens a page of pages.py; `sub` sets that page's own choice first, so Gem Farm, Sho and
Falcon each have a row although they share a page.
"""
from collections import namedtuple

from PySide6.QtCore import Signal

import config
from .art import art_pixmap
from .widgets import NavList

Pick = namedtuple("Pick", "id title page sub art icon")
PICKS = [
    Pick("story", "Story", "story", None, ("story_maps", "school_grounds"), "story"),
    Pick("raids", "Raids", "raids", None, ("raids", "spirit_city"), "raids"),
    Pick("portals", "Portals", "portals", None, ("portals", "summer"), "portals"),
    Pick("challenges", "Challenges", "challenges", None, ("story_maps", "fairy_king_forest"), "challenges"),
    Pick("expeditions", "Expeditions", "expeditions", None, ("expeditions", "rose_kingdom"), "expeditions"),
    Pick("bossrush", "Boss Rush", "bossrush", None, ("story_maps", "hollow_desert"), "bossrush"),
    Pick("monsterclash", "Monster Clash", "monsterclash", None, None, "monsterclash"),
    Pick("winter", "Winter Event", "events", "winter", ("raids", "snowy_castle"), "events"),
    Pick("halloween", "Halloween", "events", "halloween", None, "events"),
    Pick("rift", "Hourly Rift", "rift", None, ("portals", "skyruins"), "clock"),
    Pick("gem", "Gem Farm", "others", "gem", ("story_maps", "kings_tomb"), "others"),
    Pick("sho", "Sho", "others", "sho", ("story_maps", "flaming_monastery"), "others"),
    Pick("falcon", "Broken Falcon", "others", "falcon", ("story_maps", "crimson_shore"), "others"),
    Pick("sharkfang", "Sharkfang", "others", "sharkfang", None, "others"),
    Pick("queue", "Queue", "queue", None, None, "list"),
]


def shown_picks():
    return [p for p in PICKS if not config.mode_hidden(p.page) and p.sub not in config.HIDDEN_FARMS
            and config.GAMEMODES.get(p.page, {}).get("enabled", True)]


def pick_for(page):
    """The row that stands for `page` as it is set up now."""
    mode = getattr(page, "mode", None)
    sub = mode.value() if mode is not None and page.key in ("others", "events") else None
    options = [p for p in PICKS if p.page == page.key]
    return next((p for p in options if p.sub == sub), options[0])


class FarmList(NavList):
    """`picked` = a row was clicked. `_page` is the page it opens, `changed` carries it."""
    picked = Signal(object)

    def __init__(self, parent=None):
        self._picks = {p.id: p for p in shown_picks()}
        super().__init__([(p.id, p.title, p.icon, art_pixmap(*p.art) if p.art else None, True)
                          for p in self._picks.values()], parent)
        self._page = None

    def _clicked(self, key):
        self.picked.emit(self._picks[key])

    def open_page(self, page, emit=False):
        self._page = page
        if emit:
            self.changed.emit(page)

    def mark(self, pick, animate=True):
        super().select(pick.id, animate=animate)

    def set_running(self, running):
        """While it runs only the farm being played can be clicked."""
        for item in self._items.values():
            item.setEnabled(not running or item.isChecked())
