"""Local sound preferences, optionally scoped to a libmpv output."""

from hashlib import sha256

from PySide6.QtCore import QObject, Property, Signal, Slot

BANDS = (80, 250, 1000, 4000, 12000)
PRESETS = {"Flat": [0] * 5, "Bass boost": [5, 3, 0, 0, 0], "Vocals": [-2, 0, 3, 2, 0],
           "Bright": [0, 0, 0, 2, 4]}


def filter_graph(gains, normalize):
    filters = [f"equalizer=f={frequency}:t=o:w=1.5:g={gain}"
               for frequency, gain in zip(BANDS, gains) if gain]
    if normalize:
        filters.append("dynaudnorm=f=50:g=7:p=0.9:m=8:r=0.15")
    return ",".join(filters)


class Sound(QObject):
    changed = Signal()
    devicesChanged = Signal(list)

    def __init__(self, settings, player, parent):
        super().__init__(parent)
        self.settings, self.player = settings, player
        self.outputs = {"auto": "System default"}
        self.output = settings.value("sound/output", "auto", type=str)
        self._profiles = settings.value("sound/profiles", False, type=bool)
        self._pause = settings.value("sound/pauseOnDisconnect", False, type=bool)
        self._status = ""
        self._watching = None
        self._shell = None
        self.devicesChanged.connect(self._devices)
        self._read()

    def _key(self, name):
        profile = sha256(self.output.encode()).hexdigest() if self._profiles else "shared"
        return f"sound/{profile}/{name}"

    def _read(self):
        self._normalized = self.settings.value(self._key("normalize"), False, type=bool)
        self._gains = [max(-9, min(9, self.settings.value(self._key(str(hz)), 0, type=int))) for hz in BANDS]
        if self._profiles and self._shell:
            if self.settings.contains(self._key("volume")):
                self._shell.setVolume(self.settings.value(self._key("volume"), 70, type=int))
            else:
                self._remember_volume()

    def bindVolume(self, shell):
        self._shell = shell
        shell.volumeChanged.connect(self._remember_volume)
        self._read()

    def _remember_volume(self):
        if self._profiles:
            self.settings.setValue(self._key("volume"), self._shell.volume)

    def attach(self, audio):
        if self._watching or self._profiles or self._pause or self.output != "auto":
            self._watch(audio)
        self._apply(audio)

    @Slot()
    def showOutputs(self):
        self.player.prepareAudio()
        if self.player.audio:
            self._watch(self.player.audio)

    def _watch(self, audio):
        if self._watching is not audio:
            self._watching = audio
            audio.player.observe_property("audio-device-list", lambda _, rows: self.devicesChanged.emit(rows or []))

    @Slot(list)
    def _devices(self, rows):
        if self.player._closed or not rows:
            return
        outputs = {"auto": "System default"}
        outputs.update((row["name"], row.get("description") or row["name"]) for row in rows
                       if row.get("name") and row["name"] != "auto")
        lost = self.output not in outputs
        headphones = any(any(word in label.lower() for word in ("headphone", "headset", "earbud", "airpods"))
                         for key, label in self.outputs.items() if key not in outputs)
        self.outputs = outputs
        if self._pause and (lost or self.output == "auto" and headphones) and self.player.wantsPlayback:
            self.player.pause()
        if lost:
            self.selectOutput(0)
        else:
            self.changed.emit()

    def _apply(self, audio):
        self._status = ""
        if audio:
            try:
                audio.configureSound(self.output, filter_graph(self._gains, self._normalized))
            except Exception:
                self._status = "Could not apply sound settings. Try System default or Flat."
        self.changed.emit()

    @Property(str, notify=changed)
    def status(self):
        return self._status

    @Property("QStringList", notify=changed)
    def devices(self):
        return list(self.outputs.values())

    @Property(int, notify=changed)
    def device(self):
        return list(self.outputs).index(self.output) if self.output in self.outputs else 0

    @Slot(int)
    def selectOutput(self, index):
        if not 0 <= index < len(self.outputs):
            return
        self.output = list(self.outputs)[index]
        self.settings.setValue("sound/output", self.output)
        self._read()
        self._apply(self.player.audio)

    @Property(bool, notify=changed)
    def profiles(self):
        return self._profiles

    @Slot(bool)
    def setProfiles(self, enabled):
        self._profiles = enabled
        self.settings.setValue("sound/profiles", enabled)
        self._read()
        self._apply(self.player.audio)

    @Property(bool, notify=changed)
    def pauseOnDisconnect(self):
        return self._pause

    @Slot(bool)
    def setPauseOnDisconnect(self, enabled):
        self._pause = enabled
        self.settings.setValue("sound/pauseOnDisconnect", enabled)
        self.changed.emit()

    @Property(bool, notify=changed)
    def normalized(self):
        return self._normalized

    @Slot(bool)
    def normalize(self, enabled):
        self._normalized = enabled
        self.settings.setValue(self._key("normalize"), enabled)
        self._apply(self.player.audio)

    @Property("QStringList", constant=True)
    def presets(self):
        return list(PRESETS)

    @Property(int, notify=changed)
    def preset(self):
        return next((i for i, gains in enumerate(PRESETS.values()) if self._gains == gains), -1)

    @Property("QVariantList", notify=changed)
    def gains(self):
        return self._gains

    @Slot(int)
    def selectPreset(self, index):
        if 0 <= index < len(PRESETS):
            self._gains = list(PRESETS.values())[index].copy()
            for hz, gain in zip(BANDS, self._gains):
                self.settings.setValue(self._key(str(hz)), gain)
            self._apply(self.player.audio)

    @Slot(int, int)
    def setGain(self, index, gain):
        if 0 <= index < len(BANDS) and -9 <= gain <= 9:
            self._gains[index] = gain
            self.settings.setValue(self._key(str(BANDS[index])), gain)
            self._apply(self.player.audio)
