from PySide6.QtCore import QCoreApplication

from test_playback import FakeAudio, FakeWorker, TRACKS
from tubify.playback.playback import Playback


def test_autoplay_blocks_persist_and_filter_collaborations_but_allow_explicit_play(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    artist = {"kind": "artist", "title": "The Band", "id": "UCband"}
    song = {**TRACKS[1], "artists": [{"id": "UCother"}, {"id": "UCband"}]}
    player = Playback(tmp_path, None, fixture={})
    player.toggleAutoplayBlock(artist, True)
    player.toggleAutoplayBlock(TRACKS[0], False)
    player.close()
    radio = FakeWorker()
    player = Playback(tmp_path, None, radio, fixture={})
    try:
        player.play({"videoId": "seed"})
        player.next()
        radio.succeeded.emit(1, {"items": [song, TRACKS[0], {"videoId": "allowed"}]})
        assert player.currentTrack["videoId"] == "allowed"
        player.play(song)
        assert player.currentTrack == song and player.playing
        player.toggleAutoplayBlock(artist, True)
        player.next()
        radio.succeeded.emit(2, {"items": [TRACKS[0], {"videoId": "band", "artists": [{"id": "UCband"}]}]})
        assert player.currentTrack["videoId"] == "band"
        player.forgetQueue()
        assert not player.autoplayBlocked(TRACKS[0], False)
        assert not (tmp_path / "autoplay-blocks.json").exists()
    finally:
        player.close()


def test_block_removes_prefetched_autoplay_but_preserves_manual_additions(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker, radio = FakeWorker(), FakeWorker()
    player = Playback(tmp_path, worker, radio, audio_factory=FakeAudio)
    try:
        player.play(TRACKS[0])
        worker.succeeded.emit(1, {"kind": "local", "source": "/fixture/track.wav"})
        radio.succeeded.emit(1, {"items": [TRACKS[1]]})
        player.enqueue([TRACKS[1]])
        assert len(player.entries) == 3
        player.toggleAutoplayBlock(TRACKS[1], False)
        assert len(player.entries) == 2 and player.queue.manual[0]["track"] == TRACKS[1]
        assert player.currentTrack == TRACKS[0]
    finally:
        player.close()


def test_previous_does_not_put_blocked_radio_song_back_in_autoplay(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    radio = FakeWorker()
    player = Playback(tmp_path, None, radio, fixture={})
    try:
        player.play(TRACKS[0])
        player.next()
        radio.succeeded.emit(1, {"items": [TRACKS[1], {"videoId": "allowed"}]})
        player.toggleAutoplayBlock(TRACKS[1], False)
        player.previous()
        assert player.currentTrack == TRACKS[0]
        player._advance(automatic=True)
        assert player.currentTrack["videoId"] == "allowed"
    finally:
        player.close()


def test_artist_block_from_local_statistics_matches_full_radio_metadata(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    radio = FakeWorker()
    player = Playback(tmp_path, None, radio, fixture={})
    try:
        player.toggleAutoplayBlock({"artist": "The Band"}, True)
        player.play(TRACKS[0])
        player.next()
        song = {**TRACKS[1], "artists": [{"id": "UCband", "name": "THE BAND"}]}
        radio.succeeded.emit(1, {"items": [song, {"videoId": "allowed"}]})
        assert player.currentTrack["videoId"] == "allowed"
        assert player.autoplayBlocked(song, True)
        player.toggleAutoplayBlock(song, True)
        assert not player.autoplayBlocked({"artist": "The Band"}, True)
    finally:
        player.close()
