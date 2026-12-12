"""Small asynchronous libmpv interface; no catalog code is imported here."""

import locale

from PySide6.QtCore import QObject, Signal, Slot


from .speaker_fill import SpeakerFill


# Dropped googlevideo connections must reconnect instead of ending the song early
# or leaving mpv waiting for cache forever.
NETWORK_OPTIONS = {
    "network_timeout": 15,
    "stream_lavf_o": "reconnect=1,reconnect_streamed=1,reconnect_on_network_error=1,reconnect_delay_max=5",
}
AUDIO_CACHE = {"demuxer_max_bytes": "16MiB", "demuxer_max_back_bytes": "8MiB"}
VIDEO_CACHE = {"demuxer_max_bytes": "64MiB", "demuxer_max_back_bytes": "16MiB"}


class Audio(QObject):
    updated = Signal(dict)
    ended = Signal(bool)
    deviceFailed = Signal()
    outputChanged = Signal()
    optionsChanged = Signal(dict)
    fileLoaded = Signal()
    fileEnded = Signal()
    videoAttached = Signal(int, bool)
    videoFirstFrame = Signal()

    def __init__(self, parent=None, output=None):
        super().__init__(parent)
        locale.setlocale(locale.LC_NUMERIC, "C")
        import mpv

        # mc lets a video added to playing audio reach it within a second; mpv's default takes several.
        # prefetch_playlist opens the preloaded next song as soon as the current one is fully read.
        options = dict(vid="no", vo="null", mc=1, ytdl=False, load_scripts=False, config=False, terminal=False, msg_level="all=no", idle=True, audio_client_name="Tubify", hwdec="no", prefetch_playlist=True, **NETWORK_OPTIONS, **AUDIO_CACHE)
        if output:
            options["ao"] = output
        self.player = mpv.MPV(**options)
        # Video uses mpv's software renderer, created on first use so audio-only
        # playback keeps the plain null video output.
        self.frames, self.videoCapable = None, hasattr(mpv, "MpvRenderContext")
        self._video_token = 0
        self._device, self._filter = "auto", ""
        self._speaker_fill = SpeakerFill(self.player)
        self._fill_requested, self._ready = False, False
        self._next, self._next_id, self._headers, self._streaming = "", None, [], False
        self.outputChanged.connect(self._refresh_options)
        self.fileLoaded.connect(self._file_loaded)
        self.fileEnded.connect(self._reset_options)
        @self.player.event_callback("file-loaded")
        def loaded(event):
            self.fileLoaded.emit()
        @self.player.event_callback("audio-reconfig")
        def reconfigured(event):
            self.outputChanged.emit()
        # The source format is only known once audio has decoded, which audio-reconfig can come before.
        @self.player.event_callback("playback-restart")
        def restarted(event):
            self.outputChanged.emit()
        for name in ("time-pos", "duration", "pause", "volume", "paused-for-cache"):
            self.player.observe_property(name, lambda key, value: self.updated.emit({key: value}))

        @self.player.event_callback("end-file")
        def ended(event):
            self.fileEnded.emit()
            reason = event.data.reason
            if reason == 0:
                self.ended.emit(False)
            elif reason == 4:
                if event.data.error == -14:  # MPV_ERROR_AO_INIT_FAILED is not a corrupt download.
                    self.deviceFailed.emit()
                else:
                    self.ended.emit(True)

    @Slot()
    def _file_loaded(self):
        self._ready = True
        self._refresh_options()

    @Slot()
    def _refresh_options(self):
        self.optionsChanged.emit(self._speaker_fill.refresh(self._fill_requested, self._ready))

    def configureSound(self, device, graph):
        if device != self._device:
            self.player.audio_device = device
            self._device = device
        if graph != self._filter:
            if graph:
                self.player.command("af", "add", "@tubify-sound:lavfi=[" + graph + "]")
            else:
                self.player.command("af", "remove", "@tubify-sound")
            self._filter = graph

    def setSpeakerFill(self, enabled):
        self._fill_requested = bool(enabled)
        self._speaker_fill.failed = False
        self._refresh_options()

    @Slot()
    def _reset_options(self):
        self._ready = False
        self._speaker_fill.failed = False
        self._refresh_options()

    def _cache(self, limits):
        for name, value in limits.items():
            setattr(self.player, name, value)

    def load(self, source, position=0, paused=False):
        url, headers = source["source"], source.get("headers", [])
        preloaded, self._next = url == self._next and not position, ""
        self._streaming = url.startswith("http")
        self._cache(AUDIO_CACHE)
        self.player.pause = paused
        if preloaded:
            index, already_playing = self._preloaded_entry()
            if already_playing:
                return
            if index is not None:
                self._reset_options()
                self.player.command("playlist-play-index", index)
                return
        self._reset_options()
        self.player.http_header_fields = self._headers = headers
        self.player.loadfile(url, start=str(max(0, position)))

    def _preloaded_entry(self):
        """The preloaded entry's playlist index, found by id since a repeat has the same URL, and whether libmpv moved on to it."""
        for index, entry in enumerate(self.player.playlist or []):
            if entry.get("id") == self._next_id:
                return index, bool(entry.get("current"))
        return None, False

    def preload(self, source):
        """Open the next song's stream ahead, or forget the preloaded one with None.

        libmpv plays it on when the current song ends, and load() of the same source
        switches to it at once. libmpv opens it with the current HTTP headers, so a stream
        that needs other headers than the playing stream loads normally instead.
        """
        url, headers = (source["source"], source.get("headers", [])) if source else ("", [])
        if url and headers != self._headers:
            if self._streaming:
                url = ""
            else:
                self.player.http_header_fields = self._headers = headers
        if url == self._next:
            return
        self._next = ""
        self.player.command("playlist-clear")
        if url:
            self.player.command("loadfile", url, "append")
            self._next, self._next_id = url, (self.player.playlist or [{}])[-1].get("id")

    def _ensure_renderer(self):
        if self.frames is None and self.videoCapable:
            try:
                from .video import VideoFrames

                self.frames = VideoFrames(self.player, self)
                self.frames.firstFrame.connect(self.videoFirstFrame)
                self.player.vo = "libmpv"
            except Exception:
                self.frames, self.videoCapable = None, False
        return self.frames is not None

    def setVideo(self, enabled):
        """Show or hide the attached video track; the audio plays on either way.

        Returns False when this libmpv cannot render video.
        """
        enabled = bool(enabled) and self._ensure_renderer()
        if enabled:
            self._cache(VIDEO_CACHE)
            self.frames.start()
        elif self.frames is not None:
            self.frames.clear()
        self.player.vid = "auto" if enabled else "no"
        return enabled

    def attachVideo(self, source):
        """Add a video stream to what is playing and show it; the audio plays on.

        Opening the stream can take seconds, so videoAttached reports the outcome with
        the token returned here. Returns 0 when this libmpv cannot render video.
        """
        if not self._ensure_renderer():
            return 0
        self._cache(VIDEO_CACHE)
        self.frames.start()
        self._video_token += 1
        token = self._video_token
        self.player.http_header_fields = self._headers = source.get("headers", [])
        self.player.command_async("video-add", source["source"], "select", callback=lambda error, result: self.videoAttached.emit(token, error is None))
        return token

    def pause(self, value):
        self.player.pause = bool(value)

    def setLoop(self, start, end):
        self.player.ab_loop_a = start if start >= 0 else "no"
        self.player.ab_loop_b = end if end >= 0 else "no"

    def seek(self, position):
        self.player.seek(max(0, float(position)), reference="absolute", precision="exact")

    def volume(self, value):
        self.player.volume = max(0, min(100, float(value)))

    def stop(self):
        self._reset_options()
        self._next = ""
        self.player.stop()

    def close(self):
        if self.frames is not None:
            self.frames.close()
        self.player.terminate()
