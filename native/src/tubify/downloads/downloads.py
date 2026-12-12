"""Durable collection snapshots and resumable, deduplicated audio downloads."""

from contextlib import ExitStack
import errno
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import time

from ..catalog.catalog import items, text, thumbnail
from ..artwork.artwork_sources import apply_artwork, media_variants
from ..compat import ProbeError, extractor_options
from ..playback.media import MediaFiles
from ..playback.video_types import has_video
from ..util import atomic_write
from . import saved_files


VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
EXTENSIONS = {"webm", "m4a", "mp4", "opus", "ogg", "aac", "mp3", "mkv", "mka", "flac", "wav"}
# A music video's picture alone, at up to 720p; it plays beside the downloaded song's audio.
VIDEO_DOWNLOAD_FORMAT = "bestvideo[height<=720][vcodec^=avc1]/bestvideo[height<=720]"
VIDEO_EXTENSIONS = {"mp4", "webm", "mkv"}


class DownloadError(RuntimeError):
    pass


class DownloadCancelled(DownloadError):
    pass


class DownloadBlocked(DownloadError):
    """A cause (account, full disk, another transfer) that would fail every queued collection."""


class DownloadPaused(DownloadBlocked):
    """YouTube is out of reach for now; the songs still to download stay queued for later."""


# Failures that say YouTube can't be used right now, rather than that one song is broken.
# yt-dlp reports them only as text, so they are recognised by wording.
TRANSIENT = (
    (("http error 429", "too many requests", "rate-limit", "rate limit"),
     "YouTube is limiting downloads for now, so downloads paused. They resume in a few minutes; completed songs were kept."),
    (("sign in to confirm", "not a bot"),
     "YouTube asked Tubify to confirm it isn't a bot, so downloads paused. They resume in a few minutes; completed songs were kept."),
    (("unable to download webpage", "unable to download api page", "timed out", "name or service not known",
      "temporary failure in name resolution", "nodename nor servname", "getaddrinfo", "failed to resolve",
      "network is unreachable", "connection reset", "connection refused", "connection aborted", "remote end closed"),
     "YouTube couldn't be reached, so downloads paused. They resume when your connection is back; completed songs were kept."),
)
PAUSED = "Several songs in a row failed, so downloads paused. They resume in a few minutes, or choose Retry Failed; completed songs were kept."
# Songs failing back to back usually share one cause, so the queue stops before failing the rest.
FAILURE_LIMIT = 3


def transient_reason(error):
    """The message for a failure that should pause the queue instead of failing the song, or ""."""
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if isinstance(error, (ConnectionError, TimeoutError)):
            return TRANSIENT[2][1]
        wording = str(error).casefold()
        for phrases, message in TRANSIENT:
            if any(phrase in wording for phrase in phrases):
                return message
        # yt-dlp keeps the original exception in exc_info.
        info = getattr(error, "exc_info", None)
        error = (info[1] if isinstance(info, tuple) and len(info) > 1 else None) or error.__cause__ or error.__context__
    return ""


def clean_track(value):
    video_id = text(value.get("videoId") or value.get("id"))
    album = value.get("album") or {}
    artists = value.get("artists") or []
    return {
        "kind": "song", "id": video_id, "videoId": video_id,
        "title": text(value.get("title"))[:4096] or "Unavailable song",
        "artist": text(value.get("artist"))[:4096],
        "artists": [{"id": text(a.get("id")), "name": text(a.get("name"))} for a in artists if isinstance(a, dict)],
        "album": {"id": text(album.get("id")), "name": text(album.get("name"))} if isinstance(album, dict) else {},
        "thumbnail": text(value.get("thumbnail")) if text(value.get("thumbnail")).startswith("https://") else "",
        "largeThumbnail": apply_artwork({}, media_variants(value)).get("largeThumbnail", ""),
        "artworkVariants": media_variants(value),
        "duration": value.get("duration") if isinstance(value.get("duration"), (int, float)) else 0,
        "explicit": bool(value.get("explicit")), "available": bool(VIDEO_ID.fullmatch(video_id)) and value.get("available", True) is not False,
        "setVideoId": text(value.get("setVideoId")),
        "videoType": text(value.get("videoType")),
        "withVideo": bool(value.get("withVideo")),
    }


def cache_artwork(url, folder):
    if not url.startswith("https://"):
        return ""
    import requests
    from PySide6.QtGui import QImage

    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = folder / (hashlib.sha256(url.encode()).hexdigest() + ".image")
    if target.is_file() and not QImage(str(target)).isNull():
        return target.as_uri()
    try:
        with requests.get(url, stream=True, timeout=10) as response:
            response.raise_for_status()
            content = bytearray()
            for chunk in response.iter_content(65536):
                content.extend(chunk)
                if len(content) > 8 * 1024 * 1024:
                    return ""
        if QImage.fromData(bytes(content)).isNull():
            return ""
        atomic_write(target, content)
        return target.as_uri()
    except (requests.RequestException, OSError):
        return ""


TABLES = """
    CREATE TABLE IF NOT EXISTS collections (id TEXT PRIMARY KEY, body TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS collection_jobs (
        collection_id TEXT PRIMARY KEY REFERENCES collections(id) ON DELETE CASCADE,
        cancelled INTEGER NOT NULL, finished INTEGER NOT NULL, created REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS song_jobs (
        video_id TEXT PRIMARY KEY, state TEXT NOT NULL, fraction REAL NOT NULL, error TEXT NOT NULL,
        queued REAL NOT NULL, position INTEGER NOT NULL, track TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS media_refs (
        collection_id TEXT REFERENCES collections(id) ON DELETE CASCADE,
        video_id TEXT NOT NULL, PRIMARY KEY (collection_id, video_id));
    CREATE TABLE IF NOT EXISTS pending_delete (path TEXT PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS exports (
        collection_id TEXT PRIMARY KEY REFERENCES collections(id) ON DELETE CASCADE,
        folder TEXT NOT NULL, state TEXT NOT NULL, saved INTEGER NOT NULL, error TEXT NOT NULL,
        move INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS saved_files (
        video_id TEXT NOT NULL, folder TEXT NOT NULL, path TEXT NOT NULL, PRIMARY KEY (video_id, folder));
    CREATE TABLE IF NOT EXISTS internalize (video_id TEXT PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS video_skipped (video_id TEXT PRIMARY KEY);
"""
SMART_KEY = "playlist:local:smart"
CANCELLED = "Download cancelled. Completed songs were kept."
STOPPED = "Download stopped. Retry to continue; completed songs were kept."


