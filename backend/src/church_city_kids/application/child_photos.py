"""Validate and normalize photographs without retaining source metadata."""

import base64
import binascii
from io import BytesIO

from PIL import Image, ImageOps

MAX_PHOTO_BYTES = 5 * 1024 * 1024
MAX_ENCODED_LENGTH = 4 * ((MAX_PHOTO_BYTES + 2) // 3)
MAX_PIXELS = 24_000_000
MAX_EDGE = 512


class InvalidChildPhotoError(ValueError):
    pass


def normalize_child_photo(image_base64: str, consent_confirmed: bool) -> bytes:
    if not consent_confirmed:
        raise InvalidChildPhotoError("Guardian authorization is required for the photo")
    if len(image_base64) > MAX_ENCODED_LENGTH:
        raise InvalidChildPhotoError("Photo exceeds the 5 MB limit")
    try:
        raw = base64.b64decode(image_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise InvalidChildPhotoError("Invalid photo encoding") from exc
    if not raw or len(raw) > MAX_PHOTO_BYTES:
        raise InvalidChildPhotoError("Photo is empty or exceeds the 5 MB limit")

    try:
        with Image.open(BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as source:
            if source.width * source.height > MAX_PIXELS:
                raise InvalidChildPhotoError("Photo dimensions exceed the limit")
            if getattr(source, "n_frames", 1) != 1:
                raise InvalidChildPhotoError("Animated images are not accepted")
            source.load()
            oriented = ImageOps.exif_transpose(source)
            oriented.thumbnail((MAX_EDGE, MAX_EDGE))
            rgba = oriented.convert("RGBA")
            rgb = Image.new("RGB", rgba.size, "white")
            rgb.paste(rgba, mask=rgba.getchannel("A"))
            output = BytesIO()
            rgb.save(output, format="JPEG", quality=82, optimize=True)
            return output.getvalue()
    except InvalidChildPhotoError:
        raise
    except (Image.DecompressionBombError, OSError, ValueError, SyntaxError) as exc:
        raise InvalidChildPhotoError("Invalid photo; use JPEG, PNG or WebP") from exc
