"""Named listening sessions, read only when the listener opens saved queues."""

from contextlib import closing
import json
import sqlite3

from .queue import Queue


LIMIT = 10
MAX_BYTES = 4 * 1024 * 1024
TRACK_FIELDS = {
    "kind", "id", "videoId", "title", "artist", "artists", "album", "duration", "thumbnail", "largeThumbnail",
    "videoType", "available", "explicit", "rating", "inLibrary", "local", "localId", "path", "albumName", "albumArtist",
}


class SavedQueues:
    def __init__(self, folder):
        self.path = folder / "saved-queues.sqlite3"

    def names(self):
        if not self.path.is_file():
            return []
        with closing(sqlite3.connect(self.path)) as db:
            return [name for name, in db.execute("SELECT name FROM queues ORDER BY rowid DESC")]

    def save(self, name, queue, position, context):
        if not queue.current:
            return "Choose a song first."
        if not name or len(name) > 60:
            return "Enter a name with up to 60 characters."
        if len(queue.source) + len(queue.manual) > 5000:
            return "Save a queue with up to 5,000 songs."
        value = queue.snapshot(position)
        value["entries"] = [
            {**entry, "track": {key: field for key, field in entry["track"].items() if key in TRACK_FIELDS}}
            for entry in value["entries"]
        ]
        body = json.dumps({**value, "context": context}, separators=(",", ":"))
        if len(body) > MAX_BYTES:
            return "This queue is too large to save. Try a shorter queue."
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path.touch(mode=0o600)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS queues (name TEXT PRIMARY KEY COLLATE NOCASE, body TEXT NOT NULL)")
            if db.execute("SELECT 1 FROM queues WHERE name=?", (name,)).fetchone():
                return "That name is already in use."
            if db.execute("SELECT COUNT(*) FROM queues").fetchone()[0] >= LIMIT:
                return f"Remove a saved queue first. You can keep up to {LIMIT}."
            db.execute("INSERT INTO queues VALUES (?, ?)", (name, body))
        return ""

    def load(self, name):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT body FROM queues WHERE name=? AND length(body)<=?", (name, MAX_BYTES)).fetchone()
        value = json.loads(row[0]) if row else {}
        queue = Queue()
        position = queue.restore(value) if isinstance(value, dict) else 0
        if not queue.current or not isinstance(value.get("context"), dict):
            raise ValueError("Invalid saved queue")
        return queue, position, value["context"]

    def remove(self, name):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM queues WHERE name=?", (name,))
