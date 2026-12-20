import base64
from io import BytesIO

import pytest
from PIL import Image

from church_city_kids.application.child_photos import (
    MAX_ENCODED_LENGTH,
    InvalidChildPhotoError,
    normalize_child_photo,
)


def encoded_image() -> str:
    output = BytesIO()
    image = Image.new("RGBA", (1200, 800), (200, 50, 40, 180))
    image.save(output, format="PNG")
    return base64.b64encode(output.getvalue()).decode("ascii")


def test_photo_normalized_to_small_jpeg() -> None:
    result = normalize_child_photo(encoded_image(), True)
    with Image.open(BytesIO(result)) as image:
        assert image.format == "JPEG"
        assert image.mode == "RGB"
        assert image.size == (512, 341)
        assert not image.getexif()


@pytest.mark.parametrize(
    ("encoded", "consent", "message"),
    [
        ("AA==", False, "Guardian authorization"),
        ("not base64!", True, "Invalid photo encoding"),
        ("AA==", True, "Invalid photo;"),
        ("", True, "Photo is empty"),
        ("A" * (MAX_ENCODED_LENGTH + 1), True, "Photo exceeds"),
    ],
    ids=["consent", "encoding", "not-image", "empty", "too-large"],
)
def test_photo_rejects_invalid_input(encoded: str, consent: bool, message: str) -> None:
    with pytest.raises(InvalidChildPhotoError, match=message):
        normalize_child_photo(encoded, consent)


def test_photo_removes_exif_and_corrects_orientation() -> None:
    output = BytesIO()
    image = Image.new("RGB", (100, 200), "red")
    exif = Image.Exif()
    exif[274] = 6
    exif[270] = "test private metadata"
    image.save(output, format="JPEG", exif=exif)
    encoded = base64.b64encode(output.getvalue()).decode("ascii")
    result = normalize_child_photo(encoded, True)
    with Image.open(BytesIO(result)) as saved:
        assert saved.size == (200, 100)
        assert not saved.getexif()
