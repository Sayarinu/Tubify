"""Normalize provider variants, page results and reuse metadata when offline."""

import hashlib
import json
import sqlite3
import sys
import time

from ..artwork.artwork_sources import variants, apply_artwork, media_variants
from .playlist_ops import apply_change
from ..util import parse_duration, session_rejected


def _keep_home_video_types():
    """ytmusicapi's Home parser drops each tile's music video type, so music videos would look like
    plain songs. Read it from the tile's watch endpoint, or its play button, as ytmusicapi does for Explore."""
    from ytmusicapi.navigation import NAVIGATION_VIDEO_TYPE, PLAY_BUTTON, nav
    from ytmusicapi.parsers import browsing

    original = browsing.parse_song
    if getattr(original, "keeps_video_type", False):
        return

    def parse_song(result):
        song = original(result)
        video_type = (nav(result, ["navigationEndpoint", *NAVIGATION_VIDEO_TYPE], True)
                      or nav(result, [*PLAY_BUTTON, "playNavigationEndpoint", *NAVIGATION_VIDEO_TYPE], True))
        if video_type:
            song["videoType"] = video_type
        return song

    parse_song.keeps_video_type = True
    browsing.parse_song = parse_song



class CatalogError(RuntimeError):
    pass


def text(value):
    return value if isinstance(value, str) else ""


def thumbnail(value, largest=False):
    if isinstance(value, dict):
        value = value.get("thumbnails", [])
    if not isinstance(value, list):
        return ""
    choices = [v for v in value if isinstance(v, dict) and text(v.get("url")).startswith("https://")]
    if not choices:
        return ""
    if largest:
        choice = max(choices, key=lambda v: (v.get("width") or 0) * (v.get("height") or v.get("width") or 0))
    else:
        choice = min(choices, key=lambda v: abs((v.get("width") or 300) - 300))
    return choice["url"]


def _session_problem(error):
    from ..account.auth import AuthError

    exceptions = sys.modules.get("ytmusicapi.exceptions")
    user_error = exceptions is not None and isinstance(error, exceptions.YTMusicUserError)
    return isinstance(error, AuthError) or user_error or session_rejected(error)


def _signed_in(client):
    try:
        account = client.get_account_info()
    except (KeyError, IndexError, TypeError):
        # A signed-out reply has no account section; network errors pass through.
        return False
    return isinstance(account, dict) and bool(account.get("accountName"))


def duration(value):
    return int(parse_duration(value))


