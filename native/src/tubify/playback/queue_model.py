"""The queue panel's rows as a list model, so a queue edit changes only the rows it touched."""

from PySide6.QtCore import Property, Qt, Signal, Slot

from ..catalog.page_model import PageModel
from ..util import parse_duration

MANUAL = "Next in queue"


def summary_label(count, seconds):
    """"12 songs · 48 min" for the songs after the current one; empty when there are none."""
    if not count:
        return ""
    songs = f"{count:,} song" + ("" if count == 1 else "s")
    minutes = max(1, round(seconds / 60)) if seconds else 0
    if not minutes:
        return songs
    hours, minutes = divmod(minutes, 60)
    length = f"{hours:,} hr {minutes} min" if hours and minutes else f"{hours:,} hr" if hours else f"{minutes} min"
    return f"{songs} · {length}"


class QueueModel(PageModel):
    """The songs after the current one, with their section headings, for the queue panel.

    Rows are the playback entries plus `{"rowType": ...}` rows for the "Next in queue" heading,
    the source heading and the empty notice. The current song is pinned above the list and is
    exposed as `current` instead of a row. The model only follows the queue while a panel
    watches it, so a closed queue panel costs nothing on queue changes.
    """

    ROW_TYPE = Qt.ItemDataRole.UserRole + 2
    KEY = Qt.ItemDataRole.UserRole + 3
    SECTION = Qt.ItemDataRole.UserRole + 4

    currentChanged = Signal()
    manualBusyChanged = Signal()
    summaryChanged = Signal()

    def __init__(self, playback, parent=None):
        super().__init__(parent)
        self._playback, self._watchers, self._busy, self._current = playback, 0, False, {}
        self._summary = ""
        playback.entriesChanged.connect(self._refresh)

    def roleNames(self):
        return {**super().roleNames(), self.ROW_TYPE: b"rowType", self.KEY: b"key", self.SECTION: b"section"}

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        if role == self.ROW:
            return row
        if role == self.ROW_TYPE:
            return row.get("rowType", "")
        if role == self.KEY:
            return row.get("key", "")
        if role == self.SECTION:
            return "manual" if row.get("rowType") == "manualHeading" or row.get("group") == MANUAL else "source"
        return None

    def rows_for(self, entries):
        manual = [entry for entry in entries if not entry["current"] and entry["group"] == MANUAL]
        source = [entry for entry in entries if not entry["current"] and entry["group"] != MANUAL]
        # An empty "Next in queue" section stays hidden unless songs are still being added to it.
        heading = [{"rowType": "manualHeading"}] if manual or self._busy else []
        return heading + manual + [{"rowType": "sourceHeading"}] + (source or [{"rowType": "empty"}])

    def _refresh(self):
        if not self._watchers:
            return
        entries = self._playback.entries
        current = next((entry for entry in entries if entry["current"]), {})
        self.sync(self.rows_for(entries))
        upcoming = [entry for entry in entries if not entry["current"]]
        self._set_summary(summary_label(len(upcoming), sum(parse_duration(entry.get("duration")) for entry in upcoming)))
        if current != self._current:
            self._current = current
            self.currentChanged.emit()

    @Slot()
    def watch(self):
        """A queue panel opened: follow the queue from now on."""
        self._watchers += 1
        if self._watchers == 1:
            self._refresh()

    @Slot()
    def release(self):
        """A queue panel closed. The last one to close drops the rows."""
        self._watchers = max(0, self._watchers - 1)
        if not self._watchers:
            self.sync([], reset=True)
            self._current = {}
            self._set_summary("")

    def _set_summary(self, summary):
        if summary != self._summary:
            self._summary = summary
            self.summaryChanged.emit()

    @Property(str, notify=summaryChanged)
    def summary(self):
        """How many songs come after the current one and how long they last, for the panel header."""
        return self._summary

    @Property("QVariantMap", notify=currentChanged)
    def current(self):
        return self._current

    def _get_busy(self):
        return self._busy

    def _set_busy(self, busy):
        if bool(busy) != self._busy:
            self._busy = bool(busy)
            self.manualBusyChanged.emit()
            self._refresh()

    # Whether songs are still being added to the queue; set from the panel, which sees the browse state.
    manualBusy = Property(bool, _get_busy, _set_busy, notify=manualBusyChanged)

    @Slot(int, result="QVariantMap")
    def row(self, index):
        return self._rows[index] if 0 <= index < len(self._rows) else {}

    @Slot(str, result=int)
    def indexOfKey(self, key):
        return next((index for index, row in enumerate(self._rows) if key and row.get("key") == key), -1)

    @Slot(int, int, result=str)
    def songKeyFrom(self, index, direction):
        """The key of the first song row at or beyond `index`, stepping by `direction`."""
        while 0 <= index < len(self._rows):
            if self._rows[index].get("key"):
                return self._rows[index]["key"]
            index += direction
        return ""

    @Slot(result=str)
    def lastManualKey(self):
        return next((row["key"] for row in reversed(self._rows) if row.get("group") == MANUAL), "")
