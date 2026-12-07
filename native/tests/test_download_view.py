from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer
import sys

from tubify.downloads.download_view import DownloadView
from tubify.downloads.downloads import DownloadStore

from test_downloads import IDS, body, write_wave


def test_download_control_and_progress_workers_finish_local_jobs_without_auth(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    store = DownloadStore(tmp_path)
    identifier = store.schedule(body("PLfixture", [IDS[0], IDS[0]]))
    folder = store.root / "audio"
    folder.mkdir()
    audio = folder / (IDS[0] + ".wav")
    write_wave(audio)
    store.media.publish(IDS[0], audio)
    store.close()
    view = DownloadView(tmp_path)
    loop = QEventLoop()
    progress = []
    view.transfer.progress.connect(lambda request, value: progress.append(value))

    def changed():
        # Its songs are already here, so it is complete before the transfer saves its cover.
        if view.collections and view.collections[0]["state"] == "complete" and progress and not view._active:
            loop.quit()

    view.changed.connect(changed)
    view.setAccountAvailable(True)
    QTimer.singleShot(15000, loop.quit)
    loop.exec()
    assert view.collections and view.collections[0]["state"] == "complete", view.message
    assert view.collections[0]["ready"] == 2 and progress
    assert audio.is_file()
    view.changed.disconnect(changed)
    view.changed.connect(lambda: loop.quit() if not view.collections else None)
    view.remove(identifier)
    QTimer.singleShot(10000, loop.quit)
    loop.exec()
    view.close()
    assert not view.collections and not audio.exists()


def test_local_collection_lookup_finishes_while_online_planning_is_blocked(tmp_path, monkeypatch):
    from tubify.downloads import download_view
    from tubify.jobs import Worker

    app = QCoreApplication.instance() or QCoreApplication([])
    store = DownloadStore(tmp_path)
    store.schedule(body("PLfixture", [IDS[0]]))
    store.close()
    marker = tmp_path / "planning-started"
    release = tmp_path / "release-planning"
    script = tmp_path / "provider.py"
    script.write_text('''import json,sys,time
from pathlib import Path
from tubify.account.auth import AuthService
from tubify.worker import handle
service=AuthService()
resources={}
for line in sys.stdin:
 request=json.loads(line)
 if request['operation']=='downloads_schedule':
  root=Path(request['payload']['data_dir']); (root/'planning-started').touch()
  while not (root/'release-planning').exists(): time.sleep(.01)
  result={}
 else: result=handle(service,request,resources)
 print(json.dumps({'id':request['id'],'ok':True,'result':result}),flush=True)
''')
    def worker_factory(*args, **kwargs):
        worker = Worker(*args, **kwargs)
        worker.process.setProgram(sys.executable)
        worker.process.setArguments([str(script)])
        return worker
    monkeypatch.setattr(download_view, "Worker", worker_factory)
    view = DownloadView(tmp_path)
    loop = QEventLoop()
    results = []
    view.collectionFound.connect(lambda request, result: (results.append(result), loop.quit()))
    requested = []
    def lookup():
        if marker.exists() and not requested:
            requested.append(view.lookup("playlist", "PLfixture"))
    poll = QTimer()
    poll.setInterval(10)
    poll.timeout.connect(lookup)
    poll.start()
    view.download({"kind": "playlist", "id": "PLslow"})
    QTimer.singleShot(5000, loop.quit)
    loop.exec()
    poll.stop()
    still_planning = bool(view._planning)
    release.touch()
    view.close()
    assert results and results[0]["items"] and still_planning


def test_refresh_if_stale_requests_status_only_when_stale(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    view = DownloadView(tmp_path, fixture=True)
    sent = []
    view._send = lambda operation, payload=None, authoritative=False: sent.append(operation)
    view.refreshIfStale()
    assert sent == ["status"]
    view._pending[7] = "status"
    view._result(7, {"collections": []})
    view.refreshIfStale()
    assert sent == ["status"]
    view.refresh()
    assert sent == ["status", "status"]
    view.setAccountAvailable(False)
    view.refreshIfStale()
    assert sent == ["status"] * 3
    view._pending[8] = "status"
    view._result(8, {"collections": []})
    view._pending[9] = "status"
    view._failed(9, {"message": "Failed"})
    view.refreshIfStale()
    assert sent == ["status"] * 4


def test_queued_collections_finish_in_one_transfer_process(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    store = DownloadStore(tmp_path)
    folder = store.root / "audio"
    folder.mkdir()
    for video_id in IDS[:2]:
        audio = folder / (video_id + ".wav")
        write_wave(audio)
        store.media.publish(video_id, audio)
    store.schedule(body("PLfirst", IDS[:1]))
    store.schedule(body("PLsecond", IDS[1:2]))
    store.close()
    view = DownloadView(tmp_path)
    loop = QEventLoop()
    processes, requests = set(), []
    view.transfer.process.started.connect(lambda: processes.add(view.transfer.process.processId()))
    original = view.transfer.request
    view.transfer.request = lambda operation, payload=None: (requests.append(operation), original(operation, payload))[1]

    def changed():
        if len(view.collections) == 2 and all(entry["state"] == "complete" for entry in view.collections) and not view._active:
            loop.quit()

    view.changed.connect(changed)
    view.setAccountAvailable(True)
    QTimer.singleShot(15000, loop.quit)
    loop.exec()
    view.close()
    assert [entry["state"] for entry in view.collections] == ["complete", "complete"], view.message
    assert requests == ["downloads_run"] and len(processes) == 1


def test_download_all_sends_every_playlist_in_one_planning_request(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    view = DownloadView(tmp_path)
    sent, refreshed = [], []
    view.planner.request = lambda operation, payload: sent.append((operation, payload)) or 41
    view.refresh = lambda: refreshed.append(True)
    view.downloadAll([{"id": "PLone", "title": "One", "owner": "Private"}, {"title": "No id"}, {"id": "PLtwo"}])
    assert [operation for operation, _ in sent] == ["downloads_schedule_all"]
    assert [media["id"] for media in sent[0][1]["playlists"]] == ["PLone", "PLtwo"] and "owner" not in sent[0][1]["playlists"][0]
    view._planned_one(41, {"scheduled": 1, "failed": 0})
    assert refreshed
    view._scheduled(41, {"scheduled": 1, "failed": 1})
    assert view._notice == "1 playlist could not be prepared. Download it from its menu to retry."
    view.close()


def test_song_progress_only_announces_progress_and_lookups_need_no_map_copies(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    view = DownloadView(tmp_path, fixture=True)
    emitted = []
    for name in ("changed", "statesChanged", "progressChanged", "artworkChanged", "storageChanged"):
        getattr(view, name).connect(lambda name=name: emitted.append(name))
    view._transfer_request = 5
    view._progress(5, {"videoId": IDS[0], "fraction": 0.25})
    view._progress(5, {"videoId": IDS[0], "fraction": 0.5})
    assert emitted == ["progressChanged", "statesChanged", "progressChanged"]
    assert view.songProgress(IDS[0]) == 0.5 and view.songState(IDS[0]) == "downloading"
    key = view.collections[0]["key"]
    assert view.collectionEntry(key)["state"] == "complete" and view.collectionEntry("playlist:missing") == {}
    assert view.known(*key.split(":", 1)) and not view.known("playlist", "missing")
    emitted.clear()
    status = {"collections": view.collections, "songs": view.songs, "trackStates": view.trackStates, "trackProgress": view.trackProgress, "artwork": {}, "bytes": 1, "freeBytes": 2, "videoBytes": 3}
    view._pending[9] = "status"
    view._result(9, status)
    # Only storage moved, so lists, rows and covers are left alone.
    assert emitted == ["storageChanged"]
    # Music videos are reported apart from the songs kept in Tubify.
    assert (view.usedBytes, view.videoBytes, view.freeBytes) == (1, 3, 2)
    view.close()


def test_downloads_page_filters_sorts_remembers_order_and_plays_songs_once(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    settings = tmp_path / "settings.ini"
    view = DownloadView(tmp_path, fixture=True, settings_path=settings)
    rows = lambda model: [model.data(model.index(row), model.ROW) for row in range(model.rowCount())]
    assert view.filter == "Playlists" and view.orders == ["Recently added", "A to Z", "Z to A"]
    assert {entry["kind"] for entry in rows(view.collectionsModel)} == {"playlist"}
    view.sort("Z to A")
    titles = [entry["title"] for entry in rows(view.collectionsModel)]
    assert titles == sorted(titles, key=str.casefold, reverse=True)
    view.setFilter("Songs")
    assert view.order == "Recently added" and "Artist" in view.orders
    view._songs = [
        {"videoId": IDS[0], "title": "Beta", "artist": "Zed", "added": 1.},
        {"videoId": IDS[1], "title": "alpha", "artist": "Amy", "added": 3.},
        {"videoId": IDS[2], "title": "Gamma", "artist": "", "added": 2., "downloadState": "unavailable"},
    ]
    view._show()
    assert [song["videoId"] for song in rows(view.songsModel)] == [IDS[1], IDS[0]]
    view.sort("Artist")
    assert [song["artist"] for song in rows(view.songsModel)] == ["Amy", "Zed"]
    played = []
    view.tracksRequested.connect(lambda tracks, index: played.append((tracks, index)))
    view._songs.append(dict(view._songs[0]))
    view.playSongs(2)
    tracks, index = played[0]
    assert [track["videoId"] for track in tracks] == [IDS[1], IDS[0]] and index == 1
    assert "added" not in tracks[0]
    view.close()
    reopened = DownloadView(tmp_path, fixture=True, settings_path=settings)
    assert reopened.order == "Z to A"
    reopened.setFilter("Songs")
    assert reopened.order == "Artist"
    reopened.close()


def test_starting_a_song_refreshes_downloads_only_when_their_state_can_change(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    view = DownloadView(tmp_path, fixture=True)
    sent = []
    view._send = lambda operation, payload=None, authoritative=False: sent.append(operation)
    view._track_states = {"downloaded1": "ready"}
    view.playbackStarted({"videoId": "streamed001"})
    assert sent == []
    view.playbackStarted({"videoId": "downloaded1"})
    assert sent == ["status"]
    view._status_pending, view._paused = False, True
    view.playbackStarted({"videoId": "streamed001"})
    assert sent == ["status", "status"] and not view._paused


def test_a_failed_transfer_waits_until_resumed_or_retried(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    view = DownloadView(tmp_path)
    started, sent = [], []
    view.transfer.request = lambda operation, payload=None: started.append(operation) or 7
    original = view._send
    view._send = lambda operation, payload=None, authoritative=False: sent.append(operation) or original(operation, payload, authoritative)
    view._pending.clear()
    view._allow_network, view._active, view._transfer_request = True, "PLfirst", 7
    view._transfer_failed(7, {"message": "YouTube couldn't be reached, so downloads paused."})
    assert view.resume_timer.isActive() and "paused" in view.message
    # The queue still has songs, but the transfer doesn't start again on its own straight away.
    view._pending.clear()
    view._next = "abcdefghijk"
    view._pump()
    assert started == []
    view.resume_timer.timeout.emit()
    assert not view.resume_timer.isActive() and sent[-1] == "status"
    view._pending.clear()
    view._next = "abcdefghijk"
    view._pump()
    assert started == ["downloads_run"]
    # Retry Failed resumes at once and asks the worker to queue every failed download.
    view._active, view._transfer_request = "abcdefghijk", 7
    view._transfer_failed(7, {})
    view.retryFailed()
    assert sent[-1] == "retry_failed" and not view._paused and not view.resume_timer.isActive()
    view.close()


def test_status_reports_how_many_downloads_retry_failed_would_pick_up(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    view = DownloadView(tmp_path)
    counts = []
    view.retryableChanged.connect(lambda: counts.append(view.retryableCount))
    request = view._send("status", authoritative=True)
    view._result(request, {"collections": [], "songs": [], "retryable": 3})
    request = view._send("status", authoritative=True)
    view._result(request, {"collections": [], "songs": [], "retryable": 3})
    assert view.retryableCount == 3 and counts == [3]
    view.close()


def test_downloads_search_filters_each_chip_and_plays_the_filtered_songs(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    view = DownloadView(tmp_path, fixture=True)
    rows = lambda model: [model.data(model.index(row), model.ROW) for row in range(model.rowCount())]
    view.setQuery("evening")
    view.query_timer.timeout.emit()
    assert [entry["title"] for entry in rows(view.collectionsModel)] == ["Evening focus"]
    view.setFilter("Albums")
    assert [entry["title"] for entry in rows(view.collectionsModel)] == []
    view.setFilter("Songs")
    view._songs = [
        {"videoId": IDS[0], "title": "Beta", "artist": "Zed", "added": 1.},
        {"videoId": IDS[1], "title": "alpha", "artist": "Amy", "album": {"id": "x", "name": "Evening"}, "added": 3.},
    ]
    view._show()
    assert [song["videoId"] for song in rows(view.songsModel)] == [IDS[1]] and view.count == 1
    played = []
    view.tracksRequested.connect(lambda tracks, index: played.append((tracks, index)))
    view.playSongs(0)
    assert [track["videoId"] for track in played[0][0]] == [IDS[1]]
    view.setQuery("")
    view.query_timer.timeout.emit()
    assert view.count == 2
    view.close()
