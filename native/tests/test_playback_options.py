import pytest
from PySide6.QtCore import QCoreApplication

from tubify.playback.playback import Playback
from tubify.playback.playback_options import PlaybackOptions
from test_playback import FakeAudio


def track(identifier, rating=None):
    return {"videoId": identifier, "title": identifier, "duration": 100, "rating": rating}


def player_at(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    return Playback(tmp_path, None, fixture={"shelves": [{"items": [track("current")]}]})


@pytest.mark.parametrize("preset", PlaybackOptions.PRESETS)
def test_sleep_timer_pauses_at_deadline_and_never_resumes(tmp_path, preset):
    player = player_at(tmp_path)
    now = [1000.]
    options = PlaybackOptions(tmp_path / "settings.ini", player, clock=lambda: now[0])
    assert not options.timer.isActive() and not options.sleepRemaining
    options.startSleep(preset)
    assert options.sleepRemaining == preset * 60 and player.playing
    now[0] += preset * 60 - 0.2
    options.tick()
    assert options.sleepRemaining == 1 and player.playing
    now[0] += 0.3
    options.tick()
    assert options.sleepRemaining == 0 and not player.playing
    assert "Playback paused" in options.sleepStatus and not options.timer.isActive()
    options.tick()
    assert not player.playing
    options.close()
    player.close()


def test_timer_cancel_replace_invalid_preset_and_restart(tmp_path):
    player = player_at(tmp_path)
    now = [0.]
    path = tmp_path / "settings.ini"
    options = PlaybackOptions(path, player, clock=lambda: now[0])
    options.startSleep(5)
    options.startSleep(10)
    options.startSleep(7)
    assert options.sleepRemaining == 600
    options.cancelSleep()
    now[0] = 1000
    options.tick()
    assert player.playing and not options.sleepRemaining and not options.timer.isActive()
    options.startSleep(5)
    restored = PlaybackOptions(path, player)
    assert not restored.timer.isActive() and not restored.sleepRemaining
    options.close()
    restored.close()
    player.close()


def test_preferences_default_off_and_volume_mapping_preserves_slider_value(tmp_path):
    player = player_at(tmp_path)
    player.audio = FakeAudio()
    options = PlaybackOptions(tmp_path / "settings.ini", player)
    assert not options.nonlinearVolume and not options.skipDisliked
    player.setVolume(50)
    assert player.audio.level == 50
    options.setNonlinearVolume(True)
    assert player._volume == 50 and player.audio.level == 25
    for value in (0, 1, 20, 50, 100):
        player.setVolume(value)
        assert player.audio.level == value * value / 100
    options.setNonlinearVolume(False)
    assert player.audio.level == 100
    options.setSkipDisliked(True)
    restored = PlaybackOptions(tmp_path / "settings.ini", player)
    assert restored.skipDisliked and not restored.nonlinearVolume
    options.close()
    restored.close()
    player.close()


@pytest.mark.parametrize("repeat", ["off", "all", "one"])
def test_skip_disliked_forward_transitions_manual_source_and_safe_exhaustion(tmp_path, repeat):
    player = player_at(tmp_path)
    player.playTracks([track("a"), track("b", "DISLIKE"), track("c")])
    player.setRepeat(repeat)
    player.enqueue([track("manual", "DISLIKE")])
    player.setSkipDisliked(True)
    assert player.currentTrack["videoId"] == "a" and player.playing
    player.next()
    assert player.currentTrack["videoId"] == "c" and player.playing
    assert not player.queue.manual
    player.playTracks([track("a", "DISLIKE"), track("b", "DISLIKE")])
    player._advance(automatic=True)
    assert not player.playing and player.stopped and "No eligible" in player.message
    assert len(player.queue.history) <= 4
    player.close()


def test_skip_disabled_previous_and_paused_restore_keep_existing_behavior(tmp_path):
    player = player_at(tmp_path)
    player.playTracks([track("a", "DISLIKE"), track("b", "DISLIKE")])
    player.next()
    assert player.currentTrack["videoId"] == "b" and player.playing
    player.setSkipDisliked(True)
    player.previous()
    assert player.currentTrack["videoId"] == "a"
    player.pause()
    player._restore_current()
    assert player.currentTrack["videoId"] == "a" and not player.playing
    player.close()


def test_disliked_filter_applies_to_autoplay_and_failed_song_transitions(tmp_path):
    player = player_at(tmp_path)
    player.setSkipDisliked(True)
    player.playTracks([track("bad"), track("disliked", "DISLIKE"), track("good")])
    player._skip_failed()
    assert player.currentTrack["videoId"] == "good"
    player._radio_request = 17
    player._radio_result(17, {"items": [track("disliked-radio", "DISLIKE"), track("radio")]})
    assert player.currentTrack["videoId"] == "radio"
    assert all(entry["track"]["videoId"] != "disliked-radio" for entry in player.queue.source)
    player._radio_request = 18
    player._radio_result(18, {"items": [track("disliked-radio", "DISLIKE")]})
    assert not player.playing and player.stopped
    player.close()


def test_sleep_expiry_wins_over_pending_autoplay_and_failure_callbacks(tmp_path):
    player = player_at(tmp_path)
    now = [0.]
    options = PlaybackOptions(tmp_path / "settings.ini", player, clock=lambda: now[0])
    options.startSleep(5)
    player._radio_request, player._busy = 17, True
    now[0] = 301
    options.tick()
    player._radio_result(17, {"items": [track("late-radio")]})
    assert not player.playing and player._want_paused
    player.playTracks([track("failed"), track("next")])
    options.startSleep(5)
    now[0] += 301
    options.tick()
    player._skip_failed()
    assert player.currentTrack["videoId"] == "failed" and not player.playing
    options.close()
    player.close()


@pytest.mark.parametrize("paused", [False, True])
def test_remove_current_skips_disliked_and_preserves_pause_intent(tmp_path, paused):
    player = player_at(tmp_path)
    player.playTracks([track("a"), track("b", "DISLIKE"), track("c")])
    player.setSkipDisliked(True)
    if paused:
        player.pause()
    player.removeKey(player.queue.current["key"])
    assert player.currentTrack["videoId"] == "c"
    assert player.playing is not paused
    player.close()


def test_speaker_fill_defaults_off_persists_and_reaches_existing_or_later_audio(tmp_path):
    from test_playback import FakeWorker, TRACKS
    app = QCoreApplication.instance() or QCoreApplication([])
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    options = PlaybackOptions(tmp_path / "settings.ini", player)
    assert not options.speakerFill and player.audio is None
    options.setSpeakerFill(True)
    player.playTracks(TRACKS[:1])
    worker.succeeded.emit(1, {"kind": "local", "source": "/fixture/track.wav"})
    assert player.audio.speaker_fill
    player.audio.optionsChanged.emit({"available": True, "active": True})
    assert player.audioOptions["active"]
    restored = PlaybackOptions(tmp_path / "settings.ini", player)
    assert restored.speakerFill
    restored.setSpeakerFill(False)
    assert not player.audio.speaker_fill
    options.close()
    restored.close()
    player.close()


def test_sound_profiles_restore_volume_eq_and_pause_on_output_loss(tmp_path):
    from tubify.shell import ShellController

    player = player_at(tmp_path)
    shell = ShellController(tmp_path / "settings.ini")
    options = PlaybackOptions(tmp_path / "settings.ini", player)
    sound = options.sound
    sound.bindVolume(shell)
    assert not sound.profiles and not sound.pauseOnDisconnect and not sound.normalized
    assert sound.gains == [0] * 5
    default = {"name": "auto", "description": "Default"}
    headphones = {"name": "fixture", "description": "USB headphones"}
    sound.devicesChanged.emit([default, headphones])
    sound.setProfiles(True)
    shell.setVolume(31)
    sound.selectOutput(1)
    shell.setVolume(22)
    sound.selectPreset(1)
    sound.setGain(2, -1)
    sound.setGain(4, 90)
    sound.normalize(True)
    sound.setPauseOnDisconnect(True)
    sound.devicesChanged.emit([default])
    assert not player.playing and sound.device == 0 and shell.volume == 31
    assert sound.gains == [0] * 5 and not sound.normalized
    sound.devicesChanged.emit([default, headphones])
    sound.selectOutput(1)
    assert not player.playing and shell.volume == 22
    assert sound.gains == [5, 3, -1, 0, 0] and sound.normalized and sound.preset == -1
    restored = PlaybackOptions(tmp_path / "settings.ini", player)
    assert restored.sound.profiles and restored.sound.normalized
    assert restored.sound.gains == sound.gains and restored.sound.pauseOnDisconnect
    restored.close()
    options.close()
    player.close()


def test_section_loop_rejects_reverse_markers_and_resets_on_track_change(tmp_path):
    player = player_at(tmp_path)
    player.playTracks([track("first"), track("second")])
    player.seek(12)
    player.markLoopStart()
    player.seek(10)
    player.markLoopEnd()
    assert player.loopStart == 12 and player.loopEnd == -1
    player.seek(15)
    player.markLoopEnd()
    assert player.loopEnd == 15 and player.position == 12
    player.next()
    assert player.loopStart == player.loopEnd == -1
    player.close()


def test_crossfade_only_opens_another_decoder_for_eligible_overlap(tmp_path):
    from test_playback import FakeWorker, TRACKS

    app = QCoreApplication.instance() or QCoreApplication([])
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    options = PlaybackOptions(tmp_path / "settings.ini", player)
    source = {"kind": "remote", "videoId": TRACKS[1]["videoId"], "source": "https://fixture.invalid/media", "expires": 9999999999}
    player.playTracks(TRACKS)
    worker.succeeded.emit(1, {"kind": "local", "source": "/fixture/current.wav"})
    worker.succeeded.emit(2, source)
    first = player.audio
    first.updated.emit({"time-pos": 118})
    assert player.audio == first and not player._fade_timer
    options.setCrossfade(4)
    player.setRepeat("one")
    player.seek(110)
    first.updated.emit({"time-pos": 117})
    assert player.audio == first and not player._fade_timer
    player.setRepeat("off")
    player.seek(110)
    first.updated.emit({"time-pos": 117})
    app.processEvents()
    assert player.audio != first and player.audio.level == 0
    assert player.currentTrack == TRACKS[1] and first.preloads[-1] is None
    first.ended.emit(False)
    player.setVolume(0)
    assert first.level == player.audio.level == 0
    player.pause()
    assert player.audio.paused and not player._fade_timer.isActive()
    assert player.currentTrack == TRACKS[1] and player._outgoing is None
    assert PlaybackOptions(tmp_path / "settings.ini", player).crossfade == 4
    options.close()
    player.close()


def test_next_at_queue_end_stops_both_decoders_during_overlap(tmp_path):
    from test_playback import FakeWorker, TRACKS

    class Audio(FakeAudio):
        closed = False

        def close(self):
            self.closed = True

    app = QCoreApplication.instance() or QCoreApplication([])
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=Audio)
    try:
        player.crossfade = 4
        player.setAutoplay(False)
        player.playTracks(TRACKS)
        worker.succeeded.emit(1, {"kind": "local", "source": "/fixture/current.wav"})
        worker.succeeded.emit(2, {"kind": "remote", "videoId": TRACKS[1]["videoId"],
                                  "source": "https://fixture.invalid/media", "expires": 9999999999})
        first = player.audio
        first.updated.emit({"time-pos": 117})
        app.processEvents()
        assert player.audio is not first
        player.next()
        assert first.closed and player.audio.paused and not player.playing
    finally:
        player.close()


def test_loop_progress_stays_within_markers_during_decoder_preroll(tmp_path):
    from test_playback import FakeWorker, TRACKS

    class Audio(FakeAudio):
        def setLoop(self, start, end):
            pass

    app = QCoreApplication.instance() or QCoreApplication([])
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=Audio)
    try:
        player.playTracks(TRACKS)
        worker.succeeded.emit(1, {"kind": "local", "source": "/fixture/current.wav"})
        player.seek(1.5)
        player.markLoopStart()
        player.seek(2.5)
        player.markLoopEnd()
        player.audio.updated.emit({"time-pos": 1.1})
        assert player.position == 1.5
        player.seek(5)
        assert player.loopEnd == -1 and player.position == 5
    finally:
        player.close()
