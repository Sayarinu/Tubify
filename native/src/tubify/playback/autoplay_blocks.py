"""Local exclusions for the radio that follows a queue."""

import json

from ..util import atomic_write


def artist_key(artist):
    identifier = artist.get("id")
    name = str(artist.get("name") or artist.get("title") or "").strip()
    return "artist:" + str(identifier) if identifier else "name:" + name.casefold() if name else ""


def artist_keys(media):
    if media.get("kind") == "artist":
        return [artist_key(media)]
    artists = [artist_key(row) for row in media.get("artists") or [] if isinstance(row, dict)]
    return [key for key in artists if key] or [artist_key({"name": media.get("artist")})]


def block_key(media, artist):
    if artist:
        return artist_keys(media)[0]
    video_id = media.get("videoId") or media.get("id")
    return "song:" + str(video_id) if video_id else ""


class AutoplayBlocks:
    def __init__(self, folder):
        self.path = folder / "autoplay-blocks.json"
        self.keys = set()
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(saved, list):
                self.keys = {key for key in saved if isinstance(key, str) and key}
        except (OSError, ValueError):
            pass

    def excludes(self, track):
        return bool(self.keys) and (block_key(track, False) in self.keys or not self.keys.isdisjoint(artist_keys(track)))

    def toggle(self, key):
        keys = self.keys ^ {key}
        atomic_write(self.path, json.dumps(sorted(keys)))
        self.keys = keys

    def clear(self):
        self.keys.clear()
        self.path.unlink(missing_ok=True)
