"""Local monthly play counts, opened on demand."""

from datetime import date, timedelta
import re
import sqlite3


class Recaps:
    def __init__(self, path, today=date.today):
        self.path, self.today = path, today
        self.db = None

    def _open(self):
        if self.db is None:
            db = sqlite3.connect(self.path, timeout=0.05)
            db.execute("""CREATE TABLE IF NOT EXISTS plays (
                month TEXT, video TEXT, title TEXT, artist TEXT, duration REAL, first_day TEXT, last_day TEXT,
                count INTEGER, PRIMARY KEY(month, video))""")
            self.db = db
        return self.db

    def record(self, track, duration):
        key = track.get("videoId", "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}|local:[a-f0-9]{20}", key):
            return
        day = self.today()
        db = self._open()
        with db:
            db.execute("DELETE FROM plays WHERE month < ?", (str(day.year - 1),))
            db.execute("""INSERT INTO plays VALUES(?,?,?,?,?,?,?,1)
                ON CONFLICT(month, video) DO UPDATE SET count=count+1, last_day=excluded.last_day""",
                (day.strftime("%Y-%m"), key, str(track.get("title", ""))[:300], str(track.get("artist", ""))[:300],
                 duration, day.isoformat(), day.isoformat()))

    def report(self, annual, previous):
        day = self.today()
        year, month = day.year, day.month
        if previous:
            if annual or month == 1:
                year -= 1
            month = 12 if month == 1 else month - 1
        period = str(year) if annual else f"{year}-{month:02}"
        result = {"period": period, "plays": 0, "tracks": 0}
        if not self.path.exists():
            return result
        db = self._open()
        where = (period + "%",)
        plays, tracks = db.execute("SELECT SUM(count), COUNT(DISTINCT video) FROM plays WHERE month LIKE ?", where).fetchone()
        if plays:
            result.update(plays=plays, tracks=tracks)
            result["songs"] = [{"title": title, "artist": artist, "count": n} for title, artist, n in db.execute(
                "SELECT title, artist, SUM(count) FROM plays WHERE month LIKE ? GROUP BY video ORDER BY 3 DESC, title LIMIT 5", where)]
            result["artists"] = [{"name": artist, "count": n} for artist, n in db.execute(
                "SELECT artist, SUM(count) FROM plays WHERE month LIKE ? AND artist != '' GROUP BY artist ORDER BY 2 DESC, artist LIMIT 3", where)]
        return result

    def mix(self, name):
        if not self.path.exists():
            return []
        cutoff = (self.today() - timedelta(days=30)).isoformat()
        query = {
            "smart": "HAVING LENGTH(video) = 11 AND MAX(last_day) > :cutoff ORDER BY SUM(count) DESC, MAX(last_day) DESC",
            "favorites": "HAVING SUM(count) >= 2 ORDER BY SUM(count) DESC, MAX(last_day) DESC",
            "discoveries": "HAVING MIN(first_day) > :cutoff ORDER BY MIN(first_day) DESC",
            "forgotten": "HAVING MAX(last_day) <= :cutoff ORDER BY SUM(count) DESC, MAX(last_day)",
        }.get(name)
        if not query:
            return []
        rows = self._open().execute(
            "SELECT video, title, artist, duration FROM plays GROUP BY video " + query + ", video LIMIT 50",
            {"cutoff": cutoff})
        return [{"videoId": key, "id": key, "kind": "song", "title": title, "artist": artist,
                 "duration": duration, "local": key.startswith("local:")} for key, title, artist, duration in rows]

    def clear(self):
        if self.path.exists():
            with self._open() as db:
                db.execute("DELETE FROM plays")

    def close(self):
        if self.db:
            self.db.close()
            self.db = None
