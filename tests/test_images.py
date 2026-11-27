import base64
from pathlib import Path

import pytest
from PIL import Image as PILImage

from rosetta.images import read_image, to_content_block
from rosetta.readers import UnreadableFileError, UnsupportedFormatError


def test_png_is_measured(chart_png: Path) -> None:
    image = read_image(chart_png)

    assert (image.name, image.mime_type, image.width, image.height) == (
        "chart",
        "image/png",
        64,
        32,
    )
    assert image.data == chart_png.read_bytes()


def test_mime_type_comes_from_content_not_extension(tmp_path: Path) -> None:
    path = tmp_path / "photo.png"
    PILImage.new("RGB", (8, 8)).save(path, format="JPEG")

    assert read_image(path).mime_type == "image/jpeg"


def test_image_bytes_are_not_printed(chart_png: Path) -> None:
    assert "data=" not in repr(read_image(chart_png))


def test_content_block_carries_base64_image(chart_png: Path) -> None:
    block = to_content_block(read_image(chart_png))

    assert block["type"] == "image"
    assert block.get("mime_type") == "image/png"
    assert base64.b64decode(block.get("base64", "")) == chart_png.read_bytes()


def test_corrupted_image_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "broken.png"
    path.write_bytes(b"not an image")

    with pytest.raises(UnreadableFileError, match=r"broken.png is not a readable image"):
        read_image(path)


def test_unknown_image_type_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "drawing.svg"
    path.write_text("<svg/>")

    with pytest.raises(UnsupportedFormatError, match=r"\.svg"):
        read_image(path)
