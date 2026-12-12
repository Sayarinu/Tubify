"""Opt-in listening preferences and a pause-only wall-clock sleep timer."""

import math
import time

from PySide6.QtCore import QObject, Property, QSettings, QTimer, Signal, Slot

from .sound import Sound


class PlaybackOptions(QObject):
    changed = Signal()
    timerChanged = Signal()
    PRESETS = (5, 10, 15, 30, 45, 60)

    def __init__(self, path, player, parent=None, clock=time.time):
        super().__init__(parent)
        self.settings = QSettings(str(path), QSettings.Format.IniFormat)
        self.player, self.clock = player, clock
        self._sound = player.sound = Sound(self.settings, player, self)
        self._nonlinear = self.settings.value("nonlinearVolume", False, type=bool)
        self._fill = self.settings.value("speakerFill", False, type=bool)
        self._skip = self.settings.value("skipDisliked", False, type=bool)
        self._deadline, self._remaining, self._status = None, 0, ""
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)
        player.setAutoplay(self.settings.value("autoplay", True, type=bool))
        player.autoplay_store = self._store_autoplay
        player.setVideoPreferred(self.settings.value("videoPreferred", True, type=bool))
        player.video_store = lambda value: (self.settings.setValue("videoPreferred", bool(value)), self.settings.sync())
        player.setNonlinearVolume(self._nonlinear)
        player.setSkipDisliked(self._skip)
        player.setSpeakerFill(self._fill)
        player.crossfade = max(0, min(8, self.settings.value("crossfade", 0, type=int)))

    @Property(int, notify=changed)
    def crossfade(self):
        return self.player.crossfade

    @Slot(int)
    def setCrossfade(self, seconds):
        if 0 <= seconds <= 8:
            self.player.crossfade = seconds
            self.settings.setValue("crossfade", seconds)
            if not seconds:
                self.player.finishFade()
            self.changed.emit()

    @Property(QObject, constant=True)
    def sound(self):
        return self._sound

    def _store_autoplay(self, value):
        self.settings.setValue("autoplay", bool(value))
        self.settings.sync()

    @Property(bool, notify=changed)
    def nonlinearVolume(self):
        return self._nonlinear

    @Property(bool, notify=changed)
    def speakerFill(self):
        return self._fill

    @Slot(bool)
    def setSpeakerFill(self, value):
        self._fill = bool(value)
        self.settings.setValue("speakerFill", self._fill)
        self.settings.sync()
        self.player.setSpeakerFill(self._fill)
        self.changed.emit()

    @Property(bool, notify=changed)
    def skipDisliked(self):
        return self._skip

    @Slot(bool)
    def setNonlinearVolume(self, value):
        self._nonlinear = bool(value)
        self.settings.setValue("nonlinearVolume", self._nonlinear)
        self.settings.sync()
        self.player.setNonlinearVolume(self._nonlinear)
        self.changed.emit()

    @Slot(bool)
    def setSkipDisliked(self, value):
        self._skip = bool(value)
        self.settings.setValue("skipDisliked", self._skip)
        self.settings.sync()
        self.player.setSkipDisliked(self._skip)
        self.changed.emit()

    @Property(int, notify=timerChanged)
    def sleepRemaining(self):
        return self._remaining

    @Property(str, notify=timerChanged)
    def sleepStatus(self):
        return self._status

    @Slot(int)
    def startSleep(self, minutes):
        if minutes not in self.PRESETS:
            return
        self._deadline = self.clock() + minutes * 60
        self._status = ""
        self.tick()
        self.timer.start()

    @Slot()
    def cancelSleep(self):
        self.timer.stop()
        self._deadline, self._remaining, self._status = None, 0, ""
        self.timerChanged.emit()

    @Slot()
    def tick(self):
        if self._deadline is None:
            return
        self._remaining = max(0, math.ceil(self._deadline - self.clock()))
        if not self._remaining:
            self.timer.stop()
            self._deadline = None
            self.player.pause()
            self._status = "Sleep timer finished. Playback paused."
        self.timerChanged.emit()

    def close(self):
        self.timer.stop()
