import base64
import io
from dataclasses import dataclass, field
from pathlib import Path

from langchain_core.messages.content import ImageContentBlock, create_image_block
from PIL import Image as PILImage
from PIL import UnidentifiedImageError

from rosetta.readers import UnreadableFileError, UnsupportedFormatError

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


@dataclass(frozen=True)
class Image:
    name: str
    source: Path
    mime_type: str
    width: int
    height: int
    data: bytes = field(repr=False)


def read_image(path: Path) -> Image:
    if path.suffix.lower() not in IMAGE_SUFFIXES:
        raise UnsupportedFormatError(f"Unsupported image type '{path.suffix}' for {path.name}")
    data = path.read_bytes()
    try:
        with PILImage.open(io.BytesIO(data)) as picture:
            width, height = picture.size
            mime_type = PILImage.MIME[picture.format or ""]
    except (UnidentifiedImageError, KeyError) as error:
        raise UnreadableFileError(f"{path.name} is not a readable image") from error
    return Image(
        name=path.stem, source=path, mime_type=mime_type, width=width, height=height, data=data
    )


def to_content_block(image: Image) -> ImageContentBlock:
    return create_image_block(
        base64=base64.b64encode(image.data).decode("ascii"), mime_type=image.mime_type
    )
