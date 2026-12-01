"""Click-to-audio timings for the ways a song starts: Next, a hovered song, a hovered album card and a cold click.

Each sample runs from the call a click makes (Playback.next or Playback.playTracks) until
libmpv starts playing the new song: its playback-restart event after the song's loadfile,
when decoded audio first goes to the output. The first time-pos above zero is reported too;
libmpv publishes it one output period later (about 100 ms with the null output).

Fixture mode needs no account or network: an in-process resolver answers with a silent WAV
served over local HTTPS, so the prepared-source path, the resolve hand-off and libmpv's stream
opening all run as in the app. Fixture cold clicks therefore exclude yt-dlp extraction; only an
account run measures a real cold click. Reports hold timings only, never song identifiers or URLs.
"""

import functools
import http.server
import math
import ssl
import statistics
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtTest import QTest

# A new song's first progress; anything later than this is the previous song still reporting.
FIRST_PROGRESS_SECONDS = 1.5
# The previous song plays this long before each click, as it would for a listener.
LISTEN_SECONDS = 2.
SAMPLE_TIMEOUT_SECONDS = 60.


def p95(values):
    return sorted(values)[max(0, math.ceil(len(values) * .95) - 1)]


def summary(values):
    if not values:
        return None
    return {"count": len(values), "median_ms": round(statistics.median(values), 3), "p95_ms": round(p95(values), 3), "max_ms": round(max(values), 3)}


class FixtureResolver(QObject):
    """Stands in for a resolve worker: answers after a fixed delay with a local HTTPS source."""

    succeeded = Signal(int, dict)
    failed = Signal(int, dict)
    progress = Signal(int, dict)

    def __init__(self, url, delay_ms=0, parent=None):
        super().__init__(parent)
        self.url, self.delay_ms = url, delay_ms
        self._counter, self._pending = 0, set()

    def request(self, operation, payload=None):
        self._counter += 1
        identifier = self._counter
        self._pending.add(identifier)
        payload = payload or {}
        QTimer.singleShot(self.delay_ms, lambda: self._answer(identifier, payload))
        return identifier

    def _answer(self, identifier, payload):
        if identifier not in self._pending:
            return
        self._pending.discard(identifier)
        video_id = payload.get("videoId", "")
        self.succeeded.emit(identifier, {"kind": "remote", "source": self.url, "headers": [], "expires": time.time() + 3600, "videoId": video_id})

    def cancel(self, identifier):
        self._pending.discard(identifier)

    cancelQueued = cancel

    @property
    def requests(self):
        return self._counter

    def ready(self):
        return not self._pending

    def keepWarm(self):
        pass

    def prestart(self):
        pass

    def reset(self):
        self._pending.clear()

    def close(self):
        self._pending.clear()


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *values):
        pass


class SilentHttps:
    """A silent 30-second WAV over HTTPS on 127.0.0.1 with a throwaway self-signed certificate.

    The server runs in its own process, as googlevideo would, so the app being measured never
    slows its TLS handshakes by holding Python's interpreter lock. libmpv does not verify TLS
    by default, as for googlevideo streams, so the stream opens the same way. Needs the openssl command.
    """

    def __init__(self):
        self._folder = tempfile.TemporaryDirectory(prefix="tubify-click-audio-")
        root = Path(self._folder.name)
        with wave.open(str(root / "silence.wav"), "wb") as handle:
            handle.setnchannels(2)
            handle.setsampwidth(2)
            handle.setframerate(44100)
            handle.writeframes(b"\0\0\0\0" * 44100 * 30)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=127.0.0.1",
                        "-keyout", str(root / "key.pem"), "-out", str(root / "cert.pem")], check=True, capture_output=True)
        self._process = subprocess.Popen([sys.executable, "-I", str(Path(__file__).resolve()), str(root)], stdout=subprocess.PIPE, text=True)
        self.url = "https://127.0.0.1:" + self._process.stdout.readline().strip() + "/silence.wav"

    def close(self):
        self._process.terminate()
        self._process.wait(10)
        self._folder.cleanup()


