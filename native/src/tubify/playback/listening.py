"""Record actual online listening without blocking playback or local queue changes."""

from pathlib import Path
import re
import sqlite3

from PySide6.QtCore import QObject, Property, QSettings, Signal, Slot

from .recaps import Recaps

from ..util import needs_reconnect


class Listening(QObject):
    changed = Signal()
    smartRequested = Signal(list, int)

    def __init__(self, account, player, cache_path, parent=None, history_worker=None, settings_path=None, data_dir=None):
        super().__init__(parent)
        self.account, self.player, self.worker = account, player, history_worker or account.worker
        self.cache_path, self._recorded = str(cache_path), False
        self._pending = set()
        self.settings = QSettings(str(settings_path), QSettings.Format.IniFormat) if settings_path else None
        self.recaps = Recaps(Path(data_dir or Path(cache_path).parent) / "listening.sqlite3")
        self._collect = bool(self.settings and self.settings.value("listening/collect", False, type=bool))
        self.player.privateListening = bool(self.settings and self.settings.value("listening/private", False, type=bool))
        self._smart = self._collect and self.settings.value("listening/smart", False, type=bool)
        budget = self.settings.value("listening/budget", "64") if self.settings else "64"
        self._budget = int(budget) if budget in ("64", "128", "256") else 64
        self._counted, self._error = False, ""
        self._last_position, self._elapsed = player.position, 0.
        player.trackStarted.connect(self._started)
        player.seekStarted.connect(self._seek_started)
        player.positionChanged.connect(self._progress)
        account.sessionChanged.connect(self._clear)
        if self.worker:
            self.worker.failed.connect(self._failed)
            self.worker.succeeded.connect(lambda identifier, result: self._pending.discard(identifier))

    @Property(bool, notify=changed)
    def collecting(self):
        return self._collect

    @Property(bool, notify=changed)
    def privateMode(self):
        return self.player.privateListening

    @Property(str, notify=changed)
    def error(self):
        return self._error

    @Slot(bool)
    def setCollecting(self, enabled):
        self._collect = enabled
        self._last_position, self._elapsed = self.player.position, 0.
        self.settings.setValue("listening/collect", enabled)
        if not enabled and self._smart:
            self.setSmart(False)
        self.changed.emit()

    @Property(bool, notify=changed)
    def smart(self):
        return self._smart

    @Property(int, notify=changed)
    def budget(self):
        return self._budget

    @Slot(bool)
    def setSmart(self, enabled):
        if enabled and (not self.collecting or self.privateMode):
            return
        self._smart = enabled
        self.settings.setValue("listening/smart", enabled)
        if enabled:
            self._rotate(force=True)
        else:
            self.smartRequested.emit([], 0)
        self.changed.emit()

    @Slot(int)
    def setBudget(self, value):
        if value in (64, 128, 256) and not self.privateMode:
            self._budget = value
            self.settings.setValue("listening/budget", str(value))
            self._rotate(force=True)
            self.changed.emit()

    def _rotate(self, force=False):
        if not self._smart or self.privateMode:
            return
        day = self.recaps.today()
        if not force and self.settings.value("listening/rotation") == day.isoformat():
            return
        try:
            songs = self.recaps.mix("smart")
        except sqlite3.Error:
            self._error = "Could not open local listening statistics."
            return
        if not songs:
            if force:
                self.smartRequested.emit([], self._budget * 1024**2)
        else:
            count = self._budget // 8
            daily_offset = day.toordinal() % len(songs) if len(songs) > count else 0
            self.smartRequested.emit((songs[daily_offset:] + songs[:daily_offset])[:count], self._budget * 1024**2)
            self.settings.setValue("listening/rotation", day.isoformat())

    @Slot(bool)
    def setPrivate(self, enabled):
        self.player.privateListening = enabled
        self.settings.setValue("listening/private", enabled)
        if enabled:
            self._clear()
        self.player.changed.emit()
        self.changed.emit()

    @Slot(bool, bool, result="QVariantMap")
    def recap(self, annual, previous):
        try:
            return self.recaps.report(annual, previous)
        except sqlite3.Error:
            return {"error": "Could not open local listening statistics."}

    @Slot(str, result=bool)
    def playMix(self, name):
        titles = {"favorites": "On repeat", "discoveries": "Discoveries", "forgotten": "Rediscover"}
        if name not in titles:
            return False
        try:
            tracks = self.recaps.mix(name)
            if tracks:
                self._error = ""
                self.player.playTracks(tracks, source_label=titles[name])
                self.changed.emit()
                return True
            self._error = "No matching songs in your local listening statistics yet."
        except sqlite3.Error:
            self._error = "Could not open local listening statistics."
        self.changed.emit()
        return False

    @Slot()
    def clearStats(self):
        try:
            if self._smart:
                self.setSmart(False)
            self.recaps.clear()
            self._error = ""
        except sqlite3.Error:
            self._error = "Could not clear local listening statistics."
        self.changed.emit()

    def _started(self, track):
        self._recorded = self._counted = self.privateMode
        self._last_position, self._elapsed = self.player.position, 0.

    def _seek_started(self, position):
        self._last_position = position

    def _progress(self):
        if self.privateMode or self._recorded and (not self._collect or self._counted):
            return
        progress = self.player.position - self._last_position
        self._last_position = self.player.position
        if not self.player.playing:
            return
        if 0 < progress <= 5:
            self._elapsed += progress
        threshold = min(5, self.player.duration / 2) if self.player.duration > 0 else 5
        if self._elapsed < threshold:
            return
        if self._collect and not self._counted:
            self._counted = True
            try:
                self.recaps.record(self.player.currentTrack, self.player.duration)
                self._error = ""
                self._rotate()
            except sqlite3.Error:
                self._error = "Could not save local listening statistics."
            self.changed.emit()

        video = self.player.currentTrack.get("videoId", "")
        if self._recorded or not self.worker or not self.account.connected or self.account.busy or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video):
            return
        self._recorded = True
        self._pending.add(self.worker.request("account_history", {"videoId": video, "cache_path": self.cache_path}))

    def _clear(self):
        if self.worker:
            for identifier in self._pending:
                self.worker.cancelQueued(identifier)
        self._pending.clear()
        self._recorded = self._counted = True

    def _failed(self, identifier, error):
        if identifier in self._pending:
            self._pending.discard(identifier)
            if needs_reconnect(error):
                self.account.requireReconnect("Reconnect YouTube Music to update listening history.")