class DownloadStore:
    """Collection snapshots whose songs are each queued and downloaded once.

    A collection's state is worked out from its songs: a song shared by several
    playlists has one job and one file, and a playlist counts as downloaded as soon
    as every available song in it is, however it got there.
    """

    def __init__(self, data_dir):
        self.media = MediaFiles(Path(data_dir) / "media")
        self.root, self.db = self.media.root, self.media.db
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA busy_timeout=5000")
        self.db.executescript(TABLES)
        self._migrate()

    def _migrate(self):
        """Turn the old one-job-per-collection queue into song jobs, and add later columns."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if "move" not in {row[1] for row in self.db.execute("PRAGMA table_info(exports)")}:
                self.db.execute("ALTER TABLE exports ADD COLUMN move INTEGER NOT NULL DEFAULT 0")
            if not self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='download_jobs'").fetchone():
                return
            ready = {row[0] for row in self.db.execute("SELECT video_id FROM audio WHERE state='ready'")}
            for identifier, state, error, created, raw in self.db.execute("""SELECT j.collection_id, j.state, j.error, j.created, c.body
                    FROM download_jobs j JOIN collections c ON c.id=j.collection_id""").fetchall():
                self.db.execute("INSERT OR IGNORE INTO collection_jobs VALUES (?, ?, ?, ?)", (identifier, int(state == "cancelled"), int(state in {"complete", "partial"}), created))
                if state in {"queued", "downloading", "failed"}:
                    self._queue(json.loads(raw), ready, created, "failed" if state == "failed" else "queued", error if state == "failed" else "")
            self.db.execute("DROP TABLE download_jobs")

    def _queue(self, body, ready, when, state="queued", error=""):
        """Queue the collection's missing songs. A song that is already queued keeps its place."""
        self.db.executemany("""INSERT INTO song_jobs VALUES (?, ?, 0, ?, ?, ?, ?)
            ON CONFLICT(video_id) DO UPDATE SET state=excluded.state, fraction=0, error=excluded.error,
                queued=excluded.queued, position=excluded.position, track=excluded.track
            WHERE song_jobs.state IN ('failed', 'cancelled')""",
            [(track["videoId"], state, error, when, index, json.dumps(track)) for index, track in enumerate(body["items"])
             if VIDEO_ID.fullmatch(track["videoId"]) and track.get("available", True)
             and (track["videoId"] not in ready or self._wants_video(track))])

    def _wants_video(self, track):
        """A song whose music video was asked for and isn't downloaded yet."""
        return (bool(track.get("withVideo")) and has_video(track) and self.media.video_ready(track["videoId"]) is None
                and not self.db.execute("SELECT 1 FROM video_skipped WHERE video_id=?", (track["videoId"],)).fetchone())

    def _verified(self, body):
        return {video_id for video_id in {track["videoId"] for track in body["items"]} if VIDEO_ID.fullmatch(video_id) and self.media.ready(video_id)}

    def _prune(self):
        """Drop jobs no collection holds, and stop songs only cancelled collections still want."""
        self.db.execute("DELETE FROM song_jobs WHERE video_id NOT IN (SELECT video_id FROM media_refs)")
        self.db.execute("""UPDATE song_jobs SET state='cancelled', fraction=0, error=? WHERE state IN ('queued', 'downloading')
            AND video_id NOT IN (SELECT r.video_id FROM media_refs r JOIN collection_jobs j ON j.collection_id=r.collection_id WHERE j.cancelled=0)""", (CANCELLED,))

    def recover(self):
        from PySide6.QtCore import QLockFile

        lock = QLockFile(str(self.root / "transfer.lock"))
        lock.setStaleLockTime(0)
        if lock.tryLock(0):
            try:
                with self.db:
                    self.db.execute("UPDATE song_jobs SET state='queued', fraction=0 WHERE state='downloading'")
                    self.db.execute("UPDATE exports SET state='pending' WHERE state='saving'")
                self._collect_garbage()
            finally:
                lock.unlock()

    def rotate_smart(self, tracks, budget):
        """Keep the automatic playlist separate from everything selected by hand."""
        items, remaining = [], budget
        for source in tracks:
            track = clean_track(source)
            key = track["videoId"]
            if not track["available"] or self.db.execute(
                    "SELECT 1 FROM media_refs WHERE video_id=? AND collection_id<>?", (key, SMART_KEY)).fetchone():
                continue
            ready = self.db.execute("SELECT bytes FROM audio WHERE video_id=? AND state='ready'", (key,)).fetchone()
            if ready:
                if ready[0] > remaining:
                    continue
                remaining -= ready[0]
            track["withVideo"] = False
            items.append(track)
        if not items or budget <= 0:
            self.remove(SMART_KEY)
            return
        self.schedule({"kind": "playlist", "id": "local:smart", "title": "Smart downloads",
                       "items": items, "thumbnail": "", "smartBytes": budget})

    def smart_room(self, video_id):
        row = self.db.execute("""SELECT body FROM collections WHERE id=? AND
                (SELECT count(*) FROM media_refs WHERE video_id=?)=1 AND
                EXISTS (SELECT 1 FROM media_refs WHERE collection_id=? AND video_id=?)""",
                (SMART_KEY, video_id, SMART_KEY, video_id)).fetchone()
        if not row:
            return None
        used = self.db.execute("""SELECT coalesce(sum(bytes), 0) FROM audio JOIN media_refs USING(video_id)
                WHERE collection_id=? AND state='ready'""", (SMART_KEY,)).fetchone()[0]
        return json.loads(row[0])["smartBytes"] - used

    def limit_smart(self, video_id, size):
        """Stop the rotation at the byte cap, leaving shared jobs and completed music intact."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            room = self.smart_room(video_id)
            if room is None or size <= room:
                return
            body = self.collection(SMART_KEY)
            ready = {row[0] for row in self.db.execute("""SELECT video_id FROM audio JOIN media_refs USING(video_id)
                    WHERE collection_id=? AND state='ready'""", (SMART_KEY,))}
            body["items"] = [track for track in body["items"] if track["videoId"] in ready]
            if body["items"]:
                self.db.execute("UPDATE collections SET body=? WHERE id=?", (json.dumps(body), SMART_KEY))
                self._release_old(SMART_KEY, body)
            else:
                self.db.execute("DELETE FROM collections WHERE id=?", (SMART_KEY,))
                self._prune()
        self._collect_garbage()
        raise DownloadCancelled(CANCELLED)

    def schedule(self, body, files="", move=False, videos=False):
        identifier = body["kind"] + ":" + body["id"]
        for track in body["items"]:
            track["withVideo"] = bool(videos or track.get("withVideo")) and has_video(track)
        if videos:
            # Asking for videos again tries any that couldn't be downloaded before.
            self.db.executemany("DELETE FROM video_skipped WHERE video_id=?", [(track["videoId"],) for track in body["items"]])
        previous = self.db.execute("SELECT body FROM collections WHERE id=?", (identifier,)).fetchone()
        if previous:
            old = json.loads(previous[0])
            for key in ("thumbnail", "localThumbnail", "largeThumbnail", "artworkVariants"):
                body[key] = body.get(key) or old.get(key, "")
            old_tracks = {track["videoId"]: track for track in old["items"]}
            for track in body["items"]:
                before = old_tracks.get(track["videoId"], {})
                for key in ("thumbnail", "localThumbnail", "largeThumbnail", "artworkVariants"):
                    track[key] = track.get(key) or before.get(key, "")
        ready, now = self._verified(body), time.time()
        with self.db:
            self.db.execute("INSERT INTO collections VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET body=excluded.body", (identifier, json.dumps(body)))
            self.db.execute("INSERT OR REPLACE INTO collection_jobs VALUES (?, 0, 0, ?)", (identifier, now))
            # Retain the previous snapshot's files until its replacement completes.
            self.db.executemany("INSERT OR IGNORE INTO media_refs VALUES (?, ?)", [(identifier, track["videoId"]) for track in body["items"] if VIDEO_ID.fullmatch(track["videoId"])])
            self._queue(body, ready, now)
            if identifier == SMART_KEY and previous:
                self._release_old(identifier, body)
        if identifier == SMART_KEY and previous:
            self._collect_garbage()
        if files:
            self.request_files(identifier, files, move)
        return identifier

    # Audio files saved to a folder the person chose, after a collection's songs are downloaded.
    # With move, the download is kept as those files alone and Tubify's private copies are deleted.
    def request_files(self, identifier, folder, move=False):
        if not self.db.execute("SELECT 1 FROM collections WHERE id=?", (identifier,)).fetchone():
            raise DownloadError("This download was removed. Choose the music again.")
        with self.db:
            self.db.execute("""INSERT INTO exports VALUES (?, ?, 'pending', 0, '', ?) ON CONFLICT(collection_id)
                DO UPDATE SET folder=excluded.folder, state='pending', saved=0, error='', move=max(move, excluded.move)""",
                            (identifier, str(folder), int(bool(move))))

    def export(self, identifier):
        row = self.db.execute("SELECT folder, state, saved, error, move FROM exports WHERE collection_id=?", (identifier,)).fetchone()
        return dict(zip(("folder", "state", "saved", "error", "move"), row)) if row else None

    def convert(self, style, folder=""):
        """Keep every download as audio files in folder, or as private copies inside Tubify.

        Becoming files reuses each private copy, so nothing is downloaded again. Coming back
        copies each file into Tubify and leaves the person's files where they are.
        """
        with self.db:
            if style == "files":
                self.db.execute("DELETE FROM internalize")
                for (identifier,) in self.db.execute("SELECT id FROM collections WHERE id<>?", (SMART_KEY,)).fetchall():
                    self.db.execute("""INSERT INTO exports VALUES (?, ?, 'pending', 0, '', 1) ON CONFLICT(collection_id)
                        DO UPDATE SET folder=excluded.folder, state='pending', saved=0, error='', move=1""", (identifier, str(folder)))
            else:
                self.db.execute("DELETE FROM exports WHERE move=1 AND state NOT IN ('saved', 'saving')")
                self.db.execute("UPDATE exports SET move=0")
                self.db.execute("INSERT OR IGNORE INTO internalize SELECT video_id FROM audio WHERE external=1")

    def next_internalize(self, exclude=()):
        for (video_id,) in self.db.execute("SELECT video_id FROM internalize ORDER BY rowid"):
            if video_id not in exclude:
                return video_id
        return None

    def next_export(self, collection=None, exclude=()):
        """A collection whose files are still to save, once its songs are downloaded.

        Kept as audio files, a download that stopped short (failed, or needing repair) still saves
        the songs it has, so none stay inside Tubify; a retry saves the rest once they download.
        """
        jobs, ready = self._jobs(), {}
        for identifier, raw, move in self.db.execute("""SELECT c.id, c.body, e.move FROM exports e JOIN collections c ON c.id=e.collection_id
                WHERE e.state='pending' ORDER BY c.rowid""").fetchall():
            if identifier not in exclude and (collection is None or identifier == collection):
                state = self._summary(json.loads(raw), 0, jobs, ready)["state"]
                if state == "complete" or (move and state in {"failed", "damaged"}):
                    return identifier
        return None

    def set_export(self, identifier, state, saved=None, error=""):
        with self.db:
            if saved is None:
                return self.db.execute("UPDATE exports SET state=?, error=? WHERE collection_id=?", (state, error, identifier)).rowcount == 1
            return self.db.execute("UPDATE exports SET state=?, saved=?, error=? WHERE collection_id=?", (state, saved, error, identifier)).rowcount == 1

    def saved_file(self, video_id, folder):
        row = self.db.execute("SELECT path FROM saved_files WHERE video_id=? AND folder=?", (video_id, str(folder))).fetchone()
        return row[0] if row and Path(row[0]).is_file() else None

    def adopt(self, identifier, video_id, path):
        """While this download is still kept as audio files, play the song from the person's file
        and delete Tubify's private copy. Checked and switched in one step, so switching back to
        Tubify at the same moment can't leave a song outside Tubify without copying it back."""
        path = Path(path).absolute()
        if path.resolve().is_relative_to(self.root) or not path.is_file():
            return False
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if not self.db.execute("SELECT 1 FROM exports WHERE collection_id=? AND move=1", (identifier,)).fetchone():
                return False
            row = self.db.execute("SELECT path, external FROM audio WHERE video_id=?", (video_id,)).fetchone()
            self.db.execute("INSERT OR REPLACE INTO audio (video_id, path, bytes, state, external) VALUES (?, ?, ?, 'ready', 1)",
                            (video_id, str(path), path.stat().st_size))
            old = (self.root / row[0]).resolve() if row and not row[1] else None
            if old is not None and old.is_relative_to(self.root / "audio"):
                self._unlink(old)
        return True

    def _delete_saved(self, video_id, folder, path):
        """Delete one audio file Tubify saved, then any folders that left empty inside folder."""
        recorded, folder, target = str(folder), Path(folder).absolute(), Path(path).absolute()
        if not target.resolve().is_relative_to(folder.resolve()) or target.resolve().is_relative_to(self.root):
            return False
        try:
            target.unlink(missing_ok=True)
        except OSError:
            return False
        self.db.execute("DELETE FROM saved_files WHERE video_id=? AND folder=?", (video_id, recorded))
        self.db.execute("DELETE FROM audio WHERE video_id=? AND external=1 AND path=?", (video_id, str(target)))
        parent = target.parent
        while parent != folder and parent.is_relative_to(folder):
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent
        return True

    def _still_needed(self, video_id, path, leaving):
        """True when a song plays from this file and a download that isn't being removed holds it.

        That includes a download kept in Tubify whose song hasn't been copied back yet: the file
        is still its only copy.
        """
        if not self.db.execute("SELECT 1 FROM audio WHERE video_id=? AND external=1 AND path=?",
                               (video_id, str(Path(path).absolute()))).fetchone():
            return False
        holders = {row[0] for row in self.db.execute("SELECT collection_id FROM media_refs WHERE video_id=?", (video_id,))}
        return bool(holders - set(leaving))

    def delete_files(self, identifier):
        """Delete the audio files Tubify saved for this download.

        A download kept as audio files has nothing left afterwards, so it is removed too.
        A file another such download still plays from is kept.
        """
        export = self.export(identifier)
        if not export:
            return 0
        body, deleted = self.collection(identifier), 0
        with self.db:
            for video_id in {track["videoId"] for track in body["items"]}:
                row = self.db.execute("SELECT path FROM saved_files WHERE video_id=? AND folder=?", (video_id, export["folder"])).fetchone()
                if not row:
                    continue
                leaving = {identifier} if export["move"] else set()
                if not self._still_needed(video_id, row[0], leaving) and self._delete_saved(video_id, export["folder"], row[0]):
                    deleted += 1
            self.db.execute("DELETE FROM exports WHERE collection_id=?", (identifier,))
        if export["move"]:
            self.remove(identifier)
        return deleted

    def delete_all_files(self):
        """Delete every audio file Tubify saved, removing downloads that were kept only as files."""
        deleted = 0
        with self.db:
            moved = [row[0] for row in self.db.execute("SELECT collection_id FROM exports WHERE move=1")]
            for video_id, folder, path in self.db.execute("SELECT video_id, folder, path FROM saved_files").fetchall():
                if not self._still_needed(video_id, path, moved):
                    deleted += self._delete_saved(video_id, folder, path)
            self.db.execute("DELETE FROM exports")
            for identifier in moved:
                self.db.execute("DELETE FROM collections WHERE id=?", (identifier,))
            self._prune()
        self._collect_garbage()
        return deleted

    def record_saved(self, video_id, folder, path):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO saved_files VALUES (?, ?, ?)", (video_id, str(folder), str(path)))

    def collection(self, identifier):
        row = self.db.execute("SELECT body FROM collections WHERE id=?", (identifier,)).fetchone()
        if not row:
            raise DownloadError("This download was removed. Choose the music again.")
        return json.loads(row[0])

    def update_body(self, identifier, body):
        from ..artwork.large_artwork import local_image
        from ..artwork.artwork_sources import quality

        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            current = self.db.execute("SELECT body FROM collections WHERE id=?", (identifier,)).fetchone()
            if not current:
                return
            previous = {track["videoId"]: track for track in json.loads(current[0])["items"]}
            for track in body["items"]:
                old = previous.get(track["videoId"], {})
                before = local_image(self._artwork_uri(old.get("localThumbnail", "")))
                after = local_image(self._artwork_uri(track.get("localThumbnail", "")))
                if quality(before) > quality(after):
                    track["localThumbnail"] = before["url"]
                apply_artwork(track, media_variants(track) + media_variants(old))
            self.db.execute("UPDATE collections SET body=? WHERE id=?", (json.dumps(body), identifier))

    def state(self, identifier):
        row = self.db.execute("""SELECT c.body, j.cancelled FROM collections c JOIN collection_jobs j ON c.id=j.collection_id
            WHERE c.id=?""", (identifier,)).fetchone()
        return self._summary(json.loads(row[0]), row[1], self._jobs(), {})["state"] if row else "removed"

    def _jobs(self):
        return {row[0]: row[1:] for row in self.db.execute("SELECT video_id, state, fraction, error FROM song_jobs")}

    def _summary(self, body, cancelled, jobs, ready):
        """A collection's state from its songs; ready caches media.ready across collections."""
        needed = done = unavailable = 0
        fraction, states, errors = 0., set(), []
        for track in body["items"]:
            video_id = track["videoId"]
            if video_id not in ready:
                ready[video_id] = bool(VIDEO_ID.fullmatch(video_id)) and self.media.ready(video_id) is not None
            if ready[video_id]:
                needed, done = needed + 1, done + 1
                continue
            if not track.get("available", True) or not VIDEO_ID.fullmatch(video_id):
                unavailable += 1
                continue
            needed += 1
            job = jobs.get(video_id)
            states.add(job[0] if job else "missing")
            if job and job[0] == "downloading":
                fraction = max(fraction, job[1])
            if job and job[0] == "failed" and job[2]:
                errors.append(job[2])
        if done == needed:
            state = "complete"
        elif cancelled:
            state = "cancelled"
        else:
            state = next((value for value in ("downloading", "queued", "failed", "cancelled") if value in states), "damaged")
        error = errors[0] if state == "failed" and errors else CANCELLED if state == "cancelled" else f"{unavailable} unavailable songs were skipped." if state == "complete" and unavailable else ""
        return {"state": state, "ready": done, "total": len(body["items"]), "progress": (done + fraction) / max(1, needed), "error": error}

    def cancel(self, identifier):
        with self.db:
            self.db.execute("UPDATE collection_jobs SET cancelled=1 WHERE collection_id=?", (identifier,))
            self.db.execute("UPDATE exports SET state='cancelled' WHERE collection_id=? AND state IN ('pending', 'saving')", (identifier,))
            self._prune()

    def retry(self, identifier):
        body = self.collection(identifier)
        ready = self._verified(body)
        with self.db:
            self.db.execute("UPDATE collection_jobs SET cancelled=0, finished=0 WHERE collection_id=?", (identifier,))
            self.db.execute("UPDATE exports SET state='pending', error='' WHERE collection_id=? AND (state IN ('failed', 'cancelled') OR move=1)", (identifier,))
            self._queue(body, ready, time.time())

    def stop(self, message=STOPPED):
        """Mark the song a lost transfer was downloading as failed so it can be retried."""
        with self.db:
            self.db.execute("UPDATE song_jobs SET state='failed', fraction=0, error=? WHERE state='downloading'", (message,))
            self.db.execute("UPDATE exports SET state='failed', error=? WHERE state='saving'", (message,))

    def _release_old(self, identifier, body):
        videos = {track["videoId"] for track in body["items"]}
        old = self.db.execute("SELECT video_id FROM media_refs WHERE collection_id=?", (identifier,)).fetchall()
        self.db.executemany("DELETE FROM media_refs WHERE collection_id=? AND video_id=?", [(identifier, row[0]) for row in old if row[0] not in videos])
        self._prune()

    def complete(self, identifier):
        with self.db:
            self._release_old(identifier, self.collection(identifier))
            self.db.execute("UPDATE collection_jobs SET finished=1 WHERE collection_id=?", (identifier,))
        self._collect_garbage()

    def remove(self, identifier, files=False):
        if files and self.export(identifier):
            # Its files go first, while the download still says which ones Tubify saved.
            if (self.export(identifier) or {}).get("move"):
                return self.delete_files(identifier)
            self.delete_files(identifier)
        with self.db:
            self.db.execute("DELETE FROM collections WHERE id=?", (identifier,))
            self._prune()
        self._collect_garbage()

    def next_song(self, collection=None, exclude=()):
        """The next queued song as (videoId, track), optionally only from one collection."""
        query, values = "SELECT video_id, track FROM song_jobs WHERE state='queued'", ()
        if collection:
            query, values = query + " AND video_id IN (SELECT video_id FROM media_refs WHERE collection_id=?)", (collection,)
        for video_id, track in self.db.execute(query + " ORDER BY queued, position", values):
            if video_id not in exclude:
                return video_id, json.loads(track)
        return None

    def unfinished(self, collection=None, exclude=()):
        """A collection whose songs are all here but whose cover and cleanup are still to do."""
        rows = self.db.execute("""SELECT c.id, c.body FROM collections c JOIN collection_jobs j ON c.id=j.collection_id
            WHERE j.finished=0 AND j.cancelled=0 ORDER BY j.created""").fetchall()
        jobs, ready = self._jobs(), {}
        for identifier, raw in rows:
            if identifier not in exclude and (collection is None or identifier == collection):
                if self._summary(json.loads(raw), 0, jobs, ready)["state"] == "complete":
                    return identifier
        return None

    def start_song(self, video_id):
        with self.db:
            return self.db.execute("UPDATE song_jobs SET state='downloading', fraction=0, error='' WHERE video_id=? AND state='queued'", (video_id,)).rowcount == 1

    def song_state(self, video_id):
        row = self.db.execute("SELECT state FROM song_jobs WHERE video_id=?", (video_id,)).fetchone()
        return row[0] if row else "removed"

    def song_progress(self, video_id, fraction):
        with self.db:
            self.db.execute("UPDATE song_jobs SET fraction=? WHERE video_id=? AND state='downloading'", (min(1., max(0., fraction)), video_id))

    def song_requeued(self, video_id):
        """Put a song back in the queue, keeping its place, after a failure that wasn't its own."""
        with self.db:
            self.db.execute("UPDATE song_jobs SET state='queued', fraction=0, error='' WHERE video_id=? AND state='downloading'", (video_id,))

    def retry_failed(self):
        """Queue every song and audio-file save that failed or went missing, across every download.

        Cancelled downloads stay cancelled; a song only they want is not queued again.
        """
        now = time.time()
        # Checking files can mark one damaged, which writes too, so it happens before the update.
        bodies = [json.loads(raw) for (raw,) in self.db.execute("""SELECT c.body FROM collections c
            JOIN collection_jobs j ON c.id=j.collection_id WHERE j.cancelled=0 ORDER BY j.created""").fetchall()]
        ready = [self._verified(body) for body in bodies]
        with self.db:
            for body, verified in zip(bodies, ready):
                self._queue(body, verified, now)
            self.db.execute("UPDATE exports SET state='pending', error='' WHERE state='failed'")
            self._prune()

    def song_failed(self, video_id, message):
        with self.db:
            self.db.execute("UPDATE song_jobs SET state='failed', fraction=0, error=? WHERE video_id=? AND state='downloading'", (message, video_id))

    def song_done(self, video_id, art=""):
        """Finish a song's job and give every collection holding it the cached cover."""
        from ..artwork.large_artwork import local_image
        from ..artwork.artwork_sources import quality

        new = quality(local_image(self._artwork_uri(art))) if art else 0
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.db.execute("DELETE FROM song_jobs WHERE video_id=?", (video_id,))
            if not art:
                return
            for identifier, raw in self.db.execute("""SELECT c.id, c.body FROM collections c JOIN media_refs r ON r.collection_id=c.id
                    WHERE r.video_id=?""", (video_id,)).fetchall():
                body, changed = json.loads(raw), False
                for track in body["items"]:
                    if track["videoId"] == video_id and new >= quality(local_image(self._artwork_uri(track.get("localThumbnail", "")))):
                        track["localThumbnail"], changed = art, True
                if changed:
                    self.db.execute("UPDATE collections SET body=? WHERE id=?", (json.dumps(body), identifier))

    def _unlink(self, path):
        path = Path(path).resolve()
        if not path.is_relative_to(self.root) or path.suffix == ".sqlite3":
            return
        try:
            path.unlink(missing_ok=True)
            self.db.execute("DELETE FROM pending_delete WHERE path=?", (str(path),))
        except OSError:
            self.db.execute("INSERT OR IGNORE INTO pending_delete VALUES (?)", (str(path),))

    def _collect_garbage(self):
        with self.db:
            rows = self.db.execute("SELECT video_id, path FROM audio WHERE video_id NOT IN (SELECT video_id FROM media_refs)").fetchall()
            for video_id, relative in rows:
                path = (self.root / relative).resolve()
                if path.is_relative_to(self.root / "audio"):
                    self._unlink(path)
                self.db.execute("DELETE FROM audio WHERE video_id=?", (video_id,))
            for video_id, relative in self.db.execute("SELECT video_id, path FROM video WHERE video_id NOT IN (SELECT video_id FROM media_refs)").fetchall():
                path = (self.root / relative).resolve()
                if path.is_relative_to(self.root / "video"):
                    self._unlink(path)
                self.db.execute("DELETE FROM video WHERE video_id=?", (video_id,))
            referenced = {row[0] for row in self.db.execute("SELECT video_id FROM media_refs")}
            staging = self.root / "staging"
            if staging.is_dir():
                for path in staging.iterdir():
                    video_id = path.name.split(".", 1)[0]
                    if VIDEO_ID.fullmatch(video_id) and video_id not in referenced:
                        self._unlink(path)
            images = set()
            for row in self.db.execute("SELECT body FROM collections"):
                body = json.loads(row[0])
                images.add(body.get("localThumbnail", ""))
                images.update(track.get("localThumbnail", "") for track in body["items"])
            protected = images | {(self.root / row[0]).resolve().as_uri() for row in self.db.execute("SELECT path FROM audio UNION ALL SELECT path FROM video")}
            for row in self.db.execute("SELECT path FROM pending_delete").fetchall():
                if Path(row[0]).resolve().as_uri() in protected:
                    self.db.execute("DELETE FROM pending_delete WHERE path=?", (row[0],))
                else:
                    self._unlink(row[0])
            art = self.root / "artwork"
            if art.is_dir():
                for path in art.iterdir():
                    if path.as_uri() not in images:
                        self._unlink(path)


    def status(self):
        jobs, ready = self._jobs(), {}
        collections, songs, collection_states = [], {}, {}
        track_states, track_progress, artwork = {}, {}, {}
        # Downloads that Retry Failed would pick up again.
        retryable = 0
        exports = {row[0]: dict(zip(("folder", "state", "saved", "error", "move"), row[1:])) for row in self.db.execute("SELECT collection_id, folder, state, saved, error, move FROM exports")}
        for identifier, raw, cancelled, created in self.db.execute("""SELECT c.id, c.body, j.cancelled, j.created
                FROM collections c JOIN collection_jobs j ON c.id=j.collection_id ORDER BY j.created DESC""").fetchall():
            body = json.loads(raw)
            summary = self._summary(body, cancelled, jobs, ready)
            if identifier in exports:
                summary["files"] = {**exports[identifier], "total": summary["ready"]}
            artwork[identifier] = self._artwork_uri(body.get("localThumbnail", ""))
            for track in body["items"]:
                video_id = track["videoId"]
                job = jobs.get(video_id)
                state = "ready" if ready[video_id] else job[0] if job else "unavailable" if not track.get("available", True) else "damaged"
                if track_states.get(video_id) in {None, "unavailable", "damaged"}:
                    track_states[video_id] = state
                if job and job[0] == "downloading":
                    track_progress[video_id] = job[1]
                local_art = self._artwork_uri(track.get("localThumbnail", ""))
                if local_art or video_id not in artwork:
                    artwork[video_id] = local_art
                if state != "unavailable" and VIDEO_ID.fullmatch(video_id):
                    if video_id in songs:
                        songs[video_id]["added"] = min(songs[video_id]["added"], created)
                    else:
                        songs[video_id] = {**{key: value for key, value in track.items() if key != "artworkVariants"},
                                           "thumbnail": local_art or track.get("thumbnail", ""), "added": created}
            collection_states[identifier] = summary["state"]
            if not cancelled and (summary["state"] in {"failed", "damaged"} or exports.get(identifier, {}).get("state") == "failed"):
                retryable += 1
            collections.append({"key": identifier, "id": body["id"], "kind": body["kind"], "title": body["title"],
                                "thumbnail": body.get("localThumbnail") or body.get("thumbnail", ""), "added": created, **summary})
        for video_id, song in songs.items():
            song["downloadState"] = track_states[video_id]
        queued = self.db.execute("SELECT video_id FROM song_jobs WHERE state='queued' ORDER BY queued, position LIMIT 1").fetchone()
        finishing = self.db.execute("SELECT 1 FROM collection_jobs WHERE finished=0 AND cancelled=0").fetchone()
        next_row = queued[0] if queued else ("finish" if finishing and self.unfinished() else "save" if self.next_export()
                                             else "internalize" if self.next_internalize() else None)
        # Music videos always stay inside Tubify, so they're counted apart from the songs.
        used = self.db.execute("SELECT coalesce(sum(bytes),0) FROM audio WHERE state='ready' AND external=0").fetchone()[0]
        videos = self.db.execute("SELECT coalesce(sum(bytes),0) FROM video").fetchone()[0]
        files =self.db.execute("SELECT coalesce(sum(bytes),0) FROM audio WHERE state='ready' AND external=1").fetchone()[0]
        return {"collections": collections, "songs": list(songs.values()), "collectionStates": collection_states,
                "trackStates": track_states, "trackProgress": track_progress, "artwork": artwork, "next": next_row, "retryable": retryable,
                "bytes": used, "videoBytes": videos, "fileBytes": files,"freeBytes": shutil.disk_usage(self.root).free,
                "savedFiles": self.db.execute("SELECT count(*) FROM saved_files").fetchone()[0]}

    def _artwork_uri(self, value):
        from PySide6.QtCore import QUrl

        if not isinstance(value, str):
            return ""
        try:
            url = QUrl(value)
            if url.isLocalFile():
                path = Path(url.toLocalFile()).resolve()
                if path.is_relative_to(self.root / "artwork") and path.is_file():
                    return value
        except (OSError, ValueError, RuntimeError):
            pass
        return ""

    def lookup(self, kind, identifier):
        key = kind + ":" + identifier
        if not self.db.execute("SELECT 1 FROM collections WHERE id=?", (key,)).fetchone():
            return {}
        return self.view(key)

    def view(self, identifier):
        body = self.collection(identifier)
        body["downloadKey"] = identifier
        body["trackCount"] = len(body["items"])
        body["duration"] = sum(track.get("duration", 0) for track in body["items"])
        body["cursor"] = None
        for track in body["items"]:
            ready = self.media.ready(track["videoId"])
            track["downloadState"] = "ready" if ready else "missing"
            track["available"] = bool(ready) or track.get("available", True)
            track["thumbnail"] = track.get("localThumbnail") or track.get("thumbnail", "")
        body["thumbnail"] = body.get("localThumbnail") or body.get("thumbnail", "")
        if body["kind"] == "album" and body["items"]:
            body["artists"] = body["items"][0].get("artists", [])
        return body

    def close(self):
        self.media.close()


