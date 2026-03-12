from __future__ import annotations

from io import BytesIO

from PIL import Image, UnidentifiedImageError


def image_dimensions(payload: bytes) -> tuple[int | None, int | None]:
    try:
        with Image.open(BytesIO(payload)) as image:
            width, height = image.size
            return int(width or 0), int(height or 0)
    except (UnidentifiedImageError, OSError):
        return None, None