def item(row, kind=None):
    if not isinstance(row, dict):
        return None
    video = text(row.get("videoId"))
    browse = text(row.get("browseId"))
    playlist = text(row.get("playlistId"))
    result_type = text(row.get("resultType") or row.get("type")).lower()
    if video:
        kind = "song"
    elif result_type in {"artist", "album"}:
        kind = result_type
    elif result_type.endswith("playlist") or browse.startswith("VL"):
        kind = "playlist"
    elif not kind:
        kind = "artist" if browse.startswith("UC") else "album" if browse.startswith("MPRE") else "playlist"
    identifier = video if kind == "song" else (browse or playlist) if kind in {"album", "artist"} else playlist or browse
    title = text(row.get("title") or row.get("name") or (row.get("artist") if kind == "artist" else ""))
    if kind == "artist" and (not title or not identifier):
        # Search's top-result artist card carries its name and channel only in artists[0].
        lead = next((a for a in row.get("artists") or [] if isinstance(a, dict) and a.get("name")), {})
        title = title or text(lead.get("name"))
        identifier = identifier or text(lead.get("id") or lead.get("browseId"))
    if not title and row.get("isAvailable") is False:
        title = "Unavailable song"
    if not title:
        return None
    artists = [a for a in (row.get("artists") or []) if isinstance(a, dict) and isinstance(a.get("name"), str)]
    author = row.get("author")
    if not artists and isinstance(author, dict):
        artists = [{"name": text(author.get("name")), "id": text(author.get("id"))}]
    elif not artists and isinstance(author, list):
        artists = [a for a in author if isinstance(a, dict) and isinstance(a.get("name"), str)]
    author_values = [author] if isinstance(author, dict) else author if isinstance(author, list) else []
    author_ids = {text(a.get("name")).casefold(): text(a.get("id") or a.get("browseId") or a.get("channelId")) for a in author_values if isinstance(a, dict)}
    raw_album = row.get("album")
    album = raw_album if isinstance(raw_album, dict) else {"name": raw_album} if isinstance(raw_album, str) else {}
    return {
        "kind": kind, "id": identifier, "videoId": video, "browseId": browse, "playlistId": playlist,
        "label": text(row.get("type")) if kind == "album" else "",
        "setVideoId": text(row.get("setVideoId")),
        "title": title, "artist": " • ".join(a["name"] for a in artists) or text(author),
        "artists": [{"name": a["name"], "id": text(a.get("id") or a.get("browseId") or a.get("channelId")) or author_ids.get(a["name"].casefold(), "")} for a in artists],
        "album": {
            "name": text(album.get("name") or row.get("albumName") or row.get("albumTitle")),
            "id": text(album.get("id") or album.get("browseId") or row.get("albumId") or row.get("albumBrowseId")),
        },
        "thumbnail": thumbnail(row.get("thumbnails") or row.get("thumbnail")),
        "largeThumbnail": thumbnail(row.get("thumbnails") or row.get("thumbnail"), largest=True),
        "artworkVariants": variants(row.get("thumbnails") or row.get("thumbnail")),
        "duration": duration(row.get("duration_seconds") or row.get("duration") or row.get("length")),
        "views": text(row.get("views")).removesuffix(" plays"), "year": text(row.get("year")),
        "inLibrary": bool(row.get("inLibrary")),
        "libraryTokens": {k: text(v) for k, v in (row.get("feedbackTokens") or {}).items() if k in {"add", "remove"}},
        "owned": bool(row.get("owned")), "count": text(row.get("count")), "played": text(row.get("played")),
        "explicit": bool(row.get("isExplicit")), "rating": text(row.get("likeStatus")),
        "available": bool(identifier) and row.get("isAvailable", True) is not False,
        "videoType": text(row.get("videoType")) or ("MUSIC_VIDEO_TYPE_UGC" if result_type == "video" else ""),
        **({"category": text(row.get("category")), "subscribers": text(row.get("subscribers"))} if row.get("category") else {}),
    }


def items(rows, kind=None):
    return [value for row in rows if (value := item(row, kind)) is not None] if isinstance(rows, list) else []


def shelves(rows):
    return [{"title": text(row.get("title")), "subtitle": text(row.get("strapline")), "items": items(row.get("contents", []))}
            for row in rows if isinstance(row, dict) and row.get("contents")]


# Known shelves render first in a fixed order with a fixed layout, so Home looks the
# same between visits even though YouTube Music reorders its personalized response.
# Listen again leads when Home has it: music the person already chose comes before new picks.
PINNED_SHELVES = ("listen again", "quick picks", "mixed for you", "forgotten favorites", "from your library", "new releases")
# Quick picks is a short list (about 20 songs), so it is laid out whole instead of paged.
SHELF_LAYOUTS = {"quick picks": "grid"}
HOME_SHELVES = 30
HOME_TTL = 6 * 60 * 60
# Routes whose content does not depend on likes, playlist edits or listening history.
STABLE_ROUTES = ("home", "explore", "charts", "moods", "mood")
# Routes YouTube Music also serves without an account, so signed-out people can browse them.
PUBLIC_ROUTES = ("explore", "charts", "moods", "mood")
# Explore's sections join Home at fixed places: New releases and Charts after this many personal
# shelves, the rest after the last one. Cached and fresh loads line up, and Explore arriving after
# the personal shelves never moves the shelves above it.
EXPLORE_AFTER = 2
# Explore shelf title -> (Home title, layout, where it goes, what See all opens).
EXPLORE_SECTIONS = {
    "New albums & singles": ("New releases", "cards", "lead", "releases"),
    "Top songs": ("Charts", "rows", "lead", "charts"),
    "Trending": ("Trending", "rows", "tail", ""),
    "New music videos": ("New music videos", "cards", "tail", ""),
}


def fill_album_artists(client, sections):
    """Give songs with no artist their album's artists.

    ytmusicapi drops an artist without a channel link when only a play count follows
    it, mistaking it for a "Song" label. Each album is looked up once.
    """
    songs = [media for section in sections for media in section["items"]
             if media["kind"] == "song" and not media["artists"] and media["album"]["id"]]
    found = {}
    for media in songs:
        album = media["album"]["id"]
        if album not in found:
            try:
                raw = client.get_album(album) or {}
            except Exception:
                raw = {}
            found[album] = [{"name": text(a.get("name")), "id": text(a.get("id") or a.get("browseId"))}
                            for a in raw.get("artists") or [] if isinstance(a, dict) and text(a.get("name"))]
        if found[album]:
            media["artists"] = found[album]
            media["artist"] = " • ".join(a["name"] for a in found[album])
    return sections


