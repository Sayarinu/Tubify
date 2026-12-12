"""Local exclusions for the radio that follows a queue."""

import json

from ..util import atomic_write


def artist_keys(media, blocks):
    if media.get("kind") == "artist":
        artists = [media]
    else:
        artists = [row for row in media.get("artists") or [] if isinstance(row, dict)]
    for artist in artists or [{"name": media.get("artist")}]:
        identifier = artist.get("id")
        name = str(artist.get("name") or artist.get("title") or "").strip().casefold()
        if identifier and f"name:{name}" not in blocks:
            yield f"artist:{identifier}"
        elif name:
            yield f"name:{name}"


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

    def key(self, media, artist):
        if artist:
            return next(artist_keys(media, self.keys), "")
        video_id = media.get("videoId") or media.get("id")
        return "song:" + str(video_id) if video_id else ""

    def excludes(self, track):
        return bool(self.keys) and (self.key(track, False) in self.keys or not self.keys.isdisjoint(artist_keys(track, self.keys)))

    def toggle(self, key):
        keys = self.keys ^ {key}
        atomic_write(self.path, json.dumps(sorted(keys)))
        self.keys = keys

    def clear(self):
        self.keys.clear()
        self.path.unlink(missing_ok=True)
