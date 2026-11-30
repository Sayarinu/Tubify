import json

from PySide6.QtCore import QCoreApplication, QObject, Signal
from PySide6.QtTest import QTest

from tubify.playback import playback as playback_module
from tubify.playback.playback import Playback


class FakeWorker(QObject):
    succeeded = Signal(int, dict)
    failed = Signal(int, dict)

    def __init__(self):
        super().__init__()
        self.requests = []
        self.resets = 0
        self.cancelled = []

    def request(self, operation, payload):
        self.requests.append((operation, payload))
        return len(self.requests)

    def cancelQueued(self, identifier):
        pass

    def cancel(self, identifier):
        self.cancelled.append(identifier)

    def close(self):
        pass

    def reset(self):
        self.resets += 1


class FakeAudio(QObject):
    updated = Signal(dict)
    ended = Signal(bool)
    deviceFailed = Signal()
    outputChanged = Signal()
    optionsChanged = Signal(dict)
    videoAttached = Signal(int, bool)
    videoFirstFrame = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.loads = []
        self.preloads = []
        self.stops = 0
        self.paused = False
        self.video, self.attached = [], []

    def setVideo(self, enabled):
        self.video.append(enabled)
        return enabled

    def attachVideo(self, source):
        self.attached.append(source)
        return len(self.attached)

    def load(self, source, position, paused):
        self.loads.append((source, position, paused))

    def preload(self, source):
        self.preloads.append(source)

    def setSpeakerFill(self, value):
        self.speaker_fill = value

    def volume(self, value):
        self.level = value

    def pause(self, value):
        self.paused = value

    def seek(self, value):
        self.updated.emit({"time-pos": value})

    def stop(self):
        self.stops += 1

    def close(self):
        pass


TRACKS = [{"videoId": "abcdefghijk", "title": "First", "duration": 120}, {"videoId": "lmnopqrstuv", "title": "Next", "duration": 180}]


