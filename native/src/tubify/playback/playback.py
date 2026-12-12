"""Native playback, queue persistence and source selection exposed to QML."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import sqlite3
import time

from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot

from .audio import Audio
from .autoplay_blocks import AutoplayBlocks
from .queue import Queue
from .saved_queues import SavedQueues
from .queue_model import QueueModel
from ..util import atomic_write, needs_reconnect, parse_duration
from .video import has_video


def is_local(track):
    """A song from Local Music, played from its file rather than from YouTube Music."""
    return isinstance(track, dict) and str(track.get("videoId", "")).startswith("local:")


def track_duration(track):
    """Seconds from a track's duration, which may be a number or a "3:41" label."""
    return parse_duration(track.get("duration") if isinstance(track, dict) else None)


STALL_SECONDS = 25
MAX_STALL_RECOVERIES = 2
MAX_CONSECUTIVE_FAILURES = 3
EXPIRY_MARGIN = 30
# Signed sources stay in memory only, keyed by videoId, until shortly before they expire.
PREPARED_LIMIT = 50
SOURCE_MARGIN = 60
PREFETCH_AHEAD = 3
QUEUE_SAVE_DELAY_MS = 500
# A resolve running longer than this is probably stuck, so a click waits behind the other lane instead.
SLOW_REQUEST_SECONDS = 4
VIDEO_FIRST_FRAME_MS = 20000
PREFETCH_RETRY_SECONDS = 120
# Hover and focus pre-resolution is limited to a few songs per window.
WARM_LIMIT, WARM_WINDOW = 4, 10.
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")


RECENT_LIMIT = 50

