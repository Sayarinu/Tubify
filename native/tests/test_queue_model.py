from PySide6.QtCore import QCoreApplication
from PySide6.QtTest import QAbstractItemModelTester

from tubify.playback.playback import Playback
from tubify.playback.queue_model import QueueModel, summary_label
from test_playback import FakeAudio, FakeWorker

TRACKS = [{"videoId": "abcdefghij" + str(index), "title": "Song " + str(index), "duration": 120} for index in range(5)]


def watched(tmp_path):
    QCoreApplication.instance() or QCoreApplication([])
    player = Playback(tmp_path, FakeWorker(), audio_factory=FakeAudio)
    model = player.queueModel
    model.tester = QAbstractItemModelTester(model, QAbstractItemModelTester.FailureReportingMode.Fatal)
    events = []
    model.modelReset.connect(lambda: events.append("reset"))
    model.rowsInserted.connect(lambda parent, first, last: events.append(("insert", first, last)))
    model.rowsRemoved.connect(lambda parent, first, last: events.append(("remove", first, last)))
    model.dataChanged.connect(lambda first, last, roles: events.append(("change", first.row(), last.row())))
    return player, model, events


def shape(model):
    return [(model.data(model.index(row), QueueModel.ROW_TYPE), model.data(model.index(row), QueueModel.SECTION),
             model.row(row).get("title", "")) for row in range(model.rowCount())]


def test_rows_have_section_headings_and_follow_queue_edits_row_by_row(tmp_path):
    player, model, events = watched(tmp_path)
    assert model.rowCount() == 0
    player.playTracks(TRACKS, source_label="Album")
    # Nothing is built while no panel watches the queue.
    assert model.rowCount() == 0 and not events
    model.watch()
    assert model.current["title"] == "Song 0"
    assert shape(model) == [("sourceHeading", "source", ""), *[("", "source", "Song " + str(index)) for index in range(1, 5)]]
    assert set(model.roleNames().values()) == {b"modelData", b"rowType", b"key", b"section"}

    events.clear()
    player.enqueue([TRACKS[4]])
    # The manual heading and its song are inserted; the source rows stay as they were.
    assert events == [("insert", 0, 1)]
    assert shape(model)[:3] == [("manualHeading", "manual", ""), ("", "manual", "Song 4"), ("sourceHeading", "source", "")]
    assert model.lastManualKey() == player.queue.manual[-1]["key"]

    events.clear()
    removed = player.queue.remaining[1]["key"]
    player.removeKey(removed)
    assert events == [("remove", 4, 4)] and model.indexOfKey(removed) == -1

    events.clear()
    player.clearManualQueue()
    assert events == [("remove", 0, 1)] and model.lastManualKey() == ""
    model.release()
    player.close()


def test_empty_source_shows_notice_and_busy_keeps_the_manual_heading(tmp_path):
    player, model, events = watched(tmp_path)
    player.playTracks(TRACKS[:1])
    model.watch()
    assert shape(model) == [("sourceHeading", "source", ""), ("empty", "source", "")]
    model.manualBusy = True
    assert shape(model)[0] == ("manualHeading", "manual", "")
    model.manualBusy = False
    assert model.rowCount() == 2
    assert model.songKeyFrom(0, 1) == "" and model.row(99) == {}
    player.close()


def test_moves_and_watchers(tmp_path):
    player, model, events = watched(tmp_path)
    player.playTracks(TRACKS, source_label="Album")
    model.watch()
    model.watch()
    keys = [entry["key"] for entry in player.queue.remaining]
    assert model.songKeyFrom(0, 1) == keys[0] and model.songKeyFrom(model.rowCount() - 1, -1) == keys[-1]
    events.clear()
    player.moveToKey(keys[0], keys[1])
    # A move changes the rows it touched in place, without a reset.
    assert "reset" not in events and [model.row(model.indexOfKey(key))["key"] for key in keys[1::-1]] == keys[1::-1]
    assert model.indexOfKey(keys[1]) < model.indexOfKey(keys[0])
    model.release()
    assert model.rowCount() > 0
    model.release()
    # The last panel to close drops the rows; later queue changes cost nothing.
    assert model.rowCount() == 0 and model.current == {}
    events.clear()
    player.next()
    assert not events
    model.watch()
    assert model.current == next(entry for entry in player.entries if entry["current"])
    player.close()


def test_summary_counts_the_songs_after_the_current_one_and_their_length(tmp_path):
    player, model, events = watched(tmp_path)
    changes = []
    model.summaryChanged.connect(lambda: changes.append(model.summary))
    player.playTracks(TRACKS, source_label="Album")
    assert model.summary == "" and not changes
    model.watch()
    assert model.summary == "4 songs · 8 min"
    player.enqueue([{**TRACKS[0], "duration": "1:02:20"}])
    assert model.summary == "5 songs · 1 hr 10 min"
    player.clearManualQueue()
    player.playTracks(TRACKS[:1], source_label="Album")
    assert model.summary == ""
    model.release()
    assert changes == ["4 songs · 8 min", "5 songs · 1 hr 10 min", "4 songs · 8 min", ""]
    player.close()


def test_summary_label():
    assert summary_label(0, 600) == ""
    assert summary_label(1, 0) == "1 song"
    assert summary_label(1, 20) == "1 song · 1 min"
    assert summary_label(2, 7200) == "2 songs · 2 hr"
    assert summary_label(10000, 2_100_000) == "10,000 songs · 583 hr 20 min"