class Downloads:
    def __init__(self, auth, data_dir, progress=None, extractor_factory=None, artwork_fetch=cache_artwork):
        self.auth, self.store = auth, DownloadStore(data_dir)
        self.notify = progress or (lambda value: None)
        self.extractor_factory, self.artwork_fetch = extractor_factory, artwork_fetch
        self._extractor, self._video_extractor, self._stack, self._hook = None, None, None, None

    def schedule(self, media, files="", move=False, videos=False):
        kind, identifier = media.get("kind", "song"), text(media.get("id") or media.get("videoId"))
        if kind not in {"song", "album", "playlist"} or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", identifier):
            raise DownloadError("Choose a song, album or playlist to download.")
        if kind == "song":
            tracks, title, art = [clean_track(media)], text(media.get("title")), text(media.get("thumbnail"))
            artwork = media_variants(media)
            if not tracks[0]["available"] and not self.store.media.ready(tracks[0]["videoId"]):
                raise DownloadError("This song is unavailable for download.")
        else:
            client = self.auth.catalog()
            raw = client.get_album(identifier) if kind == "album" else client.get_playlist(identifier, limit=None)
            title, art = text(raw.get("title")), thumbnail(raw.get("thumbnails"))
            artwork = media_variants({"artworkVariants": raw.get("thumbnails", [])})
            tracks = items(raw.get("tracks", []), "song")
            for track in tracks:
                track["thumbnail"] = track["thumbnail"] or art
                if kind == "album":
                    track["album"] = {"id": identifier, "name": title}
                    apply_artwork(track, media_variants(track) + artwork)
                    if not track["artist"]:
                        track["artists"] = raw.get("artists") or []
                        track["artist"] = " • ".join(text(a.get("name")) for a in track["artists"])
            tracks = [clean_track(track) for track in tracks]
        if not tracks or not title:
            raise DownloadError("This collection has no music available to download.")
        body = {"kind": kind, "id": identifier, "title": title, "thumbnail": art if art.startswith("https://") else "", "items": tracks}
        apply_artwork(body, artwork)
        return self.store.schedule(body, files, move, videos)

    def schedule_all(self, playlists, files="", move=False, videos=False):
        """Queue every playlist that is not already queued or downloaded, in one request."""
        scheduled, failed = 0, 0
        for media in playlists:
            if not isinstance(media, dict):
                continue
            key = "playlist:" + text(media.get("id"))
            if self.store.state(key) in {"queued", "downloading", "complete"}:
                if files and not self.store.export(key):
                    # Already downloaded, but its files weren't saved yet.
                    self.store.request_files(key, files, move)
                continue
            try:
                self.schedule({**media, "kind": "playlist"}, files, move, videos)
                scheduled += 1
            except Exception:
                # One unavailable or empty playlist must not stop the rest of the library.
                failed += 1
            # Lets the view start transfers as soon as each playlist is queued.
            self.notify({"scheduled": scheduled, "failed": failed})
        return {"scheduled": scheduled, "failed": failed}

    def run_queue(self, identifier=None):
        """Download every queued song, then finish collections that are whole, in this one process.

        Starting a new worker process for each collection made a long queue (such as a
        whole library) relaunch the app over and over, which slowed the machine down.
        A song that fails is marked on its job and the rest of the queue carries on.
        """
        return self._drain()

    def run(self, identifier):
        """Download one collection's queued songs; the first failure stops and is raised."""
        if self.store.state(identifier) in {"cancelled", "removed"}:
            raise DownloadCancelled(CANCELLED)
        return self._drain(identifier)

    def _drain(self, collection=None):
        from PySide6.QtCore import QLockFile

        lock = QLockFile(str(self.store.root / "transfer.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(0):
            raise DownloadBlocked("Another download is running. Wait for it to finish and retry.")
        attempted, finished, exported, copied = set(), set(), set(), set()
        failures = 0
        try:
            for folder in ("staging", "audio", "video"):
                (self.store.root / folder).mkdir(exist_ok=True, mode=0o700)
            with ExitStack() as stack:
                self._stack = stack
                while True:
                    job = self.store.next_song(collection, attempted)
                    if job:
                        attempted.add(job[0])
                        try:
                            self._download(*job)
                            failures = 0
                        except DownloadCancelled:
                            if collection:
                                raise
                        except DownloadBlocked:
                            raise
                        except DownloadError:
                            # The failure is recorded on that song and the rest of the queue continues,
                            # unless several in a row failed: those usually share a cause, so stop there.
                            failures += 1
                            if collection:
                                raise
                            if failures >= FAILURE_LIMIT:
                                raise DownloadPaused(PAUSED) from None
                        continue
                    identifier = self.store.unfinished(collection, finished)
                    if identifier is not None:
                        finished.add(identifier)
                        self._finish(identifier)
                        continue
                    identifier = self.store.next_export(collection, exported)
                    if identifier is not None:
                        exported.add(identifier)
                        self._save_files(identifier)
                        continue
                    video_id = None if collection else self.store.next_internalize(copied)
                    if video_id is None:
                        break
                    copied.add(video_id)
                    self._internalize(video_id)
        finally:
            self._extractor, self._video_extractor, self._stack, self._hook = None, None, None, None
            lock.unlock()
        # Songs finished after their collection was removed are not kept.
        self.store._collect_garbage()
        return self.store.status()

    def _open_extractor(self, video=False):
        if video:
            if self._video_extractor is None:
                self._video_extractor = self._new_extractor({"format": VIDEO_DOWNLOAD_FORMAT, "outtmpl": str(self.store.root / "staging" / "%(id)s.video.%(ext)s")})
            return self._video_extractor
        if self._extractor is None:
            self._extractor = self._new_extractor({})
        return self._extractor

    def _new_extractor(self, overrides):
        if self.auth.session is None:
            self.auth.restore()
        if self.auth.session is None:
            raise DownloadBlocked("Reconnect YouTube Music to finish this download. Completed songs were kept.")
        from yt_dlp import YoutubeDL

        staging = self.store.root / "staging"
        options = extractor_options(staging)
        options.update(outtmpl=str(staging / "%(id)s.%(ext)s"), noplaylist=True, continuedl=True,
                       progress_hooks=[lambda value: self._hook(value)], cachedir=str(self.store.root / "extractor-cache"))
        options.update(overrides)
        extractor = self._stack.enter_context((self.extractor_factory or YoutubeDL)(options))
        for cookie in self.auth.session.cookie_jar():
            extractor.cookiejar.set_cookie(cookie)
        return extractor

    def _download(self, video_id, track):
        if not self.store.start_song(video_id):
            raise DownloadCancelled(CANCELLED)
        staging, audio = self.store.root / "staging", self.store.root / "audio"
        last_progress = [0.]
        room = self.store.smart_room(video_id)

        def report(fraction=0., byte_count=0):
            self.store.song_progress(video_id, fraction)
            self.notify({"videoId": video_id, "fraction": fraction, "bytes": max(0, int(byte_count))})

        def hook(value):
            if self.store.song_state(video_id) != "downloading":
                raise DownloadCancelled(CANCELLED)
            if room is not None:
                size = max(value.get("total_bytes") or 0, value.get("downloaded_bytes") or 0)
                if size > room:
                    self.store.limit_smart(video_id, size)
            now = time.monotonic()
            if now - last_progress[0] >= 0.5:
                downloaded = value.get("downloaded_bytes") or 0
                size = value.get("total_bytes") or value.get("total_bytes_estimate") or 0
                report(min(0.99, downloaded / size) if size else 0, downloaded)
                last_progress[0] = now

        self._hook = hook
        try:
            report()
            if not self.store.media.ready(video_id):
                info = self._open_extractor().extract_info("https://www.youtube.com/watch?v=" + video_id, download=True)
                if not info or info.get("id") != video_id or info.get("ext") not in EXTENSIONS or info.get("vcodec") != "none":
                    raise DownloadError("No supported audio-only format was downloaded for this song.")
                temporary = staging / (video_id + "." + info["ext"])
                try:
                    if room is not None:
                        self.store.limit_smart(video_id, temporary.stat().st_size)
                    self.store.media.publish(video_id, temporary, audio / temporary.name)
                except (ProbeError, subprocess.CalledProcessError, ValueError):
                    temporary.unlink(missing_ok=True)
                    raise DownloadError("Downloaded audio failed validation. Retry to download this song again.") from None
                with self.store.db:
                    for partial in staging.glob(video_id + ".*"):
                        self.store._unlink(partial)
            if self.store._wants_video(track):
                self._download_video(video_id)
            from ..artwork.artwork_sources import download_cover
            art = self.artwork_fetch(download_cover(track), self.store.root / "artwork")
            self.store.song_done(video_id, art)
            self.notify({"videoId": video_id, "fraction": 1., "done": True})
        except DownloadCancelled:
            raise
        except Exception as error:
            if self.store.song_state(video_id) != "downloading":
                raise DownloadCancelled(CANCELLED) from None
            message = "The download failed. Check your connection, available space and account, then retry. Completed songs were kept."
            failure = DownloadError
            paused = "" if isinstance(error, DownloadError) else transient_reason(error)
            if paused:
                # Not this song's fault: it goes back in the queue with the rest.
                try:
                    self.store.song_requeued(video_id)
                except sqlite3.Error:
                    pass
                raise DownloadPaused(paused) from None
            if getattr(error, "errno", None) == errno.ENOSPC or getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL:
                message, failure = "The disk is full. Free space and retry. Completed songs were kept.", DownloadBlocked
            elif isinstance(error, DownloadError):
                message, failure = str(error), type(error)
            try:
                self.store.song_failed(video_id, message)
            except sqlite3.Error:
                pass
            raise failure(message) from None

    def _download_video(self, video_id):
        """Download the music video's picture. A video that can't be downloaded leaves the song as it is."""
        staging = self.store.root / "staging"
        try:
            info = self._open_extractor(video=True).extract_info("https://www.youtube.com/watch?v=" + video_id, download=True)
            if not info or info.get("id") != video_id or info.get("ext") not in VIDEO_EXTENSIONS or info.get("vcodec") in {None, "none"}:
                return
            temporary = staging / (video_id + ".video." + info["ext"])
            if temporary.is_file() and temporary.stat().st_size > 0:
                self.store.media.publish_video(video_id, temporary, self.store.root / "video" / (video_id + "." + info["ext"]))
        except (DownloadCancelled, DownloadBlocked):
            raise
        except Exception as error:
            if getattr(error, "errno", None) == errno.ENOSPC:
                raise DownloadBlocked("The disk is full. Free space and retry. Completed songs were kept.") from None
            if self.store.song_state(video_id) != "downloading":
                raise DownloadCancelled(CANCELLED) from None
            # Not tried again on every retry; refreshing the download with videos on tries once more.
            with self.store.db:
                self.store.db.execute("INSERT OR IGNORE INTO video_skipped VALUES (?)", (video_id,))
        finally:
            with self.store.db:
                for partial in staging.glob(video_id + ".video.*"):
                    self.store._unlink(partial)

    def _save_files(self, identifier):
        """Copy a downloaded collection's songs into the chosen folder as tagged audio files."""
        from PySide6.QtCore import QUrl

        export = self.store.export(identifier)
        if not export or not self.store.set_export(identifier, "saving", 0):
            return
        folder, body = export["folder"], self.store.collection(identifier)
        numbered, saved = body["kind"] == "album", 0
        for index, track in enumerate(body["items"]):
            if (self.store.export(identifier) or {}).get("state") != "saving":
                return
            video_id = track["videoId"]
            source = self.store.media.ready(video_id) if VIDEO_ID.fullmatch(video_id) else None
            if source is None:
                continue
            path = self.store.saved_file(video_id, folder)
            if not path:
                art = self.store._artwork_uri(track.get("localThumbnail", "")) or self.store._artwork_uri(body.get("localThumbnail", ""))
                try:
                    path = saved_files.save(source, track, folder, index + 1 if numbered else 0, QUrl(art).toLocalFile() if art else "")
                except saved_files.SaveError as error:
                    self.store.set_export(identifier, "failed", saved, str(error))
                    self.notify({"collection": identifier, "done": True})
                    return
                except OSError as error:
                    full = getattr(error, "errno", None) == errno.ENOSPC
                    message = "The disk is full. Free space and retry. Saved files were kept." if full else "Audio files couldn't be saved. Retry."
                    self.store.set_export(identifier, "failed", saved, message)
                    if full:
                        raise DownloadBlocked(message) from None
                    return
                self.store.record_saved(video_id, folder, path)
            self.store.adopt(identifier, video_id, path)
            saved += 1
            self.store.set_export(identifier, "saving", saved)
            self.notify({"collection": identifier, "saved": saved})
        self.store.set_export(identifier, "saved", saved)
        self.notify({"collection": identifier, "filesSaved": folder, "done": True})

    def _internalize(self, video_id):
        """Copy the person's audio file back into Tubify, leaving their file where it is."""
        # A file that can't be copied stays where it is and keeps playing from there; only a full
        # disk keeps the song queued, so freeing space and retrying finishes the copy.
        source = self.store.media.external(video_id)
        temporary = None
        try:
            if source is not None and self.store.media.ready(video_id):
                staging, audio = self.store.root / "staging", self.store.root / "audio"
                temporary = staging / (video_id + source.suffix.lower())
                shutil.copyfile(source, temporary)
                self.store.media.publish(video_id, temporary, audio / temporary.name)
        except OSError as error:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
            if getattr(error, "errno", None) == errno.ENOSPC:
                raise DownloadBlocked("The disk is full. Free space and retry. Your audio files were kept.") from None
        except (ProbeError, subprocess.CalledProcessError, ValueError):
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        with self.store.db:
            self.store.db.execute("DELETE FROM internalize WHERE video_id=?", (video_id,))
        self.notify({"videoId": video_id, "fraction": 1., "done": True})

    def _finish(self, identifier):
        """Save the cover and any missing song covers once every song of a collection is here."""
        from ..artwork.artwork_sources import download_cover
        if identifier == SMART_KEY:
            self.store.complete(identifier)
            self.notify({"collection": identifier, "done": True})
            return
        body, folder = self.store.collection(identifier), self.store.root / "artwork"
        for track in body["items"]:
            if not self.store._artwork_uri(track.get("localThumbnail", "")) and self.store.media.ready(track["videoId"]):
                track["localThumbnail"] = self.artwork_fetch(download_cover(track), folder) or track.get("localThumbnail", "")
        art = self.artwork_fetch(download_cover(body), folder)
        if art:
            body["localThumbnail"] = art
        self.store.update_body(identifier, body)
        self.store.complete(identifier)
        self.notify({"collection": identifier, "done": True})

    def close(self):
        self.store.close()
