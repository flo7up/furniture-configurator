"""Reference images: photos or sketches the person attaches to a chat message.

The browser scales every image down before sending it (at most 1600 px on the long edge, as JPEG, about
0.2-0.6 MB), so a message stays far below the API's request limit, and it adds a small preview (at most
480 px) that the quality store keeps so the owner sees what the person showed. The server only checks
what arrives: the type matches the bytes, and the sizes stay inside the limits below.

A conversation's history is never edited (an edit would invalidate the designer's earlier thinking), so
images stay in it until the oldest turns are dropped; MAX_PER_CONVERSATION bounds what every request in
a long chat carries.
"""
from __future__ import annotations

import base64
import binascii
import math
from typing import Any

MAX_PER_MESSAGE = 4
MAX_PER_CONVERSATION = 12
MAX_IMAGE_BYTES = 3_000_000  # decoded; well inside the API's 5 MB per image
MAX_THUMB_BYTES = 150_000
MAX_CHAT_BODY = 16_000_000  # bytes of one POST /api/chat, with the spec and the base64 overhead

SIGNATURES: dict[str, tuple[bytes, ...]] = {
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/gif": (b"GIF87a", b"GIF89a"),
    "image/webp": (b"RIFF",),
}


def b64_length(nbytes: int) -> int:
    """Characters of base64 that encode this many bytes."""
    return 4 * math.ceil(nbytes / 3)


class ImageError(ValueError):
    """An attached image that cannot be passed on; the message is for the person."""


def decoded(data: str, limit: int) -> bytes:
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError) as e:
        raise ImageError("One of the images could not be read. Try a JPEG or PNG photo.") from e
    if len(raw) > limit:
        raise ImageError("One of the images is too large. Try a smaller photo.")
    return raw


def check(images: list[dict[str, Any]]) -> None:
    """Raise ImageError unless every image is what it says it is and inside the limits."""
    if len(images) > MAX_PER_MESSAGE:
        raise ImageError(f"Attach at most {MAX_PER_MESSAGE} images to one message.")
    for image in images:
        media_type = image.get("media_type", "")
        if media_type not in SIGNATURES:
            raise ImageError("Only JPEG, PNG, WebP and GIF images can be attached.")
        raw = decoded(image.get("data") or "", MAX_IMAGE_BYTES)
        if not raw.startswith(SIGNATURES[media_type]) or (media_type == "image/webp" and raw[8:12] != b"WEBP"):
            raise ImageError("One of the images could not be read. Try a JPEG or PNG photo.")
        if image.get("thumb"):
            thumb = decoded(image["thumb"], MAX_THUMB_BYTES)
            if not thumb.startswith(SIGNATURES["image/jpeg"]):
                raise ImageError("One of the images could not be read. Try a JPEG or PNG photo.")


def blocks(images: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Image content blocks for the Messages API, in the order the person attached them."""
    return [{"type": "image", "source": {"type": "base64", "media_type": i["media_type"], "data": i["data"]}}
            for i in images]


def count(messages: list[dict[str, Any]]) -> int:
    """Images the person attached across a conversation's history."""
    return sum(
        1 for m in messages if m["role"] == "user" and isinstance(m["content"], list)
        for b in m["content"] if isinstance(b, dict) and b.get("type") == "image"
    )


def previews(images: list[dict[str, Any]]) -> list[dict[str, str]]:
    """What the quality store keeps: the small previews (JPEG)."""
    return [{"media_type": "image/jpeg", "data": i["thumb"]} for i in images if i.get("thumb")]