def test_queue_restores_paused_and_stale_resolver_results_cannot_start_audio(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    player.playTracks(TRACKS)
    player.next()
    worker.succeeded.emit(1, {"kind": "remote", "source": "https://private.invalid/signed"})
    assert player.audio is None
    worker.succeeded.emit(2, {"kind": "local", "source": "/fixture/track.opus"})
    assert player.currentTrack["title"] == "Next" and player.playing
    player.seek(32)
    player.togglePlayback()
    assert player.audio.paused
    player.close()
    restored = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    assert restored.currentTrack["title"] == "Next"
    assert restored.position == 32 and not restored.playing and restored.audio is None
    assert "private.invalid" not in restored.path.read_text()
    restored.close()


def test_manual_play_cancels_active_prefetch_and_ignores_its_late_result(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    player.playTracks(TRACKS)
    worker.succeeded.emit(1, {"kind": "local", "source": "/fixture/first.wav"})
    prefetch = player._prepare_request
    assert prefetch is not None
    player.play(TRACKS[0])
    assert prefetch in worker.cancelled
    worker.succeeded.emit(prefetch, {"kind": "remote", "source": "https://media.invalid/stale", "videoId": TRACKS[1]["videoId"]})
    assert not player._prepared
    worker.succeeded.emit(len(worker.requests), {"kind": "local", "source": "/fixture/first.wav"})
    assert player._source_kind == "local" and player.playing
    player.close()


def test_restored_queue_preloads_paused_and_preserves_position_when_offline(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    seed = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    seed.playTracks(TRACKS)
    seed.seek(32)
    seed.close()
    worker = FakeWorker()
    restored = Playback(tmp_path, worker, audio_factory=FakeAudio)
    app.processEvents()
    assert worker.requests[-1][1]["videoId"] == TRACKS[0]["videoId"]
    worker.failed.emit(len(worker.requests), {"message": "Offline"})
    app.processEvents()
    assert not restored.playing and restored.currentTrack == TRACKS[0] and restored.position == 32
    restored.resume()
    source = {"kind": "remote", "source": "https://media.invalid/first", "videoId": TRACKS[0]["videoId"]}
    worker.succeeded.emit(len(worker.requests), source)
    assert restored.playing and restored.audio.loads[-1][1:] == (32, False)
    restored.close()


def test_restored_audio_is_loaded_paused_until_play_without_another_resolution(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    seed = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    seed.playTracks(TRACKS[:1])
    seed.close()
    worker = FakeWorker()
    restored = Playback(tmp_path, worker, audio_factory=FakeAudio)
    app.processEvents()
    worker.succeeded.emit(1, {"kind": "local", "source": "/fixture/first.wav"})
    assert not restored.playing and restored.audio.loads[-1][2] is True
    restored.resume()
    assert restored.playing and not restored.audio.paused and len(worker.requests) == 1
    restored.close()


def test_desktop_play_unpauses_loaded_audio_while_waiting_for_cache(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    try:
        player.playTracks(TRACKS[:1])
        worker.succeeded.emit(1, {"kind": "local", "source": "/fixture/first.wav"})
        player.pause()
        player.audio.updated.emit({"paused-for-cache": True})
        player.resume()
        assert player.playing and not player.audio.paused
        assert not player._want_paused and len(worker.requests) == 1
        player.audio.updated.emit({"paused-for-cache": False})
        assert player.playing and not player.busy
    finally:
        player.close()


def test_failed_paused_preload_retries_paused_and_keeps_the_queue_selection(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    seed = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    seed.playTracks(TRACKS)
    seed.seek(32)
    seed.close()
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    source = {"kind": "remote", "source": "https://media.invalid/first", "videoId": TRACKS[0]["videoId"]}
    try:
        app.processEvents()
        worker.succeeded.emit(1, source)
        player.audio.ended.emit(True)
        worker.succeeded.emit(len(worker.requests), source)
        assert not player.playing and player.audio.loads[-1][1:] == (32, True)
        player.audio.ended.emit(True)
        assert not player.playing and not player.busy
        assert player.currentTrack == TRACKS[0] and player.position == 32
    finally:
        player.close()


def test_restoring_at_end_of_song_keeps_playback_paused_and_replays_on_play(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    seed = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    seed.playTracks(TRACKS)
    seed.seek(TRACKS[0]["duration"])
    seed.close()
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    source = {"kind": "local", "source": "/fixture/first.wav"}
    try:
        app.processEvents()
        worker.succeeded.emit(1, source)
        player.audio.ended.emit(False)
        assert not player.playing and player.currentTrack == TRACKS[0]
        player.resume()
        worker.succeeded.emit(len(worker.requests), source)
        assert player.playing and player.audio.loads[-1][1:] == (0, False)
    finally:
        player.close()


def test_failed_source_retries_once_then_skips_and_prepares_upcoming(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    player.playTracks(TRACKS)
    worker.succeeded.emit(1, {"kind": "remote", "source": "https://media.invalid/first"})
    assert worker.requests[1][1]["videoId"] == TRACKS[1]["videoId"]
    player.audio.ended.emit(True)
    retry_id = len(worker.requests)
    assert worker.requests[-1][1]["force"] is True
    worker.succeeded.emit(retry_id, {"kind": "remote", "source": "https://media.invalid/retry"})
    prefetch = player._prepare_request
    assert worker.requests[prefetch - 1][1]["videoId"] == TRACKS[1]["videoId"]
    player.audio.ended.emit(True)
    assert player.currentTrack["title"] == "Next"
    # The in-flight prefetch for the next song is adopted rather than killed.
    assert player._request == prefetch and prefetch not in worker.cancelled
    player.close()


def test_previous_reuses_recent_source_after_worker_hibernation_without_saving_it(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    first = {"kind": "remote", "source": "https://media.invalid/first-signed", "videoId": TRACKS[0]["videoId"], "expires": 4102444800, "headers": []}
    upcoming = {**first, "source": "https://media.invalid/next-signed", "videoId": TRACKS[1]["videoId"]}
    player.playTracks(TRACKS)
    worker.succeeded.emit(1, first)
    worker.succeeded.emit(player._prepare_request, upcoming)
    requests = len(worker.requests)
    player.next()
    app.processEvents()
    # Prefetched, unexpired sources start directly instead of waiting for the worker.
    assert player.audio.loads[-1][0] == upcoming and player.playing
    player.previous()
    app.processEvents()
    assert player.audio.loads[-1][0] == first
    assert all(payload.get("videoId") != TRACKS[0]["videoId"] for _, payload in worker.requests[requests:])
    player.close()
    assert "media.invalid" not in player.path.read_text()


def test_stale_autoplay_result_cannot_replace_a_new_manual_queue(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker, radio = FakeWorker(), FakeWorker()
    player = Playback(tmp_path, worker, radio_worker=radio, audio_factory=FakeAudio)
    player.playTracks(TRACKS, 1)
    worker.succeeded.emit(1, {"kind": "local", "source": "/fixture/track.opus"})
    player.audio.ended.emit(False)
    assert radio.requests[-1][1]["route"] == "radio"
    player.play(TRACKS[0])
    radio.succeeded.emit(1, {"items": [TRACKS[1]]})
    assert len(player.entries) == 1 and player.currentTrack["title"] == "First"
    player.close()


def test_session_reset_keeps_local_audio_and_stops_old_remote_credentials(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    player.playTracks(TRACKS[:1])
    worker.succeeded.emit(1, {"kind": "local", "source": "/fixture/track.opus"})
    player.resetSession()
    assert player.playing and worker.resets == 1
    player.playTracks(TRACKS[:1])
    worker.succeeded.emit(2, {"kind": "remote", "source": "https://media.invalid/stream"})
    player.resetSession()
    assert not player.playing and worker.resets == 2
    assert player.currentTrack["title"] == "First"
    player.close()


def test_duplicate_queue_edits_preserve_current_audio_and_position(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    player.playTracks([TRACKS[0], TRACKS[0], TRACKS[1]])
    worker.succeeded.emit(1, {"kind": "local", "source": "/fixture/track.opus"})
    player.seek(37)
    first, duplicate, last = [entry["key"] for entry in player.entries]
    player.moveToKey(first, last)
    player.removeKey(duplicate)
    assert player.queue.current["key"] == first
    assert player.position == 37 and player.playing and len(player.audio.loads) == 1
    player.moveKey("stale", -1)
    player.removeKey("stale")
    assert len(player.entries) == 2
    player.removeKey(first)
    assert player.currentTrack == TRACKS[1] and player.position == 0
    player.close()


def test_manual_queue_prefetch_and_context_switch_use_same_next_entry(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    player.playTracks(TRACKS)
    worker.succeeded.emit(1, {"kind": "local", "source": "/fixture/first.wav"})
    old_prepare = player._prepare_request
    manual = {"videoId": "manual12345", "title": "Manual", "duration": 80}
    player.enqueue([manual])
    assert old_prepare in worker.cancelled
    assert worker.requests[-1][1]["videoId"] == manual["videoId"]
    assert player.queue.peek()["track"] == manual
    player.playTracks(TRACKS, 1)
    assert player.currentTrack == TRACKS[1] and player.manualCount == 1
    player.next()
    assert player.currentTrack == manual and player.manualCount == 0
    assert worker.requests[-1][1]["videoId"] == manual["videoId"]
    player.close()


def test_empty_and_paused_enqueue_stay_paused_and_clear_preserves_position(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    player.enqueue(TRACKS)
    assert player.currentTrack == TRACKS[0] and not player.playing and not worker.requests
    assert player.duration == 120 and player.manualCount == 1
    player.resume()
    worker.succeeded.emit(1, {"kind": "local", "source": "/fixture/first.wav"})
    player.seek(18)
    player.pause()
    player.enqueue(TRACKS)
    assert not player.wantsPlayback and player.position == 18
    player.clearManualQueue()
    assert not player.manualCount and player.currentTrack == TRACKS[0] and player.position == 18
    assert not player.wantsPlayback and len(player.audio.loads) == 1
    player.close()


def test_unavailable_manual_entries_are_skipped_once_before_offline_source(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    player.playTracks(TRACKS)
    worker.succeeded.emit(1, {"kind": "local", "source": "/fixture/first.wav"})
    player.enqueue([{"videoId": "missingone1", "available": False}, {"videoId": "missingtwo2", "available": False}])
    player.next()
    player._skip_failed()
    player._skip_failed()
    assert player.currentTrack == TRACKS[1] and not player.manualCount
    worker.succeeded.emit(player._request, {"kind": "local", "source": "/fixture/second.wav"})
    assert player._source_kind == "local" and player.playing
    player.close()


def test_manual_group_and_history_restore_paused_with_duplicate_keys_preserved(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    player = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    player.playTracks(TRACKS)
    player.enqueue([TRACKS[0], TRACKS[0]])
    player.next()
    player.seek(15)
    saved = player.queue.snapshot(15)
    player.close()
    restored = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    assert restored.queue.snapshot(restored.position) == saved and not restored.playing
    assert restored.manualCount == 1
    restored.previous()
    assert restored.currentTrack == TRACKS[0] and restored.manualCount == 1
    restored.close()


def test_current_removal_while_paused_does_not_start_playing(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    player = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    player.enqueue(TRACKS)
    player.removeKey(player.entries[0]["key"])
    assert player.currentTrack == TRACKS[1] and not player.wantsPlayback
    player.close()


def test_manual_addition_while_autoplay_is_loading_cancels_stale_radio(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker, radio = FakeWorker(), FakeWorker()
    player = Playback(tmp_path, worker, radio_worker=radio, audio_factory=FakeAudio)
    player.playTracks(TRACKS[:1])
    worker.succeeded.emit(1, {"kind": "local", "source": "/fixture/first.wav"})
    player.audio.ended.emit(False)
    request = player._radio_request
    player.pause()
    player.enqueue(TRACKS[1:])
    assert player.currentTrack == TRACKS[1] and not player.wantsPlayback
    radio.succeeded.emit(request, {"items": [{"videoId": "staleradio1"}]})
    assert len(player.queue.source) == 1 and player._radio_request is None
    player.close()


def test_source_label_survives_pagination_manual_queue_and_restart(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    player = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    player.playTracks(TRACKS, source_label="Evening mix")
    player.enqueue(TRACKS[:1])
    player.appendContext(TRACKS[1:])
    assert [entry["group"] for entry in player.entries] == ["Now playing", "Next in queue", "Next From Evening mix", "Next From Evening mix"]
    player.close()
    restored = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    assert restored.entries[-1]["group"] == "Next From Evening mix"
    restored.playTracks(TRACKS)
    assert restored.entries[-1]["group"] == "Next Up"
    restored.playTracks(TRACKS, source_label="Radio")
    assert restored.entries[-1]["group"] == "Next From Radio"
    restored.close()


def test_entries_hide_history_without_changing_previous_or_snapshot(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    player = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    player.playTracks([*TRACKS, {"videoId": "uvwxyz12345", "title": "Third"}], source_label="Time & Space")
    player.select(1)

    assert [(entry["title"], entry["group"], entry["movable"]) for entry in player.entries] == [
        ("Next", "Now playing", False),
        ("Third", "Next From Time & Space", True),
    ]
    assert [entry["track"]["title"] for entry in player.queue.history] == ["First"]
    assert player.queue.snapshot()["history"] == [player.queue.history[0]["key"]]
    player.previous()
    assert player.currentTrack["title"] == "First"
    assert [entry["title"] for entry in player.entries] == ["First", "Next", "Third"]
    player.close()


def test_dragging_source_song_into_manual_queue_updates_playback_model(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    player = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    player.playTracks(TRACKS, source_label="Album")
    source_key = player.queue.remaining[0]["key"]
    player.moveToManual(source_key)
    assert player.entries[1]["key"] == source_key
    assert player.entries[1]["group"] == "Next in queue"
    assert all(entry["key"] != source_key for entry in player.queue.remaining)
    player.close()


def test_long_manual_projection_preserves_duplicate_occurrences_and_source(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    player = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    player.playTracks(TRACKS, source_label="Album")
    player.enqueue([TRACKS[0]] * 10000)
    entries = player.entries
    assert len(entries) == 10002
    assert len({entry["key"] for entry in entries}) == len(entries)
    assert sum(entry["current"] for entry in entries) == 1
    assert all(entry["group"] == "Next in queue" for entry in entries[1:-1])
    assert entries[-1]["group"] == "Next From Album"
    first, last = entries[1]["key"], entries[-2]["key"]
    player.moveToManual(first, last, True)
    assert player.entries[-2]["key"] == first
    player.removeKey(last)
    assert player.manualCount == 9999
    player.clearManualQueue()
    assert [entry["title"] for entry in player.entries] == ["First", "Next"]
    player.close()


def test_empty_and_exhausted_queue_keeps_source_heading_without_history_rows(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    player = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    assert player.entries == [] and player.nextGroup == "Next Up"
    player.playTracks(TRACKS, source_label="Album")
    player.next()
    assert len(player.entries) == 1 and player.nextGroup == "Next From Album"
    assert player.queue.history
    player.close()
    restored = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    assert len(restored.entries) == 1 and restored.queue.history
    restored.previous()
    assert restored.currentTrack == TRACKS[0]
    restored.close()


def test_stalled_stream_is_reresolved_at_its_position_then_skipped(tmp_path, monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    from tubify.playback import playback as module

    clock = [1000.]
    monkeypatch.setattr(module.time, "monotonic", lambda: clock[0])
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    player.playTracks(TRACKS)
    worker.succeeded.emit(1, {"kind": "remote", "source": "https://media.invalid/first"})
    player.audio.updated.emit({"time-pos": 40.})
    clock[0] += module.STALL_SECONDS + 1
    player._check_stall()
    assert worker.requests[-1][1]["force"] is True and player.position == 40.
    for attempt in range(module.MAX_STALL_RECOVERIES):
        worker.succeeded.emit(len(worker.requests), {"kind": "remote", "source": "https://media.invalid/again"})
        clock[0] += module.STALL_SECONDS + 1
        player._check_stall()
    assert player.currentTrack["title"] == "Next"
    player.close()


def test_repeated_failures_pause_with_reason_instead_of_draining_queue(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker = FakeWorker()
    tracks = [{"videoId": f"abcdefghij{index}", "title": str(index), "duration": 100} for index in range(6)]
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    player.playTracks(tracks)
    for _ in range(3):
        worker.failed.emit(len(worker.requests), {"message": "Reconnect YouTube Music to stream this song."})
        app.processEvents()
    assert int(player.currentTrack["title"]) < 3
    assert not player.wantsPlayback and "Several songs in a row" in player.message and "Reconnect" in player.message
    player.close()


def test_resuming_after_signed_url_expired_resolves_fresh_source(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    import time

    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    player.playTracks(TRACKS)
    worker.succeeded.emit(1, {"kind": "remote", "source": "https://media.invalid/first", "expires": time.time() + 5, "videoId": TRACKS[0]["videoId"]})
    player.audio.updated.emit({"time-pos": 70.})
    player.pause()
    requests = len(worker.requests)
    player.togglePlayback()
    assert len(worker.requests) > requests and worker.requests[-1][1]["force"] is True
    assert player.position == 70. and player.wantsPlayback
    player.close()


def test_expired_prepared_source_is_resolved_again(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    import time

    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    player.playTracks(TRACKS)
    worker.succeeded.emit(1, {"kind": "remote", "source": "https://media.invalid/first", "videoId": TRACKS[0]["videoId"], "expires": time.time() + 3600})
    worker.succeeded.emit(player._prepare_request, {"kind": "remote", "source": "https://media.invalid/next", "videoId": TRACKS[1]["videoId"], "expires": time.time() + 30})
    player.next()
    assert worker.requests[-1][0] == "resolve" and worker.requests[-1][1]["videoId"] == TRACKS[1]["videoId"]
    player.close()


def test_last_song_prefetches_context_radio_and_hands_off_without_repeats(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    import time

    worker, radio = FakeWorker(), FakeWorker()
    player = Playback(tmp_path, worker, radio, audio_factory=FakeAudio)
    player.playTracks(TRACKS, 1, source_label="Road trip")
    player.setContext({"kind": "playlist", "playlistId": "VLPLroad"})
    worker.succeeded.emit(1, {"kind": "remote", "source": "https://media.invalid/next", "videoId": TRACKS[1]["videoId"], "expires": time.time() + 3600})
    # The radio is requested while the final song is still playing.
    assert radio.requests[-1][1]["params"] == {"id": TRACKS[1]["videoId"], "playlistId": "RDAMPLPLroad"}
    assert player.playing
    radio.succeeded.emit(1, {"items": [dict(TRACKS[0]), dict(TRACKS[1]), {"videoId": "wxyzabcdefg", "title": "Fresh"}, {"videoId": "wxyzabcdefg", "title": "Fresh"}]})
    assert player.playing and player.currentTrack["title"] == "Next"
    assert [entry["title"] for entry in player.entries if not entry["current"]] == ["Fresh"]
    player.audio.ended.emit(False)
    assert player.currentTrack["title"] == "Fresh"
    player.close()


def test_failed_context_radio_falls_back_to_song_radio_and_autoplay_persists(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    from tubify.playback.playback_options import PlaybackOptions

    worker, radio = FakeWorker(), FakeWorker()
    player = Playback(tmp_path, worker, radio, audio_factory=FakeAudio)
    options = PlaybackOptions(tmp_path / "settings.ini", player)
    player.playTracks(TRACKS[:1])
    player.setContext({"kind": "album", "playlistId": "OLAKalbum"})
    worker.succeeded.emit(1, {"kind": "remote", "source": "https://media.invalid/first"})
    radio.failed.emit(1, {"message": "unavailable"})
    player.audio.ended.emit(False)
    assert radio.requests[-1][1]["params"] == {"id": TRACKS[0]["videoId"]}
    radio.succeeded.emit(len(radio.requests), {"items": [{"videoId": "wxyzabcdefg", "title": "Fresh"}]})
    assert player.currentTrack["title"] == "Fresh"
    player.toggleAutoplay()
    restored = Playback(tmp_path / "other", worker, radio, audio_factory=FakeAudio)
    PlaybackOptions(tmp_path / "settings.ini", restored)
    assert not restored.autoplay
    player.close()
    restored.close()


def test_enqueue_during_radio_prefetch_keeps_current_song(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker, radio = FakeWorker(), FakeWorker()
    player = Playback(tmp_path, worker, radio, audio_factory=FakeAudio)
    player.playTracks(TRACKS[:1])
    worker.succeeded.emit(1, {"kind": "remote", "source": "https://media.invalid/first"})
    assert radio.requests
    player.enqueue([TRACKS[1]])
    assert player.currentTrack["title"] == "First" and player.playing
    player.close()


def test_restored_label_duration_places_seek_bar_at_saved_position(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    entry = {"key": "one", "track": {"videoId": "abcdefghijk", "title": "Label", "duration": "3:41"}}
    (tmp_path / "playback.json").write_text(json.dumps({"version": 2, "entries": [entry], "source": ["one"], "source_index": 0, "manual": [], "history": [], "history_sources": [], "current": "one", "position": 110.5}))
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    try:
        assert player.duration == 221 and player.position == 110.5 and player.progress == 0.5
        app.processEvents()
        # Preloading the restored song keeps the bar where playback stopped.
        assert worker.requests and player.position == 110.5 and player.progress == 0.5
        worker.succeeded.emit(len(worker.requests), {"kind": "local", "source": "/fixture/label.wav"})
        assert player.audio.loads[-1][1:] == (110.5, True) and player.progress == 0.5
    finally:
        player.close()


def test_stream_duration_fills_missing_track_length_for_the_next_restore(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    player.playTracks([{"videoId": "abcdefghijk", "title": "Radio", "duration": 0}])
    worker.succeeded.emit(1, {"kind": "local", "source": "/fixture/radio.wav"})
    player.audio.updated.emit({"duration": 0})
    player.audio.updated.emit({"duration": 200.4})
    player.audio.updated.emit({"time-pos": 50.})
    assert player.duration == 200.4 and player.progress == 50. / 200.4
    player.close()
    restored = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    try:
        assert restored.duration == 200 and restored.position == 50. and restored.progress == 0.25
    finally:
        restored.close()


def remote(video_id, expires=4102444800):
    return {"kind": "remote", "source": "https://media.invalid/" + video_id, "videoId": video_id, "expires": expires, "headers": []}


QUEUE = [{"videoId": f"track{index:06d}", "title": f"Song {index}", "duration": 100} for index in range(6)]


def test_prefetch_worker_resolves_next_songs_one_at_a_time(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker, prefetch = FakeWorker(), FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio, prefetch_worker=prefetch)
    player.playTracks(QUEUE)
    assert [payload["videoId"] for _, payload in worker.requests] == [QUEUE[0]["videoId"]]
    assert not prefetch.requests  # Nothing competes with the song still starting.
    worker.succeeded.emit(1, remote(QUEUE[0]["videoId"]))
    assert player.playing and len(worker.requests) == 1
    for index in (1, 2, 3):
        assert len(prefetch.requests) == index and prefetch.requests[-1][1]["videoId"] == QUEUE[index]["videoId"]
        prefetch.succeeded.emit(index, remote(QUEUE[index]["videoId"]))
    assert len(prefetch.requests) == 3  # Three songs ahead, then it stops.
    player.next()
    app.processEvents()
    assert player.audio.loads[-1][0]["videoId"] == QUEUE[1]["videoId"] and len(worker.requests) == 1
    assert prefetch.requests[-1][1]["videoId"] == QUEUE[4]["videoId"]
    # A failed prefetch is skipped rather than retried in a loop.
    prefetch.failed.emit(4, {"message": "offline"})
    player._queue_changed()
    assert len(prefetch.requests) == 4
    player.next()
    app.processEvents()
    assert prefetch.requests[-1][1]["videoId"] == QUEUE[5]["videoId"] and len(prefetch.requests) == 5
    player.close()


def test_the_prepared_next_song_is_preloaded_and_starts_without_a_stop(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker, prefetch = FakeWorker(), FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio, prefetch_worker=prefetch)
    player.playTracks(QUEUE)
    worker.succeeded.emit(1, remote(QUEUE[0]["videoId"]))
    assert player.audio.preloads[-1] is None
    prefetch.succeeded.emit(1, remote(QUEUE[1]["videoId"]))
    assert player.audio.preloads[-1]["videoId"] == QUEUE[1]["videoId"]
    stops = player.audio.stops
    player.next()
    app.processEvents()
    assert player.audio.loads[-1][0]["videoId"] == QUEUE[1]["videoId"] and player.audio.stops == stops
    assert player.audio.preloads[-1] is None
    prefetch.succeeded.emit(2, remote(QUEUE[3]["videoId"]))
    player.moveToManual(player.queue.source[3]["key"])
    assert player.audio.preloads[-1]["videoId"] == QUEUE[3]["videoId"]
    player.play({"videoId": "otherclick1", "title": "Clicked", "duration": 90})
    assert player.audio.stops == stops + 1
    player.close()


def test_unplayable_or_disliked_next_songs_are_not_preloaded(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker, prefetch = FakeWorker(), FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio, prefetch_worker=prefetch)
    tracks = [QUEUE[0], {**QUEUE[1], "rating": "DISLIKE"}]
    player._remember_source(remote(QUEUE[1]["videoId"]))
    player.setSkipDisliked(True)
    player.playTracks(tracks)
    worker.succeeded.emit(1, remote(QUEUE[0]["videoId"]))
    assert player.audio.preloads and player.audio.preloads[-1] is None
    player.close()


def test_cached_sources_survive_new_queues_until_the_account_changes(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker, prefetch = FakeWorker(), FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio, prefetch_worker=prefetch)
    player.playTracks(QUEUE[:2])
    worker.succeeded.emit(1, remote(QUEUE[0]["videoId"]))
    prefetch.succeeded.emit(1, remote(QUEUE[1]["videoId"]))
    player.playTracks([QUEUE[1], QUEUE[0]])
    app.processEvents()
    assert len(worker.requests) == 1 and player.audio.loads[-1][0]["videoId"] == QUEUE[1]["videoId"]
    player.playShuffledTracks([QUEUE[0]])
    app.processEvents()
    assert len(worker.requests) == 1 and player.audio.loads[-1][0]["videoId"] == QUEUE[0]["videoId"]
    player.stop()
    player.playTracks([QUEUE[1]])
    app.processEvents()
    assert len(worker.requests) == 1 and player.playing
    player.resetSession()
    assert not player._prepared and prefetch.resets == 1
    player.playTracks([QUEUE[1]])
    assert len(worker.requests) == 2 and worker.requests[-1][1]["videoId"] == QUEUE[1]["videoId"]
    player.close()


def test_cache_drops_expired_sources_and_keeps_at_most_fifty(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    import time

    player = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    player._remember_source(remote("expiring000", time.time() + 30))
    assert not player._prepared
    for index in range(60):
        player._remember_source(remote(f"cached{index:05d}"))
    assert len(player._prepared) == 50 and "cached00000" not in player._prepared and "cached00059" in player._prepared
    player.close()


def test_click_during_prefetch_neither_kills_nor_waits_for_it(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker, prefetch = FakeWorker(), FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio, prefetch_worker=prefetch)
    player.playTracks(QUEUE)
    worker.succeeded.emit(1, remote(QUEUE[0]["videoId"]))
    assert prefetch.requests[-1][1]["videoId"] == QUEUE[1]["videoId"]
    other = {"videoId": "otherclick1", "title": "Clicked", "duration": 90}
    player.play(other)
    # The click goes straight to the dedicated worker; the prefetch keeps running.
    assert worker.requests[-1][1]["videoId"] == "otherclick1" and not prefetch.cancelled and not worker.cancelled
    prefetch.succeeded.emit(1, remote(QUEUE[1]["videoId"]))
    assert not player.playing and QUEUE[1]["videoId"] in player._prepared
    worker.succeeded.emit(2, remote("otherclick1"))
    assert player.playing and player.audio.loads[-1][0]["videoId"] == "otherclick1"
    player.close()


def test_prefetch_for_the_clicked_song_starts_it_before_the_click_resolve(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker, prefetch = FakeWorker(), FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio, prefetch_worker=prefetch)
    player.playTracks(QUEUE)
    worker.succeeded.emit(1, remote(QUEUE[0]["videoId"]))
    player.next()
    assert worker.requests[-1][1]["videoId"] == QUEUE[1]["videoId"]
    prefetch.succeeded.emit(1, remote(QUEUE[1]["videoId"]))
    assert player.playing and player.audio.loads[-1][0]["videoId"] == QUEUE[1]["videoId"]
    loads = len(player.audio.loads)
    worker.succeeded.emit(2, remote(QUEUE[1]["videoId"]))  # The late duplicate is only cached.
    assert len(player.audio.loads) == loads
    player.close()


def test_rapid_clicks_let_even_a_slow_resolve_finish_instead_of_restarting_its_worker(tmp_path, monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    from tubify.playback import playback

    now = [100.]
    monkeypatch.setattr(playback.time, "monotonic", lambda: now[0])
    worker, prefetch = FakeWorker(), FakeWorker()
    queued = []
    worker.cancelQueued = queued.append
    player = Playback(tmp_path, worker, audio_factory=FakeAudio, prefetch_worker=prefetch)
    player.play(QUEUE[0])
    player.play(QUEUE[1])
    assert queued == [1] and not worker.cancelled
    now[0] += 10
    player.play(QUEUE[2])
    assert queued == [1, 2] and not worker.cancelled
    worker.succeeded.emit(1, remote(QUEUE[0]["videoId"]))  # A superseded answer is cached, not played.
    assert not player.playing and QUEUE[0]["videoId"] in player._prepared
    player.close()


def test_warm_resolves_hovered_songs_but_skips_cached_downloaded_and_bursts(tmp_path, monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    from tubify.playback import playback

    now = [100.]
    monkeypatch.setattr(playback.time, "monotonic", lambda: now[0])
    worker, prefetch = FakeWorker(), FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio, prefetch_worker=prefetch)
    assert player.warm(QUEUE[0])
    assert prefetch.requests[-1][1]["videoId"] == QUEUE[0]["videoId"] and not worker.requests
    assert not player.warm(QUEUE[0])  # Already resolving.
    prefetch.succeeded.emit(1, remote(QUEUE[0]["videoId"]))
    assert not player.warm(QUEUE[0])  # Already cached.
    assert not player.warm({**QUEUE[1], "downloadState": "ready"})
    assert not player.warm({"videoId": "albumbrowse", "kind": "album"})
    assert not player.warm({"videoId": "short"})
    for index in (1, 2, 3):
        assert player.warm(QUEUE[index])
    assert not player.warm(QUEUE[4])  # Rate limited.
    now[0] += 11
    assert player.warm(QUEUE[4])
    # One prefetch at a time; the latest hovered song is next once it answers.
    assert len(prefetch.requests) == 2 and prefetch.requests[-1][1]["videoId"] == QUEUE[1]["videoId"]
    prefetch.succeeded.emit(2, remote(QUEUE[1]["videoId"]))
    assert prefetch.requests[-1][1]["videoId"] == QUEUE[4]["videoId"]
    player.play(QUEUE[0])
    app.processEvents()
    assert not worker.requests and player.playing
    player.close()


class LaneWorker(FakeWorker):
    """A fake resolve worker that knows whether it is free and counts keep-warm calls."""

    def __init__(self):
        super().__init__()
        self.pending, self.warmed = set(), 0
        self.succeeded.connect(lambda identifier, _: self.pending.discard(identifier))
        self.failed.connect(lambda identifier, _: self.pending.discard(identifier))

    def request(self, operation, payload):
        identifier = super().request(operation, payload)
        self.pending.add(identifier)
        return identifier

    def ready(self):
        return not self.pending

    def keepWarm(self):
        self.warmed += 1


def started_with_queue_prefetch(tmp_path):
    worker, prefetch = LaneWorker(), LaneWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio, prefetch_worker=prefetch)
    player.playTracks(QUEUE)
    worker.succeeded.emit(1, remote(QUEUE[0]["videoId"]))
    assert prefetch.requests[-1][1]["videoId"] == QUEUE[1]["videoId"] and not prefetch.ready()
    return player, worker, prefetch


def test_hovered_song_resolves_on_the_idle_click_worker_instead_of_waiting_behind_a_prefetch(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    player, worker, prefetch = started_with_queue_prefetch(tmp_path)
    hovered, later = {"videoId": "hoveredsong", "title": "Hovered"}, {"videoId": "latersong01", "title": "Later"}
    assert player.warm(hovered)
    assert worker.requests[-1][1]["videoId"] == "hoveredsong" and len(prefetch.requests) == 1
    # A second hover while that runs waits for the next free slot, as before: no extra resolves.
    assert player.warm(later)
    assert len(worker.requests) == 2 and len(prefetch.requests) == 1
    worker.succeeded.emit(2, remote("hoveredsong"))
    assert "hoveredsong" in player._prepared and worker.requests[-1][1]["videoId"] == "latersong01"
    # The queue prefetch carries on without resolving the hovered song a second time.
    prefetch.succeeded.emit(1, remote(QUEUE[1]["videoId"]))
    assert prefetch.requests[-1][1]["videoId"] == QUEUE[2]["videoId"] and len(prefetch.requests) == 2
    worker.succeeded.emit(3, remote("latersong01"))
    assert len(worker.requests) == 3 and len(prefetch.requests) == 2
    player.play(hovered)
    app.processEvents()
    assert player.playing and player.audio.loads[-1][0]["videoId"] == "hoveredsong" and len(worker.requests) == 3
    player.close()


def test_click_on_a_song_still_warming_on_the_click_worker_adopts_that_resolve(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    player, worker, prefetch = started_with_queue_prefetch(tmp_path)
    hovered = {"videoId": "hoveredsong", "title": "Hovered"}
    assert player.warm(hovered)
    player.play(hovered)
    assert len(worker.requests) == 2 and len(prefetch.requests) == 1 and not worker.cancelled
    worker.succeeded.emit(2, remote("hoveredsong"))
    assert player.playing and player.audio.loads[-1][0]["videoId"] == "hoveredsong"
    player.close()


def test_failed_side_warm_is_not_retried_and_the_queue_prefetch_continues(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    player, worker, prefetch = started_with_queue_prefetch(tmp_path)
    assert player.warm({"videoId": "brokensong1"})
    worker.failed.emit(2, {"message": "offline"})
    assert not player._warm_target and not player.warm({"videoId": "brokensong1"})
    prefetch.succeeded.emit(1, remote(QUEUE[1]["videoId"]))
    assert prefetch.requests[-1][1]["videoId"] == QUEUE[2]["videoId"] and len(worker.requests) == 2
    player.close()


def test_new_click_does_not_wait_behind_an_earlier_click_still_resolving(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker, prefetch = LaneWorker(), LaneWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio, prefetch_worker=prefetch)
    player.play(QUEUE[0])
    player.play(QUEUE[1])
    # The earlier resolve keeps running on the click worker; the new click uses the free one.
    assert not worker.cancelled and prefetch.requests[-1][1]["videoId"] == QUEUE[1]["videoId"]
    prefetch.succeeded.emit(1, remote(QUEUE[1]["videoId"]))
    assert player.playing and player.audio.loads[-1][0]["videoId"] == QUEUE[1]["videoId"]
    worker.succeeded.emit(1, remote(QUEUE[0]["videoId"]))
    assert player.audio.loads[-1][0]["videoId"] == QUEUE[1]["videoId"] and QUEUE[0]["videoId"] in player._prepared
    # With both workers busy, a click queues on the click worker as before.
    player.play(QUEUE[2])
    player.play(QUEUE[3])
    assert worker.requests[-1][1]["videoId"] == QUEUE[2]["videoId"]
    assert prefetch.requests[-1][1]["videoId"] == QUEUE[3]["videoId"]
    player.play(QUEUE[4])
    assert worker.requests[-1][1]["videoId"] == QUEUE[4]["videoId"]
    worker.succeeded.emit(3, remote(QUEUE[4]["videoId"]))
    assert player.audio.loads[-1][0]["videoId"] == QUEUE[4]["videoId"]
    player.close()


class TimedLaneWorker(LaneWorker):
    def __init__(self):
        super().__init__()
        self.busy = 0.

    def busySeconds(self):
        return self.busy if self.pending else 0.


def test_a_slow_click_keeps_its_warm_worker_and_the_next_click_queues_where_it_is_answered_sooner(tmp_path, monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker, prefetch = TimedLaneWorker(), TimedLaneWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio, prefetch_worker=prefetch)
    now = [1000.]
    monkeypatch.setattr(playback_module.time, "monotonic", lambda: now[0])
    player.play(QUEUE[0])
    prefetch.request("resolve", {"videoId": QUEUE[5]["videoId"]})
    # The first click has been resolving far longer than usual; the prefetch only just began.
    now[0] += 30
    worker.busy, prefetch.busy = 30., 1.
    player.play(QUEUE[1])
    assert not worker.cancelled and not prefetch.cancelled
    assert prefetch.requests[-1][1]["videoId"] == QUEUE[1]["videoId"] and len(worker.requests) == 1
    # Both still normal: the one running longer answers first.
    worker.busy, prefetch.busy = 3., 1.
    player.play(QUEUE[2])
    assert worker.requests[-1][1]["videoId"] == QUEUE[2]["videoId"] and not worker.cancelled
    player.close()


def test_listening_and_browsing_keep_the_resolve_workers_warm(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    player, worker, prefetch = started_with_queue_prefetch(tmp_path)
    assert worker.warmed == prefetch.warmed == 1  # The track start.
    player.warm(QUEUE[0])  # Even a hover that needs no resolve counts as activity.
    assert worker.warmed == prefetch.warmed == 2
    player.close()
    player.keepWarm()
    assert worker.warmed == 2


def test_launch_prestarts_both_resolve_workers_and_focus_keeps_them_warm(monkeypatch):
    from PySide6.QtCore import QEventLoop, Qt, QTimer
    from tubify import app as application

    app = QCoreApplication.instance() or QCoreApplication([])
    monkeypatch.setattr(application, "PREFETCH_PRESTART_MS", 1)

    class Player(QObject):
        def __init__(self):
            super().__init__()
            self.calls = []

        def prepareAudio(self):
            self.calls.append("audio")

        def keepWarm(self):
            self.calls.append("warm")

    class Lane:
        def __init__(self):
            self.prestarts = 0

        def prestart(self):
            self.prestarts += 1

    class Application(QObject):
        applicationStateChanged = Signal(Qt.ApplicationState)

    player, source, prefetch, shell = Player(), Lane(), Lane(), Application()
    application.start_resolvers(shell, player, source, prefetch)
    loop = QEventLoop()
    QTimer.singleShot(50, loop.quit)
    loop.exec()
    assert source.prestarts == prefetch.prestarts == 1 and player.calls == ["audio"]
    shell.applicationStateChanged.emit(Qt.ApplicationState.ApplicationInactive)
    shell.applicationStateChanged.emit(Qt.ApplicationState.ApplicationActive)
    assert player.calls == ["audio", "warm"]


def test_upcoming_lists_manual_then_source_and_wraps_on_repeat():
    from tubify.playback.queue import Queue

    queue = Queue()
    queue.replace(QUEUE[:3], 1)
    queue.append([QUEUE[5]])
    assert [entry["track"]["videoId"] for entry in queue.upcoming(3)] == [QUEUE[5]["videoId"], QUEUE[2]["videoId"]]
    queue.repeat = "all"
    assert [entry["track"]["videoId"] for entry in queue.upcoming(3)] == [QUEUE[5]["videoId"], QUEUE[2]["videoId"], QUEUE[0]["videoId"]]
    queue.repeat = "one"
    assert [entry["track"]["videoId"] for entry in queue.upcoming(3)] == [QUEUE[1]["videoId"]]


def test_queue_rows_notify_only_when_the_queue_changes(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    player = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    notified = []
    player.entriesChanged.connect(lambda: notified.append(True))
    player.playTracks(TRACKS)
    rows = player.entries
    assert notified and [row["title"] for row in rows] == ["First", "Next"]
    notified.clear()
    player.changed.emit()
    assert not notified and player.entries is rows
    player.updateTrack("lmnopqrstuv", {"title": "Renamed"})
    assert notified and player.entries[-1]["title"] == "Renamed"
    notified.clear()
    player.appendContext([{"videoId": "wxyzabcdefg", "title": "Last"}])
    assert notified and player.entries[-1]["title"] == "Last"
    player.close()


def test_forgetting_the_queue_leaves_nothing_on_disk(tmp_path):
    QCoreApplication.instance() or QCoreApplication([])
    player = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    player.playTracks(TRACKS, 0, "Private playlist")
    player.forgetQueue()
    assert not player.hasTrack and not player.playing
    player.close()
    saved = (tmp_path / "playback.json").read_text()
    assert TRACKS[0]["title"] not in saved and "Private playlist" not in saved
    restored = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    assert not restored.hasTrack
    restored.close()


def test_recent_tracks_list_earlier_songs_newest_first_without_repeats(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    player = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    first, second, third = ({"videoId": name, "title": name} for name in ("first", "second", "third"))
    assert player.recentTracks == []
    for track in (first, second, third, first):
        player.trackStarted.emit(track)
    assert [track["videoId"] for track in player.recentTracks] == ["third", "second"]
    for index in range(100):
        player.trackStarted.emit({"videoId": str(index)})
    assert len(player.recentTracks) == 50


def test_replay_plays_an_earlier_song_and_keeps_the_rest_of_the_queue(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    player = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    earlier = {"videoId": "earlier", "title": "Earlier"}
    player.replay(earlier)
    assert player.currentTrack["videoId"] == "earlier"
    player.playTracks([{"videoId": name, "title": name} for name in ("one", "two", "three")])
    player.replay(earlier)
    assert player.currentTrack["videoId"] == "earlier"
    assert [entry["track"]["videoId"] for entry in player.queue.remaining] == ["two", "three"]
    player.next()
    assert player.currentTrack["videoId"] == "two"
    player.close()



def test_expired_session_waits_for_renewal_and_resumes_the_same_song(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    asked = []
    player.reconnectNeeded.connect(asked.append)
    player.playTracks(TRACKS)
    worker.failed.emit(len(worker.requests), {"code": "SessionExpired", "message": "Your session needs reconnecting."})
    app.processEvents()
    # No skip through a queue that would fail the same way.
    assert asked == ["Your session needs reconnecting."] and player.currentTrack == TRACKS[0]
    # The session renews in the background, so the song shows no error meanwhile.
    assert player.message == ""
    count = len(worker.requests)
    player.resetSession()
    app.processEvents()
    assert len(worker.requests) == count + 1 and worker.requests[-1][1]["videoId"] == TRACKS[0]["videoId"]
    worker.succeeded.emit(len(worker.requests), {"kind": "remote", "source": "https://media.invalid/first", "videoId": TRACKS[0]["videoId"]})
    assert player.playing
    player.close()


def test_pausing_while_the_session_renews_keeps_playback_paused(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    player.playTracks(TRACKS)
    worker.failed.emit(len(worker.requests), {"code": "SessionExpired", "message": "Reconnect."})
    player.pause()
    count = len(worker.requests)
    player.resetSession()
    app.processEvents()
    assert len(worker.requests) == count and not player.playing
    player.close()



def test_a_burst_of_queue_edits_saves_once(tmp_path, monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    writes = []
    monkeypatch.setattr(playback_module, "atomic_write", lambda path, content: writes.append(content))
    player = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    player.playTracks(TRACKS, 0, "Playlist")
    player.save()
    player._saver.submit(lambda: None).result()
    writes.clear()
    for track in QUEUE[:5]:
        player.enqueue([track])
    player._saver.submit(lambda: None).result()
    assert not writes and player.queue_save.isActive()
    QTest.qWait(playback_module.QUEUE_SAVE_DELAY_MS + 200)
    player._saver.submit(lambda: None).result()
    assert len(writes) == 1 and QUEUE[4]["videoId"] in writes[0]
    player.close()
    app.processEvents()