class Playback(QObject):
    changed = Signal()
    # The queue list has its own signal: rebuilding and handing QML thousands of rows
    # on every pause, buffer or position change made long playlists slow to start.
    entriesChanged = Signal()
    audioOptionsChanged = Signal()
    positionChanged = Signal()
    loopChanged = Signal()
    manualQueueCleared = Signal()
    trackStarted = Signal("QVariantMap")
    recentChanged = Signal()
    stateSaveFailed = Signal()
    seekStarted = Signal(float)
    seeked = Signal(float)
    # The session expired while resolving a song; the account renews it and resetSession resumes.
    reconnectNeeded = Signal(str)

    def __init__(self, data_dir, worker, radio_worker=None, cache_path=None, fixture=None, audio_factory=Audio, parent=None, prefetch_worker=None):
        super().__init__(parent)
        self.privateListening = False
        self._recent = []
        self.trackStarted.connect(self._remember_recent)
        self.data_dir = Path(data_dir)
        self.path = self.data_dir / "playback.json"
        self._saved_queues = SavedQueues(self.data_dir)
        self.worker, self.radio_worker, self.cache_path = worker, radio_worker, str(cache_path or self.data_dir / "metadata.sqlite3")
        # Prefetches use their own worker when given one, so a click never waits behind them.
        self.prefetch_worker = prefetch_worker or worker
        self.queue = Queue()
        self.audio_factory, self.audio = audio_factory, None
        self._fixture = fixture is not None
        self._loop_start = self._loop_end = -1.
        self._position, self._duration, self._volume = 0., 0., 70
        self._playing, self._loaded, self._busy = False, False, False
        self._message, self._source_kind = "", ""
        self._request, self._radio_request = None, None
        self._request_worker, self._request_started, self._request_force = None, 0., False
        self._prepare_request = None
        self._preparing_video, self._preparing_warm = None, False
        # A hovered song resolved on the idle click worker while a queue prefetch is busy.
        self._side_request, self._side_video = None, None
        self._prepared, self._local_ids, self._prefetch_failures = {}, {}, {}
        self._warm_target, self._warm_times = "", deque()
        # Whether the current song already had its one fresh-source retry after a playback failure.
        self._retried_source, self._failures = False, set()
        self._entries, self._entries_signature, self._entries_revision = [], None, 0
        self._start_position, self._want_paused = 0., False
        self._autoplay = True
        self._blocks = AutoplayBlocks(self.data_dir)
        self._nonlinear_volume, self._skip_disliked = False, False
        self.sound = None
        self.crossfade = 0
        self._outgoing = self._fade_timer = None
        self._speaker_fill = False
        self._audio_options = {}
        self._saver = ThreadPoolExecutor(max_workers=1, thread_name_prefix="playback-state")
        self._closed = False
        self._transport_revision, self._stopped, self._device_wait = 0, False, False
        self._source_expires, self._last_progress = 0., time.monotonic()
        self._stall_recoveries, self._consecutive_failures = 0, 0
        self._resume_after_session = False
        # Requests answered from a prefetched URL get negative identifiers, never a worker's.
        self._local_request_id = 0
        # What the queue was started from, so autoplay can continue with a matching radio.
        self._context, self._radio_prefetch, self._context_radio_failed = {}, False, False
        self.autoplay_store = None
        # Video plays only while the expanded player shows it and the user prefers it.
        self._video_surface, self._video_preferred = False, True
        self._source_video, self._video_failed = False, ""
        # The song plays from a download that also holds its music video.
        self._local_video = False
        self._video_request, self._video_worker = None, None
        self._video_source, self._video_attach, self._video_attached, self._video_ready = None, None, False, False
        self._video_timeout = QTimer(self)
        self._video_timeout.setSingleShot(True)
        self._video_timeout.setInterval(VIDEO_FIRST_FRAME_MS)
        self._video_timeout.timeout.connect(self._video_timed_out)
        self.video_store = None
        self.stateSaveFailed.connect(self._save_failed)
        if fixture:
            self.queue.replace(fixture.get("shelves", [{}])[0].get("items", []))
            self._duration = track_duration(self.currentTrack) or 120.
            self._position, self._playing = self._duration * 0.6, True
        elif self.path.is_file():
            try:
                if self.path.stat().st_size <= 32 * 1024 * 1024:
                    saved = json.loads(self.path.read_text())
                    self._position = max(0., self.queue.restore(saved))
                    if isinstance(saved.get("context"), dict):
                        self._context = {key: str(value) for key, value in saved["context"].items() if key in {"kind", "playlistId"}}
            except (OSError, ValueError, TypeError):
                pass
            # A bad duration must not discard the restored queue or leave the seek bar at the start.
            self._duration = track_duration(self.currentTrack)
            if self._duration:
                self._position = min(self._position, self._duration)
            self.positionChanged.emit()
        if worker:
            worker.succeeded.connect(self._resolved)
            worker.failed.connect(self._failed)
        if prefetch_worker is not None and prefetch_worker is not worker:
            prefetch_worker.succeeded.connect(lambda identifier, source: self._resolved(identifier, source, prefetch_worker))
            prefetch_worker.failed.connect(lambda identifier, error: self._failed(identifier, error, prefetch_worker))
        if radio_worker:
            radio_worker.succeeded.connect(self._radio_result)
            radio_worker.failed.connect(self._radio_failed)
        self.changed.connect(self._check_entries)
        self._queue_model = QueueModel(self, self)
        self.save_timer = QTimer(self)
        self.save_timer.setInterval(10000)
        self.save_timer.timeout.connect(self.save)
        # Queue edits often come in bursts (adding a playlist, reordering), so one save follows the last of them.
        self.queue_save = QTimer(self)
        self.queue_save.setSingleShot(True)
        self.queue_save.setInterval(QUEUE_SAVE_DELAY_MS)
        self.queue_save.timeout.connect(self.save)
        self.watchdog = QTimer(self)
        self.watchdog.setInterval(5000)
        self.watchdog.timeout.connect(self._check_stall)
        if not self._fixture:
            self.save_timer.start()
            self.watchdog.start()
            QTimer.singleShot(0, self._restore_current)

    def _restore_current(self):
        if not self._closed and not self._transport_revision and self.hasTrack and self.worker:
            self._start(self._position, paused=True)

    @Property("QVariantMap", notify=changed)
    def currentTrack(self):
        return self.queue.current["track"] if self.queue.current else {}

    @Property("QVariantMap", notify=changed)
    def upcomingTrack(self):
        upcoming = self.queue.peek(automatic=True)
        return upcoming["track"] if upcoming else {}

    @Property("QVariantList", notify=changed)
    def upcomingTracks(self):
        return [entry["track"] for entry in self.queue.upcoming(2)]

    @Property(str, notify=changed)
    def nextGroup(self):
        return "Next From " + self.queue.source_label if self.queue.source_label else "Next Up"

    def _remember_recent(self, track):
        if self.privateListening:
            return
        identifier = track.get("videoId") or track.get("id")
        others = [item for item in self._recent if (item.get("videoId") or item.get("id")) != identifier]
        self._recent = [dict(track)] + others[:RECENT_LIMIT]
        self.recentChanged.emit()

    @Property("QVariantList", notify=recentChanged)
    def recentTracks(self):
        """Songs started this session before the latest one, newest first and without repeats."""
        return self._recent[1:]

    @Slot("QVariantMap")
    def replay(self, track):
        """Play an earlier song now without disturbing the rest of the queue."""
        if not self.hasTrack:
            self.play(track)
            return
        self.enqueue([track], next=True)
        self.next()

    def _entry_groups(self):
        return (("Now playing", [self.queue.current] if self.queue.current else []),
                ("Next in queue", self.queue.manual), (self.nextGroup, self.queue.remaining))

    def _signature(self, groups):
        return (self._entries_revision,) + tuple((group, tuple(entry["key"] for entry in entries)) for group, entries in groups)

    @Property("QVariantList", notify=entriesChanged)
    def entries(self):
        groups = self._entry_groups()
        signature = self._signature(groups)
        if signature != self._entries_signature:
            self._entries_signature = signature
            self._entries = [{**entry["track"], "key": entry["key"], "current": group == "Now playing", "group": group,
                              "movable": group != "Now playing"} for group, entries in groups for entry in entries]
        return self._entries

    @Property(QObject, constant=True)
    def queueModel(self):
        return self._queue_model

    def _check_entries(self):
        if self._signature(self._entry_groups()) != self._entries_signature:
            self.entriesChanged.emit()

    @Property(int, notify=changed)
    def manualCount(self):
        return len(self.queue.manual)

    @Property(bool, notify=changed)
    def hasTrack(self):
        return self.queue.current is not None

    @Property(bool, notify=changed)
    def playing(self):
        return self._playing

    @Property(bool, notify=changed)
    def wantsPlayback(self):
        return self._playing or self._busy and not self._want_paused

    @Property(bool, notify=changed)
    def stopped(self):
        return self._stopped or not self.hasTrack

    @Property(bool, notify=changed)
    def busy(self):
        return self._busy

    @Property(str, notify=changed)
    def message(self):
        return self._message

    @Property(float, notify=positionChanged)
    def position(self):
        return self._position

    @Property(float, notify=positionChanged)
    def duration(self):
        return self._duration

    @Property(float, notify=positionChanged)
    def progress(self):
        return min(1., max(0., self._position / self._duration)) if self._duration else 0.

    @Property(str, notify=positionChanged)
    def progressText(self):
        def formatted(value):
            minutes, seconds = divmod(max(0, int(value)), 60)
            hours, minutes = divmod(minutes, 60)
            return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"
        return f"{formatted(self._position)} / {formatted(self._duration)}"

    @Property(str, notify=changed)
    def repeat(self):
        return self.queue.repeat

    @Property(bool, notify=changed)
    def shuffled(self):
        return self.queue.shuffled

    @Property(bool, notify=changed)
    def autoplay(self):
        return self._autoplay

    @Property(bool, notify=changed)
    def videoAvailable(self):
        # A download plays instead of any stream, so its video shows only if that was downloaded too.
        return (self._video_supported() and has_video(self.currentTrack) and self.currentTrack.get("videoId") != self._video_failed
                and (self._source_kind != "local" or self._local_video))

    @Property(bool, notify=changed)
    def videoPreferred(self):
        return self._video_preferred

    @Property(bool, notify=changed)
    def showingVideo(self):
        return self._source_video and self._loaded and self._video_ready

    @Property(bool, notify=changed)
    def videoLoading(self):
        """Video is wanted but has no picture yet, so the artwork stays up."""
        return self._wants_video() and not self.showingVideo and not self._stopped and (self._loaded or self._busy)

    @Property(QObject, notify=changed)
    def videoFrames(self):
        return getattr(self.audio, "frames", None) if self.audio else None

    def _video_supported(self):
        return not self._fixture and self.worker is not None and (self.audio is None or getattr(self.audio, "videoCapable", False))

    def _wants_video(self):
        return self._video_surface and self._video_preferred and self.videoAvailable

    def _sync_video(self):
        """Show or hide video alongside the song; the audio is never stopped or reloaded."""
        if self._loaded and self.audio and self.hasTrack:
            if self._wants_video():
                self._show_video()
            elif self._source_video:
                self._hide_video()
        self.changed.emit()

    def _hide_video(self):
        self._source_video, self._video_ready = False, False
        self._video_timeout.stop()
        self.audio.setVideo(False)

    def _show_video(self):
        if self._source_video or self._video_attach is not None or self._video_request is not None:
            return
        video_id = self.currentTrack.get("videoId", "")
        if self._video_attached:
            self._source_video = self.audio.setVideo(True)
            self._video_timeout.start()
        elif self._fresh(self._video_source, video_id) or self._downloaded_video(self._video_source, video_id):
            self._video_attach = self.audio.attachVideo(self._video_source) or None
            if self._video_attach is None:
                self._video_failed = video_id
            else:
                self._video_timeout.start()
        else:
            self._video_worker = self._click_lane()
            self._video_request = self._video_worker.request("resolve", {"data_dir": str(self.data_dir), "videoId": video_id, "available": self.currentTrack.get("available", True), "video": True})

    def _video_unavailable(self, message="This video could not be loaded. Playing audio instead."):
        self._video_failed = self.currentTrack.get("videoId", "") if self.hasTrack else ""
        self._message = message
        self.changed.emit()

    @Slot(int, bool)
    def _video_finished(self, token, succeeded):
        if token != self._video_attach:
            if succeeded and self._video_attach is None and not self._source_video and self.audio:
                # It finished opening after the wait for it ended, and adding a track shows it.
                self.audio.setVideo(False)
            return
        self._video_attach = None
        if not succeeded:
            self._video_timeout.stop()
            self._video_unavailable()
            return
        # Adding a track also shows it, so hide it if video stopped being wanted meanwhile.
        self._video_attached = True
        self._source_video = True
        self._sync_video()

    @Slot()
    def _video_first_frame(self):
        if self._source_video or self._video_attach is not None:
            self._video_ready = True
            self._video_timeout.stop()
            self.changed.emit()

    @Slot()
    def _video_timed_out(self):
        # The song carries on; a stream that never draws must not leave the spinner running.
        self._video_attach = None
        if self._source_video:
            self._hide_video()
        elif self.audio:
            self.audio.setVideo(False)
        self._video_unavailable()

    def _forget_video(self):
        self._source_video, self._video_request, self._video_worker = False, None, None
        self._video_source, self._video_attach, self._video_attached, self._video_ready = None, None, False, False
        self._video_timeout.stop()

    @Slot(bool)
    def setVideoSurface(self, visible):
        if bool(visible) != self._video_surface:
            self._video_surface = bool(visible)
            self._sync_video()

    @Slot(bool)
    def setVideoPreferred(self, value):
        if bool(value) != self._video_preferred:
            self._video_preferred = bool(value)
            if self.video_store:
                self.video_store(self._video_preferred)
            self._sync_video()

    def setContext(self, context):
        """Describe where the queue came from (artist, playlist, album or radio)."""
        self._context = {key: str(value) for key, value in (context or {}).items() if key in {"kind", "playlistId"} and value}
        self._context_radio_failed = False

    def current_context(self):
        return dict(self._context)

    def setAutoplay(self, enabled):
        if bool(enabled) != self._autoplay:
            self._autoplay = bool(enabled)
            self.changed.emit()

    @Slot(result="QStringList")
    def savedQueues(self):
        try:
            return self._saved_queues.names()
        except sqlite3.Error:
            self._message = "Could not read saved queues."
            self.changed.emit()
            return []

    @Slot(str, result=str)
    def saveQueue(self, name):
        try:
            return self._saved_queues.save(name.strip(), self.queue, self._position, self._context)
        except (OSError, sqlite3.Error):
            return "Could not save this queue."

    @Slot(str, result=str)
    def restoreQueue(self, name):
        try:
            queue, position, context = self._saved_queues.load(name)
        except (sqlite3.Error, ValueError):
            return "Could not restore this queue."
        self._transport_revision += 1
        self._halt()
        self.queue = queue
        self._entries_revision += 1
        self.setContext(context)
        self._failures, self._consecutive_failures = set(), 0
        self._remove_blocked_autoplay()
        self._start(min(position, track_duration(self.currentTrack) or position), paused=True)
        return ""

    @Slot(str, result=str)
    def removeSavedQueue(self, name):
        try:
            self._saved_queues.remove(name)
        except sqlite3.Error:
            return "Could not remove this queue."
        return ""

    @Slot("QVariantList", int)
    def playTracks(self, tracks, index=0, source_label="", position=0.):
        self._transport_revision += 1
        self._context = {}
        self.queue.replace([dict(track) for track in tracks], index, source_label)
        self._failures, self._consecutive_failures = set(), 0
        self._start(max(0., float(position)))

    @Slot("QVariantMap")
    def play(self, track):
        self.playTracks([track], 0)

    def updateTrack(self, identifier, values):
        for entry in self.queue.all_entries:
            if entry["track"].get("videoId") == identifier:
                entry["track"].update(values)
        self._entries_revision += 1
        self._queue_changed()

    @Slot("QVariantList")
    def playShuffledTracks(self, tracks, source_label=""):
        self._transport_revision += 1
        self._context = {}
        self.queue.replace([dict(track) for track in tracks], source_label=source_label)
        self.queue.shuffle_all()
        self._failures, self._consecutive_failures = set(), 0
        self._start()

    @Slot("QVariantList", bool)
    def enqueue(self, tracks, next=False):
        had_track, paused = self.hasTrack, not self.wantsPlayback
        self.queue.append([dict(track) for track in tracks], next=next)
        if not had_track and self.hasTrack:
            self._position = 0.
            self._duration = track_duration(self.currentTrack)
            self._want_paused, self._playing, self._stopped = True, False, False
        if self._radio_request is not None and not self._radio_prefetch and self.queue.manual:
            entry, skipped = self._advance_entry()
            if entry:
                self._start(paused=paused)
            elif skipped:
                self._stop_ineligible()
        else:
            self._queue_changed()

    def appendContext(self, tracks):
        self.queue.append_context(tracks)
        self._queue_changed()

    @Slot()
    def clearManualQueue(self):
        self.manualQueueCleared.emit()
        self.queue.clear_manual()
        self._queue_changed()

    @Slot(int)
    def select(self, index):
        self._transport_revision += 1
        if self.queue.select(index):
            self._failures, self._consecutive_failures = set(), 0
            self._start()

    def _key_index(self, key):
        return next((index for index, entry in enumerate(self.queue.entries) if entry["key"] == key), -1)

    @Slot(str)
    def selectKey(self, key):
        index = self._key_index(key)
        if index >= 0:
            self.select(index)

    @Slot(str)
    def removeKey(self, key):
        index = self._key_index(key)
        if index >= 0:
            self.remove(index)

    @Slot(str, int)
    def moveKey(self, key, direction):
        index = self._key_index(key)
        if index >= 0:
            self.move(index, index + direction)

    @Slot(str, str)
    def moveToKey(self, key, target):
        source, destination = self._key_index(key), self._key_index(target)
        if source >= 0 and destination >= 0:
            self.move(source, destination)

    @Slot(str, str, bool)
    def moveToManual(self, key, target="", after=False):
        if self.queue.move_to_manual(key, target, after):
            self._queue_changed()

    def _start(self, position=0, paused=False, force=False, damaged=False):
        self.finishFade()
        self.clearLoop()
        # Choosing or restarting a song replaces any wait for a renewed session.
        self._resume_after_session = False
        self._stopped, self._device_wait = False, False
        video_id = self.currentTrack.get("videoId", "") if self.hasTrack else ""
        adopt = None
        if self.worker:
            self._drop_request(force)
            if self._video_request is not None:
                # A song's video is worthless once another song plays. A running resolve
                # finishes rather than taking a warm worker down with it.
                self._video_worker.cancelQueued(self._video_request)
            if self._prepare_request is not None and self.prefetch_worker is self.worker:
                if self._preparing_video == video_id and not force:
                    # The prefetch is already resolving this song; killing it would only
                    # force a cold worker start for the same answer.
                    adopt = self._prepare_request
                else:
                    self.worker.cancel(self._prepare_request)
                self._prepare_request, self._preparing_video = None, None
            # A separate prefetch worker keeps going: its answer is cached, and if it is
            # for this song it may start playback before the click's own resolve does.
            if self._side_request is not None and self._side_video == video_id and not force:
                # The hovered song is already resolving on the click worker.
                adopt = self._side_request
                self._side_request, self._side_video = None, None
        if self.radio_worker and self._radio_request is not None:
            self.radio_worker.cancelQueued(self._radio_request)
        self._radio_request = None
        self._radio_prefetch = False
        self._request, self._request_worker = None, None
        self._busy, self._playing, self._loaded = False, False, False
        self._forget_video()
        self._last_progress = time.monotonic()
        if not force:
            self._stall_recoveries = 0
        self._position, self._duration = float(position), track_duration(self.currentTrack)
        self._source_kind, self._message = "", ""
        self._start_position, self._want_paused = float(position), paused
        from_prepared = (self.worker is not None and not self._fixture and adopt is None and not force and not damaged
                   and self._usable(self._prepared.get(video_id), video_id))
        if self.audio and not from_prepared:
            # Stopping would also drop the song libmpv preloaded.
            self.audio.stop()
        if not force:
            self._retried_source = False
        if not self.hasTrack:
            self._queue_changed()
            return
        if self._fixture and self.currentTrack.get("available") is False:
            self._message = "This song is unavailable. Skipping to the next song."
            QTimer.singleShot(0, self._skip_failed)
        elif self._fixture:
            self._playing = not paused
        elif self.worker:
            self._busy = True
            prepared = self._prepared.get(video_id)
            self._request_worker, self._request_force = self.worker, bool(force or damaged)
            self._request_started = time.monotonic()
            if adopt is not None:
                self._request = adopt
            elif from_prepared:
                # A prefetched signed URL plays immediately without a worker round trip.
                self._local_request_id -= 1
                self._request = identifier = self._local_request_id
                QTimer.singleShot(0, lambda: self._resolved(identifier, prepared))
            else:
                self._request_worker = self._click_lane()
                self._request = self._request_worker.request("resolve", {"data_dir": str(self.data_dir), "videoId": video_id, "force": force, "damaged": damaged, "prepared": prepared, "available": self.currentTrack.get("available", True)})
        self._queue_changed()

    def _two_lanes(self):
        return self.prefetch_worker is not None and self.prefetch_worker is not self.worker

    @staticmethod
    def _lane_ready(worker):
        ready = getattr(worker, "ready", None)
        return bool(ready and ready())

    def _click_lane(self):
        """A free resolve worker, the click worker first; when both are busy, the one likely to answer sooner."""
        if not self._two_lanes():
            return self.worker
        lanes = (self.worker, self.prefetch_worker)
        for lane in lanes:
            if self._lane_ready(lane):
                # An earlier resolve on the other lane finishes in the background and its answer is cached.
                return lane

        def wait(lane):
            busy = getattr(lane, "busySeconds", None)
            seconds = busy() if busy else 0.
            # A normal resolve that has run longest finishes soonest; a slow one may be stuck.
            return (seconds > SLOW_REQUEST_SECONDS, -seconds)
        return min(lanes, key=wait)

    @Slot()
    def keepWarm(self):
        """Keep the resolve workers from idling out while someone listens or browses."""
        if self._fixture or self._closed:
            return
        for worker in (self.worker, self.prefetch_worker) if self._two_lanes() else (self.worker,):
            keep = getattr(worker, "keepWarm", None)
            if keep:
                keep()

    def _drop_request(self, force):
        """Stop waiting for the previous click without restarting a warm worker."""
        if self._request is None or self._request <= 0 or self._request_worker is None:
            return
        if force:
            self._request_worker.cancel(self._request)
        else:
            # Even a slow resolve finishes in the background and its answer is cached;
            # killing it would make the next click pay a cold worker start.
            self._request_worker.cancelQueued(self._request)

    def prepareAudio(self):
        """Create libmpv ahead of the first song; failures surface when playback starts."""
        if self.audio is None and not self._fixture and not self._closed:
            try:
                self._ensure_audio()
            except Exception:
                self.audio = None

    def _ensure_audio(self):
        if self.audio is None:
            audio = self.audio_factory(parent=self)
            audio.updated.connect(self._audio_update)
            audio.ended.connect(self._ended)
            audio.deviceFailed.connect(self._output_failed)
            audio.outputChanged.connect(self._output_changed)
            audio.optionsChanged.connect(self._audio_options_changed)
            audio.videoAttached.connect(self._video_finished)
            audio.videoFirstFrame.connect(self._video_first_frame)
            audio.setSpeakerFill(self._speaker_fill)
            audio.volume(self.outputVolume)
            self.audio = audio
            if self.sound and hasattr(audio, "configureSound"):
                self.sound.attach(audio)

    @Slot(int, dict)
    def _resolved(self, identifier, source, worker=None):
        worker = worker or self.worker
        if identifier == self._video_request and worker is self._video_worker:
            self._video_request, self._video_worker = None, None
            if source.get("video"):
                self._video_source = source
                self._sync_video()
            else:
                # The song was downloaded in the meantime, without its video.
                self._video_failed = self.currentTrack.get("videoId", "") if self.hasTrack else ""
                self.changed.emit()
            return
        if worker is self.prefetch_worker and identifier == self._prepare_request:
            self._prepare_request, self._preparing_video, self._preparing_warm = None, None, False
            self._prefetched(source)
            return
        if self._side_request is not None and worker is self.worker and identifier == self._side_request:
            self._side_request, self._side_video = None, None
            self._prefetched(source)
            return
        if identifier != self._request or worker is not self._request_worker:
            # A superseded answer is still a valid source for its own song.
            self._remember_source(source)
            return
        self._play_source(source)

    def _prefetched(self, source):
        self._remember_source(source)
        if source.get("videoId") == self._warm_target:
            self._warm_target = ""
        video_id = self.currentTrack.get("videoId", "") if self.hasTrack else ""
        if (self._request is not None and self._request > 0 and self._request_worker is not None
                and self._two_lanes() and not self._request_force
                and self._usable(source, video_id)):
            # The prefetch for the clicked song answered first; the click's own resolve
            # still finishes in the background and is cached.
            self._request_worker.cancelQueued(self._request)
            self._play_source(source)
        else:
            self._prepare_next()

    def _play_source(self, source):
        self._request, self._request_worker, self._busy = None, None, False
        self._remember_source(source)
        try:
            self._ensure_audio()
            self._source_kind = source["kind"]
            self._local_video = source["kind"] == "local" and bool(source.get("hasVideo"))
            self.audio.setVideo(False)
            self._source_expires = float(source.get("expires") or 0)
            self._last_progress = time.monotonic()
            self.audio.load(source, self._start_position, self._want_paused)
            self._loaded, self._playing = True, not self._want_paused
            if not self._request_force:
                self.trackStarted.emit(self.currentTrack)
            # Advances come from prefetches; without this the click worker idles out
            # during passive listening and the next click pays a cold start.
            self.keepWarm()
            if self._start_position:
                self.seeked.emit(self._start_position)
            self._prepare_next()
        except Exception:
            self._message = "Tubify could not start playback. Check the audio device and libmpv installation."
            self._playing = False
        self._sync_video()

    @staticmethod
    def _fresh(source, video_id):
        return (isinstance(source, dict) and source.get("kind") == "remote" and source.get("videoId") == video_id
                and isinstance(source.get("expires"), (int, float)) and source["expires"] > time.time() + SOURCE_MARGIN
                and str(source.get("source", "")).startswith("https://"))

    @staticmethod
    def _downloaded_video(source, video_id):
        return (isinstance(source, dict) and source.get("kind") == "local" and source.get("video") is True
                and source.get("videoId") == video_id and os.path.isfile(str(source.get("source", ""))))

    def _usable(self, source, video_id):
        """Only an unexpired remote source for this song skips resolution."""
        return self._fresh(source, video_id) and self.currentTrack.get("available", True) is not False

    def _remember_source(self, source):
        if not isinstance(source, dict) or not isinstance(source.get("videoId"), str) or source.get("video"):
            return
        video_id = source["videoId"]
        if source.get("kind") == "local":
            self._local_ids.pop(video_id, None)
            self._local_ids[video_id] = True
            while len(self._local_ids) > 500:
                self._local_ids.pop(next(iter(self._local_ids)))
        elif source.get("kind") == "remote":
            # Recent sources survive new queues and worker restarts, only in memory.
            self._local_ids.pop(video_id, None)
            self._prepared.pop(video_id, None)
            self._prepared[video_id] = source
            for key in [key for key, value in self._prepared.items() if not self._fresh(value, key)]:
                self._prepared.pop(key)
            while len(self._prepared) > PREPARED_LIMIT:
                self._prepared.pop(next(iter(self._prepared)))

    @Slot(int, dict)
    def _failed(self, identifier, error, worker=None):
        worker = worker or self.worker
        if identifier == self._video_request and worker is self._video_worker:
            # A missing or blocked video stream leaves the song's audio playing.
            self._video_request, self._video_worker = None, None
            self._video_unavailable(error.get("message", "This video could not be loaded. Playing audio instead."))
            return
        if worker is self.prefetch_worker and identifier == self._prepare_request:
            failed = self._preparing_video
            self._prepare_request, self._preparing_video, self._preparing_warm = None, None, False
            self._prefetch_failed(failed)
            return
        if self._side_request is not None and worker is self.worker and identifier == self._side_request:
            failed = self._side_video
            self._side_request, self._side_video = None, None
            self._prefetch_failed(failed)
            return
        if identifier != self._request or worker is not self._request_worker:
            return
        self._request, self._request_worker, self._busy = None, None, False
        reconnect = needs_reconnect(error)
        # A lapsed session renews in the background and the song resumes; a renewal that
        # fails raises the Reconnect banner, so the song needs no message of its own.
        self._message = "" if reconnect else error.get("message", "This song could not be played.")
        self.changed.emit()
        if reconnect:
            # Every other song would fail the same way, so wait for the renewed session.
            self._resume_after_session = not self._want_paused
            self.reconnectNeeded.emit(error.get("message", "Your session needs reconnecting."))
        elif not self._want_paused:
            QTimer.singleShot(0, self._skip_failed)

    def _prefetch_failed(self, failed):
        if failed:
            self._prefetch_failures[failed] = time.monotonic()
            if failed == self._warm_target:
                self._warm_target = ""
        self._prepare_next()

    def _try_crossfade(self):
        remaining = self._duration - self._position
        if (self._outgoing or not self.audio or not self._playing or self._busy or self.loopStart >= 0
                or self._source_video or self._position < self.crossfade or not 0.25 < remaining <= self.crossfade):
            return
        entry = self.queue.peek(automatic=True)
        if not entry or entry is self.queue.current:
            return
        track = entry["track"]
        key = track.get("videoId", "")
        if (track.get("available") is False or self._skip_entry(entry)
                or self._video_surface and self._video_preferred and has_video(track)
                or not (is_local(track) or key in self._local_ids or self._fresh(self._prepared.get(key), key))):
            return
        previous = self.audio
        self.audio = None
        try:
            previous.preload(None)
            self._ensure_audio()
        except Exception:
            self.audio = previous
            return
        previous.disconnect(self)
        self.audio.volume(0)
        self._advance(automatic=True)
        self._outgoing = previous
        self._fade_started, self._fade_duration = time.monotonic(), remaining
        if self._fade_timer is None:
            self._fade_timer = QTimer(self)
            self._fade_timer.setInterval(40)
            self._fade_timer.timeout.connect(self._update_volume)
        self._fade_timer.start()

    def _update_volume(self):
        if self._outgoing:
            fraction = (time.monotonic() - self._fade_started) / self._fade_duration
            if fraction >= 1:
                self.finishFade()
                return
            self._outgoing.volume(self.outputVolume * (1 - fraction) ** 0.5)
            self.audio.volume(self.outputVolume * fraction ** 0.5)
        elif self.audio:
            self.audio.volume(self.outputVolume)

    def finishFade(self):
        if self._outgoing:
            self._fade_timer.stop()
            outgoing, self._outgoing = self._outgoing, None
            self.audio.volume(self.outputVolume)
            outgoing.close()
            outgoing.deleteLater()

    @Slot(dict)
    def _audio_update(self, values):
        if self._closed or self._outgoing and self.sender() is self._outgoing:
            return
        if self._loaded and isinstance(values.get("time-pos"), (int, float)):
            position = max(0., float(values["time-pos"]))
            if self._loop_end >= 0:
                position = max(self._loop_start, min(position, self._loop_end))
            if position != self._position:
                self._last_progress = time.monotonic()
                if position > self._start_position + 2:
                    # The song really plays, so earlier failures were not systemic.
                    self._consecutive_failures, self._retried_source = 0, False
            overlap = self.crossfade and self._position < self._duration - self.crossfade <= position
            self._position = position
            self.positionChanged.emit()
            if overlap:
                self._try_crossfade()
        if self._loaded and isinstance(values.get("duration"), (int, float)) and values["duration"] > 0:
            self._duration = float(values["duration"])
            if self.hasTrack and not track_duration(self.currentTrack):
                # Remember the length of songs whose metadata had none, so a restart
                # restores the seek bar before the stream loads again.
                self.queue.current["track"]["duration"] = round(self._duration)
                self._entries_revision += 1
                self._check_entries()
            self.positionChanged.emit()
        if "paused-for-cache" in values and self._loaded:
            self._busy = bool(values["paused-for-cache"])
            self.changed.emit()

    @Slot(bool)
    def _ended(self, failed):
        if self._closed or not self._loaded or self._outgoing and self.sender() is self._outgoing:
            return
        self.finishFade()
        self.clearLoop()
        self._loaded = False
        if failed:
            if not self._retried_source:
                self._retried_source = True
                self._start(self._position, paused=self._want_paused, force=True, damaged=self._source_kind == "local")
            elif self._want_paused:
                self._playing, self._busy = False, False
                self._message = "This song could not be played. Press Play to retry."
                self.changed.emit()
            else:
                self._message = "This song could not be played. Skipping to the next song."
                self._skip_failed()
        elif self._want_paused:
            self._playing, self._busy = False, False
            self.changed.emit()
        else:
            self._failures, self._consecutive_failures = set(), 0
            self._advance(automatic=True)

    @Slot()
    def _check_stall(self):
        """Recover from mpv waiting on a dead connection; nothing else would ever notice."""
        if self._closed or not self._loaded or self._want_paused or not self.audio:
            return
        if time.monotonic() - self._last_progress < STALL_SECONDS:
            return
        if self._stall_recoveries < MAX_STALL_RECOVERIES:
            self._stall_recoveries += 1
            self._start(self._position, force=True)
        else:
            self._message = "This song stopped loading. Skipping to the next song."
            self._skip_failed()

    def _skip_failed(self):
        if self._closed or self._want_paused:
            return
        self._loaded = False
        self._consecutive_failures += 1
        if self._consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
            # Auth, extractor or network failures affect every song; draining the queue hides them.
            self._consecutive_failures = 0
            self._playing, self._busy, self._want_paused = False, False, True
            reason = self._message or "Songs could not be played."
            self._message = "Several songs in a row could not be played. " + reason.replace(" Skipping to the next song.", "") + " Press Play to retry."
            self.changed.emit()
            return
        if self.queue.current:
            self._failures.add(self.queue.current["key"])
        upcoming, skipped = self._advance_entry()
        if skipped and upcoming is None:
            self._stop_ineligible()
            return
        if upcoming is None or upcoming["key"] in self._failures:
            self._playing, self._busy = False, False
            self.changed.emit()
            return
        message = self._message
        self._start()
        self._message = message
        self.changed.emit()

    @Slot()
    def togglePlayback(self):
        self.finishFade()
        self._transport_revision += 1
        if not self.hasTrack:
            return
        if not self._loaded and not self._fixture:
            if self._busy:
                self._want_paused = not self._want_paused
                self._playing = False
                self.changed.emit()
            else:
                self._start(0 if self._duration and self._position >= self._duration - 0.2 else self._position)
            return
        if (not self._playing and self._source_kind == "remote" and self._source_expires
                and self._source_expires < time.time() + EXPIRY_MARGIN):
            # The signed URL expired while paused; resolve a fresh one at the same position.
            self._start(self._position, force=True)
            return
        self._playing = not self._playing
        self._want_paused = not self._playing
        if self.audio:
            self.audio.pause(not self._playing)
        self.changed.emit()
        self.save()

    @Slot()
    def pause(self):
        self.finishFade()
        self._transport_revision += 1
        self._device_wait = False
        self._want_paused, self._playing = True, False
        if self.audio and self._loaded:
            self.audio.pause(True)
        self.changed.emit()
        self.save()

    @Slot()
    def resume(self):
        self._transport_revision += 1
        if self.wantsPlayback or not self.hasTrack:
            return
        if self._busy and not self._loaded:
            self._want_paused = False
            self.changed.emit()
        else:
            self.togglePlayback()

    @Slot()
    def stop(self):
        self._transport_revision += 1
        self._halt()
        self._position, self._stopped = 0., True
        self.positionChanged.emit()
        self.changed.emit()
        self.save()

    def _halt(self):
        self.finishFade()
        self.clearLoop()
        if self.radio_worker and self._radio_request is not None:
            self.radio_worker.cancelQueued(self._radio_request)
        self._request, self._prepare_request, self._radio_request = None, None, None
        self._request_worker, self._preparing_video, self._busy = None, None, False
        self._side_request, self._side_video, self._preparing_warm = None, None, False
        self._playing, self._loaded = False, False
        self._radio_prefetch = False
        self._device_wait = False
        self._forget_video()
        if self.worker:
            self.worker.reset()
        if self.audio:
            self.audio.stop()

    def interrupt(self):
        self._transport_revision += 1
        token = {"key": self.queue.current["key"] if self.hasTrack else None, "position": self._position, "playing": self.wantsPlayback, "revision": self._transport_revision}
        self._halt()
        self.changed.emit()
        self.save()
        return token

    def recover(self, token):
        current = self.queue.current["key"] if self.hasTrack else None
        if not self._closed and token["playing"] and current == token["key"] and token["revision"] == self._transport_revision:
            self._transport_revision += 1
            self._start(token["position"])

    @Slot()
    def _output_failed(self):
        self.finishFade()
        self._device_wait = self.wantsPlayback
        self._loaded, self._playing, self._busy = False, False, False
        self._message = "The audio output is unavailable. Reconnect it and press Play to retry."
        self.changed.emit()
        self.save()

    @Slot()
    def _output_changed(self):
        if self._device_wait and not self._closed:
            self._start(self._position)

    @Slot()
    def next(self):
        self.finishFade()
        self._transport_revision += 1
        self._failures, self._consecutive_failures = set(), 0
        self._advance()

    def _advance_entry(self, automatic=False):
        return self._eligible_entry(self.queue.advance(automatic))

    def _skip_entry(self, entry):
        return (self._skip_disliked and entry["track"].get("rating") == "DISLIKE"
                or entry.get("autoplay") and self._blocks.excludes(entry["track"]))

    def _eligible_entry(self, entry):
        visited = set()
        while entry and self._skip_entry(entry):
            if entry["key"] in visited:
                return None, True
            visited.add(entry["key"])
            # A disliked repeat-one track must not trap the transition forever.
            entry = self.queue.advance(False)
        return entry, bool(visited)

    def _advance(self, automatic=False, paused=False):
        entry, skipped = self._advance_entry(automatic)
        if entry:
            self._start(paused=paused)
        elif skipped:
            self._stop_ineligible()
        elif self._continues_with_radio():
            self._busy, self._playing = True, False
            # A radio prefetched before the last song ended is still on its way; wait for it.
            self._radio_prefetch = False
            if self._radio_request is None:
                self._request_radio()
            self.changed.emit()
        else:
            self._playing, self._stopped = False, True
            if self.audio:
                self.audio.pause(True)
            self.changed.emit()
            self.save()

    def _stop_ineligible(self):
        self._halt()
        self._stopped, self._want_paused = True, True
        self._message = "No eligible songs remain."
        self._queue_changed()

    @Slot("QVariantMap", bool, result=bool)
    def autoplayBlocked(self, media, artist):
        return self._blocks.key(media, artist) in self._blocks.keys

    @Slot("QVariantMap", bool)
    def toggleAutoplayBlock(self, media, artist):
        key = self._blocks.key(media, artist)
        if not key or is_local(media):
            return
        try:
            self._blocks.toggle(key)
        except OSError:
            self._message = "Could not save autoplay preferences."
            self.changed.emit()
            return
        if key in self._blocks.keys:
            self._remove_blocked_autoplay()
            self._queue_changed()

    def _remove_blocked_autoplay(self):
        offset = int(self.hasTrack) + len(self.queue.manual)
        remaining = self.queue.remaining
        for index in reversed(range(len(remaining))):
            entry = remaining[index]
            if entry.get("autoplay") and self._blocks.excludes(entry["track"]):
                self.queue.remove(offset + index)

    def _continues_with_radio(self):
        # A radio needs a YouTube Music song to start from; local files have none.
        return (self._autoplay and self.repeat == "off" and self.radio_worker is not None and self.hasTrack
                and not is_local(self.currentTrack))

    def _radio_params(self):
        params = {"id": self.currentTrack.get("videoId", "")}
        playlist = self._context.get("playlistId", "")
        if playlist and not self._context_radio_failed and self._context.get("kind") != "radio":
            playlist = playlist[2:] if playlist.startswith("VL") else playlist
            # Artist mixes are already radios; playlists and albums get their own radio.
            params["playlistId"] = playlist if playlist.startswith("RD") else "RDAMPL" + playlist
        return params

    def _request_radio(self):
        self._radio_request = self.radio_worker.request("catalog", {"cache_path": self.cache_path, "route": "radio", "params": self._radio_params(), "refresh": True})

    def _radio_result(self, identifier, result):
        if identifier != self._radio_request:
            return
        prefetch, self._radio_prefetch = self._radio_prefetch, False
        paused = not self.wantsPlayback
        self._radio_request = None
        if not prefetch:
            self._busy = False
        heard = {entry["track"].get("videoId") for entry in self.queue.all_entries}
        tracks, seen = [], set()
        for track in result.get("items", []):
            video_id = track.get("videoId")
            if (video_id in heard or video_id in seen or not track.get("available", True) or self._blocks.excludes(track)
                    or self._skip_disliked and track.get("rating") == "DISLIKE"):
                continue
            seen.add(video_id)
            tracks.append(track)
        if tracks:
            self.queue.append_context(tracks, autoplay=True)
            self.queue.source_label = "Autoplay"
            self._context = {"kind": "radio"}
            if prefetch:
                # Queued ahead of time; the current song keeps playing and hands off gaplessly.
                self._queue_changed()
            else:
                self._advance(paused=paused)
        elif prefetch:
            return
        else:
            self._playing, self._stopped = False, True
            if (self._skip_disliked or self._blocks.keys) and result.get("items"):
                self._message = "No eligible autoplay songs remain."
            self.changed.emit()

    def _radio_failed(self, identifier, error):
        if identifier != self._radio_request:
            return
        prefetch, self._radio_prefetch = self._radio_prefetch, False
        self._radio_request = None
        if self._context.get("playlistId") and not self._context_radio_failed:
            # Fall back to a radio seeded by the current song.
            self._context_radio_failed = True
            if not prefetch:
                self._request_radio()
            return
        if prefetch:
            return
        self._busy = False
        self._message = "Autoplay is unavailable. Choose a song from your queue or downloads."
        self.changed.emit()

    @Slot()
    def previous(self):
        self._transport_revision += 1
        if self._position > 3:
            self.seek(0)
        elif self.queue.previous():
            self._start()

    @Property(float, notify=loopChanged)
    def loopStart(self):
        return self._loop_start

    @Property(float, notify=loopChanged)
    def loopEnd(self):
        return self._loop_end

    @Slot()
    def markLoopStart(self):
        if self.hasTrack and (self._loaded or self._fixture):
            self.clearLoop()
            self._loop_start = self._position
            self.loopChanged.emit()

    @Slot()
    def markLoopEnd(self):
        if self._loop_start < 0 or self._position < self._loop_start + 0.5:
            return
        if self.audio:
            self.audio.setLoop(self._loop_start, self._position)
        self._loop_end = self._position
        self.loopChanged.emit()
        self.seek(self._loop_start)

    @Slot()
    def clearLoop(self):
        if self._loop_start >= 0:
            if self.audio and self._loop_end >= 0:
                self.audio.setLoop(-1, -1)
            self._loop_start = self._loop_end = -1.
            self.loopChanged.emit()

    @Slot(float)
    def seek(self, position):
        self.finishFade()
        self._transport_revision += 1
        self._position = min(self._duration, max(0., float(position)))
        if self._loop_end >= 0 and not self._loop_start <= self._position <= self._loop_end:
            self.clearLoop()
        self.seekStarted.emit(self._position)
        if self.audio and self._loaded:
            try:
                self.audio.seek(self._position)
            except Exception:
                self._message = "This song could not seek yet. Try again after playback starts."
                self.changed.emit()
        self.positionChanged.emit()
        self.seeked.emit(self._position)
        self.save()

    @Slot(float)
    def seekFraction(self, fraction):
        self.seek(float(fraction) * self._duration)

    @property
    def outputVolume(self):
        return self._volume * self._volume / 100. if self._nonlinear_volume else self._volume

    def setNonlinearVolume(self, enabled):
        self._nonlinear_volume = bool(enabled)
        self._update_volume()

    @Property("QVariantMap", notify=audioOptionsChanged)
    def audioOptions(self):
        return self._audio_options

    @Slot(dict)
    def _audio_options_changed(self, state):
        if state != self._audio_options:
            self._audio_options = state
            self.audioOptionsChanged.emit()

    def setSpeakerFill(self, enabled):
        self._speaker_fill = bool(enabled)
        if self.audio:
            self.audio.setSpeakerFill(self._speaker_fill)

    @Slot()
    def retrySpeakerFill(self):
        self.setSpeakerFill(self._speaker_fill)

    def setSkipDisliked(self, enabled):
        self._skip_disliked = bool(enabled)

    @Slot(int)
    def setVolume(self, value):
        self._volume = max(0, min(100, value))
        self._update_volume()

    @Slot(int)
    def remove(self, index):
        paused = not self.wantsPlayback
        if self.queue.remove(index):
            entry, skipped = self._eligible_entry(self.queue.current)
            if entry or not skipped:
                self._start(paused=paused)
            else:
                self._stop_ineligible()
        else:
            self._queue_changed()

    @Slot(int, int)
    def move(self, source, destination):
        self.queue.move(source, destination)
        self._queue_changed()

    @Slot(str)
    def handleAction(self, action):
        if action == "next":
            self.next()
        elif action == "previous":
            self.previous()
        elif action == "shuffle":
            self.queue.toggle_shuffle()
            self._queue_changed()
        elif action == "repeat":
            self.queue.cycle_repeat()
            self._queue_changed()

    @Slot()
    def toggleAutoplay(self):
        self._autoplay = not self._autoplay
        if self.autoplay_store:
            self.autoplay_store(self._autoplay)
        self._queue_changed()

    @Slot(str)
    def setRepeat(self, value):
        if value in {"off", "one", "all"} and value != self.queue.repeat:
            self.queue.repeat = value
            self._queue_changed()

    @Slot(bool)
    def setShuffle(self, value):
        if value != self.queue.shuffled:
            self.handleAction("shuffle")

    def _queue_changed(self):
        if self._loaded:
            self._prepare_next()
        self.changed.emit()
        self.positionChanged.emit()
        if not self._fixture:
            self.queue_save.start()

    def _prepare_next(self):
        upcoming = self.queue.peek(automatic=True)
        self._preload(upcoming)
        if upcoming is None and self._loaded and self._radio_request is None and self._continues_with_radio():
            # Fetch the continuation radio while the last song plays, not after it ends.
            self._radio_prefetch = True
            self._request_radio()
        if not self.prefetch_worker or self._closed:
            return
        wanted = self._prefetch_wanted()
        if self._prepare_request is not None:
            if self._two_lanes():
                # One prefetch at a time; the next starts when this answer arrives. A
                # hovered song does not wait behind a queue prefetch, though.
                self._warm_aside(wanted)
                return
            if self._preparing_video in wanted:
                return
            self.worker.cancel(self._prepare_request)
            self._prepare_request, self._preparing_video = None, None
        if wanted:
            self._preparing_video = wanted[0]
            self._preparing_warm = wanted[0] == self._warm_target
            self._prepare_request = self.prefetch_worker.request("resolve", {"data_dir": str(self.data_dir), "videoId": wanted[0]})

    def _preload(self, entry):
        if not self.audio or not self._loaded:
            return
        track = entry["track"] if entry else {}
        video_id = track.get("videoId", "")
        source = self._prepared.get(video_id)
        eligible = (entry is not None and self._fresh(source, video_id) and track.get("available", True) is not False
                    and not self._skip_entry(entry))
        self.audio.preload(source if eligible else None)

    def _warm_aside(self, wanted):
        """Resolve a hovered song on the idle click worker while a queue prefetch is busy.

        Only one at a time, only while no click is pending, and only instead of, never as
        well as, the prefetch worker resolving it, so request volume stays the same.
        """
        target = self._warm_target
        if (target and wanted and wanted[0] == target and target != self._preparing_video and not self._preparing_warm
                and self._side_request is None and self._request is None and self._lane_ready(self.worker)):
            self._side_video = target
            self._side_request = self.worker.request("resolve", {"data_dir": str(self.data_dir), "videoId": target})

    def _prefetch_wanted(self):
        """Songs worth resolving ahead: a hovered song first, then the next few in the queue."""
        now = time.monotonic()
        for key in [key for key, failed in self._prefetch_failures.items() if now - failed > PREFETCH_RETRY_SECONDS]:
            self._prefetch_failures.pop(key)
        candidates = [self._warm_target] if self._warm_target else []
        if self._loaded:
            for entry in self.queue.upcoming(PREFETCH_AHEAD):
                track = entry["track"]
                if track.get("available", True) and not self._skip_entry(entry):
                    candidates.append(track.get("videoId", ""))
        current = self.currentTrack.get("videoId", "") if self.hasTrack else ""
        wanted = []
        for video_id in candidates:
            if (isinstance(video_id, str) and VIDEO_ID.fullmatch(video_id) and video_id not in wanted
                    and not self._fresh(self._prepared.get(video_id), video_id) and video_id not in self._local_ids
                    and video_id not in self._prefetch_failures and video_id != self._side_video
                    and not (video_id == current and self._request is not None)):
                wanted.append(video_id)
        # A shared worker also serves clicks, so it only ever looks one song ahead.
        return wanted if self.prefetch_worker is not self.worker else wanted[:1]

    @Slot("QVariantMap", result=bool)
    def warm(self, media):
        """Resolve a hovered or focused song ahead of a likely click; cheap and rate limited."""
        media = media or {}
        video_id = media.get("videoId", "")
        # Browsing means a click may follow: bring back a click worker that idled out.
        self.keepWarm()
        if (self._fixture or self._closed or not self.prefetch_worker or not isinstance(video_id, str) or not VIDEO_ID.fullmatch(video_id)
                or media.get("available", True) is False or media.get("downloadState") == "ready"
                or media.get("kind", "song") not in {"song", "video", ""}
                or video_id in self._local_ids or self._fresh(self._prepared.get(video_id), video_id)
                or video_id in (self._warm_target, self._preparing_video, self._side_video) or video_id in self._prefetch_failures
                or self.hasTrack and video_id == self.currentTrack.get("videoId") and (self._loaded or self._busy)):
            return False
        now = time.monotonic()
        while self._warm_times and now - self._warm_times[0] > WARM_WINDOW:
            self._warm_times.popleft()
        if len(self._warm_times) >= WARM_LIMIT:
            return False
        self._warm_times.append(now)
        self._warm_target = video_id
        self._prepare_next()
        return True

    @Slot()
    def _save_failed(self):
        if not self._closed:
            self._message = "Your queue could not be saved. Check available disk space and folder permissions."
            self.changed.emit()

    def save(self):
        self.queue_save.stop()
        if not self._fixture and not self._closed and not (self.privateListening and self.hasTrack):
            future = self._saver.submit(atomic_write, self.path, json.dumps({**self.queue.snapshot(self._position), "context": self._context}, separators=(",", ":")))
            future.add_done_callback(lambda completed: self.stateSaveFailed.emit() if completed.exception() else None)

    def resetSession(self):
        self.finishFade()
        self._request, self._prepare_request, self._radio_request = None, None, None
        self._request_worker, self._preparing_video, self._busy = None, None, False
        self._side_request, self._side_video, self._preparing_warm = None, None, False
        # Signed URLs belong to the old account; drop every cached one.
        self._prepared, self._local_ids, self._prefetch_failures, self._warm_target = {}, {}, {}, ""
        self._forget_video()
        if self.worker:
            self.worker.reset()
        if self.prefetch_worker and self.prefetch_worker is not self.worker:
            self.prefetch_worker.reset()
        if self._source_kind == "remote":
            self._playing, self._loaded = False, False
            if self.audio:
                self.audio.stop()
        self.changed.emit()
        if self._resume_after_session:
            self._resume_after_session = False
            # Deferred so a sign-out's forgetQueue empties the queue first.
            QTimer.singleShot(0, self._resume)

    def _resume(self):
        # Pausing or stopping while the session renewed means the person no longer wants it.
        if self.hasTrack and not self._closed and not self._want_paused and not self._stopped:
            self._start(self._position)

    def forgetQueue(self):
        """Signing out leaves nothing of this account's listening on disk; playback.json is rewritten empty."""
        self.stop()
        self.queue.replace([])
        try:
            self._saved_queues.path.unlink(missing_ok=True)
        except OSError:
            self._message = "Could not remove saved queues."
        try:
            self._blocks.clear()
        except OSError:
            self._message = "Could not remove autoplay preferences."
        self._context, self._duration = {}, 0.
        self.changed.emit()
        self.save_timer.stop()
        self.save()

    def close(self):
        self.finishFade()
        self.save_timer.stop()
        self.watchdog.stop()
        self.save()
        self._closed = True
        if self.audio:
            self.audio.close()
        if self.worker:
            self.worker.close()
        if self.prefetch_worker and self.prefetch_worker is not self.worker:
            self.prefetch_worker.close()
        self._saver.shutdown(wait=True)