def shelf_layout(section):
    known = SHELF_LAYOUTS.get(section["title"].strip().casefold())
    if known:
        return known
    # Songs show as rows and collections as cards; a shelf with both shows each its own way.
    songs = [(media.get("kind") or "song") == "song" for media in section["items"]]
    return "rows" if all(songs) else "mixed" if any(songs) else "cards"


def arrange_home(sections, previous=()):
    """Pinned shelves first, then the rest in the order Home last showed them, new ones last.

    previous is the shelf titles of the Home being replaced, so a refresh doesn't reshuffle
    the shelves YouTube Music sends in a different order each time.
    """
    shown = {}
    for title in previous:
        shown.setdefault(title.strip().casefold(), len(shown))

    def rank(indexed):
        index, section = indexed
        title = section["title"].strip().casefold()
        if title in PINNED_SHELVES:
            return (PINNED_SHELVES.index(title), 0, 0)
        return (len(PINNED_SHELVES), shown.get(title, len(shown)), index)

    ordered = [section for _, section in sorted(enumerate(sections), key=rank)]
    return [{**section, "layout": shelf_layout(section)} for section in ordered]


def home_feed(personal, explore=None, complete=True):
    """Home's personal shelves with Explore's sections merged in at their fixed places.

    Moods & genres closes the feed, so it waits for the last page of personal shelves.
    An Explore shelf whose title Home already has is left out instead of shown twice.
    """
    personal = list(personal or [])
    if not explore:
        return personal
    titles = {section["title"].strip().casefold() for section in personal}
    lead, tail = [], []
    for section in explore.get("shelves") or []:
        known = EXPLORE_SECTIONS.get(section.get("title"))
        if not known or not section.get("items") or known[0].casefold() in titles:
            continue
        title, layout, place, see_all = known
        (lead if place == "lead" else tail).append({**section, "title": title, "subtitle": "", "layout": layout, "seeAll": see_all})
    if explore.get("moods"):
        tail.append({"title": "Moods & genres", "subtitle": "", "layout": "moods", "items": list(explore["moods"]), "seeAll": "moods"})
    return personal[:EXPLORE_AFTER] + lead + personal[EXPLORE_AFTER:] + (tail if complete else [])


ARTIST_TOP_SONGS = 5


def artist_songs(section, content):
    """Build an artist's Top songs list: a few rows, with Show all when there are more.

    The shelf's browseId is the artist's songs playlist (VL-prefixed), so Show all opens
    it as a playlist and playing from there queues the whole list.
    """
    playlist = text(section.get("browseId")).removeprefix("VL")
    return {"title": "Top songs", "subtitle": "", "layout": "rows", "items": content[:ARTIST_TOP_SONGS] if playlist else content,
            "browseId": playlist, "params": "", "showAll": bool(playlist) or len(content) > ARTIST_TOP_SONGS}


SEARCH_KINDS = ("song", "artist", "album", "playlist")


def arrange_search(query, results):
    """Group an unfiltered search like a music app: one top result, then each kind.

    YouTube Music sometimes ranks songs above an artist whose name is exactly the
    query; an exact artist match always becomes the top result.
    """
    wanted = query.strip().casefold()
    top = next((value for value in results if value.get("category", "").casefold() == "top result"), None)
    exact = next((value for value in results if value["kind"] == "artist" and value["title"].strip().casefold() == wanted), None)
    if exact and (top is None or top["kind"] != "artist"):
        top = exact
    top = top or (results[0] if results else None)
    seen, groups = {(top["kind"], top["id"])} if top else set(), {kind: [] for kind in SEARCH_KINDS}
    for value in results:
        key = (value["kind"], value["id"])
        if key in seen or value["kind"] not in groups:
            continue
        seen.add(key)
        groups[value["kind"]].append(value)
    ordered = ([top] if top else []) + [value for kind in SEARCH_KINDS for value in groups[kind]]
    return {"topResult": top or {}, "items": ordered, "groups": groups}


