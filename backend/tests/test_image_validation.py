from io import BytesIO
import logging
import struct
import zlib

from PIL import Image, PngImagePlugin
import pytest

from app.services.image_validation import InvalidImage, MAX_IMAGE_BYTES, normalize_image


def image_bytes(format="PNG", size=(32, 24), **options):
    output = BytesIO()
    with Image.new("RGB", size, "green") as image:
        image.save(output, format=format, **options)
    return output.getvalue()


@pytest.mark.parametrize("format", ["JPEG", "PNG"])
def test_normalization_accepts_real_format_and_reencodes_clean_pixels(format):
    normalized = normalize_image(image_bytes(format))
    assert normalized.media_type == "image/jpeg" and (normalized.width, normalized.height) == (32, 24)
    with Image.open(BytesIO(normalized.data)) as image:
        assert image.format == "JPEG" and image.mode == "RGB" and not image.getexif()


def test_resize_orientation_and_metadata_removal(caplog):
    caplog.set_level(logging.DEBUG)
    exif = Image.Exif()
    exif[274], exif[270] = 6, "PRIVATE_EXIF"
    normalized = normalize_image(image_bytes("JPEG", (2000, 1000), exif=exif))
    assert (normalized.width, normalized.height) == (640, 1280)
    assert b"PRIVATE_EXIF" not in normalized.data
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("comment", "PRIVATE_PNG_COMMENT")
    assert b"PRIVATE_PNG_COMMENT" not in normalize_image(image_bytes(pnginfo=metadata)).data
    assert "PRIVATE_EXIF" not in caplog.text and "PRIVATE_PNG_COMMENT" not in caplog.text


def test_transparent_png_is_flattened_on_white():
    data = BytesIO()
    Image.new("RGBA", (10, 10), (200, 30, 50, 0)).save(data, "PNG")
    with Image.open(BytesIO(normalize_image(data.getvalue()).data)) as image:
        assert image.getpixel((0, 0)) == (255, 255, 255)


@pytest.mark.parametrize("data", [b"", b"not an image", b"https://example.com/image.jpg", b"C:\\private\\image.png",
    b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", image_bytes("GIF"), image_bytes("JPEG")[:60], image_bytes()[:-20]])
def test_non_images_unsupported_and_corrupt_files_are_rejected(data):
    with pytest.raises(InvalidImage):
        normalize_image(data)


def test_actual_bytes_limit_and_dimensions_are_checked_before_decoding():
    with pytest.raises(InvalidImage) as error:
        normalize_image(b"x" * (MAX_IMAGE_BYTES + 1))
    assert error.value.status == 413
    with pytest.raises(InvalidImage) as error:
        normalize_image(image_bytes(size=(8193, 1)))
    assert error.value.code == "image_dimensions"
    # Valid PNG IHDR CRC, absurd declared pixel count, no large allocation.
    original = image_bytes()
    header = struct.pack(">IIBBBBB", 10000, 10000, 8, 2, 0, 0, 0)
    malicious = original[:16] + header + struct.pack(">I", zlib.crc32(b"IHDR" + header)) + original[33:]
    with pytest.raises(InvalidImage) as error:
        normalize_image(malicious)
    assert error.value.code == "image_dimensions"


def test_animated_png_is_rejected():
    output = BytesIO()
    Image.new("RGB", (5, 5), "red").save(output, "PNG", save_all=True,
        append_images=[Image.new("RGB", (5, 5), "blue")])
    with pytest.raises(InvalidImage):
        normalize_image(output.getvalue())
