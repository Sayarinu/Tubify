import time
import wave

import pytest
from PySide6.QtCore import QCoreApplication


def tone(path, seconds):
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(44100)
        handle.writeframes(b"\0\1\0\1" * int(44100 * seconds))
    return {"source": str(path), "headers": []}


@pytest.fixture
def audio():
    pytest.importorskip("mpv")
    from tubify.playback.audio import Audio

    app = QCoreApplication.instance() or QCoreApplication([])
    player = Audio(output="null")
    player.starts = []
    player.player.event_callback("start-file")(lambda event: player.starts.append(True))

    def pump(seconds, until=lambda: False):
        deadline = time.monotonic() + seconds
        while not until() and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
    player.pump = pump
    yield player
    player.close()


def test_libmpv_plays_the_preloaded_song_on_when_the_current_one_ends(tmp_path, audio):
    first, second = tone(tmp_path / "first.wav", 0.6), tone(tmp_path / "second.wav", 20)
    audio.load(first)
    audio.pump(5, lambda: audio.player.time_pos)
    audio.preload(second)
    audio.pump(10, lambda: audio.player.path == second["source"] and (audio.player.time_pos or 0) > 0.3)
    assert audio.player.path == second["source"] and len(audio.starts) == 2
    position = audio.player.time_pos
    audio.load(second)
    audio.pump(0.3)
    assert len(audio.starts) == 2 and audio.player.time_pos > position


def test_load_switches_to_the_preloaded_song_and_honours_a_start_position(tmp_path, audio):
    first, second, third = (tone(tmp_path / (name + ".wav"), 20) for name in ("first", "second", "third"))
    audio.load(first)
    audio.pump(5, lambda: audio.player.time_pos)
    audio.preload(second)
    audio.load(second)
    audio.pump(5, lambda: audio.player.path == second["source"] and audio.player.time_pos)
    assert audio.player.path == second["source"] and audio.player.time_pos < 5
    audio.preload(third)
    audio.load(third, 12, paused=True)
    audio.pump(5, lambda: audio.player.path == third["source"] and audio.player.time_pos)
    assert audio.player.time_pos > 11 and audio.player.pause
    audio.preload(first)
    audio.stop()
    audio.pump(1)
    assert audio.player.path is None and audio.player.playlist == []


def test_a_stream_needing_other_headers_is_not_preloaded(tmp_path, audio):
    audio.load({"source": "https://127.0.0.1:9/song", "headers": ["User-Agent: one"]})
    audio.preload({"source": "https://127.0.0.1:9/next", "headers": ["User-Agent: two"]})
    assert [entry["filename"] for entry in audio.player.playlist] == ["https://127.0.0.1:9/song"]


def test_a_preloaded_repeat_of_the_same_stream_still_starts_over(tmp_path, audio):
    song = tone(tmp_path / "song.wav", 20)
    audio.load(song)
    audio.pump(5, lambda: (audio.player.time_pos or 0) > 1)
    audio.preload(song)
    audio.load(song)
    audio.pump(5, lambda: len(audio.starts) == 2 and audio.player.time_pos is not None)
    assert len(audio.starts) == 2 and audio.player.time_pos < 1


def test_sound_filters_process_audio_and_leave_other_filters_intact(tmp_path, audio):
    from tubify.playback.sound import filter_graph

    audio.player.command("af", "add", "@other:lavfi=[volume=0.5]")
    audio.configureSound("auto", filter_graph([2, 0, -1, 0, 4], True))
    audio.load(tone(tmp_path / "equalized.wav", 5))
    audio.pump(4, lambda: (audio.player.time_pos or 0) > 0.2)
    assert (audio.player.time_pos or 0) > 0.2
    filters = {row["label"]: row["params"]["graph"] for row in audio.player.af}
    assert "dynaudnorm" in filters["tubify-sound"]
    assert filters["tubify-sound"].count("equalizer=") == 3
    audio.configureSound("auto", "")
    assert [row["label"] for row in audio.player.af] == ["other"]


def test_libmpv_repeats_and_clears_section(tmp_path, audio):
    audio.load(tone(tmp_path / "section.wav", 10))
    audio.pump(4, lambda: (audio.player.time_pos or 0) > 0.05)
    audio.setLoop(1.2, 2.6)
    audio.seek(1.2)
    positions = []
    audio.updated.connect(lambda data: positions.append(data["time-pos"]) if data.get("time-pos") is not None else None)
    audio.pump(3, lambda: any(a > b + 0.2 for a, b in zip(positions, positions[1:])))
    assert any(a > b + 0.2 for a, b in zip(positions, positions[1:]))
    audio.setLoop(-1, -1)
    audio.pump(5, lambda: (audio.player.time_pos or 0) > 3)
    assert audio.player.time_pos > 3


def test_real_local_crossfade_overlaps_audio_then_releases_previous_decoder(tmp_path):
    pytest.importorskip("mpv")
    from test_playback import FakeWorker
    from tubify.playback.audio import Audio
    from tubify.playback.playback import Playback

    app = QCoreApplication.instance() or QCoreApplication([])
    worker = FakeWorker()
    tracks = [{"videoId": "local:" + name, "duration": length} for name, length in (("a", 5), ("b", 10))]
    sources = [{**tone(tmp_path / f"{i}.wav", track["duration"]), "kind": "local", "videoId": track["videoId"]}
               for i, track in enumerate(tracks)]
    player = Playback(tmp_path, worker, audio_factory=lambda parent: Audio(parent, output="null"))
    try:
        player.crossfade = 2
        player.playTracks(tracks)
        worker.succeeded.emit(1, sources[0])
        previous = player.audio
        overlapped = False
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            app.processEvents()
            if len(worker.requests) == 2 and not player.playing:
                worker.succeeded.emit(2, sources[1])
            if player._outgoing and (player.audio.player.time_pos or 0) > 0.2 and previous.player.time_pos:
                overlapped |= 0 < previous.player.volume < 70 and 0 < player.audio.player.volume < 70
            if player.audio is not previous and player._outgoing is None:
                break
            time.sleep(0.01)
        assert overlapped and player.playing and player.currentTrack == tracks[1]
        assert player.audio.player.volume == 70 and not player._fade_timer.isActive()
    finally:
        player.close()
