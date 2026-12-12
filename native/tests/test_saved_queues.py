import sqlite3

from PySide6.QtCore import QCoreApplication

from test_playback import TRACKS, FakeAudio, FakeWorker
from tubify.playback.playback import Playback
from tubify.playback.saved_queues import LIMIT


def test_named_queue_resumes_paused_with_position_history_and_manual_order(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    player = Playback(tmp_path, None, fixture={})
    assert not player.savedQueues() and not list(tmp_path.iterdir())
    player.playTracks(TRACKS, source_label="Favorites")
    player.next()
    player.enqueue([{"videoId": "manual", "source": "signed-example", "libraryTokens": {"add": "private-example"}}])
    player.setContext({"playlistId": "PLtest"})
    player.setRepeat("all")
    player.seek(42)
    assert not player.saveQueue("  Morning  ")
    assert player.saveQueue("morning")
    player.close()
    path = tmp_path / "saved-queues.sqlite3"
    assert b"signed-example" not in path.read_bytes() and b"private-example" not in path.read_bytes()
    worker = FakeWorker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    try:
        player.play(TRACKS[0])
        assert player.savedQueues() == ["Morning"]
        assert not player.restoreQueue("Morning")
        assert player.currentTrack == TRACKS[1] and player.position == 42
        assert player.queue.source_label == "Favorites" and player.queue.repeat == "all"
        assert player.current_context() == {"playlistId": "PLtest"}
        assert player.queue.history[0]["track"] == TRACKS[0]
        assert player.upcomingTrack["videoId"] == "manual"
        worker.succeeded.emit(len(worker.requests), {"kind": "local", "source": "/fixture/track.wav"})
        assert player.audio.loads[-1][1:] == (42, True)
        assert not player.removeSavedQueue("Morning") and not player.savedQueues()
    finally:
        player.close()


def test_saved_queue_limits_and_corruption_do_not_replace_active_queue(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    player = Playback(tmp_path, None, fixture={})
    try:
        assert player.saveQueue("empty")
        player.play(TRACKS[0])
        assert player.saveQueue(" ")
        for index in range(LIMIT):
            assert not player.saveQueue(str(index))
        assert player.saveQueue("extra") and len(player.savedQueues()) == LIMIT
        with sqlite3.connect(tmp_path / "saved-queues.sqlite3") as db:
            db.execute("UPDATE queues SET body='{}'")
        db.close()
        assert player.restoreQueue("0") and player.currentTrack == TRACKS[0] and player.playing
        player.forgetQueue()
        assert player.savedQueues() == []
    finally:
        player.close()


def test_manual_move_after_repeat_all_still_restores(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    player = Playback(tmp_path, None, fixture={})
    try:
        player.playTracks(TRACKS)
        player.setRepeat("all")
        player.next()
        player.next()
        player.moveToManual(player.queue.remaining[0]["key"])
        assert not player.saveQueue("cycle")
        assert not player.restoreQueue("cycle")
        assert player.manualCount == 1 and player.upcomingTrack == TRACKS[1]
    finally:
        player.close()
