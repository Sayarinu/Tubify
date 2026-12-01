"""Connect native catalog views to navigation and playback, without network work."""

from collections import deque
import json
from pathlib import Path
import time

from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot

from .playlist_ops import apply_change
from ..playback.queue_additions import QueueAdditions
from ..util import atomic_write, needs_reconnect


PLAYLIST_RETRY_MS = (2000, 5000, 15000, 30000, 60000)
# The rest of a collection after its first page, fetched in one request rather than
# re-reading the playlist from the start for every 40-track page.
REST_PAGE_SIZE = 100000
# Resting on an album or playlist fetches its first page so Play starts at once. A few per
# window keeps a pointer sweeping across a shelf from flooding YouTube Music with requests.
WARM_PAGE_LIMIT, WARM_PAGE_WINDOW = 2, 10.
WARM_PAGE_SECONDS, WARM_PAGE_KEEP = 300., 8


def play_context(route, params, data):
    """Where a queue came from, so autoplay can continue with a radio that fits it."""
    if route == "playlist":
        return {"kind": "playlist", "playlistId": params.get("id") or data.get("id", "")}
    if route == "album":
        return {"kind": "album", "playlistId": data.get("audioPlaylistId", "")}
    if route == "artist":
        return {"kind": "artist", "playlistId": data.get("radioId", "")}
    if route == "radio":
        return {"kind": "radio"}
    return {}


def without_position(item):
    """Drop the view-only sort position before a track enters the queue."""
    return {key: value for key, value in item.items() if key != "position"}


