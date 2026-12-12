from types import SimpleNamespace

from PySide6.QtCore import QCoreApplication, QObject, Signal

from tubify.playback.listening import Listening


class Player(QObject):
    trackStarted = Signal(dict)
    positionChanged = Signal()
    seekStarted = Signal(float)
    currentTrack = {"videoId": "abcdefghijk"}
    playing, duration, position = True, 180, 0


class Worker(QObject):
    failed = Signal(int, dict)
    succeeded = Signal(int, dict)

    def __init__(self):
        super().__init__()
        self.requests, self.cancelled = [], []

    def request(self, operation, payload):
        self.requests.append((operation, payload))
        return len(self.requests)

    def cancelQueued(self, identifier):
        self.cancelled.append(identifier)


class Account(QObject):
    sessionChanged = Signal()
    connected, busy = True, False


def test_history_records_after_progress_once_and_does_not_queue_while_disconnected(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    account, player, worker = Account(), Player(), Worker()
    account.worker = worker
    listening = Listening(account, player, tmp_path / "cache.sqlite3")
    player.position = 2
    player.positionChanged.emit()
    assert not worker.requests
    player.position = 5
    player.positionChanged.emit()
    player.positionChanged.emit()
    assert len(worker.requests) == 1 and worker.requests[0][0] == "account_history"
    account.sessionChanged.emit()
    assert worker.cancelled == [1]
    player.trackStarted.emit(player.currentTrack)
    account.connected = False
    player.positionChanged.emit()
    account.connected, account.busy = True, True
    player.positionChanged.emit()
    assert len(worker.requests) == 1


def test_history_can_go_through_another_worker(tmp_path):
    QCoreApplication.instance() or QCoreApplication([])
    account, player, history = Account(), Player(), Worker()
    account.worker = Worker()
    listening = Listening(account, player, tmp_path / "cache.sqlite3", history_worker=history)
    player.position = 5
    player.positionChanged.emit()
    assert [operation for operation, _ in history.requests] == ["account_history"] and not account.worker.requests


def test_recaps_use_local_calendar_and_compact_metadata(tmp_path):
    from datetime import date
    from tubify.playback.recaps import Recaps
    day = date(2025, 12, 31)
    path = tmp_path / "plays.sqlite3"
    recaps = Recaps(path, lambda: day)
    assert recaps.report(False, False)["plays"] == 0 and not path.exists()
    song = {"videoId": "abcdefghijk", "title": "Morning", "artist": "Low", "source": "discard-me"}
    recaps.record(song, 111)
    day = date(2026, 1, 1)
    for _ in range(2):
        recaps.record(song, 111)
    recaps.record({**song, "videoId": "local:" + "a" * 20, "title": "Blue"}, 123)
    assert recaps.report(False, True)["plays"] == recaps.report(True, True)["plays"] == 1
    day = date(2026, 2, 1)
    assert recaps.report(False, False)["plays"] == 0
    year = recaps.report(True, False)
    assert year["plays"] == 3 and year["tracks"] == 2
    assert year["songs"][0] == {"title": "Morning", "artist": "Low", "count": 2}
    assert year["artists"] == [{"name": "Low", "count": 3}]
    recaps.close()
    assert b"discard-me" not in path.read_bytes()
    assert recaps.report(False, True)["plays"] == 3
    recaps.clear()
    assert recaps.report(True, False)["plays"] == 0
    recaps.close()


def test_statistics_opt_in_and_private_mode_suspends_local_and_remote_updates(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    account, player = Account(), Player()
    account.worker = Worker()
    player.changed = SimpleNamespace(emit=lambda: None)
    state = Listening(account, player, tmp_path / "cache", settings_path=tmp_path / "settings.ini")
    assert not state.collecting and not state.privateMode and not state.recaps.path.exists()
    state.setCollecting(True)
    player.position = 90
    player.positionChanged.emit()
    assert not state.recaps.path.exists()
    for i in range(10):
        player.position += 1
        player.positionChanged.emit()
    assert state.recap(False, False)["plays"] == 1
    state.setPrivate(True)
    assert account.worker.cancelled == [1]
    player.trackStarted.emit(player.currentTrack)
    for i in range(10):
        player.position += 1
        player.positionChanged.emit()
    assert len(account.worker.requests) == 1
    assert state.recap(False, False)["plays"] == 1
    state.clearStats()
    assert state.recap(False, False)["plays"] == 0
    state.recaps.close()


def test_smart_playlists_use_first_and_last_play_across_months(tmp_path):
    from datetime import date
    from tubify.playback.recaps import Recaps
    day = date(2025, 12, 15)
    recaps = Recaps(tmp_path / "plays.sqlite3", lambda: day)
    old = {"videoId": "abcdefghijk", "title": "Old"}
    repeat = {"videoId": "lmnopqrstuv", "title": "Repeat"}
    recaps.record(old, 90)
    recaps.record(repeat, 120)
    day = date(2026, 1, 14)
    recaps.record(repeat, 120)
    recaps.record({"videoId": "local:" + "a" * 20, "title": "New"}, 100)
    assert [t["title"] for t in recaps.mix("favorites")] == ["Repeat"]
    assert [t["title"] for t in recaps.mix("forgotten")] == ["Old"]
    assert [t["title"] for t in recaps.mix("discoveries")] == ["New"]
    assert recaps.mix("discoveries")[0]["local"]
    recaps.close()


def test_empty_playlist_preserves_queue_and_playable_mix_replaces_it(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    account, player = Account(), Player()
    account.worker = None
    queues = []
    player.playTracks = lambda tracks, source_label: queues.append((tracks, source_label))
    state = Listening(account, player, tmp_path / "cache", settings_path=tmp_path / "settings.ini")
    assert not state.playMix("discoveries") and not queues
    for i in range(80):
        state.recaps.record({"videoId": f"{i:011}", "title": str(i)}, 20)
    assert not state.playMix("smart") and not queues
    assert state.playMix("discoveries")
    assert len(queues[0][0]) == 50 and queues[0][1] == "Discoveries"
    assert queues[0][0][0]["videoId"] == "00000000000"
    state.recaps.close()


def test_smart_downloads_require_collection_rotate_once_daily_and_skip_private_plays(tmp_path):
    from datetime import date
    app = QCoreApplication.instance() or QCoreApplication([])
    account, player = Account(), Player()
    account.worker = None
    player.changed = SimpleNamespace(emit=lambda: None)
    state = Listening(account, player, tmp_path / "cache", settings_path=tmp_path / "settings.ini")
    day = date(2026, 1, 1)
    state.recaps.today = lambda: day
    requests = []
    state.smartRequested.connect(lambda tracks, budget: requests.append(([t["videoId"] for t in tracks], budget)))
    state.setSmart(True)
    assert not state.smart and not requests
    state.setCollecting(True)
    state.recaps.record({"videoId": "local:" + "a" * 20}, 180)
    for i in range(12):
        state.recaps.record({"videoId": f"{i:011}"}, 180)
    state.setSmart(True)
    assert len(requests) == 1 and requests[0][1] == 64 * 1024**2
    assert len(requests[0][0]) == 8 and all(len(key) == 11 for key in requests[0][0])

    def play():
        player.currentTrack = {"videoId": "00000000000"}
        player.trackStarted.emit(player.currentTrack)
        for _ in range(6):
            player.position += 1
            player.positionChanged.emit()

    play()
    assert len(requests) == 1
    day = date(2026, 1, 2)
    state.setPrivate(True)
    play()
    assert len(requests) == 1
    state.setPrivate(False)
    play()
    assert len(requests) == 2 and len(set(requests[0][0]) & set(requests[1][0])) == 7
    state.setBudget(128)
    assert len(requests[-1][0]) == 12 and requests[-1][1] == 128 * 1024**2
    day = date(2026, 2, 3)
    state.setBudget(64)
    assert requests[-1] == ([], 64 * 1024**2)
    state.setCollecting(False)
    assert requests[-1] == ([], 0) and not state.smart
    state.recaps.close()


def test_seeking_and_refreshing_a_stalled_source_do_not_add_plays(tmp_path):
    from test_playback import Playback, FakeWorker, FakeAudio, TRACKS
    app = QCoreApplication.instance() or QCoreApplication([])
    account, worker = Account(), FakeWorker()
    account.worker = Worker()
    player = Playback(tmp_path, worker, audio_factory=FakeAudio)
    state = Listening(account, player, tmp_path / "cache", settings_path=tmp_path / "settings.ini")
    try:
        state.setCollecting(True)
        player.playTracks(TRACKS[:1])
        worker.succeeded.emit(1, {"kind": "remote", "source": "https://media.invalid/first"})
        for i in range(1, 7):
            player.seek(i)
        assert state.recap(False, False)["plays"] == 0 and not account.worker.requests
        for i in range(7, 13):
            player.audio.updated.emit({"time-pos": float(i)})
        assert state.recap(False, False)["plays"] == len(account.worker.requests) == 1
        player._last_progress -= 999
        player._check_stall()
        worker.succeeded.emit(len(worker.requests), {"kind": "remote", "source": "https://media.invalid/retry"})
        for i in range(13, 19):
            player.audio.updated.emit({"time-pos": float(i)})
        assert state.recap(False, False)["plays"] == len(account.worker.requests) == 1
    finally:
        state.recaps.close()
        player.close()
