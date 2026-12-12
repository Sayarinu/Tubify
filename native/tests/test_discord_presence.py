import json
import struct
import time
from uuid import uuid4

from PySide6.QtCore import QCoreApplication, QObject, QSettings, Signal
from PySide6.QtNetwork import QLocalServer
from PySide6.QtTest import QTest

import pytest

from tubify.integrations.discord_presence import DEFAULT_APPLICATION_ID, DiscordPipe, DiscordPresence, activity_for, ipc_paths


class Player(QObject):
    changed = Signal()
    seeked = Signal(float)
    hasTrack = True
    playing = True
    currentTrack = {"videoId": "abcdefghijk", "title": "Fixture song", "artists": [{"name": "Fixture artist"}], "source": "https://private.invalid/signed", "session": "private"}
    position = 30.
    duration = 180.


class Pipe(QObject):
    ready = Signal()
    failed = Signal(str)
    acknowledged = Signal()
    joinRequested = Signal(str)
    def __init__(self, client, parent):
        super().__init__(parent)
        self.client, self.connected, self.sent, self.closed = client, False, [], False
    def start(self):
        pass
    def publish(self, value):
        self.sent.append(value)
    def close(self, clear=False):
        self.closed = True
        self.cleared = clear


def wait_for(predicate):
    deadline = time.monotonic() + 2
    while not predicate() and time.monotonic() < deadline:
        QTest.qWait(5)
    assert predicate()


def test_public_payload_has_only_allowlisted_metadata():
    player = Player()
    result = activity_for(player, True, now=1000)
    assert result == {"type": 2, "name": "Fixture song", "status_display_type": 2, "details": "Fixture artist - Fixture song", "state": "Fixture artist", "timestamps": {"start": 970, "end": 1150}, "buttons": [{"label": "Listen on Tubify", "url": "https://music.youtube.com/watch?v=abcdefghijk"}]}
    assert "private" not in json.dumps(result)


def test_a_song_without_an_artist_shows_tubify():
    player = Player()
    player.currentTrack = {"videoId": "abcdefghijk", "title": "Fixture song"}
    assert activity_for(player, now=1000)["state"] == "Tubify"
    assert activity_for(player, now=1000)["details"] == "Fixture song"
    player.currentTrack = {"title": "A" * 300, "artist": "Fallback", "videoId": "invalid&token=private"}
    assert len(activity_for(player)["details"]) == 128
    assert activity_for(player)["details"].startswith("Fallback - AAA")
    assert activity_for(player)["name"] == "A" * 128
    assert activity_for(player)["status_display_type"] == 2
    assert "buttons" not in activity_for(player, True)
    player.currentTrack = {}
    assert activity_for(player)["name"] == "Unknown track"
    player.playing = False
    assert activity_for(player) is None


def test_the_status_names_only_the_primary_artist():
    player = Player()
    player.currentTrack = {"videoId": "abcdefghijk", "title": "Duet", "artists": [{"name": "First"}, {"name": "Second"}]}
    result = activity_for(player)
    assert result["details"] == "First - Duet"
    assert result["state"] == "First · Second"


def test_public_album_art_is_allowlisted_and_falls_back_safely():
    player = Player()
    player.currentTrack = {
        "title": "Fixture song",
        "thumbnail": "https://i.ytimg.com/vi/abcdefghijk/default.jpg",
        "largeThumbnail": "https://yt3.ggpht.com/fixture/large.jpg",
        "source": "https://googlevideo.com/signed?token=private",
    }
    assert activity_for(player)["assets"] == {
        "large_image": "https://yt3.ggpht.com/fixture/large.jpg"
    }

    for rejected in (
        "file:///home/private/cover.jpg",
        "https://googlevideo.com/signed?token=private",
        "https://i.ytimg.com@evil.example/cover.jpg",
        "http://i.ytimg.com/cover.jpg",
        "https://i.ytimg.com:444/cover.jpg",
        "https://i.ytimg.com/cover.jpg#private",
        "x" * 301,
    ):
        player.currentTrack["largeThumbnail"] = rejected
        assert activity_for(player)["assets"] == {
            "large_image": "https://i.ytimg.com/vi/abcdefghijk/default.jpg"
        }

    player.currentTrack["thumbnail"] = "file:///home/private/cover.jpg"
    assert "assets" not in activity_for(player)
    assert "private" not in json.dumps(activity_for(player))


