from datetime import datetime, timedelta, timezone

from PySide6.QtCore import QByteArray, QCoreApplication, QDateTime, QEventLoop, QTimer, QUrl
from PySide6.QtNetwork import QNetworkCacheMetaData, QNetworkRequest

from tubify.artwork.artwork import ArtworkCache


def test_artwork_survives_restart_without_reaching_the_network(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    factory = ArtworkCache(tmp_path / "artwork")
    manager = factory.create(None)
    url = QUrl("https://fixture.invalid/artwork.png")
    metadata = QNetworkCacheMetaData()
    metadata.setUrl(url)
    metadata.setSaveToDisk(True)
    metadata.setExpirationDate(QDateTime.fromSecsSinceEpoch(int((datetime.now(timezone.utc) + timedelta(days=1)).timestamp())))
    metadata.setRawHeaders([(QByteArray(b"Content-Type"), QByteArray(b"image/png")), (QByteArray(b"Cache-Control"), QByteArray(b"max-age=86400"))])
    device = manager.cache().prepare(metadata)
    assert device is not None
    device.write(b"fixture artwork")
    manager.cache().insert(device)
    manager.deleteLater()
    app.processEvents()
    restarted = factory.create(None)
    loop = QEventLoop()
    reply = restarted.get(QNetworkRequest(url))
    reply.finished.connect(loop.quit)
    QTimer.singleShot(3000, loop.quit)
    loop.exec()
    assert reply.isFinished()
    assert reply.attribute(QNetworkRequest.Attribute.SourceIsFromCacheAttribute)
    assert bytes(reply.readAll()) == b"fixture artwork"
    assert restarted.cache().maximumCacheSize() == 128 * 1024 * 1024
    reply.deleteLater()
    restarted.deleteLater()
    app.processEvents()


def test_google_artwork_is_resized_without_lookups():
    from tubify.artwork.artwork_sources import choose, with_resized

    values = [{"url": "https://lh3.googleusercontent.com/abc123=w544-h544-l90-rj", "width": 544, "height": 544}]
    chosen = choose(with_resized(values, 1200), 1200)
    assert chosen == {"url": "https://lh3.googleusercontent.com/abc123=w1440-h1440-l90-rj", "width": 1440, "height": 1440}
    assert with_resized(values, 300) == values
    video = [{"url": "https://i.ytimg.com/vi/abcdefghijk/hqdefault.jpg", "width": 480, "height": 360}]
    assert with_resized(video, 1200) == video


def test_artwork_sizes_snap_to_shared_buckets():
    from tubify.artwork.artwork_sources import bucket, resized

    assert [bucket(value) for value in (1, 256, 257, 544, 545, 900, 1081, 1500, 4096)] == [256, 256, 544, 544, 1080, 1080, 1440, 2048, 2048]
    values = [{"url": "https://lh3.googleusercontent.com/abc123=w120-h120"}]
    # Different windows and scales request the same URL, so the disk cache answers.
    assert resized(values, 601) == resized(values, 1000) == [{"url": "https://lh3.googleusercontent.com/abc123=w1080-h1080-l90-rj", "width": 1080, "height": 1080}]


def mixart(size, rest=b"2\x08\x08\x01\x1a\x04mixA"):
    import base64

    def varint(number):
        out = bytearray()
        while True:
            low, number = number & 0x7F, number >> 7
            out.append(low | (0x80 if number else 0))
            if not number:
                return bytes(out)

    body = b"\x10" + varint(size) + b"\x18" + varint(size) + rest
    return "https://music.youtube.com/image/mixart?r=" + base64.urlsafe_b64encode(body).decode().rstrip("=")


def test_mix_artwork_is_resized_like_google_artwork():
    from tubify.artwork.artwork_sources import choose, resized, with_resized

    values = [{"url": mixart(200), "width": 200, "height": 200}, {"url": mixart(600), "width": 600, "height": 600}]
    # YouTube Music renders a mix cover at whatever size its URL asks for, keeping everything else.
    assert resized(values, 1000) == [{"url": mixart(1080), "width": 1080, "height": 1080}]
    assert choose(with_resized(values, 1300), 1300) == {"url": mixart(1440), "width": 1440, "height": 1440}
    assert with_resized(values, 500) == values
    # An address that isn't a well-formed mix cover is left alone.
    assert resized([{"url": "https://music.youtube.com/image/mixart?r=bm90LWEtbWl4", "width": 600, "height": 600}], 1000) == []


def test_cropped_youtube_thumbnails_are_never_chosen():
    from tubify.artwork.artwork_sources import choose, variants

    base = "https://i.ytimg.com/vi/iYh-L-M8wQM/hq720.jpg?sqp="
    # YouTube Music's player hands out this 853x480 crop (x 213-1066, y 120-600 of the frame) beside
    # an 853x479 rendering of the whole frame; the crop used to win by a pixel.
    whole = {"url": base + "-oaymwEKCNUGEN8DIABIWg&rs=a", "width": 853, "height": 479}
    crop = {"url": base + "-oaymwEXCNUGEOADIAQqCwjVARCqCBh4INgESFo&rs=b", "width": 853, "height": 480}
    assert variants([whole, crop]) == [whole]
    assert choose([whole, crop], 1080) == whole
