from types import SimpleNamespace

from PySide6.QtCore import QCoreApplication, QObject, Signal

from tubify.catalog.catalog_view import CatalogView


class FakeWorker(QObject):
    succeeded = Signal(int, dict)
    failed = Signal(int, dict)

    def __init__(self):
        super().__init__()
        self.requests = []

    def request(self, operation, payload):
        self.requests.append((operation, payload))
        return len(self.requests)

    def cancelQueued(self, identifier):
        pass


def test_stale_search_responses_and_failures_cannot_replace_current_page(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    worker = FakeWorker()
    reconnects = []
    view = CatalogView(worker, tmp_path / "cache.sqlite3", SimpleNamespace(requireReconnect=reconnects.append))
    view.load("search", {"query": "first"})
    view.load("search", {"query": "second"})
    worker.succeeded.emit(1, {"title": "First", "items": []})
    assert view.busy and not view.data
    worker.failed.emit(1, {"code": "reconnect", "message": "Old failure"})
    assert not reconnects and not view.error
    worker.succeeded.emit(2, {"title": "Second", "items": [{"id": "one"}], "cursor": 40})
    view.more()
    worker.succeeded.emit(3, {"title": "Second", "items": [{"id": "two"}], "cursor": None})
    assert [i["id"] for i in view.data["items"]] == ["one", "two"]
    view.refresh()
    worker.failed.emit(4, {"code": "reconnect", "message": "Reconnect"})
    assert reconnects == ["Reconnect"] and view.error == "Reconnect" and not view.busy


def memory_view(tmp_path, profile=None):
    QCoreApplication.instance() or QCoreApplication([])
    worker = FakeWorker()
    account = SimpleNamespace(requireReconnect=lambda message: None, profile=profile or {"name": "One", "handle": "@one"})
    return worker, account, CatalogView(worker, tmp_path / "cache.sqlite3", account)


def songs(*identifiers):
    return [{"videoId": identifier, "title": identifier} for identifier in identifiers]


def test_fresh_library_memory_hit_renders_without_a_request(tmp_path):
    worker, account, view = memory_view(tmp_path)
    view.load("library_songs", {"order": "recently_added"})
    worker.succeeded.emit(1, {"title": "Songs", "items": songs("a", "b"), "cursor": None})
    view.load("library_albums", {"order": "recently_added"})
    revision = view.revision
    view.load("library_songs", {"order": "recently_added"})
    assert len(worker.requests) == 2
    assert not view.busy and not view.revalidating and view.revision == revision + 1
    assert [item["videoId"] for item in view.data["items"]] == ["a", "b"]
    assert [item["position"] for item in view.data["items"]] == [0, 1]


def test_dirty_or_expired_entries_render_and_revalidate_once_in_the_background(tmp_path, monkeypatch):
    from tubify.catalog import catalog_view

    worker, account, view = memory_view(tmp_path)
    view.load("library_songs", {})
    worker.succeeded.emit(1, {"items": songs("a", "b"), "cursor": None})
    view.invalidate(["library_songs"])
    view.load("library_songs", {})
    assert len(worker.requests) == 2
    payload = worker.requests[-1][1]
    assert payload["refresh"] and payload["page_size"] == 2
    assert view.revalidating and not view.busy and len(view.data["items"]) == 2
    worker.succeeded.emit(2, {"items": songs("a", "b", "c"), "cursor": None})
    assert not view.revalidating and len(view.data["items"]) == 3

    later = catalog_view.time.monotonic() + catalog_view.MEMORY_TTL + 1
    monkeypatch.setattr(catalog_view.time, "monotonic", lambda: later)
    view.load("library_songs", {})
    assert len(worker.requests) == 3 and not worker.requests[-1][1]["refresh"]
    assert view.revalidating and len(view.data["items"]) == 3


def test_identical_revalidation_keeps_the_page_without_emitting_changed(tmp_path):
    worker, account, view = memory_view(tmp_path)
    view.load("history", {})
    worker.succeeded.emit(1, {"items": songs("a", "b"), "cursor": None})
    view.load("history", {})
    assert len(worker.requests) == 2 and view.revalidating
    emitted = []
    view.changed.connect(lambda: emitted.append(True))
    worker.succeeded.emit(2, {"items": songs("a", "b"), "cursor": None})
    assert not emitted and not view.revalidating
    view.load("history", {})
    revision = view.revision
    view.saveScroll(320)
    worker.succeeded.emit(3, {"items": songs("b", "a"), "cursor": None})
    assert emitted and view.revision == revision and view.scrollPosition == 320
    assert [item["videoId"] for item in view.data["items"]] == ["b", "a"]


def test_failed_revalidation_keeps_the_remembered_page(tmp_path):
    worker, account, view = memory_view(tmp_path)
    view.load("history", {})
    worker.succeeded.emit(1, {"items": songs("a"), "cursor": None})
    view.load("history", {})
    worker.failed.emit(2, {"code": "offline", "message": "Offline"})
    assert not view.revalidating and not view.error and view.data["items"][0]["videoId"] == "a"


def test_refreshing_covers_reloads_of_shown_content_but_not_first_loads_or_more_pages(tmp_path):
    worker, account, view = memory_view(tmp_path)
    changes = []
    view.refreshingChanged.connect(lambda: changes.append(view.refreshing))
    view.load("history", {})
    assert view.busy and not view.refreshing and not view.loadingMore
    worker.succeeded.emit(1, {"items": songs("a"), "cursor": 1})
    view.more()
    assert view.loadingMore and not view.refreshing
    worker.succeeded.emit(2, {"items": songs("b"), "cursor": None})
    assert not view.loadingMore
    view.refresh()
    assert view.busy and view.refreshing
    worker.succeeded.emit(3, {"items": songs("a", "b"), "cursor": None})
    assert not view.refreshing
    view.load("history", {})
    assert view.revalidating and view.refreshing and not view.busy
    worker.failed.emit(4, {"code": "offline", "message": "Offline"})
    assert not view.refreshing
    assert changes == [True, False, True, False]


def test_clear_memory_and_accounts_do_not_share_entries(tmp_path):
    worker, account, view = memory_view(tmp_path)
    view.load("library_songs", {})
    worker.succeeded.emit(1, {"items": songs("a"), "cursor": None})
    account.profile = {"name": "Two", "handle": "@two"}
    view.load("library_songs", {})
    assert len(worker.requests) == 2 and view.busy and not view.data
    worker.succeeded.emit(2, {"items": songs("z"), "cursor": None})
    account.profile = {"name": "One", "handle": "@one"}
    view.load("library_songs", {})
    assert len(worker.requests) == 2 and view.data["items"][0]["videoId"] == "a"
    view.clearMemory()
    view.load("library_songs", {})
    assert len(worker.requests) == 3 and view.busy and not view.data


def test_routes_outside_the_library_are_not_remembered(tmp_path):
    worker, account, view = memory_view(tmp_path)
    view.load("search", {"query": "x"})
    worker.succeeded.emit(1, {"items": songs("a"), "cursor": None})
    view.load("search", {"query": "x"})
    assert len(worker.requests) == 2 and view.busy


def model_rows(model):
    from tubify.catalog.page_model import PageModel

    return [model.index(row).data(PageModel.ROW) for row in range(model.rowCount())]


def test_models_grow_in_place_and_start_afresh_only_for_a_new_page_or_order(tmp_path):
    worker, account, view = memory_view(tmp_path)
    resets, inserts = [], []
    view.itemsModel.modelReset.connect(lambda: resets.append(True))
    view.itemsModel.rowsInserted.connect(lambda parent, first, last: inserts.append((first, last)))
    view.load("playlist", {"id": "PL"})
    worker.succeeded.emit(1, {"title": "P", "items": songs("a", "b"), "cursor": 2})
    assert [row["videoId"] for row in model_rows(view.itemsModel)] == ["a", "b"] and model_rows(view.itemsModel)[1]["position"] == 1
    resets.clear(), inserts.clear()
    view.more()
    worker.succeeded.emit(2, {"title": "P", "items": songs("c"), "cursor": None})
    assert not resets and inserts == [(2, 2)] and model_rows(view.itemsModel)[2]["position"] == 2
    view.refresh()
    worker.succeeded.emit(3, {"title": "P", "items": songs("a", "b", "c"), "cursor": None})
    assert not resets
    view.setSort("title", True)
    assert resets
    resets.clear()
    view.load("playlist", {"id": "other"})
    assert resets and not model_rows(view.itemsModel)


def test_patched_rows_refresh_without_a_reset(tmp_path):
    worker, account, view = memory_view(tmp_path)
    resets, changes = [], []
    view.load("home", {})
    worker.succeeded.emit(1, {"title": "Home", "items": songs("a"), "shelves": [{"title": "One", "items": songs("b")}, {"title": "Two", "items": songs("c")}], "cursor": None})
    view.itemsModel.modelReset.connect(lambda: resets.append(True))
    view.shelvesModel.modelReset.connect(lambda: resets.append(True))
    view.itemsModel.dataChanged.connect(lambda first, last, roles: changes.append("items"))
    view.shelvesModel.dataChanged.connect(lambda first, last, roles: changes.append(first.row()))
    view.data["items"][0]["title"] = "A"
    view.data["shelves"][1]["items"][0]["title"] = "C"
    view.patch({})
    assert not resets and changes == ["items", 1]
    assert model_rows(view.itemsModel)[0]["title"] == "A" and model_rows(view.shelvesModel)[1]["items"][0]["title"] == "C"


def test_more_waits_for_a_background_refresh_it_would_cancel(tmp_path):
    worker, account, view = memory_view(tmp_path)
    view.load("library_songs", {"order": "recently_added"})
    worker.succeeded.emit(1, {"title": "Songs", "items": songs("a"), "cursor": 1})
    view.load("library_albums", {"order": "recently_added"})
    view.invalidate(["library_songs"])
    view.load("library_songs", {"order": "recently_added"})
    assert view.revalidating
    requests = len(worker.requests)
    view.more()
    assert len(worker.requests) == requests


def test_library_search_filters_the_whole_section_and_clears_outside_library(tmp_path):
    worker, account, view = memory_view(tmp_path)
    model = view.itemsModel
    shown = lambda: [model.data(model.index(row), model.ROW)["title"] for row in range(model.rowCount())]
    view.load("library_songs", {"order": "recently_added"})
    worker.succeeded.emit(1, {"title": "Songs", "cursor": 2, "items": [
        {"videoId": "a", "title": "Evening Light", "artist": "Quiet Band", "album": {"id": "x", "name": "Dusk"}},
        {"videoId": "b", "title": "Morning", "artist": "Loud Band"}]})
    view.setQuery("quiet dusk")
    view.query_timer.timeout.emit()
    # A filter covers the whole section, so the rest of it is fetched before filtering.
    assert worker.requests[-1][1]["offset"] == 2 and worker.requests[-1][1]["page_size"] == 100000
    worker.succeeded.emit(2, {"title": "Songs", "cursor": None, "items": [{"videoId": "c", "title": "Quiet Dusk Again", "artist": "Other"}]})
    assert shown() == ["Evening Light", "Quiet Dusk Again"]
    # The rows stay whole underneath, numbered as they are in the library.
    assert len(view.data["items"]) == 3 and model.data(model.index(1), model.ROW)["position"] == 2
    view.setQuery("")
    view.query_timer.timeout.emit()
    assert shown() == ["Evening Light", "Morning", "Quiet Dusk Again"]
    view.setQuery("morning")
    view.load("library_albums", {"order": "recently_added"})
    assert view.query == "morning"
    view.load("home", {})
    assert view.query == ""


def test_search_outside_library_does_not_filter_rows(tmp_path):
    worker, account, view = memory_view(tmp_path)
    view.load("playlist", {"id": "PL"})
    worker.succeeded.emit(1, {"title": "Playlist", "cursor": None, "items": songs("a", "b")})
    view.setQuery("zzz")
    view.query_timer.timeout.emit()
    assert view.itemsModel.rowCount() == 2


class RenewingAccount(QObject):
    renewalFinished = Signal(bool)

    def __init__(self):
        super().__init__()
        self.renewing, self.profile = False, {}

    def requireReconnect(self, message):
        self.renewing = True


def test_page_keeps_loading_while_the_session_renews_then_reloads(tmp_path):
    QCoreApplication.instance() or QCoreApplication([])
    worker, account = FakeWorker(), RenewingAccount()
    view = CatalogView(worker, tmp_path / "cache.sqlite3", account)
    view.load("search", {"query": "song"})
    worker.failed.emit(1, {"code": "reconnect", "message": "Reconnect"})
    assert view.busy and not view.error
    account.renewing = False
    account.renewalFinished.emit(True)
    assert len(worker.requests) == 2 and view.busy and not view.error
    worker.failed.emit(2, {"code": "reconnect", "message": "Reconnect"})
    account.renewalFinished.emit(False)
    assert not view.busy and "reconnecting" in view.error and len(worker.requests) == 2


def test_large_pages_share_a_row_budget_and_the_latest_page_always_stays(tmp_path, monkeypatch):
    from tubify.catalog import catalog_view

    monkeypatch.setattr(catalog_view, "MEMORY_ROWS", 5)
    worker, account, view = memory_view(tmp_path)
    view.load("library_albums", {})
    worker.succeeded.emit(1, {"items": songs("a", "b"), "cursor": None})
    view.load("library_songs", {})
    worker.succeeded.emit(2, {"items": songs("c", "d", "e", "f", "g", "h"), "cursor": None})
    view.load("library_songs", {})
    assert len(worker.requests) == 2 and len(view.data["items"]) == 6
    view.load("library_albums", {})
    assert len(worker.requests) == 3 and view.busy
    worker.succeeded.emit(3, {"items": songs("a", "b"), "cursor": None})
    view.load("library_artists", {})
    worker.succeeded.emit(4, {"items": songs("x"), "cursor": None})
    view.load("library_albums", {})
    assert len(worker.requests) == 4 and not view.busy


def personal(*titles):
    return [{"title": title, "items": songs(title)} for title in titles]


EXPLORE = {"title": "Explore", "items": [], "cursor": None, "shelves": [
    {"title": "New albums & singles", "layout": "cards", "items": [{"kind": "album", "id": "MPREnew", "title": "Record"}]},
    {"title": "Top songs", "layout": "rows", "items": songs("chart")}], "moods": [{"title": "Chill", "params": "chill"}]}


def feed_titles(view):
    return [row["title"] for row in model_rows(view.shelvesModel)]


def test_home_shows_personal_shelves_first_and_explore_lands_below_them(tmp_path):
    worker, account, view = memory_view(tmp_path)
    view.load("home", {})
    worker.succeeded.emit(1, {"title": "Home", "items": [], "shelves": personal("Listen again", "Quick picks", "Mixed for you"), "cursor": None})
    # The personal shelves show at once; Explore is asked for only after them.
    assert feed_titles(view) == ["Listen again", "Quick picks", "Mixed for you"]
    assert [payload["route"] for _, payload in worker.requests] == ["home", "explore"]
    touched, resets = [], []
    view.shelvesModel.rowsInserted.connect(lambda parent, first, last: touched.append(first))
    view.shelvesModel.dataChanged.connect(lambda first, last, roles: touched.append(first.row()))
    view.shelvesModel.rowsRemoved.connect(lambda parent, first, last: resets.append(True))
    view.shelvesModel.modelReset.connect(lambda: resets.append(True))
    worker.succeeded.emit(2, EXPLORE)
    # Explore's sections slot in below the first two shelves, which never move.
    assert feed_titles(view) == ["Listen again", "Quick picks", "New releases", "Charts", "Mixed for you", "Moods & genres"]
    assert touched and min(touched) == 2 and not resets


def test_cached_and_refreshed_home_keep_the_same_feed_order(tmp_path):
    worker, account, view = memory_view(tmp_path)
    view.load("home", {})
    worker.succeeded.emit(1, {"title": "Home", "items": [], "shelves": personal("Listen again", "Quick picks", "Mixed for you"), "cursor": None})
    worker.succeeded.emit(2, EXPLORE)
    order = feed_titles(view)
    # A remembered Home comes back with its Explore sections, without asking again.
    view.load("library_songs", {})
    view.load("home", {})
    assert feed_titles(view) == order and len(worker.requests) == 3
    # A refresh keeps Explore's sections in place while both reload.
    view.invalidate(["home"])
    view.load("library_songs", {})
    view.load("home", {})
    assert view.revalidating and feed_titles(view) == order
    worker.succeeded.emit(len(worker.requests), {"title": "Home", "items": [], "shelves": personal("Listen again", "Quick picks", "Mixed for you"), "cursor": None})
    assert feed_titles(view) == order and worker.requests[-1][1]["route"] == "explore"
    worker.succeeded.emit(len(worker.requests), EXPLORE)
    assert feed_titles(view) == order
    # A failed Explore keeps the sections Home already has.
    view.refresh()
    worker.succeeded.emit(len(worker.requests), {"title": "Home", "items": [], "shelves": personal("Listen again", "Quick picks", "Mixed for you"), "cursor": None})
    worker.failed.emit(len(worker.requests), {"message": "offline"})
    assert feed_titles(view) == order and not view.error


def test_paged_home_closes_with_moods_only_after_its_last_page(tmp_path):
    worker, account, view = memory_view(tmp_path)
    view.load("home", {})
    worker.succeeded.emit(1, {"title": "Home", "items": [], "shelves": personal("One", "Two", "Three"), "cursor": 3})
    worker.succeeded.emit(2, EXPLORE)
    assert feed_titles(view) == ["One", "Two", "New releases", "Charts", "Three"]
    view.more()
    worker.succeeded.emit(3, {"title": "Home", "items": [], "shelves": personal("Four"), "cursor": None})
    assert feed_titles(view) == ["One", "Two", "New releases", "Charts", "Three", "Four", "Moods & genres"]
    assert len(worker.requests) == 3  # Paging does not ask for Explore again.


def test_signed_out_home_is_the_explore_sections(tmp_path):
    worker, account, view = memory_view(tmp_path, {})
    view.showLocal("home", {"items": [], "shelves": []})
    assert worker.requests[-1][1]["route"] == "explore"
    worker.succeeded.emit(1, EXPLORE)
    assert feed_titles(view) == ["New releases", "Charts", "Moods & genres"]


def test_a_mood_filters_home_in_place_and_all_restores_the_feed(tmp_path):
    worker, account, view = memory_view(tmp_path)
    view.load("home", {})
    worker.succeeded.emit(1, {"title": "Home", "items": [], "shelves": personal("One", "Two"), "cursor": None})
    worker.succeeded.emit(2, EXPLORE)
    order = feed_titles(view)
    view.filterMood({"title": "Chill", "params": "chill"})
    assert view.route == "home" and view.busy and not feed_titles(view)
    assert worker.requests[-1][1] == {"cache_path": view.cache_path, "route": "mood", "params": {"params": "chill", "title": "Chill"}}
    worker.succeeded.emit(3, {"title": "Chill", "items": [{"kind": "playlist", "id": "PLchill", "title": "Chill mix"}], "cursor": None})
    assert not view.busy and feed_titles(view) == ["Chill"]
    shelf = model_rows(view.shelvesModel)[0]
    assert shelf["seeAll"] == "mood" and shelf["params"] == "chill" and shelf["items"][0]["id"] == "PLchill"
    view.setFilter({})
    assert feed_titles(view) == order
    # A failed mood says so in place; leaving Home drops the filter.
    view.filterMood({"title": "Focus", "params": "focus"})
    worker.failed.emit(4, {"message": "offline"})
    assert view.filter["error"] == "offline" and not view.busy and not view.error
    view.load("library_songs", {})
    assert not view.filter


def test_duplicate_check_is_local_and_reports_original_playlist_rows_after_sorting(tmp_path):
    worker, account, view = memory_view(tmp_path)
    view.load("playlist", {"id": "PL1"})
    items = songs("a", "", "b", "a", "", "a")
    items[2]["title"] = "a"
    worker.succeeded.emit(1, {"items": items, "cursor": None})
    view.setSort("number", True)
    before = list(view.data["items"])
    results = []
    view.duplicatesFound.connect(results.append)
    view.findDuplicates()
    assert results == [[{"title": "a", "artist": "", "positions": [1, 4, 6]}]]
    assert view.data["items"] == before and len(worker.requests) == 1
