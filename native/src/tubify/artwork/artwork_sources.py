"""Normalized artwork variants shared by catalog, downloads and large covers."""

import base64
import binascii
import math
import re
from urllib.parse import urlsplit

# Google image hosts serve any square size from the same URL stem, so a larger cover
# never needs the album/song lookups the worker would otherwise make.
RESIZABLE = re.compile(r"^(https://(?:lh\d+\.googleusercontent\.com|yt\d+\.(?:ggpht|googleusercontent)\.com)/[^=?#\s]+)=[a-zA-Z0-9_-]*$")
# YouTube Music's mix covers are drawn at the size their r= message asks for: it opens with
# field 2 (width) and field 3 (height) as varints, followed by what to draw.
MIXART = re.compile(r"^https://music\.youtube\.com/image/mixart\?r=([A-Za-z0-9_-]+)$")
MAX_RESIZED = 2048
# Download covers are saved at this size when the source can be resized.
DOWNLOAD_COVER = 1440
# Requests snap to a few sizes so the same URL repeats across windows, scales and
# songs and is served from the disk cache instead of downloaded again.
SIZE_BUCKETS = (256, 544, 1080, 1440, MAX_RESIZED)


def bucket(pixels):
    pixels = max(1, min(MAX_RESIZED, int(pixels)))
    return next(size for size in SIZE_BUCKETS if size >= pixels)


# Signed YouTube thumbnails carry their size, and sometimes a crop of the frame, in the sqp parameter:
# "-oaymw" encodes the bytes FA 86 B2 9B 01, then a message whose field 5 is a crop rectangle.
YOUTUBE_SQP = re.compile(r"^https://i\d?\.ytimg\.com/vi(?:_webp)?/[A-Za-z0-9_-]{11}/[A-Za-z0-9_]+\.(?:jpg|webp)\?(?:.*&)?sqp=([A-Za-z0-9_-]+)")


def _cropped(url):
    """Whether a signed YouTube thumbnail shows a crop of the video frame rather than all of it."""
    match = YOUTUBE_SQP.match(url)
    if not match:
        return False
    try:
        data = base64.urlsafe_b64decode(match.group(1) + "=" * (-len(match.group(1)) % 4))
        if data[:5] != b"\xfa\x86\xb2\x9b\x01":
            return False
        length, index = _varint(data, 5)
        end = min(len(data), index + length)
        while index < end:
            key, index = _varint(data, index)
            if key >> 3 == 5:
                return True
            if key & 7 == 0:
                _, index = _varint(data, index)
            elif key & 7 == 2:
                size, index = _varint(data, index)
                index += size
            else:
                return False
    except (binascii.Error, ValueError, IndexError):
        return False
    return False


def variants(value):
    if isinstance(value, dict):
        value = value.get("thumbnails", [])
    if not isinstance(value, list):
        return []
    result = {}
    for row in value[:100]:
        if not isinstance(row, dict):
            continue
        url = row.get("url")
        if not isinstance(url, str) or len(url) > 8192 or _cropped(url):
            continue
        try:
            parsed = urlsplit(url)
            if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
                continue
        except ValueError:
            continue
        size = {}
        for key in ("width", "height"):
            number = row.get(key, 0)
            size[key] = int(number) if isinstance(number, (int, float)) and math.isfinite(number) and 0 < number <= 32768 else 0
        candidate = {"url": url, **size}
        if url not in result or quality(candidate) > quality(result[url]):
            result[url] = candidate
    return list(result.values())


def quality(value):
    return min(value.get("width", 0), value.get("height", 0))


def media_variants(media):
    return variants(list(media.get("artworkVariants") or []) + [
        {"url": media.get("thumbnail", "")}, {"url": media.get("largeThumbnail", "")},
    ])


def _varint(data, start):
    number, shift = 0, 0
    for index in range(start, min(len(data), start + 5)):
        number |= (data[index] & 0x7F) << shift
        shift += 7
        if not data[index] & 0x80:
            return number, index + 1
    raise ValueError("bad varint")


def _encode_varint(number):
    out = bytearray()
    while True:
        low, number = number & 0x7F, number >> 7
        out.append(low | (0x80 if number else 0))
        if not number:
            return bytes(out)


def _mixart_at(url, pixels):
    match = MIXART.match(url)
    if not match:
        return ""
    try:
        data = base64.urlsafe_b64decode(match.group(1) + "=" * (-len(match.group(1)) % 4))
        if data[:1] != b"\x10":
            return ""
        _, after_width = _varint(data, 1)
        if data[after_width:after_width + 1] != b"\x18":
            return ""
        _, after_height = _varint(data, after_width + 1)
    except (binascii.Error, ValueError, IndexError):
        return ""
    body = b"\x10" + _encode_varint(pixels) + b"\x18" + _encode_varint(pixels) + data[after_height:]
    return "https://music.youtube.com/image/mixart?r=" + base64.urlsafe_b64encode(body).decode().rstrip("=")


def resized(values, pixels):
    """Return a square variant of a resizable Google image or mix cover at the requested size."""
    pixels = bucket(pixels)
    for value in sorted(variants(values), key=quality, reverse=True):
        if value.get("width") and value.get("height") and abs(value["width"] - value["height"]) > 2:
            continue
        match = RESIZABLE.match(value["url"])
        url = f"{match.group(1)}=w{pixels}-h{pixels}-l90-rj" if match else _mixart_at(value["url"], pixels)
        if url:
            return [{"url": url, "width": pixels, "height": pixels}]
    return []


def with_resized(values, pixels):
    values = variants(values)
    if quality(max(values, key=quality, default={})) >= pixels:
        return values
    return values + resized(values, pixels)


def download_cover(media):
    """The cover a download saves: full size when the source can be resized, otherwise its largest image."""
    values = media_variants(media)
    chosen = choose(with_resized(values, DOWNLOAD_COVER), DOWNLOAD_COVER).get("url", "")
    return chosen or media.get("largeThumbnail") or media.get("thumbnail", "")


def choose(values, pixels):
    """Choose the smallest source covering both physical dimensions."""
    values = variants(values)
    adequate = [value for value in values if quality(value) >= pixels]
    return min(adequate, key=quality) if adequate else max(values, key=quality, default={})


def apply_artwork(media, values):
    values = variants(values)
    media["artworkVariants"] = values
    if values:
        media["largeThumbnail"] = max(values, key=quality)["url"]
    return media