def serve(root):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(Path(root) / "cert.pem", Path(root) / "key.pem")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=root))
    server.socket = context.wrap_socket(server.socket, server_side=True)
    print(server.server_address[1], flush=True)
    server.serve_forever()


def use_fixture_resolvers(player, url, delay_ms=0, audio_output="null"):
    """Turn a --fixture player into one that really streams, through two fixture resolve lanes."""
    from tubify.playback.audio import Audio

    click, prefetch = FixtureResolver(url, delay_ms, player), FixtureResolver(url, delay_ms, player)
    player._fixture = False
    player.worker, player.prefetch_worker = click, prefetch
    click.succeeded.connect(player._resolved)
    click.failed.connect(player._failed)
    prefetch.succeeded.connect(lambda identifier, source: player._resolved(identifier, source, prefetch))
    prefetch.failed.connect(lambda identifier, error: player._failed(identifier, error, prefetch))
    player.audio_factory = lambda **options: Audio(output=audio_output, **options)


class FixturePages(FixtureResolver):
    """Stands in for the pages worker: answers a collection's first page from the given albums."""

    def __init__(self, albums, delay_ms=0, parent=None):
        super().__init__("", delay_ms, parent)
        self.albums = albums

    def _answer(self, identifier, payload):
        if identifier not in self._pending:
            return
        self._pending.discard(identifier)
        album = self.albums[payload["params"]["id"]]
        self.succeeded.emit(identifier, {"title": album["title"], "items": album["items"], "cursor": None})


def use_fixture_pages(browse, tracks, delay_ms=0):
    """Give a --fixture Browse a pages lane serving one single-song album per track; returns the albums."""
    albums = {"MPREclk" + str(index).zfill(6): {"kind": "album", "id": "MPREclk" + str(index).zfill(6), "title": "Card fixture " + str(index), "items": [track]}
              for index, track in enumerate(tracks)}
    pages = FixturePages(albums, delay_ms, browse)
    browse.fixture, browse.pages, browse._play_lane = None, pages, pages
    pages.succeeded.connect(browse._page_result)
    pages.failed.connect(browse._page_failed)
    return [{key: value for key, value in album.items() if key != "items"} for album in albums.values()]


def fixture_tracks(count):
    return [{"kind": "song", "videoId": "clk" + str(index).zfill(8), "title": "Click fixture " + str(index), "artist": "Fixture", "duration": 30} for index in range(count)]


