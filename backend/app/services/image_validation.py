"""Bounded decoding and fresh pixel-only encoding; no filesystem paths or URLs."""

from dataclasses import dataclass, field
from io import BytesIO
import logging
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_IMAGE_PIXELS = 12_000_000
MAX_IMAGE_DIMENSION = 8192
NORMALIZED_EDGE = 1280


class _NoImageDiagnostics(logging.Filter):
    def filter(self, record):
        return False


# Pillow's TIFF/EXIF debug diagnostics include raw metadata values, even when
# decoding a JPEG. Suppress decoder diagnostics before any user bytes are read.
for _logger in ("PIL.Image", "PIL.ImageFile", "PIL.JpegImagePlugin", "PIL.PngImagePlugin", "PIL.TiffImagePlugin"):
    logging.getLogger(_logger).addFilter(_NoImageDiagnostics())


class InvalidImage(Exception):
    def __init__(self, code="invalid_image", status=422):
        self.code, self.status = code, status
        super().__init__(code)


@dataclass(frozen=True)
class NormalizedImage:
    data: bytes = field(repr=False)
    width: int
    height: int
    media_type: str = "image/jpeg"


def normalize_image(data: bytes) -> NormalizedImage:
    if len(data) > MAX_IMAGE_BYTES:
        raise InvalidImage("image_too_large", 413)
    if not data:
        raise InvalidImage()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data), formats=("JPEG", "PNG")) as image:
                width, height = image.size
                if (width * height > MAX_IMAGE_PIXELS or max(width, height) > MAX_IMAGE_DIMENSION
                        or getattr(image, "n_frames", 1) != 1):
                    raise InvalidImage("image_dimensions")
                image.verify()
            with Image.open(BytesIO(data), formats=("JPEG", "PNG")) as image:
                image.load()  # Reject truncated images; never enable LOAD_TRUNCATED_IMAGES.
                oriented = ImageOps.exif_transpose(image)
                oriented.thumbnail((NORMALIZED_EDGE, NORMALIZED_EDGE), Image.Resampling.LANCZOS)
                pixels = oriented.convert("RGBA")
                # Fresh image: no EXIF, ICC, PNG text, comments or original bytes.
                with Image.new("RGB", pixels.size, "white") as clean:
                    clean.paste(pixels, mask=pixels.getchannel("A"))
                    output = BytesIO()
                    clean.save(output, format="JPEG", quality=85)
                    return NormalizedImage(output.getvalue(), clean.width, clean.height)
    except InvalidImage:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise InvalidImage("image_dimensions") from None
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
        raise InvalidImage() from None