class Browse(QObject):
    changed = Signal()
    historyChanged = Signal()

    def __init__(self, shell, account, view, player, cache_path, fixture=None, parent=None, downloads=None, pages=None):
        super().__init__(parent)
        self.shell, self.account, self.view, self.player = shell, account, view, player
        self.worker, self.cache_path, self.fixture = account.worker, str(cache_path), fixture
        # Collections to play load on their own lane, so playing one never waits behind
        # page loads, and a long playlist never holds up a search or the sidebar.
        self.pages = pages if pages is not None else self.worker
        self._play_request, self._play_route, self._play_params = None, "", {}
        self._play_lane = self.pages
        # First pages fetched for a hovered album or playlist, used once by Play.
        self._warm_request, self._warm_key, self._warm_pages, self._warm_times = None, None, {}, deque()
        self._rest_request = None
        self._play_title = ""
        self._artist_request, self._artist_name = None, ""
        self._metadata_request, self._metadata_video_id, self._metadata_fallback_query = None, "", ""
        self._metadata_fallback_attempted = False
        self._metadata_track_id = ""
        self._mood_request, self._mood_title = None, ""
        self._playlist_request = None
        self._playlists_identity, self._snapshot_identity = None, None
        self._playlist_attempts = 0
        self.playlist_retry = QTimer(self)
        self.playlist_retry.setSingleShot(True)
        self.playlist_retry.timeout.connect(self.refreshPlaylists)
        settings = getattr(shell, "settings", None)
        self.snapshot_path = Path(settings.fileName()).with_name("sidebar-playlists.json") if settings is not None and not fixture else None
        self._identity = None
        self._message = ""
        self._history, self._play_shuffle = [], False
        # Pages left by going Back, most recent last, so Forward can return to them.
        self._forward = []
        self.downloads, self._download_request = downloads, None
        # Set by the app once Local Music exists; its pages open through showCollection.
        self.local_music = None
        self._download_open_request = None
        self.additions = QueueAdditions(account, player, cache_path, downloads, fixture, self)
        self.additions.changed.connect(self.changed)
        if downloads:
            downloads.collectionFound.connect(self._download_result)
            downloads.collectionReady.connect(self.openDownloaded)
            downloads.playRequested.connect(self.playCollection)
        shell.navigationRequested.connect(self.navigate)
        shell.pageChanged.connect(self._cancel_local_navigation)
        view.navigationStarted.connect(self._cancel_local_navigation)
        shell.actionRequested.connect(self._action)
        player_changed = getattr(player, "changed", None)
        if player_changed:
            player_changed.connect(self._player_changed)
        account.connectedChanged.connect(self._account_changed)
        account.sessionChanged.connect(player.resetSession)
        if self.worker:
            self.worker.succeeded.connect(self._result)
            self.worker.failed.connect(self._failed)
        if self.pages is not None and self.pages is not self.worker:
            self.pages.succeeded.connect(self._page_result)
            self.pages.failed.connect(self._page_failed)
            account.sessionChanged.connect(self._cancel_rest)
        account.sessionChanged.connect(self._warm_pages.clear)
        if fixture:
            QTimer.singleShot(0, lambda: self.navigate("Home"))
        elif getattr(account, "profile", None):
            # Show the last known sidebar instantly while the account restores.
            self._show_snapshot((account.profile.get("name"), account.profile.get("handle")))

    @Property(str, notify=changed)
    def message(self):
        return self._message

    @Property(bool, notify=changed)
    def queueBusy(self):
        return bool(self.additions.jobs)

    @Property(str, notify=changed)
    def queueMessage(self):
        return "Adding to queue…" if self.queueBusy and not self.additions.message else self.additions.message

    @Slot("QVariantMap", bool)
    def enqueue(self, media, next=False):
        self.additions.add(media, next)

    @Slot()
    def cancelQueueAdditions(self):
        self.additions.cancel()

    def _cancel_play_pages(self):
        if self.downloads:
            self.downloads.cancelLookup(self._download_request)
        self._download_request = None
        if self._play_lane and self._play_request is not None:
            self._play_lane.cancelQueued(self._play_request)
        self._play_request = None
        self._cancel_rest()
        self._message = ""
        self.changed.emit()

    def _cancel_rest(self):
        request, self._rest_request = self._rest_request, None
        if request is None or self.pages is None:
            return
        if self.pages is self.worker:
            self.worker.cancelQueued(request)
        else:
            # Stop the old playlist's download instead of letting the next one wait for it.
            self.pages.reset()

    def _cancel_mood(self):
        if self.worker and self._mood_request is not None:
            self.worker.cancelQueued(self._mood_request)
        self._mood_request = None

    def _here(self):
        return {**self.view.snapshot(), "page": self.shell.page, "query": self.shell.query}

    def _remember(self):
        # A new page starts a new path, so there is nothing ahead to go forward to.
        self._history.append(self._here())
        self._history = self._history[-20:]
        self._forward = []
        self.historyChanged.emit()

    def _clear_history(self):
        self._history, self._forward = [], []
        self.historyChanged.emit()

    @Property(bool, notify=historyChanged)
    def canGoBack(self):
        return bool(self._history)

    @Property(bool, notify=historyChanged)
    def canGoForward(self):
        return bool(self._forward)

    def _load(self, route, params):
        self._remember()
        self.view.load(route, params)

    def showCollection(self, collection):
        self.shell.setExpanded(False)
        self._remember()
        self.view.showLocal(collection["kind"], collection, {"id": collection["id"]})

    def openDownloaded(self, collection):
        if collection["kind"] == "song":
            self.playItems(collection["items"])
        else:
            self.showCollection(collection)

    def _cancel_local_navigation(self):
        if self.downloads:
            self.downloads.cancelOpen()
            self.downloads.cancelLookup(self._download_open_request)
        self._download_open_request = None
        if self.worker and self._artist_request is not None:
            self.worker.cancelQueued(self._artist_request)
        self._artist_request = None

    @Slot()
    def back(self):
        if not self._history:
            return
        self.shell.setExpanded(False)
        self._cancel_local_navigation()
        self._cancel_mood()
        self._forward = (self._forward + [self._here()])[-20:]
        self._show(self._history.pop())

    @Slot()
    def forward(self):
        if not self._forward:
            return
        self.shell.setExpanded(False)
        self._cancel_local_navigation()
        self._cancel_mood()
        self._history = (self._history + [self._here()])[-20:]
        self._show(self._forward.pop())

    def _show(self, page):
        """Show a page from history as it was left, without asking the provider again."""
        self.shell.restoreNavigation(page["page"], page["query"])
        if page["data"] or page["route"] in {"downloads", "local"}:
            self.view.showLocal(page["route"], page["data"], page["params"], page["scroll"], page.get("filter"))
        else:
            # It was left before it finished loading, so load it now.
            self.view.load(page["route"], page["params"])
        self.historyChanged.emit()

    def _account_changed(self):
        identity = (self.account.profile.get("name"), self.account.profile.get("handle"))
        if not self.account.profile:
            self._identity = None
            self.view.clearMemory()
            self._cancel_play_pages()
            self._cancel_mood()
            if self.worker and self._playlist_request is not None:
                self.worker.cancelQueued(self._playlist_request)
            self._playlist_request = None
            self.playlist_retry.stop()
            self._playlists_identity = self._snapshot_identity = None
            if not self.view.data.get("downloadKey") and self.view.route != "downloads":
                self.view.showLocal("home", {"items": [], "shelves": []})
            self.shell.setPlaylists([])
            return
        if self._snapshot_identity != identity and self._playlists_identity != identity:
            self._show_snapshot(identity)
        if self.account.connected and identity != self._identity:
            if self._identity is not None:
                self.view.clearMemory()
            self._identity = identity
            self.navigate(self.shell.page)
        elif self.account.connected and self.view.error and not self.view.busy:
            # The session was renewed for the same account, often right after launch when the
            # browser rotated its cookies; reload the page that failed while it was lapsed.
            self.view.refresh()
        # Playlists are tracked separately so a failed or interrupted load is retried
        # on every reconnect or renewal, not only when the account changes.
        if self.account.connected and identity != self._playlists_identity:
            self.refreshPlaylists()

    def _snapshot_key(self, identity):
        return "\n".join(str(value or "") for value in identity)

    def _show_snapshot(self, identity):
        self._snapshot_identity = identity
        if not self.snapshot_path:
            return
        try:
            stored = json.loads(self.snapshot_path.read_text(encoding="utf-8"))
            if stored.get("account") == self._snapshot_key(identity) and isinstance(stored.get("items"), list):
                self.shell.setPlaylists([item for item in stored["items"] if isinstance(item, dict) and item.get("id")])
        except (OSError, ValueError, AttributeError):
            pass

    def _save_snapshot(self, identity, items):
        if not self.snapshot_path:
            return
        try:
            atomic_write(self.snapshot_path, json.dumps({"account": self._snapshot_key(identity), "items": items}, separators=(",", ":")))
        except OSError:
            pass

    def refreshPlaylists(self):
        self.playlist_retry.stop()
        if self.worker and self.account.connected:
            if self._playlist_request is not None:
                self.worker.cancelQueued(self._playlist_request)
            self._playlist_request = self.worker.request("catalog", {"cache_path": self.cache_path, "route": "library_playlists", "params": {}, "page_size": 100000})

    def _action(self, action):
        if action.startswith("playlist:"):
            self._cancel_local_navigation()
            if self.shell.page in {"Downloads", "Local Music"}:
                self.shell.restoreNavigation("Library", self.shell.query)
            if self.fixture:
                media = next((value for value in self.shell.playlists if value["id"] == action.split(":", 1)[1]), {})
                self.open({**media, "id": action.split(":", 1)[1], "kind": "playlist"})
            else:
                self.open({"kind": "playlist", "id": action.split(":", 1)[1]})

    @Slot(str, result=bool)
    def atTabRoot(self, page):
        """True when the tab's own top-level view is already showing, so selecting it again has nothing to do."""
        if page != self.shell.page or self.shell.expanded or self.view.error or self._mood_request is not None:
            return False
        route = self.view.route
        if page == "Library":
            from .library import SECTIONS

            return route in SECTIONS.values()
        return route == {"Home": "home", "Downloads": "downloads", "Local Music": "local"}.get(page) and not (page == "Home" and self.view.filter)

    @Slot(str)
    def selectTab(self, page):
        """Selecting Home shows fresh data; the other tabs keep themselves up to date."""
        at_root = self.atTabRoot(page)
        if page == "Home" and not self.fixture:
            if at_root:
                self.view.refreshFromTop()
                return
            self.view.expectFresh(page.lower())
        if not at_root:
            self.shell.navigate(page)

    @Slot(str)
    def navigate(self, page):
        self._cancel_local_navigation()
        self._clear_history()
        if page == "Downloads":
            self.view.showLocal("downloads", {})
            if self.downloads:
                self.downloads.refreshIfStale()
            return
        if page == "Local Music":
            self.view.showLocal("local", {})
            if self.local_music:
                self.local_music.refreshIfStale()
            return
        if page != "Home":
            return
        self._cancel_mood()
        if self.fixture:
            from .catalog import arrange_home

            shelves = [{"title": "", "items": [], **section} for section in self.fixture.get("shelves", [])]
            # Listen again mixes songs with collections, as it does for a real account.
            collections = [{**value, "kind": "playlist", "artist": value.get("owner", "")} for value in self.fixture.get("playlists", [])]
            shelves = [{**section, "items": section["items"] + collections} if section["title"].casefold() == "listen again" else section for section in shelves]
            self.view.showLocal("home", {"title": "Home", "shelves": arrange_home(shelves), "items": [], "explore": self.fixture.get("explore", {}), "cursor": None})
        else:
            self.view.load("home", {})

    def showing(self, kind, identifier):
        """True when this album, playlist or artist is already on screen, or loading, and didn't fail."""
        view = self.view
        return (bool(identifier) and view.route == kind and view.parameters.get("id") == identifier
                and not view.error and self._mood_request is None)

    @Slot("QVariantMap")
    def open(self, media):
        self.shell.setExpanded(False)
        if media.get("kind") in {"album", "playlist", "artist"} and self.showing(media["kind"], media.get("id", "")):
            return
        self._cancel_local_navigation()
        self._cancel_mood()
        kind = media.get("kind", "song")
        if kind == "song":
            self.play(media)
        elif not self.fixture:
            if self.downloads and kind in {"album", "playlist"}:
                self._open_media = dict(media)
                self._download_open_request = self.downloads.lookup(kind, media.get("id", ""))
            else:
                self._load(kind, {"id": media.get("id", "")})
        else:
            self._remember()
            songs = [{**value, "kind": "song", "duration": 180} for value in self.fixture.get("shelves", [{}])[0].get("items", [])]
            if kind == "artist":
                data = {"title": media.get("title", "Fixture artist"), "subtitle": "A fixture artist and their music, created for layout verification.", "monthlyListeners": "2.7M", "subscribers": "41K", "subscriptionId": "UCfixture", "shuffleId": "fixture", "radioId": "fixture", "shelves": [{"title": "Top songs", "layout": "rows", "browseId": "PLfixturesongs", "showAll": True, "items": songs},{"title": "Albums", "items": [{**value, "kind": "album", "id": "MPREfixture"} for value in songs]}]}
            else:
                data = {"title": media.get("title", "Fixture album"), "thumbnail": media.get("thumbnail") or (songs[0].get("thumbnail", "") if songs else ""), "subtitle": "A collection for quiet mornings and late nights.", "duration": len(songs) * 180, "items": [{**song, "album": {"name": "Evening sessions", "id": "MPREfixture"}} for song in songs], "artists": [{"id": "UCfixture", "name": "Fixture artist"}], "year": "2026", "trackCount": len(songs), "audioPlaylistId": "OLAKfixture", "shelves": []}
                if kind == "playlist":
                    data.update(editable=True, author="Your music", privacy="PRIVATE", items=[{**song, "setVideoId": "entry-" + str(index)} for index, song in enumerate(data["items"])])
            self.view.showLocal(kind, data, {"id": media.get("id", "fixture")})

    @Slot("QVariantMap")
    def openArtist(self, artist):
        identifier = artist.get("id") or artist.get("browseId") or artist.get("channelId")
        name = str(artist.get("name") or "").strip()
        if identifier:
            self.open({"kind": "artist", "id": identifier, "title": name})
        elif name and self.fixture:
            self.open({"kind": "artist", "id": "UCfixture", "title": name})
        elif name and self.worker:
            if self._artist_request is not None:
                self.worker.cancelQueued(self._artist_request)
            self._artist_name = name
            self._artist_request = self.worker.request("catalog", {"cache_path": self.cache_path, "route": "search", "params": {"query": name, "filter": "artists"}})

    @Slot("QVariantMap")
    def play(self, media):
        self.playCollection(media, False)

    @Slot("QVariantMap", bool)
    def playCollection(self, media, shuffle):
        self._cancel_play_pages()
        self._play_shuffle = shuffle
        self._play_title = media.get("title", "")
        kind = media.get("kind", "song")
        if kind == "song":
            self.player.play(media)
        elif self.fixture:
            if kind in {"album", "playlist"}:
                tracks = [{**track, "kind": "song", "duration": 180} for track in self.fixture.get("shelves", [{}])[0].get("items", [])]
                self.player.playShuffledTracks(tracks, source_label=self._play_title) if shuffle else self.player.playTracks(tracks, source_label=self._play_title)
        elif kind in {"album", "playlist"}:
            self._play_route, self._play_params = kind, {"id": media.get("id", "")}
            known = getattr(self.downloads, "known", None)
            # Only collections the downloads list already holds need the local lookup;
            # everything else goes straight to the provider without a worker round trip.
            if self.downloads and (known is None or known(kind, media.get("id", "")) is not False):
                self._download_request = self.downloads.lookup(kind, media.get("id", ""))
            else:
                self._request_play_page()
        else:
            self._load("artist", {"id": media.get("id", "")})

    def _download_result(self, identifier, collection):
        if identifier == self._download_open_request:
            self._download_open_request = None
            if collection:
                self.showCollection(collection)
            else:
                self._load(self._open_media["kind"], {"id": self._open_media.get("id", "")})
        elif identifier == self._download_request:
            self._download_request = None
            if collection:
                tracks = collection.get("items", [])
                if tracks:
                    title = collection.get("title") or self._play_title
                    self.player.playShuffledTracks(tracks, source_label=title) if self._play_shuffle else self.player.playTracks(tracks, source_label=title)
                    self._set_context(play_context(self._play_route, self._play_params, collection))
            else:
                self._request_play_page()

    def _first_page(self, route, identifier):
        params = {"id": identifier, **({"allTracks": True} if route == "album" else {})}
        return {"cache_path": self.cache_path, "route": route, "params": params, "offset": 0}

    def _request_play_page(self):
        key = (self._play_route, self._play_params.get("id", ""))
        warmed = self._warm_pages.pop(key, None)
        if warmed and time.monotonic() - warmed[0] < WARM_PAGE_SECONDS:
            self._play_loaded(warmed[1])
        elif self._warm_request is not None and self._warm_key == key:
            # The hover's fetch is already under way; its answer plays.
            self._play_request, self._play_lane, self._warm_request = self._warm_request, self.pages, None
        else:
            # A cold pages worker would take longer to start than a free, warm account worker.
            ready = lambda worker: bool(getattr(worker, "ready", None) and worker.ready())
            self._play_lane = self.worker if not ready(self.pages) and ready(self.worker) else self.pages
            request = self._first_page(*key)
            # A radio is named by its playlist and shuffle, not only an id.
            if self._play_route == "radio":
                request["params"] = {**self._play_params, **request["params"]}
            self._play_request = self._play_lane.request("catalog", request)

    @Slot("QVariantMap")
    def warm(self, media):
        """Prepare what Play would start for a hovered or focused song, album or playlist."""
        media = media or {}
        kind = media.get("kind") or "song"
        if kind in {"song", "video"}:
            warm = getattr(self.player, "warm", None)
            if warm:
                warm(media)
            return
        identifier = media.get("id", "")
        known = getattr(self.downloads, "known", None)
        if (kind not in {"album", "playlist"} or not isinstance(identifier, str) or not identifier or self.fixture or not self.pages
                or media.get("local") or self.downloads and (known is None or known(kind, identifier) is not False)):
            # Downloaded collections play from disk without a provider request.
            return
        key = (kind, identifier)
        warmed = self._warm_pages.get(key)
        if warmed and time.monotonic() - warmed[0] < WARM_PAGE_SECONDS:
            self._warm_first(warmed[1])
            return
        if self._warm_key == key and self._warm_request is not None or self._play_route == kind and self._play_request is not None and self._play_params.get("id") == identifier:
            return
        now = time.monotonic()
        while self._warm_times and now - self._warm_times[0] > WARM_PAGE_WINDOW:
            self._warm_times.popleft()
        if len(self._warm_times) >= WARM_PAGE_LIMIT:
            return
        self._warm_times.append(now)
        if self._warm_request is not None:
            self.pages.cancelQueued(self._warm_request)
        self._warm_key = key
        self._warm_request = self.pages.request("catalog", self._first_page(kind, identifier))

    def _warm_first(self, result):
        first = next((track for track in result.get("items", []) if track.get("kind") == "song"), None)
        warm = getattr(self.player, "warm", None)
        if first and warm:
            warm(first)

    def _warm_loaded(self, result):
        self._warm_request = None
        self._warm_pages.pop(self._warm_key, None)
        self._warm_pages[self._warm_key] = (time.monotonic(), result)
        while len(self._warm_pages) > WARM_PAGE_KEEP:
            self._warm_pages.pop(next(iter(self._warm_pages)))
        self._warm_first(result)

    def _page_result(self, identifier, result):
        if identifier == self._play_request and self._play_lane is self.pages:
            self._play_loaded(result)
        elif identifier == self._warm_request:
            self._warm_loaded(result)
        else:
            self._rest_result(identifier, result)

    def _page_failed(self, identifier, error):
        if identifier == self._play_request and self._play_lane is self.pages:
            self._play_failed(error)
        elif identifier == self._warm_request:
            self._warm_request = None
        else:
            self._rest_failed(identifier, error)

    def _request_rest(self, offset):
        self._cancel_rest()
        self._rest_request = self.pages.request("catalog", {"cache_path": self.cache_path, "route": self._play_route, "params": dict(self._play_params), "offset": offset, "page_size": REST_PAGE_SIZE})

    def _rest_result(self, identifier, result):
        if identifier != self._rest_request:
            return
        self._rest_request = None
        tracks = [track for track in result.get("items", []) if track.get("kind") == "song"]
        if tracks:
            self.player.appendContext(tracks)

    def _rest_failed(self, identifier, error):
        if identifier == self._rest_request:
            # The playing first page stays; only the rest of the collection is missing.
            self._rest_request = None

    def _lookup_track_metadata(self, media):
        track_id = media.get("videoId") or media.get("id", "")
        album = media.get("album")
        if not self.worker or not track_id or (
            isinstance(album, dict) and album.get("name")
            or isinstance(album, str) and album.strip()
        ):
            return
        if self._metadata_request is not None:
            self.worker.cancelQueued(self._metadata_request)
        query = str(media.get("title", "")).strip()
        if not query:
            return
        self._metadata_video_id = track_id
        self._metadata_fallback_attempted = False
        artist_names = " ".join(artist.get("name", "") for artist in media.get("artists", []) if isinstance(artist, dict))
        self._metadata_fallback_query = " ".join((query, artist_names)).strip() if artist_names else ""
        self._metadata_request = self.worker.request("catalog", {"cache_path": self.cache_path, "route": "search", "params": {"query": query, "filter": "songs"}})

    def _player_changed(self):
        track = self.player.currentTrack
        track_id = track.get("videoId") or track.get("id", "")
        if track_id != self._metadata_track_id:
            self._metadata_track_id = track_id
            self._lookup_track_metadata(track)

    def _result(self, identifier, result):
        # Request identifiers are unique per worker, so at most one handler answers.
        if identifier == self._play_request and self._play_lane is self.worker:
            self._play_loaded(result)
            return
        handler = {
            self._metadata_request: self._metadata_loaded,
            self._artist_request: self._artist_loaded,
            self._playlist_request: self._playlists_loaded,
            self._mood_request: self._moods_loaded,
        }.get(identifier)
        if handler:
            handler(result)
        elif self.pages is self.worker:
            self._page_result(identifier, result)

    def _failed(self, identifier, error):
        if identifier == self._play_request and self._play_lane is self.worker:
            self._play_failed(error)
            return
        handler = {
            self._playlist_request: self._playlists_failed,
            self._metadata_request: self._metadata_failed,
            self._artist_request: self._artist_failed,
            self._mood_request: self._moods_failed,
        }.get(identifier)
        if handler:
            handler(error)
        elif self.pages is self.worker:
            self._page_failed(identifier, error)

    def _metadata_loaded(self, result):
        self._metadata_request = None
        track = next((item for item in result.get("items", []) if item.get("videoId") == self._metadata_video_id), None)
        album = track.get("album") if track else None
        if (not track or not (isinstance(album, dict) and album.get("name"))) and self._metadata_fallback_query and not self._metadata_fallback_attempted:
            self._metadata_fallback_attempted = True
            self._metadata_request = self.worker.request("catalog", {"cache_path": self.cache_path, "route": "search", "params": {"query": self._metadata_fallback_query, "filter": "songs"}})
            return
        if not track:
            return
        values = {}
        if isinstance(album, dict) and album.get("name"):
            values["album"] = album
        for key in ("artists", "thumbnail", "largeThumbnail", "artworkVariants"):
            if track.get(key):
                values[key] = track[key]
        if values:
            self.player.updateTrack(self._metadata_video_id, values)
            self.updateTrack(self._metadata_video_id, values)

    def _metadata_failed(self, error):
        self._metadata_request = None

    def _artist_loaded(self, result):
        self._artist_request = None
        artist = next((item for item in result.get("items", []) if item.get("kind") == "artist" and item.get("title", "").casefold() == self._artist_name.casefold()), None)
        if artist and artist.get("id"):
            self.open(artist)
        else:
            self._load("search", {"query": self._artist_name, "filter": "artists"})

    def _artist_failed(self, error):
        self._artist_request = None
        self._load("search", {"query": self._artist_name, "filter": "artists"})

    def _playlists_loaded(self, result):
        self._playlist_request = None
        if result.get("warning") == "reconnect":
            # Cached playlists from a lapsed session: keep the sidebar as it is and reload once renewed.
            self.account.requireReconnect("Your session needs reconnecting. Your playlists will reload once it is renewed.")
            return
        self._playlist_attempts = 0
        identity = (self.account.profile.get("name"), self.account.profile.get("handle"))
        self._playlists_identity = identity
        playlists = [{**media, "owner": self.account.profile.get("name", "Your music")} for media in result.get("items", [])]
        self.shell.setPlaylists(playlists)
        self._save_snapshot(identity, playlists)

    def _playlists_failed(self, error):
        self._playlist_request = None
        if needs_reconnect(error):
            # Renewing the session reloads the playlists; retrying the lapsed one would not.
            self.account.requireReconnect(error.get("message", "Your session needs reconnecting."))
        elif self.account.connected and error.get("code") != "cancelled":
            delay = PLAYLIST_RETRY_MS[min(self._playlist_attempts, len(PLAYLIST_RETRY_MS) - 1)]
            self._playlist_attempts += 1
            self.playlist_retry.start(delay)

    def _play_loaded(self, result):
        self._play_request = None
        tracks = [track for track in result.get("items", []) if track.get("kind") == "song"]
        if tracks:
            title = result.get("title") or self._play_title
            self.player.playShuffledTracks(tracks, source_label=title) if self._play_shuffle else self.player.playTracks(tracks, source_label=title)
            self._set_context(play_context(self._play_route, self._play_params, result))
        if result.get("cursor") is not None:
            self._request_rest(result["cursor"])

    def _play_failed(self, error):
        self._play_request = None
        self._message = error.get("message", "This collection could not be played. Retry.")
        self.changed.emit()

    def _moods_loaded(self, result):
        self._mood_request = None
        for values in result.get("groups", {}).values():
            for value in values:
                if value.get("title", "").casefold() == self._mood_title.casefold():
                    self.filterHome(value)
                    return
        self.view.showLocal("moods", result)

    def _moods_failed(self, error):
        self._mood_request = None
        self.view.load("moods", {})

    @Slot("QVariantList")
    def playItems(self, values, source_label=""):
        self._cancel_play_pages()
        songs = [without_position(value) for value in values if value.get("kind", "song") == "song"]
        if songs:
            self.player.playTracks(songs, source_label=source_label)
            if self.view.route in {"artist", "album", "playlist"}:
                self._set_context(play_context(self.view.route, self.view.parameters, self.view.data))

    def _set_context(self, context):
        set_context = getattr(self.player, "setContext", None)
        if set_context:
            set_context(context)

    @Slot()
    def playView(self):
        if self.view.data.get("downloadKey") or self.view.data.get("local") or self.view.reordered:
            # A sorted view plays exactly in the order shown.
            self.playItems(self.view.data.get("items", []), self.view.data.get("title", ""))
        elif self.view.route in {"album", "playlist"} and not self.fixture:
            self.play({"kind": self.view.route, "id": self.view.parameters.get("id", ""), "title": self.view.data.get("title", "")})
        else:
            self.playItems(self.view.data.get("items", []), self.view.data.get("title", ""))

    @Slot()
    def shuffleView(self):
        if self.view.route in {"album", "playlist"} and not self.fixture and not self.view.data.get("downloadKey") and not self.view.data.get("local"):
            self.playCollection({"kind": self.view.route, "id": self.view.parameters.get("id", ""), "title": self.view.data.get("title", "")}, True)
        else:
            self._cancel_play_pages()
            self.player.playShuffledTracks(self.view.data.get("items", []), source_label=self.view.data.get("title", ""))

    @Slot(str, bool)
    def startRadio(self, identifier, shuffle):
        self._cancel_play_pages()
        self._play_title = (self.view.data.get("title", "") + " radio").strip()
        if self.fixture:
            self.player.playTracks(self.fixture.get("shelves", [{}])[0].get("items", []), source_label=self._play_title)
            return
        self._play_shuffle = False
        self._play_route, self._play_params = "radio", {"playlistId": identifier, "shuffle": shuffle}
        self._request_play_page()

    @Slot(str)
    def startRadioForSong(self, identifier):
        self._cancel_play_pages()
        self._play_title = "Radio"
        self._play_shuffle = False
        self._play_route, self._play_params = "radio", {"id": identifier, "radio": True}
        if self.fixture:
            self.player.playTracks(self.fixture.get("shelves", [{}])[0].get("items", []), source_label=self._play_title)
        else:
            self._request_play_page()

    @Slot("QVariantMap")
    def openSection(self, section):
        see_all = section.get("seeAll")
        if see_all in {"charts", "moods"}:
            self.shortcut(see_all)
        elif see_all == "mood":
            self.mood({"params": section.get("params", ""), "title": section.get("title", "Mood")})
        elif section.get("params") and section.get("browseId"):
            self._load("artist_albums", {"id": section["browseId"], "params": section["params"], "title": section.get("title", "Albums")})
        elif section.get("browseId"):
            # An artist's songs shelf links to its full playlist; open it like any playlist.
            self.open({"kind": "playlist", "id": section["browseId"].removeprefix("VL"), "title": section.get("title", "")})
        else:
            self.showShelf(section)

    def applyAction(self, result):
        if result["action"] not in {"artist_subscription", "album_library", "playlist_library"}:
            return
        field = "subscribed" if result["action"] == "artist_subscription" else "saved"
        context = result.get("contextId")
        if self.view.parameters.get("id") == context:
            self.view.patch({field: result["value"]})
        for page in self._history + self._forward:
            if page["params"].get("id") == context:
                page["data"][field] = result["value"]

    def updateTrack(self, identifier, values):
        for data in [self.view.data] + [page["data"] for page in self._history + self._forward]:
            tracks = list(data.get("items", []))
            tracks.extend(track for section in data.get("shelves", []) for track in section.get("items", []))
            for track in tracks:
                if track.get("videoId") == identifier:
                    track.update(values)
        self.view.patch({})

    def forgetPlaylist(self, identifier):
        gone = lambda page: page["route"] == "playlist" and page["params"].get("id") == identifier
        self._history = [page for page in self._history if not gone(page)]
        self._forward = [page for page in self._forward if not gone(page)]
        self.historyChanged.emit()
        for page in self._history + self._forward:
            if page["route"] == "library_playlists":
                page["data"]["items"] = [item for item in page["data"].get("items", []) if item.get("id") != identifier]

    def updatePlaylist(self, result, added=None):
        for page in [self.view.snapshot()] + self._history + self._forward:
            collection_id = page["params"].get("id") if page["route"] == "playlist" else None
            apply_change(page["data"], result, collection_id, added)
        self.view.patch({})

    @Slot(int)
    def playAt(self, index):
        self._cancel_play_pages()
        self.player.playTracks([without_position(item) for item in self.view.data.get("items", [])], index, source_label=self.view.data.get("title", ""))
        self._set_context(play_context(self.view.route, self.view.parameters, self.view.data))
        cursor = self.view.data.get("cursor")
        if cursor is not None and self.view.route in {"album", "playlist"}:
            self._play_route, self._play_params = self.view.route, self.view.parameters
            self._request_rest(cursor)

    @Slot("QVariantMap")
    def showShelf(self, section):
        self._cancel_mood()
        self._remember()
        self.view.showLocal("shelf", {"title": section.get("title", ""), "items": section.get("items", []), "shelves": [], "cursor": None})

    @Slot(str)
    def shortcut(self, action):
        self._cancel_mood()
        if self.fixture and action == "charts":
            self._remember()
            sections = self.fixture.get("shelves", [])
            self.view.showLocal("charts", {"title": "Charts", "shelves": [{**sections[-1], "title": "Top songs"}], "items": []})
            return
        if self.fixture and action == "moods":
            self._remember()
            self.view.showLocal("moods", {"title": "Moods & genres", "groups": {"Moods": self.fixture.get("explore", {}).get("moods", [])}})
            return
        if action == "charts":
            self._load("charts", {})
        elif action == "moods":
            self._load("moods", {})
        elif action == "releases":
            section = next((value for value in self.view.feed() if value.get("seeAll") == "releases"), None)
            if section:
                self.showShelf(section)

    @Slot(str)
    def homeMood(self, title):
        """Filter Home by a mood known only by its title, looking up its provider entry first."""
        if self.fixture:
            self.filterHome({"title": title, "params": title})
        elif self.worker:
            self._cancel_mood()
            self._mood_title = title
            self._mood_request = self.worker.request("catalog", {"cache_path": self.cache_path, "route": "moods", "params": {}})

    @Slot("QVariantMap")
    def filterHome(self, value):
        """Show a mood or genre's playlists in place of Home's feed; an empty value (All) shows the feed again."""
        self._cancel_mood()
        if self.view.route != "home":
            return
        title = value.get("title", "") if value else ""
        if not title:
            self.view.setFilter({})
        elif self.fixture:
            params = value.get("params", title)
            self.view.setFilter({"title": title, "params": params, "shelves": [{"title": title, "subtitle": "", "layout": "cards", "items": self._fixture_playlists(), "seeAll": "mood", "params": params}]})
        elif value.get("params"):
            self.view.filterMood(value)
        else:
            self.homeMood(title)

    def _fixture_playlists(self):
        return [{**media, "kind": "playlist", "artist": media.get("owner", "")} for media in self.fixture.get("playlists", [])]

    @Slot("QVariantMap")
    def mood(self, value):
        if self.fixture:
            self.showShelf({"title": value.get("title", "Mood"), "items": self._fixture_playlists()})
        else:
            self._load("mood", {"params": value.get("params", ""), "title": value.get("title", "Mood")})
