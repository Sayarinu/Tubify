"""Record actual online listening without blocking playback or local queue changes."""

from pathlib import Path
import re
import sqlite3

from PySide6.QtCore import QObject, Property, QSettings, Signal, Slot

from .recaps import Recaps

from ..util import needs_reconnect


class Listening(QObject):
    changed = Signal()

    def __init__(self, account, player, cache_path, parent=None, history_worker=None, settings_path=None, data_dir=None):
        super().__init__(parent)
        self.account, self.player, self.worker = account, player, history_worker or account.worker
        self.cache_path, self._recorded = str(cache_path), False
        self._pending = set()
        self.settings = QSettings(str(settings_path), QSettings.Format.IniFormat) if settings_path else None
        self.recaps = Recaps(Path(data_dir or Path(cache_path).parent) / "listening.sqlite3")
        self._collect = bool(self.settings and self.settings.value("listening/collect", False, type=bool))
        self.player.privateListening = bool(self.settings and self.settings.value("listening/private", False, type=bool))
        self._counted, self._error = False, ""
        self._last_position, self._elapsed = player.position, 0.
        player.trackStarted.connect(self._started)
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
        self.changed.emit()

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
            self.recaps.clear()
            self._error = ""
        except sqlite3.Error:
            self._error = "Could not clear local listening statistics."
        self.changed.emit()

    def _started(self, track):
        self._recorded = self._counted = self.privateMode
        self._last_position, self._elapsed = self.player.position, 0.

    def _count(self, threshold):
        progress = self.player.position - self._last_position
        self._last_position = self.player.position
        if self.player.playing and 0 < progress <= 2:
            self._elapsed += progress
        if self._elapsed >= threshold:
            self._counted = True
            try:
                self.recaps.record(self.player.currentTrack, self.player.duration)
                self._error = ""
            except sqlite3.Error:
                self._error = "Could not save local listening statistics."
            self.changed.emit()

    def _progress(self):
        if self.privateMode or self._recorded and (not self._collect or self._counted):
            return
        threshold = min(5, self.player.duration / 2) if self.player.duration > 0 else 5
        if self._collect and not self._counted:
            self._count(threshold)
        video = self.player.currentTrack.get("videoId", "")
        if self._recorded or not self.worker or not self.account.connected or self.account.busy or not self.player.playing or self.player.position < threshold or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video):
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