class Catalog:
    PAGE_SIZE = 40
    TTL = 300

    def __init__(self, auth, store, changes=()):
        self.auth, self.store = auth, store
        self.changes = changes

    def _apply_changes(self, data, route, params):
        for change in self.changes:
            apply_change(data, change["result"], params.get("id") if route == "playlist" else None)

    def fetch(self, route, params=None, offset=0, refresh=False, page_size=None):
        params = params or {}
        if not isinstance(params, dict) or not isinstance(offset, int) or not 0 <= offset <= 100000:
            raise CatalogError("This catalog page is invalid. Open it again.")
        # Keep accounts' disposable metadata separate without writing credentials.
        if not self.auth.profile:
            self.auth.restore()
        identity = {k: self.auth.profile.get(k, "") for k in ("name", "handle")}
        scope = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        key = json.dumps([scope, route, params], sort_keys=True)
        signed_out = getattr(self.auth, "session", "") is None
        if route == "home" and signed_out:
            # Signed out there are no personal shelves; Home is Explore's sections alone.
            return {"title": "Home", "items": [], "shelves": [], "complete": True, "cursor": None, "stale": False, "warning": ""}
        cached = self.store.read(key)
        if page_size is not None and (not isinstance(page_size, int) or not 1 <= page_size <= 100000):
            raise CatalogError("This catalog page size is invalid.")
        page_size = page_size or (100000 if route == "album" and params.get("allTracks") else 6 if route == "home" else self.PAGE_SIZE)
        list_key = "shelves" if route == "home" else "items"
        target = offset + page_size
        fresh = cached and time.time() - cached["saved"] < (HOME_TTL if route == "home" else self.TTL)
        complete = cached and (cached["data"].get("complete") or len(cached["data"].get(list_key, [])) > target)
        stale, warning = False, ""
        if cached and fresh and complete and not refresh:
            data = cached["data"]
        else:
            try:
                client = self.auth.public_catalog() if signed_out and route in PUBLIC_ROUTES else self.auth.catalog()
                data = self._fetch(client, route, params, target + 1)
            except Exception as error:
                if not cached:
                    raise
                data, stale = cached["data"], True
                warning = "reconnect" if _session_problem(error) else "offline"
            else:
                if route == "home" and cached:
                    # Keep the shelves this Home already showed where they were, so a refresh doesn't reshuffle them.
                    data["shelves"] = arrange_home(data["shelves"], [section["title"] for section in cached["data"].get("shelves", [])])
                self._apply_changes(data, route, params)
                try:
                    self.store.write(key, data)
                except sqlite3.Error:
                    warning = "cache_unavailable"
        self._apply_changes(data, route, params)
        page = dict(data)
        all_items = data.get(list_key, [])
        if route == "home":
            # Home is cached for hours; show it in the current shelf order and layouts, not those it was saved with.
            all_items = arrange_home(all_items)
        page[list_key] = all_items[offset:target]
        page["cursor"] = target if route != "radio" and (len(all_items) > target or not data.get("complete", True)) else None
        page["stale"], page["warning"] = stale, warning
        return page

    def _fetch(self, client, route, params, limit):
        data = {"title": text(params.get("title")) or route.title(), "items": [], "shelves": [], "complete": True}
        if route == "search":
            fetch = self._search if params.get("filter") else self._search_all
        elif route.startswith("library_"):
            fetch = self._library
        else:
            fetch = {
                "home": self._home, "explore": self._explore, "charts": self._charts,
                "album": self._collection, "playlist": self._collection,
                "artist": self._artist, "artist_albums": self._artist_albums,
                "history": self._history, "suggestions": self._suggestions, "radio": self._radio,
                "moods": self._moods, "mood": self._mood,
            }.get(route)
            if fetch is None:
                raise CatalogError("This catalog section is unavailable. Return to Home.")
        fetch(client, route, params, limit, data)
        return data

    def _home(self, client, route, params, limit, data):
        # Fetch every shelf once; scrolling pages through this same response
        # instead of splicing a newer, differently ordered one onto it.
        limit = max(limit, HOME_SHELVES)
        _keep_home_video_types()
        data["shelves"] = arrange_home(fill_album_artists(client, shelves(client.get_home(limit=limit))))
        data["complete"] = True
        for section in data["shelves"]:
            if section["title"].lower() == "listen again":
                section["subtitle"] = self.auth.profile.get("name", "Your music").upper()

    def _explore(self, client, route, params, limit, data):
        raw = client.get_explore()
        for name in ("new_releases", "top_songs", "trending", "new_videos"):
            content = raw.get(name, [])
            normalized = items(content.get("items", []) if isinstance(content, dict) else content)
            if normalized:
                title = {"new_releases": "New albums & singles", "top_songs": "Top songs", "trending": "Trending", "new_videos": "New music videos"}[name]
                data["shelves"].append({"title": title, "subtitle": "", "items": normalized, "layout": "rows" if name in {"top_songs", "trending"} else "cards"})
        data["moods"] = raw.get("moods_and_genres", [])

    def _charts(self, client, route, params, limit, data):
        raw = client.get_charts(country=params.get("country", "ZZ"))
        data["shelves"] = [{**section, "layout": shelf_layout(section)} for section in
                           ({"title": name.title(), "subtitle": "", "items": items(value)} for name, value in raw.items() if isinstance(value, list))]

    def _search_all(self, client, route, params, limit, data):
        query = text(params.get("query")).strip()
        if not query:
            raise CatalogError("Enter a song, artist, album or playlist.")
        data["title"] = query
        raw = client.search(query, filter=None, limit=max(limit, 40))
        data.update(arrange_search(query, items([row for row in raw if row.get("resultType", "song") in {"song", "video", "album", "artist", "playlist"}])))
        data["complete"] = True

    def _search(self, client, route, params, limit, data):
        query = text(params.get("query")).strip()
        if not query:
            raise CatalogError("Enter a song, artist, album or playlist.")
        data["title"] = query
        raw_limit = limit
        while True:
            raw = client.search(query, filter=params.get("filter"), limit=raw_limit)
            allowed = {"song", "album", "artist", "playlist"} | ({"video"} if params.get("filter") == "videos" else set())
            data["items"] = items([row for row in raw if row.get("resultType", "song") in allowed])
            if len(data["items"]) >= limit or len(raw) < raw_limit or raw_limit >= 100000:
                break
            raw_limit = min(100000, raw_limit * 2)
        data["complete"] = len(raw) < raw_limit or raw_limit >= 100000

    def _collection(self, client, route, params, limit, data):
        identifier = params.get("id", "")
        try:
            raw = client.get_album(identifier) if route == "album" else client.get_playlist(identifier, limit=limit)
        except KeyError:
            if route != "playlist":
                raise
            # The provider omits the song shelf for an empty owned playlist.
            candidate = next((row for row in client.get_library_playlists(limit=None) if (row.get("playlistId") or text(row.get("browseId")).removeprefix("VL")) == identifier), None)
            if not candidate or not candidate.get("owned") or str(candidate.get("count")) not in {"0", "0 songs"}:
                raise CatalogError("This playlist could not be loaded. Refresh and retry.") from None
            raw = {**candidate, "tracks": [], "trackCount": 0, "author": {"name": self.auth.profile.get("name", "Your music")}}
        if not isinstance(raw, dict) or not raw.get("title"):
            raise CatalogError("This release is unavailable. Go back and choose another item.")
        data.update(title=text(raw.get("title")), subtitle=text(raw.get("description")), thumbnail=thumbnail(raw.get("thumbnails")), largeThumbnail=thumbnail(raw.get("thumbnails"), largest=True), items=items(raw.get("tracks", []), "song"), editable=bool(raw.get("owned")))
        apply_artwork(data, variants(raw.get("thumbnails")))
        data.update(id=identifier, kind=route, artists=raw.get("artists") or [], year=text(raw.get("year")), trackCount=duration(raw.get("trackCount")) or len(data["items"]), duration=duration(raw.get("duration_seconds")), audioPlaylistId=text(raw.get("audioPlaylistId")), saved=bool(raw.get("isSaved")) or bool(data["items"]) and all(track.get("inLibrary") for track in data["items"]))
        data.update(author=text((raw.get("author") or {}).get("name")) if isinstance(raw.get("author"), dict) else text(raw.get("author")), privacy=text(raw.get("privacy")))
        if route == "album":
            artists = raw.get("artists") or []
            for track in data["items"]:
                track["album"] = {"name": data["title"], "id": identifier}
                track["thumbnail"] = track["thumbnail"] or data["thumbnail"]
                apply_artwork(track, media_variants(track) + media_variants(data))
                if not track["artists"]:
                    track["artists"] = artists
                    track["artist"] = " • ".join(text(a.get("name")) for a in artists)
        else:
            data["complete"] = len(data["items"]) < limit

    def _artist(self, client, route, params, limit, data):
        identifier = params.get("id", "")
        try:
            raw = client.get_artist(identifier)
        except (KeyError, IndexError, TypeError):
            # ytmusicapi could not read this page's layout; the session is fine.
            raise CatalogError("YouTube Music sent this artist page in a layout Tubify cannot read yet. Search for the artist's songs and albums instead.") from None
        if not isinstance(raw, dict) or not raw.get("name"):
            raise CatalogError("This artist is unavailable. Go back and choose another artist.")
        data.update(title=text(raw.get("name")), subtitle=text(raw.get("description")), thumbnail=thumbnail(raw.get("thumbnails")))
        wide = [photo for photo in (raw.get("thumbnails") or []) if isinstance(photo, dict) and (photo.get("width") or 0) >= (photo.get("height") or 1) * 1.4 and text(photo.get("url")).startswith("https://")]
        data.update(id=identifier, kind="artist", subscriptionId=text(raw.get("channelId")), subscribed=bool(raw.get("subscribed")), subscribers=text(raw.get("subscribers")), monthlyListeners=text(raw.get("monthlyListeners")), shuffleId=text(raw.get("shuffleId")), radioId=text(raw.get("radioId")), hero=wide[-1]["url"] if wide else "")
        for name in ("songs", "albums", "singles", "related"):
            section = raw.get(name) or {}
            content = items(section.get("results", []))
            for value in content:
                if value["kind"] == "song" and not value["artist"]:
                    value["artist"] = data["title"]
                    value["artists"] = [{"id": identifier, "name": data["title"]}]
            if content and name == "songs":
                data["shelves"].append(artist_songs(section, content))
            elif content:
                data["shelves"].append({"title": name.title(), "subtitle": "", "items": content, "browseId": text(section.get("browseId")), "params": text(section.get("params"))})

    def _artist_albums(self, client, route, params, limit, data):
        identifier = params.get("id", "")
        data["items"] = items(client.get_artist_albums(identifier, params["params"], limit=limit), "album")
        data["complete"] = len(data["items"]) < limit

    def _library(self, client, route, params, limit, data):
        methods = {"library_songs": ("get_library_songs", "song"), "library_albums": ("get_library_albums", "album"), "library_artists": ("get_library_artists", "artist"), "library_playlists": ("get_library_playlists", "playlist"), "library_subscriptions": ("get_library_subscriptions", "artist"), "library_liked": ("get_liked_songs", "song")}
        if route not in methods:
            raise CatalogError("This library section is unavailable.")
        method, kind = methods[route]
        kwargs = {"order": params["order"]} if params.get("order") in {"a_to_z", "z_to_a", "recently_added"} and route not in {"library_playlists", "library_liked"} else {}
        raw = getattr(client, method)(limit=limit, **kwargs)
        data["items"] = items(raw.get("tracks", []) if isinstance(raw, dict) else raw, kind)
        data["title"] = "Liked songs" if route == "library_liked" else route.removeprefix("library_").title()
        data["complete"] = len(data["items"]) < limit
        if not data["items"] and not _signed_in(client):
            # A lapsed session gets a "Sign in" page, which ytmusicapi reads as an empty library.
            from ..account.auth import AuthError

            raise AuthError("Your session needs reconnecting. Your library will reload once it is renewed.")

    def _history(self, client, route, params, limit, data):
        data["items"] = items(client.get_history(), "song")

    def _suggestions(self, client, route, params, limit, data):
        data["suggestions"] = client.get_search_suggestions(text(params.get("query")))

    def _radio(self, client, route, params, limit, data):
        identifier = params.get("id", "")
        raw = client.get_watch_playlist(videoId=identifier or None, playlistId=params.get("playlistId"), radio=bool(params.get("radio", True)), shuffle=bool(params.get("shuffle")), limit=limit)
        data.update(items=items(raw.get("tracks", []), "song"), lyricsId=raw.get("lyrics"), relatedId=raw.get("related"))

    def _moods(self, client, route, params, limit, data):
        data["groups"] = client.get_mood_categories()

    def _mood(self, client, route, params, limit, data):
        data["items"] = items(client.get_mood_playlists(params["params"]), "playlist")