def test_paths_are_platform_local():
    assert ipc_paths("win32", {}) == ["discord-ipc-" + str(i) for i in range(10)]
    paths = ipc_paths("linux", {"XDG_RUNTIME_DIR": "/fixture/runtime"})
    assert paths[0] == "/fixture/runtime/discord-ipc-0"
    assert "/fixture/runtime/app/com.discordapp.Discord/discord-ipc-0" in paths


@pytest.mark.parametrize("environment", [{}, {"TMPDIR": "/tmp"}, {"TMPDIR": "/tmp/", "TEMP": "/tmp"}])
def test_shared_tmp_is_never_searched_for_the_discord_socket(environment):
    assert not [path for path in ipc_paths("linux", environment) if path.startswith("/tmp/")]


def test_a_private_temporary_directory_is_still_searched():
    assert "/private/var/folders/xy/T/discord-ipc-0" in ipc_paths("darwin", {"TMPDIR": "/private/var/folders/xy/T/"})


def test_disabled_idle_then_state_transitions_and_throttle(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    player = Player()
    service = DiscordPresence(player, tmp_path / "settings.ini", pipe_factory=Pipe)
    QTest.qWait(10)
    assert not service.enabled and service.pipe is None
    assert not service.retry_timer.isActive() and not service.update_timer.isActive()
    service.setEnabled(True)
    assert service.pipe.client == DEFAULT_APPLICATION_ID
    service.setClientId("123456789012345678")
    pipe = service.pipe
    pipe.connected = True
    pipe.ready.emit()
    assert len(pipe.sent) == 1
    for _ in range(20):
        player.changed.emit()
    assert service.update_timer.isActive() and len(pipe.sent) == 1
    player.position = 45
    player.seeked.emit(45)
    service.update_timer.stop()
    service._publish()
    assert len(pipe.sent) == 2
    service.setButtons(True)
    service.update_timer.stop()
    service._publish()
    assert "buttons" in pipe.sent[-1]
    player.playing = False
    player.changed.emit()
    assert service.pipe is None and pipe.closed and pipe.cleared
    assert not service.retry_timer.isActive() and not service.update_timer.isActive()
    player.playing = True
    player.changed.emit()
    resumed = service.pipe
    service.setEnabled(False)
    assert resumed.closed and service.pipe is None
    service.close()


def test_missing_discord_is_bounded_and_manual_retry_works(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    service = DiscordPresence(Player(), tmp_path / "settings.ini", pipe_factory=Pipe)
    service.setClientId("123456789012345678")
    service.setEnabled(True)
    for index in range(5):
        pipe = service.pipe
        # Reaching READY but getting a rejected presence must not reset the budget.
        pipe.connected = True
        pipe.ready.emit()
        pipe.failed.emit("Unavailable")
        assert service.retry_timer.isActive() == (index < 4)
        service.retry_timer.stop()
        if index < 4:
            service._connect()
    assert service.pipe is None and "Retry" in service.status
    service.player.changed.emit()
    assert service.pipe is None
    service.retry()
    assert service.pipe is not None
    service.close()


def test_settings_persist_and_fixture_never_connects(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    path = tmp_path / "settings.ini"
    service = DiscordPresence(Player(), path, pipe_factory=lambda *args: (_ for _ in ()).throw(AssertionError("fixture must not connect")), fixture=True)
    service.setClientId("123456789012345678")
    service.setButtons(True)
    service.setEnabled(True)
    assert service.pipe is None and "fixture" in service.status
    service.close()
    restored = DiscordPresence(Player(), path, fixture=True)
    assert restored.enabled and restored.buttons and restored.clientId == "123456789012345678"
    restored.close()


def test_actual_local_ipc_framing_ack_coalescing_and_invalid_length(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    server = QLocalServer()
    endpoint = "ytm-discord-fixture-" + uuid4().hex
    assert server.listen(endpoint)
    pipe = DiscordPipe("123456789012345678", paths=[endpoint])
    ready, errors = [], []
    pipe.ready.connect(lambda: ready.append(True))
    pipe.failed.connect(errors.append)
    pipe.start()
    wait_for(server.hasPendingConnections)
    peer = server.nextPendingConnection()
    def receive():
        wait_for(lambda: peer.bytesAvailable() >= 8)
        opcode, size = struct.unpack("<II", bytes(peer.read(8)))
        wait_for(lambda: peer.bytesAvailable() >= size)
        return opcode, json.loads(bytes(peer.read(size)))
    def send(opcode, body):
        data = json.dumps(body).encode()
        peer.write(struct.pack("<II", opcode, len(data)) + data)
        peer.flush()
    assert receive() == (0, {"v": 1, "client_id": "123456789012345678"})
    joins = []
    pipe.joinRequested.connect(joins.append)
    send(1, {"evt": "READY"})
    wait_for(lambda: bool(ready))
    opcode, subscribe = receive()
    assert opcode == 1 and subscribe["cmd"] == "SUBSCRIBE" and subscribe["evt"] == "ACTIVITY_JOIN"
    # A refused subscription is not a broken connection.
    send(1, {"evt": "ERROR", "nonce": subscribe["nonce"], "data": {"message": "no"}})
    send(1, {"cmd": "DISPATCH", "evt": "ACTIVITY_JOIN", "data": {"secret": "tl1:host-screen-identity"}})
    send(1, {"cmd": "DISPATCH", "evt": "ACTIVITY_JOIN", "data": {"secret": "x" * 129}})
    send(1, {"cmd": "DISPATCH", "evt": "ACTIVITY_JOIN", "data": "bad"})
    wait_for(lambda: bool(joins))
    QTest.qWait(20)
    assert joins == ["tl1:host-screen-identity"] and not errors
    pipe.publish({"details": "First"})
    opcode, first = receive()
    assert opcode == 1 and first["cmd"] == "SET_ACTIVITY"
    pipe.publish({"details": "Second"})
    pipe.publish({"details": "Latest"})
    send(1, {"nonce": first["nonce"]})
    opcode, latest = receive()
    assert latest["args"]["activity"] == {"details": "Latest"}
    send(1, {"nonce": latest["nonce"]})
    wait_for(lambda: not pipe.pending)
    send(3, {"nonce": "ping"})
    assert receive() == (4, {"nonce": "ping"})
    peer.write(struct.pack("<II", 1, 1024 * 1024 + 1))
    peer.flush()
    wait_for(lambda: bool(errors))
    assert pipe.closed and not pipe.deadline.isActive()
    pipe.close()
    peer.close()
    server.close()


def test_stalled_endpoint_falls_through_and_nested_frame_closes(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    servers = [QLocalServer(), QLocalServer()]
    paths = ["ytm-discord-fixture-" + uuid4().hex for _ in range(2)]
    for server, path in zip(servers, paths):
        assert server.listen(path)
    pipe = DiscordPipe("123456789012345678", paths=paths)
    errors = []
    pipe.failed.connect(errors.append)
    pipe.start()
    wait_for(servers[0].hasPendingConnections)
    first = servers[0].nextPendingConnection()
    pipe._timeout()
    wait_for(servers[1].hasPendingConnections)
    second = servers[1].nextPendingConnection()
    wait_for(lambda: second.bytesAvailable() >= 8)
    second.readAll()
    ready = json.dumps({"evt": "READY"}).encode()
    frame = struct.pack("<II", 1, len(ready)) + ready
    second.write(frame[:5]); second.flush()
    QTest.qWait(10)
    assert not pipe.connected and not errors
    second.write(frame[5:]); second.flush()
    wait_for(lambda: pipe.connected)
    nested = b'[' * 2000 + b'0' + b']' * 2000
    second.write(struct.pack("<II", 1, len(nested)) + nested); second.flush()
    wait_for(lambda: bool(errors))
    assert pipe.closed and not pipe.deadline.isActive()
    first.close(); second.close()
    for server in servers:
        server.close()


def test_default_id_restores_empty_settings_and_reset_preserves_consent(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    path = tmp_path / "settings.ini"
    settings = QSettings(str(path), QSettings.Format.IniFormat)
    settings.setValue("discord/clientId", "")
    settings.sync()
    player = Player()
    player.playing = False
    service = DiscordPresence(player, path, pipe_factory=Pipe)
    assert service.clientId == DEFAULT_APPLICATION_ID and not service.enabled
    service.setEnabled(True)
    assert "Ready" in service.status and service.pipe is None
    service.setClientId("123456789012345678")
    assert service.clientId == "123456789012345678"
    service.setClientId("")
    assert service.clientId == DEFAULT_APPLICATION_ID and service.enabled
    service.setClientId("invalid")
    assert service.clientId == DEFAULT_APPLICATION_ID
    service.close()
    restored = DiscordPresence(player, path, pipe_factory=Pipe)
    assert restored.clientId == DEFAULT_APPLICATION_ID and restored.enabled
    restored.close()


def test_listen_along_replaces_the_button_with_a_join_invitation():
    player = Player()
    result = activity_for(player, True, now=1000, listen={"party": "p" * 32, "secret": "tl1:host-screen-identity", "size": 3})
    assert result["party"] == {"id": "p" * 32, "size": [3, 16]} and result["secrets"] == {"join": "tl1:host-screen-identity"}
    assert "buttons" not in result
    assert "buttons" in activity_for(player, True, listen={"party": "", "secret": "", "size": 1})


class Host(QObject):
    changed = Signal()
    def __init__(self):
        super().__init__()
        self.running, self.followers, self.resets = False, 2, 0
        self.secret, self.party_id = "tl1:host-screen-identity", "p" * 32
    def start(self):
        self.running = True
    def stop(self):
        self.running = False
    def reset(self):
        self.resets += 1


class Follower:
    def __init__(self):
        self.joined, self.closed = [], 0
    def join(self, secret):
        self.joined.append(secret)
    def close(self):
        self.closed += 1


def test_listen_along_stays_connected_while_idle_and_forwards_joins(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    player, host, follower = Player(), Host(), Follower()
    player.playing = False
    service = DiscordPresence(player, tmp_path / "settings.ini", pipe_factory=Pipe, host=host, follower=follower)
    service.setEnabled(True)
    assert service.pipe is None and not host.running
    service.setListenAlong(True)
    pipe = service.pipe
    assert pipe and host.running and service.listenFollowers == 2
    pipe.connected = True
    pipe.ready.emit()
    assert pipe.sent == [None]
    pipe.joinRequested.emit("tl1:friend-screen-identity")
    assert follower.joined == ["tl1:friend-screen-identity"]
    player.playing = True
    player.changed.emit()
    QTest.qWait(5)
    assert pipe.sent[-1]["secrets"] == {"join": "tl1:host-screen-identity"} and pipe.sent[-1]["party"]["size"] == [3, 16]
    service.resetListenAlong()
    assert host.resets == 1
    service.setListenAlong(False)
    assert not host.running and follower.closed == 1
    pipe.joinRequested.emit("tl1:friend-screen-identity")
    assert len(follower.joined) == 1
    service.close()
    restored = DiscordPresence(player, tmp_path / "settings.ini", pipe_factory=Pipe)
    assert not restored.listenAlong
    restored.close()


def test_private_mode_clears_presence_but_keeps_enabled(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    player = Player()
    presence = DiscordPresence(player, tmp_path / "settings.ini", pipe_factory=Pipe)
    presence.setEnabled(True)
    pipe = presence.pipe
    player.privateListening = True
    player.changed.emit()
    assert pipe.cleared and presence.enabled and presence.pipe is None
    player.privateListening = False
    player.changed.emit()
    assert presence.pipe is not None
    presence.close()