class ClickAudio:
    """Drives one player through cold, Next and hovered samples; blocks while pumping Qt events."""

    def __init__(self, player, browse=None):
        self.player, self.browse = player, browse
        self._target, self._loaded_at, self._started, self._progress = None, None, None, None
        player.prepareAudio()
        audio = player.audio
        assert audio is not None, "libmpv could not be created"
        load = audio.load

        def timed_load(source, *values, **options):
            if self._target is not None and source.get("videoId") == self._target:
                self._loaded_at = time.monotonic()
            return load(source, *values, **options)

        audio.load = timed_load

        @audio.player.event_callback("playback-restart")
        def restarted(event):
            # libmpv's own thread: the song's decoded audio has just started.
            if self._loaded_at is not None and self._started is None:
                self._started = time.monotonic()

        player.positionChanged.connect(self._position)

    def _position(self):
        player = self.player
        if (self._loaded_at is not None and self._progress is None and player._loaded and player.hasTrack
                and player.currentTrack.get("videoId") == self._target and 0 < player.position < FIRST_PROGRESS_SECONDS):
            self._progress = time.monotonic()

    def _wait(self, condition, seconds=SAMPLE_TIMEOUT_SECONDS):
        deadline = time.monotonic() + seconds
        while not condition():
            if time.monotonic() > deadline:
                return False
            QTest.qWait(1)
        return True

    def _prepared(self, video_id):
        return self.player._fresh(self.player._prepared.get(video_id), video_id)

    def _time(self, video_id, click):
        """Milliseconds from the click until audio starts, first progress and loadfile, or None."""
        self._target, self._loaded_at, self._started, self._progress = video_id, None, None, None
        clicked = time.monotonic()
        click()
        heard = self._wait(lambda: self._started is not None and self._progress is not None)
        self._target = None
        if not heard:
            return None
        values = ((self._started - clicked) * 1000, (self._progress - clicked) * 1000, (self._loaded_at - clicked) * 1000)
        # Let it play before the next click, as a listener would.
        self._wait(lambda: self.player.position >= LISTEN_SECONDS, LISTEN_SECONDS + 10)
        return values

    def _requests(self):
        lanes = (self.player.worker, self.player.prefetch_worker, getattr(self.browse, "pages", None))
        return sum(getattr(lane, "requests", 0) for lane in lanes)

    def run(self, tracks, samples, albums=()):
        """Needs 3 * samples + 1 distinct tracks, and samples albums for the card case; returns timings and failures."""
        assert len(tracks) >= 3 * samples + 1, "Not enough distinct songs for the requested samples"
        player, failures = self.player, {"cold": 0, "next": 0, "hovered": 0}
        if albums:
            failures["card"] = 0
        cold, upcoming, hovered = tracks[:samples], tracks[samples:2 * samples + 1], tracks[2 * samples + 1:3 * samples + 1]
        unprepared = 0
        results = {name: [] for name in failures}
        progress = {name: [] for name in failures}
        loads = {name: [] for name in failures}

        def record(name, values):
            if values is None:
                failures[name] += 1
            else:
                results[name].append(values[0])
                progress[name].append(values[1])
                loads[name].append(values[2])
        autoplay = player.autoplay
        # A queue that ends must not fetch a radio in the middle of a sample.
        player.setAutoplay(False)
        try:
            for track in cold:
                # One song alone, never resolved before: nothing prepared it.
                record("cold", self._time(track["videoId"], lambda: player.playTracks([track], 0)))
            # The first song of the queue starts cold; each Next after it was prefetched while playing.
            self._time(upcoming[0]["videoId"], lambda: player.playTracks(upcoming, 0))
            for track in upcoming[1:]:
                if not self._wait(lambda: self._prepared(track["videoId"])):
                    failures["next"] += 1
                    continue
                record("next", self._time(track["videoId"], player.next))
            for track in hovered:
                # Hover warming is rate limited; a refused warm is retried as the window passes.
                if not self._wait(lambda: player.warm(track) or self._prepared(track["videoId"])) or not self._wait(lambda: self._prepared(track["videoId"])):
                    failures["hovered"] += 1
                    continue
                record("hovered", self._time(track["videoId"], lambda: player.playTracks([track], 0)))
            browse = self.browse
            for album, track in zip(albums, tracks[3 * samples + 1:]):
                # Resting on the card fetches its first page and prepares the first song; a
                # rate-limited hover is retried as the window passes, as the pointer would.
                if not self._wait(lambda: browse.warm(album) or self._prepared(track["videoId"])):
                    failures["card"] += 1
                    continue
                before = self._requests()
                record("card", self._time(track["videoId"], lambda: browse.play(album)))
                # The click found the page and the song ready: it sent no request at all.
                unprepared += self._requests() != before
        finally:
            player.setAutoplay(autoplay)
        warmed = results["next"] + results["hovered"] + results.get("card", [])
        report = {"click_audio_" + name: summary(values) for name, values in results.items()}
        report.update({"click_first_progress_" + name: summary(values) for name, values in progress.items()})
        # The app's own share: from the click until libmpv is told to load the song.
        report.update({"click_to_loadfile_" + name: summary(values) for name, values in loads.items()})
        report.update({"click_audio_samples_ms": {name: [round(value, 3) for value in values] for name, values in results.items()},
                       "click_audio_failures": failures,
                       **({"click_card_unprepared": unprepared} if albums else {}),
                       "warmed_click_audio_p95_ms": round(p95(warmed), 3) if warmed else None,
                       "cold_click_audio_p95_ms": round(p95(results["cold"]), 3) if results["cold"] else None})
        return report


if __name__ == "__main__":
    serve(sys.argv[1])
